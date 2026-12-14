"""Emerging markets: rank the 100 largest U.S. metros on growth signals. Runs monthly (or when forced)."""
from __future__ import annotations

import io
import os
import zipfile
from datetime import timedelta

from common import DATA, Status, get, read_csv_text, read_json, today, write_json
from economy import bls_series
from markets import SG_ID, sg_events

STATE_FIPS = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09", "DE": "10", "DC": "11",
    "FL": "12", "GA": "13", "HI": "15", "ID": "16", "IL": "17", "IN": "18", "IA": "19", "KS": "20", "KY": "21",
    "LA": "22", "ME": "23", "MD": "24", "MA": "25", "MI": "26", "MN": "27", "MS": "28", "MO": "29", "MT": "30",
    "NE": "31", "NV": "32", "NH": "33", "NJ": "34", "NM": "35", "NY": "36", "NC": "37", "ND": "38", "OH": "39",
    "OK": "40", "OR": "41", "PA": "42", "RI": "44", "SC": "45", "SD": "46", "TN": "47", "TX": "48", "UT": "49",
    "VT": "50", "VA": "51", "WA": "53", "WV": "54", "WI": "55", "WY": "56", "PR": "72",
}

WEIGHTS = {"job_growth": 30, "leisure_job_growth": 15, "pop_growth": 25, "migration": 10, "events_per_100k": 20}
RESORT_HINTS = ["Naples", "Kahului", "Myrtle Beach", "Cape Coral", "Barnstable", "Ocean City", "Panama City", "Crestview"]


def census_population(status: Status):
    for vint, span in ((2025, "2020-2025"), (2024, "2020-2024")):
        url = f"https://www2.census.gov/programs-surveys/popest/datasets/{span}/metro/totals/cbsa-est{vint}-alldata.csv"
        try:
            r = get(url, retries=0, timeout=40)
        except Exception:  # noqa: BLE001
            continue
        rows = read_csv_text(r.content.decode("latin-1"))
        metros = []
        for row in rows:
            if row.get("LSAD") != "Metropolitan Statistical Area":
                continue
            pop, prev = int(row[f"POPESTIMATE{vint}"]), int(row[f"POPESTIMATE{vint - 1}"])
            mig = int(row.get(f"NETMIG{vint}") or 0)
            metros.append({"cbsa": row["CBSA"], "name": row["NAME"], "pop": pop,
                           "pop_growth": (pop / prev - 1) * 100, "migration": mig / prev * 1000})
        status.ok("Census population estimates", f"vintage {vint}")
        return sorted(metros, key=lambda m: -m["pop"])[:100]
    raise RuntimeError("Census metro population file not found")


def gazetteer(status: Status):
    for y in (today().year, today().year - 1, today().year - 2):
        url = f"https://www2.census.gov/geo/docs/maps-data/data/gazetteer/{y}_Gazetteer/{y}_Gaz_cbsa_national.zip"
        try:
            r = get(url, retries=0, timeout=40)
        except Exception:  # noqa: BLE001
            continue
        z = zipfile.ZipFile(io.BytesIO(r.content))
        text = z.read(z.namelist()[0]).decode("latin-1")
        out = {}
        lines = text.splitlines()
        head = [h.strip().lstrip("\ufeff") for h in lines[0].split("\t")]
        for line in lines[1:]:
            parts = dict(zip(head, [p.strip() for p in line.split("\t")]))
            lat_k = next(k for k in parts if "LAT" in k.upper())
            lon_k = next(k for k in parts if "LONG" in k.upper() or k.upper().endswith("LON"))
            try:
                out[parts["GEOID"]] = (float(parts[lat_k]), float(parts[lon_k]))
            except ValueError:
                continue
        status.ok("Census gazetteer", str(y))
        return out
    status.fail("Census gazetteer", "not found")
    return {}


def _pct_rank(values: dict):
    vals = sorted(v for v in values.values() if v is not None)
    if not vals:
        return {}
    return {k: (None if v is None else 100 * sum(1 for x in vals if x <= v) / len(vals)) for k, v in values.items()}


def run(force: bool = False):
    status = Status("emerging")
    existing = read_json(DATA / "emerging.json")
    if existing and not force and today().day != 1 and not os.environ.get("FORCE_EMERGING"):
        status.ok("Emerging markets", f"kept ranking from {existing.get('as_of')}; refreshes on the 1st")
        return status
    try:
        metros = census_population(status)
    except Exception as e:  # noqa: BLE001
        status.fail("Census population estimates", e)
        return status
    coords = gazetteer(status)

    sid = {}
    for m in metros:
        st = m["name"].split(", ")[-1].split("-")[0]
        fips = STATE_FIPS.get(st)
        if fips:
            sid[m["cbsa"]] = (f"SMU{fips}{m['cbsa']}0000000001", f"SMU{fips}{m['cbsa']}7000000001")
    jobs = {}
    all_ids = [s for pair in sid.values() for s in pair]
    for i in range(0, len(all_ids), 50 if os.environ.get("BLS_API_KEY") else 25):
        chunk = all_ids[i:i + (50 if os.environ.get("BLS_API_KEY") else 25)]
        try:
            jobs.update(bls_series(chunk))
        except Exception as e:  # noqa: BLE001
            status.fail("BLS metro employment (emerging)", e)
            break

    def yoy(series):
        if not series:
            return None
        last = max(series)
        ly = f"{int(last[:4]) - 1}{last[4:]}"
        return (series[last] / series[ly] - 1) * 100 if ly in series else None

    t = today()
    for m in metros:
        tot, lei = sid.get(m["cbsa"], (None, None))
        m["job_growth"] = yoy(jobs.get(tot))
        m["leisure_job_growth"] = yoy(jobs.get(lei))
        m["events_90d"] = None
        if SG_ID and m["cbsa"] in coords:
            lat, lon = coords[m["cbsa"]]
            try:
                m["events_90d"] = sg_events(lat, lon, 25, t.isoformat(), (t + timedelta(days=90)).isoformat())["meta"]["total"]
            except Exception as e:  # noqa: BLE001
                status.fail(f"SeatGeek {m['name']}", e)
        m["events_per_100k"] = None if m["events_90d"] is None else m["events_90d"] / m["pop"] * 1e5
        m["resort_flag"] = any(h in m["name"] for h in RESORT_HINTS)

    ranks = {k: _pct_rank({m["cbsa"]: m.get(k) for m in metros}) for k in WEIGHTS}
    for m in metros:
        num = den = 0.0
        for k, w in WEIGHTS.items():
            s = ranks[k].get(m["cbsa"])
            if s is not None:
                num, den = num + s * w, den + w
        m["score"] = round(num / den) if den else None
        m["coverage_pct"] = round(den)
        for k in ("pop_growth", "migration", "job_growth", "leisure_job_growth", "events_per_100k"):
            if m.get(k) is not None:
                m[k] = round(m[k], 2)

    prev_rank = {x["cbsa"]: x["rank"] for x in (existing or {}).get("metros", [])}
    metros.sort(key=lambda m: -(m["score"] or -1))
    for i, m in enumerate(metros, 1):
        m["rank"] = i
        m["rank_change"] = (prev_rank[m["cbsa"]] - i) if m["cbsa"] in prev_rank else None
    write_json("emerging.json", {"as_of": t.isoformat(), "weights": WEIGHTS, "metros": metros})
    status.ok("Emerging markets", f"{len(metros)} metros ranked")
    return status


if __name__ == "__main__":
    print(run(force=True).as_dict())
