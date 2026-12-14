/* PantauSaham BEI — User-First Frontend Controller */

let _allTickers = [];
let _currentTicker = "BMRI.JK";
let _currentData = null;
let _newsFilter = "ALL";
let _showAllNews = false;
let _chartRange = "3M";
let _activePts = [];

function _loadJsonStore(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch (e) {
    return fallback;
  }
}

function _saveJsonStore(key, val) {
  try {
    localStorage.setItem(key, JSON.stringify(val));
  } catch (e) {}
}

let _watchlist = _loadJsonStore("ps_watchlist", ["BMRI.JK", "BBCA.JK"]);
let _articleFeedback = _loadJsonStore("ps_art_feedback", {});

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtIdNumber(val, decimals = 0) {
  const num = Number(val || 0);
  return num.toLocaleString("id-ID", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function fmtPrice(val, ticker) {
  if (ticker === "^JKSE") {
    return fmtIdNumber(val, 2);
  }
  return "Rp " + fmtIdNumber(val, 0);
}

/* ==================== THEME (DEFAULT LIGHT MODE) ==================== */
function initUserTheme() {
  const saved = localStorage.getItem("ps_user_theme");
  const isDark = saved === "dark";
  document.documentElement.classList.toggle("dark", isDark);
  syncThemeIcons(isDark);
}

function toggleUserTheme() {
  const isDark = !document.documentElement.classList.contains("dark");
  document.documentElement.classList.toggle("dark", isDark);
  localStorage.setItem("ps_user_theme", isDark ? "dark" : "light");
  syncThemeIcons(isDark);
  if (_currentData && _currentData.stock_info) {
    renderCleanSparkline(_currentData.stock_info);
  }
}

function syncThemeIcons(isDark) {
  const sun = document.getElementById("user-icon-sun");
  const moon = document.getElementById("user-icon-moon");
  if (!sun || !moon) return;
  sun.classList.toggle("hidden", !isDark);
  moon.classList.toggle("hidden", isDark);
}

/* ==================== MARKET PULSE BAR ==================== */
async function loadMarketPulse() {
  try {
    const res = await fetch("/api/market-pulse");
    if (!res.ok) return;
    const data = await res.json();
    const ihsg = data.ihsg || {};
    const usd = data.usdidr || {};

    const pEl = document.getElementById("pulse-ihsg-price");
    const rEl = document.getElementById("pulse-ihsg-pct");
    if (pEl && ihsg.price) {
      pEl.textContent = fmtIdNumber(ihsg.price, 2);
      const pct = Number(ihsg.return_pct || 0);
      rEl.textContent = (pct >= 0 ? "+" : "") + pct.toFixed(2).replace(".", ",") + "%";
      rEl.className = "font-mono text-[11px] font-semibold tabular-nums " +
        (pct >= 0 ? "text-[#16A34A]" : "text-[#DC2626]");
    }

    const upEl = document.getElementById("pulse-usd-price");
    const urEl = document.getElementById("pulse-usd-pct");
    if (upEl && usd.price) {
      upEl.textContent = fmtIdNumber(usd.price, 0);
      const upct = Number(usd.return_pct || 0);
      urEl.textContent = (upct >= 0 ? "+" : "") + upct.toFixed(2).replace(".", ",") + "%";
      urEl.className = "font-mono text-[11px] font-semibold tabular-nums " +
        (upct > 0 ? "text-[#DC2626]" : "text-[#16A34A]");
    }
  } catch (e) {
    // Market pulse opsional; abaikan diam-diam jika gagal
  }
}

/* ==================== SEARCH & AUTOCOMPLETE ==================== */
async function initTickersAndSearch() {
  try {
    const res = await fetch("/api/tickers");
    if (res.ok) {
      const data = await res.json();
      _allTickers = data.all_searchable || data.featured || [];
    }
  } catch (e) {
    _allTickers = [];
  }

  renderPopularGrid();

  const input = document.getElementById("stock-search-input");
  const dd = document.getElementById("search-dropdown");
  if (!input || !dd) return;

  input.addEventListener("input", () => {
    const q = input.value.trim().toLowerCase();
    if (!q) {
      dd.classList.add("hidden");
      return;
    }
    const matches = _allTickers
      .filter((t) =>
        (t.code || "").toLowerCase().includes(q) ||
        (t.name || "").toLowerCase().includes(q) ||
        (t.ticker || "").toLowerCase().includes(q)
      )
      .slice(0, 7);

    let html = matches.map((t) => `
      <button type="button" onclick="selectSearchTicker('${escapeHtml(t.ticker)}')"
        class="w-full text-left px-3.5 py-2.5 hover:bg-[#F1F5F9] dark:hover:bg-[#222632] flex items-center justify-between border-b border-[#F1F5F9] dark:border-[#242936] last:border-b-0">
        <div>
          <span class="font-bold text-xs text-[#0F172A] dark:text-white">${escapeHtml(t.code)}</span>
          <span class="text-xs text-[#64748B] dark:text-[#94A3B8] ml-1.5">${escapeHtml(t.name)}</span>
        </div>
        <span class="text-[10px] text-[#0F766E] dark:text-[#2DD4BF] font-medium">Pilih &rarr;</span>
      </button>
    `).join("");

    if (!matches.length) {
      const code = input.value.trim().toUpperCase().replace(".JK", "");
      html = `
        <button type="button" onclick="submitSearchTicker()"
          class="w-full text-left px-3.5 py-2.5 hover:bg-[#F1F5F9] dark:hover:bg-[#222632] text-xs text-[#0F172A] dark:text-white">
          Cek saham kode <strong>${escapeHtml(code)}</strong> di Bursa Efek Indonesia &rarr;
        </button>
      `;
    }
    dd.innerHTML = html;
    dd.classList.remove("hidden");
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      dd.classList.add("hidden");
      submitSearchTicker();
    }
  });

  document.addEventListener("click", (e) => {
    if (!dd.contains(e.target) && e.target !== input) {
      dd.classList.add("hidden");
    }
  });
}

function selectSearchTicker(ticker) {
  const dd = document.getElementById("search-dropdown");
  const input = document.getElementById("stock-search-input");
  if (dd) dd.classList.add("hidden");
  if (input) input.value = "";
  loadStockPage(ticker);
}

function submitSearchTicker() {
  const input = document.getElementById("stock-search-input");
  const dd = document.getElementById("search-dropdown");
  if (dd) dd.classList.add("hidden");
  const raw = (input ? input.value : "").trim().toUpperCase();
  if (!raw) return;
  // Cek kecocokan nama perusahaan dulu jika user mengetik nama panjang
  const exactMatch = _allTickers.find(
    (t) => (t.code || "").toUpperCase() === raw || (t.ticker || "").toUpperCase() === raw
  );
  const nameMatch = !exactMatch
    ? _allTickers.find((t) => (t.name || "").toLowerCase().includes(raw.toLowerCase()))
    : null;
  const target = exactMatch ? exactMatch.ticker : nameMatch ? nameMatch.ticker : raw;
  if (input) input.value = "";
  loadStockPage(target);
}

/* ==================== LOAD & RENDER STOCK PAGE ==================== */
async function loadStockPage(ticker) {
  _currentTicker = ticker || "BMRI.JK";
  _newsFilter = "ALL";
  _showAllNews = false;
  syncFilterButtons();

  const loading = document.getElementById("user-loading");
  const content = document.getElementById("user-main-content");
  const warn = document.getElementById("user-warning-banner");
  if (loading) loading.classList.remove("hidden");
  if (content) content.classList.add("opacity-60");
  if (warn) {
    warn.classList.add("hidden");
    warn.textContent = "";
  }

  try {
    const res = await fetch("/api/live-stock-analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: _currentTicker, max_articles: 14 }),
    });
    if (!res.ok) throw new Error("Gagal mengambil analisis saham.");
    const data = await res.json();
    _currentData = data;
    renderStockPage(data);
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("ticker", data.stock_info.ticker);
      window.history.replaceState({}, "", url.toString());
    } catch (e) {}
  } catch (err) {
    if (warn) {
      warn.textContent = "Maaf, koneksi ke layanan harga atau berita sedang terganggu. Silakan coba muat ulang beberapa saat lagi.";
      warn.classList.remove("hidden");
    }
  } finally {
    if (loading) loading.classList.add("hidden");
    if (content) content.classList.remove("opacity-60");
  }
}

