"""Brand quotes (Stooq, checked against Yahoo Finance) and latest SEC filings."""
from __future__ import annotations

from datetime import datetime, timezone

from common import Status, agree, get, load_config, read_csv_text, write_json


def stooq(symbol: str):
    r = get("https://stooq.com/q/d/l/", params={"s": symbol, "i": "d"}, browser=True)
    rows = [x for x in read_csv_text(r.text) if x.get("Close")]
    if len(rows) < 2:
        raise ValueError("no rows")
    closes = [(x["Date"], float(x["Close"])) for x in rows]
    return closes


def yahoo(symbol: str):
    r = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}", params={"range": "1mo", "interval": "1d"}, browser=True)
    res = r.json()["chart"]["result"][0]
    ts = res["timestamp"]
    closes = res["indicators"]["quote"][0]["close"]
    return {datetime.fromtimestamp(t, tz=timezone.utc).date().isoformat(): c for t, c in zip(ts, closes) if c is not None}


def sec_filings(cik: str):
    r = get(f"https://data.sec.gov/submissions/CIK{cik}.json")
    rec = r.json()["filings"]["recent"]
    out = []
    for form, d, acc, doc in zip(rec["form"], rec["filingDate"], rec["accessionNumber"], rec["primaryDocument"]):
        if form in ("10-Q", "10-K", "8-K"):
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"
            out.append({"form": form, "date": d, "url": url})
        if len(out) >= 4:
            break
    return out


def run():
    status = Status("brands")
    cfg = load_config("brands.json")
    out = []
    for b in cfg["major"]:
        row = {"id": b["id"], "name": b["name"], "ticker": b["ticker"]}
        closes = None
        try:
            closes = stooq(b["stooq"])
            status.ok(f"Stooq {b['ticker']}")
        except Exception as e:  # noqa: BLE001
            status.fail(f"Stooq {b['ticker']}", e)
        ycl = None
        try:
            ycl = yahoo(b["yahoo"])
            status.ok(f"Yahoo {b['ticker']}")
        except Exception as e:  # noqa: BLE001
            status.fail(f"Yahoo {b['ticker']}", e)
        if not closes and ycl:  # fall back to the check source
            closes = sorted(ycl.items())
            row["primary_source"] = "Yahoo Finance"
        if closes:
            last_d, last = closes[-1]
            prev = closes[-2][1]
            year_start = [c for d, c in closes if d < f"{last_d[:4]}-01-01"]
            row.update({
                "date": last_d, "close": round(last, 2),
                "chg_1d_pct": round((last / prev - 1) * 100, 2),
                "chg_ytd_pct": round((last / year_start[-1] - 1) * 100, 1) if year_start else None,
                "history": [[d, round(c, 2)] for d, c in closes[-130:]],
            })
            row.setdefault("primary_source", "Stooq")
            if ycl and row["primary_source"] == "Stooq":
                row["check"] = {"source": "Yahoo Finance", "value": ycl.get(last_d),
                                "status": agree(last, ycl.get(last_d), tol_pct=0.5)}
        if b.get("cik"):
            try:
                row["filings"] = sec_filings(b["cik"])
                status.ok(f"SEC {b['ticker']}")
            except Exception as e:  # noqa: BLE001
                status.fail(f"SEC {b['ticker']}", e)
        out.append(row)
    write_json("brands.json", {"major": out, "luxury_watch": cfg["luxury_watch"]})
    return status


if __name__ == "__main__":
    print(run().as_dict())
