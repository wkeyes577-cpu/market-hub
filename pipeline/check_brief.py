"""Checks site/data/brief.json against brief_input.json (used by the daily Claude brief task)."""
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "site" / "data"
ORDER = ["Hospitality real estate", "Commercial real estate", "U.S. news", "Global news"]

brief = json.loads((DATA / "brief.json").read_text())
inp = json.loads((DATA / "brief_input.json").read_text())
cands = {c["id"]: c for c in inp["candidates"]}
errs = []
b = brief.get("bullets", [])
if brief.get("generator") != "claude":
    errs.append("generator must be 'claude'")
if not 4 <= len(b) <= 8:
    errs.append(f"{len(b)} bullets (need 4 to 8)")
cats = [x.get("category") for x in b]
if any(c not in ORDER for c in cats):
    errs.append("unknown category label")
elif cats != sorted(cats, key=ORDER.index):
    errs.append("categories out of order")
for c in ORDER:
    if cats.count(c) != len(b) // 4:
        errs.append(f"'{c}' has {cats.count(c)} bullets (need {len(b) // 4})")
for i, x in enumerate(b, 1):
    c = cands.get(x.get("candidate_id"))
    if not c:
        errs.append(f"bullet {i}: candidate_id not found")
        continue
    for k in ("link", "source", "image"):
        if x.get(k) != c.get(k):
            errs.append(f"bullet {i}: {k} differs from candidate")
    if not (x.get("headline") or "").strip() or not (x.get("why") or "").strip():
        errs.append(f"bullet {i}: headline and why are required")
links = {x.get("link") for v in inp.get("tab_facts", {}).values() for x in v} | {c.get("link") for c in cands.values()}
for tab, items in (brief.get("bulletins") or {}).items():
    if tab not in inp.get("tab_facts", {}):
        errs.append(f"bulletin tab '{tab}' is not in tab_facts")
    if not 1 <= len(items) <= 3:
        errs.append(f"bulletin '{tab}': {len(items)} items (need 1 to 3)")
    for x in items:
        if not (x.get("text") or "").strip():
            errs.append(f"bulletin '{tab}': empty text")
        if x.get("link") and x["link"] not in links:
            errs.append(f"bulletin '{tab}': link not from the inputs")
if not brief.get("bulletins"):
    errs.append("bulletins missing")
print("\n".join(errs) or "brief.json OK")
sys.exit(1 if errs else 0)
