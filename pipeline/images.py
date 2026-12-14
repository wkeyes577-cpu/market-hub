"""Market header photos from Wikimedia Commons, kept only if taken within 2 years of this refresh."""
from __future__ import annotations

import re
from datetime import date, timedelta

from common import DATA, Status, get, load_config, read_json, today, write_json

API = "https://commons.wikimedia.org/w/api.php"


def _strip(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def _taken(meta) -> date | None:
    raw = (meta.get("DateTimeOriginal") or {}).get("value", "")
    m = re.search(r"(20\d{2})[-:](\d{2})[-:](\d{2})", raw)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def find_photo(query: str, cutoff: date):
    r = get(API, params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"filetype:bitmap {query}", "gsrlimit": 40,
        "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 1200,
    })
    pages = sorted((r.json().get("query", {}).get("pages", {}) or {}).values(), key=lambda p: p.get("index", 999))
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        taken = _taken(meta)
        if not taken or taken < cutoff:
            continue
        if ii.get("width", 0) < 1400 or ii.get("width", 0) < ii.get("height", 1) * 1.2:
            continue  # want large landscape photos
        lic = (meta.get("LicenseShortName") or {}).get("value", "")
        if not lic:
            continue
        return {"url": ii.get("thumburl") or ii.get("url"), "page": ii.get("descriptionurl"),
                "taken": taken.isoformat(), "credit": _strip((meta.get("Artist") or {}).get("value", ""))[:80],
                "license": lic, "title": p.get("title", "").replace("File:", "")}
    return None


def run():
    status = Status("images")
    cfg = load_config("markets.json")
    cutoff = today() - timedelta(days=730)
    old = (read_json(DATA / "images.json", {}) or {}).get("markets", {})
    out = {}
    for m in cfg["core"] + cfg["watch"]:
        prev = old.get(m["id"])
        # Re-search weekly, or sooner if the cached photo has aged out of the 2-year window.
        if prev and prev.get("taken", "") >= cutoff.isoformat() and prev.get("checked", "") >= (today() - timedelta(days=7)).isoformat():
            out[m["id"]] = prev
            continue
        try:
            photo = find_photo(m["photo_query"], cutoff)
            if photo:
                photo["checked"] = today().isoformat()
                out[m["id"]] = photo
                status.ok(f"Photo {m['name']}", photo["taken"])
            else:
                status.ok(f"Photo {m['name']}", "no current photo; colored panel shown")
        except Exception as e:  # noqa: BLE001
            status.fail(f"Photo {m['name']}", e)
            if prev and prev.get("taken", "") >= cutoff.isoformat():
                out[m["id"]] = prev
    write_json("images.json", {"cutoff": cutoff.isoformat(), "markets": out})
    return status


if __name__ == "__main__":
    print(run().as_dict())
