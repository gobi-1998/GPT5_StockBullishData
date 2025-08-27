# scripts/api_server.py
import sys
import time
import asyncio
from typing import Any, Dict, Optional

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

# Robust import (works whether launched as package or module)
try:
    from .scrape_nse_playwright import get_nse_data
except Exception:
    from scripts.scrape_nse_playwright import get_nse_data  # type: ignore

# ---- Windows + Playwright loop fix ----
if sys.platform.startswith("win"):
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        print("💡 Using WindowsProactorEventLoopPolicy on Windows.")
    except Exception as e:
        print("⚠️ Could not set Proactor policy:", e)

app = FastAPI(title="Bullish API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

CACHE: Dict[str, Any] = {
    "gainers": {},
    "volumes": {},
    "bullish": [],
    "updated_at": None,
    "error": None,
}
_scrape_lock = asyncio.Lock()


async def refresh_once(visible: bool = False) -> None:
    """Run the scraper once and update in-memory cache."""
    async with _scrape_lock:
        print(f"⏳ Running scraper (visible={visible}) ...")
        try:
            data = await get_nse_data(headless=not visible)
            CACHE["gainers"] = data.get("gainers", {})
            CACHE["volumes"] = data.get("volumes", {})
            CACHE["bullish"] = data.get("bullish", [])
            CACHE["updated_at"] = int(time.time())
            CACHE["error"] = None
            print(
                f"✅ Updated: {len(CACHE['gainers'])} gainers, "
                f"{len(CACHE['volumes'])} volumes, "
                f"{len(CACHE['bullish'])} bullish"
            )
        except Exception as e:
            CACHE["error"] = f"{type(e).__name__}: {e}"
            print("❌ Scraper failed:", repr(e))


async def scheduler() -> None:
    """After first visible run, refresh headless every 10 minutes."""
    # First run visible so you see Chromium like before
    await refresh_once(visible=True)
    while True:
        await asyncio.sleep(600)
        await refresh_once(visible=False)


@app.on_event("startup")
async def on_startup():
    # Start background scheduler (first run is visible)
    asyncio.create_task(scheduler())


def _maybe_asap_visible_needed() -> bool:
    """
    If cache is empty or very old, do a visible scrape (for your dev flow).
    Otherwise, use cached results.
    """
    if not CACHE["updated_at"]:
        return True
    # If older than 15 minutes, consider stale
    return (int(time.time()) - int(CACHE["updated_at"])) > 900


@app.get("/bullish")
async def get_bullish():
    if not CACHE["bullish"]:
        # Populate immediately (visible so you can see Chromium)
        await refresh_once(visible=True)
    return CACHE["bullish"]


@app.get("/gainers")
async def get_gainers():
    if not CACHE["gainers"]:
        await refresh_once(visible=True)
    return CACHE["gainers"]


@app.get("/volumes")
async def get_volumes():
    if not CACHE["volumes"]:
        await refresh_once(visible=True)
    return CACHE["volumes"]


@app.post("/refresh")
async def force_refresh(visible: Optional[bool] = Query(default=False)):
    """Manually trigger a refresh. Use ?visible=1 to open Chromium."""
    await refresh_once(visible=bool(visible))
    return {"ok": True, "updated_at": CACHE["updated_at"], "error": CACHE["error"]}


@app.get("/status")
async def get_status():
    return {
        "counts": {
            "gainers": len(CACHE["gainers"]),
            "volumes": len(CACHE["volumes"]),
            "bullish": len(CACHE["bullish"]),
        },
        "updated_at": CACHE["updated_at"],
        "error": CACHE["error"],
    }
