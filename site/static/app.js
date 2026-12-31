/* HOSE Wyckoff Quant Terminal — Interactive Dashboard & Phase Chart Controller */

const state = {
  overview: null,
  backtest: null,
  paper: null,
  paperMode: "live",
  paperWired: false,
  currentCode: null,
  currentDetail: null,
  filterStage: "STAGE_1_ACCUMULATION",
  atcTab: "buy_ready",
  atcCollapsed: false,
  lastSeenScanTs: "",
  liveEnabled: true,
  liveLocked: false,
  liveState: "INIT",
  liveLastTick: "",
  expandedChart: false,
  charts: {
    main: null,
    candle: null,
    ma20: null,
    ma50: null,
    ma200: null,
    vol: null,
    volHist: null,
    volMa20: null,
    rs: null,
    rsLine: null,
    flowHist: null,
    vni: null,
    vniCandle: null,
    vniMa20: null,
    vniMa50: null,
    vniMa200: null,
    bt: null,
    btSeries: [],
    paper: null,
    paperSeries: [],
  },
  priceLines: [],
  dateToLogical: new Map(),
  candleByTime: new Map(),
  syncLock: false,
  screenerSort: { col: "", dir: "desc" },
  atcSort: { col: "", dir: "desc" },
  closedExpanded: {},
  logExpanded: {},
};

function withCacheBust(url) {
  if (!window.WQ_STATIC_MODE) return url;
  const v = window.WQ_BUILD_VERSION;
  if (!v) return url;
  return `${url}${url.includes("?") ? "&" : "?"}v=${encodeURIComponent(v)}`;
}

function dataFetchOpts(extra = {}) {
  const canCache = Boolean(window.WQ_STATIC_MODE && window.WQ_BUILD_VERSION);
  return { cache: canCache ? "default" : "no-store", ...extra };
}

function unpackStockDetail(detail) {
  if (!detail || detail.series || !detail.series_compact) return detail;
  const sc = detail.series_compact;
  const tList = sc.t || [];
  const oL = sc.o || [], hL = sc.h || [], lL = sc.l || [], cL = sc.c || [];
  const rcL = sc.rc || [], pcL = sc.pc || [], vL = sc.v || [];
  const m2L = sc.m2 || [], m5L = sc.m5 || [], m20L = sc.m20 || [];
  const vm2L = sc.vm2 || [], rsL = sc.rs || [], ffL = sc.ff || [], pfL = sc.pf || [];
  const candles = [], volumes = [], ma20 = [], ma50 = [], ma200 = [], vol_ma20 = [], rs_line = [], flows = [];
  for (let i = 0; i < tList.length; i++) {
    const d = tList[i];
    const o = oL[i], h = hL[i], l = lL[i], c = cL[i];
    const vol = i < vL.length ? vL[i] : 0;
    candles.push({
      time: d, open: o, high: h, low: l, close: c,
      raw_close: i < rcL.length ? rcL[i] : c,
      pct_change: i < pcL.length ? pcL[i] : 0,
    });
    volumes.push({
      time: d, value: vol,
      color: c >= o ? "rgba(16, 185, 129, 0.55)" : "rgba(239, 68, 68, 0.55)",
    });
    if (i < m2L.length && m2L[i] !== null && m2L[i] !== undefined) ma20.push({ time: d, value: m2L[i] });
    if (i < m5L.length && m5L[i] !== null && m5L[i] !== undefined) ma50.push({ time: d, value: m5L[i] });
    if (i < m20L.length && m20L[i] !== null && m20L[i] !== undefined) ma200.push({ time: d, value: m20L[i] });
    if (i < vm2L.length && vm2L[i] !== null && vm2L[i] !== undefined) vol_ma20.push({ time: d, value: vm2L[i] });
    if (i < rsL.length && rsL[i] !== null && rsL[i] !== undefined) rs_line.push({ time: d, value: rsL[i] });
    const fb = i < ffL.length ? Number(ffL[i] || 0) : 0;
    const pb = i < pfL.length ? Number(pfL[i] || 0) : 0;
    const nb = Number((fb + pb).toFixed(3));
    flows.push({
      time: d, foreign: fb, prop: pb, value: nb,
      color: nb >= 0 ? "rgba(6, 182, 212, 0.75)" : "rgba(249, 115, 22, 0.75)",
    });
  }
  detail.series = { candles, volumes, ma20, ma50, ma200, vol_ma20, rs_line, flows };
  return detail;
}

function humanizeErrorMsg(raw) {
  const s = String(raw ?? "").trim();
  if (/Failed to fetch|NetworkError|Load failed/i.test(s)) {
    return "Không kết nối được máy chủ dữ liệu (kiểm tra kết nối mạng hoặc tiến trình web_app.py).";
  }
  if (/^HTTP\s+5\d\d/i.test(s)) {
    return `Máy chủ đang bận hoặc gặp sự cố tạm thời (${s}).`;
  }
  if (/^HTTP\s+404/i.test(s)) {
    return "Không tìm thấy tài nguyên yêu cầu trên máy chủ.";
  }
  return s;
}

function showToast(msg, duration = 3600, opts = {}) {
  const el = document.getElementById("toast");
  if (!el) return;
  const cleanMsg = humanizeErrorMsg(msg);
  const isErr = Boolean(opts.isError) || /^(Lỗi|Không thể|Chưa tải được|Không khớp được)/i.test(cleanMsg);
  clearTimeout(showToast._timer);
  el.classList.toggle("is-error", isErr);

  if (isErr) {
    el.innerHTML = "";
    const txt = document.createElement("span");
    txt.textContent = cleanMsg;
    el.appendChild(txt);
    if (typeof opts.onRetry === "function") {
      const retryBtn = document.createElement("button");
      retryBtn.type = "button";
      retryBtn.className = "btn btn-sm btn-accent toast-close-btn";
      retryBtn.textContent = "Thử lại";
      retryBtn.addEventListener("click", () => {
        el.classList.remove("show", "is-error");
        opts.onRetry();
      });
      el.appendChild(retryBtn);
    }
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn btn-sm toast-close-btn";
    closeBtn.textContent = "Đóng";
    closeBtn.setAttribute("aria-label", "Đóng thông báo lỗi");
    closeBtn.addEventListener("click", () => el.classList.remove("show", "is-error"));
    el.appendChild(closeBtn);
    el.classList.add("show");
    return;
  }

  el.textContent = cleanMsg;
  el.classList.add("show");
  showToast._timer = setTimeout(() => el.classList.remove("show"), duration);
}

const _VI_INT_FMT = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const _NUM_FMT_CACHE = new Map();

function fmtNum(v, dec = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  let fmt = _NUM_FMT_CACHE.get(dec);
  if (!fmt) {
    fmt = new Intl.NumberFormat("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
    _NUM_FMT_CACHE.set(dec, fmt);
  }
  return fmt.format(Number(v));
}

function fmtInt(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  return _VI_INT_FMT.format(Math.round(Number(v)));
}

function askConfirmModal({ title = "Xác nhận thao tác", html = "", confirmText = "Xác nhận", danger = true }) {
  return new Promise((resolve) => {
    const backdrop = document.getElementById("confirm-modal-backdrop");
    const titleEl = document.getElementById("confirm-modal-title");
    const bodyEl = document.getElementById("confirm-modal-body");
    const okBtn = document.getElementById("btn-confirm-ok");
    const cancelBtn = document.getElementById("btn-confirm-cancel");
    const cancelTop = document.getElementById("btn-confirm-cancel-top");
    if (!backdrop || !okBtn || !cancelBtn || !bodyEl) {
      resolve(window.confirm(html.replace(/<[^>]+>/g, "")));
      return;
    }
    const prevFocus = document.activeElement;
    if (titleEl) titleEl.textContent = title;
    bodyEl.innerHTML = html;
    okBtn.textContent = confirmText;
    okBtn.className = danger ? "btn btn-danger" : "btn btn-accent";
    backdrop.style.display = "flex";

    const cleanup = (ans) => {
      backdrop.style.display = "none";
      okBtn.removeEventListener("click", onOk);
      cancelBtn.removeEventListener("click", onCancel);
      cancelTop?.removeEventListener("click", onCancel);
      backdrop.removeEventListener("click", onBackdrop);
      backdrop.removeEventListener("keydown", onKey);
      if (prevFocus && typeof prevFocus.focus === "function") {
        try { prevFocus.focus(); } catch (_) {}
      }
      resolve(ans);
    };
    const onOk = () => cleanup(true);
    const onCancel = () => cleanup(false);
    const onBackdrop = (ev) => { if (ev.target === backdrop) cleanup(false); };
    const onKey = (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        cleanup(false);
      } else if (ev.key === "Tab") {
        const focusables = [cancelTop, cancelBtn, okBtn].filter(Boolean);
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (ev.shiftKey && document.activeElement === first) {
          ev.preventDefault();
          last.focus();
        } else if (!ev.shiftKey && document.activeElement === last) {
          ev.preventDefault();
          first.focus();
        }
      }
    };
    okBtn.addEventListener("click", onOk);
    cancelBtn.addEventListener("click", onCancel);
    cancelTop?.addEventListener("click", onCancel);
    backdrop.addEventListener("click", onBackdrop);
    backdrop.addEventListener("keydown", onKey);
    setTimeout(() => cancelBtn.focus(), 15);
  });
}

function fmtSign(v, dec = 2, suffix = "%") {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const n = Number(v);
  return `${n >= 0 ? "+" : ""}${n.toFixed(dec)}${suffix}`;
}

function stageBadgeInfo(stageOrKey) {
  if (stageOrKey === 2 || stageOrKey === "STAGE_2_MARKUP") {
    return { short: "GĐ 2", text: "GĐ 2: Đẩy giá", cls: "badge-gd-2", scoreLabel: "Điểm GĐ 2" };
  }
  if (stageOrKey === 3 || stageOrKey === "STAGE_3_DISTRIBUTION") {
    return { short: "GĐ 3", text: "GĐ 3: Phân phối", cls: "badge-gd-3", scoreLabel: "Rủi ro Phân phối" };
  }
  if (stageOrKey === 4 || stageOrKey === "STAGE_4_MARKDOWN") {
    return { short: "GĐ 4", text: "GĐ 4: Đè giá", cls: "badge-gd-4", scoreLabel: "Rủi ro Đè giá" };
  }
  return { short: "GĐ 1", text: "GĐ 1: Tích lũy", cls: "badge-gd-1", scoreLabel: "Điểm" };
}

function cleanViRuleText(raw) {
  return String(raw || "")
    .replace(/\(close_pos\s*>=\s*0\.65\)/gi, "(ở 1/3 trên của nến)")
    .replace(/Xác nhận trễ\s*>=\s*2\/3\s*phiên\s*\(giá\s*&\s*KL\)/gi, "Ổn định trong giai đoạn hiện tại");
}

function formatOhlcReadoutHtml(bar, phaseHtml) {
  const chgCls = bar.pct_change >= 0 ? "pos" : "neg";
  return `
    <span>Phiên: <strong style="color:var(--text-primary)">${bar.time}</strong></span>
    <span>O: <strong>${bar.open.toFixed(2)}</strong></span>
    <span>H: <strong>${bar.high.toFixed(2)}</strong></span>
    <span>L: <strong>${bar.low.toFixed(2)}</strong></span>
    <span>C: <strong>${bar.close.toFixed(2)}</strong> <span class="${chgCls}">(${fmtSign(bar.pct_change, 2)})</span></span>
    <span>Khớp: <strong>${Number(bar.raw_close ?? bar.close ?? 0).toFixed(2)}k</strong></span>
    <span>${phaseHtml}</span>
  `;
}

function phaseBadgeClass(phase) {
  if (!phase) return "badge-phase-Undef";
  if (phase.includes("Failed") || phase === "Breakdown") return "badge-phase-Fail";
  if (phase.includes("Phase E")) return "badge-phase-E";
  if (phase.includes("Phase D")) return "badge-phase-D";
  if (phase.includes("Phase C")) return "badge-phase-C";
  if (phase.includes("Phase B")) return "badge-phase-B";
  if (phase.includes("Phase A")) return "badge-phase-A";
  return "badge-phase-Undef";
}

function scoreClass(score, stageNum = 1) {
  if (stageNum === 3 || stageNum === 4 || stageNum === "STAGE_3_DISTRIBUTION" || stageNum === "STAGE_4_MARKDOWN") {
    if (score >= 75) return "score-danger";
    if (score >= 60) return "score-warn";
    return "score-low";
  }
  if (score >= 75) return "score-high";
  if (score >= 65) return "score-mid";
  return "score-low";
}

function isMobileViewport() {
  return window.innerWidth <= 768;
}

function applyTabLayout(target) {
  const navTarget = target === "chart-full" ? "screener" : target;
  const buttons = document.querySelectorAll(".tab-btn");
  buttons.forEach((b) => {
    const isAct = b.dataset.tab === navTarget;
    b.classList.toggle("active", isAct);
    b.setAttribute("aria-selected", String(isAct));
  });

  const screenerPane = document.getElementById("tab-screener");
  const mktPane = document.getElementById("tab-market");
  const btPane = document.getElementById("tab-backtest");
  const paperPane = document.getElementById("tab-paper");
  if (paperPane) paperPane.classList.remove("active");
  const w1cPane = document.getElementById("tab-w1c-advise");
  if (w1cPane) w1cPane.classList.remove("active");
  const liveMduPane = document.getElementById("tab-live-mdu");
  if (liveMduPane) liveMduPane.classList.remove("active");
  const splitEl = document.getElementById("workspace-split");
  const screenerPanel = document.getElementById("screener-panel");
  const detailPanel = document.getElementById("detail-panel");
  const kpiGrid = document.getElementById("kpi-grid");
  const cbBar = document.getElementById("cycle-breadth-bar");
  const atcPanel = document.getElementById("atc-screener-panel");
  const tbBar = document.getElementById("trader-briefing-bar");
  const cmdPanel = document.querySelector(".command-overview-panel");

  screenerPane.classList.remove("active");
  mktPane.classList.remove("active");
  btPane.classList.remove("active");

  if (target === "screener") {
    screenerPane.classList.add("active");
    state.expandedChart = false;
    screenerPanel.style.display = "";
    kpiGrid.style.display = "";
    if (cbBar) cbBar.style.display = "";
    if (atcPanel) atcPanel.style.display = "";
    if (tbBar) tbBar.style.display = "";
    if (cmdPanel) cmdPanel.style.display = "";
    detailPanel.style.display = isMobileViewport() ? "none" : "";
    splitEl.style.gridTemplateColumns = "";
    document.getElementById("main-chart-wrap").classList.remove("tall");
    document.getElementById("btn-toggle-expand").textContent = "Toàn màn hình";
    setTimeout(resizeCharts, 40);
  } else if (target === "chart-full") {
    screenerPane.classList.add("active");
    state.expandedChart = true;
    screenerPanel.style.display = "none";
    kpiGrid.style.display = "none";
    if (cbBar) cbBar.style.display = "none";
    if (atcPanel) atcPanel.style.display = "none";
    if (tbBar) tbBar.style.display = "none";
    if (cmdPanel) cmdPanel.style.display = "none";
    detailPanel.style.display = "";
    splitEl.style.gridTemplateColumns = "1fr";
    document.getElementById("main-chart-wrap").classList.add("tall");
    document.getElementById("btn-toggle-expand").textContent = "Thu về 2 cột";
    setTimeout(resizeCharts, 40);
  } else if (target === "market") {
    mktPane.classList.add("active");
    renderMarketTab();
  } else if (target === "backtest") {
    btPane.classList.add("active");
    loadBacktestData();
  } else if (target === "paper") {
    if (paperPane) paperPane.classList.add("active");
    loadPaperTradingData();
  } else if (target === "w1c-advise") {
    if (w1cPane) w1cPane.classList.add("active");
    loadW1cAdvisor();
  } else if (target === "live-mdu") {
    if (liveMduPane) liveMduPane.classList.add("active");
    loadLiveMduTab();
  }
  state.activeTab = target;
}

