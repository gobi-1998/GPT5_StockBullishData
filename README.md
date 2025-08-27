
# Stock Movers Dashboard (Playwright scrapers)

This repository implements a FastAPI backend + Playwright-based scrapers for reliable scraping of top **gainers** and **losers** from Yahoo Finance and NSE (India).
It also includes a simple frontend (single `index.html`) that polls the backend every minute and shows Top 5 gainers & losers with news + sentiment.

## Contents
- `backend/main.py` — FastAPI app that starts a background refresh loop and serves `/gainers`, `/losers`, `/all` endpoints. It calls the Playwright scrapers to fetch reliable data.
- `scripts/scrape_yahoo.py` — Playwright script that scrapes Yahoo Finance gainers/losers and prints JSON to stdout.
- `scripts/scrape_nse.py` — Playwright script for NSE top movers (best-effort; NSE site is dynamic and sometimes requires specific headers).
- `frontend/index.html` — Simple frontend that polls the backend.
- `requirements.txt` — Python requirements.

## Setup (local)

1. Create virtualenv and install deps:
   ```bash
   python -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

2. Install Playwright browsers (required):
   ```bash
   playwright install
   ```

3. Run the backend (it will launch Playwright scripts in a subprocess as part of its refresh loop):
   ```bash
   export REFRESH_INTERVAL=60
   uvicorn backend.main:app --reload --port 8000
   ```

4. Open `frontend/index.html` in the browser (or serve it via `npx serve`) and point it to `http://localhost:8000`.

## Notes
- Playwright is used for reliability (handles dynamic pages) but requires installing browser binaries via `playwright install`.
- The scrapers write JSON to stdout; the backend captures and parses it. This keeps the scraper scripts decoupled and easy to test independently.
- If you prefer, the Playwright logic can be embedded into the backend directly (async), but subprocess approach is simpler for debugging.
