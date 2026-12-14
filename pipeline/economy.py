"""Economy tab: FRED series with cross-checks against the original publishers."""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from common import Status, agree, get, post_json, read_csv_text, today, write_json

FRED_KEY = os.environ.get("FRED_API_KEY", "").strip()
BLS_KEY = os.environ.get("BLS_API_KEY", "").strip()


def fred_series(series_id: str, start: str) -> list[tuple[str, float]]:
    """Observations as (YYYY-MM-DD, value). Uses the API when a key is set, else the public CSV."""
    if FRED_KEY:
        r = get(
            "https://api.stlouisfed.org/fred/series/observations",
            params={
                "series_id": series_id,
                "api_key": FRED_KEY,
                "file_type": "json",
                "observation_start": start,
            },
        )
        rows = r.json().get("observations", [])
        out = [(o["date"], float(o["value"])) for o in rows if o["value"] not in (".", "")]
    else:
        r = get(
            "https://fred.stlouisfed.org/graph/fredgraph.csv",
            params={"id": series_id, "cosd": start},
            timeout=45,
        )
        rows = read_csv_text(r.text)
        out = []
        for row in rows:
            vals = list(row.values())
            if len(vals) < 2 or vals[1] in (".", "", None):
                continue
            out.append((vals[0], float(vals[1])))
    if not out:
        raise ValueError(f"no observations for {series_id}")
    return out


# ---------- cross-check sources ----------

_curve: dict[str, dict[str, float]] = {}


def treasury_curve(col: str) -> dict[str, float]:
    """Daily par yields from the U.S. Treasury for one tenor column ('2 Yr', '10 Yr', ...)."""
    if not _curve:
        yr = today().year
        for y in (yr, yr - 1) if today().month == 1 else (yr,):
            url = (
                "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                f"daily-treasury-rates.csv/{y}/all"
            )
            r = get(url, params={"type": "daily_treasury_yield_curve", "field_tdr_date_value": y, "page": "", "_format": "csv"}, browser=True)
            for row in read_csv_text(r.text):
                d = datetime.strptime(row["Date"], "%m/%d/%Y").date().isoformat()
                _curve[d] = {k: float(v) for k, v in row.items() if k != "Date" and v not in ("", None, "N/A")}
    return {d: v[col] for d, v in _curve.items() if col in v}


def next_fomc() -> dict | None:
    """Next scheduled FOMC meeting from the Federal Reserve calendar page."""
    import re
    r = get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", browser=True)
    html = r.text
    months = "January|February|March|April|May|June|July|August|September|October|November|December"
    out = []
    for ym in re.finditer(r"(20\d\d) FOMC Meetings", html):
        year = int(ym.group(1))
        nxt = re.search(r"20\d\d FOMC Meetings", html[ym.end():])
        block = html[ym.end(): ym.end() + (nxt.start() if nxt else len(html))]
        for m in re.finditer(rf"fomc-meeting__month[^>]*>\s*<strong>\s*({months})(?:/({months}))?\s*</strong>.*?"
                             r"fomc-meeting__date[^>]*>\s*(\d{1,2})(?:-(\d{1,2}))?", block, re.S):
            m1, m2, d1, d2 = m.groups()
            end_month = m2 or m1
            mi = datetime.strptime(end_month, "%B").month
            try:
                end = datetime(year, mi, int(d2 or d1)).date()
            except ValueError:
                continue
            out.append({"label": f"{m1[:3]} {d1}" + (f"-{d2}" if d2 and not m2 else (f" - {m2[:3]} {d2}" if m2 else "")) + f", {year}",
                        "end": end.isoformat()})
    upcoming = sorted((x for x in out if x["end"] >= today().isoformat()), key=lambda x: x["end"])
    return upcoming[0] if upcoming else None


def nyfed(kind: str) -> dict[str, float]:
    path = {"sofr": "secured/sofr", "effr": "unsecured/effr"}[kind]
    r = get(f"https://markets.newyorkfed.org/api/rates/{path}/last/10.json")
    return {x["effectiveDate"]: float(x["percentRate"]) for x in r.json().get("refRates", [])}


def stooq_close(symbol: str) -> dict[str, float]:
    r = get("https://stooq.com/q/d/l/", params={"s": symbol, "i": "d"}, browser=True)
    rows = read_csv_text(r.text)
    return {row["Date"]: float(row["Close"]) for row in rows[-30:] if row.get("Close")}


_bls_cache: dict[str, dict[str, float]] = {}