function renderStockPage(data) {
  const s = data.stock_info || {};
  const u = data.user_summary || {};
  const counts = u.counts || {};
  const code = s.code || "BMRI";
  const isIndex = s.ticker === "^JKSE";

  // Breadcrumb & Hero
  document.getElementById("crumb-code").textContent = code;
  document.getElementById("u-hero-prefix").textContent = isIndex ? "Indeks" : "Saham";
  document.getElementById("u-hero-code").textContent = code;
  document.getElementById("u-hero-name").textContent = s.name || code;
  document.getElementById("u-hero-sector").textContent = s.sector || "Pasar Modal Indonesia";
  document.getElementById("u-hero-updated").textContent = "Harga penutupan terakhir: " + (s.last_date || "-");

  const badge = document.getElementById("u-hero-badge");
  badge.textContent = u.overall_badge || "Berimbang";
  if (u.badge_tone === "positive") {
    badge.className = "px-3 py-1 rounded-full text-xs font-semibold border bg-[#DCFCE7] text-[#166534] border-[#BBF7D0] dark:bg-[rgba(22,163,74,0.2)] dark:text-[#86EFAC] dark:border-[#166534]";
  } else if (u.badge_tone === "negative") {
    badge.className = "px-3 py-1 rounded-full text-xs font-semibold border bg-[#FEE2E2] text-[#991B1B] border-[#FECACA] dark:bg-[rgba(220,38,38,0.2)] dark:text-[#FCA5A5] dark:border-[#991B1B]";
  } else {
    badge.className = "px-3 py-1 rounded-full text-xs font-semibold border bg-[#FEF3C7] text-[#92400E] border-[#FDE68A] dark:bg-[rgba(217,119,6,0.2)] dark:text-[#FCD34D] dark:border-[#92400E]";
  }

  document.getElementById("u-signal-pill").innerHTML =
    `<span class="font-semibold text-[#0F172A] dark:text-white mr-1.5">${escapeHtml(u.signal_label || "-")}</span>` +
    `<span class="text-[#64748B]">&bull; Keyakinan ${Number(u.confidence_pct || 0)}%</span>`;

  // Warning Banner (friendly wording)
  const warn = document.getElementById("user-warning-banner");
  if (data.news_warning && warn) {
    warn.textContent = data.news_warning;
    warn.classList.remove("hidden");
  }

  // Price & Sparkline Card
  document.getElementById("u-price-main").textContent = fmtPrice(s.last_close, s.ticker);
  const retPct = Number(s.daily_return_pct || 0);
  const diffVal = Number(s.price_change || 0);
  const sign = diffVal >= 0 ? "+" : "";
  const diffStr = isIndex
    ? `${sign}${fmtIdNumber(diffVal, 2)} (${sign}${retPct.toFixed(2).replace(".", ",")}%)`
    : `${sign}${fmtIdNumber(diffVal, 0)} (${sign}${retPct.toFixed(2).replace(".", ",")}%)`;
  const diffEl = document.getElementById("u-price-diff");
  diffEl.textContent = diffStr;
  diffEl.className = "text-sm font-semibold tabular-nums " + (retPct >= 0 ? "text-[#16A34A]" : "text-[#DC2626]");

  document.getElementById("u-price-high").textContent = fmtPrice(s.high_60d || s.last_close, s.ticker);
  document.getElementById("u-price-low").textContent = fmtPrice(s.low_60d || s.last_close, s.ticker);
  syncWatchlistButton();
  renderWatchlistBar();
  renderCleanSparkline(s);

  // 4 Plain KPI Cards
  document.getElementById("u-kpi-mood").textContent = u.mood_label || "-";
  document.getElementById("u-kpi-mood-sub").textContent = u.mood_subtext || "-";

  document.getElementById("u-kpi-signal").textContent = `${Number(u.confidence_pct || 0)}% · ${u.confidence_tier || "-"}`;
  document.getElementById("u-kpi-signal-sub").textContent = u.signal_label || "-";

  document.getElementById("u-kpi-kind").textContent = `${counts.factual || 0} Fakta · ${counts.opinion || 0} Opini`;
  document.getElementById("u-kpi-kind-sub").textContent =
    (counts.opinion || 0) > 0
      ? "Opini/prediksi diberi bobot lebih ringan"
      : "Semua berita memuat kejadian/data nyata";

  const cbFiltered = Number(counts.clickbait_filtered || 0);
  document.getElementById("u-kpi-cb").textContent = cbFiltered > 0 ? `${cbFiltered} Judul Disaring` : "Bersih (0 Lebay)";
  document.getElementById("u-kpi-cb-sub").textContent =
    cbFiltered > 0
      ? "Judul lebay diredam, fokus ke isi berita"
      : "Judul berita selaras dengan isinya";

  // Plain-Language Reasons
  const reasonsList = document.getElementById("u-reasons-list");
  reasonsList.innerHTML = (u.plain_reasons || []).map((r) => `
    <li class="flex items-start space-x-2.5">
      <span class="mt-1.5 w-1.5 h-1.5 rounded-full bg-[#0F766E] shrink-0"></span>
      <span>${escapeHtml(r)}</span>
    </li>
  `).join("");

  // Optional Technical Details (collapsed by default)
  const rulesText = (data.fired_rules || []).length
    ? data.fired_rules.map((r) => `${r.id} (${r.action}, bobot ${(Number(r.rule_cf) * 100).toFixed(0)}%)`).join(", ")
    : "Belum ada aturan spesifik yang menonjol; keputusan mengacu ke pola pergerakan harga & rata-rata sentimen.";
  document.getElementById("u-tech-details").innerHTML = `
    <div><strong>Posisi Tren Menengah:</strong> ${escapeHtml(u.technical_plain || "-")}</div>
    <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1 font-mono text-[11px]">
      <div>MA-20: <strong>${fmtIdNumber(s.ma20, isIndex ? 2 : 0)}</strong></div>
      <div>Jarak MA-20: <strong>${Number(s.trend_pct || 0) >= 0 ? "+" : ""}${Number(s.trend_pct || 0).toFixed(2)}%</strong></div>
      <div>RSI-14: <strong>${Number(s.rsi14 || 50).toFixed(1)}</strong></div>
      <div>Volatilitas: <strong>${(Number(s.volatility || 0) * 100).toFixed(2)}%</strong></div>
    </div>
    <div class="pt-1"><strong>Aturan Sistem Pakar Aktif:</strong> ${escapeHtml(rulesText)}</div>
    <div class="text-[11px] italic pt-1">${escapeHtml(u.disclaimer || "")}</div>
  `;

  // Summary Block
  document.getElementById("u-sum-code").textContent = code;
  document.getElementById("u-sum-pos").textContent = counts.positive || 0;
  document.getElementById("u-sum-neg").textContent = counts.negative || 0;
  document.getElementById("u-sum-neu").textContent = counts.neutral || 0;

  const topicsWrap = document.getElementById("u-top-topics");
  const topics = u.top_topics || [];
  topicsWrap.innerHTML = topics.length
    ? topics.map((tp) => `
        <span class="px-2.5 py-1 rounded-md bg-[#F1F5F9] dark:bg-[#1E222A] text-[#334155] dark:text-[#CBD5E1] text-[11px] font-medium">
          ${escapeHtml(tp.topic)} <strong class="ml-1 font-mono">${tp.count}</strong>
        </span>
      `).join("")
    : `<span class="text-xs text-[#94A3B8]">Belum ada topik dominan hari ini.</span>`;

  // Render News List
  document.getElementById("u-news-count-title").textContent = counts.total || 0;
  renderNewsList();
  renderPopularGrid();
}

