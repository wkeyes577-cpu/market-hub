"""Daily brief: ranks candidate stories into four categories.

Writes two files:
- brief_input.json: numbered candidates plus key numbers, read by the scheduled Claude task
  that writes the AI brief (see BRIEF_TASK.md).
- brief.json: a plain ranked fallback (top 2 headlines per category). The Claude task replaces
  it each morning with the AI brief; if that task does not run, the page still has a brief.
"""
from __future__ import annotations

from common import DATA, HOTEL_WORDS, Status, now_iso, read_json, today, write_json
from worldnews import impact_score

CATEGORIES = [
    ("hospitality", "Hospitality real estate"),
    ("cre", "Commercial real estate"),
    ("us", "U.S. news"),
    ("global", "Global news"),
]
TRADE = {"Hotel Dive", "Hospitality Net", "Hotel Management", "Lodging Magazine", "Skift"}
CORE = {"austin", "san_antonio", "new_york", "washington_dc", "miami", "jupiter", "taos", "huntsville",
        "los_cabos", "puerto_escondido"}


def _hosp_score(it):
    s = 0
    s += 3 if set(it.get("markets", [])) & CORE else 0
    s += 2 if set(it.get("topics", [])) & {"Sales and deals", "Performance", "Financing"} else 0
    s += 1 if it.get("brands") else 0
    s += 1 if it.get("source") in TRADE else 0
    return s


def _slim(it, cat):
    return {k: it.get(k) for k in ("title", "source", "published", "link", "image")} | {
        "summary": (it.get("summary") or "")[:200], "category": cat}


def _key_numbers():
    eco = read_json(DATA / "economy.json", {}) or {}
    hot = read_json(DATA / "hotels.json", {}) or {}
    nums = {}
    for i in eco.get("indicators", []):
        if i.get("latest") and i["id"] in ("DGS2", "DGS10", "SOFR", "MORTGAGE30US", "DPRIME", "SP500", "CPIAUCSL", "UNRATE", "DEXMXUS", "BAMLH0A0HYM2"):
            nums[i["name"]] = {"value": i["latest"]["value"], "unit": i["unit"], "date": i["latest"]["date"],
                               "change": i.get("change")}
    w = hot.get("weekly")
    if w:
        nums["U.S. hotel week"] = {k: w.get(k) for k in ("week_ending", "occupancy", "occupancy_yoy", "adr", "adr_yoy", "revpar", "revpar_yoy")}
    return nums


def _num(v, unit):
    if unit in ("%", "% y/y", "pp", "% ann."):
        return f"{v:.2f}%" if unit != "pp" else f"{v:+.2f} pp"
    if unit == "$":
        return f"${v:,.2f}"
    if unit in ("index",):
        return f"{v:,.0f}"
    return f"{v:,.1f} {unit}"


def recap(i) -> str | None:
    """One plain sentence for an indicator record, e.g. '10-year Treasury yield 4.93%, down 15 bp over 1 week.'"""
    if not i or not i.get("latest"):
        return None
    txt = f"{i['name']}: {_num(i['latest']['value'], i.get('unit', ''))}"
    c = i.get("change")
    if c and c.get("value") is not None and c.get("label") != "3-month average":
        v = c["value"]
        word = "up" if v > 0 else "down" if v < 0 else "flat"
        amt = f"{abs(v):g} {c['unit']}".replace(" %", "%")
        when = {"1-week change": "this week", "1-month change": "this month", "vs prior month": "from last month",
                "vs prior quarter": "from last quarter"}.get(c["label"], c["label"])
        txt += f", {word} {amt} {when}" if v else ", unchanged"
    return txt + "."


def _hl(it):
    return {"text": it.get("title", ""), "link": it.get("link"), "source": it.get("source")}


