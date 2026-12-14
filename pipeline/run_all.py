"""Run every data module; one failure never stops the others."""
from __future__ import annotations

import shutil
import sys
import traceback

import brands
import brief
import economy
import cre
import emerging
import hotels
import images
import markets
import news
import worldnews
from common import CONFIG, DATA, now_iso, write_json

MODULES = [("news", news), ("worldnews", worldnews), ("economy", economy), ("cre", cre), ("hotels", hotels),
           ("brands", brands), ("markets", markets), ("images", images), ("emerging", emerging),
           ("brief", brief)]


def main(only: list[str]):
    sections = []
    for name, mod in MODULES:
        if only and name not in only:
            continue
        print(f"== {name}")
        try:
            sections.append(mod.run().as_dict())
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            sections.append({"section": name, "items": [{"source": name, "ok": False, "detail": f"crashed: {e}"[:200]}]})
    # Hand-entered files the page also shows
    DATA.mkdir(parents=True, exist_ok=True)
    shutil.copy(CONFIG / "manual" / "listings.csv", DATA / "listings.csv")
    # Keep the last status of modules not run this time (partial runs)
    from common import read_json
    prev = (read_json(DATA / "status.json", {}) or {}).get("sections", [])
    ran = {s["section"] for s in sections}
    sections = [s for s in prev if s["section"] not in ran and s["section"] in dict(MODULES)] + sections
    write_json("status.json", {"updated": now_iso(), "sections": sections})
    bad = sum(1 for s in sections for i in s["items"] if not i["ok"])
    good = sum(1 for s in sections for i in s["items"] if i["ok"])
    print(f"done: {good} sources ok, {bad} failed")


if __name__ == "__main__":
    main(sys.argv[1:])