function _getSeriesForRange(stockInfo, rangeKey) {
  const full = (stockInfo.history_1y && stockInfo.history_1y.length) ? stockInfo.history_1y : (stockInfo.history_60d || []);
  const counts = { "1M": 22, "3M": 60, "6M": 125, "1Y": 250 };
  const n = counts[rangeKey] || 60;
  return full.slice(-n);
}

function setChartRange(rangeKey) {
  _chartRange = rangeKey || "3M";
  document.querySelectorAll(".u-range-btn").forEach((b) => {
    const active = b.getAttribute("data-range") === _chartRange;
    b.className = active
      ? "u-range-btn px-2 py-0.5 rounded bg-white dark:bg-[#262A34] text-[#0F172A] dark:text-white shadow-sm"
      : "u-range-btn px-2 py-0.5 rounded text-[#64748B] dark:text-[#94A3B8]";
  });
  const labels = {
    "1M": ["1B", "1 bulan terakhir (~22 hari bursa)"],
    "3M": ["3B", "3 bulan terakhir (60 hari bursa)"],
    "6M": ["6B", "6 bulan terakhir (~125 hari bursa)"],
    "1Y": ["1T", "1 tahun terakhir (~250 hari bursa)"],
  };
  const [shortLbl, desc] = labels[_chartRange] || labels["3M"];
  const sub = document.getElementById("u-range-sub");
  const hl = document.getElementById("u-high-lbl");
  const ll = document.getElementById("u-low-lbl");
  if (sub) sub.textContent = `Pergerakan ${desc} • Data Yahoo Finance`;
  if (hl) hl.textContent = `Tertinggi ${shortLbl}`;
  if (ll) ll.textContent = `Terendah ${shortLbl}`;

  if (_currentData && _currentData.stock_info) {
    renderCleanSparkline(_currentData.stock_info);
  }
}

