````markdown
# GPT5_StockBullishData

A small private tool that scrapes the NSE site for **Top Gainers** and **Most Active (Volume)** equities, merges the data into bullish candidates, and shows them in a relaxing dashboard in your browser.  

This project was built because all official NSE/third-party APIs are either costly or restricted.  
By scraping directly from NSE’s own site, we can run updates every few minutes and still apply our own bullish logic — without vendor limits.  

---

## 📂 Components

### `scripts/scrape_nse_playwright.py`
- **Playwright async scraper.**
- Visits NSE Top Gainers and Most Active pages.  
- Normalizes messy headers (`%Chg`, `VOLUME\n(Shares)`, etc.), parses numbers, and fills Volume either from page data or by estimating via:  

  ```python
  estimated_volume = round(ValueLakh * 100000 / LTP)
````

* **Exposes:**

  ```python
  async def get_nse_data(headless: bool = True) -> dict
  ```

* **Returns:**

  ```json
  { 
    "gainers": {...}, 
    "volumes": {...}, 
    "bullish": [...] 
  }
  ```

---

### `scripts/api_server.py`

* **FastAPI backend** that calls `get_nse_data()` and caches results.
* On startup, runs one **visible scrape** (Chromium window opens so you can debug).
* Then refreshes headless every **10 minutes**.

**Endpoints:**

* `GET /bullish` → merged bullish list (UI uses this)
* `GET /gainers` → raw gainers
* `GET /volumes` → raw volumes
* `POST /refresh?visible=1` → manual refresh (visible browser run)
* `GET /status` → cache info

💡 On Windows, it’s already wired with `asyncio` loop policy so Playwright runs fine.

---

### `frontend/`

* **index.html, style.css, script.js**

* Clean, gradient-based dashboard.

* Shows cards with **Volume pill**:

  * ✅ *Actual* = green
  * ⚠️ *Estimated* = amber

* **Empty state replaced with:**

  > “Data refreshing... updates every 10 minutes”

---

## 🚀 How to Run Locally

### 1. Install dependencies

Make sure you have Python **3.10+**.

```bash
pip install --upgrade pip
pip install fastapi uvicorn playwright
python -m playwright install chromium
```

🔹 *Optional but recommended*: create a virtual environment

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate
```

---

### 2. Start the backend

```bash
python -m uvicorn scripts.api_server:app --port 8000 --loop asyncio
```

* First run opens **Chromium visibly** (so you know it’s working).
* Subsequent refreshes run **headless** in the background every 10 min.

**Backend endpoints:**

* [http://127.0.0.1:8000/bullish](http://127.0.0.1:8000/bullish)
* [http://127.0.0.1:8000/status](http://127.0.0.1:8000/status)
* [http://127.0.0.1:8000/refresh?visible=1](http://127.0.0.1:8000/refresh?visible=1)

---

### 3. Serve the frontend

**Option 1: Quick local server**

```bash
cd frontend
python -m http.server 3000
```

Open: [http://127.0.0.1:3000](http://127.0.0.1:3000)

**Option 2:** Just open `frontend/index.html` directly in your browser.
(Some browsers block `fetch` from `file://`, so a server is safer.)

---

## 🧩 Why this stack?

* **Playwright** → robust scraping even when NSE changes table headers.
* **FastAPI** → lightweight, async-first backend to cache results.
* **Vanilla JS + CSS UI** → no heavy framework, simple and refreshing.
* **Scraping > Paid APIs** → most Indian stock APIs are expensive / rate-limited.
  This approach is free, flexible, and can refresh as often as you like.

---

````

---