function initTabs() {
  state.activeTab = "screener";
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyTabLayout(btn.dataset.tab));
  });

  document.getElementById("btn-toggle-expand").addEventListener("click", () => {
    const nextTab = state.expandedChart ? "screener" : "chart-full";
    applyTabLayout(nextTab);
  });

  const mobileBackBtn = document.getElementById("btn-mobile-back");
  if (mobileBackBtn) {
    mobileBackBtn.addEventListener("click", () => {
      applyTabLayout("screener");
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }

  window.addEventListener("resize", () => {
    if (state.activeTab === "screener") {
      document.getElementById("detail-panel").style.display = isMobileViewport() ? "none" : "";
    }
  });
  applyTabLayout("screener");
}

function isLightTheme() {
  return document.documentElement.getAttribute("data-theme") === "light";
}

function getChartThemeTokens() {
  return isLightTheme()
    ? {
        bg: "#ffffff",
        text: "#636368",
        grid: "rgba(0, 0, 0, 0.045)",
        border: "rgba(0, 0, 0, 0.08)",
        up: "#24b34b",
        down: "#ff3b30",
        ma20: "#0071e3",
        ma50: "#ff9500",
        ma200: "#af52de",
        volMa: "#ff9500",
        rs: "#0071e3",
        tagBg: "rgba(255, 255, 255, 0.94)",
        target: "#0071e3",
        resist: "#c96a00",
        stop: "#d70015",
        support: "#15803d",
        btQual: "#24b34b",
        btHigh: "#0071e3",
        btCtrl: "#ff3b30",
        paperAi: "#0071e3",
        paperW1c: "#24b34b",
        paperVni: "#ff9500",
      }
    : {
        bg: "#1c1c1e",
        text: "#a4a4ab",
        grid: "rgba(255, 255, 255, 0.055)",
        border: "rgba(255, 255, 255, 0.10)",
        up: "#44d96b",
        down: "#ff6961",
        ma20: "#57abff",
        ma50: "#ffd426",
        ma200: "#bf5af2",
        volMa: "#ffd426",
        rs: "#57abff",
        tagBg: "rgba(28, 28, 30, 0.94)",
        target: "#57abff",
        resist: "#ffd426",
        stop: "#ff6961",
        support: "#44d96b",
        btQual: "#44d96b",
        btHigh: "#57abff",
        btCtrl: "#ff6961",
        paperAi: "#57abff",
        paperW1c: "#44d96b",
        paperVni: "#ffd426",
      };
}

function resolveOverlaySegColor(seg) {
  const ph = String(seg.phase || "");
  if (isLightTheme()) {
    if (ph.includes("Phase A")) return "#b81828";
    if (ph.includes("Phase B")) return "#0066cc";
    if (ph.includes("Phase C")) return "#945200";
    if (ph.includes("Phase D")) return "#116b32";
    if (ph.includes("Phase E")) return "#b54708";
    return "#4b5b70";
  }
  if (ph.includes("Phase A")) return "#ff6961";
  if (ph.includes("Phase B")) return "#57abff";
  if (ph.includes("Phase C")) return "#ffd426";
  if (ph.includes("Phase D")) return "#44d96b";
  if (ph.includes("Phase E")) return "#ff7a33";
  return "#a4a4ab";
}

window.applyThemeToAllCharts = function () {
  const tk = getChartThemeTokens();
  const baseOpts = {
    layout: { background: { type: "solid", color: tk.bg }, textColor: tk.text },
    grid: { vertLines: { color: tk.grid }, horzLines: { color: tk.grid } },
    rightPriceScale: { borderColor: tk.border },
    timeScale: { borderColor: tk.border },
  };
  [state.charts.main, state.charts.vol, state.charts.rs, state.charts.vni, state.charts.bt, state.charts.paper].forEach((ch) => {
    if (ch) ch.applyOptions(baseOpts);
  });
  if (state.charts.rs) {
    state.charts.rs.applyOptions({ leftPriceScale: { borderColor: tk.border } });
  }
  const cOpts = { upColor: tk.up, downColor: tk.down, borderUpColor: tk.up, borderDownColor: tk.down, wickUpColor: tk.up, wickDownColor: tk.down };
  if (state.charts.candle) state.charts.candle.applyOptions(cOpts);
  if (state.charts.vniCandle) state.charts.vniCandle.applyOptions(cOpts);
  if (state.charts.ma20) state.charts.ma20.applyOptions({ color: tk.ma20 });
  if (state.charts.ma50) state.charts.ma50.applyOptions({ color: tk.ma50 });
  if (state.charts.ma200) state.charts.ma200.applyOptions({ color: tk.ma200 });
  if (state.charts.volMa20) state.charts.volMa20.applyOptions({ color: tk.volMa });
  if (state.charts.rsLine) state.charts.rsLine.applyOptions({ color: tk.rs });
  if (state.charts.vniMa20) state.charts.vniMa20.applyOptions({ color: tk.ma20 });
  if (state.charts.vniMa50) state.charts.vniMa50.applyOptions({ color: tk.ma50 });
  if (state.charts.vniMa200) state.charts.vniMa200.applyOptions({ color: tk.ma200 });
  if (state.charts.btSeries && state.charts.btSeries.length === 3) {
    state.charts.btSeries[0].applyOptions({ color: tk.btQual });
    state.charts.btSeries[1].applyOptions({ color: tk.btHigh });
    state.charts.btSeries[2].applyOptions({ color: tk.btCtrl });
  }
  if (state.charts.paperSeries && state.charts.paperSeries.length === 3) {
    state.charts.paperSeries[0].applyOptions({ color: tk.paperAi });
    state.charts.paperSeries[1].applyOptions({ color: tk.paperW1c });
    state.charts.paperSeries[2].applyOptions({ color: tk.paperVni });
  }
  if (state.currentDetail) {
    renderStockChartAndDetails(state.currentDetail);
  } else {
    requestAnimationFrame(drawPhaseOverlay);
  }
};

function patchChartAttributionA11y() {
  document.querySelectorAll('a[href*="tradingview.com"]').forEach((a, idx) => {
    if (a.id === "tv-attr-logo" && idx > 0) a.removeAttribute("id");
    if (!a.getAttribute("aria-label")) a.setAttribute("aria-label", "TradingView Lightweight Charts");
    const svg = a.querySelector("svg");
    if (svg) svg.setAttribute("aria-hidden", "true");
  });
}

function createStockCharts() {
  const tk = getChartThemeTokens();
  const commonLayout = {
    background: { type: "solid", color: tk.bg },
    textColor: tk.text,
    fontFamily: '"Inter", "IBM Plex Sans", -apple-system, BlinkMacSystemFont, system-ui, sans-serif',
    fontSize: 12,
  };
  const subLayout = { ...commonLayout, attributionLogo: false };
  const commonLocalization = { locale: "vi-VN", dateFormat: "yyyy-MM-dd" };
  const commonGrid = {
    vertLines: { color: tk.grid },
    horzLines: { color: tk.grid },
  };

  const mainEl = document.getElementById("main-chart");
  const mainChart = LightweightCharts.createChart(mainEl, {
    layout: commonLayout,
    localization: commonLocalization,
    grid: commonGrid,
    handleScroll: { vertTouchDrag: false },
    crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
    rightPriceScale: { borderColor: getChartThemeTokens().border, autoScale: true, scaleMargins: { top: 0.15, bottom: 0.10 } },
    timeScale: { borderColor: getChartThemeTokens().border, timeVisible: true, rightOffset: 10, fixLeftEdge: true },
  });

  const candle = mainChart.addCandlestickSeries({
    upColor: tk.up,
    downColor: tk.down,
    borderUpColor: tk.up,
    borderDownColor: tk.down,
    wickUpColor: tk.up,
    wickDownColor: tk.down,
  });
  const ma20 = mainChart.addLineSeries({ color: tk.ma20, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
  const ma50 = mainChart.addLineSeries({ color: tk.ma50, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
  const ma200 = mainChart.addLineSeries({ color: tk.ma200, lineWidth: 1.6, lineStyle: 2, priceLineVisible: false, lastValueVisible: false });

  // Volume subchart
  const volEl = document.getElementById("vol-chart");
  const volChart = LightweightCharts.createChart(volEl, {
    layout: subLayout,
    localization: commonLocalization,
    grid: commonGrid,
    handleScroll: { vertTouchDrag: false },
    rightPriceScale: { borderColor: getChartThemeTokens().border, scaleMargins: { top: 0.22, bottom: 0.10 } },
    timeScale: { borderColor: getChartThemeTokens().border, visible: false, rightOffset: 10, fixLeftEdge: true },
  });
  const volHist = volChart.addHistogramSeries({ priceFormat: { type: "volume" }, priceLineVisible: false });
  const volMa20 = volChart.addLineSeries({ color: tk.volMa, lineWidth: 1.3, priceLineVisible: false, lastValueVisible: false });

  // RS & Flows subchart
  const rsEl = document.getElementById("rs-flow-chart");
  const rsChart = LightweightCharts.createChart(rsEl, {
    layout: subLayout,
    localization: commonLocalization,
    grid: commonGrid,
    handleScroll: { vertTouchDrag: false },
    rightPriceScale: { borderColor: getChartThemeTokens().border, scaleMargins: { top: 0.22, bottom: 0.22 } },
    leftPriceScale: { visible: true, borderColor: getChartThemeTokens().border, scaleMargins: { top: 0.22, bottom: 0.22 } },
    timeScale: { borderColor: getChartThemeTokens().border, rightOffset: 10, fixLeftEdge: true },
  });
  const rsLine = rsChart.addLineSeries({ color: tk.rs, lineWidth: 1.8, priceScaleId: "right", priceLineVisible: false });
  const flowHist = rsChart.addHistogramSeries({ priceScaleId: "left", priceLineVisible: false, lastValueVisible: false });

  state.charts = {
    ...state.charts,
    main: mainChart,
    candle,
    ma20,
    ma50,
    ma200,
    vol: volChart,
    volHist,
    volMa20,
    rs: rsChart,
    rsLine,
    flowHist,
  };

  // Sync visible logical range across the 3 stacked charts + redraw Phase overlay
  const syncCharts = (sourceChart, range) => {
    if (state.syncLock || !range) return;
    state.syncLock = true;
    [mainChart, volChart, rsChart].forEach((c) => {
      if (c !== sourceChart) c.timeScale().setVisibleLogicalRange(range);
    });
    state.syncLock = false;
    requestAnimationFrame(drawPhaseOverlay);
  };

  mainChart.timeScale().subscribeVisibleLogicalRangeChange((r) => syncCharts(mainChart, r));
  volChart.timeScale().subscribeVisibleLogicalRangeChange((r) => syncCharts(volChart, r));
  rsChart.timeScale().subscribeVisibleLogicalRangeChange((r) => syncCharts(rsChart, r));

  // Crosshair OHLCV + Phase readout
  mainChart.subscribeCrosshairMove((param) => {
    if (!param || !param.time || !state.currentDetail) return;
    const bar = state.candleByTime.get(String(param.time));
    if (!bar) return;
    const seg = (state.currentDetail.phase_segments || []).find(
      (s) => bar.time >= s.startDate && bar.time <= s.endDate
    );
    const phaseTxt = seg ? `<span style="color:${seg.border};font-weight:700;">${seg.title}</span>` : "N/A";
    const chgCls = bar.pct_change >= 0 ? "pos" : "neg";
    document.getElementById("ohlc-readout").innerHTML = formatOhlcReadoutHtml(bar, phaseTxt);
  });

  window.addEventListener("resize", resizeCharts);
  new ResizeObserver(resizeCharts).observe(document.getElementById("main-chart-wrap"));
  setTimeout(patchChartAttributionA11y, 50);
}

function resizeCharts() {
  const { main, vol, rs } = state.charts;
  const mainWrap = document.getElementById("main-chart-wrap");
  if (main && mainWrap.clientWidth > 0) {
    main.applyOptions({ width: mainWrap.clientWidth, height: mainWrap.clientHeight });
  }
  const volWrap = document.getElementById("vol-chart");
  if (vol && volWrap.clientWidth > 0) {
    vol.applyOptions({ width: volWrap.clientWidth, height: volWrap.clientHeight });
  }
  const rsWrap = document.getElementById("rs-flow-chart");
  if (rs && rsWrap.clientWidth > 0) {
    rs.applyOptions({ width: rsWrap.clientWidth, height: rsWrap.clientHeight });
  }
  requestAnimationFrame(drawPhaseOverlay);
}

function drawPhaseOverlay() {
  const canvas = document.getElementById("phase-overlay-canvas");
  const wrap = document.getElementById("main-chart-wrap");
  const { main, candle } = state.charts;
  if (!canvas || !wrap || !main || !candle || !state.currentDetail) return;

  const width = wrap.clientWidth;
  const height = wrap.clientHeight;
  if (width <= 0 || height <= 0) return;

  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.floor(width * dpr) || canvas.height !== Math.floor(height * dpr)) {
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const psWidth = main.priceScale("right").width() || 58;
  const plotW = Math.max(0, width - psWidth);
  const plotH = Math.max(0, height - 26);

  ctx.save();
  ctx.beginPath();
  ctx.rect(0, 0, plotW, plotH);
  ctx.clip();

  const ts = main.timeScale();
  const detail = state.currentDetail;

  // 1. Draw Phase A-E background bands & top label strip (logicalToCoordinate requires INTEGER indices)
  if (document.getElementById("chk-phases").checked && detail.phase_segments) {
    const c0 = ts.logicalToCoordinate(0);
    const c1 = ts.logicalToCoordinate(1);
    const barW = c0 !== null && c1 !== null && c1 > c0 ? c1 - c0 : 8;
    const halfBar = barW * 0.5;

    detail.phase_segments.forEach((seg) => {
      const i1 = state.dateToLogical.get(seg.startDate);
      const i2 = state.dateToLogical.get(seg.endDate);
      if (i1 === undefined || i2 === undefined) return;
      const cx1 = ts.logicalToCoordinate(i1);
      const cx2 = ts.logicalToCoordinate(i2);
      if (cx1 === null || cx2 === null) return;
      const x1 = cx1 - halfBar;
      const x2 = cx2 + halfBar;
      const drawX1 = Math.max(0, x1);
      const drawX2 = Math.min(plotW, x2);
      const segW = drawX2 - drawX1;
      if (segW <= 1) return;

      // Vertical shaded background (boosted contrast for Phase A-E)
      ctx.fillStyle = seg.phase === "Pre-Base" ? "rgba(148,163,184,0.04)" : (seg.bg || "rgba(148,163,184,0.12)");
      ctx.fillRect(drawX1, 0, segW, plotH);

      // Colored top accent bar for clear Phase division
      if (seg.phase !== "Pre-Base") {
        ctx.fillStyle = resolveOverlaySegColor(seg);
        ctx.fillRect(drawX1, 0, segW, 3);
      }

      // Left boundary divider
      if (x1 >= 0 && x1 <= plotW) {
        ctx.strokeStyle = resolveOverlaySegColor(seg);
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(x1, 0);
        ctx.lineTo(x1, plotH);
        ctx.stroke();
        ctx.setLineDash([]);
      }

      // Top phase pill banner (uniform Phase A..E codes, mobile-friendly >=14px threshold)
      const isCompactCanvas = width <= 520;
      const minSegForPill = isCompactCanvas ? 13 : 20;
      if (segW >= minSegForPill && seg.phase !== "Pre-Base") {
        const shortName = seg.phase.replace("Phase ", "P.").replace(" (Failed)", "!");
        const labelText = !isCompactCanvas && segW >= 78 ? seg.phase.toUpperCase() : shortName.toUpperCase();
        ctx.font = isCompactCanvas ? '700 11px "IBM Plex Mono", sans-serif' : '700 12px "IBM Plex Mono", sans-serif';
        const textW = ctx.measureText(labelText).width;
        const boxW = Math.min(segW - 2, textW + (isCompactCanvas ? 8 : 12));
        const boxX = drawX1 + (segW - boxW) / 2;
        ctx.fillStyle = getChartThemeTokens().tagBg;
        ctx.strokeStyle = resolveOverlaySegColor(seg);
        ctx.lineWidth = 1;
        ctx.beginPath();
        if (typeof ctx.roundRect === "function") {
          ctx.roundRect(boxX, 7, boxW, 19, 4);
        } else {
          ctx.rect(boxX, 7, boxW, 19);
        }
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = resolveOverlaySegColor(seg);
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(labelText, drawX1 + segW / 2, 16.5, Math.max(8, boxW - 2));
      }
    });
  }

  // 2. Draw horizontal Support / Resistance / Target shaded bands + non-overlapping left tags
  if (document.getElementById("chk-zones").checked && detail.levels && detail.levels.base_found) {
    const lv = detail.levels;
    const drawBand = (lowVal, highVal, fillColor) => {
      const yTop = candle.priceToCoordinate(highVal);
      const yBot = candle.priceToCoordinate(lowVal);
      if (yTop === null || yBot === null) return;
      const top = Math.min(yTop, yBot);
      const h = Math.max(2, Math.abs(yBot - yTop));
      ctx.fillStyle = fillColor;
      ctx.fillRect(0, top, plotW, h);
    };
    drawBand(lv.support_low, lv.support_high, "rgba(16, 185, 129, 0.12)");
    drawBand(lv.resistance_low, lv.resistance_high, "rgba(245, 158, 11, 0.14)");
    drawBand(lv.target_low, lv.target_high, "rgba(6, 182, 212, 0.10)");

    // Left-aligned structural price tags (concise on mobile so candles stay unobscured)
    const yTarget = candle.priceToCoordinate(lv.target_low);
    const tkOv = getChartThemeTokens();
    const isNarrowPlot = width <= 520;
    const rawTags = [
      { price: lv.target_low, text: isNarrowPlot ? `MT ${lv.target_low}–${lv.target_high}` : `Mục tiêu ${lv.target_low}..${lv.target_high}`, color: tkOv.target, yOverride: (yTarget !== null && yTarget < 34) ? 38 : null },
      { price: lv.resistance, text: isNarrowPlot ? `KC ${lv.resistance}` : `Kháng cự ${lv.resistance}`, color: tkOv.resist, yOverride: null },
      { price: lv.invalidation, text: isNarrowPlot ? `SL ${lv.invalidation}` : `SL/Vô hiệu ${lv.invalidation}`, color: tkOv.stop, yOverride: null },
      { price: lv.support, text: isNarrowPlot ? `HT ${lv.support}` : `Hỗ trợ ${lv.support}`, color: tkOv.support, yOverride: null },
    ];
    const tags = rawTags
      .map((t) => ({ ...t, y: t.yOverride !== null ? t.yOverride : candle.priceToCoordinate(t.price) }))
      .filter((t) => t.y !== null && t.y >= 32 && t.y <= plotH - 12)
      .sort((a, b) => a.y - b.y);

    let lastY = -999;
    ctx.font = '600 12px "IBM Plex Mono", sans-serif';
    tags.forEach((t) => {
      const drawY = Math.max(t.y, lastY + 19);
      if (drawY > plotH - 10) return;
      lastY = drawY;
      const tw = ctx.measureText(t.text).width;
      ctx.fillStyle = tkOv.tagBg;
      ctx.strokeStyle = t.color;
      ctx.lineWidth = 1;
      ctx.fillRect(8, drawY - 9, tw + 10, 17);
      ctx.strokeRect(8, drawY - 9, tw + 10, 17);
      ctx.fillStyle = t.color;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(t.text, 13, drawY - 0.5);
    });
  }

  ctx.restore();
}

function renderStockChartAndDetails(detail) {
  state.currentDetail = detail;
  state.currentCode = detail.code;
  document.getElementById("main-chart-wrap")?.classList.remove("is-chart-loading");

  // Header hero
  document.getElementById("det-code").textContent = detail.code;
  const cy = detail.cycle || {};
  const stageNum = cy.cycle_stage_num || 1;
  const cyInfo = stageBadgeInfo(cy.primary_cycle || stageNum);
  const canonPhase = cy.cycle_phase || detail.wyckoff.current_phase || "Phase A";

  const cycBadgeEl = document.getElementById("det-cycle-badge");
  if (cycBadgeEl) {
    cycBadgeEl.textContent = cyInfo.text;
    cycBadgeEl.className = `badge ${cyInfo.cls}`;
  }
  const pBadge = document.getElementById("det-phase-badge");
  pBadge.textContent = stageNum === 1
    ? `${canonPhase} (${detail.wyckoff.phase_confidence}%)`
    : `${canonPhase}${cy.cycle_phase_desc ? " — " + cy.cycle_phase_desc.split("(")[0].trim() : ""}`;
  pBadge.className = `badge ${phaseBadgeClass(canonPhase)}`;
  pBadge.title = cy.cycle_phase_desc || "";

  const preBoBadge = document.getElementById("det-prebo-badge");
  if (stageNum === 1 && detail.wyckoff.is_pre_breakout) {
    preBoBadge.style.display = "inline-flex";
    preBoBadge.textContent = "PRE-BREAKOUT";
    preBoBadge.className = "badge badge-pass";
  } else if (stageNum === 2 && cy.markup && cy.markup.is_continuation) {
    preBoBadge.style.display = "inline-flex";
    preBoBadge.textContent = "TIẾP DIỄN VCP";
    preBoBadge.className = "badge badge-info";
  } else if (stageNum === 3 && cy.distribution_v4 && cy.distribution_v4.is_pre_breakdown) {
    preBoBadge.style.display = "inline-flex";
    preBoBadge.textContent = "SẮP GÃY NỀN";
    preBoBadge.className = "badge badge-warn";
  } else if (stageNum === 4 && cy.markdown) {
    preBoBadge.style.display = "inline-flex";
    if (cy.markdown.group_type === "LATE_MARKDOWN_WATCHLIST") {
      preBoBadge.textContent = "KIỆT SỨC BÁN";
      preBoBadge.className = "badge badge-warn";
    } else {
      preBoBadge.textContent = "ĐÈ GIÁ MẠNH";
      preBoBadge.className = "badge badge-fail";
    }
  } else {
    preBoBadge.style.display = "none";
  }

  const wkBadge = document.getElementById("det-weekly-badge");
  if (wkBadge) {
    wkBadge.style.display = "none";
  }

  const admBadge = document.getElementById("det-admin-badge");
  if (detail.admin_status && detail.admin_status !== "NRM") {
    admBadge.style.display = "inline-flex";
    admBadge.textContent = `Diện kiểm soát: ${detail.admin_status}`;
    admBadge.className = "badge badge-fail";
  } else {
    admBadge.style.display = "none";
  }

  const secL3Suffix = detail.sector_l3 && detail.sector_l3 !== detail.sector ? ` (${detail.sector_l3})` : "";
  const nameSectorTxt = `${detail.company_name} • Ngành: ${detail.sector}${secL3Suffix}`;
  const nameSectorEl = document.getElementById("det-name-sector");
  nameSectorEl.textContent = nameSectorTxt;
  nameSectorEl.title = nameSectorTxt;
  document.getElementById("det-price").textContent = `${fmtInt(Number(detail.summary.raw_close || 0) * 1000)} đ`;
  const chg1 = detail.summary.pct_change_1d;
  const rs20 = detail.summary.rs_20d_pct;
  document.getElementById("det-chg-rs").innerHTML =
    `<span class="${chg1 >= 0 ? "pos" : "neg"}">1D: ${fmtSign(chg1)}</span> • ` +
    `<span class="${rs20 >= 0 ? "pos" : "neg"}">RS 20p: ${fmtSign(rs20)}</span>`;
  const scoreLblEl = document.getElementById("det-score-label");
  if (scoreLblEl) scoreLblEl.textContent = cyInfo.scoreLabel;
  const heroScore = cy.cycle_score !== undefined ? cy.cycle_score : detail.scores.total;
  const detScoreEl = document.getElementById("det-score");
  detScoreEl.textContent = `${fmtNum(heroScore, 1)}/100`;
  detScoreEl.style.color = (stageNum === 3 || stageNum === 4)
    ? (heroScore >= 75 ? "var(--rose)" : "var(--amber)")
    : (heroScore >= 75 ? "var(--emerald)" : "var(--accent)");
  const detScoreSubEl = document.getElementById("det-score-sub");
  if (detScoreSubEl) {
    detScoreSubEl.textContent = "";
  }

  // Populate series
  const { candle, ma20, ma50, ma200, volHist, volMa20, rsLine, flowHist, main } = state.charts;
  const ser = detail.series;

  state.dateToLogical.clear();
  state.candleByTime.clear();
  ser.candles.forEach((c, idx) => {
    state.dateToLogical.set(c.time, idx);
    state.candleByTime.set(c.time, c);
  });

  candle.setData(ser.candles);
  if (ser.candles.length > 0) {
    const lastBar = ser.candles[ser.candles.length - 1];
    const lastSeg = (detail.phase_segments || []).find((s) => lastBar.time >= s.startDate && lastBar.time <= s.endDate);
    const pTxt = lastSeg ? `<strong>${escHtml(lastSeg.title)}</strong>` : escHtml(canonPhase);
    document.getElementById("ohlc-readout").innerHTML = formatOhlcReadoutHtml(lastBar, pTxt);
  }
  const showMas = document.getElementById("chk-mas").checked;
  ma20.setData(showMas ? ser.ma20 : []);
  ma50.setData(showMas ? ser.ma50 : []);
  ma200.setData(showMas ? ser.ma200 : []);
  volHist.setData(ser.volumes);
  volMa20.setData(ser.vol_ma20);
  rsLine.setData(ser.rs_line);
  flowHist.setData(ser.flows);

  // Markers
  const showMarkers = document.getElementById("chk-markers").checked;
  candle.setMarkers(
    showMarkers
      ? (detail.markers || []).map((m) => ({
          time: m.time,
          position: m.position,
          color: m.color,
          shape: m.shape,
          text: m.text,
        }))
      : []
  );

  // Price lines (clean Y-axis badges; text labels painted non-overlapping on left overlay)
  state.priceLines.forEach((pl) => candle.removePriceLine(pl));
  state.priceLines = [];
  if (document.getElementById("chk-zones").checked && detail.levels && detail.levels.base_found) {
    const lv = detail.levels;
    const tkPl = getChartThemeTokens();
    state.priceLines.push(
      candle.createPriceLine({ price: lv.resistance, color: tkPl.resist, lineWidth: 1.5, lineStyle: 2, title: "" }),
      candle.createPriceLine({ price: lv.support, color: tkPl.support, lineWidth: 1.5, lineStyle: 2, title: "" }),
      candle.createPriceLine({ price: lv.invalidation, color: tkPl.stop, lineWidth: 1.5, lineStyle: 1, title: "" }),
      candle.createPriceLine({ price: lv.target_low, color: tkPl.target, lineWidth: 1, lineStyle: 3, title: "" })
    );
  }

  // Re-enable autoScale on Y axes before & after range change so switching tickers (e.g. BFC -> MBB)
  // always rescales prices cleanly even if user previously dragged the Y axis.
  const applyAutoScales = () => {
    main.priceScale("right").applyOptions({ autoScale: true });
    state.charts.vol.priceScale("right").applyOptions({ autoScale: true });
    state.charts.rs.priceScale("right").applyOptions({ autoScale: true });
    state.charts.rs.priceScale("left").applyOptions({ autoScale: true });
  };
  applyAutoScales();

  // Focus visible range nicely around base + pre-base context on default 260 view,
  // or show exact requested window when user switches lookback in static/dynamic mode.
  const lookbackVal = Number(document.getElementById("chart-lookback").value || 260);
  const baseIdx = detail.levels.base_found ? state.dateToLogical.get(detail.levels.base_start_date) : undefined;
  if (lookbackVal === 260 && baseIdx !== undefined && ser.candles.length > 0) {
    const fromIdx = Math.max(0, baseIdx - 32);
    const toIdx = ser.candles.length + 5;
    main.timeScale().setVisibleLogicalRange({ from: fromIdx, to: toIdx });
  } else if (ser.candles.length > lookbackVal) {
    const fromIdx = Math.max(0, ser.candles.length - lookbackVal);
    main.timeScale().setVisibleLogicalRange({ from: fromIdx, to: ser.candles.length + 5 });
  } else {
    main.timeScale().fitContent();
  }
  requestAnimationFrame(() => {
    applyAutoScales();
    drawPhaseOverlay();
  });
  setTimeout(() => {
    applyAutoScales();
    drawPhaseOverlay();
  }, 60);

  const basePrefix = stageNum === 2 ? "Hộp Tái TL" : (stageNum === 3 ? "Hộp PP" : (stageNum === 4 ? "Vùng Đè giá" : "Nền TL"));
  const baseMetaEl = document.getElementById("det-base-meta");
  if (baseMetaEl) {
    baseMetaEl.textContent = detail.levels.base_found
      ? `${basePrefix} ${detail.levels.base_window}p (biên ${Number(detail.levels.base_width_pct).toFixed(1)}%)`
      : "Chưa có hộp nền rõ";
    baseMetaEl.title = detail.levels.base_found
      ? `${basePrefix} ${detail.levels.base_window} phiên (${detail.levels.base_start_date} → ${detail.levels.base_end_date}) • Biên độ ${detail.levels.base_width_pct}%`
      : "";
  }

  const guide = (cy.phase_guide) || {};
  const shortPhLabels = {
    "Phase A": "P.A Chặn đà",
    "Phase B": "P.B Xây nền",
    "Phase C": "P.C Rũ bỏ",
    "Phase D": "P.D Đẩy giá",
    "Phase E": "P.E Bứt thoát",
  };
  [["leg-phase-a", "Phase A"], ["leg-phase-b", "Phase B"], ["leg-phase-c", "Phase C"], ["leg-phase-d", "Phase D"], ["leg-phase-e", "Phase E"]].forEach(([id, ph]) => {
    const el = document.getElementById(id);
    if (el) {
      el.textContent = shortPhLabels[ph] || ph;
      el.title = `${ph}: ${guide[ph] || ph}`;
    }
  });

  // Dynamic 4-Stage 100-point Rubric + concise sub-indicators
  const rubric = cy.stage_rubric || null;
  const rubricTitleEl = document.getElementById("det-rubric-title");
  if (rubricTitleEl) {
    const rawRubTitle = rubric ? rubric.rubric_title : "Thang 100 điểm Tích lũy (GĐ 1)";
    rubricTitleEl.textContent = String(rawRubTitle)
      .replace(/^Bộ\s*\d+\s*[—–-]\s*/i, "")
      .replace(/Bot\s*V8\+\s*\(VSA-Tightness\s*[·•-]\s*GĐ\s*1\)/i, "Tích lũy (GĐ 1)")
      .replace(/\s*&\s*Bẫy hồi/i, "");
  }
  document.getElementById("det-band-short").textContent = rubric ? rubric.band : detail.wyckoff.stage_label;

  const stripMultTag = (s) => String(s || "").replace(/\s*\([×x]\d+(?:\.\d+)?\)/gi, "");
  const rubricBars = rubric && Array.isArray(rubric.bars)
    ? rubric.bars.map((b, i) => [`${i + 1}. ${stripMultTag(b.label)}`, b.val, b.max])
    : [
        ["1. Cấu trúc nền & thời gian", detail.scores.base_structure, 20],
        ["2. Suy yếu áp lực bán", detail.scores.selling_weakness, 20],
        ["3. Hành vi KL & cung cầu", detail.scores.volume_supply_demand, 15],
        ["4. Đáy cao dần & gần kháng cự", detail.scores.hl_and_proximity, 15],
        ["5. Sức mạnh tương đối (RS)", detail.scores.relative_strength, 10],
        ["6. Dấu hiệu SOS / LPS / Spring", detail.scores.sos_lps_breakout, 10],
        ["7. Thanh khoản & R/R", detail.scores.liquidity_rr, 10],
      ];
  const isRiskRubric = Boolean(rubric && rubric.is_risk_rubric);
  document.getElementById("score-bars-container").innerHTML = rubricBars
    .map(([lbl, val, max]) => {
      const pct = Math.min(100, (val / Math.max(max, 1)) * 100);
      return `
        <div class="score-bar-row">
          <div class="score-bar-head"><span>${lbl}</span><strong class="mono">${val}/${max}</strong></div>
          <div class="bar-track"><div class="bar-fill ${isRiskRubric ? "bar-fill-risk" : ""}" style="width:${pct}%"></div></div>
        </div>
      `;
    })
    .join("");

  const exhWrap = document.getElementById("det-exhaustion-bar-wrap");
  if (exhWrap) {
    if (rubric && rubric.exhaustion_score !== null && rubric.exhaustion_score !== undefined) {
      const exVal = Number(rubric.exhaustion_score);
      exhWrap.innerHTML = `
        <div class="exhaust-divider">
          <div class="score-bar-head">
            <span class="gold-text" style="font-weight:600;">Điểm Kiệt sức bán (chuẩn ≥ 70)</span>
            <strong class="mono ${exVal >= 70 ? "pos" : "gold-text"}">${exVal.toFixed(1)}/100</strong>
          </div>
          <div class="bar-track"><div class="bar-fill bar-fill-exhaust" style="width:${Math.min(100, exVal)}%"></div></div>
        </div>
      `;
    } else {
      exhWrap.innerHTML = "";
    }
  }

  const footerEl = document.getElementById("det-rubric-footer");
  if (footerEl) {
    const rawSubs = rubric && Array.isArray(rubric.sub_metrics)
      ? rubric.sub_metrics
      : [
          { label: "Rủi ro gãy nền", value: `${detail.scores.breakdown_risk}/100`, warn: detail.scores.breakdown_risk >= 45 },
          { label: "Rủi ro phân phối", value: `${detail.scores.distribution_risk}/100`, warn: detail.scores.distribution_risk >= 45 },
        ];
    const subs = rawSubs.filter((s) => !/Độ tin cậy Phase|Kiệt sức bán/i.test(String(s.label || "")));
    footerEl.innerHTML = subs
      .map((s) => `<span>${s.label}: <strong class="mono ${s.warn ? "warn" : ""}">${s.value}</strong></span>`)
      .join("");
  }

  const crossEl = document.getElementById("det-cross-check-note");
  if (crossEl) {
    const ccTxt = rubric && rubric.cross_check && /^Cảnh báo/i.test(String(rubric.cross_check).trim())
      ? String(rubric.cross_check).trim()
      : "";
    crossEl.textContent = ccTxt;
    crossEl.style.display = ccTxt ? "block" : "none";
  }

  // Stage-specific Technical & Risk Plan KV
  const lv = detail.levels;
  const mk = cy.markup || null;
  const d3 = cy.distribution_v4 || null;
  const md = cy.markdown || null;

  const kvRow = (label, valueHtml, valCls = "", valStyle = "") => `
    <div class="kv-row">
      <span class="k">${label}</span>
      <span class="v ${valCls}"${valStyle ? ` style="${valStyle}"` : ""}>${valueHtml}</span>
    </div>
  `;

  if (stageNum === 2 && mk) {
    document.getElementById("det-action-bucket").textContent = mk.action_group || cy.cycle_action;
    document.getElementById("trade-plan-kv").innerHTML = [
      kvRow("Nhãn GĐ 2", mk.markup_label || "--", "", "font-size:12px;"),
      kvRow("Hỗ trợ / Hộp tái TL", mk.support_level, "mono pos"),
      kvRow("Kháng cự tiếp diễn", `${mk.resistance_level} (${fmtSign(mk.dist_to_resistance_pct)})`, "mono warn"),
      kvRow("Độ sâu chỉnh / KL", `${mk.pullback_depth_pct}% • ${mk.pullback_vol_contraction}x`, "mono"),
      kvRow("Mở rộng MA20 / MA50", `${fmtSign(mk.ext_ma20_pct)} / ${fmtSign(mk.ext_ma50_pct)}`, "mono"),
      kvRow("Trailing (Ch / 20 / 50)", `${mk.trailing_chandelier} / ${mk.trailing_ma20} / ${mk.trailing_ma50}`, "mono", "color:var(--accent);"),
      kvRow("Vô hiệu hóa (SL%)", `${mk.invalidation_price} (-${mk.stop_dist_pct}%)`, "mono neg"),
      kvRow("Mục tiêu & R:R", `${mk.target_low} – ${mk.target_high} (${mk.expected_rr}x)`, "mono", "color:var(--accent);"),
    ].join("");
    document.getElementById("det-confirm-rule").innerHTML =
      `<strong>Điều kiện tiếp diễn:</strong> Ưu tiên giải ngân ở vùng BUEC / cuối hộp Tái tích lũy (KL chỉnh ≤ 0.75x nhịp đẩy, cách SL ≤ 10%); nâng chặn lãi theo ${mk.trailing_method} (${mk.trailing_stop}).`;
  } else if (stageNum === 3 && d3) {
    document.getElementById("det-action-bucket").textContent = d3.action_group || cy.cycle_action;
    document.getElementById("trade-plan-kv").innerHTML = [
      kvRow("Nhãn GĐ 3", d3.dist_label || "--", "", "font-size:12px;"),
      kvRow("Hỗ trợ đáy hộp (AR)", `${d3.support_level} (cách ${fmtSign(d3.dist_to_support_pct)})`, "mono warn"),
      kvRow("Kháng cự đỉnh (BC)", `${d3.resistance_level} (${d3.box_window}p)`, "mono"),
      kvRow("KL Giảm/Tăng • Overlap", `${d3.down_up_vol_ratio}x • ${d3.reaccum_overlap_pct}%`, "mono"),
      kvRow("Ngưỡng Breakdown", d3.breakdown_trigger, "mono neg"),
      kvRow("Trạng thái Phase E", d3.substate_vi || "--", "", "font-size:12px;"),
      kvRow("Hỗ trợ kế tiếp", `${d3.next_support} (${fmtSign(d3.est_downside_pct)})`, "mono neg"),
      kvRow("Hủy kịch bản PP", `&gt; ${d3.invalidation_price}`, "mono pos"),
    ].join("");
    document.getElementById("det-confirm-rule").innerHTML =
      `<strong>Điều kiện xác nhận Breakdown:</strong> ${d3.confirm_rule}. HOSE không bán khống cơ sở — ưu tiên hạ tỷ trọng / bảo vệ thành quả.`;
  } else if (stageNum === 4 && md) {
    document.getElementById("det-action-bucket").textContent = md.action_note || cy.cycle_action;
    document.getElementById("trade-plan-kv").innerHTML = [
      kvRow("Nhãn GĐ 4", md.markdown_label || "--", "", "font-size:12px;"),
      kvRow("Kháng cự bẫy hồi", md.bounce_trap_resistance, "mono warn"),
      kvRow("Đáy bị đe dọa", `${md.threatened_low} (cách ${fmtSign(md.dist_to_low_pct)})`, "mono neg"),
      kvRow("Dốc MA20 / MA50", `${fmtSign(md.ma20_slope_5d)} / ${fmtSign(md.ma50_slope_10d)}`, "mono neg"),
      kvRow("Giảm &gt;4% / Sàn", `${md.heavy_down_days_30}p (30p) / ${md.floor_days_20}p (20p)`, "mono neg"),
      kvRow("KL Hồi / KL Giảm", `${md.up_down_vol_ratio}x`, "mono"),
      kvRow("Điểm Kiệt sức bán", `${md.exhaustion_score}/100`, "mono", "color:var(--orange);"),
      kvRow("Hủy xu hướng giảm", `&gt; ${md.invalidation_price}`, "mono pos"),
    ].join("");
    const missPa = (md.missing_phase_a && md.missing_phase_a.length) ? md.missing_phase_a.join(" • ") : "Tuyệt đối không bắt dao rơi — đứng ngoài chờ tạo nền Phase A.";
    document.getElementById("det-confirm-rule").innerHTML = `<strong>Nguyên tắc an toàn GĐ 4:</strong> ${missPa}`;
  } else {
    document.getElementById("det-action-bucket").textContent = detail.wyckoff.action_bucket;
    document.getElementById("trade-plan-kv").innerHTML = [
      kvRow("Vùng hỗ trợ nền", `${lv.support_low} – ${lv.support_high}`, "mono pos"),
      kvRow("Vùng kháng cự nền", `${lv.resistance_low} – ${lv.resistance_high}`, "mono warn"),
      kvRow("Cách kháng cự", `${fmtSign(lv.dist_to_resistance_pct)}`, "mono"),
      kvRow("Vùng kích hoạt nổ", `${lv.trigger_low} – ${lv.trigger_high}`, "mono"),
      kvRow("Mức vô hiệu hóa (Cắt lỗ)", `${lv.invalidation}`, "mono neg"),
      kvRow("Vùng dừng lỗ tham khảo", `${lv.stop_low} – ${lv.stop_high}`, "mono"),
      kvRow("Vùng mục tiêu giá", `${lv.target_low} – ${lv.target_high}`, "mono", "color:var(--accent);"),
      kvRow("Tỷ lệ Lợi nhuận / Rủi ro", `${lv.expected_rr}x`, "mono"),
    ].join("");
    document.getElementById("det-confirm-rule").innerHTML = `<strong>Điều kiện xác nhận:</strong> ${escHtml(cleanViRuleText(lv.confirm_rule))}`;
  }

  const stageFalseNotes = rubric && Array.isArray(rubric.false_signal_warnings) ? rubric.false_signal_warnings : [];
  const warnList = [...new Set([...stageFalseNotes, ...(lv.disqualify_reasons || []), ...(lv.warnings || [])])];
  if (detail.upcoming_events && detail.upcoming_events.length) {
    warnList.push(`Sự kiện sắp tới: ${detail.upcoming_events.join("; ")}`);
  }
  document.getElementById("det-warnings-box").textContent = warnList.length ? `Bộ lọc tín hiệu giả / Cảnh báo: ${warnList.join(" • ")}` : "";

  // Derived HOSE Indicators & Institutional Flows KV (Section 1.1) — tidy 2-col wide card (single-line values)
  const sm = detail.summary;
  document.getElementById("det-ssi-bu").textContent =
    sm.ssi_bu_ratio_latest !== null ? `Mua chủ động ${sm.ssi_bu_ratio_latest}% (phiên cuối)` : "Chỉ có OHLCV";
  const clvPct = sm.clv_latest !== undefined ? `${Math.round(sm.clv_latest * 100)}%` : "--";
  const fmtMa1 = (v) => (v !== null && v !== undefined && !Number.isNaN(Number(v)) ? Number(v).toFixed(1) : "--");
  const maTitle = `MA20: ${sm.ma20} · MA50: ${sm.ma50} · MA100: ${sm.ma100 ?? "--"} · MA200: ${sm.ma200 ?? "--"}`;
  const cleanTransNote = cleanViRuleText(cy.transition_note || "Ổn định trong giai đoạn hiện tại");
  document.getElementById("metrics-flow-kv").innerHTML = [
    kvRow("MA 20 / 50 / 100 / 200", `<span title="${escHtml(maTitle)}">${fmtMa1(sm.ma20)} / ${fmtMa1(sm.ma50)} / ${fmtMa1(sm.ma100)} / ${fmtMa1(sm.ma200)}</span>`, "mono"),
    kvRow("Dốc MA 20 / 50 / 100", `${fmtSign(sm.ma20_slope_5d, 1)} / ${fmtSign(sm.ma50_slope_10d, 1)} / ${fmtSign(sm.ma100_slope_10d, 1)}`, "mono"),
    kvRow("Mở rộng MA20 / MA50", `${fmtSign(sm.ext_ma20_pct)} / ${fmtSign(sm.ext_ma50_pct)}`, "mono"),
    kvRow('<abbr class="q-term" tabindex="0" title="CLV: Vị trí giá đóng cửa trong biên độ nến (0-100%) · RSI(14): Xung lượng 14 phiên · ATR%: Biên độ dao động trung bình">CLV / RSI(14) / ATR%</abbr>', `${clvPct} · ${sm.rsi14} · ${sm.atr_pct}%`, "mono"),
    kvRow('<abbr class="q-term" tabindex="0" title="Xếp hạng Sức mạnh tương đối (Relative Strength) so với toàn sàn HOSE trong 20 và 60 phiên">RS 20p / 60p · Dốc</abbr>', `${Math.round(Number(sm.rs_rank_20d || 0))}% / ${Math.round(Number(sm.rs_rank_60d || 0))}% · ${fmtSign(sm.rs_slope_10d, 1)}`, "mono"),
    kvRow('<abbr class="q-term" tabindex="0" title="PP: Số phiên phân phối (giảm giá kèm khối lượng lớn) · Trần/Sàn: Số phiên tăng trần/giảm sàn trong 20 phiên">20p: PP / Trần / Sàn</abbr>', `${sm.dist_days_20 ?? 0} PP · ${sm.ceil_days_20 ?? 0} Trần · ${sm.floor_days_20 ?? 0} Sàn`, "mono"),
    kvRow('<abbr class="q-term" tabindex="0" title="ADTV20: Giá trị giao dịch trung bình 20 phiên (tỷ đồng) và tỷ lệ khối lượng phiên nay / TB20">GTGD TB20 &amp; KL/TB20</abbr>', `${sm.adtv20_bn} tỷ · ${sm.vol_ratio20}x`, "mono"),
    kvRow(
      "Ngoại / Tự doanh (20p)",
      `<span class="${sm.foreign_net_20d_bn >= 0 ? "pos" : "neg"}">${fmtSign(sm.foreign_net_20d_bn, 1, " tỷ")}</span> / <span class="${sm.prop_net_20d_bn >= 0 ? "pos" : "neg"}">${fmtSign(sm.prop_net_20d_bn, 1, " tỷ")}</span>`,
      "mono"
    ),
    kvRow("Sức chịu VNI giảm", fmtSign(sm.down_mkt_resilience, 2, "%/p"), `mono ${sm.down_mkt_resilience >= 0 ? "pos" : "neg"}`),
    kvRow('<abbr class="q-term" tabindex="0" title="Trạng thái xác nhận chu kỳ Wyckoff hiện tại và sự kiện chia cổ tức gần đây">Trạng thái chu kỳ</abbr>', `${escHtml(cleanTransNote)}${sm.ex_div_recent ? " · GDKHQ" : ""}`, "", "font-size:12px;"),
  ].join("");

  // Unified 5-Card Phase A -> E checklist for active Stage (1..4)
  const cardsHeadingEl = document.getElementById("phase-cards-heading");
  if (cardsHeadingEl) {
    cardsHeadingEl.textContent = `Bằng chứng 5 Phase (A → E) · ${cyInfo.text.replace(":", "")}`;
  }

  const phaseCards = detail.phase_cards || [];
  document.getElementById("phase-cards-grid").innerHTML = phaseCards
    .map((card) => {
      const badgeCls = card.is_current
        ? cyInfo.cls
        : (card.has_evidence ? "badge-phase-D" : "badge-phase-Undef");
      const countTag = card.total_checks ? ` (${card.passed_count}/${card.total_checks})` : "";
      const badgeTxt = (card.status_badge || (card.is_current ? "PHA HIỆN TẠI" : (card.has_evidence ? "ĐÃ XÁC NHẬN" : "CHƯA RÕ"))) + countTag;
      const itemsHtml = Array.isArray(card.items) && card.items.length
        ? card.items
            .map((it) => `
              <div class="ev-item">
                <span class="ev-icon ${it.ok ? "ev-ok" : "ev-no"}">${it.ok ? "+" : "·"}</span>
                <div>
                  <div class="ev-item-title">${it.label}</div>
                  <div class="ev-item-detail">${it.detail}</div>
                </div>
              </div>
            `)
            .join("")
        : `
          <div class="ev-item">
            <span class="ev-icon ${card.has_evidence || card.is_current ? "ev-ok" : "ev-no"}">${card.has_evidence || card.is_current ? "+" : "·"}</span>
            <div><strong class="ev-item-title">Dữ liệu thực tế:</strong> ${card.evidence}</div>
          </div>
        `;
      const missHtml = card.missing
        ? `<div class="phase-missing-note"><strong>Còn thiếu:</strong> ${card.missing}</div>`
        : "";
      return `
        <div class="phase-box ${card.is_current ? "active-phase" : ""}">
          <div class="phase-box-head">
            <span class="phase-box-code mono">${card.phase}</span>
            <span class="badge ${badgeCls}" style="white-space:nowrap;flex-shrink:0;">${badgeTxt}</span>
          </div>
          <div class="phase-box-title">${card.title}</div>
          <div class="phase-box-sub">${card.summary}</div>
          <div class="ev-list">${itemsHtml}</div>
          ${missHtml}
        </div>
      `;
    })
    .join("");

  // 3 Scenarios (Flat hairline matrix)
  document.getElementById("scenario-grid").innerHTML = `
    <div class="scenario-cell">
      <div class="scenario-cell-title pos"><span class="legend-dot dot-pd"></span>Tích cực (Breakout)</div>
      <div>${escHtml(cleanViRuleText(detail.scenarios.bull))}</div>
    </div>
    <div class="scenario-cell">
      <div class="scenario-cell-title gold-text"><span class="legend-dot dot-pc"></span>Trung tính (Hấp thụ)</div>
      <div>${escHtml(cleanViRuleText(detail.scenarios.neutral))}</div>
    </div>
    <div class="scenario-cell">
      <div class="scenario-cell-title neg"><span class="legend-dot dot-pa"></span>Tiêu cực (Thủng nền)</div>
      <div>${escHtml(cleanViRuleText(detail.scenarios.bear))}</div>
    </div>
  `;

  // Highlight active row in table & mobile cards
  document.querySelectorAll("#screener-tbody tr").forEach((tr) => {
    tr.classList.toggle("selected-row", tr.dataset.code === detail.code);
  });
  document.querySelectorAll("#mobile-stock-cards .m-stock-card").forEach((card) => {
    card.classList.toggle("selected-card", card.dataset.code === detail.code);
  });
}

async function selectStock(code, opts = {}) {
  if (!code) return;
  const sym = code.toUpperCase().trim();
  const lookback = document.getElementById("chart-lookback").value || 260;
  if (state._stockAbort) {
    try { state._stockAbort.abort(); } catch (_) {}
  }
  const abortCtrl = new AbortController();
  state._stockAbort = abortCtrl;
  try {
    const url = window.WQ_STATIC_MODE
      ? withCacheBust(`./data/stocks/${encodeURIComponent(sym)}.json`)
      : `/api/stock/${encodeURIComponent(sym)}?lookback=${lookback}`;
    const resp = await fetch(url, dataFetchOpts({ signal: abortCtrl.signal }));
    if (!resp.ok) {
      let msg = `Không tìm thấy mã ${sym}`;
      try { const err = await resp.json(); msg = err.detail || msg; } catch (_) {}
      showToast(msg);
      return;
    }
    const rawDetail = await resp.json();
    if (abortCtrl.signal.aborted) return;
    const detail = unpackStockDetail(rawDetail);
    if (opts.openChartOnMobile && isMobileViewport()) {
      applyTabLayout("chart-full");
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
    renderStockChartAndDetails(detail);
  } catch (e) {
    if (e && e.name === "AbortError") return;
    showToast(`Lỗi tải dữ liệu mã ${sym}: ${e.message}`, 6000, { isError: true, onRetry: () => selectStock(sym, opts) });
  }
}

function syncFilterResetVisibility() {
  const top15Only = Boolean(document.getElementById("chk-top15-only")?.checked);
  const includeDisq = Boolean(document.getElementById("chk-include-disq")?.checked);
  const sec = document.getElementById("filter-sector")?.value || "";
  const ph = document.getElementById("filter-phase")?.value || "";
  const minSc = Number(document.getElementById("filter-min-score")?.value || 0);
  const q = (document.getElementById("filter-search")?.value || "").trim();
  const hasCustomSort = Boolean(state.screenerSort && state.screenerSort.col);
  const isModified =
    state.filterStage !== "STAGE_1_ACCUMULATION" ||
    !top15Only ||
    includeDisq ||
    Boolean(sec) ||
    Boolean(ph) ||
    minSc > 0 ||
    Boolean(q) ||
    hasCustomSort;
  const resetBtn = document.getElementById("btn-reset-filters");
  if (resetBtn) resetBtn.style.display = isModified ? "inline-flex" : "none";
  document.body.classList.toggle("has-stage-filter", Boolean(state.filterStage));
}

function resetScreenerFilters() {
  const chkTop = document.getElementById("chk-top15-only");
  const chkDisq = document.getElementById("chk-include-disq");
  const chkDisqM = document.getElementById("chk-include-disq-mobile");
  const sec = document.getElementById("filter-sector");
  const ph = document.getElementById("filter-phase");
  const minSc = document.getElementById("filter-min-score");
  const q = document.getElementById("filter-search");
  if (chkTop) chkTop.checked = true;
  if (chkDisq) chkDisq.checked = false;
  if (chkDisqM) chkDisqM.checked = false;
  if (sec) sec.value = "";
  if (ph) ph.value = "";
  if (minSc) minSc.value = "0";
  if (q) q.value = "";
  state.screenerSort = { col: "", dir: "desc" };
  syncScreenerSortHeaders();
  setActiveStage("STAGE_1_ACCUMULATION", { top15Only: true, phase: "" });
}

function syncScreenerSortHeaders() {
  const { col, dir } = state.screenerSort || {};
  document.querySelectorAll("#screener-main-table thead th[data-sort-col]").forEach((th) => {
    const key = th.dataset.sortCol;
    const ind = th.querySelector(".sort-ind");
    if (key === col && col) {
      th.setAttribute("aria-sort", dir === "asc" ? "ascending" : "descending");
      if (ind) ind.textContent = dir === "asc" ? "↑" : "↓";
    } else {
      th.setAttribute("aria-sort", "none");
      if (ind) ind.textContent = "";
    }
  });
}

function getFilteredStocks() {
  if (!state.overview) return [];
  const ov = state.overview;
  const sl = ov.stage_lists || {};
  const stageKey = state.filterStage || "";
  const top15Only = Boolean(document.getElementById("chk-top15-only")?.checked);
  const includeDisq = Boolean(document.getElementById("chk-include-disq")?.checked);
  const sec = document.getElementById("filter-sector")?.value || "";
  const ph = document.getElementById("filter-phase")?.value || "";
  const minSc = Number(document.getElementById("filter-min-score")?.value || 0);
  const q = (document.getElementById("filter-search")?.value || "").trim().toUpperCase();

  let baseList;
  if (top15Only) {
    if (stageKey === "STAGE_1_ACCUMULATION") {
      baseList = ov.top15 || [];
    } else if (stageKey === "STAGE_2_MARKUP") {
      baseList = sl.stage2_top15 || [];
    } else if (stageKey === "STAGE_3_DISTRIBUTION") {
      baseList = sl.stage3_top15 || [];
    } else if (stageKey === "STAGE_4_MARKDOWN") {
      const seen = new Set();
      baseList = [...(sl.stage4_blacklist_top15 || []), ...(sl.stage4_watchlist_top10 || [])].filter((r) => {
        if (seen.has(r.code)) return false;
        seen.add(r.code);
        return true;
      });
    } else {
      const seen = new Set();
      baseList = [
        ...(ov.top15 || []),
        ...(sl.stage2_top15 || []),
        ...(sl.stage3_top15 || []),
        ...(sl.stage4_blacklist_top15 || []),
      ].filter((r) => {
        if (seen.has(r.code)) return false;
        seen.add(r.code);
        return true;
      });
    }
  } else {
    baseList = ov.all_stocks || [];
  }

  const filtered = baseList.filter((r) => {
    if (!top15Only && !includeDisq) {
      if (Number(r.adtv20_bn || 0) < 2.0) return false;
      if ((r.cycle_stage || 1) === 1 && r.disqualified) return false;
    }
    if (stageKey && r.primary_cycle !== stageKey) return false;
    if (sec && r.sector !== sec) return false;
    if (ph && (r.cycle_phase || "") !== ph) return false;
    const scVal = Number(r.cycle_score ?? r.score_total ?? 0);
    if (scVal < minSc) return false;
    if (q && !r.code.includes(q) && !String(r.company_name || "").toUpperCase().includes(q)) return false;
    return true;
  });

  if (state.screenerSort && state.screenerSort.col) {
    const { col, dir } = state.screenerSort;
    const mult = dir === "asc" ? 1 : -1;
    const valOf = (r) => {
      if (col === "code") return String(r.code || "");
      if (col === "price") return Number(r.raw_close || 0);
      if (col === "chg1d") return Number(r.pct_change_1d || 0);
      if (col === "stage") return Number(r.cycle_stage || 1);
      if (col === "phase") return String(r.cycle_phase || "");
      if (col === "score") return Number(r.cycle_score ?? r.score_total ?? 0);
      if (col === "box") return Number(r.stage_box_window ?? r.base_window ?? 0);
      if (col === "dist") return Number(r.stage_dist_pct ?? r.dist_to_resistance_pct ?? 0);
      if (col === "vol") return Number(r.vol_ratio20 || 0);
      return 0;
    };
    filtered.sort((a, b) => {
      const va = valOf(a);
      const vb = valOf(b);
      if (typeof va === "string" && typeof vb === "string") return va.localeCompare(vb) * mult;
      return (va - vb) * mult;
    });
  } else if (!top15Only) {
    filtered.sort((a, b) => {
      const ta = a.in_stage_top15 ? 1 : 0;
      const tb = b.in_stage_top15 ? 1 : 0;
      if (ta !== tb) return tb - ta;
      return Number(b.cycle_score ?? b.score_total ?? 0) - Number(a.cycle_score ?? a.score_total ?? 0);
    });
  }
  return filtered;
}

function setActiveStage(stageKey, opts = {}) {
  state.filterStage = stageKey || "";
  if (opts.top15Only !== undefined && opts.top15Only !== null) {
    const chkTop = document.getElementById("chk-top15-only");
    if (chkTop) chkTop.checked = Boolean(opts.top15Only);
  }
  if (opts.phase !== undefined) {
    const fp = document.getElementById("filter-phase");
    if (fp) fp.value = opts.phase;
  }
  document.querySelectorAll("#stage-chips .chip").forEach((ch) => {
    ch.classList.toggle("active", (ch.dataset.stage || "") === state.filterStage);
  });
  document.querySelectorAll("#cycle-breadth-bar .cycle-pill-btn").forEach((btn) => {
    const isWatchBtn = btn.dataset.phase === "Phase E" && btn.dataset.stage === "STAGE_4_MARKDOWN";
    const curPh = document.getElementById("filter-phase")?.value || "";
    const btnSt = btn.dataset.stage || "";
    const active = isWatchBtn
      ? (state.filterStage === "STAGE_4_MARKDOWN" && curPh === "Phase E")
      : (btnSt === "" ? state.filterStage === "" : (btnSt === state.filterStage && !(btnSt === "STAGE_4_MARKDOWN" && curPh === "Phase E")));
    btn.classList.toggle("active", active);
  });
  renderScreenerTable();
}

function hideStockActionTooltip() {
  const tip = document.getElementById("stock-action-tooltip");
  if (tip) {
    tip.classList.remove("show");
    tip.setAttribute("aria-hidden", "true");
  }
}

function showStockActionTooltip(cellEl) {
  const tip = document.getElementById("stock-action-tooltip");
  if (!tip || !cellEl) return;
  const code = cellEl.dataset.code || "";
  const sector = cellEl.dataset.sector || "";
  const action = cellEl.dataset.action || "";
  const stg = Number(cellEl.dataset.stage || 1);
  if (!action) return;

  const toneCls = stg === 1 ? "gd1-text" : (stg === 2 ? "gd2-text" : (stg === 3 ? "gd3-text" : "gd4-text"));
  tip.innerHTML = `
    <div class="tooltip-head-line"><strong class="mono">${escHtml(code)}</strong>${sector ? ` &middot; ${escHtml(sector)}` : ""}</div>
    <div class="tooltip-action-line ${toneCls}">${escHtml(action)}</div>
  `;
  tip.classList.add("show");
  tip.setAttribute("aria-hidden", "false");

  const rect = cellEl.getBoundingClientRect();
  const tipRect = tip.getBoundingClientRect();
  let left = rect.left;
  let top = rect.top - tipRect.height - 8;
  if (top < 10) {
    top = rect.bottom + 8;
  }
  if (left + tipRect.width > window.innerWidth - 12) {
    left = Math.max(12, window.innerWidth - tipRect.width - 12);
  }
  tip.style.left = `${Math.round(left)}px`;
  tip.style.top = `${Math.round(top)}px`;
}

function renderScreenerTable() {
  hideStockActionTooltip();
  syncFilterResetVisibility();
  const rows = getFilteredStocks();
  document.getElementById("table-count").textContent = rows.length;
  const tbody = document.getElementById("screener-tbody");
  const mobileWrap = document.getElementById("mobile-stock-cards");

  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--text-muted);padding:24px;">Không có cổ phiếu nào khớp bộ lọc hiện tại. <button type="button" class="btn btn-sm" id="btn-empty-reset-filters" style="margin-left:8px;">Đặt lại bộ lọc</button></td></tr>`;
    tbody.querySelector("#btn-empty-reset-filters")?.addEventListener("click", resetScreenerFilters);
    if (mobileWrap) {
      mobileWrap.innerHTML = `<div style="text-align:center;color:var(--text-muted);padding:24px;">Không có cổ phiếu nào khớp bộ lọc hiện tại.</div>`;
    }
    return;
  }

  tbody.innerHTML = rows
    .map((r) => {
      const sel = r.code === state.currentCode ? "selected-row" : "";
      const chgCls = r.pct_change_1d >= 0 ? "pos" : "neg";
      const stNum = r.cycle_stage || 1;
      const gd = stageBadgeInfo(stNum || r.primary_cycle);
      const phase = r.cycle_phase || "Phase A";
      const score = r.cycle_score ?? r.score_total;
      const boxWin = r.stage_box_window ?? r.base_window ?? 0;
      const distPct = r.stage_dist_pct ?? r.dist_to_resistance_pct;
      const action = r.cycle_action || r.action_bucket || "";
      const preTag = ((stNum === 1 || stNum === 2) && r.is_pre_breakout) ? `<span class="prebo-dot" aria-hidden="true" title="Pre-Breakout"></span>` : "";
      return `
        <tr data-code="${escHtml(r.code)}" class="${sel}" tabindex="0" role="button" aria-label="Xem biểu đồ ${escHtml(r.code)}, giá ${fmtNum(r.raw_close)}, điểm ${fmtNum(score, 1)}">
          <td class="mono ticker-hover-cell" data-code="${escHtml(r.code)}" data-sector="${escHtml(r.sector || "")}" data-action="${escHtml(action)}" data-stage="${stNum}"><span class="ticker-cell-inner">${preTag}<strong>${escHtml(r.code)}</strong></span></td>
          <td class="mono num-col">${fmtNum(r.raw_close)}</td>
          <td class="mono num-col ${chgCls}">${fmtSign(r.pct_change_1d, 1)}</td>
          <td class="col-gd"><span class="badge ${gd.cls}">${gd.short}</span></td>
          <td><span class="badge ${phaseBadgeClass(phase)}">${phase}</span></td>
          <td class="num-col"><span class="score-pill mono ${scoreClass(score, stNum || r.primary_cycle)}">${fmtNum(score, 1)}</span></td>
          <td class="mono num-col">${boxWin}p</td>
          <td class="mono num-col">${fmtSign(distPct, 1)}</td>
          <td class="mono num-col">${fmtNum(r.vol_ratio20, 2)}x</td>
        </tr>
      `;
    })
    .join("");

  const trList = Array.from(tbody.querySelectorAll("tr[data-code]"));
  trList.forEach((tr, idx) => {
    tr.addEventListener("click", () => selectStock(tr.dataset.code));
    tr.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        selectStock(tr.dataset.code);
      } else if (ev.key === "ArrowDown" && trList[idx + 1]) {
        ev.preventDefault();
        trList[idx + 1].focus();
      } else if (ev.key === "ArrowUp" && trList[idx - 1]) {
        ev.preventDefault();
        trList[idx - 1].focus();
      }
    });
  });
  tbody.querySelectorAll("td.ticker-hover-cell").forEach((td) => {
    td.addEventListener("mouseenter", () => showStockActionTooltip(td));
    td.addEventListener("mouseleave", hideStockActionTooltip);
  });
  const tblWrap = tbody.closest(".table-wrap");
  if (tblWrap && !tblWrap._tooltipScrollBound) {
    tblWrap._tooltipScrollBound = true;
    tblWrap.addEventListener("scroll", hideStockActionTooltip, { passive: true });
  }

  if (mobileWrap) {
    mobileWrap.innerHTML = rows
      .map((r) => {
        const sel = r.code === state.currentCode ? "selected-card" : "";
        const chgCls = r.pct_change_1d >= 0 ? "pos" : "neg";
        const gd = stageBadgeInfo(r.cycle_stage || r.primary_cycle);
        const phase = r.cycle_phase || "Phase A";
        const score = r.cycle_score ?? r.score_total;
        const boxWin = r.stage_box_window ?? r.base_window ?? 0;
        const distPct = r.stage_dist_pct ?? r.dist_to_resistance_pct;
        const action = r.cycle_action || r.action_bucket;
        return `
          <div class="m-stock-card ${sel}" data-code="${escHtml(r.code)}" tabindex="0" role="button" aria-label="Xem chi tiết ${escHtml(r.code)}, giá ${fmtNum(r.raw_close)}, điểm ${fmtNum(score, 1)}">
            <div class="m-card-top">
              <div class="m-card-left">
                <span class="m-card-code mono">${escHtml(r.code)}</span>
                <span class="badge ${gd.cls}">${escHtml(gd.short)}</span>
                <span class="badge ${phaseBadgeClass(phase)}">${escHtml(phase)}</span>
              </div>
              <div class="m-card-right">
                <div class="m-card-price mono">${fmtNum(r.raw_close)} <span class="${chgCls}" style="font-size:12px;">(${fmtSign(r.pct_change_1d, 1)})</span></div>
                <span class="score-pill mono ${scoreClass(score, r.cycle_stage || r.primary_cycle)}">${fmtNum(score, 1)}</span>
              </div>
            </div>
            <div class="m-card-meta">
              <span>${escHtml(r.sector)}</span>
              <span class="mono">Hộp ${boxWin}p</span>
              <span class="mono">KC ${fmtSign(distPct, 1)}</span>
            </div>
            <div class="m-card-foot">
              <span style="color:var(--text-secondary);">${escHtml(action)}</span>
              <span style="color:var(--accent);font-weight:600;white-space:nowrap;">Xem biểu đồ →</span>
            </div>
          </div>
        `;
      })
      .join("");

    mobileWrap.querySelectorAll(".m-stock-card[data-code]").forEach((card) => {
      card.addEventListener("click", () => selectStock(card.dataset.code, { openChartOnMobile: true }));
      card.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          selectStock(card.dataset.code, { openChartOnMobile: true });
        }
      });
    });
  }
}