function renderCleanSparkline(stockInfo) {
  const container = document.getElementById("u-chart-box");
  if (!container) return;
  const series = _getSeriesForRange(stockInfo, _chartRange);
  if (!series.length) {
    container.innerHTML = `<span class="text-xs text-[#94A3B8]">Grafik harga belum tersedia.</span>`;
    return;
  }

  const closes = series.map((d) => Number(d.close));
  const minVal = Math.min(...closes);
  const maxVal = Math.max(...closes);
  const hiEl = document.getElementById("u-price-high");
  const loEl = document.getElementById("u-price-low");
  if (hiEl) hiEl.textContent = fmtPrice(maxVal, stockInfo.ticker);
  if (loEl) loEl.textContent = fmtPrice(minVal, stockInfo.ticker);

  const span = maxVal - minVal || 1;
  const w = 720;
  const h = 120;
  const padX = 8;
  const padY = 12;

  const isUp = closes[closes.length - 1] >= closes[0];
  const stroke = isUp ? "#16A34A" : "#DC2626";
  const fillGrad = isUp ? "rgba(22,163,74,0.14)" : "rgba(220,38,38,0.14)";

  const pts = series.map((d, i) => {
    const x = padX + (i / Math.max(1, series.length - 1)) * (w - padX * 2);
    const y = h - padY - ((Number(d.close) - minVal) / span) * (h - padY * 2);
    return { x, y, d };
  });
  _activePts = pts;

  const linePath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const areaPath = `${linePath} L${pts[pts.length - 1].x.toFixed(1)},${h - 2} L${pts[0].x.toFixed(1)},${h - 2} Z`;

  const firstDate = series[0].date;
  const lastDate = series[series.length - 1].date;

  container.innerHTML = `
    <div class="w-full h-full flex flex-col justify-between select-none">
      <svg id="u-spark-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" class="w-full h-28 overflow-visible cursor-crosshair">
        <defs>
          <linearGradient id="sparkFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${fillGrad}" />
            <stop offset="100%" stop-color="rgba(255,255,255,0)" />
          </linearGradient>
        </defs>
        <path d="${areaPath}" fill="url(#sparkFill)" />
        <path d="${linePath}" fill="none" stroke="${stroke}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
        <line id="u-crosshair-line" x1="0" y1="0" x2="0" y2="${h}" stroke="#94A3B8" stroke-width="1" stroke-dasharray="3,3" class="hidden" />
        <circle id="u-crosshair-dot" cx="0" cy="0" r="4" fill="${stroke}" stroke="#FFFFFF" stroke-width="1.5" class="hidden" />
      </svg>
      <div class="flex justify-between text-[10px] text-[#94A3B8] font-mono px-1">
        <span>${escapeHtml(firstDate)}</span>
        <span>${escapeHtml(lastDate)}</span>
      </div>
    </div>
  `;

  const svg = document.getElementById("u-spark-svg");
  if (svg) {
    svg.addEventListener("mousemove", (ev) => handleChartHover(ev.clientX, stockInfo.ticker));
    svg.addEventListener("touchmove", (ev) => {
      if (ev.touches && ev.touches[0]) handleChartHover(ev.touches[0].clientX, stockInfo.ticker);
    }, { passive: true });
    svg.addEventListener("mouseleave", resetChartHover);
  }
}

function handleChartHover(clientX, ticker) {
  const svg = document.getElementById("u-spark-svg");
  const line = document.getElementById("u-crosshair-line");
  const dot = document.getElementById("u-crosshair-dot");
  const infoEl = document.getElementById("u-chart-hover");
  if (!svg || !_activePts.length || !line || !dot || !infoEl) return;

  const rect = svg.getBoundingClientRect();
  const rel = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
  const idx = Math.min(_activePts.length - 1, Math.round(rel * (_activePts.length - 1)));
  const pt = _activePts[idx];

  line.setAttribute("x1", pt.x.toFixed(1));
  line.setAttribute("x2", pt.x.toFixed(1));
  line.classList.remove("hidden");
  dot.setAttribute("cx", pt.x.toFixed(1));
  dot.setAttribute("cy", pt.y.toFixed(1));
  dot.classList.remove("hidden");

  const ret = Number(pt.d.return_pct || 0);
  const retStr = (ret >= 0 ? "+" : "") + ret.toFixed(2).replace(".", ",") + "%";
  const retCls = ret >= 0 ? "text-[#16A34A]" : "text-[#DC2626]";
  infoEl.innerHTML = `<span class="font-mono font-semibold text-[#0F172A] dark:text-white">${escapeHtml(pt.d.date)}</span> &bull; Harga: <strong class="font-mono text-[#0F172A] dark:text-white">${fmtPrice(pt.d.close, ticker)}</strong> &bull; Harian: <strong class="font-mono ${retCls}">${retStr}</strong>`;
}

function resetChartHover() {
  const line = document.getElementById("u-crosshair-line");
  const dot = document.getElementById("u-crosshair-dot");
  const infoEl = document.getElementById("u-chart-hover");
  if (line) line.classList.add("hidden");
  if (dot) dot.classList.add("hidden");
  if (infoEl) infoEl.textContent = "Arahkan kursor atau sentuh grafik untuk melihat harga harian";
}