def tab_facts(hosp):
    eco = {i["id"]: i for i in (read_json(DATA / "economy.json", {}) or {}).get("indicators", [])}
    cre = read_json(DATA / "cre.json", {}) or {}
    hot = read_json(DATA / "hotels.json", {}) or {}
    mk = read_json(DATA / "markets.json", {}) or {}
    em = read_json(DATA / "emerging.json", {}) or {}
    world = (read_json(DATA / "worldnews.json", {}) or {}).get("sections", {})
    f = {}

    fed = eco.get("FEDTARGET", {})
    eco_f = []
    if fed.get("range"):
        line = f"Fed funds target range: {fed['range'][0]:.2f}% to {fed['range'][1]:.2f}%"
        if (fed.get("next_meeting") or {}).get("label"):
            line += f"; next Fed meeting {fed['next_meeting']['label']}"
        eco_f.append({"text": line + "."})
    for k in ("DGS10", "MORTGAGE30US", "SOFR", "T10Y2Y", "CPIAUCSL", "UNRATE", "UMCSENT"):
        r = recap(eco.get(k))
        if r:
            eco_f.append({"text": r})
    f["economy"] = eco_f

    ci = {i["id"]: i for i in cre.get("indicators", [])}
    cre_f = [_hl(it) for sec in ("top", "lending") for it in cre.get("sections", {}).get(sec, {}).get("items", [])[:1]]
    cre_f += [{"text": r} for r in (recap(ci.get(k)) for k in ("DRCRELEXFACBS", "VNQ", "SUBLPDRCSN")) if r]
    f["cre"] = cre_f

    hot_f = []
    w = hot.get("weekly")
    if w:
        hot_f.append({"text": f"U.S. hotels, week ending {w['week_ending']}: RevPAR ${w['revpar']:.2f} ({w['revpar_yoy']:+.1f}% y/y), "
                              f"occupancy {w['occupancy']:.1f}%, ADR ${w['adr']:.2f}."})
    t = hot.get("tsa")
    if t and t.get("avg7"):
        hot_f.append({"text": f"TSA screenings, 7-day average: {t['avg7'] / 1e6:.2f} million"
                              + (f" ({t['avg7_vs_prior_week_pct']:+.1f}% vs prior week)." if t.get("avg7_vs_prior_week_pct") is not None else ".")})
    for p in hot.get("pipeline", [])[:1]:
        if p.get("luxury", {}).get("note"):
            hot_f.append({"text": f"Luxury hotel pipeline ({p['period']}): {p['luxury']['projects']} projects. {p['luxury']['note']}."})
    f["hotels"] = hot_f

    core = mk.get("core", [])
    mk_f = []
    news_items = sorted(((c["name"], n) for c in core for n in c.get("news", [])[:2]), key=lambda x: x[1].get("published") or "", reverse=True)
    mk_f += [_hl(n) for _, n in news_items[:2]]
    busy = sorted((c for c in core if (c.get("live_events") or {}).get("total_90d")), key=lambda c: -c["live_events"]["total_90d"])[:3]
    if busy:
        mk_f.append({"text": "Most live events in the next 90 days: " + ", ".join(f"{c['name'].split(',')[0]} {c['live_events']['total_90d']:,}" for c in busy) + "."})
    if (mk.get("hurricanes") or {}).get("active"):
        mk_f.insert(0, {"text": "Active tropical storms: check hurricane watch on the market cards."})
    f["markets"] = mk_f

    mets = em.get("metros", [])
    em_f = []
    if mets:
        em_f.append({"text": "Top emerging metros: " + ", ".join(f"{m['rank']}. {m['name']}" for m in mets[:3]) + "."})
        mover = max(mets, key=lambda m: m.get("rank_change") or 0)
        if (mover.get("rank_change") or 0) > 0:
            em_f.append({"text": f"Biggest riser: {mover['name']}, up {mover['rank_change']} places to #{mover['rank']}."})
    f["emerging"] = em_f

    f["news"] = [_hl(it) for it in hosp[:3]]

    scored = sorted((c for c in core if (c.get("experiences") or {}).get("score") is not None), key=lambda c: -c["experiences"]["score"])
    ex_f = []
    if scored:
        ex_f.append({"text": "Highest experiences scores: " + ", ".join(f"{c['name'].split(',')[0]} {c['experiences']['score']}" for c in scored[:3]) + "."})
    up = [(c["name"].split(",")[0], e) for c in core for e in (c.get("experiences") or {}).get("upcoming_signature", [])]
    if up:
        ex_f.append({"text": "Signature events in the next 3 months: " + "; ".join(f"{e if isinstance(e, str) else e.get('name')} ({n})" for n, e in up[:4]) + "."})
    f["experiences"] = ex_f

    # Hospitality real estate tab combines hotel performance, core markets and hotel news.
    f["hosp"] = hot_f[:1] + f["news"][:1] + mk_f[:1] + hot_f[1:] + mk_f[1:] + f["news"][1:]
    for k in ("hotels", "markets", "news"):
        f.pop(k, None)

    wl = []
    for sec in ("us_top", "world", "markets"):
        items = sorted(world.get(sec, {}).get("items", []), key=lambda it: (it.get("impact", 0), it.get("published") or ""), reverse=True)
        wl += [_hl(it) for it in items[:1]]
    f["world"] = wl
    return f


