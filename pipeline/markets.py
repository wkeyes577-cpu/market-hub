"""Market cards: local jobs, live events (SeatGeek), signature events, the experiences score, local news."""
from __future__ import annotations

import math
import os
import re
from datetime import timedelta

from common import (DATA, Status, append_history, get, load_config, read_csv_text,
                    read_json, today, write_json)
from economy import bls_series

SG_ID = os.environ.get("SEATGEEK_CLIENT_ID", "").strip()
SG_SECRET = os.environ.get("SEATGEEK_CLIENT_SECRET", "").strip()

WEIGHTS = {"signature": 30, "live_events": 25, "luxury": 20, "new_experiences": 15, "search": 10}


# ---------- SeatGeek ----------

def sg_events(lat, lon, radius, start, end, per_page=1, taxonomy=None, sort=None):
    params = {
        "client_id": SG_ID, "lat": lat, "lon": lon, "range": f"{radius}mi",
        "datetime_utc.gte": start, "datetime_utc.lte": end, "per_page": per_page,
    }
    if SG_SECRET:
        params["client_secret"] = SG_SECRET
    if taxonomy:
        params["taxonomies.name"] = taxonomy
    if sort:
        params["sort"] = sort
    r = get("https://api.seatgeek.com/2/events", params=params, retries=1)
    return r.json()


def live_events(m, status: Status):
    if not SG_ID:
        status.fail(f"SeatGeek {m['name']}", "SEATGEEK_CLIENT_ID not set")
        return None
    t = today()
    s, e90, e30 = t.isoformat(), (t + timedelta(days=90)).isoformat(), (t + timedelta(days=30)).isoformat()
    try:
        total = sg_events(m["lat"], m["lon"], m["radius_mi"], s, e90)["meta"]["total"]
        split = {}
        for tax in ("concert", "sports", "theater"):
            split[tax] = sg_events(m["lat"], m["lon"], m["radius_mi"], s, e90, taxonomy=tax)["meta"]["total"]
        top = sg_events(m["lat"], m["lon"], m["radius_mi"], s, e30, per_page=8, sort="score.desc")["events"]
    except Exception as e:  # noqa: BLE001
        status.fail(f"SeatGeek {m['name']}", e)
        return None
    hist = append_history(f"events_{m['id']}.json", t.isoformat(), {"date": t.isoformat(), "total_90d": total})
    def back(days):
        target = (t - timedelta(days=days)).isoformat()
        prior = [h["total_90d"] for h in hist if h["date"] <= target]
        return prior[-1] if prior else None
    w, mo = back(7), back(28)
    status.ok(f"SeatGeek {m['name']}", str(total))
    return {
        "total_90d": total,
        "split_90d": split,
        "vs_1w_pct": round((total / w - 1) * 100, 1) if w else None,
        "vs_4w_pct": round((total / mo - 1) * 100, 1) if mo else None,
        "top_30d": [{
            "title": ev.get("title"), "date": (ev.get("datetime_local") or "")[:10],
            "venue": (ev.get("venue") or {}).get("name"), "type": ev.get("type"), "url": ev.get("url"),
        } for ev in top],
        "history": [[h["date"], h["total_90d"]] for h in hist[-120:]],
    }


# ---------- jobs ----------

def bls_jobs(markets, status: Status):
    ids = {}
    for m in markets:
        b = m.get("bls")
        if not b:
            continue
        ids[m["id"]] = {
            "total": f"SMU{b['state']}{b['area']}0000000001",
            "leisure": f"SMU{b['state']}{b['area']}7000000001",
        }
    try:
        got = bls_series([v for d in ids.values() for v in d.values()])
        status.ok("BLS metro employment")
    except Exception as e:  # noqa: BLE001
        status.fail("BLS metro employment", e)
        return {}
    out = {}
    for mid, sids in ids.items():
        res = {}
        for k, sid in sids.items():
            series = got.get(sid) or {}
            if not series:
                status.fail(f"BLS {mid} {k}", f"no data for {sid}")
                continue
            last = max(series)
            ly = f"{int(last[:4]) - 1}{last[4:]}"
            res[k] = {
                "period": last, "value_k": series[last],
                "yoy_pct": round((series[last] / series[ly] - 1) * 100, 1) if ly in series else None,
                "series": sid,
            }
        out[mid] = res
    return out


def qcew_county(fips: str, status: Status):
    """Latest county leisure and hospitality employment from QCEW (used for Taos)."""
    y = today().year
    for year in (y, y - 1):
        for q in (4, 3, 2, 1):
            try:
                r = get(f"https://data.bls.gov/cew/data/api/{year}/{q}/area/{fips}.csv", retries=0)
            except Exception:  # noqa: BLE001
                continue
            for row in read_csv_text(r.text):
                if row.get("industry_code") == "1026" and row.get("own_code") == "5":
                    status.ok(f"QCEW {fips}", f"{year} Q{q}")
                    return {"period": f"{year} Q{q}", "employment": int(row["month3_emplvl"]),
                            "yoy_pct": float(row["oty_month3_emplvl_pct_chg"]) if row.get("oty_month3_emplvl_pct_chg") else None,
                            "avg_weekly_wage": int(row["avg_wkly_wage"]) if row.get("avg_wkly_wage") else None}
    status.fail(f"QCEW {fips}", "no recent quarter found")
    return None