function renderOverview(ov) {
  state.overview = ov;
  const ctx = ov.market_context;
  const st = ov.stats;

  document.getElementById("data-source-sub").textContent =
    `${ov.audit.primary_source} + SSI iBoard • ${ov.cleaning.listed_catalog_count} mã HOSE (${st.evaluated_count} mã ≥ 250 phiên)`;

  document.getElementById("hdr-vni").textContent = fmtNum(ctx.vnindex_close);
  const v20El = document.getElementById("hdr-vni-20d");
  v20El.textContent = `20p: ${fmtSign(ctx.vnindex_ret_20d, 2)}`;
  v20El.className = `mono ${ctx.vnindex_ret_20d >= 0 ? "pos" : "neg"}`;

  const regEl = document.getElementById("hdr-regime");
  regEl.textContent = ctx.vnindex_regime;
  regEl.className = `regime-badge regime-${ctx.vnindex_regime}`;

  document.getElementById("hdr-breadth").textContent = `${ctx.advances}↑ / ${ctx.declines}↓`;
  document.getElementById("hdr-above50").textContent = `${ctx.pct_above_ma50}%`;
  const p3HdrEl = document.getElementById("hdr-p3-dist");
  if (p3HdrEl) {
    const distCnt = Number(ctx.dist_days_20 || 0);
    p3HdrEl.textContent = ctx.market_part3_warning ? `${distCnt}/20p (Co 1 slot)` : `${distCnt}/20p`;
    p3HdrEl.className = `mono ${ctx.market_part3_warning ? "neg" : (distCnt >= 4 ? "warn" : "pos")}`;
  }
  document.getElementById("hdr-date").textContent = ctx.date;

  // KPI cards
  document.getElementById("kpi-total").textContent = st.evaluated_count;
  document.getElementById("kpi-total-sub").textContent = `Loại ${ov.excluded_under_250.length} mã < 250 phiên`;
  document.getElementById("kpi-prebo").textContent = st.pre_breakout_count;
  document.getElementById("kpi-qual65").textContent = st.qualifying_65_count;
  document.getElementById("kpi-watchnow").textContent =
    st.watch_now_count !== undefined
      ? st.watch_now_count
      : ((st.bucket_counts["Mã đáng theo dõi ngay"] || 0) +
         (st.bucket_counts["Tái tích lũy P2 Phase D — Đủ điều kiện mua Uptrend"] || 0));
  document.getElementById("kpi-disq").textContent = st.disqualified_count;

  const cb = ov.cycle_breadth || {};
  const cbWrap = document.getElementById("cycle-breadth-bar");
  if (cbWrap && cb.total) {
    cbWrap.innerHTML = `
      <div class="cycle-bar-track">
        <div class="cycle-seg-1" style="width:${cb.stage1_pct || 0}%" title="GĐ 1 Tích lũy: ${cb.stage1_pct}%"></div>
        <div class="cycle-seg-2" style="width:${cb.stage2_pct || 0}%" title="GĐ 2 Đẩy giá: ${cb.stage2_pct}%"></div>
        <div class="cycle-seg-3" style="width:${cb.stage3_pct || 0}%" title="GĐ 3 Phân phối: ${cb.stage3_pct}%"></div>
        <div class="cycle-seg-4" style="width:${cb.stage4_pct || 0}%" title="GĐ 4 Đè giá: ${cb.stage4_pct}%"></div>
      </div>
      <div class="cycle-pills">
        <button class="cycle-pill-btn ${!state.filterStage ? "active" : ""}" type="button" data-stage="" data-phase=""><span>Tất cả</span> <strong class="mono">${cb.total}</strong></button>
        <button class="cycle-pill-btn ${state.filterStage === "STAGE_1_ACCUMULATION" ? "active" : ""}" type="button" data-stage="STAGE_1_ACCUMULATION" data-phase=""><span class="legend-dot dot-gd1"></span><span class="gd1-text">GĐ 1 Tích lũy</span> <strong class="mono">${cb.stage1_count}</strong> (${cb.stage1_pct}%)</button>
        <button class="cycle-pill-btn ${state.filterStage === "STAGE_2_MARKUP" ? "active" : ""}" type="button" data-stage="STAGE_2_MARKUP" data-phase=""><span class="legend-dot dot-gd2"></span><span class="gd2-text">GĐ 2 Đẩy giá</span> <strong class="mono">${cb.stage2_count}</strong> (${cb.stage2_pct}%)</button>
        <button class="cycle-pill-btn ${state.filterStage === "STAGE_3_DISTRIBUTION" ? "active" : ""}" type="button" data-stage="STAGE_3_DISTRIBUTION" data-phase=""><span class="legend-dot dot-gd3"></span><span class="gd3-text">GĐ 3 Phân phối</span> <strong class="mono">${cb.stage3_count}</strong> (${cb.stage3_pct}%)</button>
        <button class="cycle-pill-btn ${state.filterStage === "STAGE_4_MARKDOWN" ? "active" : ""}" type="button" data-stage="STAGE_4_MARKDOWN" data-phase=""><span class="legend-dot dot-gd4"></span><span class="gd4-text">GĐ 4 Đè giá</span> <strong class="mono">${cb.stage4_count}</strong> (${cb.stage4_pct}%)</button>
        <button class="cycle-pill-btn" type="button" data-stage="STAGE_4_MARKDOWN" data-phase="Phase E"><span class="legend-dot dot-gdex"></span><span class="gdex-text">Kiệt sức</span> <strong class="mono">${cb.late_watchlist_count || 0}</strong></button>
      </div>
    `;
    cbWrap.querySelectorAll(".cycle-pill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        setActiveStage(btn.dataset.stage || "", { top15Only: true, phase: btn.dataset.phase || "" });
      });
    });
  }

  // Populate sector select & datalist (escaped safely)
  const secSelect = document.getElementById("filter-sector");
  const curSec = secSelect.value;
  secSelect.innerHTML = `<option value="">Tất cả ngành</option>` +
    ov.sectors.map((s) => `<option value="${escHtml(s.sector)}">#${s.rank} ${escHtml(s.sector)} (${s.avg_ret_20d >= 0 ? "+" : ""}${s.avg_ret_20d}%)</option>`).join("");
  secSelect.value = curSec;

  const dl = document.getElementById("hose-tickers-datalist");
  dl.innerHTML = ov.all_stocks.map((r) => `<option value="${escHtml(r.code)}">${escHtml(r.code)} - ${escHtml(r.company_name)}</option>`).join("");

  renderSessionAndAtcPanel(ov);
  renderScreenerTable();

  // Select top candidate on initial load
  const defaultCode = (ov.top15[0] && ov.top15[0].code) || (ov.all_stocks[0] && ov.all_stocks[0].code);
  if (!state.currentCode && defaultCode) {
    selectStock(defaultCode);
  } else if (state.currentCode) {
    selectStock(state.currentCode);
  }
}

function renderMarketTab() {
  if (!state.overview) return;
  const ctx = state.overview.market_context;
  const lc = state.overview.stats.label_counts;

  const cb = state.overview.cycle_breadth || {};
  document.getElementById("mkt-kpis").innerHTML = `
    <div class="kpi-card"><div class="kpi-label">VN-Index / VN30</div><div class="kpi-value mono">${fmtNum(ctx.vnindex_close, 2)} / ${fmtNum(ctx.vn30_close, 2)}</div><div class="kpi-sub">60p: ${fmtSign(ctx.vnindex_ret_60d)} • Phân phối VNI: ${ctx.dist_days_20 || 0}/20p ${ctx.market_part3_warning ? "(Cảnh báo!)" : ""}</div></div>
    <div class="kpi-card"><div class="kpi-label">MA20 / MA50 / MA200</div><div class="kpi-value mono" style="font-size:15px;">${fmtNum(ctx.vnindex_ma20, 1)} / ${fmtNum(ctx.vnindex_ma50, 1)} / ${fmtNum(ctx.vnindex_ma200, 1)}</div><div class="kpi-sub">${ctx.regime_note}</div></div>
    <div class="kpi-card"><div class="kpi-label">Mã &gt; MA20 / MA50 / MA200</div><div class="kpi-value mono">${ctx.pct_above_ma20}% / ${ctx.pct_above_ma50}% / ${ctx.pct_above_ma200}%</div><div class="kpi-sub">Trần: ${ctx.ceiling_stocks} • Sàn: ${ctx.floor_stocks} • Vĩ mô M9: ${ctx.macro_m9_active ? "BẬT" : "Ổn định"}</div></div>
  `;

  const mktCbEl = document.getElementById("mkt-cycle-breadth-box");
  if (mktCbEl && cb.total) {
    mktCbEl.innerHTML = `
      <div class="cycle-bar-track" style="height:12px;margin-bottom:10px;">
        <div class="cycle-seg-1" style="width:${cb.stage1_pct}%"></div>
        <div class="cycle-seg-2" style="width:${cb.stage2_pct}%"></div>
        <div class="cycle-seg-3" style="width:${cb.stage3_pct}%"></div>
        <div class="cycle-seg-4" style="width:${cb.stage4_pct}%"></div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;font-size:12px;">
        <div><strong class="gd1-text">GĐ 1 Tích lũy:</strong> <span class="mono">${cb.stage1_count} mã (${cb.stage1_pct}%)</span></div>
        <div><strong class="gd2-text">GĐ 2 Đẩy giá &amp; Tái TL:</strong> <span class="mono">${cb.stage2_count} mã (${cb.stage2_pct}%)</span></div>
        <div><strong class="gd3-text">GĐ 3 Phân phối:</strong> <span class="mono">${cb.stage3_count} mã (${cb.stage3_pct}%)</span></div>
        <div><strong class="gd4-text">GĐ 4 Đè giá (Blacklist):</strong> <span class="mono">${cb.stage4_count} mã (${cb.stage4_pct}%)</span></div>
        <div><strong class="gdex-text">Watchlist Kiệt sức:</strong> <span class="mono">${cb.late_watchlist_count || 0} mã (chờ Phase A)</span></div>
      </div>
    `;
  }

  // Render VN-Index chart once or update
  const vniEl = document.getElementById("vni-chart");
  if (!state.charts.vni) {
    const ch = LightweightCharts.createChart(vniEl, {
      layout: { background: { type: "solid", color: getChartThemeTokens().bg }, textColor: getChartThemeTokens().text, fontSize: 12, attributionLogo: false },
      localization: { locale: "vi-VN", dateFormat: "yyyy-MM-dd" },
      grid: { vertLines: { color: getChartThemeTokens().grid }, horzLines: { color: getChartThemeTokens().grid } },
      rightPriceScale: { borderColor: getChartThemeTokens().border },
      timeScale: { borderColor: getChartThemeTokens().border, fixLeftEdge: true },
    });
    state.charts.vni = ch;
    state.charts.vniCandle = ch.addCandlestickSeries({ upColor: getChartThemeTokens().up, downColor: getChartThemeTokens().down, borderUpColor: getChartThemeTokens().up, borderDownColor: getChartThemeTokens().down, wickUpColor: getChartThemeTokens().up, wickDownColor: getChartThemeTokens().down });
    state.charts.vniMa20 = ch.addLineSeries({ color: getChartThemeTokens().ma20, lineWidth: 1.5, priceLineVisible: false });
    state.charts.vniMa50 = ch.addLineSeries({ color: getChartThemeTokens().ma50, lineWidth: 1.5, priceLineVisible: false });
    state.charts.vniMa200 = ch.addLineSeries({ color: getChartThemeTokens().ma200, lineWidth: 1.5, lineStyle: 2, priceLineVisible: false });
  }
  const vs = state.overview.vnindex_series;
  state.charts.vniCandle.setData(vs.map((x) => ({ time: x.time, open: x.open, high: x.high, low: x.low, close: x.close })));
  state.charts.vniMa20.setData(vs.map((x) => ({ time: x.time, value: x.ma20 })));
  state.charts.vniMa50.setData(vs.map((x) => ({ time: x.time, value: x.ma50 })));
  state.charts.vniMa200.setData(vs.map((x) => ({ time: x.time, value: x.ma200 })));
  state.charts.vni.applyOptions({ width: vniEl.clientWidth, height: vniEl.clientHeight });
  state.charts.vni.timeScale().fitContent();

  const translateAuditNoteVi = (rawNote) => {
    const s = String(rawNote || "").trim();
    if (/active buy\/sell|intraday/i.test(s)) {
      return "Mua/bán chủ động theo lệnh (Active Buy/Sell) chỉ lấy được trực tiếp phiên hiện tại từ SSI iBoard; lịch sử quá khứ dùng xấp xỉ VSA trên nến EOD.";
    }
    if (/foreign|proprietary|prop/i.test(s)) {
      return "Dòng tiền Khối ngoại & Tự doanh tổng hợp theo phiên EOD từ nguồn dữ liệu công khai.";
    }
    if (/fundamental|financial|lag|45/i.test(s)) {
      return "Báo cáo tài chính áp dụng độ trễ công bố chuẩn (+45 ngày) để chống nhìn trước tương lai (zero look-ahead bias).";
    }
    if (/stock_prices|adjusted|vndirect/i.test(s)) {
      return "Giá lịch sử đã điều chỉnh cổ tức/chia tách để bảo toàn cấu trúc nền Wyckoff; giá đặt lệnh hiển thị theo thị giá khớp thực tế.";
    }
    if (/order\s*book|depth/i.test(s)) {
      return "Không lưu sổ lệnh 3 bước giá lịch sử; thanh khoản đánh giá qua ADTV20 và trượt giá thực nghiệm 0.80%.";
    }
    return /[a-zA-Z]{5,}/.test(s) && !/[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i.test(s)
      ? null
      : s;
  };
  const rawAuditList = (state.overview.audit && state.overview.audit.missing_or_unavailable_fields) || [];
  const viAuditItems = [...new Set(rawAuditList.map(translateAuditNoteVi).filter(Boolean))];
  if (!viAuditItems.length) {
    viAuditItems.push(
      "Giá lịch sử đã điều chỉnh cổ tức/chia tách để tính chỉ báo Wyckoff; giá giao dịch hiển thị theo thị giá thực tế sàn HOSE.",
      "Mua/bán chủ động cập nhật trực tiếp trong phiên từ SSI iBoard; kiểm định lịch sử áp dụng trễ BCTC +45 ngày và phí/trượt giá 0.80%."
    );
  }
  document.getElementById("mkt-audit-box").innerHTML = `
    <details class="audit-disclosure">
      <summary>Ghi chú nguồn dữ liệu &amp; giới hạn mô phỏng (${viAuditItems.length} mục)</summary>
      <ul>${viAuditItems.map((item) => `<li>${escHtml(item)}</li>`).join("")}</ul>
    </details>
  `;

  document.getElementById("sectors-tbody").innerHTML = state.overview.sectors
    .map(
      (s) => `
      <tr>
        <td class="mono">#${s.rank}</td>
        <td><strong>${s.sector}</strong></td>
        <td class="mono">${s.stock_count}</td>
        <td class="mono ${s.avg_ret_20d >= 0 ? "pos" : "neg"}">${fmtSign(s.avg_ret_20d)}</td>
        <td class="mono ${s.avg_ret_60d >= 0 ? "pos" : "neg"}">${fmtSign(s.avg_ret_60d)}</td>
        <td class="mono">${s.pct_above_ma50}%</td>
      </tr>
    `
    )
    .join("");
}

function fmtBtCohortVi(raw) {
  if (raw === null || raw === undefined) return "--";
  return String(raw)
    .replace("ALL_QUALIFIED_65+", "Đạt chuẩn (≥65đ)")
    .replace("HIGH_80+", "Điểm cao (≥80đ)")
    .replace("PRE_BO_65_79", "Pre-Breakout (65–79đ)")
    .replace("CONTROL_<50", "Đối chứng (<50đ)")
    .replace("STAGE3_HIGH_75+", "Rủi ro GĐ3 cao (≥75đ)")
    .replace("STAGE3_WARN_60_74", "Cảnh báo GĐ3 (60–74đ)")
    .replace("STAGE4_BLACKLIST", "Đè giá GĐ4 (Blacklist)")
    .replace("STAGE4_EXHAUSTION", "Kiệt sức bán GĐ4");
}

function renderSimpleTable(tableId, rows) {
  const el = document.getElementById(tableId);
  if (!el) return;
  if (!rows || !rows.length) {
    el.innerHTML = `<tbody><tr><td style="padding:14px;color:var(--text-muted);">Chưa có dữ liệu.</td></tr></tbody>`;
    return;
  }
  const cols = Object.keys(rows[0]);
  const isNumCol = (c) => rows.some((r) => typeof r[c] === "number");
  const fmtCell = (c, val) => {
    if (val === null || val === undefined || val === "") return "--";
    if (typeof val === "number") {
      if (Number.isInteger(val) && !/%|PF|W\/L|Target|Stop/i.test(c)) return fmtInt(val);
      const dec = /PF|W\/L/i.test(c) ? 2 : 1;
      return fmtNum(val, dec);
    }
    return fmtBtCohortVi(val);
  };
  const thead = `<thead><tr>${cols.map((c) => `<th class="${isNumCol(c) ? "num-col" : ""}">${escHtml(c)}</th>`).join("")}</tr></thead>`;
  const tbody = `<tbody>${rows
    .map(
      (r) =>
        `<tr>${cols
          .map((c) => `<td class="${isNumCol(c) ? "mono num-col" : ""}">${escHtml(fmtCell(c, r[c]))}</td>`)
          .join("")}</tr>`
    )
    .join("")}</tbody>`;
  el.innerHTML = thead + tbody;
}

function renderBacktest(bt) {
  state.backtest = bt;
  const summaryNoteEl = document.getElementById("bt-summary-note");
  if (!bt || !bt.available) {
    if (summaryNoteEl) {
      summaryNoteEl.style.display = "";
      summaryNoteEl.textContent =
        "Chưa có kết quả backtest lưu trên đĩa. Nhấn 'Chạy lại OOS' để mô phỏng lịch sử.";
    }
    return;
  }
  if (summaryNoteEl) {
    summaryNoteEl.textContent = "";
    summaryNoteEl.style.display = "none";
  }

  const eqEl = document.getElementById("bt-equity-chart");
  if (!state.charts.bt) {
    state.charts.bt = LightweightCharts.createChart(eqEl, {
      layout: { background: { type: "solid", color: getChartThemeTokens().bg }, textColor: getChartThemeTokens().text, fontSize: 12, attributionLogo: false },
      localization: { locale: "vi-VN", dateFormat: "yyyy-MM-dd" },
      grid: { vertLines: { color: getChartThemeTokens().grid }, horzLines: { color: getChartThemeTokens().grid } },
      rightPriceScale: { borderColor: getChartThemeTokens().border, scaleMargins: { top: 0.14, bottom: 0.12 } },
      timeScale: { borderColor: getChartThemeTokens().border, fixLeftEdge: true, rightOffset: 6 },
    });
    state.charts.btSeries = [
      state.charts.bt.addLineSeries({ color: getChartThemeTokens().btQual, lineWidth: 2, priceLineVisible: false }),
      state.charts.bt.addLineSeries({ color: getChartThemeTokens().btHigh, lineWidth: 1.8, priceLineVisible: false }),
      state.charts.bt.addLineSeries({ color: getChartThemeTokens().btCtrl, lineWidth: 1.7, lineStyle: 2, priceLineVisible: false }),
    ];
  }
  const curves = bt.equity_curves || {};
  state.charts.btSeries[0].setData(curves["ALL_QUALIFIED_65+"] || []);
  state.charts.btSeries[1].setData(curves["HIGH_80+"] || []);
  state.charts.btSeries[2].setData(curves["CONTROL_<50"] || []);
  state.charts.bt.applyOptions({ width: eqEl.clientWidth, height: eqEl.clientHeight });
  state.charts.bt.timeScale().fitContent();

  const mapPerfRows = (rows, firstKey, firstLabel) =>
    (rows || []).map((r) => ({
      [firstLabel]: fmtBtCohortVi(r[firstKey]),
      ...(r.regime ? { "Chế độ TT": r.regime === "UPTREND" ? "Tăng" : r.regime === "SIDEWAYS" ? "Đi ngang" : "Giảm" } : {}),
      ...(r.period ? { "Mẫu": r.period === "IN_SAMPLE" ? "Trong mẫu (IS)" : "Ngoài mẫu (OOS)" } : {}),
      "Lệnh": r.trades,
      "Thắng%": r.win_rate_pct,
      "Target%": r.target_hit_rate_pct,
      "TB%": r.avg_net_ret_pct,
      "PF": r.profit_factor,
      "DD%": r.max_drawdown_pct,
    }));

  renderSimpleTable("bt-overall-table", mapPerfRows(bt.overall, "group", "Nhóm"));
  renderSimpleTable(
    "bt-horizon-table",
    (bt.horizons || []).map((r) => ({
      "Nhóm": fmtBtCohortVi(r.group),
      "Khung": String(r.horizon || "").replace(/d$/i, " phiên"),
      "Số lệnh": r.trades,
      "Chạm Target%": r.breakout_success_pct,
    }))
  );
  renderSimpleTable("bt-period-table", mapPerfRows(bt.periods, "group", "Nhóm"));
  renderSimpleTable("bt-regime-table", mapPerfRows(bt.regimes, "group", "Nhóm"));
  renderSimpleTable(
    "bt-sens-table",
    (bt.sensitivity || []).map((r) => ({
      "Mục tiêu%": r.target_pct,
      "Cắt lỗ%": r.stop_pct,
      "Nhóm": fmtBtCohortVi(r.group),
      "Lệnh": r.trades,
      "Thắng%": r.win_rate_pct,
      "Target%": r.target_hit_rate_pct,
      "TB ròng%": r.avg_net_ret_pct,
      "PF": r.profit_factor,
      "W/L": r.win_loss_ratio,
      "MaxDD%": r.max_drawdown_pct,
    }))
  );
  renderSimpleTable(
    "bt-s2-horizon-table",
    (bt.stage2_horizons || []).map((r) => ({
      "Khung": r.horizon,
      "Mục tiêu": r.target,
      "Lệnh": r.trades,
      "Chạm Target%": r.target_hit_rate_pct,
      "Thắng%": r.win_rate_pct,
      "TB ròng%": r.avg_net_ret_pct,
      "PF": r.profit_factor,
    }))
  );
  renderSimpleTable(
    "bt-s2-trailing-table",
    (bt.stage2_trailing || []).map((r) => ({
      "Quy tắc Trailing": r.rule,
      "Lệnh": r.trades,
      "Thắng%": r.win_rate_pct,
      "TB ròng%": r.avg_net_ret_pct,
      "PF": r.profit_factor,
      "Trả lại lãi TB%": r.avg_profit_giveback_pct,
    }))
  );
  renderSimpleTable(
    "bt-s3-dist-table",
    (bt.stage3_dist || []).map((r) => ({
      "Nhóm": r.group,
      "Tín hiệu": r.signals,
      "Giảm ≥10%": r.true_pos_10pct_pct,
      "Giảm ≥15%": r.true_pos_15pct_pct,
      "Báo giả%": r.false_pos_break_pct,
      "Giảm 30p%": r.avg_max_drop_30d_pct,
      "Né DD%": r.avg_avoided_dd_pct,
    }))
  );
  renderSimpleTable(
    "bt-s4-md-table",
    (bt.stage4_markdown || []).map((r) => ({
      "Nhóm": r.group,
      "Tín hiệu": r.signals,
      "Thủng 10p%": r.lower_low_10d_pct,
      "Thủng 20p%": r.lower_low_20d_pct,
      "Bắt đáy TB%": r.blind_catch_avg_ret_pct,
      "Tạo nền 60p%": r.stabilize_30_60d_pct,
    }))
  );
}

async function loadBacktestData() {
  if (state.backtest && state.backtest.available) {
    renderBacktest(state.backtest);
    return;
  }
  const url = window.WQ_STATIC_MODE ? withCacheBust("./data/backtest.json") : "/api/backtest";
  const resp = await fetch(url, { cache: "no-store" });
  if (!resp.ok) {
    renderBacktest({ available: false });
    return;
  }
  const data = await resp.json();
  renderBacktest(data);
}

function updateLivePill(data) {
  const pill = document.getElementById("live-hose-pill");
  if (!pill) return;
  pill.classList.remove("is-live", "is-locked", "is-eod");
  if (data && data.locked) {
    pill.classList.add("is-locked");
    const jobTag = data.running_job === "atc" ? "ATC" : data.running_job === "eod" ? "EOD" : "Quét";
    pill.innerHTML = `<span class="live-dot" aria-hidden="true"></span><span>Khóa ${jobTag}</span>`;
    pill.title = data.lock_reason || "Đang khóa trạng thái để quét dữ liệu";
    return;
  }
  if (!state.liveEnabled) {
    pill.innerHTML = `<span class="live-dot" aria-hidden="true"></span><span>Tạm dừng</span>`;
    pill.title = "Bấm để bật lại giá trực tiếp sàn HOSE";
    return;
  }
  if (data && data.live_active) {
    pill.classList.add("is-live");
    const sessLbl = data.session_state === "LUNCH" ? "Nghỉ trưa" : "LIVE";
    pill.innerHTML = `<span class="live-dot" aria-hidden="true"></span><span>${sessLbl}</span>`;
    pill.title = `Trực tiếp SSI iBoard (${data.now_ict || "LIVE"} • ${data.count || 0} mã)`;
    return;
  }
  if (data && data.session_state === "EOD_SETTLED") {
    pill.classList.add("is-eod");
    pill.innerHTML = `<span class="live-dot" aria-hidden="true"></span><span>EOD</span>`;
    pill.title = "Đã chốt & đối soát số liệu EOD 15:30";
    return;
  }
  pill.innerHTML = `<span class="live-dot" aria-hidden="true"></span><span>Đóng</span>`;
  pill.title = "Ngoài giờ giao dịch HOSE (09:00–15:00 T2–T6)";
}

function applyLiveQuotesToUI(data) {
  if (!data || !data.quotes || !state.overview || !state.overview.all_stocks) return;
  const quotes = data.quotes;

  // 1. Update in-memory stock rows + visible DOM cells without destroying scroll/selection
  for (const r of state.overview.all_stocks) {
    const q = quotes[r.code];
    if (!q) continue;
    r.raw_close = q.p;
    r.pct_change_1d = q.chg;
    if (q.vr !== null && q.vr !== undefined) r.vol_ratio20 = q.vr;
    if (q.bu !== null && q.bu !== undefined) r.ssi_bu_ratio_pct = q.bu;
  }

  const tbody = document.getElementById("screener-tbody");
  if (tbody) {
    tbody.querySelectorAll("tr[data-code]").forEach((tr) => {
      const q = quotes[tr.dataset.code];
      if (!q) return;
      const tds = tr.children;
      if (tds.length >= 9) {
        tds[1].textContent = fmtNum(q.p);
        tds[2].textContent = fmtSign(q.chg, 1);
        tds[2].className = `mono ${q.chg >= 0 ? "pos" : "neg"}`;
        if (q.vr !== null && q.vr !== undefined) {
          if (typeof window.ecRenderVrMicroCell === "function") {
            window.ecRenderVrMicroCell(tds[8], Number(q.vr), `${fmtNum(q.vr, 2)}x`);
          } else {
            tds[8].textContent = `${fmtNum(q.vr, 2)}x`;
          }
        }
      }
    });
  }

  const mobileWrap = document.getElementById("mobile-stock-cards");
  if (mobileWrap) {
    mobileWrap.querySelectorAll(".m-stock-card[data-code]").forEach((card) => {
      const q = quotes[card.dataset.code];
      if (!q) return;
      const priceEl = card.querySelector(".m-card-price");
      if (priceEl) {
        priceEl.innerHTML = `${fmtNum(q.p)} <span class="${q.chg >= 0 ? "pos" : "neg"}" style="font-size:12px;">(${fmtSign(q.chg, 1)})</span>`;
      }
    });
  }

  // 2. Update active stock detail & live candlestick bar
  if (state.currentCode && state.currentDetail && quotes[state.currentCode]) {
    const q = quotes[state.currentCode];
    const det = state.currentDetail;
    det.summary.raw_close = q.p;
    det.summary.pct_change_1d = q.chg;
    if (q.bu !== null && q.bu !== undefined) det.summary.ssi_bu_ratio_latest = q.bu;

    const detPriceEl = document.getElementById("det-price");
    if (detPriceEl) detPriceEl.textContent = `${fmtInt(Number(q.p || 0) * 1000)} đ`;
    const detChgRsEl = document.getElementById("det-chg-rs");
    if (detChgRsEl) {
      const rs20 = det.summary.rs_20d_pct;
      detChgRsEl.innerHTML =
        `<span class="${q.chg >= 0 ? "pos" : "neg"}">1D: ${fmtSign(q.chg)}</span> • ` +
        `<span class="${rs20 >= 0 ? "pos" : "neg"}">RS 20p: ${fmtSign(rs20)}</span>`;
    }
    const detBuEl = document.getElementById("det-ssi-bu");
    if (detBuEl && q.bu !== null && q.bu !== undefined) {
      detBuEl.textContent = `Mua chủ động ${q.bu}% (Live ${q.s || "HOSE"})`;
    }

    // Update or append today's candle on Lightweight Charts
    if (state.charts.candle && state.charts.volHist && det.series && det.series.candles && det.series.candles.length) {
      const liveDate = q.d || data.trading_date;
      if (liveDate) {
        const candles = det.series.candles;
        const lastC = candles[candles.length - 1];
        const adjRatio = (lastC && lastC.raw_close > 0 && lastC.close > 0) ? (lastC.close / lastC.raw_close) : 1.0;
        const up = q.p >= q.o;
        const bar = {
          time: liveDate,
          open: Number((q.o * adjRatio).toFixed(2)),
          high: Number((Math.max(q.h, q.p, q.o) * adjRatio).toFixed(2)),
          low: Number((Math.min(q.l, q.p, q.o) * adjRatio).toFixed(2)),
          close: Number((q.p * adjRatio).toFixed(2)),
          raw_close: Number(q.p),
          volume: q.v,
          pct_change: q.chg,
        };
        const volBar = {
          time: liveDate,
          value: q.v,
          color: up ? "rgba(16, 185, 129, 0.55)" : "rgba(244, 63, 94, 0.55)",
        };
        if (lastC && lastC.time === liveDate) {
          candles[candles.length - 1] = bar;
          state.candleByTime.set(liveDate, bar);
          state.charts.candle.update(bar);
          state.charts.volHist.update(volBar);
        } else if (lastC && liveDate > lastC.time) {
          candles.push(bar);
          state.dateToLogical.set(liveDate, candles.length - 1);
          state.candleByTime.set(liveDate, bar);
          state.charts.candle.update(bar);
          state.charts.volHist.update(volBar);
        }
      }
    }
  }
}

async function syncOverviewAndCurrentStock(toastMsg) {
  const ovResp = await fetch("/api/overview", { cache: "no-store" });
  if (!ovResp.ok) return;
  const newOv = await ovResp.json();
  state.paper = null;
  if (typeof w1cState !== "undefined") w1cState.data = null;
  renderOverview(newOv);
  if (state.currentCode) {
    try {
      await selectStock(state.currentCode);
    } catch (_) {}
  }
  const paperTabActive = document.getElementById("tab-paper")?.classList.contains("active");
  if (paperTabActive) {
    loadPaperTradingData();
  }
  const w1cTabActive = document.getElementById("tab-w1c-advise")?.classList.contains("active");
  if (w1cTabActive && typeof loadW1cAdvisor === "function") {
    loadW1cAdvisor();
  }
  if (toastMsg) showToast(toastMsg, 5000);
}

function updateHybridExitBadge(ieStatus) {
  const badgeEl = document.getElementById("paper-hybrid-exit-badge");
  if (!badgeEl || !ieStatus) return;
  const execCnt = Array.isArray(ieStatus.today_executed) ? ieStatus.today_executed.length : 0;
  const watchCnt = Array.isArray(ieStatus.watched_deferred) ? ieStatus.watched_deferred.length : 0;
  if (execCnt > 0) {
    badgeEl.textContent = `Bán Lai Live • Đã khớp ${execCnt} lệnh`;
    badgeEl.className = "badge badge-pass";
  } else if (watchCnt > 0) {
    badgeEl.textContent = `Bán Lai Live • ${watchCnt} mã chờ 14:20/ATC`;
    badgeEl.className = "badge badge-warn";
  } else if (ieStatus.last_checked_ict) {
    badgeEl.textContent = `Bán Lai Live • Canh ${ieStatus.last_checked_ict}`;
    badgeEl.className = "badge badge-warn";
  }
}

async function handleIntradayExitSync(ieStatus) {
  if (!ieStatus || typeof ieStatus !== "object") return;
  updateHybridExitBadge(ieStatus);
  const seq = Number(ieStatus.exec_seq || 0);
  if (state.lastIntradayExecSeq === undefined) {
    state.lastIntradayExecSeq = seq;
    return;
  }
  if (seq > state.lastIntradayExecSeq) {
    state.lastIntradayExecSeq = seq;
    const list = Array.isArray(ieStatus.today_executed) ? ieStatus.today_executed : [];
    const lastEv = list.length ? list[list.length - 1] : null;
    const msg = lastEv
      ? `Bot vừa khớp Chốt Trong Phiên (${lastEv.time_ict || "Live"}): ${lastEv.code} (${fmtInt(lastEv.shares || 0)} cp @ ${fmtNum(lastEv.raw_price, 2)})`
      : "Bot vừa khớp lệnh Chốt Trong Phiên theo giá SSI Live!";
    await syncOverviewAndCurrentStock(msg);
  }
}

async function runManualIntradayExitCheck(btnEl) {
  if (window.WQ_STATIC_MODE) return;
  const origTxt = btnEl ? btnEl.textContent : "";
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.textContent = "Đang quét Live...";
  }
  try {
    const resp = await fetch("/api/paper-trading/intraday-check", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
      body: "{}",
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.detail || `HTTP ${resp.status}`);
    }
    const ie = data.intraday_exit || {};
    state.lastIntradayExecSeq = Number(ie.exec_seq || 0);
    updateHybridExitBadge(ie);
    if (data.paper) {
      state.paper = data.paper;
      renderPaperTrading(data.paper);
    }
    const justExec = Array.isArray(ie.just_executed) ? ie.just_executed : [];
    const watched = Array.isArray(ie.watched_deferred) ? ie.watched_deferred : [];
    if (justExec.length > 0) {
      const sumTxt = justExec.map((e) => `${e.code} (${fmtInt(e.shares)} cp @ ${fmtNum(e.raw_price, 2)})`).join(", ");
      await syncOverviewAndCurrentStock(`Đã khớp ${justExec.length} lệnh Chốt Trong Phiên: ${sumTxt}`);
    } else if (watched.length > 0) {
      const wTxt = watched.map((w) => w.code).join(", ");
      showToast(`Đã kiểm tra ${ie.checked_positions || 0} vị thế: ${wTxt} đang tạm giữ chờ sau 14:20/ATC xác nhận tránh rũ giả.`, 6000);
    } else {
      showToast(`Đã quét giá SSI Live (${ie.checked_positions || 0} vị thế đang giữ): Chưa có mã nào chạm ngưỡng Chốt lời TP / Cắt khẩn cấp.`, 4500);
    }
  } catch (err) {
    showToast(`Lỗi quét chốt lệnh Live: ${err.message}`, 6000, { isError: true });
  } finally {
    if (btnEl) {
      btnEl.disabled = false;
      btnEl.textContent = origTxt;
    }
  }
}