def bls_series(ids: list[str]) -> dict[str, dict[str, float]]:
    """Return {series_id: {YYYY-MM-01: value}} from the BLS API (one request)."""
    need = [i for i in ids if i not in _bls_cache]
    if need:
        payload = {"seriesid": need, "startyear": str(today().year - 2), "endyear": str(today().year)}
        if BLS_KEY:
            payload["registrationkey"] = BLS_KEY
        js = post_json("https://api.bls.gov/publicAPI/v2/timeseries/data/", payload)
        if js.get("status") != "REQUEST_SUCCEEDED":
            raise ValueError("BLS: " + "; ".join(js.get("message", []))[:200])
        for s in js["Results"]["series"]:
            vals = {}
            for o in s["data"]:
                if not o["period"].startswith("M") or o["period"] == "M13":
                    continue
                try:
                    vals[f"{o['year']}-{o['period'][1:]}-01"] = float(o["value"])
                except ValueError:
                    continue
            _bls_cache[s["seriesID"]] = vals
    return {i: _bls_cache.get(i, {}) for i in ids}


def frankfurter_mxn() -> dict[str, float]:
    start = (today() - timedelta(days=14)).isoformat()
    r = get(f"https://api.frankfurter.app/{start}..", params={"from": "USD", "to": "MXN"})
    return {d: v["MXN"] for d, v in r.json().get("rates", {}).items()}


# ---------- indicator definitions ----------

INDICATORS = [
    {"id": "DGS2", "group": "rates", "name": "2-year Treasury yield", "why": "Market's read on the Fed path", "unit": "%", "freq": "Daily",
     "change": "bp_1w", "check": "treasury:2 Yr"},
    {"id": "DGS5", "group": "rates", "name": "5-year Treasury yield", "why": "Benchmark for 5-year fixed hotel loans", "unit": "%", "freq": "Daily",
     "change": "bp_1w", "check": "treasury:5 Yr"},
    {"id": "DGS10", "group": "rates", "name": "10-year Treasury yield", "why": "Base for cap rates and loan pricing", "unit": "%", "freq": "Daily",
     "change": "bp_1w", "check": "treasury:10 Yr"},
    {"id": "DGS30", "group": "rates", "name": "30-year Treasury yield", "why": "Long-term cost of capital", "unit": "%", "freq": "Daily",
     "change": "bp_1w", "check": "treasury:30 Yr"},
    {"id": "T10Y2Y", "group": "rates", "name": "Yield curve (10-year minus 2-year)", "why": "Below zero has often come before recessions", "unit": "pp", "freq": "Daily",
     "change": "bp_1w", "check": None},
    {"id": "DPRIME", "group": "rates", "name": "Bank prime loan rate", "why": "Base for many bank and bridge loans", "unit": "%", "freq": "Daily",
     "change": "bp_1m", "check": "prime_rule"},
    {"id": "MORTGAGE30US", "group": "rates", "name": "30-year mortgage rate (Freddie Mac)", "why": "Housing demand and consumer wealth", "unit": "%", "freq": "Weekly",
     "change": "bp_1w", "check": None},
    {"id": "SOFR", "group": "rates", "name": "SOFR", "why": "Floating-rate hotel debt cost", "unit": "%", "freq": "Daily",
     "change": "bp_1w", "check": "nyfed_sofr"},
    {"id": "DFF", "group": "rates", "name": "Effective fed funds rate", "why": "Policy rate", "unit": "%", "freq": "Daily",
     "change": "bp_1m", "check": "nyfed_effr"},
    {"id": "BAMLH0A0HYM2", "name": "High-yield credit spread", "why": "Lender risk appetite", "unit": "%", "freq": "Daily",
     "change": "bp_1w", "check": None},
    {"id": "SP500", "name": "S&P 500", "why": "Wealth effect for upper-income travelers", "unit": "index", "freq": "Daily",
     "change": "pct_1w", "check": "yahoo_spx"},
    {"id": "CPIAUCSL", "name": "CPI, headline", "why": "Inflation and rate path", "unit": "% y/y", "freq": "Monthly",
     "transform": "yoy", "check": "bls:CUSR0000SA0"},
    {"id": "CPILFESL", "name": "CPI, core", "why": "Underlying inflation", "unit": "% y/y", "freq": "Monthly",
     "transform": "yoy", "check": "bls:CUSR0000SA0L1E"},
    {"id": "CUSR0000SEHB", "name": "CPI: lodging away from home", "why": "Hotel room price inflation", "unit": "% y/y", "freq": "Monthly",
     "transform": "yoy", "check": "bls:CUSR0000SEHB"},
    {"id": "PAYEMS", "name": "Nonfarm payrolls, monthly change", "why": "Overall jobs health", "unit": "k jobs", "freq": "Monthly",
     "transform": "diff", "check": "bls:CES0000000001"},
    {"id": "UNRATE", "name": "Unemployment rate", "why": "Labor market slack", "unit": "%", "freq": "Monthly",
     "change": "pp_1", "check": "bls:LNS14000000"},
    {"id": "USLAH", "name": "Leisure and hospitality jobs", "why": "Hotel labor supply and cost", "unit": "k jobs", "freq": "Monthly",
     "change": "yoy_pct", "check": "bls:CES7000000001"},
    {"id": "UMCSENT", "name": "Consumer sentiment (University of Michigan)", "why": "Travel spending intent", "unit": "index", "freq": "Monthly",
     "change": "diff_1", "check": None},
    {"id": "A191RL1Q225SBEA", "name": "Real GDP growth", "why": "Overall growth", "unit": "% ann.", "freq": "Quarterly",
     "change": None, "check": "gdpnow"},
    {"id": "DEXMXUS", "name": "Mexican pesos per U.S. dollar", "why": "Mexico markets: dollar buying power", "unit": "MXN", "freq": "Daily",
     "change": "pct_1w", "check": "frankfurter"},
]