/* ==================== WATCHLIST PRIBADI ==================== */
function syncWatchlistButton() {
  const btn = document.getElementById("btn-watchlist-toggle");
  if (!btn) return;
  const saved = _watchlist.includes(_currentTicker);
  btn.innerHTML = saved ? "&#9733; Dipantau" : "&#9734; Pantau";
  btn.className = saved
    ? "px-2.5 py-1 rounded-lg bg-[#FEF3C7] dark:bg-[rgba(217,119,6,0.2)] border border-[#FDE68A] dark:border-[#92400E] text-xs font-semibold text-[#92400E] dark:text-[#FCD34D] transition"
    : "px-2.5 py-1 rounded-lg bg-white dark:bg-[#14171D] border border-[#E2E8F0] dark:border-[#2A2F3A] text-xs font-medium text-[#334155] dark:text-[#CBD5E1] hover:border-[#0F766E] transition";
}

function toggleWatchlist() {
  const idx = _watchlist.indexOf(_currentTicker);
  if (idx >= 0) {
    _watchlist.splice(idx, 1);
  } else {
    _watchlist.unshift(_currentTicker);
    if (_watchlist.length > 8) _watchlist = _watchlist.slice(0, 8);
  }
  _saveJsonStore("ps_watchlist", _watchlist);
  syncWatchlistButton();
  renderWatchlistBar();
}

function removeWatchlistTicker(tk, ev) {
  if (ev) ev.stopPropagation();
  _watchlist = _watchlist.filter((x) => x !== tk);
  _saveJsonStore("ps_watchlist", _watchlist);
  syncWatchlistButton();
  renderWatchlistBar();
}

function renderWatchlistBar() {
  const bar = document.getElementById("u-watchlist-bar");
  if (!bar) return;
  if (!_watchlist.length) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  bar.innerHTML = `<span class="text-[11px] text-[#64748B] mr-0.5">Pantauan:</span>` + _watchlist.map((tk) => {
    const code = tk === "^JKSE" ? "IHSG" : tk.replace(".JK", "");
    const active = tk === _currentTicker;
    return `
      <span onclick="loadStockPage('${escapeHtml(tk)}')" class="cursor-pointer inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-medium transition ${
        active
          ? "bg-[#0F766E] text-white border-[#0F766E]"
          : "bg-white dark:bg-[#14171D] text-[#334155] dark:text-[#CBD5E1] border-[#E2E8F0] dark:border-[#2A2F3A] hover:border-[#0F766E]"
      }">
        <span>&#9733; ${escapeHtml(code)}</span>
        <button type="button" onclick="removeWatchlistTicker('${escapeHtml(tk)}', event)" class="opacity-70 hover:opacity-100 ml-0.5" title="Hapus dari pantauan">&times;</button>
      </span>
    `;
  }).join("");
}

function toggleTechDetails() {
  const el = document.getElementById("u-tech-details");
  const btn = document.getElementById("btn-toggle-tech");
  if (!el || !btn) return;
  const isHidden = el.classList.contains("hidden");
  el.classList.toggle("hidden", !isHidden);
  btn.textContent = isHidden
    ? "Sembunyikan detail teknikal ↑"
    : "Lihat detail indikator teknikal & aturan pakar ↓";
}

/* ==================== NEWS FILTER & CARDS ==================== */
function setNewsFilter(filter) {
  _newsFilter = filter;
  _showAllNews = false;
  syncFilterButtons();
  renderNewsList();
}

function syncFilterButtons() {
  document.querySelectorAll(".u-filter-btn").forEach((btn) => {
    const active = btn.getAttribute("data-filter") === _newsFilter;
    btn.className = active
      ? "u-filter-btn px-3 py-1 rounded-full text-xs font-semibold bg-[#0F172A] text-white dark:bg-white dark:text-[#0F172A]"
      : "u-filter-btn px-3 py-1 rounded-full text-xs font-medium bg-white dark:bg-[#181B22] border border-[#E2E8F0] dark:border-[#2A2F3A] text-[#475569] dark:text-[#CBD5E1] hover:border-[#0F766E]";
  });
}

function showAllNews() {
  _showAllNews = true;
  renderNewsList();
}

