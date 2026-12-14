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
        if i.get("latest") and i["id"] in ("DGS10", "SOFR", "SP500", "CPIAUCSL", "UNRATE", "DEXMXUS", "BAMLH0A0HYM2"):
            nums[i["name"]] = {"value": i["latest"]["value"], "unit": i["unit"], "date": i["latest"]["date"],
                               "change": i.get("change")}
    w = hot.get("weekly")
    if w:
        nums["U.S. hotel week"] = {k: w.get(k) for k in ("week_ending", "occupancy", "occupancy_yoy", "adr", "adr_yoy", "revpar", "revpar_yoy")}
    return nums


def run():
    status = Status("brief")
    news = read_json(DATA / "news.json", {}) or {}
    world = (read_json(DATA / "worldnews.json", {}) or {}).get("sections", {})

    hosp = [it for it in news.get("items", []) if HOTEL_WORDS.search(it.get("title", ""))]
    hosp.sort(key=lambda it: (_hosp_score(it), it.get("published") or ""), reverse=True)
    cre = (world.get("cre", {}).get("items", [])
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

    write_json("brief_input.json", {
        "date": today().isoformat(), "generated": now_iso(),
        "categories": [{"id": c, "label": l} for c, l in CATEGORIES],
        "key_numbers": _key_numbers(), "candidates": candidates,
    })

    bullets = []
    for cid, label in CATEGORIES:
        for c in [c for c in candidates if c["category"] == cid][:2]:
            bullets.append({"category": label, "headline": c["title"], "why": "", "source": c["source"],
                            "link": c["link"], "image": c.get("image"), "candidate_id": c["id"]})
    existing = read_json(DATA / "brief.json", {}) or {}
    if existing.get("generator") == "claude" and existing.get("date") == today().isoformat():
        status.ok("Daily brief", "kept today's AI brief")
    else:
        write_json("brief.json", {"date": today().isoformat(), "generated": now_iso(),
                                  "generator": "ranked headlines (AI brief pending)", "bullets": bullets})
        status.ok("Daily brief", f"{len(candidates)} candidates, fallback written")
    return status


if __name__ == "__main__":
    print(run().as_dict())