def _transform(obs, how):
    if how == "yoy":
        by = dict(obs)
        out = []
        for d, v in obs:
            y = f"{int(d[:4]) - 1}{d[4:]}"
            if y in by:
                out.append((d, (v / by[y] - 1) * 100))
        return out
    if how == "diff":
        return [(obs[i][0], obs[i][1] - obs[i - 1][1]) for i in range(1, len(obs))]
    return obs


def _value_n_back(obs, days):
    target = (datetime.fromisoformat(obs[-1][0]) - timedelta(days=days)).date().isoformat()
    prior = [v for d, v in obs if d <= target]
    return prior[-1] if prior else None


def _change(obs, kind):
    if not kind or len(obs) < 2:
        return None
    last = obs[-1][1]
    if kind == "bp_1w":
        p = _value_n_back(obs, 7)
        return None if p is None else {"label": "1-week change", "value": round((last - p) * 100), "unit": "bp"}
    if kind == "bp_1m":
        p = _value_n_back(obs, 30)
        return None if p is None else {"label": "1-month change", "value": round((last - p) * 100), "unit": "bp"}
    if kind == "pct_1w":
        p = _value_n_back(obs, 7)
        return None if not p else {"label": "1-week change", "value": round((last / p - 1) * 100, 2), "unit": "%"}
    if kind == "pp_1":
        return {"label": "vs prior month", "value": round(last - obs[-2][1], 2), "unit": "pp"}
    if kind == "diff_1":
        return {"label": "vs prior month", "value": round(last - obs[-2][1], 1), "unit": "pts"}
    if kind == "yoy_pct":
        p = _value_n_back(obs, 365)
        return None if not p else {"label": "year over year", "value": round((last / p - 1) * 100, 2), "unit": "%"}
    return None


