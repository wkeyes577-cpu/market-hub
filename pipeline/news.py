"""News and brands tab: trade feeds plus Google News searches, tagged by market, brand and topic."""
from __future__ import annotations

import html
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

import feedparser

from common import Status, current_image, get, load_config, write_json

MARKET_WORDS = {
    "austin": ["Austin"],
    "san_antonio": ["San Antonio"],
    "new_york": ["New York", "Manhattan", "Brooklyn", "NYC"],
    "washington_dc": ["Washington, D.C", "Washington D.C", "Washington, DC", "D.C."],
    "miami": ["Miami"],
    "jupiter": ["Jupiter", "Palm Beach"],
    "taos": ["Taos"],
    "huntsville": ["Huntsville"],
    "los_cabos": ["Los Cabos", "Cabo San Lucas", "San José del Cabo", "San Jose del Cabo"],
    "puerto_escondido": ["Puerto Escondido"],
    "scottsdale": ["Scottsdale"],
    "nashville": ["Nashville"],
    "charleston": ["Charleston"],
    "aspen": ["Aspen"],
}

MAX_AGE_DAYS = 10

HOSPITALITY_WORDS = ["hotel", "resort", "hospitality", "inn ", "suites", "lodging", "tourism", "tourist", "visitor",
                     "travel", "airport", "airline", "convention", "restaurant", "michelin", "festival", "venue",
                     "development", "developer", "rooftop", "spa", "golf", "casino", "short-term rental", "airbnb"]
DEAL_WORDS = ["hotel", "resort", "inn", "lodging", "hospitality", "portfolio"]
DEAL_EXCLUDE = ["print", "photograph", "poster", "slim aarons", "lego"]


def _relevant(item, words) -> bool:
    low = f" {item['title']} ".lower()
    return any(w in low for w in words)


def _mentions(item, market_id) -> bool:
    words = MARKET_WORDS.get(market_id, [])
    text = f"{item['title']} {item.get('summary', '')}"
    return any(w in text for w in words)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or "")).replace("\xa0", " ")).strip()


def _summary(title: str, raw: str) -> str:
    """Feed summary, or empty when it only repeats headlines (as Google News summaries do)."""
    s = _clean(raw)
    return "" if s[:40].lower() == (title or "")[:40].lower() else s[:280]


def _entry_image(e):
    for key in ("media_content", "media_thumbnail"):
        for m in e.get(key) or []:
            u = m.get("url")
            if u and not u.endswith(".mp4"):
                return u
    for enc in e.get("enclosures") or []:
        if (enc.get("type") or "").startswith("image/"):
            return enc.get("href")
    m = re.search(r'<img[^>]+src="([^"]+)"', e.get("summary", "") or "")
    return m.group(1) if m else None


def _fetch(url: str, source_name: str | None, status: Status, label: str):
    if "news.google.com" in url:
        time.sleep(2.5)  # stay under Google News rate limits
    try:
        r = get(url, browser=True, retries=1, timeout=25)
        feed = feedparser.parse(r.content)
    except Exception as e:  # noqa: BLE001
        status.fail(label, e)
        return []
    if not feed.entries:
        status.fail(label, "feed returned no entries")
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    items = []
    for e in feed.entries[:60]:
        ts = e.get("published_parsed") or e.get("updated_parsed")
        pub = datetime.fromtimestamp(time.mktime(ts), tz=timezone.utc) if ts else None
        if pub and pub < cutoff:
            continue
        title = _clean(e.get("title", ""))
        src = source_name
        if source_name is None:  # Google News: "Headline - Publisher"
            src = (e.get("source") or {}).get("title") or "Google News"
            if " - " in title:
                title = title.rsplit(" - ", 1)[0]
        pub_iso = pub.isoformat() if pub else None
        items.append({
            "title": title,
            "link": e.get("link"),
            "source": src,
            "published": pub_iso,
            "summary": _summary(title, e.get("summary", "")),
            "image": current_image(_entry_image(e), title, pub_iso),
        })
    status.ok(label, f"{len(items)} items")
    return items


def _tag(item, topics, brands):
    text = f"{item['title']} {item.get('summary', '')}"
    low = text.lower()
    item["markets"] = sorted({m for m, words in MARKET_WORDS.items() if any(w in text for w in words)})
    item["topics"] = sorted({t for t, kws in topics.items() if any(k in low for k in kws)})
    item["brands"] = sorted({b["id"] for b in brands if re.search(r"\b" + re.escape(b["kw"]) + r"\b", low)})
    return item


def _norm(title: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", title.lower())[:80]


def run():
    status = Status("news")
    feeds = load_config("feeds.json")
    markets = load_config("markets.json")
    brands_cfg = load_config("brands.json")
    all_brands = brands_cfg["major"] + brands_cfg["luxury_watch"]
    gnews = feeds["google_news"]

    items = []
    for f in feeds["trade"]:
        items += _fetch(f["url"], f["name"], status, f["name"])

    per_market, per_brand, deals = {}, {}, {}
    for m in markets["core"] + markets["watch"]:
        q = f'{m["news_query"]} when:7d'
        got = _fetch(gnews.format(q=quote_plus(q)), None, status, f"Google News: {m['name']}")
        got = [g for g in got if _relevant(g, HOSPITALITY_WORDS)]
        per_market[m["id"]] = got
        items += got
        dq = feeds["deal_query"].format(market=m["name"].split(",")[0]) + " when:30d"
        got = _fetch(gnews.format(q=quote_plus(dq)), None, status, f"Deal news: {m['name']}")
        deals[m["id"]] = [g for g in got if _relevant(g, DEAL_WORDS) and _mentions(g, m["id"])
                          and not _relevant(g, DEAL_EXCLUDE)]
    for b in all_brands:
        got = _fetch(gnews.format(q=quote_plus(b["news_query"] + " hotel when:7d")), None, status, f"Google News: {b['name']}")
        per_brand[b["id"]] = got
        items += got

    # Dedupe by normalized title, keep earliest-listed source
    seen, unique = set(), []
    for it in items:
        k = _norm(it["title"])
        if not k or k in seen:
            continue
        seen.add(k)
        unique.append(_tag(it, feeds["topics"], all_brands))
    unique.sort(key=lambda x: x.get("published") or "", reverse=True)

    def tag_list(lst):
        out, s = [], set()
        for it in lst:
            k = _norm(it["title"])
            if k in s:
                continue
            s.add(k)
            out.append(_tag(dict(it), feeds["topics"], all_brands))
        return sorted(out, key=lambda x: x.get("published") or "", reverse=True)[:15]

    write_json("news.json", {
        "items": unique[:300],
        "by_market": {k: tag_list(v) for k, v in per_market.items()},
        "by_brand": {k: tag_list(v) for k, v in per_brand.items()},
        "deals": {k: tag_list(v) for k, v in deals.items()},
    })
    return status


if __name__ == "__main__":
    print(run().as_dict())
