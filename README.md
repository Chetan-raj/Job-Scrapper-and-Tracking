# Runway — Remote Job Scraper & Application Tracker

A fully self-contained job-hunting dashboard. No paid APIs, no AI keys, no
logins — just Python, SQLite, and public job feeds.

## Quick start

```bash
# 1. (Optional but recommended) create a virtual environment
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the server
uvicorn main:app --reload

# 4. Open the app
#    http://127.0.0.1:8000
```

The SQLite database (`jobtracker.db`) is created automatically on first run.
Interactive API docs are available at `http://127.0.0.1:8000/docs`.

## Features

| Tab | What it does |
|---|---|
| **Job board** | Aggregated remote jobs from RemoteOK (public JSON), WeWorkRemotely (public RSS) and Hacker News jobs (public Algolia API). "Scrape now" triggers a fresh pull; filter by title, company, and date posted; sort by date or match score. |
| **Tracker** | Kanban pipeline — To Apply → Applied → Interviewing → Offer → Rejected. Add jobs manually (title, company, salary, URL, notes, date applied), drag cards between columns or use the status dropdown (works on touch devices too). Moving a card to *Applied* auto-stamps today's date if none is set. |
| **Quick save** | "Track this job" on any listing clones it into the To Apply column (with duplicate detection). |
| **Profile** | Paste your resume or skill keywords. A pure-Python, IDF-weighted keyword matcher (standard library only) scores every listing 0–100: the share of a job's *distinctive* vocabulary your resume covers. |
| **Analytics** | Chart.js dashboard — applications over time, interview-conversion rate, and a status-breakdown doughnut. |

## Error handling

Each scraper source is isolated: rate limits (HTTP 429/403), network
failures, and feed-format changes are caught per source and reported in the
UI ("remoteok: ok (95 jobs) · weworkremotely: network error …") — one bad
feed never crashes the app. Scrapes are idempotent: re-running only inserts
listings not already stored.

## Project layout

```
main.py            FastAPI app — all API routes, serves the frontend
database.py        SQLAlchemy models (scraped jobs, tracked jobs, profile)
scraper.py         RemoteOK / WeWorkRemotely / Hacker News fetchers
matcher.py         Pure-Python TF-IDF style resume match scoring
static/index.html  Entire frontend (Tailwind CDN + Chart.js + vanilla JS)
requirements.txt   fastapi, uvicorn, sqlalchemy, requests
```

## Notes

- The frontend loads Tailwind, Chart.js and fonts from CDNs, so the browser
  needs internet access; all *data* stays local in SQLite.
- RemoteOK asks that scrapers link back to the original listing — the "Open
  listing ↗" link on every card does exactly that.
- To reset everything, stop the server and delete `jobtracker.db`.