function updateSchedulerControls(sched) {
  const pill = document.getElementById("scheduler-pill");
  const noteEl = document.getElementById("atc-sched-note");
  if (!sched) return;
  if (sched.intraday_exit) {
    updateHybridExitBadge(sched.intraday_exit);
  }
  if (pill) {
    pill.classList.toggle("active", Boolean(sched.enabled));
    pill.textContent = sched.enabled
      ? `Tự động Canh Live + ${sched.atc_time} / ${sched.eod_time}: BẬT`
      : `Tự động Canh Live + ${sched.atc_time} / ${sched.eod_time}: TẮT`;
    pill.title = `${sched.last_event_note || ""} • Lịch kế tiếp: ${sched.next_run_label || ""}`;
  }
  if (noteEl) {
    const cleanNext = String(sched.next_run_label || "--")
      .replace(/^Phiên kế tiếp\s*/i, "")
      .replace(/\s+lúc\s+/i, " ")
      .replace(/\s+ICT\b/gi, "");
    noteEl.textContent = sched.running_job
      ? `Đang chạy ${sched.running_job.toUpperCase()}...`
      : `Canh Bán Lai Live · Kế tiếp: ${cleanNext}`;
  }
}

function renderSessionAndAtcPanel(ov) {
  if (!ov) return;
  const sess = ov.session_status || {};
  const atc = ov.atc_watchlist || {};
  const gate = atc.market_gate || {};
  if (sess.scan_timestamp_ict) state.lastSeenScanTs = sess.scan_timestamp_ict;

  const sched = sess.scheduler || null;
  if (sched) updateSchedulerControls(sched);

  const sessBadge = document.getElementById("atc-session-badge");
  const isProv = Boolean(sess.is_provisional ?? atc.is_provisional);
  if (sessBadge) {
    if (isProv) {
      sessBadge.textContent = sess.scan_mode === "ATC_INTRADAY"
        ? `PHIÊN TẠM ATC (${sess.scan_date || "--"})`
        : `TRONG PHIÊN (${sess.scan_date || "--"})`;
      sessBadge.className = "badge badge-phase-C";
    } else {
      sessBadge.textContent = `CHỐT EOD (${sess.scan_date || "--"})`;
      sessBadge.className = "badge badge-phase-D";
    }
  }

  const gateBadge = document.getElementById("atc-gate-badge");
  if (gateBadge) {
    gateBadge.style.display = "none";
  }

  const stripEl = document.getElementById("atc-session-strip");
  if (stripEl) {
    if (isProv && !state.atcCollapsed) {
      stripEl.style.display = "block";
      stripEl.className = "session-note-strip is-provisional";
      stripEl.textContent = "Giá xem trước trong phiên · Hệ thống tự khớp lệnh lúc 14:30 ATC & đối soát chốt sổ lúc 15:30 EOD.";
    } else {
      stripEl.style.display = "none";
    }
  }

  const buyList = atc.buy_ready || [];
  const nearList = atc.near_watch || [];
  const sellList = atc.sell_alerts || [];
  const cntBuy = document.getElementById("atc-cnt-buy");
  const cntNear = document.getElementById("atc-cnt-near");
  const cntSell = document.getElementById("atc-cnt-sell");
  if (cntBuy) cntBuy.textContent = String(atc.buy_ready_count ?? buyList.length);
  if (cntNear) cntNear.textContent = String(atc.near_watch_count ?? nearList.length);
  if (cntSell) cntSell.textContent = String(atc.sell_alerts_count ?? sellList.length);

  document.querySelectorAll("#atc-subtabs .chip").forEach((ch) => {
    ch.classList.toggle("active", ch.dataset.atcTab === state.atcTab);
  });

  const tbl = document.getElementById("atc-watchlist-table");
  if (!tbl) return;

  if (state.atcTab === "sell_alerts") {
    if (!sellList.length) {
      tbl.innerHTML = `<tbody><tr><td style="padding:14px;color:var(--text-muted);text-align:center;">Không có vị thế Bot đang giữ nào chạm điều kiện BÁN / Cắt lỗ ở phiên hiện tại.</td></tr></tbody>`;
      return;
    }
    tbl.innerHTML = `
      <thead><tr><th>Mã</th><th>Trạng thái</th><th>Giá tạm</th><th>Lãi/Lỗ%</th><th>Khuyến nghị xử lý Bán Lai (Live / ATC)</th></tr></thead>
      <tbody>
        ${sellList.map((s) => {
          const aType = String(s.alert_type || "");
          const bCls = aType.includes("CHỐT") ? "badge-pass" : (aType.includes("CANH CHỜ") ? "badge-warn" : "badge-phase-A");
          return `
          <tr class="atc-row" data-code="${escHtml(s.code)}">
            <td><strong class="mono" style="color:var(--accent);">${escHtml(s.code)}</strong></td>
            <td><span class="badge ${bCls}">${escHtml(aType)}</span></td>
            <td class="mono">${fmtNum(s.raw_close, 2)}</td>
            <td class="mono ${Number(s.pnl_pct) >= 0 ? "pos" : "neg"}">${fmtSign(s.pnl_pct, 2)}</td>
            <td style="white-space:normal;color:var(--text-primary);">${escHtml(s.detail)}</td>
          </tr>
        `;
        }).join("")}
      </tbody>
    `;
  } else if (state.atcTab === "near_watch") {
    if (!nearList.length) {
      tbl.innerHTML = `<tbody><tr><td style="padding:14px;color:var(--text-muted);text-align:center;">Không có mã GĐ 1/GĐ 2 Phase C–D nào cận kề vùng kích hoạt.</td></tr></tbody>`;
      return;
    }
    const sortedNear = [...nearList];
    if (state.atcSort && state.atcSort.col) {
      const { col, dir } = state.atcSort;
      const m = dir === "asc" ? 1 : -1;
      const vAtc = (n) => {
        if (col === "code") return String(n.code || "");
        if (col === "price") return Number(n.raw_close || 0);
        if (col === "pct1d") return Number(n.pct_1d || 0);
        if (col === "score") return Number(n.score || 0);
        if (col === "dist") return Number(n.dist_kc_pct || 0);
        if (col === "vol") return Number(n.vol_ratio20 || 0);
        if (col === "rr") return Number(n.rr || 0);
        return 0;
      };
      sortedNear.sort((a, b) => {
        const va = vAtc(a);
        const vb = vAtc(b);
        return typeof va === "string" ? va.localeCompare(vb) * m : (va - vb) * m;
      });
    }
    const atcTh = (colKey, lbl, isNum = false) => {
      const act = state.atcSort && state.atcSort.col === colKey;
      const ar = act ? (state.atcSort.dir === "asc" ? "ascending" : "descending") : "none";
      const ind = act ? (state.atcSort.dir === "asc" ? "↑" : "↓") : "";
      return `<th data-atc-sort="${colKey}" aria-sort="${ar}" class="${isNum ? "num-col" : ""}"><button type="button" class="th-sort-btn">${lbl} <span class="sort-ind" aria-hidden="true">${ind}</span></button></th>`;
    };
    const normalizeNearMissing = (n) => {
      const ph = String(n.phase || "");
      let txt = String(n.missing_text || "");
      if (ph && /Đang ở Phase [A-E]\b/.test(txt)) {
        txt = ph === "Phase D"
          ? txt.replace(/Đang ở Phase [A-E]\s*\(chờ vào Phase D\)/, "Đang ở Phase D (chờ đủ tiêu chí điểm nổ Pre-Breakout)")
          : txt.replace(/Đang ở Phase [A-E]\b/, `Đang ở ${ph}`);
      }
      return txt;
    };
    tbl.innerHTML = `
      <thead><tr>${atcTh("code", "Mã")}<th>GĐ • Phase</th>${atcTh("price", "Giá", true)}${atcTh("pct1d", "1D%", true)}${atcTh("score", "Điểm", true)}${atcTh("dist", "Cách KC", true)}${atcTh("vol", "KL/TB20", true)}${atcTh("rr", "R/R", true)}<th>Điều kiện còn thiếu để MUA ATC</th></tr></thead>
      <tbody>
        ${sortedNear.map((n) => `
          <tr class="atc-row" data-code="${escHtml(n.code)}" tabindex="0" role="button" aria-label="Xem mã ${escHtml(n.code)}">
            <td><strong class="mono">${escHtml(n.code)}</strong> <span style="font-size:12px;color:var(--text-muted);">${escHtml(n.sector)}</span></td>
            <td><span class="badge badge-gd-${n.stage_num}">GĐ ${n.stage_num}</span> <span class="badge ${phaseBadgeClass(n.phase)}">${escHtml(n.phase)}</span></td>
            <td class="mono num-col">${fmtNum(n.raw_close, 2)}</td>
            <td class="mono num-col ${Number(n.pct_1d) >= 0 ? "pos" : "neg"}">${fmtSign(n.pct_1d, 2)}</td>
            <td class="mono num-col"><span class="score-pill ${scoreClass(n.score)}">${fmtNum(n.score, 1)}</span></td>
            <td class="mono num-col">${fmtSign(n.dist_kc_pct, 1)}</td>
            <td class="mono num-col">${fmtNum(n.vol_ratio20, 2)}x</td>
            <td class="mono num-col">${fmtNum(n.rr, 2)}x</td>
            <td style="white-space:normal;color:var(--amber);font-size:12px;">${escHtml(normalizeNearMissing(n))}</td>
          </tr>
        `).join("")}
      </tbody>
    `;
  } else {
    if (!buyList.length) {
      tbl.innerHTML = `<tbody><tr><td style="padding:14px;color:var(--text-muted);text-align:center;">Chưa có mã nào đạt trọn vẹn bộ lọc MUA đầu phiên ATC hôm nay — xem mục "Sát điểm nổ" bên cạnh.</td></tr></tbody>`;
      return;
    }
    tbl.innerHTML = `
      <thead><tr><th>Mã</th><th>GĐ • Phase</th><th>Giá tạm</th><th>1D%</th><th>Điểm</th><th>Cách KC</th><th>KL/TB20</th><th>R/R</th><th>SL / Target</th><th>Đặt mua / Bot W1c &amp; AI</th></tr></thead>
      <tbody>
        ${buyList.map((b) => `
          <tr class="atc-row" data-code="${escHtml(b.code)}">
            <td><strong class="mono" style="color:var(--emerald);">${escHtml(b.code)}</strong> <span style="font-size:12px;color:var(--text-muted);">${escHtml(b.sector)}</span></td>
            <td><span class="badge badge-gd-${b.stage_num}">GĐ ${b.stage_num}</span> <span class="badge ${phaseBadgeClass(b.phase)}">${escHtml(b.phase)}</span></td>
            <td class="mono"><strong>${fmtNum(b.raw_close, 2)}</strong></td>
            <td class="mono ${Number(b.pct_1d) >= 0 ? "pos" : "neg"}">${fmtSign(b.pct_1d, 2)}</td>
            <td class="mono"><span class="score-pill ${scoreClass(b.score_p1)}">${fmtNum(b.score_p1, 1)}</span></td>
            <td class="mono">${fmtSign(b.dist_kc_pct, 1)}</td>
            <td class="mono">${fmtNum(b.vol_ratio20, 2)}x</td>
            <td class="mono">${fmtNum(b.rr, 2)}x</td>
            <td class="mono" style="font-size:12px;"><span class="neg">${fmtNum(b.stop_loss, 2)}</span> / <span class="pos">${Number(b.target) > 0 ? fmtNum(b.target, 2) : "MA50/Trail"}</span></td>
            <td style="white-space:normal;font-size:12px;color:${b.bot_executable ? "var(--emerald)" : "var(--amber)"};">${b.bot_executable ? `Dự kiến ${Number(b.est_shares).toLocaleString()} cp • ` : ""}${escHtml(b.gate_note)}</td>
          </tr>
        `).join("")}
      </tbody>
    `;
  }

  tbl.querySelectorAll("thead th[data-atc-sort]").forEach((th) => {
    th.querySelector("button")?.addEventListener("click", () => {
      const col = th.dataset.atcSort;
      if (state.atcSort.col === col) {
        state.atcSort.dir = state.atcSort.dir === "desc" ? "asc" : "desc";
      } else {
        state.atcSort = { col, dir: col === "code" ? "asc" : "desc" };
      }
      renderSessionAndAtcPanel(ov);
    });
  });

  tbl.querySelectorAll("tr.atc-row").forEach((tr) => {
    tr.setAttribute("tabindex", "0");
    tr.setAttribute("role", "button");
    tr.addEventListener("click", () => {
      if (tr.dataset.code) selectStock(tr.dataset.code, { openChartOnMobile: true });
    });
    tr.addEventListener("keydown", (ev) => {
      if ((ev.key === "Enter" || ev.key === " ") && tr.dataset.code) {
        ev.preventDefault();
        selectStock(tr.dataset.code, { openChartOnMobile: true });
      }
    });
  });
}