def run():
    status = Status("brief")
    news = read_json(DATA / "news.json", {}) or {}
    world = (read_json(DATA / "worldnews.json", {}) or {}).get("sections", {})

    hosp = [it for it in news.get("items", []) if HOTEL_WORDS.search(it.get("title", ""))]
    hosp.sort(key=lambda it: (_hosp_score(it), it.get("published") or ""), reverse=True)
    cre_sec = (read_json(DATA / "cre.json", {}) or {}).get("sections", {})
    cre = ([it for sec in ("top", "deals", "lending", "sectors") for it in cre_sec.get(sec, {}).get("items", [])]
           + [it for it in hosp[15:] if set(it.get("topics", [])) & {"Sales and deals", "Financing"}])
    us = world.get("us_top", {}).get("items", []) + world.get("us_economy", {}).get("items", [])
    glob = world.get("world", {}).get("items", []) + world.get("markets", {}).get("items", []) + world.get("mexico", {}).get("items", [])
    for lst in (cre, us, glob):
        lst.sort(key=lambda it: (impact_score(it.get("title", "")), it.get("published") or ""), reverse=True)

    pools = {"hospitality": hosp[:15], "cre": cre[:12], "us": us[:15], "global": glob[:15]}
    candidates, n = [], 0
    for cid, _ in CATEGORIES:
        for it in pools[cid]:
            n += 1
            candidates.append({"id": n, **_slim(it, cid)})

    facts = tab_facts(hosp)
    write_json("brief_input.json", {
        "date": today().isoformat(), "generated": now_iso(),
        "categories": [{"id": c, "label": l} for c, l in CATEGORIES],
        "key_numbers": _key_numbers(), "candidates": candidates, "tab_facts": facts,
    })

    bullets = []
    for cid, label in CATEGORIES:
        for c in [c for c in candidates if c["category"] == cid][:2]:
            bullets.append({"category": label, "headline": c["title"], "why": "", "source": c["source"],
                            "link": c["link"], "image": c.get("image"), "candidate_id": c["id"]})
    existing = read_json(DATA / "brief.json", {}) or {}
    if existing.get("generator") == "claude" and existing.get("date") == today().isoformat():
        fallback = {k: v[:3] for k, v in facts.items()}
        existing["bulletins"] = {**fallback, **(existing.get("bulletins") or {})}
        write_json("brief.json", existing)
        status.ok("Daily brief", "kept today's AI brief")
    else:
        write_json("brief.json", {"date": today().isoformat(), "generated": now_iso(),
                                  "generator": "ranked headlines (AI brief pending)", "bullets": bullets,
                                  "bulletins": {k: v[:3] for k, v in facts.items()}})
        status.ok("Daily brief", f"{len(candidates)} candidates, fallback written")
    return status


if __name__ == "__main__":
    print(run().as_dict())
