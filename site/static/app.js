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
};

function withCacheBust(url) {
  if (!window.WQ_STATIC_MODE) return url;
  const v = window.WQ_BUILD_VERSION || String(Date.now());
  return `${url}${url.includes("?") ? "&" : "?"}v=${encodeURIComponent(v)}`;
}

function showToast(msg, duration = 3400) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.remove("show"), duration);
}

function fmtNum(v, dec = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  return Number(v).toFixed(dec);
}

function fmtSign(v, dec = 2, suffix = "%") {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const n = Number(v);
  return `${n >= 0 ? "+" : ""}${n.toFixed(dec)}${suffix}`;
}

function stageBadgeInfo(stageOrKey) {
  if (stageOrKey === 2 || stageOrKey === "STAGE_2_MARKUP") {
    return { short: "GĐ 2", text: "GĐ 2: Đẩy giá", cls: "badge-gd-2", scoreLabel: "Điểm Đẩy giá" };
  }
  if (stageOrKey === 3 || stageOrKey === "STAGE_3_DISTRIBUTION") {
    return { short: "GĐ 3", text: "GĐ 3: Phân phối", cls: "badge-gd-3", scoreLabel: "Rủi ro Phân phối" };
  }
  if (stageOrKey === 4 || stageOrKey === "STAGE_4_MARKDOWN") {
    return { short: "GĐ 4", text: "GĐ 4: Đè giá", cls: "badge-gd-4", scoreLabel: "Rủi ro Đè giá" };
  }
  return { short: "GĐ 1", text: "GĐ 1: Tích lũy", cls: "badge-gd-1", scoreLabel: "Điểm Tích lũy" };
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

function scoreClass(score) {
  if (score >= 75) return "score-high";
  if (score >= 65) return "score-mid";
  return "score-low";
}

function isMobileViewport() {
  return window.innerWidth <= 768;
}

function applyTabLayout(target) {
  const buttons = document.querySelectorAll(".tab-btn");
  buttons.forEach((b) => b.classList.toggle("active", b.dataset.tab === target));

  const screenerPane = document.getElementById("tab-screener");
  const mktPane = document.getElementById("tab-market");
  const btPane = document.getElementById("tab-backtest");
  const paperPane = document.getElementById("tab-paper");
  if (paperPane) paperPane.classList.remove("active");
  const w1cPane = document.getElementById("tab-w1c-advise");
  if (w1cPane) w1cPane.classList.remove("active");
  const splitEl = document.getElementById("workspace-split");
  const screenerPanel = document.getElementById("screener-panel");
  const detailPanel = document.getElementById("detail-panel");
  const kpiGrid = document.getElementById("kpi-grid");

  screenerPane.classList.remove("active");
  mktPane.classList.remove("active");
  btPane.classList.remove("active");

  if (target === "screener") {
    screenerPane.classList.add("active");
    state.expandedChart = false;
    screenerPanel.style.display = "";
    kpiGrid.style.display = "";
    detailPanel.style.display = isMobileViewport() ? "none" : "";
    splitEl.style.gridTemplateColumns = "";
    document.getElementById("main-chart-wrap").classList.remove("tall");
    document.getElementById("btn-toggle-expand").textContent = "Mở rộng biểu đồ";
    setTimeout(resizeCharts, 40);
  } else if (target === "chart-full") {
    screenerPane.classList.add("active");
    state.expandedChart = true;
    screenerPanel.style.display = "none";
    kpiGrid.style.display = "none";
    detailPanel.style.display = "";
    splitEl.style.gridTemplateColumns = "1fr";
    document.getElementById("main-chart-wrap").classList.add("tall");
    document.getElementById("btn-toggle-expand").textContent = "Thu gọn 2 cột";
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

function createStockCharts() {
  const commonLayout = {
    background: { type: "solid", color: "#0a0f18" },
    textColor: "#94a3b8",
    fontFamily: '"JetBrains Mono", Consolas, monospace',
    fontSize: 11,
  };
  const commonGrid = {
    vertLines: { color: "rgba(35, 48, 68, 0.45)" },
    horzLines: { color: "rgba(35, 48, 68, 0.45)" },
  };

  const mainEl = document.getElementById("main-chart");
  const mainChart = LightweightCharts.createChart(mainEl, {
    layout: commonLayout,
    grid: commonGrid,
    handleScroll: { vertTouchDrag: false },
    crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
    rightPriceScale: { borderColor: "#233044", autoScale: true, scaleMargins: { top: 0.14, bottom: 0.08 } },
    timeScale: { borderColor: "#233044", timeVisible: true, rightOffset: 10 },
  });

  const candle = mainChart.addCandlestickSeries({
    upColor: "#10b981",
    downColor: "#ef4444",
    borderUpColor: "#10b981",
    borderDownColor: "#ef4444",
    wickUpColor: "#10b981",
    wickDownColor: "#ef4444",
  });
  const ma20 = mainChart.addLineSeries({ color: "#38bdf8", lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
  const ma50 = mainChart.addLineSeries({ color: "#f59e0b", lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
  const ma200 = mainChart.addLineSeries({ color: "#c084fc", lineWidth: 1.6, lineStyle: 2, priceLineVisible: false, lastValueVisible: false });

  // Volume subchart
  const volEl = document.getElementById("vol-chart");
  const volChart = LightweightCharts.createChart(volEl, {
    layout: commonLayout,
    grid: commonGrid,
    handleScroll: { vertTouchDrag: false },
    rightPriceScale: { borderColor: "#233044", scaleMargins: { top: 0.15, bottom: 0.02 } },
    timeScale: { borderColor: "#233044", visible: false, rightOffset: 10 },
  });
  const volHist = volChart.addHistogramSeries({ priceFormat: { type: "volume" }, priceLineVisible: false });
  const volMa20 = volChart.addLineSeries({ color: "#fbbf24", lineWidth: 1.3, priceLineVisible: false, lastValueVisible: false });

  // RS & Flows subchart
  const rsEl = document.getElementById("rs-flow-chart");
  const rsChart = LightweightCharts.createChart(rsEl, {
    layout: commonLayout,
    grid: commonGrid,
    handleScroll: { vertTouchDrag: false },
    rightPriceScale: { borderColor: "#233044", scaleMargins: { top: 0.18, bottom: 0.18 } },
    leftPriceScale: { visible: true, borderColor: "#233044", scaleMargins: { top: 0.18, bottom: 0.18 } },
    timeScale: { borderColor: "#233044", rightOffset: 10 },
  });
  const rsLine = rsChart.addLineSeries({ color: "#22d3ee", lineWidth: 1.8, priceScaleId: "right", priceLineVisible: false });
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
    document.getElementById("ohlc-readout").innerHTML = `
      <span>Ngày: <strong style="color:#f1f5f9">${bar.time}</strong></span>
      <span>O: <strong>${bar.open.toFixed(2)}</strong></span>
      <span>H: <strong>${bar.high.toFixed(2)}</strong></span>
      <span>L: <strong>${bar.low.toFixed(2)}</strong></span>
      <span>C: <strong>${bar.close.toFixed(2)}</strong> <span class="${chgCls}">(${fmtSign(bar.pct_change, 2)})</span></span>
      <span>Thực tế: <strong>${bar.raw_close.toFixed(2)}</strong></span>
      <span>Giai đoạn: ${phaseTxt}</span>
    `;
  });

  window.addEventListener("resize", resizeCharts);
  new ResizeObserver(resizeCharts).observe(document.getElementById("main-chart-wrap"));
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
        ctx.fillStyle = seg.border || "#64748b";
        ctx.fillRect(drawX1, 0, segW, 3);
      }

      // Left boundary divider
      if (x1 >= 0 && x1 <= plotW) {
        ctx.strokeStyle = seg.border || "#64748b";
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(x1, 0);
        ctx.lineTo(x1, plotH);
        ctx.stroke();
        ctx.setLineDash([]);
      }

      // Top phase pill banner (uniform Phase A..E codes)
      if (segW >= 20 && seg.phase !== "Pre-Base") {
        const shortName = seg.phase.replace("Phase ", "P.").replace(" (Failed)", "!");
        const labelText = segW >= 78 ? seg.phase.toUpperCase() : shortName.toUpperCase();
        ctx.font = '700 10.5px "JetBrains Mono", sans-serif';
        const textW = ctx.measureText(labelText).width;
        const boxW = Math.min(segW - 4, textW + 12);
        const boxX = drawX1 + (segW - boxW) / 2;
        ctx.fillStyle = "rgba(9, 13, 20, 0.88)";
        ctx.strokeStyle = seg.border || "#64748b";
        ctx.lineWidth = 1;
        ctx.beginPath();
        if (typeof ctx.roundRect === "function") {
          ctx.roundRect(boxX, 7, boxW, 19, 4);
        } else {
          ctx.rect(boxX, 7, boxW, 19);
        }
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = seg.border || "#e2e8f0";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(labelText, drawX1 + segW / 2, 16.5, boxW - 4);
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

    // Left-aligned structural price tags (avoids overlapping candles/LPS on the right)
    const yTarget = candle.priceToCoordinate(lv.target_low);
    const rawTags = [
      { price: lv.target_low, text: `▲ Mục tiêu ${lv.target_low}–${lv.target_high}`, color: "#06b6d4", yOverride: (yTarget !== null && yTarget < 34) ? 38 : null },
      { price: lv.resistance, text: `Kháng cự ${lv.resistance}`, color: "#f59e0b", yOverride: null },
      { price: lv.invalidation, text: `SL/Vô hiệu ${lv.invalidation}`, color: "#f43f5e", yOverride: null },
      { price: lv.support, text: `Hỗ trợ ${lv.support}`, color: "#10b981", yOverride: null },
    ];
    const tags = rawTags
      .map((t) => ({ ...t, y: t.yOverride !== null ? t.yOverride : candle.priceToCoordinate(t.price) }))
      .filter((t) => t.y !== null && t.y >= 32 && t.y <= plotH - 12)
      .sort((a, b) => a.y - b.y);

    let lastY = -999;
    ctx.font = '600 10.5px "JetBrains Mono", sans-serif';
    tags.forEach((t) => {
      const drawY = Math.max(t.y, lastY + 19);
      if (drawY > plotH - 10) return;
      lastY = drawY;
      const tw = ctx.measureText(t.text).width;
      ctx.fillStyle = "rgba(9, 13, 20, 0.85)";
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
    preBoBadge.style.display = "inline-block";
    preBoBadge.textContent = "PRE-BREAKOUT";
    preBoBadge.style.background = "var(--emerald-soft)";
    preBoBadge.style.color = "var(--emerald)";
  } else if (stageNum === 2 && cy.markup && cy.markup.is_continuation) {
    preBoBadge.style.display = "inline-block";
    preBoBadge.textContent = "CONTINUATION";
    preBoBadge.style.background = "var(--cyan-soft)";
    preBoBadge.style.color = "var(--cyan)";
  } else if (stageNum === 3 && cy.distribution_v4 && cy.distribution_v4.is_pre_breakdown) {
    preBoBadge.style.display = "inline-block";
    preBoBadge.textContent = "PRE-BREAKDOWN";
    preBoBadge.style.background = "rgba(249, 115, 22, 0.2)";
    preBoBadge.style.color = "#fb923c";
  } else if (stageNum === 4 && cy.markdown) {
    preBoBadge.style.display = "inline-block";
    if (cy.markdown.group_type === "LATE_MARKDOWN_WATCHLIST") {
      preBoBadge.textContent = "WATCHLIST KIỆT SỨC";
      preBoBadge.style.background = "rgba(168, 85, 247, 0.2)";
      preBoBadge.style.color = "#c084fc";
    } else {
      preBoBadge.textContent = "BLACKLIST ĐÈ GIÁ";
      preBoBadge.style.background = "var(--rose-soft)";
      preBoBadge.style.color = "var(--rose)";
    }
  } else {
    preBoBadge.style.display = "none";
  }

  const admBadge = document.getElementById("det-admin-badge");
  if (detail.admin_status && detail.admin_status !== "NRM") {
    admBadge.style.display = "inline-block";
    admBadge.textContent = `Cảnh báo sàn: ${detail.admin_status}`;
    admBadge.style.background = "var(--rose-soft)";
    admBadge.style.color = "var(--rose)";
  } else {
    admBadge.style.display = "none";
  }

  document.getElementById("det-name-sector").textContent =
    `${detail.company_name} • Ngành: ${detail.sector}${detail.sector_l3 ? " (" + detail.sector_l3 + ")" : ""}`;
  document.getElementById("det-price").textContent = `${fmtNum(detail.summary.raw_close)} đ`;
  const chg1 = detail.summary.pct_change_1d;
  const rs20 = detail.summary.rs_20d_pct;
  document.getElementById("det-chg-rs").innerHTML =
    `<span class="${chg1 >= 0 ? "pos" : "neg"}">1D: ${fmtSign(chg1)}</span> • ` +
    `<span class="${rs20 >= 0 ? "pos" : "neg"}">RS 20p: ${fmtSign(rs20)}</span>`;
  const scoreLblEl = document.getElementById("det-score-label");
  if (scoreLblEl) scoreLblEl.textContent = cyInfo.scoreLabel;
  const heroScore = cy.cycle_score !== undefined ? cy.cycle_score : detail.scores.total;
  document.getElementById("det-score").textContent = `${fmtNum(heroScore, 1)}/100`;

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
    state.priceLines.push(
      candle.createPriceLine({ price: lv.resistance, color: "#f59e0b", lineWidth: 1.5, lineStyle: 2, title: "" }),
      candle.createPriceLine({ price: lv.support, color: "#10b981", lineWidth: 1.5, lineStyle: 2, title: "" }),
      candle.createPriceLine({ price: lv.invalidation, color: "#f43f5e", lineWidth: 1.5, lineStyle: 1, title: "" }),
      candle.createPriceLine({ price: lv.target_low, color: "#06b6d4", lineWidth: 1, lineStyle: 3, title: "" })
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
  if (lookbackVal <= 260 && baseIdx !== undefined && ser.candles.length > 0 && lookbackVal === 260) {
    const fromIdx = Math.max(0, baseIdx - 32);
    const toIdx = ser.candles.length + 5;
    main.timeScale().setVisibleLogicalRange({ from: fromIdx, to: toIdx });
  } else if (window.WQ_STATIC_MODE && ser.candles.length > lookbackVal) {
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

  const basePrefix = stageNum === 2 ? "Hộp Tái tích lũy (GĐ 2)" : (stageNum === 3 ? "Hộp Phân phối (GĐ 3)" : (stageNum === 4 ? "Vùng Đè giá (GĐ 4)" : "Nền Tích lũy (GĐ 1)"));
  document.getElementById("det-base-meta").textContent = detail.levels.base_found
    ? `${basePrefix} ${detail.levels.base_window}p (${detail.levels.base_start_date}..${detail.levels.base_end_date}) • Biên độ ${detail.levels.base_width_pct}%`
    : "Chưa hình thành hộp cấu trúc rõ ràng";

  const guide = (cy.phase_guide) || {};
  [["leg-phase-a", "Phase A"], ["leg-phase-b", "Phase B"], ["leg-phase-c", "Phase C"], ["leg-phase-d", "Phase D"], ["leg-phase-e", "Phase E"]].forEach(([id, ph]) => {
    const el = document.getElementById(id);
    if (el) el.textContent = `${ph}: ${guide[ph] || ph}`;
  });

  // Dynamic 4-Stage 100-point Rubric (Bộ 1..Bộ 4) + mandatory sub-indicators
  const rubric = cy.stage_rubric || null;
  const rubricTitleEl = document.getElementById("det-rubric-title");
  if (rubricTitleEl) {
    rubricTitleEl.textContent = rubric ? rubric.rubric_title : "Bộ 1 — Thang 100 điểm Tích lũy (GĐ 1)";
  }
  document.getElementById("det-band-short").textContent = rubric ? rubric.band : detail.wyckoff.stage_label;

  const rubricBars = rubric && Array.isArray(rubric.bars)
    ? rubric.bars.map((b, i) => [`${i + 1}. ${b.label}`, b.val, b.max])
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
        <div style="margin-top:8px;padding-top:7px;border-top:1px dashed var(--border);">
          <div class="score-bar-head">
            <span style="color:#c084fc;font-weight:600;">Chỉ số phụ bắt buộc: Điểm Kiệt sức bán (chuẩn ≥ 70 chuyển GĐ 1)</span>
            <strong class="mono" style="color:${exVal >= 70 ? "var(--emerald)" : "#c084fc"};">${exVal.toFixed(1)}/100</strong>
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
    const subs = rubric && Array.isArray(rubric.sub_metrics)
      ? rubric.sub_metrics
      : [
          { label: "Rủi ro gãy nền", value: `${detail.scores.breakdown_risk}/100`, warn: detail.scores.breakdown_risk >= 45 },
          { label: "Rủi ro phân phối", value: `${detail.scores.distribution_risk}/100`, warn: detail.scores.distribution_risk >= 45 },
        ];
    footerEl.innerHTML = subs
      .map((s) => `<span>${s.label}: <strong class="mono ${s.warn ? "warn" : ""}">${s.value}</strong></span>`)
      .join("");
  }

  const crossEl = document.getElementById("det-cross-check-note");
  if (crossEl) {
    crossEl.textContent = rubric && rubric.cross_check ? rubric.cross_check : "";
    crossEl.style.display = rubric && rubric.cross_check ? "block" : "none";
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
      kvRow("Nhãn GĐ 2", mk.markup_label || "--", "", "font-size:11px;"),
      kvRow("Hỗ trợ / Hộp tái TL", mk.support_level, "mono pos"),
      kvRow("Kháng cự tiếp diễn", `${mk.resistance_level} (${fmtSign(mk.dist_to_resistance_pct)})`, "mono warn"),
      kvRow("Độ sâu chỉnh / KL", `${mk.pullback_depth_pct}% • ${mk.pullback_vol_contraction}x`, "mono"),
      kvRow("Mở rộng MA20 / MA50", `${fmtSign(mk.ext_ma20_pct)} / ${fmtSign(mk.ext_ma50_pct)}`, "mono"),
      kvRow("Trailing (Ch / 20 / 50)", `${mk.trailing_chandelier} / ${mk.trailing_ma20} / ${mk.trailing_ma50}`, "mono", "color:var(--cyan);"),
      kvRow("Vô hiệu hóa (SL%)", `${mk.invalidation_price} (-${mk.stop_dist_pct}%)`, "mono neg"),
      kvRow("Mục tiêu & R:R", `${mk.target_low} – ${mk.target_high} (${mk.expected_rr}x)`, "mono", "color:var(--cyan);"),
    ].join("");
    document.getElementById("det-confirm-rule").innerHTML =
      `<strong>Điều kiện tiếp diễn:</strong> Ưu tiên giải ngân ở vùng BUEC / cuối hộp Tái tích lũy (KL chỉnh ≤ 0.75x nhịp đẩy, cách SL ≤ 10%); nâng chặn lãi theo ${mk.trailing_method} (${mk.trailing_stop}).`;
  } else if (stageNum === 3 && d3) {
    document.getElementById("det-action-bucket").textContent = d3.action_group || cy.cycle_action;
    document.getElementById("trade-plan-kv").innerHTML = [
      kvRow("Nhãn GĐ 3", d3.dist_label || "--", "", "font-size:11px;"),
      kvRow("Hỗ trợ đáy hộp (AR)", `${d3.support_level} (cách ${fmtSign(d3.dist_to_support_pct)})`, "mono warn"),
      kvRow("Kháng cự đỉnh (BC)", `${d3.resistance_level} (${d3.box_window}p)`, "mono"),
      kvRow("KL Giảm/Tăng • Overlap", `${d3.down_up_vol_ratio}x • ${d3.reaccum_overlap_pct}%`, "mono"),
      kvRow("Ngưỡng Breakdown", d3.breakdown_trigger, "mono neg"),
      kvRow("Trạng thái Phase E", d3.substate_vi || "--", "", "font-size:11px;"),
      kvRow("Hỗ trợ kế tiếp", `${d3.next_support} (${fmtSign(d3.est_downside_pct)})`, "mono neg"),
      kvRow("Hủy kịch bản PP", `&gt; ${d3.invalidation_price}`, "mono pos"),
    ].join("");
    document.getElementById("det-confirm-rule").innerHTML =
      `<strong>Điều kiện xác nhận Breakdown:</strong> ${d3.confirm_rule}. HOSE không bán khống cơ sở — ưu tiên hạ tỷ trọng / bảo vệ thành quả.`;
  } else if (stageNum === 4 && md) {
    document.getElementById("det-action-bucket").textContent = md.action_note || cy.cycle_action;
    document.getElementById("trade-plan-kv").innerHTML = [
      kvRow("Nhãn GĐ 4", md.markdown_label || "--", "", "font-size:11px;"),
      kvRow("Kháng cự bẫy hồi", md.bounce_trap_resistance, "mono warn"),
      kvRow("Đáy bị đe dọa", `${md.threatened_low} (cách ${fmtSign(md.dist_to_low_pct)})`, "mono neg"),
      kvRow("Dốc MA20 / MA50", `${fmtSign(md.ma20_slope_5d)} / ${fmtSign(md.ma50_slope_10d)}`, "mono neg"),
      kvRow("Giảm &gt;4% / Sàn", `${md.heavy_down_days_30}p (30p) / ${md.floor_days_20}p (20p)`, "mono neg"),
      kvRow("KL Hồi / KL Giảm", `${md.up_down_vol_ratio}x`, "mono"),
      kvRow("Điểm Kiệt sức bán", `${md.exhaustion_score}/100`, "mono", "color:#c084fc;"),
      kvRow("Hủy xu hướng giảm", `&gt; ${md.invalidation_price}`, "mono pos"),
    ].join("");
    const missPa = (md.missing_phase_a && md.missing_phase_a.length) ? md.missing_phase_a.join(" • ") : "Tuyệt đối không bắt dao rơi — đứng ngoài chờ tạo nền Phase A.";
    document.getElementById("det-confirm-rule").innerHTML = `<strong>Nguyên tắc an toàn GĐ 4:</strong> ${missPa}`;
  } else {
    document.getElementById("det-action-bucket").textContent = detail.wyckoff.action_bucket;
    document.getElementById("trade-plan-kv").innerHTML = [
      kvRow("Vùng hỗ trợ nền", `${lv.support_low} – ${lv.support_high}`, "mono pos"),
      kvRow("Vùng kháng cự nền", `${lv.resistance_low} – ${lv.resistance_high}`, "mono warn"),
      kvRow("Khoảng cách đến KC", fmtSign(lv.dist_to_resistance_pct), "mono"),
      kvRow("Vùng kích hoạt nổ", `${lv.trigger_low} – ${lv.trigger_high}`, "mono"),
      kvRow("Điểm vô hiệu hóa", lv.invalidation, "mono neg"),
      kvRow("Vùng dừng lỗ", `${lv.stop_low} – ${lv.stop_high}`, "mono neg"),
      kvRow("Vùng mục tiêu", `${lv.target_low} – ${lv.target_high}`, "mono", "color:var(--cyan);"),
      kvRow("Tỷ lệ R / R", `${lv.expected_rr}x`, "mono"),
    ].join("");
    document.getElementById("det-confirm-rule").innerHTML = `<strong>Điều kiện xác nhận:</strong> ${lv.confirm_rule}`;
  }

  const stageFalseNotes = rubric && Array.isArray(rubric.false_signal_warnings) ? rubric.false_signal_warnings : [];
  const warnList = [...new Set([...stageFalseNotes, ...(lv.disqualify_reasons || []), ...(lv.warnings || [])])];
  if (detail.upcoming_events && detail.upcoming_events.length) {
    warnList.push(`Sự kiện sắp tới: ${detail.upcoming_events.join("; ")}`);
  }
  document.getElementById("det-warnings-box").textContent = warnList.length ? `Bộ lọc tín hiệu giả / Cảnh báo: ${warnList.join(" • ")}` : "";

  // Derived HOSE Indicators & Institutional Flows KV (Section 1.1) — tidy 2-col wide card
  const sm = detail.summary;
  document.getElementById("det-ssi-bu").textContent =
    sm.ssi_bu_ratio_latest !== null ? `Mua chủ động ${sm.ssi_bu_ratio_latest}% (phiên cuối)` : "Chỉ có OHLCV";
  const clvPct = sm.clv_latest !== undefined ? `${Math.round(sm.clv_latest * 100)}%` : "--";
  document.getElementById("metrics-flow-kv").innerHTML = [
    kvRow("MA20 / 50 / 100 / 200", `${sm.ma20} / ${sm.ma50} / ${sm.ma100 ?? "--"} / ${sm.ma200 ?? "--"}`, "mono"),
    kvRow("Độ dốc MA20 / 50 / 100", `${fmtSign(sm.ma20_slope_5d)} / ${fmtSign(sm.ma50_slope_10d)} / ${fmtSign(sm.ma100_slope_10d)}`, "mono"),
    kvRow("Mở rộng MA20 / MA50", `${fmtSign(sm.ext_ma20_pct)} / ${fmtSign(sm.ext_ma50_pct)}`, "mono"),
    kvRow("CLV / RSI(14) / ATR%", `${clvPct} • ${sm.rsi14} • ${sm.atr_pct}%`, "mono"),
    kvRow("RS Rank (20p / 60p) • Dốc", `${sm.rs_rank_20d ?? "--"}% / ${sm.rs_rank_60d ?? "--"}% • ${fmtSign(sm.rs_slope_10d)}`, "mono"),
    kvRow("20p: PP / Trần / Sàn", `${sm.dist_days_20 ?? 0} PP • ${sm.ceil_days_20 ?? 0} Trần • ${sm.floor_days_20 ?? 0} Sàn`, "mono"),
    kvRow("GTGD TB20 & KL/TB20", `${sm.adtv20_bn} tỷ • ${sm.vol_ratio20}x`, "mono"),
    kvRow(
      "Ngoại / Tự doanh (20p)",
      `<span class="${sm.foreign_net_20d_bn >= 0 ? "pos" : "neg"}">${fmtSign(sm.foreign_net_20d_bn, 1, " tỷ")}</span> / <span class="${sm.prop_net_20d_bn >= 0 ? "pos" : "neg"}">${fmtSign(sm.prop_net_20d_bn, 1, " tỷ")}</span>`,
      "mono"
    ),
    kvRow("Sức chịu VNI giảm", fmtSign(sm.down_mkt_resilience, 2, "%/p"), `mono ${sm.down_mkt_resilience >= 0 ? "pos" : "neg"}`),
    kvRow("Cycle Router", `${cy.transition_note || "--"}${sm.ex_div_recent ? " • GDKHQ" : ""}`, "", "font-size:11px;"),
  ].join("");

  // Unified 5-Card Phase A -> E checklist for active Stage (1..4)
  const cardsHeadingEl = document.getElementById("phase-cards-heading");
  if (cardsHeadingEl) {
    cardsHeadingEl.textContent = `${cyInfo.text} — Checklist dấu hiệu nhận biết 5 Phase (Phase A → Phase E)`;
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
                <span class="ev-icon ${it.ok ? "ev-ok" : "ev-no"}">${it.ok ? "✓" : "•"}</span>
                <div>
                  <div class="ev-item-title">${it.label}</div>
                  <div class="ev-item-detail">${it.detail}</div>
                </div>
              </div>
            `)
            .join("")
        : `
          <div class="ev-item">
            <span class="ev-icon ${card.has_evidence || card.is_current ? "ev-ok" : "ev-no"}">${card.has_evidence || card.is_current ? "✓" : "•"}</span>
            <div><strong class="ev-item-title">Dữ liệu thực tế:</strong> ${card.evidence}</div>
          </div>
        `;
      const missHtml = card.missing
        ? `<div class="phase-missing-note"><strong>! Điều kiện còn thiếu / Lưu ý:</strong> ${card.missing}</div>`
        : "";
      return `
        <div class="phase-box ${card.is_current ? "active-phase" : ""}">
          <div class="phase-box-head">
            <span>${card.phase} — ${card.title}</span>
            <span class="badge ${badgeCls}" style="white-space:nowrap;">${badgeTxt}</span>
          </div>
          <div class="phase-box-sub">${card.summary}</div>
          ${itemsHtml}
          ${missHtml}
        </div>
      `;
    })
    .join("");

  // 3 Scenarios
  document.getElementById("scenario-grid").innerHTML = `
    <div class="scenario-card scenario-bull">
      <div style="font-weight:700;color:var(--emerald);margin-bottom:4px;">Kịch bản Tích cực (Breakout xác nhận)</div>
      <div>${detail.scenarios.bull}</div>
    </div>
    <div class="scenario-card scenario-neutral">
      <div style="font-weight:700;color:var(--amber);margin-bottom:4px;">Kịch bản Trung tính (Hấp thụ LPS)</div>
      <div>${detail.scenarios.neutral}</div>
    </div>
    <div class="scenario-card scenario-bear">
      <div style="font-weight:700;color:var(--rose);margin-bottom:4px;">Kịch bản Tiêu cực (Phá vỡ / Bull-trap)</div>
      <div>${detail.scenarios.bear}</div>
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
  try {
    const url = window.WQ_STATIC_MODE
      ? withCacheBust(`./data/stocks/${encodeURIComponent(sym)}.json`)
      : `/api/stock/${encodeURIComponent(sym)}?lookback=${lookback}`;
    const resp = await fetch(url, { cache: "no-store" });
    if (!resp.ok) {
      let msg = `Không tìm thấy mã ${sym}`;
      try { const err = await resp.json(); msg = err.detail || msg; } catch (_) {}
      showToast(msg);
      return;
    }
    const detail = await resp.json();
    if (opts.openChartOnMobile && isMobileViewport()) {
      applyTabLayout("chart-full");
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
    renderStockChartAndDetails(detail);
  } catch (e) {
    showToast(`Lỗi tải dữ liệu mã ${sym}: ${e.message}`);
  }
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

  if (!top15Only) {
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
    const active = isWatchBtn
      ? (state.filterStage === "STAGE_4_MARKDOWN" && curPh === "Phase E")
      : ((btn.dataset.stage || "") === state.filterStage && state.filterStage !== "");
    btn.classList.toggle("active", active);
  });
  renderScreenerTable();
}

function renderScreenerTable() {
  const rows = getFilteredStocks();
  document.getElementById("table-count").textContent = rows.length;
  const tbody = document.getElementById("screener-tbody");
  const mobileWrap = document.getElementById("mobile-stock-cards");

  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="10" style="text-align:center;color:var(--text-muted);padding:24px;">Không có cổ phiếu nào khớp bộ lọc hiện tại (thử tắt "Chỉ TOP 15" hoặc đổi Giai đoạn / Phase).</td></tr>`;
    if (mobileWrap) {
      mobileWrap.innerHTML = `<div style="text-align:center;color:var(--text-muted);padding:24px;">Không có cổ phiếu nào khớp bộ lọc hiện tại.</div>`;
    }
    return;
  }

  tbody.innerHTML = rows
    .map((r) => {
      const sel = r.code === state.currentCode ? "selected-row" : "";
      const chgCls = r.pct_change_1d >= 0 ? "pos" : "neg";
      const gd = stageBadgeInfo(r.cycle_stage || r.primary_cycle);
      const phase = r.cycle_phase || "Phase A";
      const score = r.cycle_score ?? r.score_total;
      const boxWin = r.stage_box_window ?? r.base_window ?? 0;
      const distPct = r.stage_dist_pct ?? r.dist_to_resistance_pct;
      const action = r.cycle_action || r.action_bucket;
      const preTag = ((r.cycle_stage || 1) === 1 && r.is_pre_breakout) ? `<span style="color:var(--emerald);font-size:10px;">●</span> ` : "";
      return `
        <tr data-code="${r.code}" class="${sel}">
          <td class="mono"><strong>${preTag}${r.code}</strong></td>
          <td class="mono">${fmtNum(r.raw_close)}</td>
          <td class="mono ${chgCls}">${fmtSign(r.pct_change_1d, 1)}</td>
          <td><span class="badge ${gd.cls}">${gd.short}</span></td>
          <td><span class="badge ${phaseBadgeClass(phase)}">${phase}</span></td>
          <td><span class="score-pill mono ${scoreClass(score)}">${fmtNum(score, 1)}</span></td>
          <td class="mono">${boxWin}p</td>
          <td class="mono">${fmtSign(distPct, 1)}</td>
          <td class="mono">${fmtNum(r.vol_ratio20, 2)}x</td>
          <td style="font-size:11px;color:var(--text-secondary);max-width:190px;overflow:hidden;text-overflow:ellipsis;" title="${action}">${action}</td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("tr[data-code]").forEach((tr) => {
    tr.addEventListener("click", () => selectStock(tr.dataset.code));
  });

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
          <div class="m-stock-card ${sel}" data-code="${r.code}">
            <div class="m-card-top">
              <div class="m-card-left">
                <span class="m-card-code mono">${r.code}</span>
                <span class="badge ${gd.cls}">${gd.short}</span>
                <span class="badge ${phaseBadgeClass(phase)}">${phase}</span>
              </div>
              <div class="m-card-right">
                <div class="m-card-price mono">${fmtNum(r.raw_close)} <span class="${chgCls}" style="font-size:11px;">(${fmtSign(r.pct_change_1d, 1)})</span></div>
                <span class="score-pill mono ${scoreClass(score)}">${fmtNum(score, 1)}</span>
              </div>
            </div>
            <div class="m-card-meta">
              <span>${r.sector}</span>
              <span class="mono">Hộp ${boxWin}p</span>
              <span class="mono">Vị trí ${fmtSign(distPct, 1)}</span>
              <span class="mono">KL ${fmtNum(r.vol_ratio20, 2)}x</span>
            </div>
            <div class="m-card-foot">
              <span style="color:var(--text-secondary);">${action}</span>
              <span style="color:var(--cyan);font-weight:600;white-space:nowrap;">Xem biểu đồ →</span>
            </div>
          </div>
        `;
      })
      .join("");

    mobileWrap.querySelectorAll(".m-stock-card[data-code]").forEach((card) => {
      card.addEventListener("click", () => selectStock(card.dataset.code, { openChartOnMobile: true }));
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
    p3HdrEl.textContent = ctx.market_part3_warning ? `${distCnt}/20p (Co 2 slot)` : `${distCnt}/20p`;
    p3HdrEl.className = `mono ${ctx.market_part3_warning ? "neg" : (distCnt >= 4 ? "warn" : "pos")}`;
  }
  document.getElementById("hdr-date").textContent = ctx.date;

  // KPI cards
  document.getElementById("kpi-total").textContent = st.evaluated_count;
  document.getElementById("kpi-total-sub").textContent = `Loại ${ov.excluded_under_250.length} mã < 250 phiên`;
  document.getElementById("kpi-prebo").textContent = st.pre_breakout_count;
  document.getElementById("kpi-qual65").textContent = st.qualifying_65_count;
  document.getElementById("kpi-watchnow").textContent =
    (st.bucket_counts["Mã đáng theo dõi ngay"] || 0) +
    (st.bucket_counts["Tái tích lũy P2 Phase D — Đủ điều kiện mua Uptrend"] || 0);
  document.getElementById("kpi-disq").textContent = st.disqualified_count;

  const cb = ov.cycle_breadth || {};
  const cbWrap = document.getElementById("cycle-breadth-bar");
  if (cbWrap && cb.total) {
    cbWrap.innerHTML = `
      <div class="cycle-breadth-head">
        <strong>Độ rộng Chu kỳ 4 Giai đoạn HOSE (${cb.total} mã)</strong>
        <span style="color:var(--text-muted);">Nhấn vào từng Giai đoạn để lọc nhanh danh sách bên dưới</span>
      </div>
      <div class="cycle-bar-track">
        <div class="cycle-seg-1" style="width:${cb.stage1_pct || 0}%" title="GĐ 1 Tích lũy: ${cb.stage1_pct}%"></div>
        <div class="cycle-seg-2" style="width:${cb.stage2_pct || 0}%" title="GĐ 2 Đẩy giá: ${cb.stage2_pct}%"></div>
        <div class="cycle-seg-3" style="width:${cb.stage3_pct || 0}%" title="GĐ 3 Phân phối: ${cb.stage3_pct}%"></div>
        <div class="cycle-seg-4" style="width:${cb.stage4_pct || 0}%" title="GĐ 4 Đè giá: ${cb.stage4_pct}%"></div>
      </div>
      <div class="cycle-pills">
        <button class="cycle-pill-btn ${state.filterStage === "STAGE_1_ACCUMULATION" ? "active" : ""}" data-stage="STAGE_1_ACCUMULATION" data-phase=""><span class="legend-dot" style="background:#10b981;"></span>GĐ 1 Tích lũy: <strong class="mono">${cb.stage1_count}</strong> (${cb.stage1_pct}%)</button>
        <button class="cycle-pill-btn ${state.filterStage === "STAGE_2_MARKUP" ? "active" : ""}" data-stage="STAGE_2_MARKUP" data-phase=""><span class="legend-dot" style="background:#06b6d4;"></span>GĐ 2 Đẩy giá: <strong class="mono">${cb.stage2_count}</strong> (${cb.stage2_pct}%)</button>
        <button class="cycle-pill-btn ${state.filterStage === "STAGE_3_DISTRIBUTION" ? "active" : ""}" data-stage="STAGE_3_DISTRIBUTION" data-phase=""><span class="legend-dot" style="background:#f97316;"></span>GĐ 3 Phân phối: <strong class="mono">${cb.stage3_count}</strong> (${cb.stage3_pct}%)</button>
        <button class="cycle-pill-btn ${state.filterStage === "STAGE_4_MARKDOWN" ? "active" : ""}" data-stage="STAGE_4_MARKDOWN" data-phase=""><span class="legend-dot" style="background:#e11d48;"></span>GĐ 4 Đè giá: <strong class="mono">${cb.stage4_count}</strong> (${cb.stage4_pct}%)</button>
        <button class="cycle-pill-btn" data-stage="STAGE_4_MARKDOWN" data-phase="Phase E"><span class="legend-dot" style="background:#06b6d4;"></span>Kiệt sức (GĐ 4 • Phase E): <strong class="mono">${cb.late_watchlist_count || 0}</strong> mã</button>
      </div>
    `;
    cbWrap.querySelectorAll(".cycle-pill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        setActiveStage(btn.dataset.stage || "", { top15Only: true, phase: btn.dataset.phase || "" });
      });
    });
  }

  // Populate sector select & datalist
  const secSelect = document.getElementById("filter-sector");
  const curSec = secSelect.value;
  secSelect.innerHTML = `<option value="">Tất cả ngành (ICB L2)</option>` +
    ov.sectors.map((s) => `<option value="${s.sector}">#${s.rank} ${s.sector} (${s.avg_ret_20d >= 0 ? "+" : ""}${s.avg_ret_20d}%)</option>`).join("");
  secSelect.value = curSec;

  const dl = document.getElementById("hose-tickers-datalist");
  dl.innerHTML = ov.all_stocks.map((r) => `<option value="${r.code}">${r.code} - ${r.company_name}</option>`).join("");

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
    <div class="kpi-card"><div class="kpi-label">VN-Index / VN30</div><div class="kpi-value mono">${ctx.vnindex_close} / ${ctx.vn30_close}</div><div class="kpi-sub">60p: ${fmtSign(ctx.vnindex_ret_60d)} • Phân phối VNI: ${ctx.dist_days_20 || 0}/20p ${ctx.market_part3_warning ? "(Cảnh báo!)" : ""}</div></div>
    <div class="kpi-card"><div class="kpi-label">MA20 / MA50 / MA200</div><div class="kpi-value mono" style="font-size:15px;">${ctx.vnindex_ma20} / ${ctx.vnindex_ma50} / ${ctx.vnindex_ma200}</div><div class="kpi-sub">${ctx.regime_note}</div></div>
    <div class="kpi-card"><div class="kpi-label">Mã &gt; MA20 / MA50 / MA200</div><div class="kpi-value mono">${ctx.pct_above_ma20}% / ${ctx.pct_above_ma50}% / ${ctx.pct_above_ma200}%</div><div class="kpi-sub">Trần: ${ctx.ceiling_stocks} • Sàn: ${ctx.floor_stocks} • Vĩ mô M9: ${ctx.macro_m9_active ? "BẬT" : "Ổn định"}</div></div>
    <div class="kpi-card"><div class="kpi-label">Chu kỳ Wyckoff 4 Giai đoạn</div><div class="kpi-value mono pos">${cb.stage1_count || 0} GĐ1 • ${cb.stage2_count || 0} GĐ2</div><div class="kpi-sub">GĐ 3 Phân phối: ${cb.stage3_count || 0} mã • GĐ 4 Đè giá: ${cb.stage4_count || 0} mã</div></div>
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
        <div><strong style="color:#10b981;">GĐ 1 Tích lũy:</strong> <span class="mono">${cb.stage1_count} mã (${cb.stage1_pct}%)</span></div>
        <div><strong style="color:#06b6d4;">GĐ 2 Đẩy giá &amp; Tái TL:</strong> <span class="mono">${cb.stage2_count} mã (${cb.stage2_pct}%)</span></div>
        <div><strong style="color:#f97316;">GĐ 3 Phân phối:</strong> <span class="mono">${cb.stage3_count} mã (${cb.stage3_pct}%)</span></div>
        <div><strong style="color:#e11d48;">GĐ 4 Đè giá (Blacklist):</strong> <span class="mono">${cb.stage4_count} mã (${cb.stage4_pct}%)</span></div>
        <div><strong style="color:#c084fc;">Watchlist Kiệt sức:</strong> <span class="mono">${cb.late_watchlist_count || 0} mã (chờ Phase A)</span></div>
      </div>
    `;
  }

  // Render VN-Index chart once or update
  const vniEl = document.getElementById("vni-chart");
  if (!state.charts.vni) {
    const ch = LightweightCharts.createChart(vniEl, {
      layout: { background: { type: "solid", color: "#0a0f18" }, textColor: "#94a3b8", fontSize: 11 },
      grid: { vertLines: { color: "rgba(35,48,68,0.45)" }, horzLines: { color: "rgba(35,48,68,0.45)" } },
      rightPriceScale: { borderColor: "#233044" },
      timeScale: { borderColor: "#233044" },
    });
    state.charts.vni = ch;
    state.charts.vniCandle = ch.addCandlestickSeries({ upColor: "#10b981", downColor: "#ef4444", borderUpColor: "#10b981", borderDownColor: "#ef4444", wickUpColor: "#10b981", wickDownColor: "#ef4444" });
    state.charts.vniMa20 = ch.addLineSeries({ color: "#38bdf8", lineWidth: 1.5, priceLineVisible: false });
    state.charts.vniMa50 = ch.addLineSeries({ color: "#f59e0b", lineWidth: 1.5, priceLineVisible: false });
    state.charts.vniMa200 = ch.addLineSeries({ color: "#c084fc", lineWidth: 1.5, lineStyle: 2, priceLineVisible: false });
  }
  const vs = state.overview.vnindex_series;
  state.charts.vniCandle.setData(vs.map((x) => ({ time: x.time, open: x.open, high: x.high, low: x.low, close: x.close })));
  state.charts.vniMa20.setData(vs.map((x) => ({ time: x.time, value: x.ma20 })));
  state.charts.vniMa50.setData(vs.map((x) => ({ time: x.time, value: x.ma50 })));
  state.charts.vniMa200.setData(vs.map((x) => ({ time: x.time, value: x.ma200 })));
  state.charts.vni.applyOptions({ width: vniEl.clientWidth, height: vniEl.clientHeight });
  state.charts.vni.timeScale().fitContent();

  document.getElementById("mkt-audit-box").innerHTML =
    `<strong>Giới hạn dữ liệu:</strong> ` +
    state.overview.audit.missing_or_unavailable_fields.join(" • ");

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

function renderSimpleTable(tableId, rows) {
  const el = document.getElementById(tableId);
  if (!rows || !rows.length) {
    el.innerHTML = `<tbody><tr><td style="padding:14px;color:var(--text-muted);">Chưa có dữ liệu.</td></tr></tbody>`;
    return;
  }
  const cols = Object.keys(rows[0]);
  const thead = `<thead><tr>${cols.map((c) => `<th>${c}</th>`).join("")}</tr></thead>`;
  const tbody = `<tbody>${rows
    .map(
      (r) =>
        `<tr>${cols
          .map((c) => `<td class="mono">${r[c] === null || r[c] === undefined ? "--" : r[c]}</td>`)
          .join("")}</tr>`
    )
    .join("")}</tbody>`;
  el.innerHTML = thead + tbody;
}

function renderBacktest(bt) {
  state.backtest = bt;
  if (!bt || !bt.available) {
    document.getElementById("bt-summary-note").textContent =
      "Chưa có kết quả backtest lưu trên đĩa. Nhấn 'Chạy lại Backtest OOS' để mô phỏng lịch sử.";
    return;
  }
  const u = bt.unfilled_stats || {};
  document.getElementById("bt-summary-note").innerHTML =
    `Tách mẫu In-Sample / Out-of-Sample tại ngày <strong class="mono">${u.split_date || "--"}</strong> • ` +
    `Lệnh bị hủy do trần cứng hoặc 0 thanh khoản: <strong class="mono">${u.unfilled_ceiling_or_zero_vol || 0}</strong> / ` +
    `<strong class="mono">${(u.filled || 0) + (u.unfilled_ceiling_or_zero_vol || 0)}</strong> tín hiệu • ` +
    `Đã trừ 0.80% phí+thuế+trượt giá và áp dụng T+2.5 (bán từ T+3).`;

  const eqEl = document.getElementById("bt-equity-chart");
  if (!state.charts.bt) {
    state.charts.bt = LightweightCharts.createChart(eqEl, {
      layout: { background: { type: "solid", color: "#0a0f18" }, textColor: "#94a3b8", fontSize: 11 },
      grid: { vertLines: { color: "rgba(35,48,68,0.45)" }, horzLines: { color: "rgba(35,48,68,0.45)" } },
      rightPriceScale: { borderColor: "#233044" },
      timeScale: { borderColor: "#233044" },
    });
    state.charts.btSeries = [
      state.charts.bt.addLineSeries({ color: "#10b981", lineWidth: 2, priceLineVisible: false }),
      state.charts.bt.addLineSeries({ color: "#06b6d4", lineWidth: 1.7, priceLineVisible: false }),
      state.charts.bt.addLineSeries({ color: "#f43f5e", lineWidth: 1.7, lineStyle: 2, priceLineVisible: false }),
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
      [firstLabel]: String(r[firstKey]).replace("ALL_QUALIFIED_65+", "Đạt >=65").replace("CONTROL_<50", "Đối chứng <50").replace("PRE_BO_65_79", "PreBO 65-79").replace("HIGH_80+", "Cao >=80"),
      ...(r.regime ? { "TT": r.regime === "UPTREND" ? "Tăng" : r.regime === "SIDEWAYS" ? "Ngang" : "Giảm" } : {}),
      ...(r.period ? { "Mẫu": r.period === "IN_SAMPLE" ? "IS" : "OOS" } : {}),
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
      "Nhóm": r.group,
      "Khung": r.horizon,
      "Số lệnh": r.trades,
      "Chạm Target (%)": r.breakout_success_pct,
    }))
  );
  renderSimpleTable("bt-period-table", mapPerfRows(bt.periods, "group", "Nhóm"));
  renderSimpleTable("bt-regime-table", mapPerfRows(bt.regimes, "group", "Nhóm"));
  renderSimpleTable(
    "bt-sens-table",
    (bt.sensitivity || []).map((r) => ({
      "Target": r.target_pct,
      "Stop": r.stop_pct,
      "Nhóm": r.group,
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
      "Nhóm Cảnh báo": r.group,
      "Tín hiệu": r.signals,
      "Đúng (-10%)%": r.true_pos_10pct_pct,
      "Đúng (-15%)%": r.true_pos_15pct_pct,
      "Cảnh báo giả%": r.false_pos_break_pct,
      "Giảm sâu TB 30p%": r.avg_max_drop_30d_pct,
      "DD tránh được%": r.avg_avoided_dd_pct,
    }))
  );
  renderSimpleTable(
    "bt-s4-md-table",
    (bt.stage4_markdown || []).map((r) => ({
      "Nhóm Giai đoạn 4": r.group,
      "Tín hiệu": r.signals,
      "Phá đáy 10p%": r.lower_low_10d_pct,
      "Phá đáy 20p%": r.lower_low_20d_pct,
      "Bắt đáy mù TB%": r.blind_catch_avg_ret_pct,
      "Ổn định 30-60p%": r.stabilize_30_60d_pct,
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
    const jobTag = data.running_job === "atc" ? "14:30 Wyckoff" : data.running_job === "eod" ? "15:30 EOD" : "Đang quét";
    pill.innerHTML = `🔒 Khóa (${jobTag})`;
    pill.title = data.lock_reason || "Đang khóa trạng thái để bot chạy phân tích Wyckoff";
    return;
  }
  if (!state.liveEnabled) {
    pill.innerHTML = `⏸ LIVE HOSE: TẮT`;
    pill.title = "Bấm để bật lại cập nhật giá trực tiếp từ sàn HOSE";
    return;
  }
  if (data && data.live_active) {
    pill.classList.add("is-live");
    const sessLbl = data.session_state === "LUNCH" ? "Nghỉ trưa" : (data.now_ict || "LIVE");
    pill.innerHTML = `<span class="live-dot"></span> LIVE HOSE • ${sessLbl}`;
    pill.title = `Đang nhảy giá trực tiếp từ SSI iBoard (${data.count || 0} mã) • Tự khóa lúc 14:30 & chốt EOD 15:30`;
    return;
  }
  if (data && data.session_state === "EOD_SETTLED") {
    pill.classList.add("is-eod");
    pill.innerHTML = `✓ Đã chốt EOD`;
    pill.title = "Đã chốt & sửa đúng số liệu EOD lúc 15:30";
    return;
  }
  pill.innerHTML = `○ Sàn đóng cửa`;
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
          tds[8].textContent = `${fmtNum(q.vr, 2)}x`;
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
        priceEl.innerHTML = `${fmtNum(q.p)} <span class="${q.chg >= 0 ? "pos" : "neg"}" style="font-size:11px;">(${fmtSign(q.chg, 1)})</span>`;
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
    if (detPriceEl) detPriceEl.textContent = `${fmtNum(q.p)} đ`;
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
        const up = q.p >= q.o;
        const bar = {
          time: liveDate,
          open: q.o,
          high: Math.max(q.h, q.p, q.o),
          low: Math.min(q.l, q.p, q.o),
          close: q.p,
          volume: q.v,
          pct_change: q.chg,
        };
        const volBar = {
          time: liveDate,
          value: q.v,
          color: up ? "rgba(16, 185, 129, 0.55)" : "rgba(244, 63, 94, 0.55)",
        };
        const candles = det.series.candles;
        const lastC = candles[candles.length - 1];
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
  if (toastMsg) showToast(toastMsg, 5000);
}

function updateSchedulerControls(sched) {
  const pill = document.getElementById("scheduler-pill");
  const noteEl = document.getElementById("atc-sched-note");
  if (!sched) return;
  if (pill) {
    pill.classList.toggle("active", Boolean(sched.enabled));
    pill.textContent = sched.enabled
      ? `Tự động ${sched.atc_time} / ${sched.eod_time}: BẬT`
      : `Tự động ${sched.atc_time} / ${sched.eod_time}: TẮT`;
    pill.title = `${sched.last_event_note || ""} • Lịch kế tiếp: ${sched.next_run_label || ""}`;
  }
  if (noteEl) {
    noteEl.textContent = sched.running_job
      ? `Đang chạy ${sched.running_job.toUpperCase()}...`
      : `Kế tiếp: ${sched.next_run_label || "--"}`;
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
    gateBadge.textContent = gate.gate_summary_vi || "--";
    gateBadge.className = `badge ${gate.fast_bear_active ? "badge-phase-A" : "badge-phase-D"}`;
  }

  const stripEl = document.getElementById("atc-session-strip");
  const noteTxt = sess.session_note_vi || atc.session_note_vi || "";
  const provBotTxt = sess.provisional_note_vi || "";
  if (stripEl) {
    if (isProv || noteTxt) {
      stripEl.style.display = "block";
      stripEl.className = `session-note-strip ${isProv ? "is-provisional" : ""}`;
      stripEl.textContent = `${noteTxt}${provBotTxt && provBotTxt !== noteTxt ? ` • Bot: ${provBotTxt}` : ""}`;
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
      <thead><tr><th>Mã</th><th>Trạng thái</th><th>Giá tạm</th><th>Lãi/Lỗ%</th><th>Khuyến nghị xử lý ATC</th></tr></thead>
      <tbody>
        ${sellList.map((s) => `
          <tr class="atc-row" data-code="${escHtml(s.code)}">
            <td><strong class="mono" style="color:var(--cyan);">${escHtml(s.code)}</strong></td>
            <td><span class="badge badge-phase-A">${escHtml(s.alert_type)}</span></td>
            <td class="mono">${fmtNum(s.raw_close, 2)}</td>
            <td class="mono ${Number(s.pnl_pct) >= 0 ? "pos" : "neg"}">${fmtSign(s.pnl_pct, 2)}</td>
            <td style="white-space:normal;color:#e2e8f0;">${escHtml(s.detail)}</td>
          </tr>
        `).join("")}
      </tbody>
    `;
  } else if (state.atcTab === "near_watch") {
    if (!nearList.length) {
      tbl.innerHTML = `<tbody><tr><td style="padding:14px;color:var(--text-muted);text-align:center;">Không có mã GĐ 1/GĐ 2 Phase C–D nào cận kề vùng kích hoạt.</td></tr></tbody>`;
      return;
    }
    tbl.innerHTML = `
      <thead><tr><th>Mã</th><th>GĐ • Phase</th><th>Giá</th><th>1D%</th><th>Điểm</th><th>Cách KC</th><th>KL/TB20</th><th>R/R</th><th>Điều kiện còn thiếu để MUA ATC</th></tr></thead>
      <tbody>
        ${nearList.map((n) => `
          <tr class="atc-row" data-code="${escHtml(n.code)}">
            <td><strong class="mono">${escHtml(n.code)}</strong> <span style="font-size:10.5px;color:var(--text-muted);">${escHtml(n.sector)}</span></td>
            <td><span class="badge badge-gd-${n.stage_num}">GĐ ${n.stage_num}</span> <span class="badge ${phaseBadgeClass(n.phase)}">${escHtml(n.phase)}</span></td>
            <td class="mono">${fmtNum(n.raw_close, 2)}</td>
            <td class="mono ${Number(n.pct_1d) >= 0 ? "pos" : "neg"}">${fmtSign(n.pct_1d, 2)}</td>
            <td class="mono"><span class="score-pill ${scoreClass(n.score)}">${fmtNum(n.score, 1)}</span></td>
            <td class="mono">${fmtSign(n.dist_kc_pct, 1)}</td>
            <td class="mono">${fmtNum(n.vol_ratio20, 2)}x</td>
            <td class="mono">${fmtNum(n.rr, 2)}x</td>
            <td style="white-space:normal;color:var(--amber);font-size:11.5px;">${escHtml(n.missing_text)}</td>
          </tr>
        `).join("")}
      </tbody>
    `;
  } else {
    if (!buyList.length) {
      tbl.innerHTML = `<tbody><tr><td style="padding:14px;color:var(--text-muted);text-align:center;">Chưa có mã nào đạt trọn vẹn bộ lọc MUA đầu phiên ATC hôm nay — xem tab "Theo dõi sát ATC" bên cạnh.</td></tr></tbody>`;
      return;
    }
    tbl.innerHTML = `
      <thead><tr><th>Mã</th><th>GĐ • Phase</th><th>Giá tạm</th><th>1D%</th><th>Điểm</th><th>Cách KC</th><th>KL/TB20</th><th>R/R</th><th>SL / Target</th><th>Đặt mua / Bot V4-1</th></tr></thead>
      <tbody>
        ${buyList.map((b) => `
          <tr class="atc-row" data-code="${escHtml(b.code)}">
            <td><strong class="mono" style="color:var(--emerald);">${escHtml(b.code)}</strong> <span style="font-size:10.5px;color:var(--text-muted);">${escHtml(b.sector)}</span></td>
            <td><span class="badge badge-gd-${b.stage_num}">GĐ ${b.stage_num}</span> <span class="badge ${phaseBadgeClass(b.phase)}">${escHtml(b.phase)}</span></td>
            <td class="mono"><strong>${fmtNum(b.raw_close, 2)}</strong></td>
            <td class="mono ${Number(b.pct_1d) >= 0 ? "pos" : "neg"}">${fmtSign(b.pct_1d, 2)}</td>
            <td class="mono"><span class="score-pill ${scoreClass(b.score_p1)}">${fmtNum(b.score_p1, 1)}</span></td>
            <td class="mono">${fmtSign(b.dist_kc_pct, 1)}</td>
            <td class="mono">${fmtNum(b.vol_ratio20, 2)}x</td>
            <td class="mono">${fmtNum(b.rr, 2)}x</td>
            <td class="mono" style="font-size:11px;"><span class="neg">${fmtNum(b.stop_loss, 2)}</span> / <span class="pos">${fmtNum(b.target, 2)}</span></td>
            <td style="white-space:normal;font-size:11.5px;color:${b.bot_executable ? "var(--emerald)" : "var(--amber)"};">${b.bot_executable ? `Dự kiến ${Number(b.est_shares).toLocaleString()} cp • ` : ""}${escHtml(b.gate_note)}</td>
          </tr>
        `).join("")}
      </tbody>
    `;
  }

  tbl.querySelectorAll("tr.atc-row").forEach((tr) => {
    tr.addEventListener("click", () => {
      if (tr.dataset.code) selectStock(tr.dataset.code, { openChartOnMobile: true });
    });
  });
}

function wireEvents() {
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
      renderOverview(ov);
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
    const schedPillEl = document.getElementById("scheduler-pill");
    const livePillEl = document.getElementById("live-hose-pill");
    const expAtcEl = document.getElementById("export-atc-link");
    if (btnAtcEl) btnAtcEl.style.display = "none";
    if (btnEodEl) btnEodEl.style.display = "none";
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
        const stResp = await fetch("/api/status");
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

      // Live HOSE ticker every 5s (auto-locks at 14:30 for Wyckoff bot, resumes after, settles EOD at 15:30)
      const pollLiveHose = async () => {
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
          if (!ldata.locked && ldata.live_active && state.liveEnabled) {
            applyLiveQuotesToUI(ldata);
          }
        } catch (_) {}
      };
      setTimeout(pollLiveHose, 1500);
      setInterval(pollLiveHose, 5000);

      // Background auto-sync every 25s when local scheduler completes 14:30 ATC or 15:30 EOD scan
      setInterval(async () => {
        try {
          const sr = await fetch("/api/scheduler/status", { cache: "no-store" });
          if (!sr.ok) return;
          const sdata = await sr.json();
          if (sdata.scheduler) updateSchedulerControls(sdata.scheduler);
          if (sdata.scan_timestamp_ict && state.lastSeenScanTs && sdata.scan_timestamp_ict !== state.lastSeenScanTs) {
            state.lastSeenScanTs = sdata.scan_timestamp_ict;
            await syncOverviewAndCurrentStock(
              `Đã tự động cập nhật dữ liệu mới (${sdata.is_provisional ? "ATC 14:30" : "Chốt EOD 15:30"})`
            );
          }
        } catch (_) {}
      }, 25000);
    }
    const ovUrl = window.WQ_STATIC_MODE ? withCacheBust("./data/overview.json") : "/api/overview";
    const resp = await fetch(ovUrl, { cache: "no-store" });
    const ov = await resp.json();
    renderOverview(ov);
    showToast(`Sẵn sàng — Dữ liệu HOSE ngày ${ov.market_context.date}`);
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

function buildBotHeroCardHtml({ botClass, badgeClass, botTitle, versionTag, descText, sum, openList, isW1c }) {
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
  const wrCls = sum.win_rate_pct == null ? "" : (Number(sum.win_rate_pct) >= 50 ? "pos" : "warn");
  const leaderExtra = isW1c && Number(sum.leader_closed_count) > 0
    ? ` • ${sum.leader_closed_count} Leader`
    : "";
  const wrSub = sum.closed_count > 0
    ? `${sum.win_count}T / ${sum.loss_count}B (${sum.closed_count} lệnh${leaderExtra})`
    : "Chưa có lệnh đóng";

  const heldCodes = (openList || []).map((p) => p.code).join(", ");
  const heldSummary = (sum.open_count ?? 0) > 0
    ? `Đang giữ ${sum.open_count} mã (${escHtml(heldCodes)}) • Tiền ${fmtNum(sum.cash_pct, 1)}%`
    : `100% tiền mặt (0 mã)`;

  return `
    <div class="bot-hero-card ${botClass}">
      <div class="bot-hero-head">
        <div class="bot-hero-title">
          <span>${escHtml(botTitle)}</span>
          <span class="badge ${badgeClass}">${escHtml(versionTag)}</span>
          <span style="font-size:11.5px;font-weight:500;color:var(--text-secondary);">${escHtml(descText)}</span>
        </div>
        <span class="badge" style="background:var(--bg-canvas);border:1px solid var(--border);color:var(--text-primary);">${heldSummary}</span>
      </div>
      <div class="bot-kpi-mini-grid">
        <div class="bot-kpi-tile">
          <div class="kpi-label">Tài sản ròng (NAV)</div>
          <div class="kpi-value ${retPct >= 0 ? "pos" : "neg"}">${fmtVndMillions(sum.nav_vnd)}</div>
          <div class="kpi-sub">Lũy kế <strong>${fmtSign(retPct, 2)}</strong> (Vốn 1.00 tỷ)</div>
        </div>
        <div class="bot-kpi-tile">
          <div class="kpi-label">Alpha so với VN-Index</div>
          <div class="kpi-value ${alphaPct >= 0 ? "pos" : "neg"}">${fmtSign(alphaPct, 2)}</div>
          <div class="kpi-sub">Vượt VNI ${fmtSignedVndMillions(alphaPnlVnd)} (VNI ${fmtSign(vniPct, 2)})</div>
        </div>
        <div class="bot-kpi-tile">
          <div class="kpi-label">Tỷ lệ Thắng (Win Rate)</div>
          <div class="kpi-value ${wrCls}">${wrDisplay}</div>
          <div class="kpi-sub">${wrSub}</div>
        </div>
        <div class="bot-kpi-tile">
          <div class="kpi-label">Tổng Lãi/Lỗ &amp; Profit Factor</div>
          <div class="kpi-value ${netPnlVnd >= 0 ? "pos" : "neg"}">${fmtSignedVndMillions(netPnlVnd)}</div>
          <div class="kpi-sub">Đã chốt ${fmtSignedVndMillions(sum.realized_pnl_vnd)} • PF <strong>${sum.profit_factor ?? "--"}</strong></div>
        </div>
        <div class="bot-kpi-tile">
          <div class="kpi-label">Max Drawdown &amp; Hiệu quả</div>
          <div class="kpi-value neg">${fmtNum(sum.max_drawdown_pct, 2)}%</div>
          <div class="kpi-sub">Sharpe <strong>${fmtNum(sum.sharpe_ratio, 2)}</strong> • Calmar <strong>${sum.calmar_ratio != null ? `${fmtNum(sum.calmar_ratio, 2)}x` : "--"}</strong></div>
        </div>
        <div class="bot-kpi-tile">
          <div class="kpi-label">Thắng VN-Index &amp; Tỷ trọng CP</div>
          <div class="kpi-value pos">${sum.beat_vni_months ?? 0}/${sum.total_months ?? 0} tháng</div>
          <div class="kpi-sub">${sum.beat_vni_days ?? 0}/${sum.compare_vni_days ?? 0} phiên (${fmtNum(sum.beat_vni_days_pct, 1)}%) • TB ${fmtNum(sum.avg_exposure_pct, 1)}% CP</div>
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
        <th>Mã</th>
        <th>Nhãn / Phase</th>
        <th>Mua @ Giá</th>
        <th>SL (cp)</th>
        <th>Hiện tại</th>
        <th>Lãi/Lỗ tạm tính</th>
        <th>SL / Mục tiêu</th>
        <th>T+2.5</th>
        <th>Lý do chọn MUA</th>
      </tr>
    </thead>
    <tbody>
      ${openList.map((p) => {
        const isLeader = String(p.entry_type || "f5") === "leader";
        const pnlCls = Number(p.unrealized_pnl_pct) >= 0 ? "pos" : "neg";
        const tgtTxt = Number(p.target_price) > 0 ? fmtNum(p.target_price, 2) : "MA50/Trail";
        const tPlusTag = Number(p.earliest_sell_bar_left) > 0
          ? `<span class="badge badge-warn">Chờ T+${p.earliest_sell_bar_left}</span>`
          : `<span class="badge badge-pass">Đủ T+</span>`;
        const typeBadge = isLeader
          ? `<span class="badge badge-phase-E">Leader</span>`
          : `<span class="badge ${phaseBadgeClass(p.current_phase)}">${escHtml(p.current_phase)}</span>`;
        return `
          <tr>
            <td><span class="paper-code-link mono" data-code="${escHtml(p.code)}">${escHtml(p.code)}</span></td>
            <td>${typeBadge} <span class="mono" style="font-size:11px;">${fmtNum(p.current_score, 1)}</span></td>
            <td class="mono" style="font-size:11px;">${escHtml(p.entry_date)}<br/>@ <strong>${fmtNum(p.entry_adj_price, 2)}</strong></td>
            <td class="mono">${Number(p.shares || 0).toLocaleString()}</td>
            <td class="mono">${fmtNum(p.current_adj_price, 2)}</td>
            <td class="mono ${pnlCls}"><strong>${fmtSign(p.unrealized_pnl_pct, 2)}</strong><br/><span style="font-size:10.5px;">(${fmtSignedVndMillions(p.unrealized_pnl_vnd)})</span></td>
            <td class="mono" style="font-size:11px;"><span class="neg">${fmtNum(p.stop_price, 2)}</span> / <span class="pos">${tgtTxt}</span></td>
            <td>${tPlusTag}<div style="font-size:10.5px;color:var(--text-muted);margin-top:2px;">${p.bars_held}p</div></td>
            <td style="white-space:normal;max-width:240px;font-size:11px;color:var(--text-secondary);">${escHtml(p.entry_reason)}</td>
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
              <div class="m-card-price mono ${pnlCls}">${fmtSign(p.unrealized_pnl_pct, 2)}<div style="font-size:10.5px;">${fmtSignedVndMillions(p.unrealized_pnl_vnd)}</div></div>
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

function renderBotClosedSection(closedList, sum, countId, subId, tableId, cardsId, isW1c) {
  const cntEl = document.getElementById(countId);
  if (cntEl) cntEl.textContent = String(closedList.length);
  const subEl = document.getElementById(subId);
  if (subEl && sum && sum.closed_count > 0) {
    const leaderTxt = isW1c && Number(sum.leader_closed_count) > 0
      ? ` • ${sum.leader_closed_count} lệnh Leader (${fmtSignedVndMillions(sum.leader_pnl_vnd)})`
      : "";
    subEl.textContent =
      `Win Rate ${fmtNum(sum.win_rate_pct, 1)}% (${sum.win_count} thắng / ${sum.loss_count} thua) • TB ${fmtSign(sum.avg_closed_ret_pct, 2)}/lệnh • PF ${fmtNum(sum.profit_factor, 2)}${leaderTxt}`;
  }
  const closedTbl = document.getElementById(tableId);
  const closedCards = document.getElementById(cardsId);
  if (!closedTbl) return;

  if (closedList.length === 0) {
    closedTbl.innerHTML = `<thead><tr><th>Lịch sử đóng lệnh</th></tr></thead><tbody><tr><td style="padding:18px;text-align:center;color:var(--text-muted);">Chưa có lệnh nào đóng trong sổ này.</td></tr></tbody>`;
    if (closedCards) {
      closedCards.innerHTML = `<div class="m-stock-card" style="text-align:center;color:var(--text-muted);">Chưa có lệnh đóng trong sổ này.</div>`;
    }
    return;
  }

  closedTbl.innerHTML = `
    <thead>
      <tr>
        <th>Mã</th>
        <th>Nhãn</th>
        <th>Mua → Bán</th>
        <th>Giá mua → bán</th>
        <th>Giữ</th>
        <th>Lãi/Lỗ ròng</th>
        <th>KQ</th>
        <th>Lý do BÁN</th>
      </tr>
    </thead>
    <tbody>
      ${closedList.map((t) => {
        const isLeader = String(t.entry_phase || "").includes("Leader") || String(t.entry_reason || "").includes("[LEADER");
        const cls = t.is_win ? "pos" : "neg";
        const resBadge = t.is_win ? `<span class="badge badge-pass">THẮNG</span>` : `<span class="badge badge-fail">THUA</span>`;
        const tagBadge = isLeader
          ? `<span class="badge badge-phase-E">Leader</span>`
          : `<span class="badge badge-phase-D">Wyckoff</span>`;
        return `
          <tr>
            <td><span class="paper-code-link mono" data-code="${escHtml(t.code)}">${escHtml(t.code)}</span></td>
            <td>${tagBadge}</td>
            <td class="mono" style="font-size:11px;">${escHtml(t.entry_date)}<br/>→ ${escHtml(t.exit_date)}</td>
            <td class="mono">${fmtNum(t.entry_adj_price, 2)} → ${fmtNum(t.exit_adj_price, 2)}</td>
            <td class="mono">${t.bars_held}p</td>
            <td class="mono ${cls}"><strong>${fmtSign(t.net_pnl_pct, 2)}</strong><br/><span style="font-size:10.5px;">(${fmtSignedVndMillions(t.net_pnl_vnd)})</span></td>
            <td>${resBadge}</td>
            <td style="white-space:normal;max-width:230px;font-size:11px;color:var(--text-secondary);">${escHtml(t.exit_reason)}</td>
          </tr>
        `;
      }).join("")}
    </tbody>
  `;

  if (closedCards) {
    closedCards.innerHTML = closedList.map((t) => {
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
              <span class="mono" style="font-size:11px;color:var(--text-muted);">${t.bars_held}p</span>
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
    }).join("");
  }
}

function renderBotLogSection(logList, logContainerId) {
  const logEl = document.getElementById(logContainerId);
  if (!logEl) return;
  if (!logList || logList.length === 0) {
    logEl.innerHTML = `<div style="padding:18px;text-align:center;color:var(--text-muted);">Chưa ghi nhận giao dịch nào.</div>`;
    return;
  }
  logEl.innerHTML = logList.map((a) => {
    const isBuy = a.action === "BUY";
    const isLeader = String(a.phase || "").includes("Leader") || String(a.reason || "").includes("[LEADER");
    const actBadge = isBuy
      ? `<span class="badge badge-pass">MUA EOD</span>`
      : `<span class="badge badge-fail">BÁN EOD</span>`;
    const leaderBadge = isLeader ? `<span class="badge badge-phase-E">Leader</span>` : "";
    const pnlPart = a.pnl_pct !== null && a.pnl_pct !== undefined
      ? `<span class="mono ${Number(a.pnl_pct) >= 0 ? "pos" : "neg"}" style="font-weight:700;">${fmtSign(a.pnl_pct, 2)}</span>`
      : `<span class="mono" style="color:var(--text-muted);">${fmtVndMillions(a.value_vnd)}</span>`;
    return `
      <div class="paper-log-item">
        <div class="paper-log-head">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span class="mono" style="color:var(--text-secondary);font-weight:700;">${escHtml(a.date)}</span>
            ${actBadge}
            ${leaderBadge}
            <span class="paper-code-link mono" data-code="${escHtml(a.code)}">${escHtml(a.code)}</span>
            <span class="mono" style="font-size:11.5px;">${Number(a.shares || 0).toLocaleString()} cp @ ${fmtNum(a.price, 2)}</span>
          </div>
          ${pnlPart}
        </div>
        <div style="font-size:11.5px;color:var(--text-secondary);line-height:1.45;">${escHtml(a.reason)}</div>
      </div>
    `;
  }).join("");
}

function applyPaperBotView(mode) {
  state.paperBotView = mode || "both";
  document.querySelectorAll("#paper-bot-view-chips .chip").forEach((ch) => {
    ch.classList.toggle("active", ch.dataset.botView === state.paperBotView);
  });
  const showF5 = state.paperBotView === "both" || state.paperBotView === "f5";
  const showW1c = state.paperBotView === "both" || state.paperBotView === "w1c";
  const isSingle = state.paperBotView !== "both";
  ["paper-dual-open-grid", "paper-dual-closed-grid", "paper-dual-log-grid"].forEach((gid) => {
    const g = document.getElementById(gid);
    if (!g) return;
    g.classList.toggle("single-col", isSingle);
    g.querySelectorAll('[data-bot-col="f5"]').forEach((el) => { el.style.display = showF5 ? "" : "none"; });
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
  const diffPctCell = (a, b, suffix = " đ%") => {
    if (a === null || a === undefined || b === null || b === undefined) return "--";
    const d = Number(a) - Number(b);
    if (Number.isNaN(d)) return "--";
    return `<span class="${d >= 0 ? "pos" : "neg"}">${d >= 0 ? "+" : ""}${d.toFixed(2)}${suffix}</span>`;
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
    const vniRangeTxt = refSum.vnindex_start && refSum.vnindex_end
      ? ` • VN-Index: ${fmtNum(refSum.vnindex_start, 2)} → ${fmtNum(refSum.vnindex_end, 2)} (${fmtSign(vniRet, 2)}, MaxDD ${fmtNum(vniDd, 2)}%)`
      : ` • VN-Index: ${fmtSign(vniRet, 2)}`;
    benchSub.textContent =
      `Chu kỳ ${refSum.start_date || "--"} → ${refSum.last_processed_date || "--"} (${refSum.sessions_count || (refSum.nav_curve || []).length} phiên)${vniRangeTxt} • Quy chuẩn cùng mốc vốn 1.00 tỷ VNĐ.`;
  }

  // 1. Main 5-column Statistical Comparison Table vs VN-Index
  const cmp = document.getElementById("paper-w1c-compare");
  if (cmp) {
    const ddNote = (ddVal) => {
      if (ddVal == null || vniDd == null) return pctCell(ddVal);
      const diff = Number(ddVal) - Number(vniDd);
      const tag = diff >= 0
        ? `<span class="pos" style="font-size:10.5px;">(nhẹ hơn VNI +${diff.toFixed(2)} đ%)</span>`
        : `<span class="neg" style="font-size:10.5px;">(sâu hơn VNI ${diff.toFixed(2)} đ%)</span>`;
      return `${pctCell(ddVal)}<br/>${tag}`;
    };
    const monthSummaryTxt = (s) => {
      if (!s || !s.total_months) return "--";
      return `<strong>${s.beat_vni_months ?? 0}/${s.total_months}</strong> tháng thắng VNI (${numCell(s.beat_vni_months_pct, 1)}%)<br/><span style="font-size:10.5px;color:var(--text-muted);">${s.positive_months ?? 0}/${s.total_months} tháng dương</span>`;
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
        "Vốn gốc quy chuẩn",
        fmtVndMillions(initCap),
        fmtVndMillions(f5.initial_capital_vnd ?? initCap),
        w ? fmtVndMillions(w.initial_capital_vnd ?? initCap) : "--",
        "—",
      ],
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
        `${pctCell(f5Alpha)} <span style="font-size:10.5px;color:var(--text-muted);">(${fmtSignedVndMillions(f5Pnl - vniPnl)})</span>`,
        w ? `<strong>${pctCell(wAlpha)}</strong> <span style="font-size:10.5px;color:var(--text-muted);">(${fmtSignedVndMillions(wPnl - vniPnl)})</span>` : "--",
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
        w ? `${diffPctCell(w.annual_volatility_pct, f5.annual_volatility_pct)} Vol` : "--",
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

    cmp.innerHTML = `
      <thead>
        <tr>
          <th>Chỉ tiêu thống kê (${escHtml(refSum.start_date || "--")} → ${escHtml(refSum.last_processed_date || "--")})</th>
          <th>VN-Index (Mua &amp; Giữ 1 tỷ)</th>
          <th>Bot F5 (${escHtml((f5 && f5.strategy_version) || "V4-2")} • Wyckoff)</th>
          <th>Bot W1c (${escHtml((w && w.strategy_version) || "W1C-2")} • Hybrid + Leader)</th>
          <th>Chênh lệch (W1c − F5)</th>
        </tr>
      </thead>
      <tbody>
        ${rows.map((r) => `<tr><td>${r[0]}</td><td class="mono">${r[1]}</td><td class="mono">${r[2]}</td><td class="mono">${r[3]}</td><td class="mono">${r[4]}</td></tr>`).join("")}
      </tbody>
    `;
  }

  // 2. 3-Regime Breakdown Table vs VN-Index
  const regTbl = document.getElementById("paper-regime-vs-vni");
  if (regTbl) {
    const f5Regs = f5.regime_vs_vnindex || [];
    const wRegsMap = {};
    ((w && w.regime_vs_vnindex) || []).forEach((x) => { wRegsMap[x.regime] = x; });
    const regLabels = {
      UPTREND: `<span class="badge badge-pass">UPTREND</span>`,
      SIDEWAYS: `<span class="badge badge-warn">SIDEWAYS</span>`,
      DOWNTREND: `<span class="badge badge-fail">DOWNTREND</span>`,
    };
    const fmtBotVsVni = (retVal, alphaVal) => {
      if (retVal === null || retVal === undefined) return "--";
      return `<strong>${pctCell(retVal)}</strong><br/><span style="font-size:10.5px;">Alpha ${pctCell(alphaVal)}</span>`;
    };
    regTbl.innerHTML = f5Regs.length === 0
      ? `<tbody><tr><td style="padding:14px;text-align:center;color:var(--text-muted);">Chưa đủ dữ liệu phân rã theo chế độ thị trường.</td></tr></tbody>`
      : `
        <thead>
          <tr>
            <th>Chế độ TT</th>
            <th>Số phiên</th>
            <th>VN-Index</th>
            <th>Bot F5 (Alpha)</th>
            <th>Bot W1c (Alpha)</th>
            <th>Tỷ trọng CP TB</th>
          </tr>
        </thead>
        <tbody>
          ${f5Regs.map((fr) => {
            const wr = wRegsMap[fr.regime] || null;
            return `<tr>
              <td>${regLabels[fr.regime] || escHtml(fr.regime)}</td>
              <td class="mono">${fr.sessions}p <span style="font-size:10.5px;color:var(--text-muted);">(${numCell(fr.sessions_pct, 1)}%)</span></td>
              <td class="mono">${pctCell(fr.vni_return_pct)}</td>
              <td class="mono">${fmtBotVsVni(fr.bot_return_pct, fr.alpha_pct)}</td>
              <td class="mono">${wr ? fmtBotVsVni(wr.bot_return_pct, wr.alpha_pct) : "--"}</td>
              <td class="mono" style="font-size:11px;">F5: ${numCell(fr.avg_exposure_pct, 1)}%${wr ? `<br/>W1c: ${numCell(wr.avg_exposure_pct, 1)}%` : ""}</td>
            </tr>`;
          }).join("")}
          <tr style="border-top:1px solid var(--border-strong);background:rgba(6,182,212,0.05);">
            <td><strong>Tổng toàn kỳ</strong></td>
            <td class="mono"><strong>${refSum.sessions_count || (refSum.nav_curve || []).length}p</strong></td>
            <td class="mono"><strong>${pctCell(vniRet)}</strong></td>
            <td class="mono">${fmtBotVsVni(f5.total_return_pct, f5Alpha)}</td>
            <td class="mono">${w ? fmtBotVsVni(w.total_return_pct, wAlpha) : "--"}</td>
            <td class="mono" style="font-size:11px;">F5: ${numCell(f5.avg_exposure_pct, 1)}%${w ? `<br/>W1c: ${numCell(w.avg_exposure_pct, 1)}%` : ""}</td>
          </tr>
        </tbody>
      `;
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
            <th>Bot F5</th>
            <th>Alpha F5</th>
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
              leaderBadge = `<span class="badge badge-info">Bot F5</span>`;
            }
            return `<tr>
              <td class="mono"><strong>${escHtml(fm.month)}</strong> <span style="font-size:10.5px;color:var(--text-muted);">(${fm.sessions}p)</span></td>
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
            <td class="mono"><strong>${pctCell(f5Alpha)}</strong><br/><span style="font-size:10px;color:var(--text-muted);">Thắng ${f5.beat_vni_months ?? 0}/${f5.total_months ?? f5Mons.length}T</span></td>
            <td class="mono">${w ? `<strong>${pctCell(w.total_return_pct)}</strong>` : "--"}</td>
            <td class="mono">${w ? `<strong>${pctCell(wAlpha)}</strong><br/><span style="font-size:10px;color:var(--text-muted);">Thắng ${w.beat_vni_months ?? 0}/${w.total_months ?? f5Mons.length}T</span>` : "--"}</td>
            <td>${w && Number(w.total_return_pct) >= Number(f5.total_return_pct) ? `<span class="badge badge-pass">Bot W1c</span>` : `<span class="badge badge-info">Bot F5</span>`}</td>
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
    const dlAct = document.getElementById("btn-dl-paper-actions");
    const dlTrd = document.getElementById("btn-dl-paper-trades");
    const dlW1cAct = document.getElementById("btn-dl-w1c-actions");
    const dlW1cTrd = document.getElementById("btn-dl-w1c-trades");
    if (dlAct) dlAct.href = withCacheBust("./data/paper_actions.csv");
    if (dlTrd) dlTrd.href = withCacheBust("./data/paper_trades.csv");
    if (dlW1cAct) dlW1cAct.href = withCacheBust("./data/w1c_actions.csv");
    if (dlW1cTrd) dlW1cTrd.href = withCacheBust("./data/w1c_trades.csv");
  }

  // Toggle Collapsible Dual-Bot Rules Panel (hidden by default)
  const rulesHeader = document.getElementById("paper-rules-toggle-header");
  const rulesBody = document.getElementById("paper-rules-body");
  const rulesBtn = document.getElementById("btn-toggle-paper-rules");
  if (rulesHeader && rulesBody && rulesBtn) {
    rulesHeader.addEventListener("click", () => {
      state.paperRulesExpanded = !state.paperRulesExpanded;
      rulesBody.style.display = state.paperRulesExpanded ? "block" : "none";
      rulesBtn.setAttribute("aria-expanded", String(state.paperRulesExpanded));
      rulesBtn.textContent = state.paperRulesExpanded ? "Ẩn quy tắc 2 Bot ▴" : "Xem quy tắc 2 Bot ▾";
    });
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

  // Update top banner subtitle context for both bots
  const subEl = document.getElementById("paper-mode-subtitle");
  if (subEl) {
    let provTag = " • [ĐÃ CHỐT SỐ LIỆU EOD 15:30 ICT]";
    if (activeData.provisional_session === "ATC_1430" && activeData.provisional_date) {
      provTag = " • [2 BOT ĐÃ KHỚP ATC 14:30 — Chờ 15:30 chỉ cập nhật số liệu]";
    } else if (activeData.provisional_session === "INTRADAY_WAIT_ATC" && activeData.provisional_date) {
      provTag = " • [TRONG PHIÊN — Chờ 14:30 quét vĩ mô & 2 Bot giao dịch ATC]";
    }
    subEl.textContent =
      `Thực chiến song song 2 Bot (${sum.start_date || "--"} → ${sum.last_processed_date || "--"}) • Vốn gốc 1.00 tỷ VNĐ/bot • T+2.5, lô 100 cp, phí 0.15% mua / 0.25% bán${provTag}.`;
  }

  // 1. Render Symmetric Dual-Bot Top KPI Hero Cards (Bot F5 & Bot W1c)
  const kpiGrid = document.getElementById("paper-kpi-grid");
  if (kpiGrid) {
    kpiGrid.classList.toggle("single-col", !hasCand);
    const f5CardHtml = buildBotHeroCardHtml({
      botClass: "bot-f5",
      badgeClass: "badge-info",
      botTitle: "Bot F5",
      versionTag: rules.strategy_version || "V4-2",
      descText: "Chống Bo cung • Tách GĐ 2 VSA ≥ 14/25 • 0.5–1.5 suất × 20% NAV",
      sum,
      openList,
      isW1c: false,
    });
    const w1cCardHtml = hasCand
      ? buildBotHeroCardHtml({
          botClass: "bot-w1c",
          badgeClass: "badge-pass",
          botTitle: "Bot W1c",
          versionTag: w1cRules.strategy_version || "W1C-2",
          descText: "Hybrid SC–AR–ST + Chống Bo cung + GĐ 2 VSA • 25% NAV + Leader",
          sum: w1cSum,
          openList: cand.live.open_positions || [],
          isW1c: true,
        })
      : "";
    kpiGrid.innerHTML = f5CardHtml + w1cCardHtml;
  }

  // 2. Render Collapsible Dual-Bot Rules Panel (Bot F5 | Bot W1c)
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

    rulesEl.innerHTML = `
      <div class="bot-rules-col">
        <div class="paper-rule-item bot-accent-f5">
          <div class="paper-rule-title" style="color:var(--cyan);">BOT 1 — Quy tắc Bot F5 (${escHtml(rules.strategy_version || "V4-2")} • Wyckoff 3 Chế độ Nâng cấp)</div>
          <div>
            • <strong>Cổng Lọc Cứng Trước Chấm Điểm (0.0đ chiều Mua):</strong> Loại tức thì mã <strong>Bo cung / làm giá thanh khoản đều</strong>, thanh khoản dưới ngưỡng, diện kiểm soát, gãy đáy nền hoặc phân phối đỉnh GĐ 3 (giữ nguyên điểm <code>hold_score</code> cho vị thế đang cầm để không ép bán hoảng loạn).<br/>
            • <strong>Tách Thang Điểm GĐ 1 &amp; GĐ 2:</strong> Mua <strong>GĐ 1 • Phase D</strong> (có SOS/LPS/Spring, điểm <strong>≥ ${rules.min_score_normal ?? 70}đ</strong>, cách KC -1.5% → +6%, R/R ≥ ${rules.min_expected_rr ?? 1.75}x, RS chịu VNI &gt; 0). Mua <strong>GĐ 2 • Phase D Tái tích lũy</strong> theo thang riêng 100đ (<strong>≥ ${rules.part2_min_score ?? 72}đ</strong>, bắt buộc đạt sàn cạn cung <strong>Pullback VSA ≥ ${rules.stage2_min_pullback_vsa_25 ?? 14}/25</strong>) khi VNI UPTREND thật (≥ MA20). Chặn GĐ 3 (≥ ${rules.block_stage3_max_risk ?? 60}đ), cấm GĐ 4 &amp; chặn mua trước GDKHQ ≤ ${rules.dividend_guard_lookahead_days ?? 12} ngày.<br/>
            • <strong>Siết 4 Cổng SIDEWAYS (gồm UPTREND bị hạ cấp khi VNI &lt; MA20):</strong> (1) VNI ≥ MA20, (2) Nến đóng ≥ ${rules.sideways_min_close_pos_pct ?? 60}% biên, (3) Ngoại + Tự doanh 20p ≥ ${rules.sideways_min_inst_net_20d_bn ?? -50} tỷ, (4) Giá ≥ ${rules.sideways_min_ma200_ratio_pct ?? 97}% MA200; tắt đảo hàng.<br/>
            • <strong>Quản trị Thoát Lệnh GĐ 2 &amp; Phân bổ Vốn (sau T+${rules.t_plus_min_hold_bars ?? 3}):</strong> Ngay khi vị thế bứt phá sang GĐ 2 Đẩy giá, <strong>ngắt hoàn toàn luật bán theo điểm Tích lũy &lt; 48đ</strong> để không bán non chân sóng — chuyển sang quản trị bằng Chốt 50% Target + <strong>Trailing Stop</strong> (-${rules.trailing_drawdown_pct_uptrend ?? 7}%/-${rules.trailing_drawdown_after_tp_pct_uptrend ?? 7.5}% ở UPTREND; -${rules.trailing_drawdown_pct ?? 6}%/-${rules.trailing_drawdown_after_tp_pct ?? 6.5}% ở SIDEWAYS) + <strong>Cảnh báo Phân phối Đỉnh GĐ 3</strong> (≥ ${rules.stage3_exit_min_risk ?? 65}đ). Tối đa <strong>${rules.max_positions_normal ?? 5} slot × ${rules.max_weight_normal_pct ?? 20}% NAV</strong> (≥ 80đ đi 1.5 suất, 70–78đ đi 0.5 suất); SIDEWAYS tối đa <strong>${rules.max_positions_sideways ?? 2} slot</strong>; DOWNTREND/FastBear <strong>0 slot</strong>.<br/>
            • <strong>Hàng rào TT hôm nay:</strong> Phân phối TT ${p3MktTxt} • Vĩ mô M9 ${m9Txt}.
          </div>
        </div>
      </div>
      <div class="bot-rules-col">
        <div class="paper-rule-item bot-accent-w1c">
          <div class="paper-rule-title" style="color:var(--emerald);">BOT 2 — Quy tắc Bot W1c (${escHtml(w1cRules.strategy_version || "W1C-2")} • Hybrid SC–AR–ST + 25% NAV + Leader)</div>
          <div>
            • <strong>Khóa Cấu Trúc Gốc SC–AR–ST Chống Bẫy Hồi Dưới MA200:</strong> Tích hợp thêm <strong>Cổng neo sự kiện dừng giảm Phase A (SC → AR → ST ≥ 36 phiên)</strong> để triệt tiêu các nhịp hồi kỹ thuật (dead-cat bounce) dưới MA200 đang dốc xuống, kết hợp trọn bộ Cổng cứng chống Bo cung, Tách thang GĐ 2 (<code>Pullback VSA ≥ ${w1cRules.stage2_min_pullback_vsa_25 ?? 14}/25</code>) và Quản trị thoát lệnh GĐ 2.<br/>
            • <strong>Phân bổ Vốn Phẳng Cố định ${w1cRules.max_weight_normal_pct ?? 25}% NAV / Mã:</strong> Bỏ cơ chế co giãn 0.5 / 1.5 suất của F5 — mỗi vị thế giải ngân đều <strong>${w1cRules.max_weight_normal_pct ?? 25}% NAV</strong> (tối đa ${w1cRules.max_positions_normal ?? 5} slot ở UPTREND, ${w1cRules.max_positions_sideways ?? 2} slot ở SIDEWAYS, 0 slot ở DOWNTREND) giúp tránh dồn vốn sai mã điểm cao giả và ăn trọn sóng mã thắng lớn.<br/>
            • <strong>Bổ sung ${w1cRules.leader_slots ?? 1} Slot Leader Sạch Bo Cung (chỉ mở trong UPTREND thật):</strong> Ưu tiên chọn 1 cổ phiếu dẫn sóng thuộc <strong>Top ${w1cRules.leader_top_liquidity ?? 30} thanh khoản khớp lệnh</strong> (GTGD TB20 ≥ ${w1cRules.leader_min_val20_bn ?? 20} tỷ, đã lọc sạch mã bo cung &amp; phân phối đỉnh), hạng lợi suất 120p <strong>≥ ${w1cRules.leader_min_rank_120d ?? 80}</strong>, <code>Giá &gt; MA20</code>, <code>MA50 &gt; MA200</code>, cách MA20 ≤ 30%.<br/>
            • <strong>Luật Gồng Sóng &amp; Thoát Lệnh Leader (sau T+${rules.t_plus_min_hold_bars ?? 3}):</strong> Không chốt non 50% ở +10% và miễn hạ tỷ trọng co slot điều kiện; chỉ thoát khi chạm <strong>Cắt lỗ -${w1cRules.leader_stop_loss_pct ?? 10}%</strong>, <strong>Trailing -${w1cRules.leader_trailing_pct ?? 20}% từ đỉnh</strong>, hoặc <strong>đóng cửa dưới MA50 đủ ${w1cRules.leader_exit_below_ma50_days ?? 2} phiên liên tiếp</strong>.
          </div>
        </div>
      </div>
    `;
  }

  // 3. Render Full-Width 3-Way Equity Curve Chart (Bot F5 vs Bot W1c vs VN-Index)
  const chartEl = document.getElementById("paper-equity-chart");
  const fbEl = document.getElementById("paper-equity-fallback");
  const metaEl = document.getElementById("paper-chart-meta");
  const navPts = sum.nav_curve || [];
  const w1cPts = (w1cSum && w1cSum.nav_curve) || [];
  const vniPts = sum.vni_curve || [];

  if (metaEl) {
    const w1cMeta = w1cSum ? ` • Bot W1c ${fmtSign(w1cSum.total_return_pct, 2)}` : "";
    metaEl.textContent = `${navPts.length} phiên (${sum.start_date || "--"} → ${sum.last_processed_date || "--"}) • Bot F5 ${fmtSign(sum.total_return_pct, 2)}${w1cMeta} vs VN-Index ${fmtSign(sum.vnindex_return_pct, 2)}`;
  }

  if (!state.charts.paper && chartEl) {
    state.charts.paper = LightweightCharts.createChart(chartEl, {
      layout: { background: { type: "solid", color: "#0a0f18" }, textColor: "#94a3b8", fontSize: 11 },
      grid: { vertLines: { color: "rgba(35,48,68,0.45)" }, horzLines: { color: "rgba(35,48,68,0.45)" } },
      handleScroll: { vertTouchDrag: false },
      rightPriceScale: { borderColor: "#233044" },
      timeScale: { borderColor: "#233044" },
    });
    state.charts.paperSeries = [
      state.charts.paper.addLineSeries({ color: "#06b6d4", lineWidth: 2.2, priceLineVisible: false }),
      state.charts.paper.addLineSeries({ color: "#10b981", lineWidth: 2.2, priceLineVisible: false }),
      state.charts.paper.addLineSeries({ color: "#f59e0b", lineWidth: 1.6, lineStyle: 2, priceLineVisible: false }),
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

  // 4. Render Synchronized Bot F5 Open Positions, Closed Trades & Daily Action Log
  renderBotOpenSection(openList, "paper-open-count", "paper-open-table", "paper-open-cards", "Bot F5");
  renderBotClosedSection(closedList, sum, "paper-closed-count", "paper-f5-closed-sub", "paper-closed-table", "paper-closed-cards", false);
  renderBotLogSection(logList, "paper-action-log");

  // 5. Render Dual-Bot Benchmark Tables vs VN-Index & Bot W1c Portfolio Sections
  renderDualBenchmarkAndW1c(payload);
  applyPaperBotView(state.paperBotView || "both");
}

document.addEventListener("DOMContentLoaded", initPaperControls);

/* ============================================================
   TAB 6 — BOT W1c PERSONAL-PORTFOLIO ATC SELL/HOLD ADVISOR
   ============================================================ */

const w1cState = { wired: false, inputRendered: false, rulesExpanded: false, result: null };

function w1cStorageKey() { return "w1c_portfolio_v1"; }

function w1cReadRows() {
  const tbody = document.getElementById("w1c-input-tbody");
  if (!tbody) return [];
  const rows = [];
  tbody.querySelectorAll("tr").forEach((tr) => {
    const code = (tr.querySelector(".w1c-code")?.value || "").trim().toUpperCase();
    const shares = parseInt(tr.querySelector(".w1c-shares")?.value || "0", 10) || 0;
    const buy = parseFloat(tr.querySelector(".w1c-buy")?.value || "0") || 0;
    const type = tr.querySelector(".w1c-type")?.value || "auto";
    if (code) rows.push({ code, shares, buy_price: buy, position_type: type });
  });
  return rows;
}

function w1cPersist() {
  try { localStorage.setItem(w1cStorageKey(), JSON.stringify(w1cReadRows())); } catch (_) {}
}

function w1cRefreshRowCount() {
  const el = document.getElementById("w1c-row-count");
  if (el) el.textContent = String(w1cReadRows().length);
}

function w1cAddRow(data) {
  const tbody = document.getElementById("w1c-input-tbody");
  if (!tbody) return;
  const d = data || { code: "", shares: "", buy_price: "", position_type: "auto" };
  const tr = document.createElement("tr");
  tr.innerHTML = `
    <td><input class="w1c-code" type="text" value="${escHtml(d.code || "")}" placeholder="VD: BFC" autocomplete="off" /></td>
    <td><input class="w1c-shares" type="number" min="0" step="1" value="${d.shares ?? ""}" placeholder="500" /></td>
    <td><input class="w1c-buy" type="number" min="0" step="0.05" value="${d.buy_price ?? ""}" placeholder="25.4" /></td>
    <td>
      <select class="w1c-type">
        <option value="auto"${d.position_type === "auto" ? " selected" : ""}>Tự động</option>
        <option value="f5"${d.position_type === "f5" ? " selected" : ""}>F5</option>
        <option value="leader"${d.position_type === "leader" ? " selected" : ""}>Leader</option>
      </select>
    </td>
    <td><button class="btn w1c-del-row" type="button" title="Xóa dòng">×</button></td>`;
  tbody.appendChild(tr);
  tr.querySelectorAll("input, select").forEach((el) => {
    el.addEventListener("input", () => { w1cPersist(); w1cRefreshRowCount(); });
    el.addEventListener("change", () => { w1cPersist(); w1cRefreshRowCount(); });
  });
  tr.querySelector(".w1c-del-row").addEventListener("click", () => {
    tr.remove(); w1cPersist(); w1cRefreshRowCount();
  });
  w1cRefreshRowCount();
}

function w1cLoadStored() {
  try {
    const raw = localStorage.getItem(w1cStorageKey());
    if (!raw) return null;
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr : null;
  } catch (_) { return null; }
}

function w1cRenderInput() {
  const tbody = document.getElementById("w1c-input-tbody");
  if (!tbody) return;
  tbody.innerHTML = "";
  const stored = w1cLoadStored();
  const rows = (stored && stored.length) ? stored : [{ code: "", shares: "", buy_price: "", position_type: "auto" }];
  rows.forEach((r) => w1cAddRow(r));
}

function w1cParsePaste(text) {
  const rows = [];
  (text || "").split(/\r?\n/).forEach((line) => {
    const t = line.trim();
    if (!t) return;
    const parts = t.split(/\s+/);
    if (parts.length < 3) return;
    const code = parts[0].toUpperCase();
    const shares = parseInt(parts[1], 10) || 0;
    const buy = parseFloat(parts[2]) || 0;
    const type = (parts[3] || "auto").toLowerCase();
    if (code && shares > 0 && buy > 0) {
      rows.push({ code, shares, buy_price: buy, position_type: (["f5", "leader"].includes(type) ? type : "auto") });
    }
  });
  return rows;
}

function w1cRecBadge(rec) {
  if (rec === "BÁN") return '<span class="badge badge-fail">BÁN</span>';
  if (rec === "GIỮ") return '<span class="badge badge-pass">GIỮ</span>';
  return '<span class="badge badge-info">--</span>';
}

function renderW1cSummary(summary, session) {
  const g = document.getElementById("w1c-summary-grid");
  if (!g) return;
  const regime = (session && session.vnindex_regime) ? session.vnindex_regime : "--";
  const pnlCls = summary.total_net_pnl_vnd >= 0 ? "var(--emerald)" : "var(--rose)";
  g.innerHTML = `
    <div class="kpi-card"><div class="kpi-label">Mã đang nắm giữ</div><div class="kpi-value mono">${summary.total_positions}</div><div class="kpi-sub">VN-Index: ${escHtml(regime)}</div></div>
    <div class="kpi-card"><div class="kpi-label">BÁN toàn bộ</div><div class="kpi-value mono neg">${summary.sell_all_count}</div><div class="kpi-sub">Cắt lỗ / trailing / gãy MA</div></div>
    <div class="kpi-card"><div class="kpi-label">BÁN 50%</div><div class="kpi-value mono" style="color:var(--amber);">${summary.sell_half_count}</div><div class="kpi-sub">Chốt mục tiêu / dưới MA20</div></div>
    <div class="kpi-card"><div class="kpi-label">GIỮ</div><div class="kpi-value mono pos">${summary.hold_count}</div><div class="kpi-sub">Chưa chạm ngưỡng thoát</div></div>
    <div class="kpi-card"><div class="kpi-label">Lãi/Lỗ ròng (ước tính)</div><div class="kpi-value mono" style="color:${pnlCls};">${fmtSignedVndMillions(summary.total_net_pnl_vnd)}</div><div class="kpi-sub">${fmtSign(summary.total_net_pnl_pct, 2)}% sau phí 0.25%</div></div>`;
}

function renderW1cResult(data) {
  if (!data) return;
  const sum = data.summary || {};
  const positions = data.positions || [];
  const unknown = data.unknown || [];
  const session = data.session || {};

  const cntEl = document.getElementById("w1c-result-count");
  if (cntEl) cntEl.textContent = String(positions.length);
  const badgeEl = document.getElementById("w1c-session-badge");
  if (badgeEl) badgeEl.textContent = session.vnindex_regime ? `VN-Index: ${session.vnindex_regime} • ${fmtNum(session.vnindex_close, 2)}` : "Phiên ATC";
  const noteEl = document.getElementById("w1c-live-session-note");
  if (noteEl) {
    const liveCount = positions.filter((p) => p.session).length;
    noteEl.textContent = `${liveCount}/${positions.length} mã có giá trong ngày (SSI)`;
  }

  renderW1cSummary(sum, session);

  const table = document.getElementById("w1c-result-table");
  if (table) {
    let body = "";
    positions.forEach((p) => {
      const pnlCls = p.net_pnl_pct >= 0 ? "pos" : "neg";
      const actionTxt = p.sell_shares > 0
        ? `Bán ${p.sell_ratio >= 1 ? "100%" : "50%"} (${p.sell_shares.toLocaleString("vi-VN")} cp)`
        : "Giữ nguyên";
      const atcTag = p.session === "ATC" ? ' <span style="color:var(--cyan);font-size:10px;">ATC</span>' : "";
      body += `<tr>
        <td><span class="paper-code-link" data-code="${escHtml(p.code)}" style="font-weight:700;cursor:pointer;">${escHtml(p.code)}</span><div style="font-size:10.5px;color:var(--text-muted);">${escHtml(p.company_name)}</div></td>
        <td class="mono">${fmtNum(p.cur_price, 2)}${atcTag}</td>
        <td class="mono ${p.change_pct >= 0 ? "pos" : "neg"}">${fmtSign(p.change_pct, 1)}</td>
        <td class="mono ${pnlCls}">${fmtSign(p.net_pnl_pct, 1)}<div style="font-size:10px;color:var(--text-muted);">${fmtSignedVndMillions(p.net_pnl_vnd)}</div></td>
        <td class="mono">${p.ma20 != null ? fmtNum(p.ma20, 2) : "--"}</td>
        <td class="mono">${p.ma50 != null ? fmtNum(p.ma50, 2) : "--"}</td>
        <td class="mono" style="font-size:11px;">Đỉnh ${fmtNum(p.peak, 2)}<br/>TS ${p.trailing_stop != null ? fmtNum(p.trailing_stop, 2) : "--"} / SL ${fmtNum(p.stop_loss, 2)}</td>
        <td>${w1cRecBadge(p.recommendation)}<div style="font-size:10.5px;color:var(--text-muted);">${p.position_type === "leader" ? "Leader" : "F5"}</div></td>
        <td><strong>${actionTxt}</strong><div style="font-size:10.5px;color:var(--text-muted);margin-top:2px;">${escHtml(p.reason)}</div></td>
      </tr>`;
    });
    table.innerHTML = `<thead><tr><th>Mã</th><th>Giá hiện tại</th><th>1D%</th><th>Lãi/Lỗ</th><th>MA20</th><th>MA50</th><th>Đỉnh / TS / SL</th><th>Khuyến nghị</th><th>Hành động ATC</th></tr></thead><tbody>${body}</tbody>`;
  }

  const cards = document.getElementById("w1c-result-cards");
  if (cards) {
    cards.innerHTML = positions.map((p) => `
      <div class="m-stock-card">
        <div style="display:flex;justify-content:space-between;align-items:center;">
          <strong class="paper-code-link" data-code="${escHtml(p.code)}" style="cursor:pointer;">${escHtml(p.code)}</strong>
          ${w1cRecBadge(p.recommendation)}
        </div>
        <div class="mono" style="margin:4px 0;">${fmtNum(p.cur_price, 2)} • ${fmtSign(p.net_pnl_pct, 1)}</div>
        <div style="font-size:11px;color:var(--text-secondary);">${escHtml(p.reason)}</div>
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
}

async function w1cSubmit() {
  const rows = w1cReadRows().filter((r) => r.code && r.shares > 0 && r.buy_price > 0);
  if (!rows.length) { showToast("Hãy nhập ít nhất 1 mã có số lượng và giá mua hợp lệ."); return; }
  const btn = document.getElementById("btn-w1c-advise");
  if (btn) { btn.disabled = true; btn.textContent = "Đang tư vấn..."; }
  try {
    const resp = await fetch("/api/w1c-advise", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ positions: rows }),
    });
    if (!resp.ok) {
      const t = await resp.text();
      throw new Error(t || `HTTP ${resp.status}`);
    }
    const data = await resp.json();
    w1cState.result = data;
    renderW1cResult(data);
    showToast("Đã tư vấn xong danh mục phiên ATC.");
  } catch (err) {
    showToast(`Lỗi tư vấn ATC: ${err.message || err}`);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = "Tư vấn ATC ngay"; }
  }
}

function initW1cAdvisorControls() {
  if (w1cState.wired) return;
  w1cState.wired = true;

  const addBtn = document.getElementById("btn-w1c-add-row");
  if (addBtn) addBtn.addEventListener("click", () => { w1cAddRow(null); w1cPersist(); });

  const clearBtn = document.getElementById("btn-w1c-clear");
  if (clearBtn) clearBtn.addEventListener("click", () => {
    try { localStorage.removeItem(w1cStorageKey()); } catch (_) {}
    w1cState.result = null;
    w1cRenderInput();
    showToast("Đã xóa danh mục.");
  });

  const pasteBtn = document.getElementById("btn-w1c-paste");
  if (pasteBtn) pasteBtn.addEventListener("click", () => {
    const txt = document.getElementById("w1c-paste")?.value || "";
    const rows = w1cParsePaste(txt);
    if (!rows.length) { showToast("Không nhận dạng được dòng nào (cần MÃ SỐLƯỢNG GIÁMUA)."); return; }
    try { localStorage.setItem(w1cStorageKey(), JSON.stringify(rows)); } catch (_) {}
    w1cRenderInput();
    document.getElementById("w1c-paste").value = "";
    showToast(`Đã nạp ${rows.length} mã.`);
  });

  const adviseBtn = document.getElementById("btn-w1c-advise");
  if (adviseBtn) adviseBtn.addEventListener("click", w1cSubmit);

  const rulesHeader = document.getElementById("w1c-rules-toggle-header");
  const rulesBody = document.getElementById("w1c-rules-body");
  const rulesBtn = document.getElementById("btn-toggle-w1c-rules");
  if (rulesHeader && rulesBody && rulesBtn) {
    rulesHeader.addEventListener("click", () => {
      w1cState.rulesExpanded = !w1cState.rulesExpanded;
      rulesBody.style.display = w1cState.rulesExpanded ? "block" : "none";
      rulesBtn.textContent = w1cState.rulesExpanded ? "Ẩn luật bán ▴" : "Xem luật bán ▾";
      rulesBtn.setAttribute("aria-expanded", String(w1cState.rulesExpanded));
    });
  }

  const resultPanel = document.getElementById("w1c-result-panel");
  if (resultPanel) {
    resultPanel.addEventListener("click", (ev) => {
      const link = ev.target.closest(".paper-code-link");
      if (link && link.dataset.code) openStockFromPaper(link.dataset.code);
    });
  }
}

function loadW1cAdvisor() {
  initW1cAdvisorControls();
  if (!w1cState.inputRendered) {
    w1cState.inputRendered = true;
    w1cRenderInput();
  } else {
    w1cRefreshRowCount();
  }
  if (w1cState.result) renderW1cResult(w1cState.result);
}