function wireEvents() {
  // Sortable Screener Table Headers
  document.querySelectorAll("#screener-main-table thead th[data-sort-col]").forEach((th) => {
    th.querySelector("button")?.addEventListener("click", () => {
      const col = th.dataset.sortCol;
      if (state.screenerSort.col === col) {
        state.screenerSort.dir = state.screenerSort.dir === "desc" ? "asc" : "desc";
      } else {
        state.screenerSort = { col, dir: col === "code" ? "asc" : "desc" };
      }
      syncScreenerSortHeaders();
      renderScreenerTable();
    });
  });

  document.getElementById("btn-reset-filters")?.addEventListener("click", resetScreenerFilters);

  const chkDisqDesktop = document.getElementById("chk-include-disq");
  const chkDisqMobile = document.getElementById("chk-include-disq-mobile");
  if (chkDisqDesktop && chkDisqMobile) {
    chkDisqDesktop.addEventListener("change", () => { chkDisqMobile.checked = chkDisqDesktop.checked; });
    chkDisqMobile.addEventListener("change", () => {
      chkDisqDesktop.checked = chkDisqMobile.checked;
      setActiveStage(state.filterStage);
    });
  }

  // Unified 4-Stage chips synced 1-1 with cycle breadth bar
  document.querySelectorAll("#stage-chips .chip").forEach((ch) => {
    ch.addEventListener("click", () => {
      setActiveStage(ch.dataset.stage || "", { phase: document.getElementById("filter-phase")?.value || "" });
    });
  });

  ["chk-top15-only", "chk-include-disq", "filter-sector", "filter-phase"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("change", () => setActiveStage(state.filterStage));
  });

  ["filter-min-score", "filter-search"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("input", renderScreenerTable);
  });

  // Chart toggles & lookback
  ["chk-phases", "chk-markers", "chk-zones", "chk-mas"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => {
      if (state.currentDetail) renderStockChartAndDetails(state.currentDetail);
    });
  });
  document.getElementById("chart-lookback").addEventListener("change", () => {
    if (state.currentCode) selectStock(state.currentCode);
  });
  document.getElementById("btn-reset-chart").addEventListener("click", () => {
    if (state.currentDetail) renderStockChartAndDetails(state.currentDetail);
  });

  // Global ticker search
  const gSearch = document.getElementById("global-ticker-search");
  gSearch.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && gSearch.value.trim()) {
      selectStock(gSearch.value.trim(), { openChartOnMobile: true });
    }
  });
  gSearch.addEventListener("change", () => {
    const val = gSearch.value.trim().toUpperCase();
    if (val.length >= 2 && state.overview && state.overview.all_stocks.some((s) => s.code === val)) {
      selectStock(val, { openChartOnMobile: true });
    }
  });

  // Rescan / 14:30 ATC / 15:30 EOD Repair
  const runScan = async (refresh, mode = "auto", btnId = "btn-rescan") => {
    const btn = document.getElementById(btnId);
    if (btn) btn.disabled = true;
    const msg =
      mode === "atc"
        ? "Đang quét phiên ATC (14:30) từ VNDirect & SSI iBoard để lọc cổ phiếu MUA..."
        : mode === "eod"
        ? "Đang quét lại (15:30) để sửa dữ liệu tạm 14:30 sang EOD chuẩn & đối chiếu Bot..."
        : "Đang quét lại toàn bộ sàn HOSE trên cache...";
    showToast(msg, 6000);
    try {
      const resp = await fetch("/api/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh, mode }),
      });
      const ov = await resp.json();
      state.paper = null; // Reload updated provisional/settled Bot ledger cleanly when opening Tab 5
      if (typeof w1cState !== "undefined") w1cState.data = null;
      renderOverview(ov);
      const w1cTabActive = document.getElementById("tab-w1c-advise")?.classList.contains("active");
      if (w1cTabActive && typeof loadW1cAdvisor === "function") {
        loadW1cAdvisor();
      }
      const sessTag = (ov.session_status && ov.session_status.is_provisional) ? "Tạm tính ATC" : "Chốt chuẩn EOD";
      const buyCnt = (ov.atc_watchlist && ov.atc_watchlist.buy_ready_count) || 0;
      const gitMsg = ov.session_status && ov.session_status.git_sync && ov.session_status.git_sync.message
        ? ` • ${ov.session_status.git_sync.message}`
        : "";
      showToast(`Hoàn tất (${sessTag} • ${ov.stats.evaluated_count} mã • ${buyCnt} mã đạt chuẩn MUA ATC)${gitMsg}`, 6000);
    } catch (e) {
      showToast(`Lỗi khi quét: ${e.message}`);
    } finally {
      if (btn) btn.disabled = false;
    }
  };
  document.getElementById("btn-rescan").addEventListener("click", () => runScan(false, "auto", "btn-rescan"));
  const btnAtc = document.getElementById("btn-scan-atc");
  if (btnAtc) btnAtc.addEventListener("click", () => runScan(true, "atc", "btn-scan-atc"));
  const btnEod = document.getElementById("btn-scan-eod");
  if (btnEod) btnEod.addEventListener("click", () => runScan(true, "eod", "btn-scan-eod"));

  // Manual Hybrid Intraday Exit Check buttons
  const btnPaperLiveExit = document.getElementById("btn-paper-intraday-check");
  if (btnPaperLiveExit) {
    btnPaperLiveExit.addEventListener("click", () => runManualIntradayExitCheck(btnPaperLiveExit));
  }
  const btnOpsLiveExit = document.getElementById("btn-intraday-exit-check");
  if (btnOpsLiveExit) {
    btnOpsLiveExit.addEventListener("click", () => runManualIntradayExitCheck(btnOpsLiveExit));
  }

  // Local Scheduler toggle pill
  const schedPill = document.getElementById("scheduler-pill");
  if (schedPill) {
    schedPill.addEventListener("click", async () => {
      const nextEnabled = !schedPill.classList.contains("active");
      try {
        const resp = await fetch("/api/scheduler/toggle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: nextEnabled }),
        });
        const data = await resp.json();
        updateSchedulerControls(data.scheduler);
        showToast(nextEnabled ? "Đã BẬT lịch tự động 14:30 ATC & 15:30 EOD" : "Đã TẮT lịch tự động");
      } catch (e) {
        showToast(`Lỗi đổi lịch tự động: ${e.message}`);
      }
    });
  }

  // ATC Screener sub-tabs & collapse toggle
  document.querySelectorAll("#atc-subtabs .chip").forEach((ch) => {
    ch.addEventListener("click", () => {
      state.atcTab = ch.dataset.atcTab || "buy_ready";
      if (state.overview) renderSessionAndAtcPanel(state.overview);
    });
  });
  const btnToggleAtc = document.getElementById("btn-toggle-atc-panel");
  if (btnToggleAtc) {
    btnToggleAtc.addEventListener("click", () => {
      state.atcCollapsed = !state.atcCollapsed;
      const body = document.getElementById("atc-panel-body");
      if (body) body.style.display = state.atcCollapsed ? "none" : "block";
      btnToggleAtc.textContent = state.atcCollapsed ? "Mở rộng" : "Thu gọn";
      if (state.overview) renderSessionAndAtcPanel(state.overview);
    });
  }

  // Backtest Run
  document.getElementById("btn-run-backtest").addEventListener("click", async () => {
    const btn = document.getElementById("btn-run-backtest");
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Đang tính Backtest (~1-2p)...";
    showToast("Đang chạy kiểm định walk-forward OOS toàn sàn HOSE (~1-2 phút, các tab khác vẫn xem bình thường)...", 7000);
    try {
      const payload = {
        target_pct: Number(document.getElementById("bt-target").value) / 100.0,
        stop_pct: Number(document.getElementById("bt-stop").value) / 100.0,
        max_horizon: Number(document.getElementById("bt-horizon").value),
      };
      const resp = await fetch("/api/backtest/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      const data = await resp.json();
      if (data && data.available) {
        renderBacktest(data);
        showToast("Đã hoàn thành kiểm định Backtest Out-of-Sample!");
      } else {
        showToast("Không nhận được dữ liệu Backtest hợp lệ, giữ nguyên kết quả cũ.");
      }
    } catch (e) {
      showToast(`Lỗi chạy Backtest: ${e.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = origText;
    }
  });
}

function updateStickyOffset() {
  const topbar = document.querySelector(".topbar");
  if (!topbar) return;
  const offset = Math.ceil(topbar.getBoundingClientRect().height) + 12;
  document.documentElement.style.setProperty("--sticky-offset", `${offset}px`);
}

async function bootstrap() {
  updateStickyOffset();
  const topbarEl = document.querySelector(".topbar");
  if (topbarEl) new ResizeObserver(updateStickyOffset).observe(topbarEl);
  window.addEventListener("resize", updateStickyOffset);
  initTabs();
  createStockCharts();
  wireEvents();

  if (window.WQ_STATIC_MODE) {
    document.getElementById("btn-rescan").style.display = "none";
    const btnAtcEl = document.getElementById("btn-scan-atc");
    const btnEodEl = document.getElementById("btn-scan-eod");
    const btnLiveExitOpsEl = document.getElementById("btn-intraday-exit-check");
    const btnLiveExitPaperEl = document.getElementById("btn-paper-intraday-check");
    const tgPanelEl = document.getElementById("w1c-telegram-panel");
    const schedPillEl = document.getElementById("scheduler-pill");
    const livePillEl = document.getElementById("live-hose-pill");
    const expAtcEl = document.getElementById("export-atc-link");
    if (btnAtcEl) btnAtcEl.style.display = "none";
    if (btnEodEl) btnEodEl.style.display = "none";
    if (btnLiveExitOpsEl) btnLiveExitOpsEl.style.display = "none";
    if (btnLiveExitPaperEl) btnLiveExitPaperEl.style.display = "none";
    if (tgPanelEl) tgPanelEl.style.display = "none";
    if (schedPillEl) schedPillEl.style.display = "none";
    if (livePillEl) livePillEl.style.display = "none";
    if (expAtcEl) expAtcEl.setAttribute("href", withCacheBust("./data/atc_buy.csv"));
    document.getElementById("static-mode-badge").style.display = "inline-block";
    document.getElementById("bt-controls-row").style.display = "none";
    document.getElementById("export-top15-link").setAttribute("href", withCacheBust("./data/top15.csv"));
    document.getElementById("export-full-link").setAttribute("href", withCacheBust("./data/full_scan.csv"));
    const lbSel = document.getElementById("chart-lookback");
    const opt600 = lbSel.querySelector('option[value="600"]');
    if (opt600) opt600.remove();
  }

  try {
    if (!window.WQ_STATIC_MODE) {
      // Poll /api/status briefly while server warms up Parquet cache on first boot
      for (let attempt = 0; attempt < 45; attempt++) {
        const stResp = await fetch("/api/status", { cache: "no-store" });
        if (!stResp.ok) {
          await new Promise((res) => setTimeout(res, 1500));
          continue;
        }
        const st = await stResp.json();
        if (st.error) {
          showToast(`Lỗi khởi tạo dữ liệu: ${st.error}`, 8000);
          return;
        }
        if (st.ready) break;
        if (attempt === 0) showToast("Đang nạp dữ liệu HOSE vào bộ nhớ...", 8000);
        await new Promise((res) => setTimeout(res, 1500));
      }
      // Live HOSE pill toggle
      const livePill = document.getElementById("live-hose-pill");
      if (livePill) {
        livePill.addEventListener("click", () => {
          state.liveEnabled = !state.liveEnabled;
          updateLivePill({ locked: state.liveLocked, live_active: state.liveEnabled, session_state: state.liveState, now_ict: state.liveLastTick });
          showToast(state.liveEnabled ? "Đã BẬT nhảy giá trực tiếp sàn HOSE" : "Đã TẠM DỪNG nhảy giá trực tiếp");
        });
      }

      // Live HOSE ticker every 5s (pauses automatically when tab is hidden in background)
      const pollLiveHose = async () => {
        if (document.hidden) return;
        try {
          const lr = await fetch("/api/live-quotes", { cache: "no-store" });
          if (!lr.ok) return;
          const ldata = await lr.json();
          const wasLocked = state.liveLocked;
          state.liveLocked = Boolean(ldata.locked);
          state.liveState = ldata.session_state || "CLOSED";
          state.liveLastTick = ldata.now_ict || "";
          updateLivePill(ldata);

          if (ldata.locked && !wasLocked) {
            showToast(ldata.lock_reason || "Đang khóa bảng giá để bot chạy suy đoán Wyckoff...", 6000);
            return;
          }
          if (!ldata.locked && wasLocked) {
            await syncOverviewAndCurrentStock(
              ldata.session_state === "EOD_SETTLED"
                ? "Đã sửa & chốt đúng số liệu EOD (15:30)!"
                : "Bot Wyckoff 14:30 đã xong — Mở khóa & tiếp tục nhảy giá HOSE!"
            );
            return;
          }
          if (ldata.scan_timestamp_ict && state.lastSeenScanTs && ldata.scan_timestamp_ict !== state.lastSeenScanTs) {
            state.lastSeenScanTs = ldata.scan_timestamp_ict;
            await syncOverviewAndCurrentStock(
              ldata.session_state === "EOD_SETTLED"
                ? "Đã tự động cập nhật số liệu chuẩn EOD (15:30)"
                : "Đã tự động đồng bộ kết quả quét mới"
            );
          }
          if (ldata.intraday_exit) {
            await handleIntradayExitSync(ldata.intraday_exit);
          }
          if (!ldata.locked && ldata.live_active && state.liveEnabled) {
            applyLiveQuotesToUI(ldata);
          }
        } catch (_) {}
      };
      setTimeout(pollLiveHose, 1500);
      setInterval(pollLiveHose, 5000);

      // Background auto-sync every 25s when local scheduler completes 14:30 ATC, 15:30 EOD, or Intraday Sell
      const pollSchedulerStatus = async () => {
        if (document.hidden) return;
        try {
          const sr = await fetch("/api/scheduler/status", { cache: "no-store" });
          if (!sr.ok) return;
          const sdata = await sr.json();
          if (sdata.scheduler) updateSchedulerControls(sdata.scheduler);
          if (sdata.intraday_exit) await handleIntradayExitSync(sdata.intraday_exit);
          if (sdata.scan_timestamp_ict && state.lastSeenScanTs && sdata.scan_timestamp_ict !== state.lastSeenScanTs) {
            state.lastSeenScanTs = sdata.scan_timestamp_ict;
            await syncOverviewAndCurrentStock(
              `Đã tự động cập nhật dữ liệu mới (${sdata.is_provisional ? "ATC 14:30" : "Chốt EOD 15:30"})`
            );
          }
        } catch (_) {}
      };
      setInterval(pollSchedulerStatus, 25000);
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden) {
          pollLiveHose();
          pollSchedulerStatus();
        }
      });
    }
    const ovUrl = window.WQ_STATIC_MODE ? withCacheBust("./data/overview.json") : "/api/overview";
    const resp = await fetch(ovUrl, dataFetchOpts());
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const ov = await resp.json();
    renderOverview(ov);
  } catch (e) {
    showToast(`Không thể tải dữ liệu khởi tạo: ${e.message}`);
  }
}

document.addEventListener("DOMContentLoaded", bootstrap);

/* ==================== TAB 5: AUTOMATED EOD PAPER TRADING BOT ==================== */

function escHtml(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtVndMillions(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const m = Number(v) / 1_000_000;
  if (Math.abs(m) >= 1000) return `${(m / 1000).toFixed(2)} tỷ`;
  return `${m.toFixed(1)} tr`;
}

function fmtSignedVndMillions(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const m = Number(v) / 1_000_000;
  const sign = m >= 0 ? "+" : "";
  if (Math.abs(m) >= 1000) return `${sign}${(m / 1000).toFixed(2)} tỷ`;
  return `${sign}${m.toFixed(2)} tr`;
}

function buildBotHeroCardHtml({ botClass, badgeClass, botTitle, versionTag, sum, openList, isW1c }) {
  const retPct = Number(sum.total_return_pct || 0);
  const vniPct = Number(sum.vnindex_return_pct || 0);
  const alphaPct = sum.alpha_pct !== undefined ? Number(sum.alpha_pct) : (retPct - vniPct);
  const initCap = Number(sum.initial_capital_vnd || 1_000_000_000);
  const netPnlVnd = sum.total_pnl_vnd ?? (Number(sum.nav_vnd || initCap) - initCap);
  const vniPnlVnd = sum.vnindex_pnl_vnd ?? Math.round(initCap * (vniPct / 100));
  const alphaPnlVnd = netPnlVnd - vniPnlVnd;

  const wrDisplay = sum.win_rate_pct !== null && sum.win_rate_pct !== undefined
    ? `${Number(sum.win_rate_pct).toFixed(1)}%`
    : "Chờ chốt";
  const wrCls = sum.win_rate_pct == null ? "" : (Number(sum.win_rate_pct) >= 50 ? "pos" : "gold-text");
  const leaderExtra = isW1c && Number(sum.leader_closed_count) > 0 ? ` · ${sum.leader_closed_count} Leader` : "";
  const wrSub = sum.closed_count > 0
    ? `${sum.win_count}T / ${sum.loss_count}B (${sum.closed_count} lệnh${leaderExtra})`
    : "Chưa có lệnh đóng";

  const heldCodes = (openList || []).map((p) => p.code).join(", ");
  const heldSummary = (sum.open_count ?? 0) > 0
    ? `Giữ ${sum.open_count} mã (${escHtml(heldCodes)}) · Tiền ${fmtNum(sum.cash_pct, 1)}%`
    : `100% tiền mặt`;
  const dotCls = isW1c ? "dot-w1c" : "dot-ai";

  return `
    <div class="bot-hero-card">
      <div class="bot-hero-head">
        <div class="bot-hero-title">
          <span class="bot-dot ${dotCls}"></span>
          <span>${escHtml(botTitle)}</span>
          <span class="badge ${badgeClass}">${escHtml(versionTag)}</span>
        </div>
        <span class="badge badge-neutral">${heldSummary}</span>
      </div>
      <div class="bot-kpi-matrix">
        <div class="bot-kpi-cell">
          <div class="kpi-label">Tài sản ròng (NAV)</div>
          <div class="kpi-value mono ${retPct >= 0 ? "pos" : "neg"}">${fmtVndMillions(sum.nav_vnd)}</div>
          <div class="kpi-sub">Lũy kế <strong>${fmtSign(retPct, 2)}</strong></div>
        </div>
        <div class="bot-kpi-cell">
          <div class="kpi-label">Alpha vs VN-Index</div>
          <div class="kpi-value mono ${alphaPct >= 0 ? "pos" : "neg"}">${fmtSign(alphaPct, 2)}</div>
          <div class="kpi-sub">${fmtSignedVndMillions(alphaPnlVnd)} (VNI ${fmtSign(vniPct, 2)})</div>
        </div>
        <div class="bot-kpi-cell">
          <div class="kpi-label">Tỷ lệ Thắng</div>
          <div class="kpi-value mono ${wrCls}">${wrDisplay}</div>
          <div class="kpi-sub">${wrSub}</div>
        </div>
        <div class="bot-kpi-cell">
          <div class="kpi-label">Lãi ròng &amp; Profit Factor</div>
          <div class="kpi-value mono ${netPnlVnd >= 0 ? "pos" : "neg"}">${fmtSignedVndMillions(netPnlVnd)}</div>
          <div class="kpi-sub">PF <strong>${sum.profit_factor ?? "--"}</strong></div>
        </div>
        <div class="bot-kpi-cell">
          <div class="kpi-label">Max Drawdown</div>
          <div class="kpi-value mono neg">${fmtNum(sum.max_drawdown_pct, 2)}%</div>
          <div class="kpi-sub">Sharpe <strong>${fmtNum(sum.sharpe_ratio, 2)}</strong> · Calmar <strong>${sum.calmar_ratio != null ? `${fmtNum(sum.calmar_ratio, 2)}x` : "--"}</strong></div>
        </div>
        <div class="bot-kpi-cell">
          <div class="kpi-label">Tháng thắng VN-Index</div>
          <div class="kpi-value mono pos">${sum.beat_vni_months ?? 0}/${sum.total_months ?? 0} tháng</div>
          <div class="kpi-sub">Tỷ trọng CP TB ${fmtNum(sum.avg_exposure_pct, 1)}%</div>
        </div>
      </div>
    </div>
  `;
}

function renderBotOpenSection(openList, countId, tableId, cardsId, botLabel) {
  const cntEl = document.getElementById(countId);
  if (cntEl) cntEl.textContent = String(openList.length);
  const openTbl = document.getElementById(tableId);
  const openCards = document.getElementById(cardsId);
  if (!openTbl) return;

  if (openList.length === 0) {
    openTbl.innerHTML = `<thead><tr><th>Trạng thái danh mục</th></tr></thead><tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">${escHtml(botLabel)} hiện đang giữ 100% tiền mặt (chưa có mã đạt đủ bộ lọc vào lệnh mới).</td></tr></tbody>`;
    if (openCards) {
      openCards.innerHTML = `<div class="m-stock-card" style="text-align:center;color:var(--text-muted);">${escHtml(botLabel)} hiện đang giữ 100% tiền mặt.</div>`;
    }
    return;
  }

  openTbl.innerHTML = `
    <thead>
      <tr>
        <th>Mã &amp; Pha</th>
        <th>Mua &rarr; Nay</th>
        <th>SL / TP</th>
        <th>Lãi/Lỗ</th>
        <th>Lý do vào lệnh</th>
      </tr>
    </thead>
    <tbody>
      ${openList.map((p) => {
        const isLeader = String(p.entry_type || "f5") === "leader";
        const pnlCls = Number(p.unrealized_pnl_pct) >= 0 ? "pos" : "neg";
        const tgtTxt = Number(p.target_price) > 0 ? fmtNum(p.target_price, 2) : "Trail";
        const tPlusTag = Number(p.earliest_sell_bar_left) > 0
          ? `<span class="badge badge-warn">Chờ T+${p.earliest_sell_bar_left}</span>`
          : `<span class="badge badge-pass">Đủ T+</span>`;
        const typeBadge = isLeader
          ? `<span class="badge badge-phase-E">Leader</span>`
          : `<span class="badge ${phaseBadgeClass(p.current_phase)}">${escHtml(p.current_phase)}</span>`;
        const shortEntry = String(p.entry_date || "").slice(5) || p.entry_date;
        return `
          <tr>
            <td><span class="paper-code-link mono" data-code="${escHtml(p.code)}">${escHtml(p.code)}</span><div style="margin-top:3px;">${typeBadge}</div></td>
            <td class="mono" style="white-space:nowrap;" title="Ngày mua: ${escHtml(p.entry_date)}">${fmtNum(p.entry_adj_price, 2)} &rarr; <strong>${fmtNum(p.current_adj_price, 2)}</strong><div style="font-size:11px;color:var(--text-muted);">${fmtInt(p.shares || 0)} cp · ${escHtml(shortEntry)}</div></td>
            <td class="mono" style="font-size:11.5px;white-space:nowrap;"><span class="neg">${fmtNum(p.stop_price, 2)}</span> / <span class="pos">${tgtTxt}</span><div style="margin-top:2px;">${tPlusTag} <span style="color:var(--text-muted);">${p.bars_held}p</span></div></td>
            <td class="mono ${pnlCls}" style="white-space:nowrap;"><strong>${fmtSign(p.unrealized_pnl_pct, 2)}</strong><div style="font-size:11.5px;">${fmtSignedVndMillions(p.unrealized_pnl_vnd)}</div></td>
            <td class="col-trade-reason">${escHtml(p.entry_reason)}</td>
          </tr>
        `;
      }).join("")}
    </tbody>
  `;

  if (openCards) {
    openCards.innerHTML = openList.map((p) => {
      const isLeader = String(p.entry_type || "f5") === "leader";
      const pnlCls = Number(p.unrealized_pnl_pct) >= 0 ? "pos" : "neg";
      const tgtTxt = Number(p.target_price) > 0 ? fmtNum(p.target_price, 2) : "MA50/Trail";
      const tPlusTxt = Number(p.earliest_sell_bar_left) > 0 ? `Chờ T+${p.earliest_sell_bar_left}` : "Đủ T+2.5";
      return `
        <div class="m-stock-card">
          <div class="m-card-top">
            <div class="m-card-left">
              <span class="m-card-code paper-code-link" data-code="${escHtml(p.code)}">${escHtml(p.code)}</span>
              <span class="badge ${isLeader ? "badge-phase-E" : phaseBadgeClass(p.current_phase)}">${isLeader ? "Leader" : escHtml(p.current_phase)}</span>
              <span class="badge badge-info">${Number(p.shares || 0).toLocaleString()} cp</span>
            </div>
            <div class="m-card-right">
              <div class="m-card-price mono ${pnlCls}">${fmtSign(p.unrealized_pnl_pct, 2)}<div style="font-size:12px;">${fmtSignedVndMillions(p.unrealized_pnl_vnd)}</div></div>
            </div>
          </div>
          <div class="m-card-meta">
            <span>Mua: <strong>${escHtml(p.entry_date)}</strong> @ ${fmtNum(p.entry_adj_price, 2)}</span>
            <span>Hiện tại: <strong>${fmtNum(p.current_adj_price, 2)}</strong></span>
            <span>SL/TP: <span class="neg">${fmtNum(p.stop_price, 2)}</span> / <span class="pos">${tgtTxt}</span></span>
            <span>${tPlusTxt} (${p.bars_held}p)</span>
          </div>
          <div class="m-card-foot">${escHtml(p.entry_reason)}</div>
        </div>
      `;
    }).join("");
  }
}

function renderBotClosedSection(closedList, sum, countId, subId, tableId, cardsId, isW1c, aiModeKey = "") {
  const cntEl = document.getElementById(countId);
  if (cntEl) cntEl.textContent = String(closedList.length);
  const subEl = document.getElementById(subId);
  if (subEl) {
    const totalClosed = (sum && sum.closed_count > 0) ? sum.closed_count : closedList.length;
    if (totalClosed > 0) {
      const winCnt = (sum && sum.win_count != null) ? sum.win_count : closedList.filter((t) => Boolean(t.is_win)).length;
      const lossCnt = (sum && sum.loss_count != null) ? sum.loss_count : (totalClosed - winCnt);
      const wrVal = (sum && sum.win_rate_pct != null) ? sum.win_rate_pct : ((winCnt / totalClosed) * 100);
      const avgRetVal = (sum && sum.avg_closed_ret_pct != null)
        ? sum.avg_closed_ret_pct
        : (closedList.length ? closedList.reduce((acc, t) => acc + Number(t.net_pnl_pct || 0), 0) / closedList.length : 0);
      let pfTxt;
      if (sum && sum.profit_factor != null) {
        pfTxt = fmtNum(sum.profit_factor, 2);
      } else {
        const grossWin = closedList.filter((t) => Number(t.net_pnl_vnd || 0) > 0).reduce((acc, t) => acc + Number(t.net_pnl_vnd || 0), 0);
        const grossLoss = Math.abs(closedList.filter((t) => Number(t.net_pnl_vnd || 0) < 0).reduce((acc, t) => acc + Number(t.net_pnl_vnd || 0), 0));
        pfTxt = grossLoss > 0 ? fmtNum(grossWin / grossLoss, 2) : (grossWin > 0 ? "∞" : "0.00");
      }
      const leaderTxt = isW1c && sum && Number(sum.leader_closed_count) > 0
        ? ` • ${sum.leader_closed_count} lệnh Leader (${fmtSignedVndMillions(sum.leader_pnl_vnd)})`
        : "";
      subEl.textContent =
        `Win Rate ${fmtNum(wrVal, 1)}% (${winCnt} thắng / ${lossCnt} thua) • TB ${fmtSign(avgRetVal, 2)}/lệnh • PF ${pfTxt}${leaderTxt}`;
    } else {
      subEl.textContent = "";
    }
  }
  const closedTbl = document.getElementById(tableId);
  const closedCards = document.getElementById(cardsId);
  if (!closedTbl) return;

  if (closedList.length === 0) {
    closedTbl.innerHTML = `<thead><tr><th>Lịch sử đóng lệnh</th></tr></thead><tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Chưa có lệnh nào đóng trong sổ này.</td></tr></tbody>`;
    if (closedCards) {
      closedCards.innerHTML = isMobileViewport() ? `<div class="m-stock-card" style="text-align:center;color:var(--text-muted);">Chưa có lệnh đóng trong sổ này.</div>` : "";
    }
    return;
  }

  const INITIAL_CAP = 15;
  const isExp = Boolean(state.closedExpanded[tableId]);
  const visibleClosed = isExp ? closedList : closedList.slice(0, INITIAL_CAP);
  const moreCnt = closedList.length - visibleClosed.length;

  closedTbl.innerHTML = `
    <thead>
      <tr>
        <th>Mã &amp; Nhóm</th>
        <th>Thời gian</th>
        <th>Giá Mua &rarr; Bán</th>
        <th>Lãi/Lỗ ròng</th>
        <th>Lý do BÁN</th>
      </tr>
    </thead>
    <tbody>
      ${visibleClosed.map((t) => {
        const epStr = String(t.entry_phase || "");
        const isLeader = epStr.includes("Leader") || String(t.entry_reason || "").includes("[LEADER");
        const isAiReb = epStr.includes("AI Bắt đáy");
        const isAiAlpha = epStr.includes("AI Alpha");
        const cls = t.is_win ? "pos" : "neg";
        const resBadge = t.is_win ? `<span class="badge badge-pass">THẮNG</span>` : `<span class="badge badge-fail">THUA</span>`;
        const tagLbl = isLeader ? "Leader" : (isAiReb ? "AI Bắt đáy" : (isAiAlpha ? "AI Độc lập" : (!isW1c ? "Điểm AI" : "Wyckoff")));
        const tagCls = isLeader ? "badge-phase-E" : (isAiReb ? "badge-warn" : (!isW1c ? "badge-info" : "badge-phase-D"));
        const tagBadge = `<span class="badge ${tagCls}">${tagLbl}</span>`;
        const dIn = String(t.entry_date || "").slice(5) || t.entry_date;
        const dOut = String(t.exit_date || "").slice(5) || t.exit_date;
        return `
          <tr>
            <td><span class="paper-code-link mono" data-code="${escHtml(t.code)}">${escHtml(t.code)}</span><div style="margin-top:3px;">${tagBadge}</div></td>
            <td class="mono" style="font-size:12px;white-space:nowrap;" title="${escHtml(t.entry_date)} → ${escHtml(t.exit_date)}">${escHtml(dIn)} &rarr; ${escHtml(dOut)}<div style="color:var(--text-muted);font-size:11.5px;">${t.bars_held} phiên</div></td>
            <td class="mono" style="white-space:nowrap;">${fmtNum(t.entry_adj_price, 2)} &rarr; <strong>${fmtNum(t.exit_adj_price, 2)}</strong></td>
            <td class="mono ${cls}" style="white-space:nowrap;"><strong>${fmtSign(t.net_pnl_pct, 2)}</strong> ${resBadge}<div style="font-size:11.5px;margin-top:2px;">${fmtSignedVndMillions(t.net_pnl_vnd)}</div></td>
            <td class="col-trade-reason">${escHtml(t.exit_reason)}</td>
          </tr>
        `;
      }).join("")}
      ${moreCnt > 0 ? `<tr><td colspan="5" style="text-align:center;padding:12px;"><button type="button" class="btn btn-sm btn-expand-closed">Xem đầy đủ tất cả ${closedList.length} lệnh đã đóng (+${moreCnt} lệnh)</button></td></tr>` : ""}
    </tbody>
  `;
  closedTbl.querySelector(".btn-expand-closed")?.addEventListener("click", () => {
    state.closedExpanded[tableId] = true;
    renderBotClosedSection(closedList, sum, countId, subId, tableId, cardsId, isW1c, aiModeKey);
  });

  if (closedCards) {
    if (!isMobileViewport()) {
      closedCards.innerHTML = "";
    } else {
      closedCards.innerHTML = visibleClosed.map((t) => {
        const isLeader = String(t.entry_phase || "").includes("Leader") || String(t.entry_reason || "").includes("[LEADER");
        const cls = t.is_win ? "pos" : "neg";
        const resBadge = t.is_win ? `<span class="badge badge-pass">THẮNG</span>` : `<span class="badge badge-fail">THUA</span>`;
        return `
          <div class="m-stock-card">
            <div class="m-card-top">
              <div class="m-card-left">
                <span class="m-card-code paper-code-link" data-code="${escHtml(t.code)}">${escHtml(t.code)}</span>
                <span class="badge ${isLeader ? "badge-phase-E" : "badge-phase-D"}">${isLeader ? "Leader" : "Wyckoff"}</span>
                ${resBadge}
                <span class="mono" style="font-size:12px;color:var(--text-muted);">${t.bars_held}p</span>
              </div>
              <div class="m-card-right">
                <div class="m-card-price mono ${cls}">${fmtSign(t.net_pnl_pct, 2)}</div>
              </div>
            </div>
            <div class="m-card-meta">
              <span>Mua: ${escHtml(t.entry_date)} (${fmtNum(t.entry_adj_price, 2)})</span>
              <span>Bán: ${escHtml(t.exit_date)} (${fmtNum(t.exit_adj_price, 2)})</span>
              <span class="${cls}">Ròng: ${fmtSignedVndMillions(t.net_pnl_vnd)}</span>
            </div>
            <div class="m-card-foot">${escHtml(t.exit_reason)}</div>
          </div>
        `;
      }).join("") + (moreCnt > 0 ? `<div style="padding:12px;text-align:center;"><button type="button" class="btn btn-sm btn-expand-closed-m">Xem thêm +${moreCnt} lệnh</button></div>` : "");
      closedCards.querySelector(".btn-expand-closed-m")?.addEventListener("click", () => {
        state.closedExpanded[tableId] = true;
        renderBotClosedSection(closedList, sum, countId, subId, tableId, cardsId, isW1c, aiModeKey);
      });
    }
  }
}

function renderBotLogSection(logList, logContainerId) {
  const logEl = document.getElementById(logContainerId);
  if (!logEl) return;
  if (!logList || logList.length === 0) {
    logEl.innerHTML = `<div style="padding:18px;text-align:center;color:var(--text-muted);">Chưa ghi nhận giao dịch nào.</div>`;
    return;
  }
  const INITIAL_LOG_CAP = 15;
  const isExp = Boolean(state.logExpanded[logContainerId]);
  const visLogs = isExp ? logList : logList.slice(0, INITIAL_LOG_CAP);
  const moreCnt = logList.length - visLogs.length;

  logEl.innerHTML = visLogs.map((a) => {
    const isBuy = a.action === "BUY";
    const isIntraday = Boolean(a.intraday_locked || String(a.reason || "").includes("[Khớp Trong Phiên"));
    const isLeader = String(a.phase || "").includes("Leader") || String(a.reason || "").includes("[LEADER");
    const actBadge = isBuy
      ? `<span class="badge badge-pass">MUA ATC</span>`
      : (isIntraday
        ? `<span class="badge badge-warn">CHỐT LIVE${a.time_ict ? " " + escHtml(a.time_ict) : ""}</span>`
        : `<span class="badge badge-fail">BÁN ATC</span>`);
    const leaderBadge = isLeader ? `<span class="badge badge-phase-E">Leader</span>` : "";
    const pnlPart = a.pnl_pct !== null && a.pnl_pct !== undefined
      ? `<span class="mono ${Number(a.pnl_pct) >= 0 ? "pos" : "neg"}" style="font-weight:700;">${fmtSign(a.pnl_pct, 2)}</span>`
      : `<span class="mono" style="color:var(--text-muted);">${fmtVndMillions(a.value_vnd)}</span>`;
    return `
      <div class="paper-log-row">
        <div class="paper-log-head">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span class="mono" style="color:var(--text-secondary);font-weight:700;">${escHtml(a.date)}</span>
            ${actBadge}
            ${leaderBadge}
            <span class="paper-code-link mono" data-code="${escHtml(a.code)}">${escHtml(a.code)}</span>
            <span class="mono" style="font-size:12px;">${fmtInt(a.shares || 0)} cp @ ${fmtNum(a.price, 2)}</span>
          </div>
          ${pnlPart}
        </div>
        <div style="font-size:12px;color:var(--text-secondary);line-height:1.45;">${escHtml(a.reason)}</div>
      </div>
    `;
  }).join("") + (moreCnt > 0 ? `<div style="padding:12px;text-align:center;"><button type="button" class="btn btn-sm btn-expand-log">Xem tất cả ${logList.length} nhật ký (+${moreCnt} mục)</button></div>` : "");
  logEl.querySelector(".btn-expand-log")?.addEventListener("click", () => {
    state.logExpanded[logContainerId] = true;
    renderBotLogSection(logList, logContainerId);
  });
}

function applyPaperBotView(mode) {
  state.paperBotView = mode || "both";
  document.querySelectorAll("#paper-bot-view-chips .chip").forEach((ch) => {
    ch.classList.toggle("active", ch.dataset.botView === state.paperBotView);
  });
  const showAI = state.paperBotView === "both" || state.paperBotView === "ai";
  const showW1c = state.paperBotView === "both" || state.paperBotView === "w1c";
  const isSingle = state.paperBotView !== "both";
  ["paper-dual-open-grid", "paper-dual-closed-grid", "paper-dual-log-grid"].forEach((gid) => {
    const g = document.getElementById(gid);
    if (!g) return;
    g.classList.toggle("single-col", isSingle);
    g.querySelectorAll('[data-bot-col="ai"]').forEach((el) => { el.style.display = showAI ? "" : "none"; });
    g.querySelectorAll('[data-bot-col="w1c"]').forEach((el) => { el.style.display = showW1c ? "" : "none"; });
  });
}

function renderDualBenchmarkAndW1c(payload) {
  const benchPanel = document.getElementById("paper-benchmark-panel");
  const cand = payload && payload.candidate;
  const f5 = (payload && payload.live && payload.live.summary) || {};
  const hasCand = Boolean(cand && cand.live && cand.live.summary);
  const w = hasCand ? (cand.live.summary || {}) : null;

  if (benchPanel) benchPanel.style.display = "";
  const w1cLegend = document.getElementById("paper-legend-w1c");
  if (w1cLegend) w1cLegend.style.display = hasCand ? "" : "none";

  const pctCell = (v) => {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    return `<span class="${Number(v) >= 0 ? "pos" : "neg"}">${fmtSign(v, 2)}</span>`;
  };
  const numCell = (v, dec = 2) => (v === null || v === undefined || Number.isNaN(Number(v)) ? "--" : fmtNum(v, dec));
  const diffPctCell = (a, b, suffix = " điểm %") => {
    if (a === null || a === undefined || b === null || b === undefined) return "--";
    const d = Number(a) - Number(b);
    if (Number.isNaN(d)) return "--";
    return `<span class="${d >= 0 ? "pos" : "neg"}">${d >= 0 ? "+" : ""}${d.toFixed(2)}${suffix}</span>`;
  };
  const diffRiskCell = (a, b, suffix = " điểm %") => {
    if (a === null || a === undefined || b === null || b === undefined) return "--";
    const d = Number(a) - Number(b);
    if (Number.isNaN(d)) return "--";
    const cls = d <= 0 ? "pos" : "gold-text";
    return `<span class="${cls}" title="${d > 0 ? "Biến động cao hơn Bot AI" : "Biến động thấp hơn Bot AI"}">${d >= 0 ? "+" : ""}${d.toFixed(2)}${suffix}</span>`;
  };

  const refSum = w || f5;
  const initCap = Number(refSum.initial_capital_vnd || 1_000_000_000);
  const vniRet = Number(refSum.vnindex_return_pct ?? 0);
  const vniNav = refSum.vnindex_nav_vnd ?? Math.round(initCap * (1 + vniRet / 100));
  const vniPnl = refSum.vnindex_pnl_vnd ?? Math.round(vniNav - initCap);
  const vniDd = refSum.vnindex_max_drawdown_pct;
  const vniCalmar = refSum.vnindex_calmar_ratio;
  const vniSharpe = refSum.vnindex_sharpe_ratio;
  const vniVol = refSum.vnindex_volatility_pct;
  const f5Alpha = f5.alpha_pct !== undefined ? f5.alpha_pct : (Number(f5.total_return_pct || 0) - vniRet);
  const wAlpha = w ? (w.alpha_pct !== undefined ? w.alpha_pct : (Number(w.total_return_pct || 0) - vniRet)) : null;
  const f5Pnl = f5.total_pnl_vnd ?? (Number(f5.nav_vnd || initCap) - initCap);
  const wPnl = w ? (w.total_pnl_vnd ?? (Number(w.nav_vnd || initCap) - initCap)) : null;

  const benchSub = document.getElementById("paper-benchmark-subtitle");
  if (benchSub) {
    benchSub.textContent = "";
    benchSub.style.display = "none";
  }

  // 1. Main 5-column Statistical Comparison Table vs VN-Index
  const cmp = document.getElementById("paper-w1c-compare");
  if (cmp) {
    const ddNote = (ddVal) => {
      if (ddVal == null || vniDd == null) return pctCell(ddVal);
      const diff = Number(ddVal) - Number(vniDd);
      const tag = diff >= 0
        ? `<span class="pos" style="font-size:12px;">(nhẹ hơn VNI +${diff.toFixed(2)} điểm %)</span>`
        : `<span class="neg" style="font-size:12px;">(sâu hơn VNI ${diff.toFixed(2)} điểm %)</span>`;
      return `${pctCell(ddVal)}<br/>${tag}`;
    };
    const monthSummaryTxt = (s) => {
      if (!s || !s.total_months) return "--";
      return `<strong>${s.beat_vni_months ?? 0}/${s.total_months}</strong> tháng thắng VNI (${numCell(s.beat_vni_months_pct, 1)}%)<br/><span style="font-size:12px;color:var(--text-muted);">${s.positive_months ?? 0}/${s.total_months} tháng dương</span>`;
    };
    const dayHitTxt = (s) => {
      if (!s || !s.compare_vni_days) return "--";
      return `${s.beat_vni_days ?? 0}/${s.compare_vni_days} phiên (${numCell(s.beat_vni_days_pct, 1)}%)`;
    };
    const monthRangeTxt = (bestV, worstV) => {
      if (bestV == null || worstV == null) return "--";
      return `${pctCell(bestV)} / ${pctCell(worstV)}`;
    };
    const tradeSummaryTxt = (s, includeLeader = false) => {
      if (!s || !s.closed_count) return "Chưa có lệnh đóng";
      const leaderNote = includeLeader && Number(s.leader_closed_count) > 0
        ? ` • ${s.leader_closed_count} Leader (${fmtSignedVndMillions(s.leader_pnl_vnd)})`
        : "";
      return `<strong>${s.closed_count}</strong> lệnh (${s.win_count}T/${s.loss_count}B) • WR <strong>${numCell(s.win_rate_pct, 1)}%</strong>${leaderNote}`;
    };

    const rows = [
      [
        "Tài sản ròng cuối kỳ (NAV)",
        `<span class="${vniPnl >= 0 ? "pos" : "neg"}">${fmtVndMillions(vniNav)}</span>`,
        `<span class="${f5Pnl >= 0 ? "pos" : "neg"}"><strong>${fmtVndMillions(f5.nav_vnd)}</strong></span>`,
        w ? `<span class="${wPnl >= 0 ? "pos" : "neg"}"><strong>${fmtVndMillions(w.nav_vnd)}</strong></span>` : "--",
        w ? `<span class="${(w.nav_vnd - f5.nav_vnd) >= 0 ? "pos" : "neg"}">${fmtSignedVndMillions(Number(w.nav_vnd || 0) - Number(f5.nav_vnd || 0))}</span>` : "--",
      ],
      [
        "Lãi / Lỗ ròng lũy kế (VNĐ)",
        `<span class="${vniPnl >= 0 ? "pos" : "neg"}">${fmtSignedVndMillions(vniPnl)}</span>`,
        `<span class="${f5Pnl >= 0 ? "pos" : "neg"}">${fmtSignedVndMillions(f5Pnl)}</span>`,
        w ? `<span class="${wPnl >= 0 ? "pos" : "neg"}"><strong>${fmtSignedVndMillions(wPnl)}</strong></span>` : "--",
        w ? `<span class="${(wPnl - f5Pnl) >= 0 ? "pos" : "neg"}">${fmtSignedVndMillions(wPnl - f5Pnl)}</span>` : "--",
      ],
      [
        "Tỷ suất sinh lời lũy kế (%)",
        pctCell(vniRet),
        pctCell(f5.total_return_pct),
        w ? `<strong>${pctCell(w.total_return_pct)}</strong>` : "--",
        w ? diffPctCell(w.total_return_pct, f5.total_return_pct) : "--",
      ],
      [
        "Alpha vượt VN-Index (% &amp; giá trị)",
        `<span style="color:var(--text-muted);">0.00% (Chuẩn)</span>`,
        `${pctCell(f5Alpha)} <span style="font-size:12px;color:var(--text-muted);">(${fmtSignedVndMillions(f5Pnl - vniPnl)})</span>`,
        w ? `<strong>${pctCell(wAlpha)}</strong> <span style="font-size:12px;color:var(--text-muted);">(${fmtSignedVndMillions(wPnl - vniPnl)})</span>` : "--",
        w ? diffPctCell(wAlpha, f5Alpha) : "--",
      ],
      [
        "Sụt giảm tối đa (Max Drawdown)",
        pctCell(vniDd),
        ddNote(f5.max_drawdown_pct),
        w ? ddNote(w.max_drawdown_pct) : "--",
        w ? diffPctCell(w.max_drawdown_pct, f5.max_drawdown_pct) : "--",
      ],
      [
        "Tỷ số Sinh lời / Rủi ro (Calmar = Ret / |MaxDD|)",
        vniCalmar == null ? "--" : `<span class="${vniCalmar >= 0 ? "pos" : "neg"}">${numCell(vniCalmar)}x</span>`,
        f5.calmar_ratio == null ? "--" : `<span class="pos">${numCell(f5.calmar_ratio)}x</span>`,
        w && w.calmar_ratio != null ? `<span class="pos"><strong>${numCell(w.calmar_ratio)}x</strong></span>` : "--",
        w && w.calmar_ratio != null && f5.calmar_ratio != null ? diffPctCell(w.calmar_ratio, f5.calmar_ratio, "x") : "--",
      ],
      [
        "Sharpe Ratio &amp; Information Ratio (năm hóa 250p)",
        vniSharpe == null ? "--" : `<span class="${vniSharpe >= 0 ? "pos" : "neg"}">Sharpe ${numCell(vniSharpe)}</span>`,
        `Sharpe <strong>${numCell(f5.sharpe_ratio)}</strong> • IR ${numCell(f5.information_ratio)}`,
        w ? `Sharpe <strong>${numCell(w.sharpe_ratio)}</strong> • IR <strong>${numCell(w.information_ratio)}</strong>` : "--",
        w && w.sharpe_ratio != null && f5.sharpe_ratio != null ? diffPctCell(w.sharpe_ratio, f5.sharpe_ratio, "") : "--",
      ],
      [
        "Biến động năm hóa (Volatility) &amp; Beta vs VNI",
        `${numCell(vniVol)}% • Beta 1.00`,
        `${numCell(f5.annual_volatility_pct)}% • Beta ${numCell(f5.beta_vs_vnindex)}`,
        w ? `${numCell(w.annual_volatility_pct)}% • Beta ${numCell(w.beta_vs_vnindex)}` : "--",
        w ? `${diffRiskCell(w.annual_volatility_pct, f5.annual_volatility_pct, " đ%")} Vol` : "--",
      ],
      [
        "Số tháng thắng VN-Index / Tháng có lãi",
        `${refSum.vni_positive_months ?? 0}/${refSum.total_months ?? 0} tháng dương`,
        monthSummaryTxt(f5),
        w ? monthSummaryTxt(w) : "--",
        w ? `${(w.beat_vni_months ?? 0) - (f5.beat_vni_months ?? 0) >= 0 ? "+" : ""}${(w.beat_vni_months ?? 0) - (f5.beat_vni_months ?? 0)} tháng` : "--",
      ],
      [
        "Biên độ Tháng tốt nhất / Tháng xấu nhất",
        monthRangeTxt(refSum.vni_best_month_pct, refSum.vni_worst_month_pct),
        monthRangeTxt(f5.best_month_pct, f5.worst_month_pct),
        w ? monthRangeTxt(w.best_month_pct, w.worst_month_pct) : "--",
        w ? diffPctCell(w.best_month_pct, f5.best_month_pct) : "--",
      ],
      [
        "Tỷ lệ Phiên thắng VN-Index (Daily Hit Rate)",
        `<span style="color:var(--text-muted);">Chuẩn tham chiếu</span>`,
        dayHitTxt(f5),
        w ? `<strong>${dayHitTxt(w)}</strong>` : "--",
        w && w.beat_vni_days_pct != null && f5.beat_vni_days_pct != null ? diffPctCell(w.beat_vni_days_pct, f5.beat_vni_days_pct) : "--",
      ],
      [
        "Tỷ trọng cổ phiếu bình quân &amp; Hiện tại",
        "100.0% CP (Mua &amp; Giữ)",
        `TB ${numCell(f5.avg_exposure_pct, 1)}% CP • Nay: ${f5.open_count ?? 0} mã (Tiền ${numCell(f5.cash_pct, 1)}%)`,
        w ? `TB ${numCell(w.avg_exposure_pct, 1)}% CP • Nay: ${w.open_count ?? 0} mã (Tiền ${numCell(w.cash_pct, 1)}%)` : "--",
        w ? diffPctCell(w.avg_exposure_pct, f5.avg_exposure_pct) : "--",
      ],
      [
        "Số lệnh đã đóng &amp; Tỷ lệ thắng (Win Rate)",
        "Mua &amp; Giữ chỉ số",
        tradeSummaryTxt(f5, false),
        w ? tradeSummaryTxt(w, true) : "--",
        w && w.win_rate_pct != null && f5.win_rate_pct != null ? diffPctCell(w.win_rate_pct, f5.win_rate_pct) : "--",
      ],
      [
        "Profit Factor &amp; Lãi ròng TB / lệnh",
        "—",
        `PF <strong>${numCell(f5.profit_factor)}</strong> • TB ${pctCell(f5.avg_closed_ret_pct)}/lệnh`,
        w ? `PF <strong>${numCell(w.profit_factor)}</strong> • TB ${pctCell(w.avg_closed_ret_pct)}/lệnh` : "--",
        w && w.profit_factor != null && f5.profit_factor != null ? diffPctCell(w.profit_factor, f5.profit_factor, " PF") : "--",
      ],
    ];

    const aiVer = (f5 && f5.strategy_version) || (payload && payload.rules && payload.rules.strategy_version) || "W1C-AI-PURE";
    const w1cVer = (w && w.strategy_version) || (cand && cand.rules && cand.rules.strategy_version) || "W1C-OMEGA-V8+";

    cmp.innerHTML = `
      <thead>
        <tr>
          <th>Chỉ tiêu (${escHtml(refSum.start_date || "--")} &rarr; ${escHtml(refSum.last_processed_date || "--")})</th>
          <th>VN-Index (1 tỷ)</th>
          <th>Bot AI (${escHtml(aiVer)})</th>
          <th>Bot W1c (${escHtml(w1cVer)})</th>
          <th>W1c &minus; AI</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map((r) => `<tr><td>${r[0]}</td><td class="mono">${r[1]}</td><td class="mono">${r[2]}</td><td class="mono">${r[3]}</td><td class="mono">${r[4]}</td></tr>`).join("")}
      </tbody>
    `;
  }

  // 2. 3-Regime Grouped Column Chart vs VN-Index
  const regChartEl = document.getElementById("paper-regime-vs-vni");
  if (regChartEl) {
    const f5Regs = f5.regime_vs_vnindex || [];
    const wRegsMap = {};
    ((w && w.regime_vs_vnindex) || []).forEach((x) => { wRegsMap[x.regime] = x; });
    const regLabels = {
      UPTREND: `<span class="badge badge-pass" style="font-size:12px;padding:2px 6px;">UPTREND</span>`,
      SIDEWAYS: `<span class="badge badge-warn" style="font-size:12px;padding:2px 6px;">SIDEWAYS</span>`,
      DOWNTREND: `<span class="badge badge-fail" style="font-size:12px;padding:2px 6px;">DOWNTREND</span>`,
      TOTAL: `<span class="badge badge-info" style="font-size:12px;padding:2px 6px;">TOÀN KỲ</span>`,
    };

    if (f5Regs.length === 0) {
      regChartEl.innerHTML = `<div style="margin:auto;color:var(--text-muted);font-size:12.5px;">Chưa đủ dữ liệu phân rã theo chế độ thị trường.</div>`;
    } else {
      const totalSessions = refSum.sessions_count || (refSum.nav_curve || []).length;
      const groups = f5Regs.map((fr) => {
        const wr = wRegsMap[fr.regime] || null;
        return {
          key: fr.regime,
          isTotal: false,
          badgeHtml: regLabels[fr.regime] || escHtml(fr.regime),
          sessionsTxt: `${fr.sessions}p (${numCell(fr.sessions_pct, 0)}%)`,
          vni: Number(fr.vni_return_pct || 0),
          ai: Number(fr.bot_return_pct || 0),
          aiAlpha: Number(fr.alpha_pct || 0),
          w1c: wr ? Number(wr.bot_return_pct || 0) : null,
          w1cAlpha: wr ? Number(wr.alpha_pct || 0) : null,
          expAi: fr.avg_exposure_pct,
          expW1c: wr ? wr.avg_exposure_pct : null,
        };
      });
      groups.push({
        key: "TOTAL",
        isTotal: true,
        badgeHtml: regLabels.TOTAL,
        sessionsTxt: `${totalSessions}p`,
        vni: Number(vniRet || 0),
        ai: Number(f5.total_return_pct || 0),
        aiAlpha: Number(f5Alpha || 0),
        w1c: w ? Number(w.total_return_pct || 0) : null,
        w1cAlpha: w ? Number(wAlpha || 0) : null,
        expAi: f5.avg_exposure_pct,
        expW1c: w ? w.avg_exposure_pct : null,
      });

      const allVals = [];
      groups.forEach((g) => {
        allVals.push(g.vni, g.ai);
        if (g.w1c !== null) allVals.push(g.w1c);
      });
      const maxPos = Math.max(5, ...allVals.filter((v) => v > 0));
      const maxNeg = Math.max(5, ...allVals.filter((v) => v < 0).map((v) => Math.abs(v)));
      const topMax = Math.max(10, Math.ceil((maxPos * 1.32) / 5) * 5);
      const botMax = Math.max(10, Math.ceil((maxNeg * 1.35) / 5) * 5);
      const totalSpan = topMax + botMax;
      const zeroTopPct = (topMax / totalSpan) * 100;
      const tickStep = totalSpan <= 30 ? 5 : 10;

      const ticks = [];
      for (let t = Math.floor(topMax / tickStep) * tickStep; t >= -Math.floor(botMax / tickStep) * tickStep; t -= tickStep) {
        const topPct = ((topMax - t) / totalSpan) * 100;
        if (topPct < 3 || topPct > 97) continue;
        ticks.push({ val: t, topPct });
      }
      if (!ticks.some((x) => x.val === 0)) {
        ticks.push({ val: 0, topPct: zeroTopPct });
      }

      const fmtShortPct = (v) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;
      const renderBarSlot = (val, cls, labelName, colorHex, extraTip = "") => {
        if (val === null || val === undefined || Number.isNaN(val)) return "";
        const hPct = Math.max(0.8, (Math.abs(val) / totalSpan) * 100);
        const isPos = val >= 0;
        const posStyle = isPos
          ? `bottom:${(100 - zeroTopPct).toFixed(2)}%;height:${hPct.toFixed(2)}%;`
          : `top:${zeroTopPct.toFixed(2)}%;height:${hPct.toFixed(2)}%;`;
        const lblStyle = isPos
          ? `bottom:calc(${(100 - zeroTopPct + hPct).toFixed(2)}% + 3px);color:${colorHex};`
          : `top:calc(${(zeroTopPct + hPct).toFixed(2)}% + 3px);color:${colorHex};`;
        const tip = `${labelName}: ${fmtSign(val, 2)}${extraTip ? " • " + extraTip : ""}`;
        return `
          <div class="regime-bar-slot" title="${escHtml(tip)}">
            <div class="regime-bar ${cls} ${isPos ? "is-pos" : "is-neg"}" style="${posStyle}"></div>
            <span class="regime-bar-val" style="${lblStyle}">${fmtShortPct(val)}</span>
          </div>
        `;
      };

      regChartEl.innerHTML = `
        <div class="regime-plot-box">
          ${ticks.map((tk) => `
            <div class="regime-grid-line ${tk.val === 0 ? "is-zero" : ""}" style="top:${tk.topPct.toFixed(2)}%;">
              <span class="regime-grid-lbl">${tk.val > 0 ? `+${tk.val}%` : `${tk.val}%`}</span>
            </div>
          `).join("")}
          <div class="regime-groups-row">
            ${groups.map((g) => `
              <div class="regime-col-group ${g.isTotal ? "is-total" : ""}">
                <div class="regime-bars-track">
                  ${renderBarSlot(g.vni, "bar-vni", `${g.key} • VN-Index`, "var(--amber)")}
                  ${renderBarSlot(g.ai, "bar-ai", `${g.key} • Bot AI`, "var(--accent)", `Alpha ${fmtSign(g.aiAlpha, 2)}`)}
                  ${g.w1c !== null ? renderBarSlot(g.w1c, "bar-w1c", `${g.key} • Bot W1c`, "var(--emerald)", `Alpha ${fmtSign(g.w1cAlpha, 2)}`) : ""}
                </div>
              </div>
            `).join("")}
          </div>
        </div>
        <div class="regime-meta-grid">
          ${groups.map((g) => `
            <div class="regime-meta-cell">
              <div class="regime-meta-top">
                ${g.badgeHtml}
                <span class="mono" style="font-size:12px;color:var(--text-muted);">${g.sessionsTxt}</span>
              </div>
              <div class="regime-meta-line" title="Alpha so với VN-Index">α AI <span class="${g.aiAlpha >= 0 ? "pos" : "neg"}">${fmtShortPct(g.aiAlpha)}</span>${g.w1cAlpha !== null ? ` • W1c <span class="${g.w1cAlpha >= 0 ? "pos" : "neg"}">${fmtShortPct(g.w1cAlpha)}</span>` : ""}</div>
              <div class="regime-meta-line" title="Tỷ trọng cổ phiếu trung bình">CP TB: ${numCell(g.expAi, 0)}%${g.expW1c !== null ? ` / ${numCell(g.expW1c, 0)}%` : ""}</div>
            </div>
          `).join("")}
        </div>
      `;
    }
  }

  // 3. Monthly Breakdown Table vs VN-Index
  const monTbl = document.getElementById("paper-monthly-vs-vni");
  if (monTbl) {
    const f5Mons = f5.monthly_vs_vnindex || [];
    const wMonsMap = {};
    ((w && w.monthly_vs_vnindex) || []).forEach((x) => { wMonsMap[x.month] = x; });
    monTbl.innerHTML = f5Mons.length === 0
      ? `<tbody><tr><td style="padding:14px;text-align:center;color:var(--text-muted);">Chưa có thống kê theo tháng.</td></tr></tbody>`
      : `
        <thead>
          <tr>
            <th>Tháng</th>
            <th>VN-Index</th>
            <th>Bot AI</th>
            <th>Alpha AI</th>
            <th>Bot W1c</th>
            <th>Alpha W1c</th>
            <th>Dẫn đầu</th>
          </tr>
        </thead>
        <tbody>
          ${f5Mons.map((fm) => {
            const wm = wMonsMap[fm.month] || null;
            const vR = Number(fm.vni_return_pct || 0);
            const fR = Number(fm.bot_return_pct || 0);
            const wR = wm ? Number(wm.bot_return_pct || 0) : -Infinity;
            let leaderBadge = `<span class="badge badge-warn">VN-Index</span>`;
            if (wm && wR >= fR && wR > vR) {
              leaderBadge = `<span class="badge badge-pass">Bot W1c</span>`;
            } else if (fR >= wR && fR > vR) {
              leaderBadge = `<span class="badge badge-info">Bot AI</span>`;
            }
            return `<tr>
              <td class="mono"><strong>${escHtml(fm.month)}</strong> <span style="font-size:12px;color:var(--text-muted);">(${fm.sessions}p)</span></td>
              <td class="mono">${pctCell(fm.vni_return_pct)}</td>
              <td class="mono">${pctCell(fm.bot_return_pct)}</td>
              <td class="mono">${pctCell(fm.alpha_pct)}</td>
              <td class="mono">${wm ? `<strong>${pctCell(wm.bot_return_pct)}</strong>` : "--"}</td>
              <td class="mono">${wm ? pctCell(wm.alpha_pct) : "--"}</td>
              <td>${leaderBadge}</td>
            </tr>`;
          }).join("")}
          <tr style="border-top:1px solid var(--border-strong);background:rgba(16,185,129,0.06);">
            <td><strong>Lũy kế (${f5.total_months ?? f5Mons.length}T)</strong></td>
            <td class="mono"><strong>${pctCell(vniRet)}</strong></td>
            <td class="mono"><strong>${pctCell(f5.total_return_pct)}</strong></td>
            <td class="mono"><strong>${pctCell(f5Alpha)}</strong><br/><span style="font-size:12px;color:var(--text-muted);">Thắng ${f5.beat_vni_months ?? 0}/${f5.total_months ?? f5Mons.length}T</span></td>
            <td class="mono">${w ? `<strong>${pctCell(w.total_return_pct)}</strong>` : "--"}</td>
            <td class="mono">${w ? `<strong>${pctCell(wAlpha)}</strong><br/><span style="font-size:12px;color:var(--text-muted);">Thắng ${w.beat_vni_months ?? 0}/${w.total_months ?? f5Mons.length}T</span>` : "--"}</td>
            <td>${w && Number(w.total_return_pct) >= Number(f5.total_return_pct) ? `<span class="badge badge-pass">Bot W1c</span>` : `<span class="badge badge-info">Bot AI</span>`}</td>
          </tr>
        </tbody>
      `;
  }

  // 4. Render Synchronized Bot W1c Open Positions, Closed Trades & Daily Action Log
  if (hasCand) {
    renderBotOpenSection(
      cand.live.open_positions || [],
      "paper-w1c-open-count",
      "paper-w1c-open",
      "paper-w1c-open-cards",
      "Bot W1c",
    );
    renderBotClosedSection(
      cand.live.closed_trades || [],
      w,
      "paper-w1c-closed-count",
      "paper-w1c-closed-sub",
      "paper-w1c-closed",
      "paper-w1c-closed-cards",
      true,
    );
    renderBotLogSection(cand.live.action_log || [], "paper-w1c-log");
  }
}

function openStockFromPaper(code) {
  if (!code) return;
  applyTabLayout(isMobileViewport() ? "chart-full" : "screener");
  selectStock(code, { openChartOnMobile: true });
}

function initPaperControls() {
  if (state.paperWired) return;
  state.paperWired = true;
  state.paperRulesExpanded = false;
  state.paperBotView = "both";

  if (window.WQ_STATIC_MODE) {
    const dlAct = document.getElementById("btn-dl-ai-actions");
    const dlTrd = document.getElementById("btn-dl-ai-trades");
    const dlW1cAct = document.getElementById("btn-dl-w1c-actions");
    const dlW1cTrd = document.getElementById("btn-dl-w1c-trades");
    if (dlAct) dlAct.href = withCacheBust("./data/ai_actions.csv");
    if (dlTrd) dlTrd.href = withCacheBust("./data/ai_trades.csv");
    if (dlW1cAct) dlW1cAct.href = withCacheBust("./data/w1c_actions.csv");
    if (dlW1cTrd) dlW1cTrd.href = withCacheBust("./data/w1c_trades.csv");
  }

  // Paper CSV Export Dropdown
  const csvBtn = document.getElementById("btn-paper-csv-toggle");
  const csvMenu = document.getElementById("paper-csv-menu");
  if (csvBtn && csvMenu) {
    const closeCsvMenu = (restoreFocus = false) => {
      if (!csvMenu.classList.contains("open")) return;
      csvMenu.classList.remove("open");
      csvBtn.setAttribute("aria-expanded", "false");
      if (restoreFocus) csvBtn.focus();
    };
    csvBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const openNow = csvMenu.classList.toggle("open");
      csvBtn.setAttribute("aria-expanded", String(openNow));
    });
    csvMenu.addEventListener("click", (ev) => {
      if (ev.target.closest("a")) {
        setTimeout(() => closeCsvMenu(false), 60);
      }
    });
    document.addEventListener("click", (ev) => {
      if (!ev.target.closest("#paper-csv-dropdown")) {
        closeCsvMenu(false);
      }
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        closeCsvMenu(true);
      }
    });
  }

  // Toggle Collapsible Dual-Bot Rules Panel (hidden by default)
  const rulesHeader = document.getElementById("paper-rules-toggle-header");
  const rulesBody = document.getElementById("paper-rules-body");
  const rulesBtn = document.getElementById("btn-toggle-paper-rules");
  if (rulesHeader && rulesBody && rulesBtn) {
    const togglePaperRules = () => {
      state.paperRulesExpanded = !state.paperRulesExpanded;
      rulesBody.style.display = state.paperRulesExpanded ? "block" : "none";
      rulesBtn.setAttribute("aria-expanded", String(state.paperRulesExpanded));
      rulesBtn.textContent = state.paperRulesExpanded ? "Ẩn quy tắc" : "Xem quy tắc";
    };
    rulesHeader.addEventListener("click", togglePaperRules);
  }

  // Dual-Bot Portfolio View Switcher (Both | F5 only | W1c only)
  document.querySelectorAll("#paper-bot-view-chips .chip").forEach((ch) => {
    ch.addEventListener("click", () => {
      applyPaperBotView(ch.dataset.botView || "both");
    });
  });

  // Delegate click on clickable stock tickers in Tab 5
  const paperPane = document.getElementById("tab-paper");
  if (paperPane) {
    paperPane.addEventListener("click", (ev) => {
      const link = ev.target.closest(".paper-code-link");
      if (link && link.dataset.code) {
        openStockFromPaper(link.dataset.code);
      }
    });
  }
}

