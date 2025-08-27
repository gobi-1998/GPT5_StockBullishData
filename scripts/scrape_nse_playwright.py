# scripts/scrape_nse_playwright.py
"""
Playwright-based NSE scraper (robust + back-compat)
- Keeps your previous scraping + normalization logic.
- Adds a reliable fallback: if 'Volume' is missing, estimate it from ValueLakh and LTP.
- Exposes get_nse_data(headless: bool) returning {'gainers', 'volumes', 'bullish'}.
"""

import asyncio
import random
import re
from typing import Any, Dict, List, Optional, Tuple

from playwright.async_api import async_playwright, Browser, BrowserContext, Page

# ----------------------
# NSE URLs
# ----------------------
NSE_HOME    = "https://www.nseindia.com"
GAINERS_URL = "https://www.nseindia.com/market-data/top-gainers-losers#gainers"
VOLUME_URL  = "https://www.nseindia.com/market-data/most-active-equities"

# ----------------------
# Browser headers
# ----------------------
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

EXTRA_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.google.com/",
    "Upgrade-Insecure-Requests": "1",
    "DNT": "1",
    "Connection": "keep-alive",
    "Accept-Encoding": "gzip, deflate, br",
}

# ============================================================
# Helpers
# ============================================================
def _clean_num(s: Optional[str]) -> Optional[float]:
    if s is None:
        return None
    t = str(s).replace(",", "").replace("%", "").strip()
    if not t or t in {"-", "—"}:
        return None
    t = re.sub(r"[^\d.\-]", "", t)
    if t in {"", "-", ".", "-."}:
        return None
    try:
        return float(t)
    except Exception:
        return None


def _alts(*names: str) -> List[str]:
    variants = set()
    for name in names:
        if not name:
            continue
        candidates = {
            name,
            name.upper(),
            name.lower(),
            name.title(),
            name.replace("\n", " "),
            name.replace(".", ""),
            name.replace("\n", " ").replace(".", ""),
        }
        more = set()
        for c in list(candidates):
            more |= {c.upper(), c.lower(), c.title()}
        variants |= candidates | more
    return list(variants)


def _get(row: Dict[str, Any], *names: str) -> Optional[str]:
    for key in _alts(*names):
        if key in row:
            val = row.get(key)
            if val is not None and str(val).strip() != "":
                return val
    return None