function renderNewsList() {
  const container = document.getElementById("u-news-list");
  const moreWrap = document.getElementById("u-news-more-wrap");
  const moreBtn = document.getElementById("btn-show-more-news");
  if (!container || !_currentData) return;

  const allArts = _currentData.articles_analysis || [];
  const filtered = allArts.filter((a) => {
    if (_newsFilter === "POSITIVE") return a.sentiment_bucket === "POSITIVE";
    if (_newsFilter === "NEGATIVE") return a.sentiment_bucket === "NEGATIVE";
    if (_newsFilter === "OPINION") return a.news_kind === "SPECULATIVE_OPINION";
    if (_newsFilter === "CLICKBAIT") return Boolean(a.is_clickbait_filtered);
    return true;
  });

  if (!filtered.length) {
    container.innerHTML = `
      <div class="rounded-xl bg-white dark:bg-[#14171D] border border-[#E5E7EB] dark:border-[#22262E] p-6 text-center text-xs text-[#64748B]">
        Tidak ada berita pada kategori filter ini.
      </div>
    `;
    if (moreWrap) moreWrap.classList.add("hidden");
    return;
  }

  const limit = _showAllNews ? filtered.length : 6;
  const visible = filtered.slice(0, limit);

  container.innerHTML = visible.map((a) => {
    const bucket = a.sentiment_bucket || "NEUTRAL";
    const sentLabel = bucket === "POSITIVE" ? "Positif" : bucket === "NEGATIVE" ? "Negatif" : "Netral";
    const sentColor = bucket === "POSITIVE"
      ? "text-[#16A34A]"
      : bucket === "NEGATIVE"
      ? "text-[#DC2626]"
      : "text-[#64748B]";
    const scoreColor = bucket === "POSITIVE"
      ? "text-[#16A34A]"
      : bucket === "NEGATIVE"
      ? "text-[#DC2626]"
      : "text-[#475569] dark:text-[#94A3B8]";

    const kindBadge = a.news_kind === "SPECULATIVE_OPINION"
      ? `<span class="px-2 py-0.5 rounded bg-[#FEF3C7] dark:bg-[rgba(217,119,6,0.2)] text-[#92400E] dark:text-[#FCD34D] text-[10px] font-semibold">Opini / Prediksi</span>`
      : `<span class="px-2 py-0.5 rounded bg-[#E0F2FE] dark:bg-[rgba(2,132,199,0.2)] text-[#0369A1] dark:text-[#7DD3FC] text-[10px] font-semibold">Fakta / Kejadian</span>`;

    const cbBadge = a.is_clickbait_filtered
      ? `<span class="px-2 py-0.5 rounded bg-[#FCE7F3] dark:bg-[rgba(219,39,119,0.2)] text-[#9D174D] dark:text-[#F9A8D4] text-[10px] font-semibold">Judul Lebay · Fokus Isi</span>`
      : "";

    const alsoOthers = a.also_covered_by || [];
    const clusterBadge = alsoOthers.length
      ? `<span class="px-2 py-0.5 rounded bg-[#EDE9FE] dark:bg-[rgba(124,58,237,0.2)] text-[#5B21B6] dark:text-[#C4B5FD] text-[10px] font-semibold">Diliput ${alsoOthers.length + 1} media</span>`
      : "";

    const tw = Number(a.time_weight ?? 1);
    const freshBadge = tw >= 0.70
      ? `<span class="px-1.5 py-0.5 rounded bg-[#DCFCE7] dark:bg-[rgba(22,163,74,0.18)] text-[#166534] dark:text-[#86EFAC] text-[10px] font-medium">Segar</span>`
      : "";

    // Ambil 3 kata pemicu sentimen utama agar user melihat alasan penilaian AI
    const trigTokens = (a.headline_tokens || [])
      .filter((t) => Math.abs(Number(t.adjusted_score || 0)) >= 0.25)
      .slice(0, 3)
      .map((t) => {
        const pos = Number(t.adjusted_score) > 0;
        return `<span class="px-1.5 py-0.5 rounded text-[10px] font-medium ${pos ? "bg-[#DCFCE7]/70 text-[#166534] dark:bg-[rgba(22,163,74,0.18)] dark:text-[#86EFAC]" : "bg-[#FEE2E2]/70 text-[#991B1B] dark:bg-[rgba(220,38,38,0.18)] dark:text-[#FCA5A5]"}">${escapeHtml(t.token)} (${pos ? "+" : "-"})</span>`;
      }).join(" ");
    const triggersHtml = trigTokens ? `<div class="flex flex-wrap items-center gap-1 pt-0.5"><span class="text-[10px] text-[#64748B] mr-0.5">Kata kunci:</span>${trigTokens}</div>` : "";

    const fbKey = `${_currentTicker}|${(a.headline || "").slice(0, 50)}`;
    const fbVal = _articleFeedback[fbKey] || "";
    const fbHtml = `
      <span class="inline-flex items-center gap-1.5">
        <span class="text-[10px] text-[#94A3B8] hidden sm:inline">Penilaian tepat?</span>
        <button type="button" onclick="rateArticleFeedback('${escapeHtml(fbKey)}', 'up')" class="px-1.5 py-0.5 rounded border text-[10px] ${fbVal === 'up' ? 'bg-[#DCFCE7] border-[#86EFAC] text-[#166534] font-semibold' : 'border-[#E2E8F0] dark:border-[#2A2F3A] text-[#64748B] hover:border-[#16A34A]'}">&#128077;</button>
        <button type="button" onclick="rateArticleFeedback('${escapeHtml(fbKey)}', 'down')" class="px-1.5 py-0.5 rounded border text-[10px] ${fbVal === 'down' ? 'bg-[#FEE2E2] border-[#FECACA] text-[#991B1B] font-semibold' : 'border-[#E2E8F0] dark:border-[#2A2F3A] text-[#64748B] hover:border-[#DC2626]'}">&#128078;</button>
      </span>
    `;

    const linkHtml = a.url
      ? `<a href="${escapeHtml(a.url)}" target="_blank" rel="noopener noreferrer" class="text-xs font-semibold text-[#0F766E] dark:text-[#2DD4BF] hover:underline">Baca Sumber &rarr;</a>`
      : `<span class="text-[11px] text-[#94A3B8]">Ringkasan RSS</span>`;

    return `
      <article class="rounded-2xl bg-white dark:bg-[#14171D] border border-[#E5E7EB] dark:border-[#22262E] p-4 sm:p-5 space-y-2.5 hover:border-[#CBD5E1] dark:hover:border-[#334155] transition">
        <div class="flex items-start justify-between gap-3">
          <div class="flex flex-wrap items-center gap-1.5">
            <span class="px-2 py-0.5 rounded bg-[#F1F5F9] dark:bg-[#1E222A] text-[#334155] dark:text-[#CBD5E1] text-[10px] font-bold uppercase tracking-wide">
              ${escapeHtml(a.topic_label || "Ekonomi")}
            </span>
            ${kindBadge}
            ${freshBadge}
            <span class="text-xs font-semibold ${sentColor}">&bull; ${sentLabel}</span>
            ${cbBadge}
            ${clusterBadge}
          </div>
          <div class="text-right shrink-0">
            <div class="text-base font-bold tabular-nums leading-none ${scoreColor}">${Number(a.impact_score_10 || 5).toFixed(1)}</div>
            <div class="text-[10px] text-[#94A3B8]">/ 10</div>
          </div>
        </div>

        <h3 class="text-sm sm:text-base font-bold text-[#0F172A] dark:text-white leading-snug">
          ${escapeHtml(a.headline)}
        </h3>

        <div class="rounded-xl bg-[#F8FAFC] dark:bg-[#181C24] border border-[#F1F5F9] dark:border-[#242936] px-3.5 py-2.5 text-xs text-[#334155] dark:text-[#CBD5E1] leading-relaxed space-y-1.5">
          <div>
            <span class="font-semibold text-[#0F766E] dark:text-[#2DD4BF] mr-1">Dampak ke saham:</span>
            ${escapeHtml(a.impact_summary || a.verification_explanation || "-")}
          </div>
          ${triggersHtml}
        </div>

        <div class="flex flex-wrap items-center justify-between gap-2 pt-0.5 text-[11px] text-[#64748B] dark:text-[#94A3B8]">
          <span>${escapeHtml(a.source || "Media Finansial")}${alsoOthers.length ? ` (+${alsoOthers.length} media: ${escapeHtml(alsoOthers.slice(0, 2).join(", "))})` : ""} &bull; ${escapeHtml(a.published_at || "Terbaru")}</span>
          <div class="flex items-center gap-3">
            ${fbHtml}
            ${linkHtml}
          </div>
        </div>
      </article>
    `;
  }).join("");

  if (moreWrap && moreBtn) {
    if (filtered.length > 6 && !_showAllNews) {
      moreWrap.classList.remove("hidden");
      moreBtn.textContent = `Tampilkan ${filtered.length - 6} berita lainnya`;
    } else {
      moreWrap.classList.add("hidden");
    }
  }
}