async function loadPaperTradingData() {
  initPaperControls();
  if (state.paper) {
    renderPaperTrading(state.paper);
    return;
  }
  const url = window.WQ_STATIC_MODE ? withCacheBust("./data/paper_trading.json") : "/api/paper-trading";
  try {
    const resp = await fetch(url, { cache: "no-store" });
    if (!resp.ok) {
      showToast("Chưa tải được dữ liệu Bot Giao dịch Mô phỏng.");
      return;
    }
    state.paper = await resp.json();
    renderPaperTrading(state.paper);
  } catch (err) {
    showToast(`Lỗi tải dữ liệu Paper Trading: ${err}`);
  }
}

function renderPaperTrading(payload) {
  if (!payload) return;
  const activeData = payload.live || {};
  const sum = activeData.summary || {};
  const openList = activeData.open_positions || [];
  const closedList = activeData.closed_trades || [];
  const logList = activeData.action_log || [];
  const rules = payload.rules || {};
  const cand = payload.candidate || null;
  const hasCand = Boolean(cand && cand.live && cand.live.summary);
  const w1cSum = hasCand ? cand.live.summary : null;
  const w1cRules = (cand && cand.rules) || {};

  const aiVerTag = rules.strategy_version || "W1C-AI-PURE";
  const bannerBadge = document.getElementById("paper-ai-banner-badge");
  if (bannerBadge) {
    bannerBadge.textContent = `Bot AI · ${aiVerTag} · Leader-VCP`;
  }
  const legendAi = document.getElementById("paper-legend-ai-txt");
  if (legendAi) {
    legendAi.textContent = `Bot AI (${aiVerTag} · Điểm AI Độc lập)`;
  }

  // Update top banner subtitle context for both bots
  if (payload.intraday_exit) {
    updateHybridExitBadge(payload.intraday_exit);
  }
  const subEl = document.getElementById("paper-mode-subtitle");
  if (subEl) {
    let provTag = " · Đã chốt EOD 15:30";
    if (activeData.provisional_session === "ATC_1430" && activeData.provisional_date) {
      provTag = " · Đã khớp ATC 14:30";
    } else if (activeData.provisional_session === "INTRADAY_LIVE" && activeData.provisional_date) {
      provTag = " · Đã khớp Chốt Trong Phiên (khóa giá Live)";
    } else if (activeData.provisional_session === "INTRADAY_WAIT_ATC" && activeData.provisional_date) {
      provTag = " · Đang canh Bán Lai Live (Mua mới 14:30 ATC)";
    }
    subEl.textContent = `${sum.start_date || "--"} → ${sum.last_processed_date || "--"} · Vốn gốc 1.00 tỷ/bot · Mở bán 13:00 chiều T+2${provTag}`;
  }

  // 1. Render Symmetric Dual-Bot Top KPI Hero Cards (Bot AI & Bot W1c)
  const kpiGrid = document.getElementById("paper-kpi-grid");
  if (kpiGrid) {
    kpiGrid.classList.toggle("single-col", !hasCand);
    const aiCardHtml = buildBotHeroCardHtml({
      botClass: "bot-ai",
      badgeClass: "badge-info",
      botTitle: "Bot AI",
      versionTag: rules.strategy_version || "W1C-AI5",
      descText: "",
      sum,
      openList,
      isW1c: false,
    });
    const w1cCardHtml = hasCand
      ? buildBotHeroCardHtml({
          botClass: "bot-w1c",
          badgeClass: "badge-pass",
          botTitle: "Bot W1c",
          versionTag: w1cRules.strategy_version || "W1C-OMEGA-V8+",
          descText: "",
          sum: w1cSum,
          openList: cand.live.open_positions || [],
          isW1c: true,
        })
      : "";
    kpiGrid.innerHTML = aiCardHtml + w1cCardHtml;
  }

  // 2. Render Collapsible Dual-Bot Rules Panel (Bot AI | Bot W1c)
  const liveGuardsEl = document.getElementById("paper-rules-live-guards");
  if (liveGuardsEl) {
    const p3Badge = rules.market_part3_warning_today
      ? `<span class="badge badge-fail">Phân phối TT: ${rules.market_part3_dist_days ?? 0}/20p (Co ${rules.part3_market_max_positions ?? 2} slot)</span>`
      : `<span class="badge badge-pass">Phân phối TT: An toàn (${rules.market_part3_dist_days ?? 0}/20p)</span>`;
    const m9Badge = rules.macro_m9_active_today
      ? `<span class="badge badge-warn">Vĩ mô M9: Kích hoạt (Co ${rules.macro_m9_max_positions ?? 1} slot)</span>`
      : `<span class="badge badge-info">Vĩ mô M9: Bình thường</span>`;
    liveGuardsEl.innerHTML = `${p3Badge}${m9Badge}`;
  }

  const rulesEl = document.getElementById("paper-rules-box");
  if (rulesEl) {
    const p3MktTxt = rules.market_part3_warning_today
      ? `<span class="neg">ĐANG CẢNH BÁO (${rules.market_part3_dist_days ?? 0}/20p ≥ 6 → co ${rules.part3_market_max_positions ?? 2} slot)</span>`
      : `<span class="pos">An toàn (${rules.market_part3_dist_days ?? 0}/20p &lt; 6)</span>`;
    const m9Txt = rules.macro_m9_active_today
      ? `<span class="neg">ĐANG KÍCH HOẠT (co ${rules.macro_m9_max_positions ?? 1} slot)</span>`
      : `<span class="pos">Bình thường</span>`;

    const maxUpSlots = w1cRules.max_positions_normal ?? rules.max_positions_normal ?? 4;
    const maxSwSlots = w1cRules.max_positions_sideways ?? rules.max_positions_sideways ?? 2;
    const minScoreBuy = rules.min_score_normal ?? 66;
    const minScoreP2 = rules.part2_min_score ?? 72;
    const minVsaP2 = w1cRules.stage2_min_pullback_vsa_25 ?? rules.stage2_min_pullback_vsa_25 ?? 14;
    const maxSec = w1cRules.max_per_sector ?? 2;
    const minNavOrd = w1cRules.min_order_nav_pct ?? 3.5;
    const effAdtv = w1cRules.effective_adtv_pct ?? 10;
    const adtvMin = w1cRules.adtv_participation_min_pct ?? 10;
    const adtvMax = w1cRules.adtv_participation_max_pct ?? 22;
    const slMax = rules.max_stop_loss_pct ?? 7.5;
    const tpUp = rules.min_target_pct_uptrend ?? 10;
    const tsBars = rules.time_stop_bars ?? 25;
    const tPlusBars = rules.t_plus_min_hold_bars ?? 3;
    const ldrTop = w1cRules.leader_top_liquidity ?? 20;
    const ldrVal = w1cRules.leader_min_val20_bn ?? 20;
    const ldrRank = w1cRules.leader_min_rank_120d ?? 85;
    const ldrExt = w1cRules.leader_max_ext_ma20_pct ?? 22;
    const ldrHold = w1cRules.leader_min_hold_score ?? 46;
    const ldrD3 = w1cRules.leader_max_d3_risk ?? 60;
    const ldrSl = w1cRules.leader_stop_loss_pct ?? 10;
    const ldrTrail = w1cRules.leader_trailing_pct ?? 15;
    const ldrMa50Days = w1cRules.leader_exit_below_ma50_days ?? 2;
    const gd4Vol = w1cRules.gd4_min_vol_ratio ?? rules.gd4_min_vol_ratio ?? 1.15;

    const aiRulePaneHtml = `
      <div class="flat-rule-pane">
        <h3>
          <span><span class="bot-dot dot-ai"></span> Bot AI (${escHtml(aiVerTag)})</span>
          <span class="badge badge-info">AI-OMEGA-V8.5 &middot; Điểm AI Độc lập &amp; Leader-VCP</span>
        </h3>
        <ul>
          <li><strong>Chuyên môn hóa Điểm Mua AI &amp; Giữ Lệnh Cấu Trúc:</strong> Mở mua bằng Điểm AI Độc lập (&ge;${minScoreBuy}đ, học từ 85 biến nhân quả, 0% biến Wyckoff + đường cao tốc AI-VCP &ge;81đ), nhưng giữ lệnh bằng Điểm Cấu Trúc Không Cắt Trần &amp; GĐ2 Markup Governance (triệt tiêu lỗi rụng hàng non).</li>
          <li><strong>Quản trị 4 Slot Tĩnh &amp; Smooth Conviction:</strong> Tối đa ${maxUpSlots} slot tĩnh (Sideways ${maxSwSlots} slot, Cảnh báo McClellan &lt;-2.0 &amp; ICB2 &lt;54.5% co về 2 slot), đi vốn dốc tuyến tính Smooth Conviction (18%–35% NAV).</li>
          <li><strong>Super-Leader VCP &amp; Bắt đáy GĐ4 AI-Rebound:</strong> 1 suất Leader Top 20 (RS120 &ge;84 kết hợp độ nén VCP ATR10/ATR40, cách MA20 &le;17.5%, Trail -16%) + Bắt đáy GĐ4 AI-Rebound &ge;55, chặn bão sàn CF5D &ge;-12 &amp; bẫy lỗ BCTC (TP +8.2% / SL -7.2%).</li>
          <li><strong>Bán Lai 2 Tầng (Live + ATC) &amp; Mở khóa Chiều T+2:</strong> Mở quyền bán ngay từ 13:00 chiều T+2; khớp ngay trong phiên theo giá SSI Live khi chạm Chốt lời 50% (+${tpUp}% / Giá Trần), Thoát kẹt sàn hoặc Cắt lỗ khẩn cấp (-9.5% / sát Sàn &le;1.2%); Cắt lỗ cấu trúc (-${slMax}%), Trailing &amp; Phân phối GĐ3 (Risk &ge;70) chờ sau 14:20/ATC để tránh rũ giả.</li>
          <li><strong>Hàng rào hôm nay:</strong> Phân phối TT ${p3MktTxt} &middot; Vĩ mô M9 ${m9Txt}.</li>
        </ul>
      </div>`;

    rulesEl.innerHTML = `
      ${aiRulePaneHtml}
      <div class="flat-rule-pane">
        <h3>
          <span><span class="bot-dot dot-w1c"></span> Bot W1c (${escHtml(w1cRules.strategy_version || "W1C-OMEGA-V8+")})</span>
          <span class="badge badge-pass">Quán quân Toàn cục V8+ &middot; VSA-VCP &amp; TP70</span>
        </h3>
        <ul>
          <li><strong>Chấm điểm Hấp thụ Nền VSA Tightness (&ge;${w1cRules.min_score_normal ?? 67}đ):</strong> Tăng trọng số Cấu trúc Nền (1.30x), Hấp thụ Cung (1.25x) &amp; VPA (1.15x) kết hợp Overlay BCTC &amp; phủ quyết bẫy thua lỗ.</li>
          <li><strong>4 Slot Tĩnh &amp; Phòng vệ Đỉnh Phái sinh VN30F1M:</strong> Tối đa ${maxUpSlots} slot tĩnh (đi vốn bất đối xứng R4), tự động co về 2 slot + cộng +4.0đ khi McClellan &lt;-2.5 &amp; ICB2 &lt;50% hoặc Phái sinh Basis/Hedging Stress.</li>
          <li><strong>Super-Leader VCP &amp; Bắt đáy GĐ4 AI-Rebound:</strong> 1 suất Leader Top ${ldrTop} thanh khoản (RS120 &ge;${ldrRank} + độ nén VCP, cách MA20 &le;${ldrExt}%, Trail -${ldrTrail}%) + Bắt đáy GĐ4 bằng AI-Rebound (WR 83.3%, TP +8.0% / SL -6.8%, chặn bão sàn CF5D &ge;-15).</li>
          <li><strong>Bán Lai 2 Tầng (Live + ATC) &amp; Đồng bộ Tab Cá nhân:</strong> Mở khóa bán từ 13:00 chiều T+2; Chốt lời ${w1cRules.partial_tp_pct ?? 70}% (+${w1cRules.min_target_pct_uptrend ?? 11.5}% / Giá Trần) &amp; Cắt lỗ khẩn cấp (-9.5% / sát giá Sàn) khớp ngay trong phiên theo giá SSI Live; SL cấu trúc, Trailing Leader -${ldrTrail}% &amp; GĐ3 Risk &ge;${w1cRules.stage3_exit_min_risk ?? 70} chờ sau 14:20/ATC.</li>
          <li><strong>Hàng rào hôm nay:</strong> Phân phối TT ${p3MktTxt} &middot; Vĩ mô M9 ${m9Txt}.</li>
        </ul>
      </div>
    `;
  }

  // 3. Render Full-Width 3-Way Equity Curve Chart (Bot AI vs Bot W1c vs VN-Index)
  const chartEl = document.getElementById("paper-equity-chart");
  const fbEl = document.getElementById("paper-equity-fallback");
  const metaEl = document.getElementById("paper-chart-meta");
  const navPts = sum.nav_curve || [];
  const w1cPts = (w1cSum && w1cSum.nav_curve) || [];
  const vniPts = sum.vni_curve || [];

  if (metaEl) {
    metaEl.textContent = "";
    metaEl.style.display = "none";
  }

  if (!state.charts.paper && chartEl) {
    state.charts.paper = LightweightCharts.createChart(chartEl, {
      layout: { background: { type: "solid", color: getChartThemeTokens().bg }, textColor: getChartThemeTokens().text, fontSize: 12, attributionLogo: false },
      localization: { locale: "vi-VN", dateFormat: "yyyy-MM-dd" },
      grid: { vertLines: { color: getChartThemeTokens().grid }, horzLines: { color: getChartThemeTokens().grid } },
      handleScroll: { vertTouchDrag: false },
      rightPriceScale: { borderColor: getChartThemeTokens().border },
      timeScale: { borderColor: getChartThemeTokens().border, fixLeftEdge: true },
    });
    state.charts.paperSeries = [
      state.charts.paper.addLineSeries({ color: getChartThemeTokens().paperAi, lineWidth: 2.2, priceLineVisible: false }),
      state.charts.paper.addLineSeries({ color: getChartThemeTokens().paperW1c, lineWidth: 2.2, priceLineVisible: false }),
      state.charts.paper.addLineSeries({ color: getChartThemeTokens().paperVni, lineWidth: 1.6, lineStyle: 2, priceLineVisible: false }),
    ];
    new ResizeObserver(() => {
      if (state.charts.paper && chartEl.clientWidth > 0) {
        state.charts.paper.applyOptions({ width: chartEl.clientWidth, height: chartEl.clientHeight });
      }
    }).observe(chartEl);
  }

  if (state.charts.paper && state.charts.paperSeries.length === 3) {
    state.charts.paperSeries[0].setData(navPts);
    state.charts.paperSeries[1].setData(w1cPts);
    state.charts.paperSeries[2].setData(vniPts);
    if (chartEl.clientWidth > 0) {
      state.charts.paper.applyOptions({ width: chartEl.clientWidth, height: chartEl.clientHeight });
    }
    state.charts.paper.timeScale().fitContent();
  }

  if (fbEl) {
    if (navPts.length <= 1) {
      fbEl.style.display = "block";
      fbEl.innerHTML =
        `Sổ <strong>Thực chiến Live</strong> vừa khởi tạo ở phiên đóng cửa <strong>${escHtml(sum.start_date || "--")}</strong>. Từ các phiên giao dịch tiếp theo (14:30 ATC giao dịch &amp; 15:30 EOD cập nhật số liệu), đường cong 2 Bot sẽ tự vẽ nối tiếp.`;
    } else {
      fbEl.style.display = "none";
      fbEl.innerHTML = "";
    }
  }

  // 4. Render Synchronized Bot AI Open Positions, Closed Trades & Daily Action Log
  renderBotOpenSection(openList, "paper-open-count", "paper-open-table", "paper-open-cards", "Bot AI");
  renderBotClosedSection(closedList, sum, "paper-closed-count", "paper-ai-closed-sub", "paper-closed-table", "paper-closed-cards", false, "pure_score");
  renderBotLogSection(logList, "paper-action-log");

  // 5. Render Dual-Bot Benchmark Tables vs VN-Index & Bot W1c Portfolio Sections
  renderDualBenchmarkAndW1c(payload);
  applyPaperBotView(state.paperBotView || "both");
}

document.addEventListener("DOMContentLoaded", initPaperControls);

/* ============================================================
   TAB 6 — BOT W1c PERSONAL TRADING DESK (100% PARITY WITH TAB 5 W1C-3)
   ============================================================ */

const w1cState = { wired: false, rulesExpanded: false, dirty: false, data: null, loadingPromise: null };

function w1cStorageKey() { return "w1c_portfolio_v1"; }

function w1cSetDirty(flag) {
  w1cState.dirty = Boolean(flag);
  const badge = document.getElementById("w1c-dirty-badge");
  if (badge) badge.style.display = w1cState.dirty ? "inline-flex" : "none";
}

function w1cReadRows() {
  const tbody = document.getElementById("w1c-input-tbody");
  if (!tbody) return [];
  const rows = [];
  tbody.querySelectorAll("tr").forEach((tr) => {
    const code = (tr.querySelector(".w1c-code")?.value || "").trim().toUpperCase();
    const shares = parseInt(tr.querySelector(".w1c-shares")?.value || "0", 10) || 0;
    const buy = parseFloat(tr.querySelector(".w1c-buy")?.value || "0") || 0;
    const entryDate = (tr.querySelector(".w1c-date")?.value || "").trim();
    const tplus = tr.querySelector(".w1c-tplus")?.value || (entryDate ? "auto" : "settled");
    const type = tr.querySelector(".w1c-type")?.value || "auto";
    const partTp = Boolean(tr.querySelector(".w1c-parttp")?.checked);
    const id = tr.dataset.posId || "";
    if (code) {
      rows.push({
        id,
        code,
        shares,
        buy_price: buy,
        entry_date: entryDate,
        t_plus_mode: tplus,
        position_type: type,
        partial_tp_taken: partTp,
      });
    }
  });
  return rows;
}

function w1cPersistLocal() {
  try { localStorage.setItem(w1cStorageKey(), JSON.stringify(w1cReadRows())); } catch (_) {}
}

function w1cRefreshRowCount() {
  const el = document.getElementById("w1c-row-count");
  if (el) el.textContent = String(w1cReadRows().length);
}

function w1cAddRow(data, markDirty = true) {
  const tbody = document.getElementById("w1c-input-tbody");
  if (!tbody) return;
  const d = data || { id: "", code: "", shares: "", buy_price: "", entry_date: "", t_plus_mode: "settled", position_type: "auto", partial_tp_taken: false };
  const buyVal = d.buy_price ?? d.entry_raw_price ?? "";
  const tpMode = d.t_plus_mode || (d.entry_date ? "auto" : "settled");
  const posType = d.position_type || d.entry_type || "auto";
  const tr = document.createElement("tr");
  tr.dataset.posId = d.id || "";
  tr.innerHTML = `
    <td><input class="w1c-code" type="text" aria-label="Mã cổ phiếu" value="${escHtml(d.code || "")}" placeholder="HPG" autocomplete="off" list="hose-tickers-datalist" /></td>
    <td><input class="w1c-shares" lang="en" type="number" min="0" step="100" aria-label="Số lượng cổ phiếu" value="${d.shares ?? ""}" placeholder="1000" /></td>
    <td><input class="w1c-buy" type="text" inputmode="decimal" aria-label="Giá vốn nghìn đồng" value="${buyVal}" placeholder="26.40" /></td>
    <td><input class="w1c-date" type="date" aria-label="Ngày mua" value="${escHtml(d.entry_date || "")}" title="Để trống nếu là hàng cũ đã đủ T+2.5" /></td>
    <td>
      <select class="w1c-tplus" aria-label="Trạng thái T+2.5" title="Theo dõi T+2.5 theo ngày mua hoặc đánh dấu Đủ T+">
        <option value="settled"${tpMode === "settled" ? " selected" : ""}>Đủ T+</option>
        <option value="auto"${tpMode === "auto" ? " selected" : ""}>Theo ngày</option>
      </select>
    </td>
    <td>
      <select class="w1c-type" aria-label="Nhóm chiến lược">
        <option value="auto"${posType === "auto" ? " selected" : ""}>Tự động</option>
        <option value="f5"${posType === "f5" ? " selected" : ""}>Wyckoff GĐ1/2</option>
        <option value="leader"${posType === "leader" ? " selected" : ""}>Super-Leader</option>
        <option value="gd4c"${posType === "gd4c" ? " selected" : ""}>Bắt đáy GĐ4</option>
      </select>
    </td>
    <td style="text-align:center;"><label class="w1c-chk-hit" title="Đánh dấu nếu đã chốt lời một phần vị thế (TP70)"><input class="w1c-parttp" type="checkbox" aria-label="Đã chốt lời một phần"${d.partial_tp_taken ? " checked" : ""} /></label></td>
    <td style="text-align:center;"><button class="btn w1c-del-row" type="button" aria-label="Xóa dòng cổ phiếu" title="Xóa dòng">×</button></td>`;
  tbody.appendChild(tr);

  const dateInp = tr.querySelector(".w1c-date");
  const tpSel = tr.querySelector(".w1c-tplus");
  if (dateInp && tpSel) {
    dateInp.addEventListener("change", () => {
      if (dateInp.value) tpSel.value = "auto";
    });
  }
  tr.querySelectorAll("input, select").forEach((el) => {
    el.addEventListener("input", () => { w1cSetDirty(true); w1cPersistLocal(); w1cRefreshRowCount(); });
    el.addEventListener("change", () => { w1cSetDirty(true); w1cPersistLocal(); w1cRefreshRowCount(); });
  });
  tr.querySelector(".w1c-del-row").addEventListener("click", () => {
    tr.remove(); w1cSetDirty(true); w1cPersistLocal(); w1cRefreshRowCount();
  });
  if (markDirty) w1cSetDirty(true);
  w1cRefreshRowCount();
}

function w1cRenderInput(positionsList) {
  const tbody = document.getElementById("w1c-input-tbody");
  if (!tbody) return;
  tbody.innerHTML = "";
  let rows = Array.isArray(positionsList) ? positionsList : null;
  if (rows === null) {
    try {
      const raw = localStorage.getItem(w1cStorageKey());
      const parsed = raw ? JSON.parse(raw) : null;
      if (Array.isArray(parsed)) rows = parsed;
    } catch (_) {}
  }
  if (!rows || !rows.length) {
    rows = [{ id: "", code: "", shares: "", buy_price: "", entry_date: "", t_plus_mode: "settled", position_type: "auto", partial_tp_taken: false }];
  }
  rows.forEach((r) => w1cAddRow(r, false));
  w1cSetDirty(false);
  w1cRefreshRowCount();
}

function w1cParsePaste(text) {
  const rows = [];
  (text || "").split(/\r?\n/).forEach((line) => {
    const t = line.trim();
    if (!t) return;
    const parts = t.split(/[\s,;]+/);
    if (parts.length < 3) return;
    const code = parts[0].toUpperCase();
    const shares = parseInt(parts[1], 10) || 0;
    const buy = parseFloat(parts[2]) || 0;
    let entryDate = "";
    let ptype = "auto";
    for (let i = 3; i < parts.length; i += 1) {
      const tok = parts[i].trim();
      if (/^\d{4}-\d{2}-\d{2}$/.test(tok)) {
        entryDate = tok;
      } else if (["f5", "leader", "gd4c", "auto"].includes(tok.toLowerCase())) {
        ptype = tok.toLowerCase();
      }
    }
    if (code && shares > 0 && buy > 0) {
      rows.push({
        id: "",
        code,
        shares,
        buy_price: buy,
        entry_date: entryDate,
        t_plus_mode: entryDate ? "auto" : "settled",
        position_type: ptype,
        partial_tp_taken: false,
      });
    }
  });
  return rows;
}

function w1cRecBadge(p) {
  if (!p) return '<span class="badge badge-info">--</span>';
  if (p.rule_code === "FLOOR_LOCKED") return '<span class="badge badge-fail">KẸT SÀN</span>';
  if (p.rule_code === "WAIT_T_PLUS") return `<span class="badge badge-warn">Chờ T+${p.earliest_sell_bar_left ?? 1}</span>`;
  if (p.rule_code === "WAIT_ATC_CONFIRM") return '<span class="badge badge-warn">CHỜ 14:20 / ATC</span>';
  if (p.recommendation === "BÁN") {
    const isLiveNow = p.execution_tier === "INTRADAY_IMMEDIATE";
    const pct = Math.max(10, Math.min(100, Math.round((Number(p.sell_ratio) || 0.7) * 100)));
    if (p.sell_ratio >= 0.999) {
      return isLiveNow
        ? '<span class="badge badge-fail">BÁN NGAY 100% (LIVE)</span>'
        : '<span class="badge badge-fail">BÁN 100% ATC</span>';
    }
    return isLiveNow
      ? `<span class="badge badge-pass">CHỐT NGAY ${pct}% (LIVE)</span>`
      : `<span class="badge badge-phase-C">CHỐT ${pct}% ATC</span>`;
  }
  if (p.recommendation === "GIỮ") return '<span class="badge badge-pass">GIỮ</span>';
  return '<span class="badge badge-info">--</span>';
}

function w1cBuyStatusBadge(status) {
  if (status === "BUY_NOW") return '<span class="badge badge-pass">MUA NGAY ATC</span>';
  if (status === "BUY_AFTER_SELL") return '<span class="badge badge-phase-E">MUA SAU KHI BÁN</span>';
  if (status === "WATCH_GD4") return '<span class="badge badge-warn">CHỜ TIỀN (GĐ4)</span>';
  if (status === "WAIT_CASH") return '<span class="badge badge-warn">THIẾU TIỀN MẶT</span>';
  if (status === "WAIT_SLOT") return '<span class="badge badge-info">CHỜ SLOT</span>';
  return '<span class="badge badge-fail">KHÓA MUA TT</span>';
}

function renderTelegramBotStatus(st) {
  if (!st || window.WQ_STATIC_MODE) return;
  const badge = document.getElementById("tg-status-badge");
  const note = document.getElementById("tg-status-note");
  const link = document.getElementById("tg-bot-open-link");
  const tokInp = document.getElementById("tg-bot-token");
  const cidInp = document.getElementById("tg-chat-id");
  const chkEn = document.getElementById("tg-chk-enabled");
  const chkIntra = document.getElementById("tg-chk-intraday");
  const chkPaperBots = document.getElementById("tg-chk-paper-bots");
  const chkSched = document.getElementById("tg-chk-scheduled");

  if (chkEn) chkEn.checked = Boolean(st.enabled);
  if (chkIntra) chkIntra.checked = Boolean(st.auto_intraday_alerts);
  if (chkPaperBots) chkPaperBots.checked = st.auto_paper_bot_alerts !== false;
  if (chkSched) chkSched.checked = Boolean(st.auto_atc_report || st.auto_eod_report);
  if (tokInp) {
    tokInp.value = "";
    tokInp.placeholder = st.token_configured
      ? `Đã lưu bảo mật (${st.token_masked}) — nhập để đổi`
      : "Dán Bot Token từ @BotFather...";
  }
  if (cidInp && document.activeElement !== cidInp) {
    cidInp.value = st.chat_id || "";
  }
  if (link) {
    if (st.bot_username) {
      link.href = `https://t.me/${encodeURIComponent(st.bot_username)}`;
      link.textContent = `Mở @${st.bot_username} ↗`;
      link.style.display = "inline-flex";
    } else {
      link.style.display = "none";
    }
  }
  if (badge) {
    if (!st.token_configured) {
      badge.textContent = "Chưa nhập Token";
      badge.className = "badge badge-neutral";
    } else if (!st.enabled) {
      badge.textContent = "Đang tạm tắt";
      badge.className = "badge badge-warn";
    } else if (st.paired) {
      badge.textContent = `Đã liên kết @${st.bot_username || "Telegram"} (ID: ${st.chat_id})`;
      badge.className = "badge badge-pass";
    } else {
      badge.textContent = `Chờ bấm /start trên @${st.bot_username || "Telegram"}`;
      badge.className = "badge badge-warn";
    }
  }
  if (note) {
    if (st.last_error) {
      note.innerHTML = `<span class="neg">Lỗi Telegram gần nhất: ${escHtml(st.last_error)}</span>`;
    } else if (st.token_configured && !st.paired) {
      const u = escHtml(st.bot_username || "hose_v8_danhmuc_bot");
      note.innerHTML = `Hãy mở Telegram <strong>@${u}</strong> và bấm nút <strong>Start (<code>/start</code>)</strong> 1 lần — hệ thống sẽ tự khóa bảo mật Chat ID cho riêng bạn!`;
    } else if (st.paired) {
      const sentInfo = st.last_sent_ict ? ` • Tin gần nhất: <code>${escHtml(st.last_sent_ict)}</code>` : "";
      note.innerHTML = `Gõ <code>/danhmuc</code>, <code>/bot</code> (xem 2 Bot W1c &amp; AI), <code>/tinhieu</code>, <code>/top15</code> hoặc mã CP (VD: <code>HPG</code>) trên Telegram để nhận tín hiệu ngay${sentInfo}.`;
    }
  }
}

async function loadTelegramBotStatus() {
  if (window.WQ_STATIC_MODE) return;
  try {
    const resp = await fetch("/api/telegram/status", { cache: "no-store" });
    if (resp.ok) {
      renderTelegramBotStatus(await resp.json());
    } else if (resp.status === 404) {
      const badge = document.getElementById("tg-status-badge");
      if (badge) {
        badge.textContent = "Cần khởi động lại Web Local";
        badge.className = "badge badge-fail";
      }
    }
  } catch (_) {}
}

