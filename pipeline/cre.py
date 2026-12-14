"""Commercial real estate tab: industry indicators (FRED, Yahoo) and CRE news by theme."""
from __future__ import annotations

from datetime import timedelta
from urllib.parse import quote_plus

from common import Status, load_config, today, write_json
from economy import _change, build_indicator
from news import _fetch, _norm
from worldnews import impact_score

INDICATORS = [
    {"id": "DRCRELEXFACBS", "name": "CRE loan delinquency rate (banks)", "why": "Stress in commercial property loans",
     "unit": "%", "freq": "Quarterly", "change": "pp_1", "check": None},
    {"id": "CREACBW027SBOG", "name": "CRE loans held by U.S. banks", "why": "Bank appetite for property lending",
     "unit": "$ bn", "freq": "Weekly", "change": "yoy_pct", "check": None},
    {"id": "SUBLPDRCSN", "name": "Banks tightening CRE lending standards", "why": "Net share of banks making loans harder to get (Fed survey)",
     "unit": "net %", "freq": "Quarterly", "change": "diff_1", "check": None},
    {"id": "COMREPUSQ159N", "name": "Commercial property prices", "why": "Direction of CRE values (BIS index)",
     "unit": "% y/y", "freq": "Quarterly", "change": "pp_1", "check": None},
    {"id": "TLCOMCONS", "name": "Commercial construction spending", "why": "New supply coming",
     "unit": "$ mn ann.", "freq": "Monthly", "change": "yoy_pct", "check": None},
]

SECTIONS = [
    ("top", "Top CRE stories", [
        ("Google News: commercial real estate", 'gn:"commercial real estate" when:2d', None),
        ("Commercial Observer", "https://commercialobserver.com/feed/", "Commercial Observer"),
    ]),
    ("deals", "Deals and sales", [
        ("Google News: CRE deals", 'gn:("commercial real estate" OR "commercial property" OR "office building" OR '
                                   '"apartment complex" OR "industrial portfolio" OR "retail center") '
                                   '(sells OR sold OR acquires OR buys OR "trades for") when:3d', None),
    ]),
    ("lending", "Lending and distress", [
        ("Google News: CRE lending", 'gn:(CMBS OR "commercial mortgage" OR "CRE loan" OR "CRE lending" OR '
                                     '"special servicing" OR "commercial real estate" foreclosure) when:3d', None),
    ]),
    ("sectors", "Office, multifamily, industrial and retail", [
        ("Google News: CRE sectors", 'gn:(office OR multifamily OR industrial OR retail OR "data center") '
                                     '("cap rate" OR vacancy OR leasing OR rents) "real estate" when:3d', None),
    ]),
]


def _quarterly_labels(rec):
    if rec.get("freq") == "Quarterly" and rec.get("change"):
        rec["change"]["label"] = "vs prior quarter"
    return rec


def reit_index(status: Status):
    """Vanguard Real Estate ETF (VNQ) as a daily read on listed real estate."""
    from brands import yahoo
    rec = {"id": "VNQ", "name": "Listed real estate (Vanguard REIT ETF, VNQ)", "why": "Daily market read on property values",
           "unit": "$", "freq": "Daily"}
    try:
        px = sorted(yahoo("VNQ").items())
        rec.update({"latest": {"date": px[-1][0], "value": round(px[-1][1], 2)}, "change": _change(px, "pct_1w"),
                    "history": [[d, round(v, 2)] for d, v in px[::5]][-60:] + [[px[-1][0], round(px[-1][1], 2)]],
                    "check": {"status": "none"}, "source": "Yahoo Finance", "source_url": "https://finance.yahoo.com/quote/VNQ"})
        status.ok("Yahoo VNQ")
    except Exception as e:  # noqa: BLE001
        status.fail("Yahoo VNQ", e)
        rec["error"] = str(e)[:160]
    return rec


def run():
    status = Status("cre")
    start = (today() - timedelta(days=5 * 365)).isoformat()
    inds = [_quarterly_labels(build_indicator(i, start, status)) for i in INDICATORS]
    inds.append(reit_index(status))

    gn = load_config("feeds.json")["google_news"]
    sections, seen = {}, set()
    for sid, label, feeds in SECTIONS:
        items = []
        for name, url, src in feeds:
            if url.startswith("gn:"):
                url = gn.format(q=quote_plus(url[3:]))
            items += _fetch(url, src, status, name)
        uniq = []
        for it in sorted(items, key=lambda x: x.get("published") or "", reverse=True):
            k = _norm(it["title"])
            if k and k not in seen:  # a story appears in one section only
                seen.add(k)
                it["impact"] = impact_score(it["title"])
                uniq.append(it)
        sections[sid] = {"label": label, "items": uniq[:15]}
    write_json("cre.json", {"indicators": inds, "sections": sections})
    return status


if __name__ == "__main__":
    print(run().as_dict())
