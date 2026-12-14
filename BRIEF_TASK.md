# Daily brief task (scheduled Claude task)

Runs every day at about 6:00 AM Central (12:00 UTC), after the 5:30 AM data refresh.

## Steps
1. `git pull` on `main`. Read `site/data/brief_input.json`. If its `date` is not today (Central time),
   the data refresh has not finished: wait a few minutes and pull again (up to 30 minutes), then use what is there.
2. Pick 4 to 8 stories from `candidates`, ranked by impact on daily life and real estate markets.
   - Order: Hospitality real estate, Commercial real estate, U.S. news, Global news.
   - Default 2 per category (8 total). On a slow day use 1 per category (4 total). Keep the four categories equal.
   - Skip duplicates (the same story from two sources), opinion pieces, and stories older than 3 days.
   - Prefer stories that touch the core markets, hotel transactions, financing, rates, travel demand.
3. Write `site/data/brief.json`:
```json
{
  "date": "YYYY-MM-DD",
  "generated": "ISO-8601 UTC timestamp",
  "generator": "claude",
  "bulletins": {"economy": [{"text": "..."}], "cre": [{"text": "...", "link": "...", "source": "..."}]},
  "bullets": [
    {"category": "Hospitality real estate", "headline": "...", "why": "...",
     "source": "...", "link": "...", "image": null, "candidate_id": 3}
  ]
}
```
   - `headline`: a short, plain rewrite of the story (12 words or fewer). Facts only from the candidate's title and summary.
   - `why`: one sentence on why it matters for a hospitality real estate investor. Numbers only from the candidate or `key_numbers`.
   - `source`, `link`, `image`: copied from the candidate unchanged. Never add an image the candidate does not have.
   - `bulletins`: for every tab in `tab_facts` (world, economy, cre, hotels, markets, emerging, news, experiences),
     2 or 3 items that say what matters most on that tab today, most important first, each 25 words or fewer.
     Use only facts from that tab's `tab_facts` (and the candidates). When an item is about a story, copy its
     `link` and `source` unchanged; otherwise give `text` only. If a tab has no facts, leave it out.
4. Run `python pipeline/check_brief.py`. Fix anything it reports.
5. Commit only `site/data/brief.json` with message `Daily brief YYYY-MM-DD` and push to `main`.
   The push redeploys the page. If the push is rejected, pull with rebase and push again.