async function saveTelegramBotConfig() {
  if (window.WQ_STATIC_MODE) return;
  const btn = document.getElementById("btn-tg-save");
  const tok = (document.getElementById("tg-bot-token")?.value || "").trim();
  const cid = (document.getElementById("tg-chat-id")?.value || "").trim();
  const enabled = Boolean(document.getElementById("tg-chk-enabled")?.checked);
  const autoIntra = Boolean(document.getElementById("tg-chk-intraday")?.checked);
  const autoPaperBots = Boolean(document.getElementById("tg-chk-paper-bots")?.checked);
  const autoSched = Boolean(document.getElementById("tg-chk-scheduled")?.checked);
  if (btn) { btn.disabled = true; btn.textContent = "Đang kết nối..."; }
  try {
    const body = {
      enabled,
      chat_id: cid,
      auto_intraday_alerts: autoIntra,
      auto_paper_bot_alerts: autoPaperBots,
      auto_atc_report: autoSched,
      auto_eod_report: autoSched,
    };
    if (tok) body.bot_token = tok;
    const resp = await fetch("/api/telegram/config", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
      body: JSON.stringify(body),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
    renderTelegramBotStatus(data);
    showToast(
      data.paired
        ? `Đã kết nối thành công @${data.bot_username} (Chat ID: ${data.chat_id})!`
        : `Đã lưu cấu hình @${data.bot_username || "Bot"} — Hãy mở Telegram bấm /start để liên kết Chat ID!`
    );
  } catch (err) {
    showToast(`Lỗi cấu hình Telegram: ${err.message || err}`, 6000, { isError: true });
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Lưu & Kết nối"; }
  }
}

async function sendTelegramPortfolioNow(kind = "portfolio") {
  if (window.WQ_STATIC_MODE) return;
  const isBots = kind === "bots";
  const btn = document.getElementById(isBots ? "btn-tg-send-bots" : "btn-tg-send-now");
  const origTxt = isBots ? "Gửi 2 Bot (W1c + AI)" : "Gửi Danh mục lên Telegram";
  if (btn) { btn.disabled = true; btn.textContent = "Đang gửi..."; }
  try {
    if (!isBots && w1cState.dirty) {
      await w1cSavePortfolio(true);
    }
    const resp = await fetch("/api/telegram/send-report", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest" },
      body: JSON.stringify({ kind }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
    if (data.status) renderTelegramBotStatus(data.status);
    showToast(
      isBots
        ? "Đã gửi Báo cáo Lệnh khớp Live/ATC của 2 Bot (Bot W1c & Bot AI) lên Telegram!"
        : "Đã gửi Báo cáo Danh mục & Tín hiệu Mua/Bán Bot V8+ lên Telegram của bạn!"
    );
  } catch (err) {
    showToast(`${err.message || err}`, 6500, { isError: true });
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = origTxt; }
  }
}

function renderW1cPersonalBot(payload) {
  loadTelegramBotStatus();
  if (!payload) return;
  w1cState.data = payload;
  const acct = payload.account || {};
  const sum = payload.summary || {};
  const gate = payload.market_gate || {};
  const adtv = payload.adtv_policy || {};
  const positions = payload.positions_advice || [];
  const buys = payload.buy_recommendations || [];
  const alerts = payload.slot_alerts || [];
  const unknown = payload.unknown || [];
  const closed = payload.closed_trades || [];
  const logs = payload.action_log || [];

  const sessBadge = document.getElementById("w1c-session-badge");
  if (sessBadge) {
    const modeTag = payload.session_mode === "ATC_PROVISIONAL" ? "ATC 14:30" : (payload.session_mode === "INTRADAY_WAIT_ATC" ? "TRONG PHIÊN" : "CHỐT EOD");
    sessBadge.textContent = `${modeTag} • ${payload.as_of || "--"}`;
  }
  const gateBadge = document.getElementById("w1c-gate-badge");
  if (gateBadge) {
    gateBadge.textContent = gate.gate_summary_vi || "--";
    gateBadge.className = `badge ${gate.fast_bear_active || gate.sideways_buy_paused_ma20 ? "badge-phase-A" : "badge-phase-D"}`;
  }

  // Account KPI strip (4 core account KPI cards — zero duplication with 4-Slot & Recommendation tables below)
  const grid = document.getElementById("w1c-summary-grid");
  if (grid) {
    const totPnl = Number(acct.total_pnl_vnd ?? 0);
    const unrPnl = Number(acct.unrealized_pnl_vnd ?? sum.total_net_pnl_vnd ?? 0);
    const realPnl = Number(acct.realized_pnl_vnd ?? 0);
    const netDep = Number(acct.net_contributed_vnd ?? 0);
    const holdPct = Number(acct.nav_vnd || 0) > 0
      ? ((Number(acct.holdings_value_vnd || 0) / Number(acct.nav_vnd)) * 100)
      : 0;
    grid.innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">Tổng Tài sản ròng (NAV)</div>
        <div class="kpi-value mono" style="color:var(--emerald);">${fmtVndMillions(acct.nav_vnd)}</div>
        <div class="kpi-sub">Vốn nạp ròng: <strong>${fmtVndMillions(netDep)}</strong></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Tiền mặt khả dụng</div>
        <div class="kpi-value mono" style="color:var(--accent);">${fmtVndMillions(acct.cash_vnd)}</div>
        <div class="kpi-sub">${fmtNum(acct.cash_pct, 1)}% NAV • Sau bán dự kiến: <strong>${fmtVndMillions(gate.projected_cash_after_sell_vnd)}</strong></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Cổ phiếu đang giữ</div>
        <div class="kpi-value mono">${fmtVndMillions(acct.holdings_value_vnd)}</div>
        <div class="kpi-sub">${(() => {
          const rawMax = Number(gate.max_pos_allowed ?? 4);
          if (rawMax <= 0) {
            return positions.length > 0
              ? `${positions.length} mã (${fmtNum(holdPct, 1)}% NAV • Khóa mua xu hướng)`
              : `0 mã (Khóa mua xu hướng • Mở tối đa 1 suất GĐ4)`;
          }
          return `${positions.length} mã (${Number(gate.used_slots ?? 0).toFixed(1).replace(/\.0$/, "")}/${rawMax} suất × ${gate.pos_weight_pct ?? 25}%)`;
        })()}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Lãi / Lỗ (Tạm + Đã chốt)</div>
        <div class="kpi-value mono ${totPnl >= 0 ? "pos" : "neg"}">${fmtSignedVndMillions(totPnl)}</div>
        <div class="kpi-sub">Đang giữ ${fmtSignedVndMillions(unrPnl)} (${fmtSign(sum.total_net_pnl_pct, 2)}) • Chốt ${fmtSignedVndMillions(realPnl)}</div>
      </div>`;
  }

  const adtvNote = document.getElementById("w1c-adtv-policy-note");
  if (adtvNote) {
    adtvNote.textContent = "";
    adtvNote.style.display = "none";
  }

  // Slot / Deleverage / Rotation Alerts
  const alertBox = document.getElementById("w1c-slot-alerts-box");
  if (alertBox) {
    if (alerts.length) {
      alertBox.style.display = "block";
      alertBox.innerHTML = `<div class="w1c-slot-alert-box">
        <div style="font-weight:700;color:var(--amber);">Cảnh báo Co slot / Đảo hàng nâng cấp (Bot W1C-OMEGA-V8+)</div>
        ${alerts.map((al) => `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span>• <strong>${escHtml(al.code)}</strong> (${Number(al.shares).toLocaleString("vi-VN")} cp @ ${fmtNum(al.cur_price, 2)}): ${escHtml(al.reason)}</span>
            ${!window.WQ_STATIC_MODE ? `<button class="btn btn-amber w1c-exec-sell" type="button" data-code="${escHtml(al.code)}" data-shares="${al.shares}" data-price="${al.cur_price}" data-reason="${escHtml(al.reason)}" style="padding:3px 9px;font-size:12px;">Khớp BÁN hết</button>` : ""}
          </div>
        `).join("")}
      </div>`;
    } else {
      alertBox.style.display = "none";
      alertBox.innerHTML = "";
    }
  }

  // Sell / Hold recommendations table & cards
  const cntEl = document.getElementById("w1c-result-count");
  if (cntEl) cntEl.textContent = String(positions.length);
  const noteEl = document.getElementById("w1c-live-session-note");
  if (noteEl) {
    const liveCount = positions.filter((p) => p.session).length;
    noteEl.textContent = `${liveCount}/${positions.length} mã có giá trong ngày (SSI)`;
  }

  const resTbl = document.getElementById("w1c-result-table");
  if (resTbl) {
    if (!positions.length) {
      resTbl.innerHTML = `<tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Chưa có cổ phiếu nào trong danh mục cá nhân. Nhập cổ phiếu ở bảng bên trái hoặc bấm "Khớp MUA" từ danh sách khuyến nghị bên dưới.</td></tr></tbody>`;
    } else {
      resTbl.innerHTML = `
        <thead>
          <tr>
            <th>Mã &amp; GĐ</th>
            <th>Giá / 1D%</th>
            <th>Lãi/Lỗ ròng</th>
            <th>SL / TS / Mục tiêu</th>
            <th>T+2.5</th>
            <th>Khuyến nghị Live / ATC</th>
            <th>Thực thi</th>
          </tr>
        </thead>
        <tbody>
          ${positions.map((p) => {
            const pnlCls = p.net_pnl_pct >= 0 ? "pos" : "neg";
            const atcTag = p.session === "ATC" ? ' <span style="color:var(--accent);font-size:12px;">ATC</span>' : "";
            const execBtn = (!window.WQ_STATIC_MODE && p.shares > 0)
              ? (p.sell_shares > 0
                ? `<button class="btn btn-amber w1c-exec-sell" type="button" data-code="${escHtml(p.code)}" data-shares="${p.sell_shares}" data-price="${p.cur_price}" data-reason="${escHtml(p.reason)}" style="padding:3px 8px;font-size:12px;">Khớp BÁN ${p.sell_shares.toLocaleString("vi-VN")}</button>`
                : (!p.t_plus_locked ? `<button class="btn w1c-exec-sell" type="button" data-code="${escHtml(p.code)}" data-shares="${p.shares}" data-price="${p.cur_price}" data-reason="Bán chủ động theo điều khiển" style="padding:3px 8px;font-size:12px;">Bán hết</button>` : `<span style="font-size:12px;color:var(--text-muted);">Chờ T+</span>`))
              : "";
            return `<tr>
              <td>
                <span class="paper-code-link mono" data-code="${escHtml(p.code)}">${escHtml(p.code)}</span>
                <div style="font-size:12px;color:var(--text-muted);">${(() => {
                  const tLbl = p.position_type === "leader" ? "Super-Leader" : (p.position_type === "gd4c" ? "GĐ4" : "Wyckoff");
                  const cPh = String(p.canonical_phase || "").trim();
                  if (!cPh) return tLbl;
                  if (tLbl === "GĐ4" && /^GĐ\s*4\s*[•·-]?\s*/i.test(cPh)) return cPh;
                  return `${tLbl} • ${cPh}`;
                })()}</div>
              </td>
              <td class="mono">${fmtNum(p.cur_price, 2)}${atcTag}<div class="${p.change_pct >= 0 ? "pos" : "neg"}" style="font-size:12px;">${fmtSign(p.change_pct, 1)}</div></td>
              <td class="mono ${pnlCls}"><strong>${fmtSign(p.net_pnl_pct, 1)}</strong><div style="font-size:12px;">${fmtSignedVndMillions(p.net_pnl_vnd)}</div></td>
              <td class="mono" style="font-size:12px;">SL ${fmtNum(p.stop_loss, 2)}<br/>TS ${p.trailing_stop != null ? fmtNum(p.trailing_stop, 2) : "--"}<br/>TP ${p.target != null ? fmtNum(p.target, 2) : "Trail"}</td>
              <td class="mono" style="font-size:12px;">${p.t_plus_locked ? `<span class="badge badge-warn">Chờ T+${p.earliest_sell_bar_left}</span>` : `<span class="badge badge-pass">Đủ T+</span>`}<div style="font-size:12px;color:var(--text-muted);">${p.bars_held ?? 0}p</div></td>
              <td>${w1cRecBadge(p)} <strong style="font-size:12px;">${p.sell_shares > 0 ? `Bán ${p.sell_shares.toLocaleString("vi-VN")} cp` : "Giữ nguyên"}</strong><div style="font-size:12px;color:var(--text-secondary);margin-top:2px;white-space:normal;max-width:250px;">${escHtml(p.reason)}</div></td>
              <td>${execBtn}</td>
            </tr>`;
          }).join("")}
        </tbody>`;
    }
  }

  const resCards = document.getElementById("w1c-result-cards");
  if (resCards) {
    resCards.innerHTML = positions.map((p) => `
      <div class="m-stock-card">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong class="paper-code-link" data-code="${escHtml(p.code)}">${escHtml(p.code)} (${Number(p.shares).toLocaleString("vi-VN")} cp)</strong>
          ${w1cRecBadge(p)}
        </div>
        <div class="mono" style="margin:4px 0;">Giá ${fmtNum(p.cur_price, 2)} • Lãi ${fmtSign(p.net_pnl_pct, 1)} (${fmtSignedVndMillions(p.net_pnl_vnd)})</div>
        <div style="font-size:12px;color:var(--text-secondary);margin-bottom:6px;">${escHtml(p.atc_instruction || p.reason)}</div>
        ${!window.WQ_STATIC_MODE && p.sell_shares > 0 ? `<button class="btn btn-amber w1c-exec-sell" type="button" data-code="${escHtml(p.code)}" data-shares="${p.sell_shares}" data-price="${p.cur_price}" data-reason="${escHtml(p.reason)}">Khớp BÁN ${p.sell_shares.toLocaleString("vi-VN")} cp</button>` : ""}
      </div>`).join("");
  }

  const unk = document.getElementById("w1c-unknown-box");
  if (unk) {
    if (unknown.length) {
      unk.style.display = "block";
      unk.innerHTML = "<strong>Chưa xử lý:</strong> " + unknown.map((u) => `${escHtml(u.code)} (${escHtml(u.note)})`).join(" • ");
    } else {
      unk.style.display = "none";
      unk.innerHTML = "";
    }
  }

  // Buy Recommendations table & cards
  const buyExecCount = buys.filter((b) => b.status === "BUY_NOW" || b.status === "BUY_AFTER_SELL").length;
  const buyCntEl = document.getElementById("w1c-buy-count");
  if (buyCntEl) buyCntEl.textContent = String(buyExecCount);
  const buyCapPill = document.getElementById("w1c-buy-capacity-pill");
  if (buyCapPill) {
    buyCapPill.textContent = `Slot trống: ${gate.slots_free ?? 0} (sau bán: ${gate.slots_free_after_sell ?? 0}) • Sức mua: ${fmtVndMillions(gate.projected_cash_after_sell_vnd)} • ADTV ${fmtNum(adtv.effective_pct, 1)}%`;
  }

  const buyTbl = document.getElementById("w1c-buy-table");
  if (buyTbl) {
    if (!buys.length) {
      buyTbl.innerHTML = `<tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">${escHtml(gate.gate_summary_vi || "Hôm nay chưa có cổ phiếu nào đạt chuẩn MUA của Bot W1c (W1C-OMEGA-V8+).")}</td></tr></tbody>`;
    } else {
      buyTbl.innerHTML = `
        <thead>
          <tr>
            <th>Mã &amp; Nhóm</th>
            <th>Giá (SSI)</th>
            <th>Điểm / R/R</th>
            <th>SL / Mục tiêu</th>
            <th>Khối lượng Đề xuất</th>
            <th>Trạng thái &amp; Lý do chuẩn Bot W1c</th>
            <th>Thực thi</th>
          </tr>
        </thead>
        <tbody>
          ${buys.map((b) => {
            const adtvNoteTag = b.adtv_capped ? ` <span class="badge badge-warn" title="Bị giới hạn bởi ${fmtNum(adtv.effective_pct, 1)}% ADTV20 (${fmtNum(b.adtv20_bn, 1)} tỷ/ngày)">Chạm trần ADTV</span>` : "";
            const canClickBuy = !window.WQ_STATIC_MODE && b.est_shares >= 100 && (b.status === "BUY_NOW" || b.status === "BUY_AFTER_SELL");
            return `<tr>
              <td><span class="paper-code-link mono" data-code="${escHtml(b.code)}">${escHtml(b.code)}</span><div style="font-size:12px;color:var(--text-muted);">${escHtml(b.tag_label)} • ${escHtml(b.sector)}</div></td>
              <td class="mono"><strong>${fmtNum(b.cur_price, 2)}</strong>${b.session === "ATC" ? ' <span style="color:var(--accent);font-size:12px;">ATC</span>' : ""}<div class="${b.pct_1d >= 0 ? "pos" : "neg"}" style="font-size:12px;">${fmtSign(b.pct_1d, 1)}</div></td>
              <td class="mono">${fmtNum(b.score, 1)}đ<div style="font-size:12px;color:var(--text-muted);">R/R ${fmtNum(b.rr, 2)}x</div></td>
              <td class="mono" style="font-size:12px;"><span class="neg">${fmtNum(b.stop_loss, 2)}</span> / <span class="pos">${b.target != null ? fmtNum(b.target, 2) : "MA50/Trail"}</span></td>
              <td class="mono">${b.est_shares > 0 ? `<strong>${Number(b.est_shares).toLocaleString("vi-VN")} cp</strong>` : "--"}<div style="font-size:12px;color:var(--text-muted);">${b.est_value_vnd > 0 ? `${fmtVndMillions(b.est_value_vnd)} (${fmtNum(b.pct_nav, 1)}% NAV)` : `ADTV ${fmtNum(b.adtv20_bn, 1)} tỷ`}</div></td>
              <td style="white-space:normal;max-width:300px;">${w1cBuyStatusBadge(b.status)}${adtvNoteTag}<div style="font-size:12px;color:var(--text-secondary);margin-top:3px;">${escHtml(b.reason)}</div></td>
              <td>${canClickBuy ? `<button class="btn btn-cyan w1c-exec-buy" type="button" data-code="${escHtml(b.code)}" data-shares="${b.est_shares}" data-price="${b.cur_price}" data-type="${escHtml(b.entry_type)}" data-reason="${escHtml(b.reason)}" style="padding:4px 9px;font-size:12px;">Khớp MUA</button>` : `<span style="font-size:12px;color:var(--text-muted);">${b.est_shares > 0 ? "Tham khảo" : "--"}</span>`}</td>
            </tr>`;
          }).join("")}
        </tbody>`;
    }
  }

  const buyCards = document.getElementById("w1c-buy-cards");
  if (buyCards) {
    buyCards.innerHTML = buys.map((b) => {
      const canClickBuy = !window.WQ_STATIC_MODE && b.est_shares >= 100 && (b.status === "BUY_NOW" || b.status === "BUY_AFTER_SELL");
      return `<div class="m-stock-card">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong class="paper-code-link" data-code="${escHtml(b.code)}">${escHtml(b.code)} (${escHtml(b.tag_label)})</strong>
          ${w1cBuyStatusBadge(b.status)}
        </div>
        <div class="mono" style="margin:4px 0;">Giá ${fmtNum(b.cur_price, 2)} • Đề xuất ${Number(b.est_shares || 0).toLocaleString("vi-VN")} cp (${fmtVndMillions(b.est_value_vnd)})</div>
        <div style="font-size:12px;color:var(--text-secondary);margin-bottom:6px;">${escHtml(b.reason)}</div>
        ${canClickBuy ? `<button class="btn btn-cyan w1c-exec-buy" type="button" data-code="${escHtml(b.code)}" data-shares="${b.est_shares}" data-price="${b.cur_price}" data-type="${escHtml(b.entry_type)}" data-reason="${escHtml(b.reason)}">Khớp MUA ${Number(b.est_shares).toLocaleString("vi-VN")} cp</button>` : ""}
      </div>`;
    }).join("");
  }

  // Sync input table only if operator doesn't have unsaved table edits
  if (!w1cState.dirty && Array.isArray(payload.open_positions)) {
    w1cRenderInput(payload.open_positions);
  }

  // Closed trades & unified action/cashflow log
  renderBotClosedSection(closed, acct, "w1c-closed-count", "w1c-closed-sub", "w1c-closed-table", "w1c-closed-cards", true);
  const logCntEl = document.getElementById("w1c-log-count");
  if (logCntEl) logCntEl.textContent = String(logs.length);
  const logEl = document.getElementById("w1c-action-log");
  if (logEl) {
    if (!logs.length) {
      logEl.innerHTML = `<div style="padding:18px;text-align:center;color:var(--text-muted);">Chưa ghi nhận thao tác Nạp/Rút tiền hay Mua/Bán nào.</div>`;
    } else {
      logEl.innerHTML = logs.map((a) => {
        const act = String(a.action || "").toUpperCase();
        let badge = `<span class="badge badge-info">${escHtml(act)}</span>`;
        if (act === "BUY") badge = `<span class="badge badge-pass">MUA</span>`;
        else if (act === "SELL") badge = `<span class="badge badge-fail">BÁN</span>`;
        else if (act === "DEPOSIT") badge = `<span class="badge badge-phase-E">NẠP TIỀN</span>`;
        else if (act === "WITHDRAW") badge = `<span class="badge badge-warn">RÚT TIỀN</span>`;
        else if (act === "ADJUST_CASH") badge = `<span class="badge badge-info">ĐẶT SỐ DƯ</span>`;
        else if (act === "RESET") badge = `<span class="badge badge-fail">ĐẶT LẠI SỔ</span>`;
        const isCash = ["DEPOSIT", "WITHDRAW", "ADJUST_CASH", "RESET"].includes(act);
        const codeHtml = isCash ? `<strong>TIỀN MẶT</strong>` : `<span class="paper-code-link mono" data-code="${escHtml(a.code)}">${escHtml(a.code)}</span> <span class="mono" style="font-size:12px;">${fmtInt(a.shares || 0)} cp @ ${fmtNum(a.raw_price || a.price, 2)}</span>`;
        const rightHtml = a.pnl_pct != null
          ? `<span class="mono ${Number(a.pnl_pct) >= 0 ? "pos" : "neg"}" style="font-weight:700;">${fmtSign(a.pnl_pct, 2)}</span>`
          : `<span class="mono" style="color:var(--text-secondary);">${fmtVndMillions(a.value_vnd)}</span>`;
        return `<div class="paper-log-row">
          <div class="paper-log-head">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <span class="mono" style="color:var(--text-secondary);font-weight:700;">${escHtml(a.date)}</span>
              ${badge}
              ${codeHtml}
            </div>
            ${rightHtml}
          </div>
          <div style="font-size:12px;color:var(--text-secondary);line-height:1.45;">${escHtml(a.reason)}</div>
        </div>`;
      }).join("");
    }
  }
}

async function w1cCallApi(url, method, bodyObj, toastOk) {
  const opts = { method, headers: { "Content-Type": "application/json" } };
  if (bodyObj !== undefined) opts.body = JSON.stringify(bodyObj);
  const resp = await fetch(url, opts);
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const errJson = await resp.json();
      if (errJson && errJson.detail) msg = errJson.detail;
    } catch (_) {
      try { msg = await resp.text(); } catch (_) {}
    }
    throw new Error(msg);
  }
  const data = await resp.json();
  w1cSetDirty(false);
  renderW1cPersonalBot(data);
  if (toastOk) showToast(toastOk);
  return data;
}

async function w1cSavePortfolio(fetchLive = true) {
  const rows = w1cReadRows().filter((r) => r.code && r.shares > 0 && r.buy_price > 0);
  if (window.WQ_STATIC_MODE) {
    w1cPersistLocal();
    w1cSetDirty(false);
    showToast("Đã lưu tạm danh mục vào trình duyệt (Static Mode).");
    return;
  }
  const btn = document.getElementById("btn-w1c-save");
  if (btn) { btn.disabled = true; btn.textContent = "Đang lưu..."; }
  try {
    await w1cCallApi("/api/w1c-bot/portfolio", "PUT", { positions: rows, fetch_live: fetchLive }, `Đã lưu ${rows.length} mã lên server & cập nhật khuyến nghị ATC.`);
  } catch (err) {
    showToast(`Lỗi lưu danh mục: ${err.message || err}`);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Lưu & Tính lại"; }
  }
}

async function w1cRunAdvise() {
  if (window.WQ_STATIC_MODE) {
    showToast("Tính năng khuyến nghị & lưu server đầy đủ hoạt động trên Web Local (start_local_web.bat).");
    return;
  }
  const btn = document.getElementById("btn-w1c-advise");
  if (btn) { btn.disabled = true; btn.textContent = "Đang chạy..."; }
  try {
    if (w1cState.dirty) {
      const rows = w1cReadRows().filter((r) => r.code && r.shares > 0 && r.buy_price > 0);
      await w1cCallApi("/api/w1c-bot/portfolio", "PUT", { positions: rows, fetch_live: true }, "Đã lưu thay đổi & cập nhật khuyến nghị Live / ATC.");
    } else {
      await w1cCallApi("/api/w1c-bot/advise", "POST", { fetch_live: true }, "Đã cập nhật khuyến nghị Live / ATC theo Bot W1c (W1C-OMEGA-V8+).");
    }
  } catch (err) {
    showToast(`Lỗi chạy khuyến nghị: ${err.message || err}`);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Chạy khuyến nghị Live / ATC"; }
  }
}

async function w1cHandleCashflow(action) {
  if (window.WQ_STATIC_MODE) {
    showToast("Nạp / Rút tiền lưu server chỉ hoạt động trên Web Local.");
    return;
  }
  const inp = document.getElementById("w1c-cf-amount-tr");
  const noteInp = document.getElementById("w1c-cf-note");
  const trVal = parseFloat(inp?.value || "");
  if (Number.isNaN(trVal) || (action !== "set_cash" && trVal <= 0) || (action === "set_cash" && trVal < 0)) {
    showToast("Hãy nhập số tiền hợp lệ (tính theo Triệu VNĐ, VD: 500).");
    return;
  }
  const amountVnd = Math.round(trVal * 1_000_000);
  const curCash = Number(w1cState.data?.account?.cash_vnd || 0);
  if (action === "set_cash") {
    const ok = await askConfirmModal({
      title: "Xác nhận ghi đè tổng số dư tiền mặt",
      html: `<p>Thao tác <strong>Đặt số dư</strong> sẽ ghi đè toàn bộ số dư tiền mặt hiện tại:</p>
             <p style="margin-top:8px;" class="mono">Hiện tại: <strong>${fmtVndMillions(curCash)}</strong> &rarr; Số dư mới: <strong class="accent-text">${fmtVndMillions(amountVnd)}</strong></p>`,
      confirmText: "Ghi đè số dư",
      danger: true,
    });
    if (!ok) return;
  } else if (action === "withdraw") {
    const afterCash = Math.max(0, curCash - amountVnd);
    const ok = await askConfirmModal({
      title: "Xác nhận rút tiền mặt khỏi sổ",
      html: `<p>Rút <strong>${fmtVndMillions(amountVnd)}</strong> khỏi tài khoản cá nhân?</p>
             <p style="margin-top:8px;" class="mono">Số dư sau rút dự kiến: <strong>${fmtVndMillions(afterCash)}</strong></p>`,
      confirmText: "Xác nhận rút tiền",
      danger: false,
    });
    if (!ok) return;
  }
  const note = (noteInp?.value || "").trim();
  const label = action === "deposit" ? `Nạp +${trVal} triệu đ` : (action === "withdraw" ? `Rút −${trVal} triệu đ` : `Đặt số dư ${trVal} triệu đ`);
  try {
    await w1cCallApi("/api/w1c-bot/cashflow", "POST", { action, amount_vnd: amountVnd, note, fetch_live: false }, `${label} thành công & đã tính lại sức mua W1c.`);
    if (inp) inp.value = "";
    if (noteInp) noteInp.value = "";
    const prev = document.getElementById("w1c-cf-preview");
    if (prev) {
      prev.textContent = "";
      prev.style.display = "none";
    }
  } catch (err) {
    showToast(`Lỗi điều chỉnh tiền: ${err.message || err}`);
  }
}

function initW1cAdvisorControls() {
  if (w1cState.wired) return;
  w1cState.wired = true;

  if (window.WQ_STATIC_MODE) {
    const warn = document.getElementById("w1c-static-warn-badge");
    if (warn) warn.style.display = "inline-flex";
    ["btn-dl-personal-actions", "btn-dl-personal-trades", "btn-w1c-reset"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.style.display = "none";
    });
  }

  // Cashflow amount preview & presets
  const cfInp = document.getElementById("w1c-cf-amount-tr");
  const cfPrev = document.getElementById("w1c-cf-preview");
  const updatePreview = () => {
    const raw = (cfInp?.value || "").trim();
    if (!cfPrev) return;
    if (!raw) {
      cfPrev.textContent = "";
      cfPrev.style.display = "none";
      return;
    }
    const v = parseFloat(raw) || 0;
    cfPrev.style.display = "inline-flex";
    cfPrev.textContent = `= ${fmtInt(v * 1_000_000)} đ`;
  };
  if (cfInp) cfInp.addEventListener("input", updatePreview);
  document.querySelectorAll("#w1c-cash-presets .chip").forEach((ch) => {
    ch.addEventListener("click", () => {
      if (cfInp) {
        cfInp.value = ch.dataset.cashTr || "";
        updatePreview();
      }
    });
  });
  document.getElementById("btn-w1c-deposit")?.addEventListener("click", () => w1cHandleCashflow("deposit"));
  document.getElementById("btn-w1c-withdraw")?.addEventListener("click", () => w1cHandleCashflow("withdraw"));
  document.getElementById("btn-w1c-set-cash")?.addEventListener("click", () => w1cHandleCashflow("set_cash"));

  // Portfolio table actions
  document.getElementById("btn-w1c-add-row")?.addEventListener("click", () => { w1cAddRow(null, true); w1cPersistLocal(); });
  document.getElementById("btn-w1c-save")?.addEventListener("click", () => w1cSavePortfolio(true));

  document.getElementById("btn-w1c-clear")?.addEventListener("click", async () => {
    const cnt = w1cReadRows().length;
    const ok = await askConfirmModal({
      title: "Xóa toàn bộ cổ phiếu đang nắm giữ?",
      html: `<p>Thao tác này sẽ xóa toàn bộ <strong>${cnt} mã cổ phiếu</strong> trong bảng nắm giữ hiện tại (số dư tiền mặt vẫn giữ nguyên).</p>`,
      confirmText: "Xóa danh sách cổ phiếu",
      danger: true,
    });
    if (!ok) return;
    try { localStorage.removeItem(w1cStorageKey()); } catch (_) {}
    w1cRenderInput([]);
    if (!window.WQ_STATIC_MODE) {
      try {
        await w1cCallApi("/api/w1c-bot/portfolio", "PUT", { positions: [], fetch_live: false }, "Đã xóa danh sách cổ phiếu trên server.");
      } catch (err) {
        showToast(`Lỗi xóa danh mục: ${err.message || err}`);
      }
    }
  });

  document.getElementById("btn-w1c-paste")?.addEventListener("click", async () => {
    const txt = document.getElementById("w1c-paste")?.value || "";
    const rows = w1cParsePaste(txt);
    if (!rows.length) { showToast("Không nhận dạng được dòng nào (cần: MÃ  SỐ_LƯỢNG  GIÁ_MUA [NGÀY])."); return; }
    try { localStorage.setItem(w1cStorageKey(), JSON.stringify(rows)); } catch (_) {}
    w1cRenderInput(rows);
    document.getElementById("w1c-paste").value = "";
    await w1cSavePortfolio(true);
  });

  document.getElementById("btn-w1c-advise")?.addEventListener("click", w1cRunAdvise);
  document.getElementById("btn-tg-save")?.addEventListener("click", saveTelegramBotConfig);
  document.getElementById("btn-tg-send-bots")?.addEventListener("click", () => sendTelegramPortfolioNow("bots"));
  document.getElementById("btn-tg-send-now")?.addEventListener("click", () => sendTelegramPortfolioNow("portfolio"));

  document.getElementById("btn-w1c-reset")?.addEventListener("click", async () => {
    if (window.WQ_STATIC_MODE) return;
    const curCash = fmtVndMillions(w1cState.data?.account?.cash_vnd || 0);
    const posCnt = (w1cState.data?.positions_advice || []).length;
    const logCnt = (w1cState.data?.action_log || []).length;
    const ok = await askConfirmModal({
      title: "Đặt lại toàn bộ Sổ Danh mục Cá nhân?",
      html: `<p>Hành động này không thể hoàn tác và sẽ xóa trắng:</p>
             <ul style="margin-top:8px;padding-left:18px;">
               <li>Số dư tiền mặt hiện tại (<strong class="mono">${curCash}</strong> &rarr; <strong>0 đ</strong>)</li>
               <li>Toàn bộ <strong>${posCnt} vị thế</strong> cổ phiếu đang giữ</li>
               <li>Toàn bộ <strong>${logCnt} nhật ký</strong> giao dịch &amp; lịch sử lệnh đã chốt</li>
             </ul>`,
      confirmText: "Xóa trắng & Đặt lại sổ",
      danger: true,
    });
    if (!ok) return;
    try {
      await w1cCallApi("/api/w1c-bot/reset", "POST", { clear_positions: true, clear_cash: true, clear_history: true }, "Đã đặt lại sổ Bot W1c cá nhân.");
    } catch (err) {
      showToast(`Lỗi đặt lại sổ: ${err.message || err}`);
    }
  });

  const rulesHeader = document.getElementById("w1c-rules-toggle-header");
  const rulesBody = document.getElementById("w1c-rules-body");
  const rulesBtn = document.getElementById("btn-toggle-w1c-rules");
  if (rulesHeader && rulesBody && rulesBtn) {
    rulesHeader.addEventListener("click", () => {
      w1cState.rulesExpanded = !w1cState.rulesExpanded;
      rulesBody.style.display = w1cState.rulesExpanded ? "block" : "none";
      rulesBtn.textContent = w1cState.rulesExpanded ? "Ẩn quy tắc" : "Xem quy tắc";
      rulesBtn.setAttribute("aria-expanded", String(w1cState.rulesExpanded));
    });
  }

  // Delegated click handlers inside Tab 6 (ticker chart open + one-click Execute BUY/SELL)
  const w1cPane = document.getElementById("tab-w1c-advise");
  if (w1cPane) {
    w1cPane.addEventListener("click", async (ev) => {
      const link = ev.target.closest(".paper-code-link");
      if (link && link.dataset.code) {
        openStockFromPaper(link.dataset.code);
        return;
      }
      const buyBtn = ev.target.closest(".w1c-exec-buy");
      if (buyBtn && !window.WQ_STATIC_MODE) {
        const code = buyBtn.dataset.code || "";
        const shares = parseInt(buyBtn.dataset.shares || "0", 10) || 0;
        const price = parseFloat(buyBtn.dataset.price || "0") || 0;
        const etype = buyBtn.dataset.type || "f5";
        const reason = buyBtn.dataset.reason || "";
        if (!confirm(`Xác nhận KHỚP MUA ${shares.toLocaleString("vi-VN")} cp ${code} @ ${fmtNum(price, 2)} (sẽ trừ tiền mặt)?`)) return;
        try {
          await w1cCallApi("/api/w1c-bot/execute", "POST", { action: "BUY", code, shares, price, entry_type: etype, reason }, `Đã khớp MUA ${shares.toLocaleString("vi-VN")} cp ${code}.`);
        } catch (err) {
          showToast(`Không khớp được MUA: ${err.message || err}`);
        }
        return;
      }
      const sellBtn = ev.target.closest(".w1c-exec-sell");
      if (sellBtn && !window.WQ_STATIC_MODE) {
        const code = sellBtn.dataset.code || "";
        const shares = parseInt(sellBtn.dataset.shares || "0", 10) || 0;
        const price = parseFloat(sellBtn.dataset.price || "0") || 0;
        const reason = sellBtn.dataset.reason || "";
        if (!confirm(`Xác nhận KHỚP BÁN ${shares.toLocaleString("vi-VN")} cp ${code} @ ${fmtNum(price, 2)} (cộng tiền về tài khoản)?`)) return;
        try {
          await w1cCallApi("/api/w1c-bot/execute", "POST", { action: "SELL", code, shares, price, reason }, `Đã khớp BÁN ${shares.toLocaleString("vi-VN")} cp ${code}.`);
        } catch (err) {
          showToast(`Không khớp được BÁN: ${err.message || err}`);
        }
      }
    });
  }
}

