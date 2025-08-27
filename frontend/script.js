/* =============================
   Config / State
   (frontend only; backend left untouched)
============================= */
const API = "http://127.0.0.1:8000/bullish";
let RAW = [];        // raw from API
let VIEW = [];       // filtered/sorted for rendering
let FILTER = "all";  // all | gainer | high | both
let SEARCH = "";
let SORT = "name";   // name | ltp | change | volume | score

/* =============================
   Helpers / Formatters
============================= */
const $ = (q) => document.querySelector(q);

const fmtINR = (n) =>
  (n === null || n === undefined || isNaN(Number(n))) ? "-" :
  new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 }).format(Number(n));

const fmtNum = (n) =>
  (n === null || n === undefined || isNaN(Number(n))) ? "-" :
  new Intl.NumberFormat("en-IN").format(Number(n));

const fmtPct = (n) =>
  (n === null || n === undefined || isNaN(Number(n))) ? "-" :
  `${(Math.round(Number(n) * 100) / 100).toFixed(2)}%`;

/* Robust mapping from API item to internal model */
function mapFromAPI(item) {
  const symbol = item.Symbol ?? item.symbol ?? item.SYMBOL ?? "-";
  const ltpRaw = item.LTP ?? item.ltp ?? item.LTP1 ?? null;
  const ltp = (ltpRaw === null || ltpRaw === undefined || ltpRaw === "") ? null : Number(ltpRaw);

  const highRaw = item.High ?? item.high ?? null;
  const high = (highRaw === null || highRaw === undefined || highRaw === "") ? null : Number(highRaw);

  const volRaw = item.Volume ?? item["Volume (Shares)"] ?? item.volume ?? null;
  const volume = (volRaw === null || volRaw === undefined || volRaw === "") ? null : Number(volRaw);

  const valueLakhRaw = item.ValueLakh ?? item["ValueLakh"] ?? item.Value_Lakh ?? item.Value ?? null;
  const valueLakh = (valueLakhRaw === null || valueLakhRaw === undefined || valueLakhRaw === "") ? null : Number(valueLakhRaw);

  const pctRaw = item["%Chg"] ?? item["%chng"] ?? item["%Chng"] ?? item.pct ?? item.change ?? item.PCT ?? null;
  const pct = (pctRaw === null || pctRaw === undefined || pctRaw === "") ? null : Number(pctRaw);

  const reasons = (item.Reasons ?? item.reasons ?? item.Reason ?? item.ReasonsTxt ?? "").toString();

  const isGainer = /gainer/i.test(reasons);
  const isHigh = /high volume/i.test(reasons) || /high volume/i.test(item.Reasons ?? "");
  const nearHigh = /NearDayHigh/i.test(reasons) || (ltp !== null && high !== null && ltp >= 0.98 * high);
  const fivePct = pct !== null && pct >= 5;

  const flags = [isGainer, isHigh, fivePct, nearHigh].filter(Boolean).length;
  let status = "weak";
  if (isGainer && isHigh) status = "strong";
  else if (flags >= 1) status = "partial";

  // 🔥 Volume badge logic
  let volumeStatus = "none";
  let volumeFinal = null;
  let volumeEstimated = null;

  if (volume !== null && !isNaN(volume)) {
    volumeFinal = Number(volume);
    volumeStatus = "actual";
  }
  if ((volumeFinal === null || volumeFinal === undefined) && (valueLakh !== null && ltp !== null && ltp > 0)) {
    const est = Math.round((valueLakh * 100000) / ltp);
    if (est > 0) {
      volumeEstimated = est;
      volumeFinal = est;
      volumeStatus = "estimated";
    }
  } else if (volumeFinal !== null && valueLakh !== null && ltp !== null && ltp > 0) {
    const est = Math.round((valueLakh * 100000) / ltp);
    if (est > 0) {
      const diff = Math.abs(volumeFinal - est);
      if (diff / Math.max(est, 1) < 0.025) {
        volumeEstimated = est;
        volumeStatus = "estimated";
      } else {
        volumeStatus = "actual";
      }
    }
  }

  return {
    symbol,
    ltp,
    high,
    volume: volumeFinal,
    volumeEstimate: volumeEstimated,
    volumeStatus, // 'actual' | 'estimated' | 'none'
    pctChange: pct,
    reasons,
    isGainer,
    isHigh,
    nearHigh,
    fivePct,
    score: flags,
    status
  };
}

