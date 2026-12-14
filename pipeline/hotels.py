"""Hotels and travel tab: CoStar weekly U.S. results, TSA checkpoint counts, construction pipeline."""
from __future__ import annotations

import html
import re
from datetime import date, timedelta

from common import Status, agree, get, load_config, today, write_json

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]
MON_ABBR = ["jan", "feb", "march", "april", "may", "june", "july", "aug", "sept", "oct", "nov", "dec"]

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
    # Form A: "Occupancy: 58.6% (-1.6%)"
    m = re.search(r"Occupancy:?\s*(\d{1,3}\.\d)%\s*\(([-+−–]?\d+\.\d)%\)", text, re.I)
    if m:
        out["occupancy"] = float(m.group(1))
        out["occupancy_yoy"] = float(m.group(2).replace("−", "-").replace("–", "-"))
    m = re.search(r"\(ADR\):?\s*US\$\s?([\d,]+\.\d{2})\s*\(([-+−–]?\d+\.\d)%\)", text, re.I)
    if m:
        out["adr"] = _num(m.group(1))
        out["adr_yoy"] = float(m.group(2).replace("−", "-").replace("–", "-"))
    m = re.search(r"\(RevPAR\):?\s*US\$\s?([\d,]+\.\d{2})\s*\(([-+−–]?\d+\.\d)%\)", text, re.I)
    if m:
        out["revpar"] = _num(m.group(1))
        out["revpar_yoy"] = float(m.group(2).replace("−", "-").replace("–", "-"))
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
    out["market_notes"] = [s.strip() for s in sentences
                           if "Top 25" in s or any(n in s for n in WATCH_NAMES)][:6]
    return out


def _recent_saturdays(n=4):
    d = today()
    d -= timedelta(days=(d.weekday() - 5) % 7)  # back to Saturday
    return [d - timedelta(days=7 * i) for i in range(n)]


def costar_weekly(status: Status):
    for sat in _recent_saturdays():
        slug = f"us-hotel-results-week-ending-{sat.day}-{MONTHS[sat.month - 1]}"
        for url in (
            f"https://www.costar.com/products/str-benchmark/resources/press-releases/{slug}",
            f"https://www.costar.com/en-gb/products/str-benchmark/resources/press-releases/{slug}",
        ):
            try:
                r = get(url, browser=True, retries=0)
            except Exception:  # noqa: BLE001
                continue
            text = _text(r.text)
            parsed = parse_release(text)
            if parsed.get("revpar") or parsed.get("occupancy"):
                parsed.update({"week_ending": sat.isoformat(), "url": url, "source": "CoStar weekly U.S. hotel results"})
                status.ok("CoStar weekly release", sat.isoformat())
                return parsed
    status.fail("CoStar weekly release", "no release found for the last 4 weeks")
    return None


def lodging_mag_check(week_ending: str, status: Status):
    """Lodging Magazine republishes the CoStar release; used to catch parsing errors."""
    d = date.fromisoformat(week_ending)
    slug = f"costar-u-s-hotel-results-for-week-ending-{MON_ABBR[d.month - 1]}-{d.day}"
    try:
        r = get(f"https://lodgingmagazine.com/{slug}/", browser=True, retries=0)
        parsed = parse_release(_text(r.text))
        status.ok("Lodging Magazine check")
        return parsed
    except Exception as e:  # noqa: BLE001
        status.fail("Lodging Magazine check", e)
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
    weekly = costar_weekly(status)
    if weekly:
        chk = lodging_mag_check(weekly["week_ending"], status)
        weekly["check"] = {
            "source": "Lodging Magazine (republished release)",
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