async function loadW1cAdvisor() {
  initW1cAdvisorControls();
  if (window.WQ_STATIC_MODE) {
    w1cRenderInput(null);
    return;
  }
  if (w1cState.data) {
    renderW1cPersonalBot(w1cState.data);
    return;
  }
  if (w1cState.loadingPromise) {
    await w1cState.loadingPromise;
    return;
  }
  w1cState.loadingPromise = (async () => {
    try {
      const resp = await fetch("/api/w1c-bot", { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      renderW1cPersonalBot(data);
    } catch (err) {
      showToast(`Chưa tải được sổ Bot W1c cá nhân: ${err.message || err}`);
      w1cRenderInput(null);
    } finally {
      w1cState.loadingPromise = null;
    }
  })();
  await w1cState.loadingPromise;
}

// ============================================================
// BOT AI_5 META-LABEL (Tab 5 — section 4: plan ATC + paper ledger)
// ============================================================

async function loadAiBotData() {
  initAiBotControls();
  if (state.aiPending) return;
  state.aiPending = true;
  try {
    const aiMode = currentAiScoringMode();
    const url = window.WQ_STATIC_MODE
      ? withCacheBust("./data/ai_bot.json")
      : `/api/ai-bot?ai_mode=${encodeURIComponent(aiMode)}`;
    const resp = await fetch(url, { cache: "no-store" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    state.aiBot = data;
    renderAiBot(data);
  } catch (err) {
    const panel = document.getElementById("paper-ai-panel");
    if (panel) panel.style.display = "none";
  } finally {
    state.aiPending = false;
  }
}

function renderAiBot(p) {
  if (!p) return;
  const panel = document.getElementById("paper-ai-panel");
  if (!panel) return;
  panel.style.display = "";

  if (!p.model || !p.model.available) {
    const sub = document.getElementById("ai-panel-sub");
    if (sub) sub.textContent = "Chưa sẵn sàng: " + (p.unavailable_reason || "mô hình AI chưa được train");
    const tbl = document.getElementById("ai-plan-table");
    if (tbl) {
      tbl.innerHTML = `<thead><tr><th>Kế hoạch AI</th></tr></thead><tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Mô hình AI chưa sẵn sàng — sẽ tự train lúc 15:30 EOD (hoặc bấm "Train lại AI ngay").</td></tr></tbody>`;
    }
    return;
  }

  // Session & retrain badges
  const sessBadge = document.getElementById("ai-session-badge");
  if (sessBadge) {
    const sess = p.session_mode || "--";
    sessBadge.textContent = sess;
    sessBadge.className = "badge " + (String(sess).startsWith("ATC") ? "badge-phase-E" : "badge-info");
  }
  const rt = p.retrain || {};
  const rtBadge = document.getElementById("ai-retrain-badge");
  if (rtBadge) {
    if (rt.running) {
      rtBadge.textContent = "Đang train AI… (" + (rt.latest_market_date || "…") + ")";
      rtBadge.className = "badge badge-warn";
    } else if (rt.ok) {
      rtBadge.textContent = "Train xong " + (rt.latest_market_date || "") + " • " + Math.round(rt.elapsed_seconds || 0) + "s";
      rtBadge.className = "badge badge-pass";
    } else if (rt.last_error) {
      rtBadge.textContent = "Train lỗi — xem log";
      rtBadge.className = "badge badge-fail";
    } else {
      rtBadge.textContent = "Retrain tự động 15:30 EOD";
      rtBadge.className = "badge";
    }
  }

  // AI trading plan table
  const plan = p.plan || {};
  const dateEl = document.getElementById("ai-plan-date");
  const regimeEl = document.getElementById("ai-plan-regime");
  if (dateEl) dateEl.textContent = plan.date || "--";
  if (regimeEl) regimeEl.textContent = plan.regime || "--";
  // Append model train info to the plan subtitle
  const m = p.model || {};
  const planHeading = document.getElementById("ai-plan-heading");
  if (planHeading) {
    planHeading.textContent = p.independent_ai
      ? "Bảng Chấm điểm AI Độc lập Hôm nay (0–100 · Không dùng Wyckoff)"
      : "Kế hoạch ATC Hôm nay · Bot AI (AI_5 Meta-Label)";
  }
  const subEl2 = document.getElementById("ai-panel-sub");
  if (subEl2 && m.train_start_date) {
    const wyNote = p.independent_ai ? " · 0% biến Wyckoff" : "";
    subEl2.textContent =
      `Phiên ${plan.date || "--"} · Chế độ ${plan.regime || "--"} · Huấn luyện ${m.train_start_date} → ${m.train_end_date} (${Number(m.train_rows || 0).toLocaleString("vi-VN")} mẫu, ${m.feature_count || 0} biến${wyNote})`;
  }
  const noteEl = document.getElementById("ai-plan-note");
  if (noteEl) noteEl.textContent = plan.note_vi || "";
  const picks = plan.top_picks || [];
  const tbl = document.getElementById("ai-plan-table");
  if (tbl) {
    if (!picks.length) {
      tbl.innerHTML = `<thead><tr><th>Bảng Chấm điểm AI</th></tr></thead><tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Chưa có mã cổ phiếu nào trong bảng chấm điểm phiên hôm nay.</td></tr></tbody>`;
    } else if (p.independent_ai) {
      tbl.innerHTML = `
      <thead><tr>
        <th>#</th><th>Mã</th><th>Ngành</th>
        <th title="Điểm AI tự chấm 0–100 hoàn toàn từ dữ liệu định lượng (0% biến Wyckoff)">Điểm AI Độc lập</th>
        <th title="Xác suất thắng lệnh swing T+2.5 do AI dự báo">P(Thắng)</th>
        <th title="Xác suất chạm ngưỡng rủi ro sụt giảm trong 10 phiên">P(Giảm)</th>
        <th title="Lợi nhuận kỳ vọng ròng sau phí của giao dịch swing">Kỳ vọng ròng</th>
        <th title="Lớp chất lượng BCTC (E/P, ROAE trễ +45 ngày, Free-Float, thỏa thuận)">Cơ bản</th>
        <th title="Điểm Wyckoff V3 chỉ hiện để đối chiếu trực quan (AI không sử dụng)">Wyckoff (Đối chiếu)</th>
        <th title="Độ lệch quan điểm giữa AI Độc lập và Wyckoff">AI − Wyckoff</th>
        <th>Trạng thái AI</th>
      </tr></thead>
      <tbody>
        ${picks
          .map((r, i) => {
            const stCls = r.status_cls === "pass" ? "badge-pass" : (r.status_cls === "fail" ? "badge-fail" : "badge-neutral");
            const diffVal = r.ai_vs_wyckoff_diff;
            const diffHtml = diffVal == null
              ? "--"
              : `<span class="${Number(diffVal) >= 0 ? "pos" : "neg"}">${fmtSign(diffVal, 1, " đ")}</span>`;
            return `
          <tr>
            <td class="mono">${i + 1}</td>
            <td><span class="paper-code-link mono" data-code="${escHtml(r.code)}">${escHtml(r.code)}</span></td>
            <td style="font-size:12px;">${escHtml(r.sector)}</td>
            <td class="mono"><strong>${fmtNum(r.ai_score, 1)}</strong></td>
            <td class="mono pos">${r.ai_prob_win == null ? "--" : fmtNum(r.ai_prob_win, 1) + "%"}</td>
            <td class="mono ${Number(r.ai_prob_drop) >= 36 ? "neg" : ""}">${r.ai_prob_drop == null ? "--" : fmtNum(r.ai_prob_drop, 1) + "%"}</td>
            <td class="mono ${Number(r.ai_pred_xs_ret) >= 0 ? "pos" : "neg"}">${r.ai_pred_xs_ret == null ? "--" : fmtSign(r.ai_pred_xs_ret, 2)}</td>
            <td class="mono ${Number(r.fund_overlay) >= 0 ? "pos" : "neg"}">${fmtSign(r.fund_overlay, 2, "")}</td>
            <td class="mono" style="color:var(--text-muted);">${r.wy_score_live == null ? "--" : fmtNum(r.wy_score_live, 1)}</td>
            <td class="mono">${diffHtml}</td>
            <td><span class="badge ${stCls}">${escHtml(r.status_vi || "--")}</span></td>
          </tr>`;
          })
          .join("")}
      </tbody>`;
    } else {
      tbl.innerHTML = `
      <thead><tr>
        <th>#</th><th>Mã</th><th>Ngành</th><th title="Điểm Wyckoff V3 của Bot W1c">Điểm Wyckoff V3</th><th title="Điểm AI cộng/trừ (tối đa ±4.5)">AI điều chỉnh</th>
        <th title="Điểm dùng để xét MUA = Wyckoff V3 ± AI">Điểm vào lệnh</th><th title="Xác suất chạm +10% trước -6% hoặc vượt thị trường +3.5% trong 20 phiên">P(Thắng)</th>
        <th title="Alpha vượt thị trường dự báo 20 phiên">Alpha 20p</th><th title="Lớp cơ bản: E/P, ROE, vòng quay Free-Float, thỏa thuận">Cơ bản</th><th>Trạng thái</th>
      </tr></thead>
      <tbody>
        ${picks
          .map(
            (r, i) => {
              const status = r.ai_veto
                ? `<span class="badge badge-fail">AI PHỦ QUYẾT${r.loss_trap ? " • Bẫy lỗ" : ""}</span>`
                : (r.is_setup ? `<span class="badge badge-pass">Setup ≥ 58đ</span>` : `<span class="badge">Chưa đủ 58đ</span>`);
              return `
          <tr>
            <td class="mono">${i + 1}</td>
            <td><span class="paper-code-link mono" data-code="${escHtml(r.code)}">${escHtml(r.code)}</span></td>
            <td style="font-size:12px;">${escHtml(r.sector)}</td>
            <td class="mono">${r.wy_score_live == null ? "--" : fmtNum(r.wy_score_live, 1)}</td>
            <td class="mono ${r.ai_tilt == null ? "neg" : (Number(r.ai_tilt) >= 0 ? "pos" : "neg")}">${r.ai_tilt == null ? "Veto" : fmtSign(r.ai_tilt, 1, " đ")}</td>
            <td class="mono"><strong>${fmtNum(r.ai_score, 1)}</strong></td>
            <td class="mono">${r.ai_prob_win == null ? "--" : fmtNum(r.ai_prob_win, 1) + "%"}</td>
            <td class="mono ${Number(r.ai_pred_xs_ret) >= 0 ? "pos" : "neg"}">${r.ai_pred_xs_ret == null ? "--" : fmtSign(r.ai_pred_xs_ret, 2)}</td>
            <td class="mono ${Number(r.fund_overlay) >= 0 ? "pos" : "neg"}">${fmtSign(r.fund_overlay, 2, "")}</td>
            <td>${status}</td>
          </tr>`;
            },
          )
          .join("")}
      </tbody>`;
    }
  }

  // Static bundle: swap CSV download links to the exported data files
  if (window.WQ_STATIC_MODE) {
    const rtBtn = document.getElementById("btn-ai-retrain");
    if (rtBtn) rtBtn.style.display = "none";
  }
}

function initAiBotControls() {
  if (state.aiWired) return;
  state.aiWired = true;
  const rtBtn = document.getElementById("btn-ai-retrain");
  if (rtBtn) {
    rtBtn.addEventListener("click", async () => {
      if (window.WQ_STATIC_MODE) return;
      rtBtn.disabled = true;
      rtBtn.textContent = "Đang train AI…";
      try {
        const resp = await fetch("/api/ai-bot/retrain", { method: "POST" });
        const data = await resp.json();
        const st = (data && data.ai_train_status) || {};
        showToast(st.running ? "Đã khởi động retrain AI_5 Meta-Label (chạy nền ~30–90 giây)." : "AI đang train rồi.");
      } catch (err) {
        showToast(`Không khởi động được retrain: ${err.message || err}`);
      } finally {
        setTimeout(() => {
          rtBtn.disabled = false;
          rtBtn.textContent = "Train lại AI ngay";
          loadAiBotData();
        }, 2500);
      }
    });
  }
}


// ============================================================
// BOT LIVE (W1C-LIVE-MDU-V1) — Tab 6: Market-Driven Universe live trading (shadow)
// ============================================================
const lmState = { wired: false, data: null, uni: "A", arm: "A", timer: null, rulesOpen: false, loading: false };

function lmChip(chk, code) {
  if (!chk) return `<span class="badge" title="Chưa đánh giá">${code}</span>`;
  const cls = chk.pass ? "badge-pass" : "badge-fail";
  return `<span class="badge ${cls}" title="${escHtml(chk.detail || "")}">${code}</span>`;
}

function lmGateBadge(st) {
  if (st === "PASS") return '<span class="badge badge-pass">ĐẠT</span>';
  if (st === "FAIL") return '<span class="badge badge-fail">KHÔNG ĐẠT</span>';
  return '<span class="badge badge-warn">CHỜ ĐỦ MẪU</span>';
}

function lmPct(v, dec = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const n = Number(v);
  return `<span class="${n >= 0 ? "pos" : "neg"}">${fmtSign(n, dec)}</span>`;
}

function renderLiveMdu(d) {
  if (!d) return;
  lmState.data = d;
  const phase = document.getElementById("lm-phase-badge");
  if (phase) phase.textContent = `${d.session_phase || "--"} • ${String(d.now_ict || "").slice(11, 16)}`;
  const stb = document.getElementById("lm-status-badge");
  if (stb) {
    stb.textContent = d.enabled ? (d.stale ? "DỮ LIỆU TREO" : (d.status_note || "--")) : "BOT ĐANG TẮT";
    stb.className = "badge " + (!d.enabled ? "badge-fail" : (d.stale ? "badge-fail" : "badge-info"));
  }
  const chkEn = document.getElementById("lm-chk-enabled");
  if (chkEn) chkEn.checked = Boolean(d.enabled);
  const sub = document.getElementById("lm-subtitle");
  if (sub) {
    const start = d.start_date ? ` • Theo dõi từ ${d.start_date}` : " • Bắt đầu từ phiên giao dịch hôm nay";
    sub.textContent = `${d.strategy_version} • Hàng Thị trường (MDU-A): đánh cả Live 09:30–14:25 & ATC (100% vốn) • Hàng Ngoài MDU (Lái): chỉ đánh ATC Thận trọng (50% vốn)${start}`;
  }

  // KPI grid
  const A = (d.arms && d.arms.A) || {}, B = (d.arms && d.arms.B) || {};
  const sa = A.summary || {}, sb = B.summary || {};
  const base = d.baseline_w1c || {};
  const rec = d.recorder || {};
  const g = (d.gate && d.gate.progress) || {};
  const kpi = document.getElementById("lm-kpi-grid");
  if (kpi) {
    kpi.innerHTML = `
      <div class="kpi-card"><div class="kpi-label">Nhánh A • 100% Live</div><div class="kpi-value mono">${fmtVndMillions(sa.nav_vnd)}</div><div class="kpi-sub">${lmPct(sa.return_pct)} • ${sa.open_count || 0} mã • MaxDD ${fmtNum(sa.max_dd_pct, 2)}%</div></div>
      <div class="kpi-card"><div class="kpi-label">Nhánh B • 50% Live + 50% ATC</div><div class="kpi-value mono">${fmtVndMillions(sb.nav_vnd)}</div><div class="kpi-sub">${lmPct(sb.return_pct)} • ${sb.open_count || 0} mã • MaxDD ${fmtNum(sb.max_dd_pct, 2)}%</div></div>
      <div class="kpi-card"><div class="kpi-label">Đối chứng Bot W1c (ATC) cùng kỳ</div><div class="kpi-value mono">${base.available ? lmPct(base.return_pct) : "--"}</div><div class="kpi-sub">VN-Index ${base.available ? lmPct(base.vnindex_return_pct) : "--"} • từ ${escHtml(base.start_date || d.start_date || "--")}</div></div>
      <div class="kpi-card"><div class="kpi-label">Dữ liệu trong phiên hôm nay</div><div class="kpi-value mono">${fmtInt(rec.snapshots_today || 0)} lần ghi</div><div class="kpi-sub">${fmtInt(rec.codes_tracked || 0)} mã • ${escHtml(rec.first_ts || "--")} → ${escHtml(rec.last_ts || "--")}</div></div>
      <div class="kpi-card"><div class="kpi-label">Tiến độ kiểm định</div><div class="kpi-value mono">${g.sessions || 0}/${g.sessions_need || 40} phiên</div><div class="kpi-sub">Mua Live ${g.buy_signals || 0}/${g.buy_need || 30} • Mua ATC ${g.atc_buy_signals || 0} • Bán Live ${g.sell_signals || 0}/${g.sell_need || 20}</div></div>`;
  }

  // Gate
  const gate = d.gate || {};
  const gDec = document.getElementById("lm-gate-decision");
  if (gDec) gDec.textContent = gate.decision || "--";
  const gT = document.getElementById("lm-gate-table");
  if (gT) {
    gT.innerHTML = `<thead><tr><th>Mã</th><th>Tiêu chí</th><th>Hiện tại</th><th>Ngưỡng đạt</th><th>Số mẫu</th><th>Trạng thái</th></tr></thead><tbody>${(gate.items || []).map((it) => `
      <tr><td class="mono"><strong>${escHtml(it.code)}</strong></td><td>${escHtml(it.title)}</td><td class="mono">${escHtml(it.value)}</td><td style="font-size:12px;">${escHtml(it.target)}</td><td class="mono">${fmtInt(it.n)}</td><td>${lmGateBadge(it.status)}</td></tr>`).join("")}</tbody>`;
  }

  // Watchlist
  const wl = d.watchlist || {};
  const wNote = document.getElementById("lm-watch-note");
  if (wNote) wNote.textContent = `${wl.date || "--"} • ${wl.note || "Watchlist sẽ được lập trước giờ mở cửa từ kết quả Bot V8+ phiên trước."}${wl.regime ? ` • Thị trường ${wl.regime} (điểm tối thiểu ${wl.min_score})` : ""}`;
  const mk = d.market || {};
  const mNote = document.getElementById("lm-market-note");
  if (mNote) mNote.textContent = mk.breadth !== undefined ? `Độ rộng ${fmtNum(mk.breadth, 0)}% tăng (${mk.advancers}↑/${mk.decliners}↓) • Chỉ số đại diện ${fmtSign(mk.mkt_chg_pct, 2)}` : "Chưa có dữ liệu thị trường trong phiên";
  const wT = document.getElementById("lm-watch-table");
  if (wT) {
    const items = wl.items || [];
    if (!items.length) {
      wT.innerHTML = `<tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Chưa có mã nào trong watchlist hôm nay.</td></tr></tbody>`;
    } else {
      wT.innerHTML = `<thead><tr><th>Mã</th><th>Chế độ đánh</th><th>Điểm V8+ / MDU</th><th>Pivot • SL • TP</th><th>Giá Live</th><th>Tốc độ KL</th><th>Mua CĐ 15p / phiên</th><th>Điều kiện Live (B1–B8) / ATC (A1–A6)</th><th>Trạng thái</th></tr></thead><tbody>${items.map((w) => {
        const ev = w.eval || {};
        const cls = w.mdu_cls || "-";
        const modeBadge = cls === "A"
          ? '<span class="badge badge-pass" title="Cổ phiếu thị trường thanh khoản lớn: Mua &amp; Bán cả Live lẫn ATC (100% slot)">Thị trường • Live + ATC</span>'
          : (cls === "B"
            ? '<span class="badge badge-info" title="Bán-thị-trường: Mua chuẩn tại ATC (100% slot), Bán được cả Live lẫn ATC">MDU-B • Mua ATC 100%</span>'
            : '<span class="badge badge-warn" title="Ngoài MDU (có yếu tố lái/mỏng hơn): Cấm mua Live, chỉ xét ATC Thận trọng (50% vốn, đóng nến >=70%)">Thận trọng • ATC 50%</span>');
        let chips = "";
        if (cls === "A") {
          const ch = ev.checks || {};
          chips = ["B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8"].map((k) => lmChip(ch[k], k)).join(" ");
        } else if (ev.atc && ev.atc.checks) {
          const ach = ev.atc.checks;
          chips = ["A1", "A2", "A3", "A4", "A5", "A6"].map((k) => lmChip(ach[k], k)).join(" ");
        } else {
          chips = `<span style="font-size:12px;color:var(--text-muted);">${cls === "B" ? "Chờ 14:30 xét A1–A6 (KL ≥1.2x, nến ≥50%)" : "Chờ 14:30 xét Thận trọng A1–A6 (KL ≥1.5x, nến ≥70%, BU ≥55%)"}</span>`;
        }
        let stTxt = '<span class="badge">Chờ phiên</span>';
        if (ev.atc && ev.atc.ok) stTxt = '<span class="badge badge-pass">ĐẠT MUA ATC</span>';
        else if (cls !== "A") stTxt = `<span class="badge badge-warn" title="${escHtml(ev.blocked || "")}">Canh ATC 14:30</span>`;
        else if (ev.blocked) stTxt = `<span class="badge badge-warn" title="${escHtml(ev.blocked)}">Khóa Live (Chờ ATC)</span>`;
        else if (ev.ok) stTxt = '<span class="badge badge-pass">ĐỦ ĐIỀU KIỆN MUA LIVE</span>';
        else if (ev.ts) stTxt = `<span class="badge badge-info">Canh Live + ATC (${escHtml(ev.ts)})</span>`;
        return `<tr>
          <td><span class="paper-code-link mono" data-code="${escHtml(w.code)}">${escHtml(w.code)}</span><div style="font-size:12px;color:var(--text-muted);">${escHtml(w.sector)} • GĐ${w.stage} ${escHtml(w.phase || "")}</div></td>
          <td>${modeBadge}</td>
          <td class="mono">${fmtNum(w.score, 1)} / ${fmtNum(w.mdu_score, 1)}</td>
          <td class="mono" style="font-size:12px;"><strong>${fmtNum(w.pivot, 2)}</strong> • <span class="neg">${fmtNum(w.stop, 2)}</span> • <span class="pos">${fmtNum(w.target, 2)}</span><div style="color:var(--text-muted);">Hôm qua ${fmtNum(w.prev_close, 2)} (${fmtSign(w.dist_pct, 1)})</div></td>
          <td class="mono">${ev.price ? fmtNum(ev.price, 2) : "--"}<div style="font-size:12px;">${ev.chg_pct !== null && ev.chg_pct !== undefined ? lmPct(ev.chg_pct) : ""}</div></td>
          <td class="mono">${ev.vol_pace !== undefined && ev.vol_pace !== null ? fmtNum(ev.vol_pace, 2) + "x" : "--"}</td>
          <td class="mono">${ev.bu_15m !== undefined && ev.bu_15m !== null ? `${fmtNum(ev.bu_15m, 0)}% / ${fmtNum(ev.bu_cum, 0)}%` : "--"}</td>
          <td style="white-space:normal;min-width:220px;">${chips}</td>
          <td>${stTxt}</td>
        </tr>`;
      }).join("")}</tbody>`;
    }
  }

  // Today signals
  const sT = document.getElementById("lm-signals-table");
  if (sT) {
    const sigs = d.today_signals || [];
    if (!sigs.length) {
      sT.innerHTML = `<tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Chưa có tín hiệu nào hôm nay.</td></tr></tbody>`;
    } else {
      const fillTxt = (f) => !f ? "--" : (f.filled ? `${fmtInt(f.shares)} cp @ ${fmtNum(f.price, 2)}${f.topup_pending ? ` <span style="color:var(--text-muted);">(+${fmtInt(f.topup_pending)} chờ ATC)</span>` : ""}${f.pnl_pct !== undefined ? ` • ${lmPct(f.pnl_pct)}` : ""}` : `<span style="color:var(--text-muted);">${escHtml(f.note || "Bỏ qua")}</span>`);
      sT.innerHTML = `<thead><tr><th>Giờ</th><th>Mã</th><th>Loại</th><th>Giá khớp</th><th>Nhánh A</th><th>Nhánh B</th><th>Giá ATC</th><th>Hơn/kém ATC</th></tr></thead><tbody>${sigs.map((s) => {
        let buyLbl = "MUA ATC";
        if (s.tier === "LIVE") buyLbl = "MUA LIVE (MDU-A)";
        else if (s.tier === "ATC_MDU") buyLbl = "MUA ATC (MDU 100%)";
        else if (s.tier === "ATC_CAUTIOUS") buyLbl = "MUA ATC (THẬN TRỌNG 50%)";
        const sideB = s.side === "BUY" ? `<span class="badge ${s.tier === "ATC_CAUTIOUS" ? "badge-warn" : "badge-pass"}">${buyLbl}</span>` : `<span class="badge badge-fail">BÁN ${s.tier === "LIVE" ? "LIVE" : "ATC"}</span>`;
        return `<tr><td class="mono">${escHtml(s.time)}</td><td><span class="paper-code-link mono" data-code="${escHtml(s.code)}">${escHtml(s.code)}</span></td>
          <td>${sideB}<div style="font-size:12px;color:var(--text-muted);">${escHtml(s.rule)}</div></td>
          <td class="mono">${fmtNum(s.fill_price, 2)}</td><td class="mono" style="font-size:12px;">${fillTxt((s.fills || {}).A)}</td><td class="mono" style="font-size:12px;">${fillTxt((s.fills || {}).B)}</td>
          <td class="mono">${s.atc_px ? fmtNum(s.atc_px, 2) : "--"}</td><td class="mono">${s.edge_pct !== null && s.edge_pct !== undefined ? lmPct(s.edge_pct) : "--"}</td></tr>`;
      }).join("")}</tbody>`;
    }
  }

  // Positions
  const pT = document.getElementById("lm-positions-table");
  if (pT) {
    const rows = [];
    ["A", "B"].forEach((k) => (((d.arms || {})[k] || {}).open_positions || []).forEach((p) => rows.push({ arm: k, ...p })));
    if (!rows.length) {
      pT.innerHTML = `<tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Cả 2 nhánh đang 100% tiền mặt.</td></tr></tbody>`;
    } else {
      pT.innerHTML = `<thead><tr><th>Nhánh</th><th>Mã</th><th>Khối lượng</th><th>Giá vốn → Hiện tại</th><th>Lãi/Lỗ</th><th>Ngưỡng thoát</th><th>T+</th><th>Theo dõi</th></tr></thead><tbody>${rows.map((p) => {
        const w = p.exit_watch;
        const watchTxt = w ? `<span class="badge ${w.tier === "LIVE" ? "badge-fail" : "badge-warn"}">${escHtml(w.rule)}</span> <span style="font-size:12px;">${escHtml(w.reason || "")}</span>` : '<span style="color:var(--text-muted);font-size:12px;">Giữ</span>';
        return `<tr><td class="mono">${p.arm}</td><td><span class="paper-code-link mono" data-code="${escHtml(p.code)}">${escHtml(p.code)}</span><div style="font-size:12px;color:var(--text-muted);">Mua ${escHtml(p.entry_date)} ${escHtml(p.entry_time || "")}</div></td>
          <td class="mono">${fmtInt(p.shares)}${p.pending_topup_shares ? `<div style="font-size:12px;color:var(--text-muted);">+${fmtInt(p.pending_topup_shares)} chờ ATC</div>` : ""}</td>
          <td class="mono">${fmtNum(p.entry_price, 2)} → ${fmtNum(p.last_price, 2)}</td><td class="mono">${lmPct(p.ret_pct)}</td>
          <td class="mono" style="font-size:12px;">${fmtNum(p.exit_level, 2)} <span style="color:var(--text-muted);">${escHtml(p.exit_rule)}</span><div>TP ${fmtNum(p.target_price, 2)}${p.partial_tp_taken ? " (đã chốt 70%)" : ""}</div></td>
          <td>${p.sellable_now ? '<span class="badge badge-pass">Đủ T+</span>' : `<span class="badge badge-warn">Về ${escHtml(p.unlock_date)} 13:00</span>`}</td>
          <td style="white-space:normal;max-width:280px;">${watchTxt}</td></tr>`;
      }).join("")}</tbody>`;
    }
  }

  renderLiveMduUniverse();
  renderLiveMduHistory();

  // Rules
  const rb = document.getElementById("lm-rules-body");
  const r = d.rules || {};
  if (rb && r.strategy_version) {
    rb.innerHTML = `
      <div class="flat-rule-pane"><h3>Phân tầng Chiều MUA (Live + ATC)</h3><ul>
        <li><strong>Nhóm Thị trường (MDU-A ≥ ${r.mdu_a_enter}đ): Đánh cả Live (09:30–14:25) &amp; ATC (100% vốn = 25% NAV/slot)</strong> — Nếu trong phiên đủ B1–B8 thì Mua Live ngay lấy giá sớm; nếu cuối phiên mới nổ đạt chuẩn A1–A6 (KL ≥ ${r.atc_mdu_min_vol_ratio}x, nến đóng ≥ ${fmtNum((r.atc_mdu_min_close_pos || 0.5) * 100, 0)}%, BU ≥ ${r.atc_mdu_min_bu_cum}%) thì Mua tại ATC.</li>
        <li><strong>Nhóm Bán-Thị-Trường (MDU-B ${r.mdu_b_min}–${r.mdu_a_enter}đ): Mua chuẩn tại ATC (100% vốn)</strong>, được quyền Bán Live sớm khi phân phối xác nhận.</li>
        <li><strong>Nhóm Ngoài MDU / Có Lái (GTGD ≥ ${fmtNum((r.atc_min_adtv20_vnd || 10e9) / 1e9, 0)} tỷ, 0% bo cung cứng): Chế độ THẬN TRỌNG</strong> — <strong>Cấm tuyệt đối mua Live</strong>; chỉ mua tại 14:30 ATC khi Điểm V8+ cao hơn +${r.atc_lai_score_bonus || 3}đ, nến đóng đặc sát đỉnh ≥ ${fmtNum((r.atc_lai_min_close_pos || 0.7) * 100, 0)}%, KL ≥ ${r.atc_lai_min_vol_ratio}x TB20, BU ≥ ${r.atc_lai_min_bu_cum}%, Độ rộng TT ≥ ${r.atc_lai_min_breadth}%, <strong>chỉ đi 50% vốn (12.5% NAV)</strong>, tối đa giữ ${r.atc_lai_max_positions || 2} mã ngoài MDU.</li>
        <li>Điều kiện Mua Live B1–B8 (riêng MDU-A): B1 vượt pivot +${fmtNum(r.b1_min_above_pivot * 100, 1)}%..+${fmtNum(r.b1_max_above_pivot * 100, 0)}% • B2 tăng ≤ ${fmtNum(r.b2_max_day_chg * 100, 1)}% • B3 giữ ≥ ${r.b3_min_bars_above} nến 5p • B4 tốc độ KL ≥ ${r.b4_min_vol_pace}x • B5 BU ≥ ${r.b5_min_bu_15m}% / ${r.b5_min_bu_cum}% • B6 giá ≥ VWAP • B7 độ rộng ≥ ${r.b7_min_breadth}% • B8 sáng độ rộng ≥ ${r.b8_min_breadth}%</li>
        <li>Giới hạn mỗi ngày: tối đa ${r.max_new_buys_per_day} lệnh Mua Live + tối đa ${r.max_atc_buys_per_day || 2} lệnh Mua ATC (trong đó tối đa ${r.atc_lai_max_buys_per_day || 1} mã Ngoài MDU), 1 mã/ngành/ngày, tối đa ${r.max_positions} vị thế/nhánh.</li>
      </ul></div>
      <div class="flat-rule-pane"><h3>Phân tầng Chiều BÁN (Live + ATC)</h3><ul>
        <li>Hàng về T+2 lúc 13:00 mới được bán.</li>
        <li><strong>Mọi nhóm (kể cả hàng Lái):</strong> Bán Live ngay lập tức khi chạm mục tiêu chốt lời ${fmtNum(r.partial_tp_ratio * 100, 0)}% (≥ +${fmtNum(r.min_target_pct * 100, 1)}% hoặc chạm Trần) để tránh kéo xả cụt đầu, hoặc khi chạm Cắt khẩn −${fmtNum(r.emergency_stop_pct * 100, 1)}% / Sát sàn ${fmtNum(r.anti_floor_buffer_pct * 100, 1)}%.</li>
        <li><strong>Riêng hàng Thị trường (MDU-A &amp; MDU-B):</strong> Khi thủng SL / Hòa vốn / Trailing trong phiên mà đủ bộ phân phối xác nhận S1–S4 (≥ ${r.s1_min_bars_below} nến 5p, Bán chủ động ≥ ${r.s2_min_sd_15m}%, Tốc độ KL ≥ ${r.s3_min_vol_pace}x, TT hoặc sức mạnh ngành yếu) → <strong>Bán thoát Live ngay trước khi cả thị trường xả ATC</strong>.</li>
        <li><strong>Riêng hàng Ngoài MDU (Lái):</strong> Khi nhúng thủng SL/Trailing trong phiên → <strong>Không bán non Live (chống lái đạp rũ chiều)</strong>, bắt buộc chờ đóng cửa ATC xác nhận gãy thật mới cắt.</li>
        <li>Cơ cấu vốn tại ATC: giữ ≥ ${r.time_stop_bars} phiên mà lãi &lt; ${fmtNum(r.time_stop_min_ret * 100, 0)}% • chờ ${r.cooldown_days} phiên mới mua lại • SSI treo &gt; ${fmtNum(r.stale_after_sec / 60, 0)} phút → đóng băng tín hiệu.</li>
      </ul></div>`;
  }
}

function renderLiveMduUniverse() {
  const d = lmState.data;
  if (!d) return;
  const u = d.universe || {};
  const note = document.getElementById("lm-universe-note");
  const c = u.counts || {};
  if (note) note.textContent = u.week_key ? `Tuần ${u.week_key} • dữ liệu tới ${u.as_of} • MDU-A ${c.A || 0} mã • MDU-B ${c.B || 0} mã • bị loại ${c["-"] || 0} mã${u.built_at_ict ? ` • tính lúc ${u.built_at_ict}` : ""}` : "Rổ MDU sẽ được tính tự động trước phiên giao dịch kế tiếp (hoặc bấm \"Tính lại rổ MDU\").";
  document.querySelectorAll("#lm-universe-chips .chip").forEach((ch) => ch.classList.toggle("active", ch.dataset.lmUni === lmState.uni));
  const list = lmState.uni === "A" ? (u.mdu_a || []) : (lmState.uni === "B" ? (u.mdu_b || []) : (u.rest_top || []));
  const t = document.getElementById("lm-universe-table");
  if (!t) return;
  if (!list.length) {
    t.innerHTML = `<tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Chưa có dữ liệu.</td></tr></tbody>`;
    return;
  }
  const bar = (v, max) => `<div title="${fmtNum(v, 1)}/${max}" style="display:flex;align-items:center;gap:4px;"><div style="width:44px;height:6px;border-radius:3px;background:var(--border-subtle,#333);overflow:hidden;"><div style="width:${Math.max(0, Math.min(100, (Number(v) / max) * 100))}%;height:100%;background:var(--accent);"></div></div><span class="mono" style="font-size:11px;">${fmtNum(v, 1)}</span></div>`;
  t.innerHTML = `<thead><tr><th>Mã</th><th>Điểm MDU</th><th>Thanh khoản (25)</th><th>Tự nhiên (15)</th><th>Tổ chức (15)</th><th>Đóng cửa sạch (15)</th><th>Đồng pha (15)</th><th>Ít bẫy (15)</th><th>GTGD TB20</th><th>Cổng trượt</th></tr></thead><tbody>${list.map((x) => `
    <tr><td><span class="paper-code-link mono" data-code="${escHtml(x.code)}">${escHtml(x.code)}</span><div style="font-size:12px;color:var(--text-muted);">${escHtml(x.sector)}</div></td>
    <td class="mono"><strong>${fmtNum(x.score, 1)}</strong> <span class="badge ${x.cls === "A" ? "badge-pass" : (x.cls === "B" ? "badge-info" : "")}">${x.cls === "-" ? "Loại" : "MDU-" + x.cls}</span></td>
    <td>${bar(x.c1, 25)}</td><td>${bar(x.c2, 15)}</td><td>${bar(x.c3, 15)}</td><td>${bar(x.c4, 15)}</td><td>${bar(x.c5, 15)}</td><td>${bar(x.c6, 15)}</td>
    <td class="mono">${fmtNum(x.adtv20_bn, 1)} tỷ</td><td style="font-size:12px;">${(x.gates_failed || []).map((g) => `<span class="badge badge-fail">${escHtml(g)}</span>`).join(" ") || "--"}</td></tr>`).join("")}</tbody>`;
}

function renderLiveMduHistory() {
  const d = lmState.data;
  if (!d) return;
  document.querySelectorAll("#lm-history-chips .chip").forEach((ch) => ch.classList.toggle("active", ch.dataset.lmArm === lmState.arm));
  const arm = (d.arms || {})[lmState.arm] || {};
  const cT = document.getElementById("lm-closed-table");
  if (cT) {
    const closed = arm.closed_trades || [];
    cT.innerHTML = !closed.length
      ? `<tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Chưa có lệnh bán nào.</td></tr></tbody>`
      : `<thead><tr><th>Mã</th><th>Mua</th><th>Bán</th><th>Khối lượng</th><th>Giá mua → bán</th><th>Lãi/Lỗ</th><th>Quy tắc</th><th>Lý do</th></tr></thead><tbody>${closed.map((t) => `
        <tr><td class="mono">${escHtml(t.code)}</td><td class="mono" style="font-size:12px;">${escHtml(t.entry_date)} ${escHtml(t.entry_time || "")}</td><td class="mono" style="font-size:12px;">${escHtml(t.exit_date)} ${escHtml(t.exit_time || "")}</td>
        <td class="mono">${fmtInt(t.shares)}${t.partial ? " (1 phần)" : ""}</td><td class="mono">${fmtNum(t.entry_price, 2)} → ${fmtNum(t.exit_price, 2)}</td><td class="mono">${lmPct(t.net_pnl_pct)}<div style="font-size:12px;">${fmtSignedVndMillions(t.net_pnl_vnd)}</div></td>
        <td><span class="badge ${t.tier === "LIVE" ? "badge-fail" : "badge-info"}">${escHtml(t.tier)}</span> <span style="font-size:12px;">${escHtml(t.rule)}</span></td><td style="font-size:12px;white-space:normal;max-width:300px;">${escHtml(t.reason)}</td></tr>`).join("")}</tbody>`;
  }
  const lT = document.getElementById("lm-log-table");
  if (lT) {
    const logs = arm.action_log || [];
    lT.innerHTML = !logs.length
      ? `<tbody><tr><td style="padding:12px;text-align:center;color:var(--text-muted);">Nhật ký trống.</td></tr></tbody>`
      : `<thead><tr><th>Ngày giờ</th><th>Hành động</th><th>Mã</th><th>Khối lượng @ Giá</th><th>Giá trị</th><th>Ghi chú</th></tr></thead><tbody>${logs.map((a) => `
        <tr><td class="mono" style="font-size:12px;">${escHtml(a.date)} ${escHtml(a.time || "")}</td><td><span class="badge ${a.action === "BUY" ? "badge-pass" : (a.action === "SELL" ? "badge-fail" : "")}">${escHtml(a.action)}</span> <span style="font-size:11px;">${escHtml(a.tier || "")}</span></td>
        <td class="mono">${escHtml(a.code)}</td><td class="mono">${fmtInt(a.shares)} @ ${fmtNum(a.price, 2)}</td><td class="mono">${fmtVndMillions(a.value_vnd)}${a.pnl_pct !== undefined ? ` • ${lmPct(a.pnl_pct)}` : ""}</td><td style="font-size:12px;white-space:normal;max-width:340px;">${escHtml(a.reason || "")}</td></tr>`).join("")}</tbody>`;
  }
}

async function loadLiveMduTab(silent = false) {
  initLiveMduControls();
  if (window.WQ_STATIC_MODE) {
    const kpi = document.getElementById("lm-kpi-grid");
    if (kpi) kpi.innerHTML = `<div class="kpi-card"><div class="kpi-label">Bot Live</div><div class="kpi-sub">Bot Live chỉ chạy trên Web Local (start_local_web.bat) vì cần ghi dữ liệu bảng giá trong phiên.</div></div>`;
    return;
  }
  if (lmState.loading) return;
  lmState.loading = true;
  try {
    const resp = await fetch("/api/live-bot", { cache: "no-store" });
    if (!resp.ok) throw new Error(resp.status === 404 ? "Cần khởi động lại Web Local để nạp Bot Live" : `HTTP ${resp.status}`);
    renderLiveMdu(await resp.json());
  } catch (err) {
    if (!silent) showToast(`Chưa tải được Bot Live: ${err.message || err}`);
  } finally {
    lmState.loading = false;
  }
  if (!lmState.timer) {
    lmState.timer = setInterval(() => {
      if (state.activeTab === "live-mdu" && !document.hidden) loadLiveMduTab(true);
    }, 20000);
  }
}

function initLiveMduControls() {
  if (lmState.wired) return;
  lmState.wired = true;
  document.getElementById("btn-lm-refresh")?.addEventListener("click", () => loadLiveMduTab());
  document.getElementById("btn-lm-rebuild")?.addEventListener("click", async (ev) => {
    if (window.WQ_STATIC_MODE) return;
    const btn = ev.currentTarget;
    btn.disabled = true;
    btn.textContent = "Đang tính...";
    try {
      const resp = await fetch("/api/live-bot/rebuild-universe", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
      showToast(`Đã tính lại rổ MDU: ${(data.counts || {}).A || 0} mã MDU-A, ${(data.counts || {}).B || 0} mã MDU-B.`);
      await loadLiveMduTab(true);
    } catch (err) {
      showToast(`Lỗi tính rổ MDU: ${err.message || err}`, 6000, { isError: true });
    } finally {
      btn.disabled = false;
      btn.textContent = "Tính lại rổ MDU";
    }
  });
  document.getElementById("lm-chk-enabled")?.addEventListener("change", async (ev) => {
    try {
      await fetch("/api/live-bot/toggle", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: ev.target.checked }) });
      showToast(ev.target.checked ? "Đã BẬT Bot Live." : "Đã TẮT Bot Live.");
      loadLiveMduTab(true);
    } catch (err) {
      showToast(`Lỗi: ${err.message || err}`, 5000, { isError: true });
    }
  });
  const tgChk = document.getElementById("lm-chk-telegram");
  if (tgChk && !window.WQ_STATIC_MODE) {
    fetch("/api/telegram/status", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).then((st) => {
      if (st) tgChk.checked = st.auto_live_mdu_alerts !== false;
    }).catch(() => {});
    tgChk.addEventListener("change", async () => {
      try {
        const resp = await fetch("/api/telegram/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ auto_live_mdu_alerts: tgChk.checked }) });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        showToast(tgChk.checked ? "Bot Live sẽ báo lệnh khớp qua Telegram." : "Đã tắt báo Telegram của Bot Live.");
      } catch (err) {
        showToast(`Lỗi cấu hình Telegram: ${err.message || err}`, 5000, { isError: true });
      }
    });
  }
  document.querySelectorAll("#lm-universe-chips .chip").forEach((ch) => ch.addEventListener("click", () => { lmState.uni = ch.dataset.lmUni; renderLiveMduUniverse(); }));
  document.querySelectorAll("#lm-history-chips .chip").forEach((ch) => ch.addEventListener("click", () => { lmState.arm = ch.dataset.lmArm; renderLiveMduHistory(); }));
  const rulesBtn = document.getElementById("btn-lm-rules");
  document.getElementById("lm-rules-header")?.addEventListener("click", () => {
    lmState.rulesOpen = !lmState.rulesOpen;
    const body = document.getElementById("lm-rules-body");
    if (body) body.style.display = lmState.rulesOpen ? "" : "none";
    if (rulesBtn) { rulesBtn.textContent = lmState.rulesOpen ? "Ẩn quy tắc" : "Xem quy tắc"; rulesBtn.setAttribute("aria-expanded", String(lmState.rulesOpen)); }
  });
  document.getElementById("tab-live-mdu")?.addEventListener("click", (ev) => {
    const link = ev.target.closest(".paper-code-link");
    if (link && link.dataset.code && typeof openStockFromPaper === "function") openStockFromPaper(link.dataset.code);
  });
}