/* =============================
   Filtering / Sorting / Stats
============================= */
function filterView() {
  let list = RAW.map(mapFromAPI);
  if (FILTER === "gainer") list = list.filter(x => x.isGainer);
  if (FILTER === "high") list = list.filter(x => x.isHigh);
  if (FILTER === "both") list = list.filter(x => x.isGainer && x.isHigh);

  if (SEARCH) {
    const q = SEARCH.toLowerCase();
    list = list.filter(x => x.symbol.toLowerCase().includes(q));
  }

  const sorters = {
    name: (a,b) => a.symbol.localeCompare(b.symbol),
    ltp: (a,b) => (b.ltp ?? -Infinity) - (a.ltp ?? -Infinity),
    change: (a,b) => (b.pctChange ?? -Infinity) - (a.pctChange ?? -Infinity),
    volume: (a,b) => (b.volume ?? -Infinity) - (a.volume ?? -Infinity),
    score: (a,b) => (b.score ?? 0) - (a.score ?? 0),
  };
  list.sort(sorters[SORT]);

  VIEW = list;
}

function updateStats() {
  $("#countAll").textContent = RAW.length;
  $("#countBull").textContent = RAW.filter(x => mapFromAPI(x).status === "strong").length;
  $("#countWatch").textContent = RAW.filter(x => mapFromAPI(x).status === "partial").length;
  $("#countNot").textContent = RAW.filter(x => mapFromAPI(x).status === "weak").length;
}

/* =============================
   Rendering
============================= */
function render() {
  filterView();
  updateStats();

  const grid = $("#grid");
  const empty = $("#empty");
  grid.innerHTML = "";

  if (!VIEW.length) {
    // 🔥 custom empty state
    empty.textContent = "🔄 Data refreshing... please wait (updates every 10 minutes)";
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  for (const s of VIEW) {
    const card = document.createElement("article");
    card.className = "card";

    const tags = [];
    if (s.isGainer) tags.push(`<span class="tag blue">Gainer</span>`);
    if (s.isHigh) tags.push(`<span class="tag green">High Volume</span>`);
    if (s.nearHigh) tags.push(`<span class="tag pink">Near Day High</span>`);
    if (s.fivePct) tags.push(`<span class="tag pink">≥ 5%</span>`);

    // 🔥 volume display with pill badge
    let volDisplay = "-";
    let volBadge = `<span class="vol-badge none">—</span>`;
    if (s.volume !== null && !isNaN(s.volume)) {
      volDisplay = fmtNum(s.volume);
      volBadge = s.volumeStatus === "actual"
        ? `<span class="vol-badge actual">Actual</span>`
        : `<span class="vol-badge estimated">Estimated</span>`;
    } else if (s.volumeEstimate !== null && !isNaN(s.volumeEstimate)) {
      volDisplay = fmtNum(s.volumeEstimate);
      volBadge = `<span class="vol-badge estimated">Estimated</span>`;
    }

    const statusClass = s.status === "strong" ? "strong" : s.status === "partial" ? "partial" : "weak";
    const statusText  = s.status === "strong" ? "✅ Bullish (Strong)" :
                        s.status === "partial" ? "⚠️ Watchlist (Partial)" :
                        "— Not bullish";

    card.innerHTML = `
      <div class="card-header">
        <div class="ticker">${s.symbol}</div>
        <div class="reasons">${tags.join("")}</div>
      </div>
      <div class="price">${fmtINR(s.ltp)}</div>
      <div class="meta-line">
        <span class="kv"><span class="k">High:</span> <span class="v">${s.high ? fmtINR(s.high) : "-"}</span></span>
        <span class="kv"><span class="k">Vol:</span> <span class="v">${volDisplay}</span></span>
        ${volBadge}
        <span class="kv"><span class="k">% Chg:</span> <span class="v">${fmtPct(s.pctChange)}</span></span>
      </div>
      <div class="status ${statusClass}">
        <span>${statusText}</span>
      </div>
    `;
    grid.appendChild(card);
  }
}

/* =============================
   Data Fetch
============================= */
async function load() {
  try {
    const res = await fetch(`${API}?_=${Date.now()}`);
    if (!res.ok) throw new Error(res.statusText);
    const json = await res.json();
    RAW = Array.isArray(json) ? json : [];
    $("#lastUpdated").textContent = new Date().toLocaleTimeString();
    render();
  } catch (e) {
    console.error("Fetch failed:", e);
  }
}

/* =============================
   Wire up UI
============================= */
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".seg-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      FILTER = btn.dataset.filter;
      render();
    });
  });

  $("#search").addEventListener("input", (e) => {
    SEARCH = e.target.value.trim();
    render();
  });

  $("#sort").addEventListener("change", (e) => {
    SORT = e.target.value;
    render();
  });

  load();
  setInterval(load, 10 * 60 * 1000); // 🔄 refresh every 10 min
});