/* ==================== POPULAR BEI TICKERS GRID ==================== */
function renderPopularGrid() {
  const grid = document.getElementById("u-popular-grid");
  if (!grid) return;

  const list = _allTickers.length
    ? _allTickers.slice(0, 10)
    : [
        { ticker: "BMRI.JK", code: "BMRI", name: "Bank Mandiri" },
        { ticker: "BBCA.JK", code: "BBCA", name: "Bank Central Asia" },
        { ticker: "BBRI.JK", code: "BBRI", name: "Bank Rakyat Indonesia" },
        { ticker: "BBNI.JK", code: "BBNI", name: "Bank Negara Indonesia" },
        { ticker: "ASII.JK", code: "ASII", name: "Astra International" },
        { ticker: "TLKM.JK", code: "TLKM", name: "Telkom Indonesia" },
        { ticker: "ADRO.JK", code: "ADRO", name: "Alamtri Resources" },
        { ticker: "ANTM.JK", code: "ANTM", name: "Aneka Tambang" },
        { ticker: "PTBA.JK", code: "PTBA", name: "Bukit Asam" },
        { ticker: "^JKSE", code: "IHSG", name: "Indeks Harga Saham Gabungan" },
      ];

  grid.innerHTML = list.map((t) => {
    const isActive = t.ticker === _currentTicker;
    return `
      <button onclick="loadStockPage('${escapeHtml(t.ticker)}')"
        class="text-left rounded-xl p-3 border transition ${
          isActive
            ? "bg-[#F0FDFA] dark:bg-[rgba(15,118,110,0.18)] border-[#0F766E] ring-1 ring-[#0F766E]/30"
            : "bg-white dark:bg-[#14171D] border-[#E5E7EB] dark:border-[#22262E] hover:border-[#0F766E]"
        }">
        <div class="flex items-center justify-between">
          <span class="font-bold text-xs text-[#0F766E] dark:text-[#2DD4BF]">${escapeHtml(t.code)}</span>
          <span class="text-[10px] text-[#94A3B8]">&rarr;</span>
        </div>
        <div class="text-[11px] text-[#475569] dark:text-[#94A3B8] truncate mt-0.5">${escapeHtml(t.name)}</div>
      </button>
    `;
  }).join("");
}

/* ==================== FEEDBACK, CEK BERITA & COMPARE MODALS ==================== */
function rateArticleFeedback(key, val) {
  _articleFeedback[key] = (_articleFeedback[key] === val) ? "" : val;
  _saveJsonStore("ps_art_feedback", _articleFeedback);
  renderNewsList();
}

function openCheckerModal() {
  const m = document.getElementById("modal-news-checker");
  if (m) m.classList.remove("hidden");
}

function closeCheckerModal() {
  const m = document.getElementById("modal-news-checker");
  if (m) m.classList.add("hidden");
}

function fillCheckerExample() {
  document.getElementById("chk-headline").value = "IHSG Kebakaran dan Ambruk Terjun Bebas di Awal Perdagangan!";
  document.getElementById("chk-body").value = "Meski judul terdengar panik, koreksi pasar sangat tipis dan wajar. Investor asing justru mencatat beli bersih pada saham perbankan berfundamental kuat dengan pertumbuhan laba solid.";
}