def rows_to_dicts(headers: List[str], rows: List[List[str]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows:
        d: Dict[str, Any] = {}
        for i, h in enumerate(headers):
            d[h.strip()] = row[i].strip() if i < len(row) else ""
        out.append(d)
    return out

# ============================================================
# Normalizers
# ============================================================
def normalize_gainers(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        sym = _get(r, "Symbol", "SYMBOL")
        if not sym:
            continue
        clean = {
            "Symbol": sym,
            "Open": _clean_num(_get(r, "Open")),
            "High": _clean_num(_get(r, "High")),
            "Low": _clean_num(_get(r, "Low")),
            "Prev Close": _clean_num(_get(r, "Prev. Close", "Prev Close")),
            "LTP": _clean_num(_get(r, "LTP")),
            "%Chg": _clean_num(_get(r, "%chng", "%Chng", "%CHNG", "% Change", "%CHG", "%chg")),
            # Try many header variants for volume
            "Volume": _clean_num(
                _get(
                    r,
                    "Volume (Shares)",
                    "Volume\n(Shares)",
                    "Volume",
                    "Traded Qty",
                    "Traded Quantity",
                    "Qty",
                    "Quantity",
                )
            ),
            "ValueLakh": _clean_num(
                _get(r, "Value (₹ Lakhs)", "Value\n(₹ Lakhs)", "VALUE\n(₹ Lakhs)", "Traded Value (₹ Lakhs)")
            ),
        }
        out[sym] = clean
    return out


def normalize_volume(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        sym = _get(r, "Symbol", "SYMBOL")
        if not sym:
            continue
        clean = {
            "Symbol": sym,
            "Series": _get(r, "Series", "SERIES") or "",
            "Open": _clean_num(_get(r, "Open")),
            "High": _clean_num(_get(r, "High")),
            "Low": _clean_num(_get(r, "Low")),
            "Prev Close": _clean_num(_get(r, "Prev. Close", "Prev Close")),
            "LTP": _clean_num(_get(r, "LTP")),
            "%Chg": _clean_num(_get(r, "%Chng", "%chng", "%CHNG", "% Change", "%CHG", "%chg")),
            "Volume": _clean_num(
                _get(
                    r,
                    "Volume (Shares)",
                    "Volume\n(Shares)",
                    "Volume",
                    "Traded Qty",
                    "Traded Quantity",
                    "Qty",
                    "Quantity",
                )
            ),
            "ValueLakh": _clean_num(
                _get(r, "Value (₹ Lakhs)", "Value\n(₹ Lakhs)", "VALUE\n(₹ Lakhs)", "Traded Value (₹ Lakhs)")
            ),
        }
        out[sym] = clean
    return out

# ============================================================
# Bullish logic
# ============================================================
def make_bullish(
    gainers: Dict[str, Dict[str, Any]],
    volumes: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Union of symbols from both pages.
    Fill Volume from gainers OR volumes; if still missing, estimate from ValueLakh/LTP.
    """
    symbols = set(gainers.keys()) | set(volumes.keys())
    results: List[Dict[str, Any]] = []

    estimated_count = 0

    for s in symbols:
        g = gainers.get(s, {})
        v = volumes.get(s, {})

        ltp = g.get("LTP") if g.get("LTP") is not None else v.get("LTP")
        pct = g.get("%Chg") if g.get("%Chg") is not None else v.get("%Chg")
        high = g.get("High") if g.get("High") is not None else v.get("High")

        # Volume: prefer explicit Volume from either source
        vol = None
        if g.get("Volume") not in (None, "", float("nan")):
            vol = g.get("Volume")
        elif v.get("Volume") not in (None, "", float("nan")):
            vol = v.get("Volume")

        # If still missing, try estimate from ValueLakh and LTP
        if (vol in (None, "") or (isinstance(vol, float) and vol != vol)):  # check NaN
            # prefer ValueLakh from volumes (likely more accurate) then gainers
            value_lakh = v.get("ValueLakh") if v.get("ValueLakh") is not None else g.get("ValueLakh")
            if value_lakh not in (None, "") and ltp not in (None, 0):
                try:
                    # ValueLakh is in ₹ Lakhs. Convert to rupees => multiply 100,000
                    est = int(round((float(value_lakh) * 100000.0) / float(ltp)))
                    if est > 0:
                        vol = est
                        estimated_count += 1
                except Exception:
                    vol = None

        reasons = []
        if s in gainers:
            reasons.append("Gainer")
        if s in volumes:
            reasons.append("High Volume")
        if (pct is not None) and (pct >= 5):
            reasons.append("≥5%")
        if (ltp is not None) and (high is not None) and (high > 0) and (ltp >= 0.98 * high):
            reasons.append("NearDayHigh")

        results.append({
            "Symbol": s,
            "LTP": ltp,
            "%Chg": pct,
            "High": high,
            # Volume returned as integer when possible
            "Volume": int(vol) if isinstance(vol, (int, float)) and vol is not None else None,
            "ValueLakh": g.get("ValueLakh") if g.get("ValueLakh") is not None else v.get("ValueLakh"),
            "Reasons": ", ".join(reasons) if reasons else "-",
        })

    # sort: more reasons, then %Chg desc, then Volume desc
    def score(x: Dict[str, Any]):
        reason_count = 0 if x["Reasons"] == "-" else len([r.strip() for r in x["Reasons"].split(",") if r.strip()])
        pct = x.get("%Chg") if x.get("%Chg") is not None else -9999
        vol = x.get("Volume") if x.get("Volume") is not None else -9999
        return (-reason_count, -pct, -vol)

    results.sort(key=score)

    # small debug print to help you know how many volumes were estimated
    if estimated_count:
        print(f"ℹ️ Estimated Volume for {estimated_count} symbols from ValueLakh / LTP fallback.")

    return results

# ============================================================
# Playwright helpers
# ============================================================
async def new_context(browser: Browser) -> BrowserContext:
    ctx = await browser.new_context(
        user_agent=UA,
        locale="en-US",
        extra_http_headers=EXTRA_HEADERS,
        viewport={"width": 1366, "height": 900},
    )
    await ctx.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', { get: () => false });
        window.chrome = { runtime: {} };
        const originalQuery = navigator.permissions?.query;
        if (originalQuery) {
          navigator.permissions.query = (parameters) => (
              parameters.name === 'notifications'
                  ? Promise.resolve({ state: Notification.permission })
                  : originalQuery(parameters)
          );
        }
    """)
    async def _route(route, request):
        if request.resource_type in {"image", "font", "media"}:
            await route.abort()
            return
        await route.continue_()
    await ctx.route("**/*", _route)
    return ctx


async def goto_with_home_seed(page: Page, url: str, label: str) -> None:
    """Seed cookies on home, then go to the actual page with retries."""
    print(f"🔎 Loading {label} ...")
    await asyncio.sleep(random.uniform(0.4, 1.1))
    try:
        await page.goto(NSE_HOME, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(random.uniform(400, 900))
    except Exception:
        try:
            await page.goto(NSE_HOME, wait_until="networkidle", timeout=30000)
            await page.wait_for_timeout(600)
        except Exception:
            pass

    last_err = None
    for _ in range(3):
        try:
            await page.goto(url, wait_until="networkidle", timeout=40000)
            await page.wait_for_timeout(random.uniform(500, 1200))
            return
        except Exception as e:
            last_err = e
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=40000)
                await page.wait_for_timeout(600)
                return
            except Exception:
                try:
                    await page.reload(timeout=20000)
                    await page.wait_for_timeout(500)
                    return
                except Exception:
                    await asyncio.sleep(random.uniform(0.8, 1.5))
                    continue
    raise last_err if last_err else RuntimeError(f"Failed to navigate to {url}")


async def parse_visible_table(page: Page) -> Tuple[List[str], List[List[str]]]:
    table = page.locator("table.common_table:visible").first
    await table.wait_for(timeout=20000)

    header_cells = table.locator("thead tr th")
    hcount = await header_cells.count()
    headers: List[str] = []
    for i in range(hcount):
        txt = await header_cells.nth(i).inner_text()
        headers.append(txt.strip())

    rows_locator = table.locator("tbody tr:visible")
    try:
        await rows_locator.first.wait_for(state="visible", timeout=20000)
    except Exception:
        return headers, []

    rows: List[List[str]] = []
    rcount = await rows_locator.count()
    for r in range(rcount):
        tds = rows_locator.nth(r).locator("td")
        ccount = await tds.count()
        row_vals: List[str] = []
        for c in range(ccount):
            txt = await tds.nth(c).inner_text()
            row_vals.append(txt.strip())
        if any(cell.strip() for cell in row_vals):
            rows.append(row_vals)

    return headers, rows

# ============================================================
# Scrapers
# ============================================================
async def scrape_top_gainers(browser: Browser) -> Dict[str, Dict[str, Any]]:
    ctx = await new_context(browser)
    page = await ctx.new_page()
    try:
        await goto_with_home_seed(page, GAINERS_URL, "Top Gainers")
        headers, rows = await parse_visible_table(page)
        dict_rows = rows_to_dicts(headers, rows)
        return normalize_gainers(dict_rows)
    finally:
        await ctx.close()


async def scrape_most_active(browser: Browser) -> Dict[str, Dict[str, Any]]:
    ctx = await new_context(browser)
    page = await ctx.new_page()
    try:
        await goto_with_home_seed(page, VOLUME_URL, "Most Active Equities")

        try:
            await page.get_by_role("tab", name=re.compile(r"Main Board", re.I)).click(timeout=2000)
            await page.wait_for_timeout(400)
        except Exception:
            pass

        try:
            if await page.locator("text=Sort By").count() > 0:
                await page.locator("text=Volume").first.click(timeout=1500)
                await page.wait_for_timeout(400)
        except Exception:
            pass

        headers, rows = await parse_visible_table(page)
        dict_rows = rows_to_dicts(headers, rows)
        return normalize_volume(dict_rows)
    finally:
        await ctx.close()

# ============================================================
# Public API
# ============================================================
async def get_nse_data(headless: bool = True) -> Dict[str, Any]:
    launch_args = [
        "--disable-http2",
        "--disable-blink-features=AutomationControlled",
        "--no-sandbox",
        "--disable-dev-shm-usage",
    ]
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless, args=launch_args)
        try:
            gainers = {}
            volumes = {}

            try:
                gainers = await scrape_top_gainers(browser)
            except Exception as e:
                print("⚠️ scrape_top_gainers failed:", repr(e))

            try:
                volumes = await scrape_most_active(browser)
            except Exception as e:
                print("⚠️ scrape_most_active failed:", repr(e))

            bullish = make_bullish(gainers, volumes) if (gainers or volumes) else []
            return {"gainers": gainers, "volumes": volumes, "bullish": bullish}
        finally:
            await browser.close()

# ============================================================
# CLI debug
# ============================================================
def _print_bullish(bullish: List[Dict[str, Any]]) -> None:
    if not bullish:
        print("\n=== Bullish Stocks Today ===\nNo entries found.")
        return
    print("\n=== Bullish Stocks Today (ALL candidates) ===")
    print(f"{'Symbol':<15}{'LTP':>12}{'%Chg':>10}{'High':>12}{'Volume':>16}   Reasons")
    for r in bullish:
        sym = r["Symbol"]
        ltp = f"{r['LTP']:.2f}" if r["LTP"] is not None else "-"
        pct = f"{r['%Chg']:.2f}" if r["%Chg"] is not None else "-"
        hig = f"{r['High']:.2f}" if r["High"] is not None else "-"
        vol = f"{int(r['Volume']):,}" if (r["Volume"] is not None and r["Volume"] >= 1) else "-"
        print(f"{sym:<15}{ltp:>12}{pct:>10}{hig:>12}{vol:>16}   {r['Reasons']}")


if __name__ == "__main__":
    async def _main():
        data = await get_nse_data(headless=False)  # visible for debug
        _print_bullish(data["bullish"])
    asyncio.run(_main())
