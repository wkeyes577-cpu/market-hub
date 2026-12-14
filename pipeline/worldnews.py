"""U.S. and world news tab, plus commercial real estate headlines used by the daily brief."""
from __future__ import annotations

import re
from urllib.parse import quote_plus

from common import Status, load_config, write_json
from news import _fetch, _norm

GN_TOPIC = "https://news.google.com/rss/headlines/section/topic/{t}?hl=en-US&gl=US&ceid=US:en"

SECTIONS = [
    ("us_top", "U.S. top stories", [
        ("Google News: U.S.", GN_TOPIC.format(t="NATION"), None),
        ("NPR News", "https://feeds.npr.org/1001/rss.xml", "NPR"),
    ]),
    ("us_economy", "U.S. economy and policy", [
        ("Google News: Business", GN_TOPIC.format(t="BUSINESS"), None),
        ("NPR Economy", "https://feeds.npr.org/1017/rss.xml", "NPR"),
    ]),
    ("world", "World", [
        ("Google News: World", GN_TOPIC.format(t="WORLD"), None),
        ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml", "BBC"),
    ]),
    ("markets", "Global markets", [
        ("Google News: global markets", "gn:stocks OR bonds OR oil OR dollar markets when:1d", None),
        ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml", "BBC"),
    ]),
    ("mexico", "Mexico", [
        ("Google News: Mexico", "gn:Mexico (economy OR peso OR tourism OR Banxico OR Sheinbaum) when:3d", None),
    ]),
    ("cre", "Commercial real estate", [
        ("Google News: commercial real estate", "gn:\"commercial real estate\" when:2d", None),
        ("Google News: CRE finance", "gn:(CMBS OR \"cap rates\" OR \"office loans\" OR \"real estate lending\") when:3d", None),
    ]),
]

# Words that mark a story as likely to matter for daily life and property markets.
IMPACT = ["fed", "federal reserve", "interest rate", "rates", "inflation", "tariff", "recession", "jobs", "unemployment",
          "treasury", "yield", "mortgage", "shutdown", "war", "ceasefire", "oil", "opec", "hurricane", "storm",
          "earthquake", "election", "congress", "supreme court", "tax", "housing", "bank", "default", "gdp",
          "china", "trade", "sanction", "strike", "airline", "travel", "tourism", "peso", "stocks", "crash"]


def impact_score(title: str) -> int:
    low = title.lower()
    return sum(1 for w in IMPACT if re.search(r"\b" + re.escape(w) + r"\b", low))


def run():
    status = Status("worldnews")
    gn = load_config("feeds.json")["google_news"]
    out = {}
    for sid, label, feeds in SECTIONS:
        items = []
        for name, url, src in feeds:
            if url.startswith("gn:"):
                url = gn.format(q=quote_plus(url[3:]))
            items += _fetch(url, src, status, name)
        seen, uniq = set(), []
        for it in items:
            k = _norm(it["title"])
            if k and k not in seen:
                seen.add(k)
                it["impact"] = impact_score(it["title"])
                uniq.append(it)
        uniq.sort(key=lambda x: (x.get("published") or ""), reverse=True)
        out[sid] = {"label": label, "items": uniq[:20]}
    write_json("worldnews.json", {"sections": out})
    return status


if __name__ == "__main__":
    print(run().as_dict())