async function runCustomNewsCheck() {
  const h = (document.getElementById("chk-headline").value || "").trim();
  const b = (document.getElementById("chk-body").value || "").trim();
  const out = document.getElementById("chk-result");
  const btn = document.getElementById("btn-run-checker");
  if (!h) {
    out.classList.remove("hidden");
    out.innerHTML = `<span class="text-[#DC2626] font-medium">Silakan isi judul berita terlebih dahulu.</span>`;
    return;
  }
  btn.disabled = true;
  btn.textContent = "Menganalisis...";
  try {
    const res = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        articles: [{ headline: h, body: b, source: "Input Pengguna", scope: "TICKER_SPECIFIC" }],
        ticker: _currentTicker,
      }),
    });
    if (!res.ok) throw new Error("Gagal menganalisis berita");
    const data = await res.json();
    const art = (data.articles_analysis || [])[0];
    if (!art) throw new Error("Hasil tidak tersedia");
    const bucket = art.sentiment_bucket || "NEUTRAL";
    const sentLbl = bucket === "POSITIVE" ? "Positif" : bucket === "NEGATIVE" ? "Negatif" : "Netral";
    const sentCls = bucket === "POSITIVE" ? "text-[#16A34A]" : bucket === "NEGATIVE" ? "text-[#DC2626]" : "text-[#64748B]";
    const trig = (art.headline_tokens || [])
      .filter((t) => Math.abs(Number(t.adjusted_score || 0)) >= 0.25)
      .slice(0, 4)
      .map((t) => `${escapeHtml(t.token)} (${Number(t.adjusted_score) > 0 ? "+" : "-"})`)
      .join(", ");

    out.classList.remove("hidden");
    out.innerHTML = `
      <div class="flex items-center justify-between">
        <div class="flex flex-wrap items-center gap-1.5">
          <span class="font-bold text-sm ${sentCls}">${sentLbl}</span>
          <span class="px-2 py-0.5 rounded bg-[#E0F2FE] text-[#0369A1] text-[10px] font-semibold">${escapeHtml(art.news_kind_label || "Fakta / Kejadian")}</span>
          ${art.is_clickbait_filtered ? `<span class="px-2 py-0.5 rounded bg-[#FCE7F3] text-[#9D174D] text-[10px] font-semibold">Judul Lebay · Fokus ke Isi</span>` : `<span class="px-2 py-0.5 rounded bg-[#DCFCE7] text-[#166534] text-[10px] font-semibold">Judul Sesuai Isi</span>`}
        </div>
        <span class="font-mono font-bold text-sm ${sentCls}">${Number(art.impact_score_10 || 5).toFixed(1)} / 10</span>
      </div>
      <p class="text-[#334155] dark:text-[#CBD5E1] leading-relaxed">${escapeHtml(art.impact_summary || "-")}</p>
      ${trig ? `<div class="text-[11px] text-[#64748B]">Kata kunci pemicu di judul: <strong>${trig}</strong></div>` : ""}
    `;
  } catch (e) {
    out.classList.remove("hidden");
    out.innerHTML = `<span class="text-[#DC2626]">Gagal memproses berita. Silakan coba lagi.</span>`;
  } finally {
    btn.disabled = false;
    btn.textContent = "Analisis Berita →";
  }
}

function openCompareModal() {
  const m = document.getElementById("modal-compare");
  const code = _currentTicker === "^JKSE" ? "IHSG" : _currentTicker.replace(".JK", "");
  document.getElementById("cmp-left-code").textContent = code;
  const sel = document.getElementById("cmp-select-ticker");
  if (sel && sel.value === _currentTicker) {
    sel.value = _currentTicker === "BBCA.JK" ? "BMRI.JK" : "BBCA.JK";
  }
  if (m) m.classList.remove("hidden");
}

function closeCompareModal() {
  const m = document.getElementById("modal-compare");
  if (m) m.classList.add("hidden");
}

async function runStockComparison() {
  if (!_currentData) return;
  const other = document.getElementById("cmp-select-ticker").value;
  const box = document.getElementById("cmp-result");
  const btn = document.getElementById("btn-run-compare");
  btn.disabled = true;
  btn.textContent = "Memuat...";
  box.innerHTML = `<span class="text-[#64748B]">Mengambil data saham pembanding...</span>`;
  try {
    const res = await fetch("/api/live-stock-analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticker: other, max_articles: 10 }),
    });
    if (!res.ok) throw new Error("Gagal mengambil pembanding");
    const d2 = await res.json();
    const d1 = _currentData;

    const colHtml = (d) => {
      const s = d.stock_info || {};
      const u = d.user_summary || {};
      const c = u.counts || {};
      const ret = Number(s.daily_return_pct || 0);
      const retCls = ret >= 0 ? "text-[#16A34A]" : "text-[#DC2626]";
      return `
        <div class="rounded-xl bg-[#F8FAFC] dark:bg-[#181C24] border border-[#E2E8F0] dark:border-[#262B35] p-4 space-y-2">
          <div class="flex items-center justify-between">
            <strong class="text-sm text-[#0F172A] dark:text-white">${escapeHtml(s.code)}</strong>
            <span class="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-white dark:bg-[#14171D] border border-[#E2E8F0] dark:border-[#2A2F3A]">${escapeHtml(u.overall_badge || "-")}</span>
          </div>
          <div class="text-base font-bold tabular-nums text-[#0F172A] dark:text-white">
            ${fmtPrice(s.last_close, s.ticker)} <span class="text-xs ${retCls}">(${ret >= 0 ? "+" : ""}${ret.toFixed(2)}%)</span>
          </div>
          <div class="space-y-1 text-[11px] text-[#475569] dark:text-[#CBD5E1] pt-1 border-t border-[#E2E8F0] dark:border-[#262B35]">
            <div class="flex justify-between"><span>Suasana Berita</span><strong>${escapeHtml(u.mood_label || "-")}</strong></div>
            <div class="flex justify-between"><span>Keyakinan Sistem</span><strong>${Number(u.confidence_pct || 0)}% (${escapeHtml(d.decision)})</strong></div>
            <div class="flex justify-between"><span>Fakta / Opini</span><strong>${c.factual || 0} Fakta · ${c.opinion || 0} Opini</strong></div>
            <div class="flex justify-between"><span>Judul Disaring</span><strong>${c.clickbait_filtered || 0} berita</strong></div>
          </div>
        </div>
      `;
    };
    box.innerHTML = `<div class="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">${colHtml(d1)}${colHtml(d2)}</div>`;
  } catch (e) {
    box.innerHTML = `<span class="text-[#DC2626]">Gagal memuat data saham pembanding.</span>`;
  } finally {
    btn.disabled = false;
    btn.textContent = "Bandingkan →";
  }
}

/* ==================== BOOT ==================== */
document.addEventListener("DOMContentLoaded", () => {
  initUserTheme();
  loadMarketPulse();
  initTickersAndSearch();

  const params = new URLSearchParams(window.location.search);
  const initialTicker = params.get("ticker") || "BMRI.JK";
  loadStockPage(initialTicker);
});
