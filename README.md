# Hospitality Market Hub (V1)

A daily check-in dashboard for hospitality real estate: economy, U.S. hotel performance, 10 core markets with an experiences score, emerging U.S. metros, hotel news, brands and a listings log. It uses free public data only.

## How it works

1. `.github/workflows/daily.yml` runs every morning at 5:30 AM Central (and on demand from the Actions tab).
2. `pipeline/run_all.py` pulls each source, cross-checks it against a second source where one exists, and writes JSON to `site/data/`.
3. `site/` is a static page that reads those files. Every figure shows its source, its date and a check flag.

## Secrets (Settings > Secrets and variables > Actions)

| Name | Needed for |
| --- | --- |
| `FRED_API_KEY` | Economy series (falls back to FRED's public CSV without it) |
| `SEATGEEK_CLIENT_ID`, `SEATGEEK_CLIENT_SECRET` | Live event counts for the experiences score and emerging markets |
| `BLS_API_KEY` (optional) | Raises the BLS daily limit from 25 to 500 requests |

## Updating by hand

| File | When |
| --- | --- |
| `config/markets.json` | Markets, signature events (review quarterly), luxury recognition counts |
| `config/manual/listings.csv` | Each time a listing alert comes in |
| `config/manual/market_performance.json` | Monthly tourism board or tax figures |
| `config/manual/pipeline.json` | Quarterly pipeline releases |
| `config/manual/brand_quarterly.json` | Quarterly brand earnings |

## Run locally

```
pip install -r requirements.txt
cd pipeline && python run_all.py          # all modules
cd pipeline && python run_all.py economy  # one module
cd site && python -m http.server 8000      # then open http://localhost:8000
```