def _check(ind, raw_obs, status: Status):
    kind = ind.get("check")
    if not kind:
        return {"status": "none", "source": None}
    last_d, last_v = raw_obs[-1]
    try:
        if kind.startswith("treasury"):
            other = treasury_curve(kind.split(":", 1)[1] if ":" in kind else "10 Yr")
            v = other.get(last_d)
            return {"source": "U.S. Treasury daily par yield curve", "date": last_d, "value": v,
                    "status": agree(last_v, v, tol_abs=0.02)}
        if kind in ("nyfed_sofr", "nyfed_effr"):
            other = nyfed(kind.split("_")[1])
            v = other.get(last_d)
            return {"source": "New York Fed", "date": last_d, "value": v, "status": agree(last_v, v, tol_abs=0.01)}
        if kind == "yahoo_spx":
            from brands import yahoo
            other = yahoo("^GSPC")
            v = other.get(last_d)
            return {"source": "Yahoo Finance", "date": last_d, "value": v, "status": agree(last_v, v, tol_pct=0.2)}
        if kind.startswith("bls:"):
            sid = kind.split(":", 1)[1]
            other = bls_series([sid])[sid]
            v = other.get(last_d)
            return {"source": "BLS (original publisher)", "date": last_d, "value": v,
                    "status": agree(last_v, v, tol_pct=0.05)}
        if kind == "prime_rule":
            up = fred_series("DFEDTARU", (today() - timedelta(days=60)).isoformat())
            v = round(up[-1][1] + 3, 2)
            return {"source": "Fed funds target upper bound + 3 (standard prime rule)", "date": up[-1][0], "value": v,
                    "status": agree(last_v, v, tol_abs=0.01)}
        if kind == "gdpnow":
            now = fred_series("GDPNOW", (today() - timedelta(days=200)).isoformat())
            return {"source": "Atlanta Fed GDPNow (current-quarter estimate)", "date": now[-1][0], "value": round(now[-1][1], 2),
                    "status": "independent"}
        if kind == "frankfurter":
            other = frankfurter_mxn()
            v = other.get(last_d)
            if v is None and other:
                v = other[max(other)]
            return {"source": "European Central Bank reference rate (Frankfurter)", "date": last_d, "value": v,
                    "status": agree(last_v, v, tol_pct=1.5)}
    except Exception as e:  # noqa: BLE001
        status.fail(f"check {kind}", e)
        return {"source": kind, "status": "unchecked", "error": str(e)[:120]}
    return {"status": "none"}


def build_indicator(ind, start, status):
    """Fetch one FRED series, transform it, and cross-check it. Returns the page record."""
    base = {k: ind.get(k) for k in ("id", "group", "name", "why", "unit", "freq")}
    try:
        raw = fred_series(ind["id"], start)
    except Exception as e:  # noqa: BLE001
        status.fail(f"FRED {ind['id']}", e)
        return {**base, "error": str(e)[:160]}
    obs = _transform(raw, ind.get("transform"))
    change = _change(obs, ind.get("change"))
    if ind.get("transform") in ("yoy",) and len(obs) >= 2:
        change = {"label": "vs prior month", "value": round(obs[-1][1] - obs[-2][1], 2), "unit": "pp"}
    if ind.get("transform") == "diff":
        change = {"label": "3-month average", "value": round(sum(v for _, v in obs[-3:]) / 3), "unit": "k"}
    check = _check(ind, raw, status)
    hist = obs[-520:]
    if ind["freq"] == "Daily":  # thin long daily series to weekly points
        hist = hist[::5] + ([hist[-1]] if hist and hist[-1] != hist[::5][-1] else [])
    status.ok(f"FRED {ind['id']}")
    return {**base,
            "latest": {"date": obs[-1][0], "value": round(obs[-1][1], 3)},
            "change": change,
            "history": [[d, round(v, 3)] for d, v in hist[-104:]],
            "check": check,
            "source": ind.get("source_name", "FRED"),
            "source_url": f"https://fred.stlouisfed.org/series/{ind['id']}"}


def run():
    status = Status("economy")
    start = (today() - timedelta(days=3 * 365)).isoformat()
    # Prefetch all BLS check series in one request to stay inside the free daily limit.
    try:
        bls_series([i["check"].split(":", 1)[1] for i in INDICATORS if (i.get("check") or "").startswith("bls:")])
        status.ok("BLS API")
    except Exception as e:  # noqa: BLE001
        status.fail("BLS API", e)

    out = [build_indicator(ind, start, status) for ind in INDICATORS]
    fed = {"id": "FEDTARGET", "group": "rates", "name": "Fed funds target range", "why": "The Fed's policy rate", "freq": "On change"}
    try:
        lo = fred_series("DFEDTARL", start)
        hi = fred_series("DFEDTARU", start)
        fed.update({"range": [lo[-1][1], hi[-1][1]], "latest": {"date": hi[-1][0], "value": hi[-1][1]},
                    "last_move": next((d for (d, v), (_, p) in zip(reversed(hi), reversed(hi[:-1])) if v != p), None),
                    "source": "FRED", "source_url": "https://fred.stlouisfed.org/series/DFEDTARU"})
        status.ok("FRED target range")
    except Exception as e:  # noqa: BLE001
        status.fail("FRED target range", e)
    try:
        fed["next_meeting"] = next_fomc()
        status.ok("Fed meeting calendar", (fed["next_meeting"] or {}).get("label", "none listed"))
    except Exception as e:  # noqa: BLE001
        status.fail("Fed meeting calendar", e)
    out.insert(0, fed)
    write_json("economy.json", {"indicators": out})
    return status


if __name__ == "__main__":
    print(run().as_dict())
