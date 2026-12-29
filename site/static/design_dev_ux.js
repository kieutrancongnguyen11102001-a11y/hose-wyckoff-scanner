/* ==========================================================================
   HOSE STOCKS · WYCKOFF — APPLE HIG INTERACTIVE CONTROLLER (`staging_ui_design_dev`)
   1. macOS Sequoia Sliding Pill Segmented Control Physics
   2. Smooth Cubic-Spline Apple Stocks VN-Index Canvas Widget + iOS Scrubbing
   3. Apple Bento Overview Widgets (Mini-Tiles & 3-Counter Activity Card)
   4. Apple Fitness / Health Circular Progress Ring on Stock Detail Hero
   5. macOS Spotlight Search (Cmd+K / Ctrl+K)
   ========================================================================== */

(function () {
  "use strict";

  /* ==================== 1. MACOS SLIDING PILL NAV GLIDER ==================== */
  function updateAppleNavGlider() {
    const nav = document.getElementById("apple-main-nav");
    const glider = document.getElementById("apple-nav-glider");
    if (!nav || !glider || window.innerWidth <= 768) return;
    const activeBtn = nav.querySelector(".tab-btn.active");
    if (!activeBtn) return;
    const navRect = nav.getBoundingClientRect();
    const btnRect = activeBtn.getBoundingClientRect();
    if (btnRect.width <= 0) return;
    const x = btnRect.left - navRect.left;
    glider.style.width = `${Math.round(btnRect.width)}px`;
    glider.style.transform = `translate3d(${Math.round(x)}px, 0, 0)`;
  }

  function syncStickyMetrics() {
    const topbar = document.querySelector(".topbar");
    if (topbar) {
      const h = Math.round(topbar.getBoundingClientRect().height);
      document.documentElement.style.setProperty("--sticky-offset", `${h + 14}px`);
    }
    document.body.classList.toggle("dd-scrolled", window.scrollY > 6);
    updateAppleNavGlider();
  }

  window.addEventListener("scroll", () => {
    document.body.classList.toggle("dd-scrolled", window.scrollY > 6);
  }, { passive: true });
  window.addEventListener("resize", syncStickyMetrics, { passive: true });

  /* ==================== 2. SMOOTH APPLE STOCKS SPLINE CANVAS CHART ==================== */
  let vniChartState = {
    points: [],
    hoverIdx: -1,
    lockedIdx: -1,
    rafId: 0,
  };

  function getAppleCanvasColors() {
    const isLight = document.documentElement.getAttribute("data-theme") !== "dark";
    return isLight
      ? {
          up: "#24b34b",
          down: "#ff3b30",
          fillUpTop: "rgba(52, 199, 89, 0.28)",
          fillUpBot: "rgba(52, 199, 89, 0.0)",
          fillDownTop: "rgba(255, 59, 48, 0.24)",
          fillDownBot: "rgba(255, 59, 48, 0.0)",
          ma20: "rgba(0, 113, 227, 0.45)",
          scrub: "rgba(29, 29, 31, 0.35)",
          dotRing: "#ffffff",
        }
      : {
          up: "#30d158",
          down: "#ff453a",
          fillUpTop: "rgba(48, 209, 88, 0.32)",
          fillUpBot: "rgba(48, 209, 88, 0.0)",
          fillDownTop: "rgba(255, 69, 58, 0.28)",
          fillDownBot: "rgba(255, 69, 58, 0.0)",
          ma20: "rgba(10, 132, 255, 0.52)",
          scrub: "rgba(245, 245, 247, 0.45)",
          dotRing: "#1c1c1e",
        };
  }

  function traceSmoothSpline(ctx, coords) {
    if (!coords.length) return;
    ctx.moveTo(coords[0][0], coords[0][1]);
    for (let i = 0; i < coords.length - 1; i++) {
      const [x0, y0] = coords[i];
      const [x1, y1] = coords[i + 1];
      const cx = (x0 + x1) / 2;
      ctx.quadraticCurveTo(x0, y0, cx, (y0 + y1) / 2);
    }
    const last = coords[coords.length - 1];
    ctx.lineTo(last[0], last[1]);
  }

  function drawVniCanvas() {
    const canvas = document.getElementById("dd-vni-canvas");
    const lblEl = document.getElementById("dd-vni-canvas-lbl");
    const valEl = document.getElementById("dd-vni-canvas-val");
    if (!canvas || !vniChartState.points.length) return;

    const pts = vniChartState.points;
    const rect = canvas.getBoundingClientRect();
    const cssW = Math.max(130, Math.round(rect.width || 182));
    const cssH = Math.max(44, Math.round(rect.height || 52));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    if (canvas.width !== cssW * dpr || canvas.height !== cssH * dpr) {
      canvas.width = cssW * dpr;
      canvas.height = cssH * dpr;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);

    const colors = getAppleCanvasColors();
    let minV = Infinity;
    let maxV = -Infinity;
    for (const p of pts) {
      if (p.close < minV) minV = p.close;
      if (p.close > maxV) maxV = p.close;
      if (p.ma20 && p.ma20 < minV) minV = p.ma20;
      if (p.ma20 && p.ma20 > maxV) maxV = p.ma20;
    }
    const padY = (maxV - minV) * 0.14 || 1;
    minV -= padY;
    maxV += padY;

    const pad = { l: 4, r: 6, t: 5, b: 5 };
    const plotW = cssW - pad.l - pad.r;
    const plotH = cssH - pad.t - pad.b;
    const xAt = (i) => pad.l + (i / Math.max(1, pts.length - 1)) * plotW;
    const yAt = (v) => pad.t + (1 - (v - minV) / (maxV - minV)) * plotH;

    const coords = pts.map((p, i) => [xAt(i), yAt(p.close)]);
    const isUp = pts[pts.length - 1].close >= pts[0].close;
    const strokeCol = isUp ? colors.up : colors.down;

    // Lush Apple Stocks vertical area wash
    const grad = ctx.createLinearGradient(0, pad.t, 0, cssH - pad.b);
    grad.addColorStop(0, isUp ? colors.fillUpTop : colors.fillDownTop);
    grad.addColorStop(1, isUp ? colors.fillUpBot : colors.fillDownBot);

    ctx.beginPath();
    traceSmoothSpline(ctx, coords);
    ctx.lineTo(coords[coords.length - 1][0], cssH - pad.b);
    ctx.lineTo(coords[0][0], cssH - pad.b);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    // Subtle MA20 reference spline
    const maCoords = [];
    pts.forEach((p, i) => {
      if (p.ma20) maCoords.push([xAt(i), yAt(p.ma20)]);
    });
    if (maCoords.length > 2) {
      ctx.save();
      ctx.setLineDash([3, 3]);
      ctx.strokeStyle = colors.ma20;
      ctx.lineWidth = 1.15;
      ctx.beginPath();
      traceSmoothSpline(ctx, maCoords);
      ctx.stroke();
      ctx.restore();
    }

    // Main smooth Apple Stocks spline
    ctx.strokeStyle = strokeCol;
    ctx.lineWidth = 2;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    traceSmoothSpline(ctx, coords);
    ctx.stroke();

    // iOS Scrubbing Vertical Line & Pill Dot
    const activeIdx =
      vniChartState.hoverIdx >= 0
        ? vniChartState.hoverIdx
        : vniChartState.lockedIdx >= 0
          ? vniChartState.lockedIdx
          : pts.length - 1;
    const pt = pts[activeIdx];
    const [ax, ay] = coords[activeIdx];

    if (vniChartState.hoverIdx >= 0 || vniChartState.lockedIdx >= 0) {
      ctx.strokeStyle = colors.scrub;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(ax, pad.t);
      ctx.lineTo(ax, cssH - pad.b);
      ctx.stroke();
    }

    ctx.beginPath();
    ctx.arc(ax, ay, 3.8, 0, Math.PI * 2);
    ctx.fillStyle = strokeCol;
    ctx.fill();
    ctx.lineWidth = 1.75;
    ctx.strokeStyle = colors.dotRing;
    ctx.stroke();

    const deltaEl = document.getElementById("dd-vni-canvas-delta");
    if (lblEl && valEl && pt) {
      const shortDate = String(pt.time || "").slice(5);
      lblEl.textContent = vniChartState.lockedIdx >= 0 ? `VNI · ${shortDate} •` : `VNI · ${shortDate}`;
      valEl.textContent = Number(pt.close).toFixed(1);
      if (deltaEl) {
        const refClose = activeIdx > 0 ? Number(pts[activeIdx - 1].close) : Number(pts[0].close);
        const pct = refClose > 0 ? ((Number(pt.close) / refClose) - 1) * 100 : 0;
        deltaEl.textContent = `${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%`;
        deltaEl.className = `ec-delta-pill ec-delta-pill-xs ${pct >= 0 ? "is-pos" : "is-neg"}`;
      }
    }
  }

  function wireVniCanvasEvents() {
    const box = document.getElementById("dd-vni-canvas-box");
    const canvas = document.getElementById("dd-vni-canvas");
    if (!box || !canvas || box.dataset.wired) return;
    box.dataset.wired = "1";

    const indexFromEvent = (ev) => {
      const rect = canvas.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
      return Math.round(ratio * (vniChartState.points.length - 1));
    };

    box.addEventListener("mousemove", (ev) => {
      if (!vniChartState.points.length) return;
      vniChartState.hoverIdx = indexFromEvent(ev);
      cancelAnimationFrame(vniChartState.rafId);
      vniChartState.rafId = requestAnimationFrame(drawVniCanvas);
    });

    box.addEventListener("mouseleave", () => {
      vniChartState.hoverIdx = -1;
      cancelAnimationFrame(vniChartState.rafId);
      vniChartState.rafId = requestAnimationFrame(drawVniCanvas);
    });

    box.addEventListener("click", (ev) => {
      if (!vniChartState.points.length) return;
      const idx = indexFromEvent(ev);
      vniChartState.lockedIdx = vniChartState.lockedIdx === idx ? -1 : idx;
      drawVniCanvas();
    });
  }

  /* ==================== 3. APPLE BENTO WIDGET ENHANCEMENT ==================== */
  function enhanceAppleBentoWidgets() {
    const bar = document.getElementById("trader-briefing-bar");
    if (!bar || bar.dataset.appleEnhanced === "1") return;
    const cells = bar.querySelectorAll(".tb-cell");
    if (cells.length < 3) return;
    bar.dataset.appleEnhanced = "1";

    const ov = (typeof state !== "undefined" && state.overview) || {};
    const radar = ov.market_radar || {};
    const deriv = radar.derivatives_vn30f1m || {};
    const atc = ov.atc_watchlist || {};

    // Bento Card 1: Market Regime + Smooth Apple Stocks VN-Index Canvas
    const cell1 = cells[0];
    const main1 = cell1.querySelector(".tb-main");
    const sub1 = cell1.querySelector(".tb-sub");
    if (main1 && sub1 && !cell1.querySelector("#dd-vni-canvas-box")) {
      const split = document.createElement("div");
      split.className = "dd-vni-cell-split";
      const txtWrap = document.createElement("div");
      txtWrap.className = "dd-vni-text";
      txtWrap.appendChild(main1);
      txtWrap.appendChild(sub1);

      const canvasBox = document.createElement("div");
      canvasBox.id = "dd-vni-canvas-box";
      canvasBox.className = "dd-canvas-box ec-plot-surface";
      canvasBox.title = "Rê chuột để xem từng phiên VN-Index & MA20";
      canvasBox.innerHTML = `
        <div class="dd-canvas-meta">
          <span id="dd-vni-canvas-lbl">VNI 60p</span>
          <span style="display:inline-flex;align-items:center;gap:5px;">
            <strong id="dd-vni-canvas-val">--</strong>
            <span id="dd-vni-canvas-delta" class="ec-delta-pill ec-delta-pill-xs is-neutral">--</span>
          </span>
        </div>
        <canvas id="dd-vni-canvas" width="182" height="52" aria-label="Biểu đồ VN-Index 60 phiên"></canvas>
      `;
      split.appendChild(txtWrap);
      split.appendChild(canvasBox);
      cell1.appendChild(split);
    }

    // Bento Card 2: Derivatives Mini-Tiles (Apple Bento Tile layout, zero duplicate text)
    const cell2 = cells[1];
    if (cell2 && radar.available && deriv.close && !cell2.querySelector(".apple-deriv-grid")) {
      const main2 = cell2.querySelector(".tb-main");
      const sub2 = cell2.querySelector(".tb-sub");
      if (main2) {
        main2.textContent = `${deriv.contract || "VN30F1M"} · ${Number(deriv.close).toLocaleString("vi-VN")} đ`;
      }
      if (sub2) {
        const midDelta = radar.vnmid_vs_vn30_20d_pct !== undefined
          ? `${Number(radar.vnmid_vs_vn30_20d_pct) >= 0 ? "+" : ""}${Number(radar.vnmid_vs_vn30_20d_pct).toFixed(2)}%`
          : "--";
        sub2.textContent = `Midcap so với VN30 (20p): ${midDelta} · Tỷ lệ PS/CS ${deriv.deriv_to_spot_ratio ?? "--"}x`;
      }

      const bSign = (deriv.basis_pts || 0) >= 0 ? "+" : "";
      const basisCls = (deriv.basis_pts || 0) >= 0 ? "pos" : "neg";
      const mcVal = radar.mcclellan_osc !== undefined ? Number(radar.mcclellan_osc).toFixed(1) : "--";
      const mcCls = Number(radar.mcclellan_osc || 0) >= 0 ? "pos" : "neg";

      const grid = document.createElement("div");
      grid.className = "apple-deriv-grid";
      grid.innerHTML = `
        <div class="apple-mini-tile">
          <span class="apple-mini-lbl">Basis</span>
          <span class="apple-mini-val ${basisCls}">${bSign}${deriv.basis_pts}đ</span>
        </div>
        <div class="apple-mini-tile">
          <span class="apple-mini-lbl">Hợp đồng mở</span>
          <span class="apple-mini-val">${Number(deriv.open_interest || 0).toLocaleString("vi-VN")}</span>
        </div>
        <div class="apple-mini-tile">
          <span class="apple-mini-lbl">McClellan</span>
          <span class="apple-mini-val ${mcCls}">${mcVal}</span>
        </div>
      `;
      cell2.appendChild(grid);
    }

    // Bento Card 3: Apple Activity 3-Counter Tiles for ATC Signals
    const cell3 = cells[2];
    if (cell3 && !cell3.querySelector(".apple-atc-counters")) {
      const buyCnt = Number(atc.buy_ready_count ?? (atc.buy_ready || []).length ?? 0);
      const nearCnt = Number(atc.near_watch_count ?? (atc.near_watch || []).length ?? 0);
      const sellCnt = Number(atc.sell_alerts_count ?? (atc.sell_alerts || []).length ?? 0);

      const oldMain = cell3.querySelector(".tb-main");
      const oldActions = cell3.querySelector(".tb-actions");
      if (oldMain) oldMain.style.display = "none";
      if (oldActions) oldActions.style.display = "none";

      const counters = document.createElement("div");
      counters.className = "apple-atc-counters";
      counters.innerHTML = `
        <button type="button" class="apple-atc-tile" data-apple-atc="buy_ready">
          <span class="apple-atc-num pos">${buyCnt}</span>
          <span class="apple-atc-lbl">Đạt chuẩn Mua</span>
        </button>
        <button type="button" class="apple-atc-tile" data-apple-atc="near_watch">
          <span class="apple-atc-num gold-text">${nearCnt}</span>
          <span class="apple-atc-lbl">Sát điểm nổ</span>
        </button>
        <button type="button" class="apple-atc-tile" data-apple-atc="sell_alerts">
          <span class="apple-atc-num ${sellCnt > 0 ? "neg" : ""}">${sellCnt}</span>
          <span class="apple-atc-lbl">Cảnh báo Bán</span>
        </button>
      `;
      cell3.appendChild(counters);

      counters.querySelectorAll("[data-apple-atc]").forEach((tile) => {
        tile.addEventListener("click", () => {
          const targetTab = tile.dataset.appleAtc;
          bar.querySelector(`[data-jump-atc="${targetTab}"]`)?.click();
        });
      });
    }

    if (Array.isArray(ov.vnindex_series)) {
      vniChartState.points = ov.vnindex_series.slice(-60);
      wireVniCanvasEvents();
      drawVniCanvas();
    }

    syncAtcCompactClass();
    syncStickyMetrics();

    if (!bar.dataset.urlStageChecked) {
      bar.dataset.urlStageChecked = "1";
      const qsStage = new URLSearchParams(window.location.search).get("stage");
      if (qsStage === "2") {
        document.querySelector('#cycle-breadth-bar .cycle-pill-btn[data-stage="STAGE_2_MARKUP"]')?.click();
      }
    }
  }

  function syncAtcCompactClass() {
    const panel = document.getElementById("atc-screener-panel");
    const body = document.getElementById("atc-panel-body");
    if (!panel || !body) return;
    panel.classList.toggle("dd-compact-atc", body.style.display === "none");
  }

  /* ==================== 4. CONCISE SINGLE-NUMBER SCORE & SEGMENTED SUBTABS ICONS ==================== */
  function enhanceDetailSubtabsIcons() {
    const bar = document.getElementById("detail-subtabs-bar");
    if (!bar || bar.dataset.appleIcons === "1") return;
    bar.dataset.appleIcons = "1";
    const icons = {
      plan: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" aria-hidden="true"><path d="M9 12l2 2 4-4"/><rect x="3" y="4" width="18" height="16" rx="3"/></svg>',
      metrics: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" aria-hidden="true"><path d="M4 19h16"/><path d="M7 15v-4M12 15V7M17 15v-6"/></svg>',
      phases: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" aria-hidden="true"><path d="M3 16l4-5 4 3 5-7 5 4"/><circle cx="16" cy="7" r="1.5"/></svg>',
    };
    bar.querySelectorAll(".chip[data-det-tab]").forEach((btn) => {
      const key = btn.dataset.detTab;
      if (icons[key] && !btn.querySelector("svg")) {
        btn.insertAdjacentHTML("afterbegin", icons[key]);
      }
    });
  }

  function ensureAppleScoreRing() {
    enhanceDetailSubtabsIcons();
    const scoreWrap = document.querySelector(".stock-hero-score");
    const scoreValEl = document.getElementById("det-score");
    const lblEl = document.getElementById("det-score-label");
    if (!scoreWrap || !scoreValEl) return;

    scoreValEl.classList.add("sr-only");

    let singleEl = document.getElementById("apple-score-single");
    if (!singleEl) {
      singleEl = document.createElement("div");
      singleEl.id = "apple-score-single";
      singleEl.className = "apple-score-single mono";
      singleEl.textContent = "--";

      const track = document.createElement("div");
      track.className = "apple-score-bar-track";
      track.setAttribute("aria-hidden", "true");
      track.innerHTML = '<div class="apple-score-bar-fill" id="apple-score-bar-fill"></div>';

      scoreWrap.innerHTML = "";
      if (lblEl) scoreWrap.appendChild(lblEl);
      scoreWrap.appendChild(singleEl);
      scoreWrap.appendChild(track);
      scoreWrap.appendChild(scoreValEl);
    }

    const updateScore = () => {
      const raw = (scoreValEl.textContent || "").trim();
      const match = raw.match(/(\d+(?:\.\d+)?)/);
      const fill = document.getElementById("apple-score-bar-fill");
      const out = document.getElementById("apple-score-single");
      if (!out || !fill) return;
      if (!match) {
        out.textContent = "--";
        fill.style.width = "0%";
        return;
      }
      const val = Math.max(0, Math.min(100, parseFloat(match[1])));
      out.textContent = val.toFixed(1);
      fill.style.width = `${val}%`;

      const col = scoreValEl.style.color || (val >= 75 ? "var(--emerald)" : val >= 60 ? "var(--accent)" : "var(--amber)");
      out.style.color = col;
      fill.style.background = col;
    };

    const obs = new MutationObserver(updateScore);
    obs.observe(scoreValEl, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ["style"] });
    updateScore();
  }

  /* ==================== 5. MACOS SPOTLIGHT SEARCH (CMD+K / CTRL+K) ==================== */
  let cmdActiveIdx = 0;
  let cmdItems = [];

  function openSpotlight(initialQuery = "") {
    const backdrop = document.getElementById("dd-cmd-backdrop");
    const input = document.getElementById("dd-cmd-input");
    if (!backdrop || !input) return;
    backdrop.classList.add("open");
    backdrop.setAttribute("aria-hidden", "false");
    input.value = initialQuery;
    cmdActiveIdx = 0;
    renderSpotlightResults(initialQuery);
    setTimeout(() => input.focus(), 15);
  }

  function closeSpotlight() {
    const backdrop = document.getElementById("dd-cmd-backdrop");
    if (!backdrop) return;
    backdrop.classList.remove("open");
    backdrop.setAttribute("aria-hidden", "true");
  }

  function buildSpotlightActions() {
    return [
      { type: "action", key: "tab:screener", title: "Sàng lọc & Biểu đồ Wyckoff", sub: "Danh sách cổ phiếu & đồ thị 5 Phase", badge: "Sàng lọc" },
      { type: "action", key: "tab:market", title: "Thị trường, Phái sinh & Ngành", sub: "Radar VN30F1M & xếp hạng ngành ICB", badge: "Thị trường" },
      { type: "action", key: "tab:backtest", title: "Kiểm định Out-of-Sample (OOS)", sub: "Hiệu quả thực nghiệm & độ nhạy tham số", badge: "Kiểm định" },
      { type: "action", key: "tab:paper", title: "2 Bot Thực chiến (Bot AI & Bot W1c)", sub: "Tăng trưởng NAV & danh mục tự động", badge: "2 Bot" },
      { type: "action", key: "tab:w1c-advise", title: "Danh mục Cá nhân & Cố vấn ATC", sub: "Quản trị T+2.5 & sức mua tiền mặt", badge: "Danh mục" },
      { type: "action", key: "filter:gd1d", title: "Lọc nhanh: GĐ 1 Tích lũy · Phase D", sub: "Các cổ phiếu sát điểm bứt phá", badge: "Bộ lọc" },
      { type: "action", key: "theme:toggle", title: "Chuyển chế độ Sáng / Tối (Cupertino)", sub: "Đổi giao diện Apple Light / Dark", badge: "Giao diện" },
      { type: "action", key: "modal:guide", title: "Cẩm nang Chu kỳ Wyckoff & Sàn HOSE", sub: "Tóm tắt quy tắc 4 giai đoạn & T+2.5", badge: "Cẩm nang" },
    ];
  }

  function renderSpotlightResults(rawQuery) {
    const box = document.getElementById("dd-cmd-results");
    if (!box) return;
    const q = (rawQuery || "").trim().toLowerCase();
    const stocks = (typeof state !== "undefined" && state.overview && state.overview.all_stocks) || [];

    const matchedStocks = [];
    for (const s of stocks) {
      const code = String(s.code || "");
      const name = String(s.name || "");
      const sec = String(s.sector || "");
      if (!q) {
        if (s.stage === "STAGE_1_ACCUMULATION" && (s.score || 0) >= 65) matchedStocks.push(s);
      } else if (
        code.toLowerCase().includes(q) ||
        name.toLowerCase().includes(q) ||
        sec.toLowerCase().includes(q)
      ) {
        matchedStocks.push(s);
      }
    }

    matchedStocks.sort((a, b) => {
      if (q) {
        const aStarts = String(a.code || "").toLowerCase().startsWith(q) ? 1 : 0;
        const bStarts = String(b.code || "").toLowerCase().startsWith(q) ? 1 : 0;
        if (aStarts !== bStarts) return bStarts - aStarts;
      }
      return (Number(b.score) || 0) - (Number(a.score) || 0);
    });

    const topStocks = matchedStocks.slice(0, q ? 12 : 6);
    const actions = buildSpotlightActions().filter(
      (a) => !q || a.title.toLowerCase().includes(q) || a.sub.toLowerCase().includes(q)
    );

    cmdItems = [];
    let html = "";

    if (topStocks.length) {
      html += `<div class="dd-cmd-group-lbl">${q ? `Cổ phiếu HOSE (${matchedStocks.length})` : "Cổ phiếu التích lũy nổi bật"}</div>`.replace("التích", "Tích");
      topStocks.forEach((s) => {
        const idx = cmdItems.length;
        cmdItems.push({ type: "stock", code: s.code });
        const stInfo = typeof stageBadgeInfo === "function" ? stageBadgeInfo(s.stage) : { short: "GĐ", cls: "badge-neutral" };
        const chg = Number(s.ret_1d_pct ?? s.change_1d_pct ?? 0);
        const chgCls = chg >= 0 ? "pos" : "neg";
        const chgTxt = `${chg >= 0 ? "+" : ""}${chg.toFixed(1)}%`;
        const priceTxt = s.close ? Number(s.close).toFixed(2) : "--";
        html += `
          <button type="button" class="dd-cmd-item ${idx === cmdActiveIdx ? "active" : ""}" data-cmd-idx="${idx}">
            <span class="dd-cmd-item-left">
              <span class="dd-cmd-ticker">${s.code}</span>
              <span class="badge ${stInfo.cls}">${stInfo.short}</span>
              <span class="dd-cmd-desc">${s.phase || ""} · ${s.sector || s.name || ""}</span>
            </span>
            <span class="dd-cmd-item-right">
              <span>${priceTxt}</span>
              <span class="${chgCls}">${chgTxt}</span>
              <span class="badge badge-neutral">${Math.round(Number(s.score || 0))}đ</span>
            </span>
          </button>
        `;
      });
    }

    if (actions.length) {
      html += `<div class="dd-cmd-group-lbl">Chế độ xem &amp; Tác vụ nhanh</div>`;
      actions.forEach((a) => {
        const idx = cmdItems.length;
        cmdItems.push(a);
        html += `
          <button type="button" class="dd-cmd-item ${idx === cmdActiveIdx ? "active" : ""}" data-cmd-idx="${idx}">
            <span class="dd-cmd-item-left">
              <span class="dd-cmd-ticker" style="min-width:auto;font-weight:600;">${a.title}</span>
              <span class="dd-cmd-desc">${a.sub}</span>
            </span>
            <span class="dd-cmd-item-right"><span class="badge badge-neutral">${a.badge}</span></span>
          </button>
        `;
      });
    }

    if (!cmdItems.length) {
      html = `<div class="dd-cmd-group-lbl" style="padding:22px 12px;text-align:center;">Không tìm thấy kết quả phù hợp với "${rawQuery}"</div>`;
    }

    box.innerHTML = html;
    box.querySelectorAll(".dd-cmd-item").forEach((btn) => {
      btn.addEventListener("mouseenter", () => {
        cmdActiveIdx = Number(btn.dataset.cmdIdx);
        updateSpotlightSelection();
      });
      btn.addEventListener("click", () => executeSpotlightItem(cmdItems[Number(btn.dataset.cmdIdx)]));
    });
  }

  function updateSpotlightSelection() {
    const items = document.querySelectorAll("#dd-cmd-results .dd-cmd-item");
    items.forEach((el, i) => {
      const isAct = i === cmdActiveIdx;
      el.classList.toggle("active", isAct);
      if (isAct) el.scrollIntoView({ block: "nearest" });
    });
  }

  function executeSpotlightItem(item) {
    if (!item) return;
    closeSpotlight();
    if (item.type === "stock") {
      if (typeof applyTabLayout === "function") applyTabLayout("screener");
      if (typeof selectStock === "function") {
        selectStock(item.code, { openChartOnMobile: window.innerWidth <= 768 });
      }
      updateAppleNavGlider();
      return;
    }
    if (item.key.startsWith("tab:")) {
      if (typeof applyTabLayout === "function") applyTabLayout(item.key.slice(4));
      updateAppleNavGlider();
    } else if (item.key === "filter:gd1d") {
      if (typeof applyTabLayout === "function") applyTabLayout("screener");
      document.querySelector('#stage-chips [data-stage="STAGE_1_ACCUMULATION"]')?.click();
      const ph = document.getElementById("filter-phase");
      if (ph) {
        ph.value = "Phase D";
        ph.dispatchEvent(new Event("change", { bubbles: true }));
      }
      updateAppleNavGlider();
    } else if (item.key === "theme:toggle") {
      document.getElementById("btn-theme-toggle")?.click();
    } else if (item.key === "modal:guide") {
      document.getElementById("btn-open-guide")?.click();
    }
  }

  function wireSpotlight() {
    const backdrop = document.getElementById("dd-cmd-backdrop");
    const input = document.getElementById("dd-cmd-input");
    const hintBtn = document.getElementById("dd-kbd-hint");
    if (!backdrop || !input) return;

    hintBtn?.addEventListener("click", () => openSpotlight(""));
    backdrop.addEventListener("click", (ev) => {
      if (ev.target === backdrop) closeSpotlight();
    });

    input.addEventListener("input", () => {
      cmdActiveIdx = 0;
      renderSpotlightResults(input.value);
    });

    input.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        if (cmdItems.length) {
          cmdActiveIdx = (cmdActiveIdx + 1) % cmdItems.length;
          updateSpotlightSelection();
        }
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        if (cmdItems.length) {
          cmdActiveIdx = (cmdActiveIdx - 1 + cmdItems.length) % cmdItems.length;
          updateSpotlightSelection();
        }
      } else if (ev.key === "Enter") {
        ev.preventDefault();
        executeSpotlightItem(cmdItems[cmdActiveIdx]);
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        closeSpotlight();
      }
    });

    document.addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        if (backdrop.classList.contains("open")) closeSpotlight();
        else openSpotlight("");
      } else if (ev.key === "Escape" && backdrop.classList.contains("open")) {
        closeSpotlight();
      }
    });
  }

  /* ==================== 6. NATIVE IOS MOBILE UX (PROGRESSIVE OVERVIEW & TOUCH ERGONOMICS) ==================== */
  let navOriginalAnchor = null;

  function portalNavForMobile() {
    const nav = document.getElementById("apple-main-nav");
    if (!nav) return;
    if (!navOriginalAnchor) {
      navOriginalAnchor = document.createComment("apple-nav-anchor");
      nav.parentNode.insertBefore(navOriginalAnchor, nav);
    }
    if (window.innerWidth <= 768) {
      if (nav.parentNode !== document.body) {
        document.body.appendChild(nav);
      }
    } else if (navOriginalAnchor.parentNode && nav.parentNode === document.body) {
      navOriginalAnchor.parentNode.insertBefore(nav, navOriginalAnchor.nextSibling);
      updateAppleNavGlider();
    }
  }

  function renderMobilePulseCard() {
    const screenerTab = document.getElementById("tab-screener");
    if (!screenerTab) return;
    let pulse = document.getElementById("apple-mobile-pulse");
    if (!pulse) {
      pulse = document.createElement("div");
      pulse.id = "apple-mobile-pulse";
      pulse.className = "apple-mobile-pulse";
      screenerTab.insertBefore(pulse, screenerTab.firstChild);
    }

    const ov = (typeof state !== "undefined" && state.overview) || {};
    const ctx = ov.market_context || {};
    const atc = ov.atc_watchlist || {};
    const gate = atc.market_gate || {};
    const effReg = gate.effective_regime || ctx.vnindex_regime || "SIDEWAYS";
    const maxSlots = gate.max_positions_allowed ?? (effReg === "UPTREND" ? 4 : effReg === "SIDEWAYS" ? 2 : 0);
    const maxPct = Math.min(100, maxSlots * 25);

    const regCls = effReg === "UPTREND" ? "badge-pass" : effReg === "DOWNTREND" ? "badge-fail" : "badge-warn";
    const regShort =
      effReg === "UPTREND"
        ? `Tối đa ${maxPct}% NAV`
        : effReg === "DOWNTREND"
          ? "Ưu tiên giữ tiền"
          : `Chọn lọc ${maxPct}% NAV`;

    const buyCnt = Number(atc.buy_ready_count ?? (atc.buy_ready || []).length ?? 0);
    const nearCnt = Number(atc.near_watch_count ?? (atc.near_watch || []).length ?? 0);
    const sellCnt = Number(atc.sell_alerts_count ?? (atc.sell_alerts || []).length ?? 0);
    const isOpen = document.body.classList.contains("m-overview-open");

    pulse.innerHTML = `
      <div class="amp-top-row">
        <div class="amp-regime-group">
          <span class="badge ${regCls}">${effReg}</span>
          <span class="amp-regime-txt">${regShort}</span>
        </div>
        <button type="button" class="amp-expand-btn" id="btn-amp-toggle">${isOpen ? "Thu gọn \u25B4" : "Tổng quan \u25BE"}</button>
      </div>
      <div class="amp-atc-row">
        <button type="button" class="amp-pill" data-amp-atc="buy_ready">
          <span class="amp-pill-lbl">Mua ATC</span>
          <span class="amp-pill-val pos">${buyCnt}</span>
        </button>
        <button type="button" class="amp-pill" data-amp-atc="near_watch">
          <span class="amp-pill-lbl">Sát nổ</span>
          <span class="amp-pill-val gold-text">${nearCnt}</span>
        </button>
        <button type="button" class="amp-pill" data-amp-atc="sell_alerts">
          <span class="amp-pill-lbl">Cảnh báo</span>
          <span class="amp-pill-val ${sellCnt > 0 ? "neg" : ""}">${sellCnt}</span>
        </button>
      </div>
    `;

    pulse.querySelector("#btn-amp-toggle")?.addEventListener("click", () => {
      const openNow = document.body.classList.toggle("m-overview-open");
      if (!openNow) document.body.classList.remove("m-atc-open");
      renderMobilePulseCard();
      if (openNow) setTimeout(drawVniCanvas, 30);
    });

    pulse.querySelectorAll("[data-amp-atc]").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.body.classList.add("m-atc-open");
        const tabKey = btn.dataset.ampAtc;
        document.querySelector(`#trader-briefing-bar [data-jump-atc="${tabKey}"]`)?.click();
      });
    });
  }

  function ensureMobileFilterToggle() {
    const togglesWrap = document.querySelector("#screener-panel .filter-toggles");
    if (!togglesWrap || document.getElementById("btn-apple-mobile-filter")) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.id = "btn-apple-mobile-filter";
    btn.className = "apple-mobile-filter-btn";
    btn.textContent = "Bộ lọc \u25BE";
    btn.addEventListener("click", () => {
      const open = document.body.classList.toggle("m-filters-open");
      btn.classList.toggle("active", open);
      btn.textContent = open ? "Ẩn lọc \u25B4" : "Bộ lọc \u25BE";
    });
    togglesWrap.appendChild(btn);

    // Clearer iOS back button label on mobile detail screen
    const backBtn = document.getElementById("btn-mobile-back");
    if (backBtn && backBtn.textContent.trim() === "Danh sách") {
      backBtn.textContent = "\u2039 Quay lại Danh sách cổ phiếu";
    }
  }

  function syncMobileChartFullClass() {
    const isFull = Boolean(typeof state !== "undefined" && state.expandedChart);
    document.body.classList.toggle("m-chart-full-active", isFull);
  }

  function applyMobileFriendlyDefaults() {
    portalNavForMobile();
    ensureMobileFilterToggle();
    if (window.innerWidth <= 768 && !document.body.dataset.mBotDefaulted) {
      document.body.dataset.mBotDefaulted = "1";
      // Default Tab 4 on phone to single-bot view ("Chỉ Bot AI") so user switches cleanly instead of scrolling 8,000px
      setTimeout(() => {
        if (window.innerWidth <= 768) {
          document.querySelector('#paper-bot-view-chips [data-bot-view="ai"]')?.click();
        }
      }, 250);
    }
  }

  /* ==================== 7. BOOTSTRAP & APPLE THEME PERSISTENCE ==================== */
  function boot() {
    syncStickyMetrics();
    wireSpotlight();
    ensureAppleScoreRing();
    applyMobileFriendlyDefaults();
    renderMobilePulseCard();

    // Hook applyTabLayout so mobile back/detail transitions stay clean
    if (typeof window.applyTabLayout === "function" && !window.applyTabLayout._appleWrapped) {
      const origApplyTab = window.applyTabLayout;
      const wrapped = function (target) {
        origApplyTab(target);
        syncMobileChartFullClass();
        updateAppleNavGlider();
      };
      wrapped._appleWrapped = true;
      window.applyTabLayout = wrapped;
    }

    // Also make global ticker search open chart directly on mobile when a code is chosen
    const gSearch = document.getElementById("global-ticker-search");
    gSearch?.addEventListener("change", () => {
      const val = (gSearch.value || "").trim().toUpperCase();
      if (val && window.innerWidth <= 768 && typeof selectStock === "function") {
        setTimeout(() => syncMobileChartFullClass(), 120);
      }
    });

    // Sync sliding pill glider whenever tabs change
    const nav = document.getElementById("apple-main-nav");
    if (nav) {
      const navObs = new MutationObserver(() => updateAppleNavGlider());
      navObs.observe(nav, { attributes: true, subtree: true, attributeFilter: ["class"] });
      setTimeout(updateAppleNavGlider, 60);
    }

    // Persist Apple theme
    document.getElementById("btn-theme-toggle")?.addEventListener("click", () => {
      setTimeout(() => {
        const cur = document.documentElement.getAttribute("data-theme") || "light";
        try {
          localStorage.setItem("wq_apple_theme", cur);
        } catch (_) {}
        drawVniCanvas();
      }, 15);
    });

    // Observe Trader Briefing render to upgrade into 3 Apple Bento Widgets + update mobile pulse
    const tb = document.getElementById("trader-briefing-bar");
    if (tb) {
      const tbObs = new MutationObserver(() => {
        delete tb.dataset.appleEnhanced;
        enhanceAppleBentoWidgets();
        renderMobilePulseCard();
      });
      tbObs.observe(tb, { childList: true });
      enhanceAppleBentoWidgets();
    }

    document.getElementById("btn-toggle-atc-panel")?.addEventListener("click", () => {
      setTimeout(syncAtcCompactClass, 25);
    });

    const themeObs = new MutationObserver(() => drawVniCanvas());
    themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    window.addEventListener("resize", () => {
      portalNavForMobile();
      drawVniCanvas();
      updateAppleNavGlider();
    }, { passive: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
