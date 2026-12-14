"""Hotels and travel tab: CoStar weekly U.S. results, TSA checkpoint counts, construction pipeline."""
from __future__ import annotations

import html
import re
from datetime import date, timedelta

from common import Status, agree, get, load_config, today, write_json

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]

WATCH_NAMES = ["Miami", "New York", "Washington", "San Antonio", "Austin", "Nashville", "Phoenix"]


def _text(page: str) -> str:
    page = re.sub(r"(?is)<(script|style).*?</\1>", " ", page)
    page = re.sub(r"(?s)<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(page))


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def parse_release(text: str) -> dict:
    """Pull headline U.S. occupancy, ADR and RevPAR (with y/y change) out of release text."""
    out: dict = {}
    pct = r"\s*(?:%|percent)"
    sgn = r"([-+−–]?\d+(?:\.\d+)?)"
    # Form A/C: "Occupancy: 58.6% (-1.6%)" or "Occupancy: 57.8 percent (+1.0 percent)"
    m = re.search(r"Occupancy\s*:?\s*(\d{1,3}\.\d)" + pct + r"\s*\(" + sgn + pct + r"\)", text, re.I)
    if m:
        out["occupancy"] = float(m.group(1))
        out["occupancy_yoy"] = float(m.group(2).replace("−", "-").replace("–", "-"))
    for key, label in (("adr", r"(?:\(ADR\)|\bADR)"), ("revpar", r"(?:\(RevPAR\)|\bRevPAR)")):
        m = re.search(label + r"\s*:?\s*(?:US)?\$\s?([\d,]+\.\d{2})\s*\(" + sgn + pct + r"\)", text, re.I)
        if m:
            out[key] = _num(m.group(1))
            out[key + "_yoy"] = float(m.group(2).replace("−", "-").replace("–", "-"))
    # Form B: prose ("occupancy fell 1.6% to 58.6%")
    if "occupancy" not in out:
        m = re.search(r"occupancy[^.%]{0,60}?(up|down|rose|fell|increased|decreased|declined)\s*(\d+\.\d)%\s*to\s*(\d{1,3}\.\d)%", text, re.I)
        if m:
            sign = -1 if m.group(1).lower() in ("down", "fell", "decreased", "declined") else 1
            out["occupancy"], out["occupancy_yoy"] = float(m.group(3)), sign * float(m.group(2))
    for key, label in (("adr", r"(?:average daily rate|ADR)"), ("revpar", r"(?:revenue per available room|RevPAR)")):
        if key in out:
            continue
        m = re.search(label + r"[^.]{0,60}?(up|down|rose|fell|increased|decreased|declined)\s*(\d+\.\d)%\s*to\s*US\$\s?([\d,]+\.\d{2})", text, re.I)
        if m:
            sign = -1 if m.group(1).lower() in ("down", "fell", "decreased", "declined") else 1
            out[key], out[key + "_yoy"] = _num(m.group(3)), sign * float(m.group(2))
    # Market sentences worth surfacing
    sentences = re.split(r"(?<=[.!?])\s+", text)
    notes = []
    for s in sentences:
        if "Top 25" in s or any(n in s for n in WATCH_NAMES):
            s = s.strip()
            i = s.find("Among the")  # drop the headline figures that run into the first note
            notes.append(s[i:] if i > 0 else s)
    out["market_notes"] = notes[:6]
    return out


def _week_ending_from_title(title: str):
    m = re.search(r"week ending\s+(\d{1,2})\s+([A-Za-z]+)|week ending\s+([A-Za-z]+)\.?\s+(\d{1,2})", title, re.I)
    if not m:
        return None
    day, mon = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
    mon = mon.lower()[:3]
    idx = [x[:3] for x in MONTHS].index(mon) + 1 if mon in [x[:3] for x in MONTHS] else None
    if not idx:
        return None
    t = today()
    year = t.year if idx <= t.month else t.year - 1
    return date(year, idx, int(day)).isoformat()


def lodging_mag(status: Status):
    """Primary: Lodging Magazine republishes each CoStar weekly release (WordPress API)."""
    try:
        r = get("https://lodgingmagazine.com/wp-json/wp/v2/posts",
                params={"search": "CoStar U.S. hotel results for week ending", "per_page": 8,
                        "_fields": "title,link,content,date"}, browser=True)
        posts = r.json()
    except Exception as e:  # noqa: BLE001
        status.fail("Lodging Magazine (CoStar release)", e)
        return None
    for p in posts:
        title = _text(p["title"]["rendered"])
        if "week ending" not in title.lower() or "u.s." not in title.lower():
            continue
        parsed = parse_release(_text(p["content"]["rendered"]))
        if parsed.get("revpar") or parsed.get("occupancy"):
            parsed.update({"week_ending": _week_ending_from_title(title), "title": title, "url": p["link"],
                           "published": p["date"][:10], "source": "CoStar weekly U.S. hotel results (via Lodging Magazine)"})
            status.ok("Lodging Magazine (CoStar release)", title)
            return parsed
    status.fail("Lodging Magazine (CoStar release)", "no parsable release in the latest posts")
    return None


def hospitality_net_check(week_ending: str | None, status: Status):
    """Check: the same release on Hospitality Net, found through its news feed."""
    try:
        r = get("https://www.hospitalitynet.org/news/global.xml", browser=True)
        items = re.findall(r"<item>(.*?)</item>", r.text, re.S)
        for it in items:
            title = _text((re.search(r"<title>(.*?)</title>", it, re.S) or [None, ""])[1])
            if "hotel results for week ending" in title.lower() and title.lower().startswith("u.s."):
                if week_ending and _week_ending_from_title(title) != week_ending:
                    continue
                desc = re.search(r"<description>(.*?)</description>", it, re.S)
                body = _text(html.unescape(desc.group(1))) if desc else ""
                parsed = parse_release(body)
                if not parsed.get("revpar"):
                    link = (re.search(r"<link>(.*?)</link>", it, re.S) or [None, ""])[1].strip()
                    try:
                        parsed = parse_release(_text(get(link, browser=True, retries=0).text))
                    except Exception:  # noqa: BLE001
                        pass
                status.ok("Hospitality Net check", title)
                return parsed
        status.fail("Hospitality Net check", "release not in the current feed")
    except Exception as e:  # noqa: BLE001
        status.fail("Hospitality Net check", e)
    return None


def tsa(status: Status):
    try:
        r = get("https://www.tsa.gov/travel/passenger-volumes", browser=True)
    except Exception as e:  # noqa: BLE001
        status.fail("TSA checkpoint numbers", e)
        return None
    rows = re.findall(r"<td[^>]*>\s*(\d{1,2}/\d{1,2}/\d{4})\s*</td>\s*<td[^>]*>\s*([\d,]+)\s*</td>", r.text)
    data = []
    for d, n in rows:
        m, dd, y = d.split("/")
        data.append((f"{y}-{int(m):02d}-{int(dd):02d}", int(n.replace(",", ""))))
    data = sorted(set(data))
    if len(data) < 14:
        status.fail("TSA checkpoint numbers", f"only {len(data)} rows parsed")
        return None
    last7 = sum(v for _, v in data[-7:]) / 7
    prev7 = sum(v for _, v in data[-14:-7]) / 7
    by = dict(data)
    ly = []
    for d, _ in data[-7:]:
        prior = (date.fromisoformat(d) - timedelta(days=364)).isoformat()  # same weekday last year
        if prior in by:
            ly.append(by[prior])
    status.ok("TSA checkpoint numbers", data[-1][0])
    return {
        "latest": {"date": data[-1][0], "value": data[-1][1]},
        "avg7": round(last7),
        "avg7_vs_prior_week_pct": round((last7 / prev7 - 1) * 100, 1),
        "avg7_vs_last_year_pct": round((last7 / (sum(ly) / len(ly)) - 1) * 100, 1) if len(ly) == 7 else None,
        "history": [[d, v] for d, v in data[-120:]],
        "source": "TSA checkpoint travel numbers",
        "source_url": "https://www.tsa.gov/travel/passenger-volumes",
    }


def run():
    status = Status("hotels")
    weekly = lodging_mag(status)
    if weekly:
        chk = hospitality_net_check(weekly.get("week_ending"), status)
        weekly["check"] = {
            "source": "Hospitality Net (same release)",
            "status": agree(weekly.get("revpar"), (chk or {}).get("revpar"), tol_abs=0.01),
            "revpar": (chk or {}).get("revpar"),
        }
    pipeline = load_config("manual/pipeline.json")["releases"]
    write_json("hotels.json", {
        "weekly": weekly,
        "tsa": tsa(status),
        "pipeline": pipeline,
        "brand_quarterly": load_config("manual/brand_quarterly.json")["entries"],
    })
    return status


if __name__ == "__main__":
    print(run().as_dict())