# ---------- hurricanes ----------

def hurricanes(status: Status):
    try:
        r = get("https://www.nhc.noaa.gov/index-at.xml", browser=True)
    except Exception as e:  # noqa: BLE001
        status.fail("National Hurricane Center", e)
        return None
    titles = re.findall(r"<title>(.*?)</title>", r.text, re.S)[1:]
    active = [t.strip() for t in titles if re.search(r"(Hurricane|Tropical Storm|Tropical Depression|Potential Tropical)", t)]
    status.ok("National Hurricane Center")
    return {"active": active[:6], "season": 6 <= today().month <= 11}


# ---------- experiences score ----------

def _minmax(values: dict):
    vals = [v for v in values.values() if v is not None]
    if not vals:
        return {}
    lo, hi = min(vals), max(vals)
    return {k: (None if v is None else (50.0 if hi == lo else (v - lo) / (hi - lo) * 100)) for k, v in values.items()}


def experiences(cards, news_by_market):
    t = today()
    window = {((t.month - 1 + i) % 12) + 1 for i in range(3)}
    raw = {"signature": {}, "live_events": {}, "luxury": {}, "new_experiences": {}, "search": {}}
    for c in cards:
        sig = c["signature_events"]
        in_window = sum(1 for e in sig if set(e["months"]) & window)
        raw["signature"][c["id"]] = 0.7 * in_window + 0.3 * len(sig)
        le = c.get("live_events")
        raw["live_events"][c["id"]] = math.log1p(le["total_90d"]) if le else None
        lux = c["luxury"]
        raw["luxury"][c["id"]] = (None if any(v is None for v in lux.values())
                                  else (lux["michelin"] or 0) + 2 * (lux["forbes_star_hotels"] or 0) + 2 * (lux["aaa_five_diamond"] or 0))
        items = news_by_market.get(c["id"], [])
        raw["new_experiences"][c["id"]] = sum(1 for it in items
                                              if {"Experiences", "Openings and development"} & set(it.get("topics", [])))
        raw["search"][c["id"]] = None  # Google Trends: not automated in V1
    scaled = {k: _minmax(v) for k, v in raw.items()}
    for c in cards:
        parts, num, den = [], 0.0, 0.0
        for k, w in WEIGHTS.items():
            s = scaled[k].get(c["id"])
            parts.append({"part": k, "weight": w, "score": None if s is None else round(s), "raw": raw[k].get(c["id"])})
            if s is not None:
                num += s * w
                den += w
        c["experiences"] = {
            "score": round(num / den) if den else None,
            "coverage_pct": round(den),
            "parts": parts,
            "upcoming_signature": [e["name"] for e in c["signature_events"] if set(e["months"]) & window],
        }


def run():
    status = Status("markets")
    cfg = load_config("markets.json")
    perf = load_config("manual/market_performance.json")["entries"]
    news = read_json(DATA / "news.json", {}) or {}
    news_by_market = news.get("by_market", {})
    deals = news.get("deals", {})
    jobs = bls_jobs(cfg["core"], status)
    taos_jobs = qcew_county("35055", status)

    cards = []
    for m in cfg["core"]:
        card = {k: m[k] for k in ("id", "name", "country", "hesperus", "airports", "signature_events", "luxury")}
        card["bls_label"] = (m.get("bls") or {}).get("label")
        card["jobs"] = jobs.get(m["id"]) or ({"county_leisure": taos_jobs, "label": "Taos County (QCEW)"} if m["id"] == "taos" else None)
        card["live_events"] = live_events(m, status)
        card["performance"] = [p for p in perf if p["market"] == m["id"]]
        card["news"] = news_by_market.get(m["id"], [])[:8]
        card["deals"] = deals.get(m["id"], [])[:6]
        card["hurricane_watch"] = bool(m.get("hurricane"))
        cards.append(card)
    experiences(cards, news_by_market)

    watch = []
    for m in cfg["watch"]:
        watch.append({"id": m["id"], "name": m["name"], "live_events": live_events(m, status),
                      "news": news_by_market.get(m["id"], [])[:5], "deals": deals.get(m["id"], [])[:5]})

    write_json("markets.json", {"core": cards, "watch": watch, "hurricanes": hurricanes(status),
                                "weights": WEIGHTS})
    return status


if __name__ == "__main__":
    print(run().as_dict())
