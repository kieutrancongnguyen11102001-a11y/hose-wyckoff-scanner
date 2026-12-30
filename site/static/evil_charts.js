/* ==========================================================================
   EVILCHARTS VANILLA MICRO-ENGINE (`web/static/evil_charts.js`)
   Zero-Build Design-First Interactive SVG & Canvas Components:
   1. Shared SVG <defs> (45° Hatched Patterns, Alpha Gradients, Directional Stroke Glow)
   2. Portal Floating Callout (Escapes overflow clipping)
   3. Tab 4: Dynamic Scrubbing NAV Header + Underwater Drawdown + 3-Regime Hatched Bars + Monthly Alpha Heatmap
   4. Tab 5: Dynamic Cash-Slots (4x25% NAV) Meter + Capital Zone Gauge + Gapped Rounded Allocation Donut
   5. Tab 1: Glowing 7-Axis Wyckoff Polygon Radar + Screener Micro-Indicators
   6. Tab 2: Gapped Rounded 4-Stage Cycle Donut + Market Gate V2 Polarity Meters + 19-Sector Duotone Hatched Bars
   7. Tab 3: OOS Cohort Hatched Comparison Deck & TP/SL Sensitivity Heatmap
   ========================================================================== */

(function () {
  "use strict";

  const EC = {
    monthlyMode: "chart", // "chart" | "table"
    sectorMode: "chart",  // "chart" | "table"
    btGroup: "core",      // "core" | "sens" | "stages"
    underwaterState: { dates: [], aiDd: [], w1cDd: [], vniDd: [], hoverIdx: -1 },
    boundPaperChart: null,
  };

  function isDarkTheme() {
    return document.documentElement.getAttribute("data-theme") === "dark";
  }

  function palette() {
    const dark = isDarkTheme();
    return {
      dark,
      emerald: dark ? "#44d96b" : "#116b32",
      emeraldSoft: dark ? "rgba(68, 217, 107, 0.24)" : "rgba(17, 107, 50, 0.18)",
      blue: dark ? "#57abff" : "#0066cc",
      blueSoft: dark ? "rgba(87, 171, 255, 0.24)" : "rgba(0, 102, 204, 0.17)",
      amber: dark ? "#ffd426" : "#945200",
      amberSoft: dark ? "rgba(255, 212, 38, 0.22)" : "rgba(148, 82, 0, 0.16)",
      rose: dark ? "#ff6961" : "#b81828",
      roseSoft: dark ? "rgba(255, 105, 97, 0.24)" : "rgba(184, 24, 40, 0.16)",
      purple: dark ? "#bf5af2" : "#5856d6",
      neutral: dark ? "#a4a4ab" : "#636368",
      text: dark ? "#f5f5f7" : "#1d1d1f",
      textSub: dark ? "#d1d1d6" : "#424245",
      textMuted: dark ? "#a4a4ab" : "#636368",
      grid: dark ? "rgba(255, 255, 255, 0.085)" : "rgba(29, 29, 31, 0.08)",
      zero: dark ? "rgba(255, 255, 255, 0.28)" : "rgba(29, 29, 31, 0.24)",
      surface: dark ? "#1c1c1e" : "#ffffff",
    };
  }

  function esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtPct(v, dec = 2) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    const n = Number(v);
    return `${n >= 0 ? "+" : ""}${n.toFixed(dec)}%`;
  }

  function fmtVndShort(v) {
    const n = Number(v || 0);
    if (!Number.isFinite(n)) return "--";
    const abs = Math.abs(n);
    if (abs >= 1e9) return `${(n / 1e9).toFixed(2)} tỷ`;
    if (abs >= 1e6) return `${(n / 1e6).toFixed(1)} tr`;
    return `${Math.round(n).toLocaleString("en-US")} đ`;
  }

  /* ==================== 1. SHARED SVG <DEFS> & FLOATING PORTAL CALLOUT ==================== */
  function ensureEvilDefs() {
    const pal = palette();
    let svg = document.getElementById("ec-shared-svg-defs");
    if (!svg) {
      svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.id = "ec-shared-svg-defs";
      svg.setAttribute("width", "0");
      svg.setAttribute("height", "0");
      svg.setAttribute("aria-hidden", "true");
      svg.style.position = "absolute";
      svg.style.pointerEvents = "none";
      document.body.appendChild(svg);
    }
    const glowAlpha = pal.dark ? "0.42" : "0.18";
    svg.innerHTML = `
      <defs>
        <pattern id="ec-pat-hatch-amber" width="6" height="6" patternTransform="rotate(45 0 0)" patternUnits="userSpaceOnUse">
          <rect width="6" height="6" fill="${pal.amberSoft}"></rect>
          <line x1="0" y1="0" x2="0" y2="6" stroke="${pal.amber}" stroke-width="2" stroke-opacity="0.72"></line>
        </pattern>
        <pattern id="ec-pat-hatch-neutral" width="6" height="6" patternTransform="rotate(45 0 0)" patternUnits="userSpaceOnUse">
          <rect width="6" height="6" fill="${pal.dark ? "rgba(255,255,255,0.04)" : "rgba(0,0,0,0.035)"}"></rect>
          <line x1="0" y1="0" x2="0" y2="6" stroke="${pal.neutral}" stroke-width="1.8" stroke-opacity="0.58"></line>
        </pattern>
        <pattern id="ec-pat-hatch-rose" width="6" height="6" patternTransform="rotate(45 0 0)" patternUnits="userSpaceOnUse">
          <rect width="6" height="6" fill="${pal.roseSoft}"></rect>
          <line x1="0" y1="0" x2="0" y2="6" stroke="${pal.rose}" stroke-width="1.8" stroke-opacity="0.65"></line>
        </pattern>
        <linearGradient id="ec-grad-emerald" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${pal.emerald}" stop-opacity="0.96"></stop>
          <stop offset="100%" stop-color="${pal.emerald}" stop-opacity="0.62"></stop>
        </linearGradient>
        <linearGradient id="ec-grad-blue" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${pal.blue}" stop-opacity="0.96"></stop>
          <stop offset="100%" stop-color="${pal.blue}" stop-opacity="0.62"></stop>
        </linearGradient>
        <linearGradient id="ec-grad-rose" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${pal.rose}" stop-opacity="0.65"></stop>
          <stop offset="100%" stop-color="${pal.rose}" stop-opacity="0.96"></stop>
        </linearGradient>
        <filter id="ec-glow-emerald" x="-20%" y="-20%" width="140%" height="140%">
          <feDropShadow dx="0" dy="2" stdDeviation="2.6" flood-color="${pal.emerald}" flood-opacity="${glowAlpha}"></feDropShadow>
        </filter>
        <filter id="ec-glow-blue" x="-20%" y="-20%" width="140%" height="140%">
          <feDropShadow dx="0" dy="2" stdDeviation="2.6" flood-color="${pal.blue}" flood-opacity="${glowAlpha}"></feDropShadow>
        </filter>
        <filter id="ec-glow-amber" x="-20%" y="-20%" width="140%" height="140%">
          <feDropShadow dx="0" dy="2" stdDeviation="2.6" flood-color="${pal.amber}" flood-opacity="${glowAlpha}"></feDropShadow>
        </filter>
        <filter id="ec-glow-rose" x="-20%" y="-20%" width="140%" height="140%">
          <feDropShadow dx="0" dy="2" stdDeviation="2.6" flood-color="${pal.rose}" flood-opacity="${glowAlpha}"></feDropShadow>
        </filter>
      </defs>
    `;
  }

  function ensureTooltipEl() {
    let el = document.getElementById("ec-floating-tooltip");
    if (!el) {
      el = document.createElement("div");
      el.id = "ec-floating-tooltip";
      el.className = "ec-floating-tooltip";
      el.setAttribute("role", "tooltip");
      document.body.appendChild(el);
    }
    return el;
  }

  function showTooltip(ev, html) {
    const el = ensureTooltipEl();
    el.innerHTML = html;
    el.classList.add("is-visible");
    positionTooltip(ev);
  }

  function positionTooltip(ev) {
    const el = document.getElementById("ec-floating-tooltip");
    if (!el || !el.classList.contains("is-visible")) return;
    const rect = el.getBoundingClientRect();
    const pad = 14;
    let x = ev.clientX + 14;
    let y = ev.clientY - rect.height - 12;
    if (x + rect.width > window.innerWidth - pad) {
      x = Math.max(pad, ev.clientX - rect.width - 14);
    }
    if (y < pad) {
      y = Math.min(window.innerHeight - rect.height - pad, ev.clientY + 16);
    }
    el.style.left = `${Math.round(x)}px`;
    el.style.top = `${Math.round(y)}px`;
  }

  function hideTooltip() {
    const el = document.getElementById("ec-floating-tooltip");
    if (el) el.classList.remove("is-visible");
  }

  /* ==================== 2. TAB 4: DYNAMIC SCRUBBING HEADER + UNDERWATER DRAWDOWN ==================== */
  function computeDrawdownSeries(curve) {
    let peak = -Infinity;
    return (curve || []).map((pt) => {
      const v = Number(pt.value || 100);
      if (v > peak) peak = v;
      return peak > 0 ? ((v / peak) - 1.0) * 100.0 : 0.0;
    });
  }

  function updatePaperScrubHeader(idx) {
    const strip = document.getElementById("ec-paper-scrub-strip");
    if (!strip || !state || !state.paper) return;
    const sum = (state.paper.live && state.paper.live.summary) || {};
    const cand = state.paper.candidate;
    const wSum = (cand && cand.live && cand.live.summary) || null;
    const aiPts = sum.nav_curve || [];
    const wPts = (wSum && wSum.nav_curve) || [];
    const vPts = sum.vni_curve || [];
    if (!aiPts.length) return;

    const effIdx = idx >= 0 && idx < aiPts.length ? idx : aiPts.length - 1;
    const isLiveScrub = idx >= 0 && idx < aiPts.length;
    const dStr = aiPts[effIdx]?.time || sum.last_processed_date || "--";
    const aiRet = Number(aiPts[effIdx]?.value ?? 100) - 100.0;
    const vRet = Number(vPts[effIdx]?.value ?? 100) - 100.0;
    const wRet = wPts.length ? Number(wPts[Math.min(effIdx, wPts.length - 1)]?.value ?? 100) - 100.0 : null;
    const aiAlpha = aiRet - vRet;
    const wAlpha = wRet !== null ? wRet - vRet : null;

    strip.innerHTML = `
      <div class="ec-scrub-date-badge mono">
        <span>${isLiveScrub ? "Đang trỏ phiên:" : "Chốt kỳ:"}</span>
        <strong>${esc(dStr)}</strong>
      </div>
      <div class="ec-scrub-metrics">
        <div class="ec-scrub-item">
          <span class="bot-dot dot-ai"></span>
          <span class="ec-scrub-lbl">Bot AI:</span>
          <strong class="mono ${aiRet >= 0 ? "pos" : "neg"}">${fmtPct(aiRet)}</strong>
          <span class="ec-delta-pill ${aiAlpha >= 0 ? "is-pos" : "is-neg"}">α ${fmtPct(aiAlpha, 1)}</span>
        </div>
        ${wRet !== null ? `
          <div class="ec-scrub-item">
            <span class="bot-dot dot-w1c"></span>
            <span class="ec-scrub-lbl">Bot W1c:</span>
            <strong class="mono ${wRet >= 0 ? "pos" : "neg"}">${fmtPct(wRet)}</strong>
            <span class="ec-delta-pill ${wAlpha >= 0 ? "is-pos" : "is-neg"}">α ${fmtPct(wAlpha, 1)}</span>
          </div>
        ` : ""}
        <div class="ec-scrub-item">
          <span class="ec-scrub-lbl">VN-Index:</span>
          <strong class="mono ${vRet >= 0 ? "pos" : "neg"}">${fmtPct(vRet)}</strong>
        </div>
      </div>
    `;

    const uwRead = document.getElementById("ec-underwater-readout");
    const us = EC.underwaterState;
    if (uwRead && us.dates.length) {
      const ui = Math.min(effIdx, us.dates.length - 1);
      const wDd = us.w1cDd.length ? us.w1cDd[Math.min(ui, us.w1cDd.length - 1)] : null;
      const aDd = us.aiDd[ui] ?? 0;
      const vDd = us.vniDd[ui] ?? 0;
      uwRead.innerHTML = `
        ${wDd !== null ? `<span>W1c: <strong class="pos">${wDd.toFixed(2)}%</strong></span>` : ""}
        <span>AI: <strong class="accent-text">${aDd.toFixed(2)}%</strong></span>
        <span>VN-Index: <strong class="neg">${vDd.toFixed(2)}%</strong></span>
      `;
    }
  }

  function drawUnderwaterCanvas() {
    const canvas = document.getElementById("ec-underwater-canvas");
    const us = EC.underwaterState;
    if (!canvas || !us.dates.length) return;
    const rect = canvas.getBoundingClientRect();
    const cssW = Math.max(240, Math.round(rect.width || 640));
    const cssH = Math.max(76, Math.round(rect.height || 92));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== cssW * dpr || canvas.height !== cssH * dpr) {
      canvas.width = cssW * dpr;
      canvas.height = cssH * dpr;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);

    const pal = palette();
    const allMin = Math.min(-12, ...us.aiDd, ...us.vniDd, ...(us.w1cDd.length ? us.w1cDd : [0]));
    const minDd = Math.floor(allMin / 5) * 5;
    const pad = { l: 40, r: 10, t: 8, b: 14 };
    const plotW = cssW - pad.l - pad.r;
    const plotH = cssH - pad.t - pad.b;
    const n = us.dates.length;
    const xAt = (i) => pad.l + (i / Math.max(1, n - 1)) * plotW;
    const yAt = (v) => pad.t + (Math.abs(Math.min(0, v)) / Math.abs(minDd)) * plotH;

    // Reference horizontal lines (0%, mid, floor)
    [0, minDd / 2, minDd].forEach((lv) => {
      const y = yAt(lv);
      ctx.strokeStyle = lv === 0 ? pal.zero : pal.grid;
      ctx.lineWidth = 1;
      ctx.setLineDash(lv === 0 ? [] : [3, 3]);
      ctx.beginPath();
      ctx.moveTo(pad.l, y);
      ctx.lineTo(cssW - pad.r, y);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = pal.textMuted;
      ctx.font = "11px -apple-system, BlinkMacSystemFont, Inter, sans-serif";
      ctx.textAlign = "right";
      ctx.fillText(`${lv.toFixed(0)}%`, pad.l - 6, y + 3.5);
    });

    // VN-Index Underwater Area + Diagonal Hatched Strokes
    if (us.vniDd.length > 1) {
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(xAt(0), yAt(0));
      us.vniDd.forEach((v, i) => ctx.lineTo(xAt(i), yAt(v)));
      ctx.lineTo(xAt(n - 1), yAt(0));
      ctx.closePath();
      ctx.fillStyle = pal.dark ? "rgba(255, 69, 58, 0.14)" : "rgba(201, 29, 46, 0.10)";
      ctx.fill();
      ctx.clip();
      ctx.strokeStyle = pal.dark ? "rgba(255, 69, 58, 0.24)" : "rgba(201, 29, 46, 0.18)";
      ctx.lineWidth = 1;
      for (let hx = -cssH; hx < cssW + cssH; hx += 7) {
        ctx.beginPath();
        ctx.moveTo(hx, 0);
        ctx.lineTo(hx + cssH, cssH);
        ctx.stroke();
      }
      ctx.restore();

      ctx.strokeStyle = pal.amber;
      ctx.lineWidth = 1.3;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      us.vniDd.forEach((v, i) => (i === 0 ? ctx.moveTo(xAt(i), yAt(v)) : ctx.lineTo(xAt(i), yAt(v))));
      ctx.stroke();
      ctx.setLineDash([]);
    }

    const drawCurve = (arr, color, width) => {
      if (!arr || arr.length < 2) return;
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.beginPath();
      arr.forEach((v, i) => (i === 0 ? ctx.moveTo(xAt(i), yAt(v)) : ctx.lineTo(xAt(i), yAt(v))));
      ctx.stroke();
    };

    drawCurve(us.aiDd, pal.blue, 1.85);
    drawCurve(us.w1cDd, pal.emerald, 2.0);

    if (us.hoverIdx >= 0 && us.hoverIdx < n) {
      const hx = xAt(us.hoverIdx);
      ctx.strokeStyle = pal.zero;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(hx, pad.t);
      ctx.lineTo(hx, cssH - pad.b);
      ctx.stroke();

      [
        [us.vniDd[us.hoverIdx], pal.amber],
        [us.aiDd[us.hoverIdx], pal.blue],
        [us.w1cDd.length ? us.w1cDd[Math.min(us.hoverIdx, us.w1cDd.length - 1)] : null, pal.emerald],
      ].forEach(([val, col]) => {
        if (val === null || val === undefined) return;
        ctx.beginPath();
        ctx.arc(hx, yAt(val), 3.4, 0, Math.PI * 2);
        ctx.fillStyle = col;
        ctx.fill();
        ctx.strokeStyle = pal.surface;
        ctx.lineWidth = 1.5;
        ctx.stroke();
      });
    }
  }

  function renderPaperUnderwaterAndScrub(payload) {
    const chartEl = document.getElementById("paper-equity-chart");
    if (!chartEl || !payload || !payload.live) return;
    const panel = chartEl.closest(".panel");
    if (!panel) return;

    let scrub = document.getElementById("ec-paper-scrub-strip");
    if (!scrub) {
      scrub = document.createElement("div");
      scrub.id = "ec-paper-scrub-strip";
      scrub.className = "ec-paper-scrub-strip";
      chartEl.insertAdjacentElement("beforebegin", scrub);
    }

    let uwWrap = document.getElementById("ec-underwater-block");
    if (!uwWrap) {
      uwWrap = document.createElement("div");
      uwWrap.id = "ec-underwater-block";
      uwWrap.className = "ec-underwater-block";
      uwWrap.innerHTML = `
        <div class="ec-underwater-head">
          <span class="ec-underwater-title">Độ sụt giảm từ đỉnh (Underwater Drawdown % · Vân chéo = VN-Index)</span>
          <div class="ec-underwater-readout mono" id="ec-underwater-readout"></div>
        </div>
        <div class="ec-underwater-canvas-wrap ec-plot-surface">
          <canvas id="ec-underwater-canvas" aria-label="Biểu đồ Underwater Drawdown 2 Bot vs VN-Index"></canvas>
        </div>
      `;
      chartEl.insertAdjacentElement("afterend", uwWrap);

      const cv = uwWrap.querySelector("#ec-underwater-canvas");
      cv.addEventListener("mousemove", (ev) => {
        const r = cv.getBoundingClientRect();
        const ratio = Math.max(0, Math.min(1, (ev.clientX - r.left) / Math.max(1, r.width)));
        const idx = Math.round(ratio * Math.max(0, EC.underwaterState.dates.length - 1));
        EC.underwaterState.hoverIdx = idx;
        updatePaperScrubHeader(idx);
        drawUnderwaterCanvas();
      });
      cv.addEventListener("mouseleave", () => {
        EC.underwaterState.hoverIdx = -1;
        updatePaperScrubHeader(-1);
        drawUnderwaterCanvas();
      });
      if (typeof ResizeObserver !== "undefined") {
        new ResizeObserver(() => {
          if (cv.clientWidth > 0) drawUnderwaterCanvas();
        }).observe(cv);
      }
    }

    const sum = payload.live.summary || {};
    const wSum = (payload.candidate && payload.candidate.live && payload.candidate.live.summary) || null;
    const aiPts = sum.nav_curve || [];
    EC.underwaterState.dates = aiPts.map((p) => p.time);
    EC.underwaterState.aiDd = computeDrawdownSeries(aiPts);
    EC.underwaterState.w1cDd = wSum ? computeDrawdownSeries(wSum.nav_curve || []) : [];
    EC.underwaterState.vniDd = computeDrawdownSeries(sum.vni_curve || []);
    EC.underwaterState.hoverIdx = -1;

    updatePaperScrubHeader(-1);
    requestAnimationFrame(drawUnderwaterCanvas);

    if (state.charts && state.charts.paper && EC.boundPaperChart !== state.charts.paper) {
      EC.boundPaperChart = state.charts.paper;
      state.charts.paper.subscribeCrosshairMove((param) => {
        if (!param || !param.time) {
          EC.underwaterState.hoverIdx = -1;
          updatePaperScrubHeader(-1);
          drawUnderwaterCanvas();
          return;
        }
        const tStr = typeof param.time === "string" ? param.time : `${param.time.year}-${String(param.time.month).padStart(2, "0")}-${String(param.time.day).padStart(2, "0")}`;
        const idx = EC.underwaterState.dates.indexOf(tStr);
        EC.underwaterState.hoverIdx = idx;
        updatePaperScrubHeader(idx);
        drawUnderwaterCanvas();
      });
    }
  }

  /* ==================== 3. TAB 4: EVILCHARTS 3-REGIME GROUPED HATCHED BAR + VALUE LINE ==================== */
  function renderEvilRegimeChart(payload) {
    const regChartEl = document.getElementById("paper-regime-vs-vni");
    if (!regChartEl || !payload || !payload.live) return;
    ensureEvilDefs();
    const pal = palette();
    const f5 = payload.live.summary || {};
    const w = (payload.candidate && payload.candidate.live && payload.candidate.live.summary) || null;
    const f5Regs = f5.regime_vs_vnindex || [];
    if (!f5Regs.length) return;

    const wMap = {};
    ((w && w.regime_vs_vnindex) || []).forEach((x) => { wMap[x.regime] = x; });
    const vniRet = Number(f5.vnindex_return_pct ?? 0);
    const f5Alpha = f5.alpha_pct ?? (Number(f5.total_return_pct || 0) - vniRet);
    const wAlpha = w ? (w.alpha_pct ?? (Number(w.total_return_pct || 0) - vniRet)) : null;

    const groups = f5Regs.map((fr) => {
      const wr = wMap[fr.regime] || null;
      return {
        key: fr.regime,
        label: fr.regime,
        sessions: `${fr.sessions}p (${Math.round(Number(fr.sessions_pct || 0))}%)`,
        vni: Number(fr.vni_return_pct || 0),
        ai: Number(fr.bot_return_pct || 0),
        aiAlpha: Number(fr.alpha_pct || 0),
        w1c: wr ? Number(wr.bot_return_pct || 0) : null,
        w1cAlpha: wr ? Number(wr.alpha_pct || 0) : null,
        expAi: Number(fr.avg_exposure_pct || 0),
        expW1c: wr ? Number(wr.avg_exposure_pct || 0) : null,
      };
    });
    groups.push({
      key: "TOTAL",
      label: "TOÀN KỲ",
      sessions: `${f5.sessions_count || (f5.nav_curve || []).length}p`,
      vni: vniRet,
      ai: Number(f5.total_return_pct || 0),
      aiAlpha: Number(f5Alpha || 0),
      w1c: w ? Number(w.total_return_pct || 0) : null,
      w1cAlpha: w ? Number(wAlpha || 0) : null,
      expAi: Number(f5.avg_exposure_pct || 0),
      expW1c: w ? Number(w.avg_exposure_pct || 0) : null,
    });

    const vals = [];
    groups.forEach((g) => {
      vals.push(g.vni, g.ai);
      if (g.w1c !== null) vals.push(g.w1c);
    });
    const maxPos = Math.max(8, ...vals.filter((v) => v > 0));
    const maxNeg = Math.max(8, ...vals.filter((v) => v < 0).map((v) => Math.abs(v)));
    const topMax = Math.ceil((maxPos * 1.16) / 5) * 5;
    const botMax = Math.ceil((maxNeg * 1.24) / 5) * 5;
    const span = topMax + botMax;

    const W = 740;
    const H = 320;
    const pad = { l: 50, r: 18, t: 34, b: 36 };
    const plotW = W - pad.l - pad.r;
    const plotH = H - pad.t - pad.b;
    const yAt = (v) => pad.t + ((topMax - v) / span) * plotH;
    const yZero = yAt(0);
    const step = span <= 40 ? 10 : 15;
    const ticks = [];
    for (let t = Math.floor(topMax / step) * step; t >= -Math.floor(botMax / step) * step; t -= step) {
      ticks.push(t);
    }
    if (!ticks.includes(0)) ticks.push(0);

    const colW = plotW / groups.length;
    const barW = w ? 34 : 42;
    const gap = 10;

    const renderGroupBars = (startX, seriesItems) => {
      const placed = seriesItems.map((it, idx) => {
        const x = startX + idx * (barW + gap);
        const yVal = yAt(it.val);
        const top = Math.min(yZero, yVal);
        const h = Math.max(3, Math.abs(yVal - yZero));
        const baseLblY = it.val >= 0 ? top - 7 : top + h + 15;
        return { ...it, x, top, h, lblY: baseLblY, baseLblY };
      });
      // Stagger adjacent bar labels vertically if both share sign and sit within 16px height
      for (let i = 1; i < placed.length; i += 1) {
        const prev = placed[i - 1];
        const cur = placed[i];
        if ((prev.val >= 0) === (cur.val >= 0) && Math.abs(cur.lblY - prev.lblY) < 16) {
          if (cur.val >= 0) {
            if (cur.val >= prev.val) cur.lblY = prev.lblY - 17;
            else prev.lblY = cur.lblY - 17;
          } else {
            if (cur.val <= prev.val) cur.lblY = prev.lblY + 17;
            else prev.lblY = cur.lblY + 17;
          }
        }
      }
      return placed.map((p) => {
        const hasLeader = Math.abs(p.lblY - p.baseLblY) >= 8;
        const cxBar = (p.x + barW / 2).toFixed(1);
        const leaderSvg = hasLeader
          ? `<line x1="${cxBar}" y1="${(p.val >= 0 ? p.top - 1 : p.top + p.h + 1).toFixed(1)}" x2="${cxBar}" y2="${(p.val >= 0 ? p.lblY + 3 : p.lblY - 10).toFixed(1)}" stroke="${p.strokeCol}" stroke-width="1" stroke-opacity="0.7"></line>`
          : "";
        return `
          <rect class="ec-regime-bar-rect" x="${p.x.toFixed(1)}" y="${p.top.toFixed(1)}" width="${barW}" height="${p.h.toFixed(1)}" rx="6" fill="${p.fillAttr}" stroke="${p.strokeCol}" stroke-width="1.15" ${p.glowId ? `filter="url(#${p.glowId})"` : ""}></rect>
          ${leaderSvg}
          <text x="${cxBar}" y="${p.lblY.toFixed(1)}" text-anchor="middle" fill="${p.strokeCol}" font-size="12.5" font-weight="700" class="mono">${p.val >= 0 ? "+" : ""}${p.val.toFixed(1)}%</text>
        `;
      }).join("");
    };

    const badgeMap = {
      UPTREND: `<span class="badge badge-pass">UPTREND</span>`,
      SIDEWAYS: `<span class="badge badge-warn">SIDEWAYS</span>`,
      DOWNTREND: `<span class="badge badge-fail">DOWNTREND</span>`,
      TOTAL: `<span class="badge badge-info">TOÀN KỲ</span>`,
    };

    regChartEl.innerHTML = `
      <div class="ec-regime-svg-wrap ec-plot-surface">
        <svg class="ec-regime-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Biểu đồ EvilCharts Hiệu suất theo 3 Chế độ Thị trường">
          ${ticks.map((tk) => {
            const y = yAt(tk).toFixed(1);
            const isZ = tk === 0;
            return `
              <line x1="${pad.l}" y1="${y}" x2="${W - pad.r}" y2="${y}" stroke="${isZ ? pal.zero : pal.grid}" stroke-width="${isZ ? 1.4 : 1}" ${isZ ? "" : 'stroke-dasharray="3 3"'}></line>
              <text x="${pad.l - 7}" y="${(Number(y) + 4).toFixed(1)}" text-anchor="end" fill="${pal.textMuted}" font-size="12" class="mono">${tk > 0 ? `+${tk}%` : `${tk}%`}</text>
            `;
          }).join("")}

          <g class="ec-val-line" id="ec-regime-val-line">
            <line id="ec-regime-vline-stroke" x1="${pad.l}" y1="${yZero}" x2="${W - pad.r}" y2="${yZero}" stroke="${pal.emerald}" stroke-width="1.3" stroke-dasharray="4 3"></line>
            <rect id="ec-regime-vline-pill" x="${W - pad.r - 58}" y="${yZero - 10}" width="58" height="20" rx="5" fill="${pal.emerald}"></rect>
            <text id="ec-regime-vline-txt" x="${W - pad.r - 29}" y="${yZero + 4}" text-anchor="middle" fill="#ffffff" font-size="11.5" font-weight="700" class="mono">0.0%</text>
          </g>

          ${groups.map((g, gi) => {
            const cx = pad.l + gi * colW + colW / 2;
            const barList = [
              { val: g.vni, fillAttr: "url(#ec-pat-hatch-amber)", strokeCol: pal.amber, glowId: "" },
              { val: g.ai, fillAttr: "url(#ec-grad-blue)", strokeCol: pal.blue, glowId: "ec-glow-blue" },
            ];
            if (g.w1c !== null) {
              barList.push({ val: g.w1c, fillAttr: "url(#ec-grad-emerald)", strokeCol: pal.emerald, glowId: "ec-glow-emerald" });
            }
            const nBars = barList.length;
            const totalBw = nBars * barW + (nBars - 1) * gap;
            const startX = cx - totalBw / 2;
            const leadVal = g.w1c !== null ? Math.max(g.w1c, g.ai) : g.ai;
            return `
              <g class="ec-regime-group" data-gidx="${gi}" data-lead="${leadVal.toFixed(2)}" data-y="${yAt(leadVal).toFixed(1)}">
                <rect x="${(pad.l + gi * colW + 4).toFixed(1)}" y="${pad.t}" width="${(colW - 8).toFixed(1)}" height="${plotH}" rx="8" fill="transparent"></rect>
                ${renderGroupBars(startX, barList)}
                <text x="${cx.toFixed(1)}" y="${H - 10}" text-anchor="middle" fill="${pal.textSub}" font-size="12.5" font-weight="700">${g.label}</text>
              </g>
            `;
          }).join("")}
        </svg>
      </div>
      <div class="regime-meta-grid">
        ${groups.map((g) => `
          <div class="regime-meta-cell">
            <div class="regime-meta-top">
              ${badgeMap[g.key] || esc(g.label)}
              <span class="mono" style="font-size:11.5px;color:var(--text-muted);">${esc(g.sessions)}</span>
            </div>
            <div class="regime-meta-line">α AI <span class="${g.aiAlpha >= 0 ? "pos" : "neg"}">${fmtPct(g.aiAlpha, 1)}</span>${g.w1cAlpha !== null ? ` · W1c <span class="${g.w1cAlpha >= 0 ? "pos" : "neg"}">${fmtPct(g.w1cAlpha, 1)}</span>` : ""}</div>
            <div class="regime-meta-line">Tỷ trọng CP: ${g.expAi.toFixed(0)}%${g.expW1c !== null ? ` / ${g.expW1c.toFixed(0)}%` : ""}</div>
          </div>
        `).join("")}
      </div>
    `;

    const svgEl = regChartEl.querySelector(".ec-regime-svg");
    const vLine = regChartEl.querySelector("#ec-regime-val-line");
    const vStroke = regChartEl.querySelector("#ec-regime-vline-stroke");
    const vPill = regChartEl.querySelector("#ec-regime-vline-pill");
    const vTxt = regChartEl.querySelector("#ec-regime-vline-txt");

    regChartEl.querySelectorAll(".ec-regime-group").forEach((grp) => {
      const gi = Number(grp.dataset.gidx);
      const g = groups[gi];
      grp.addEventListener("mouseenter", (ev) => {
        svgEl.classList.add("has-hover");
        grp.classList.add("is-hovered");
        const ly = Number(grp.dataset.y);
        const lv = Number(grp.dataset.lead);
        vStroke.setAttribute("y1", ly);
        vStroke.setAttribute("y2", ly);
        vPill.setAttribute("y", ly - 8.5);
        vTxt.setAttribute("y", ly + 3.5);
        vTxt.textContent = `${lv >= 0 ? "+" : ""}${lv.toFixed(1)}%`;
        vLine.classList.add("is-visible");

        showTooltip(ev, `
          <div class="ec-tip-title"><span>${esc(g.label)}</span><span class="mono">${esc(g.sessions)}</span></div>
          ${g.w1c !== null ? `<div class="ec-tip-row"><span class="ec-tip-lbl"><span class="ec-tip-swatch" style="background:${pal.emerald}"></span>Bot W1c</span><strong class="mono ${g.w1c >= 0 ? "pos" : "neg"}">${fmtPct(g.w1c)} (α ${fmtPct(g.w1cAlpha, 1)})</strong></div>` : ""}
          <div class="ec-tip-row"><span class="ec-tip-lbl"><span class="ec-tip-swatch" style="background:${pal.blue}"></span>Bot AI</span><strong class="mono ${g.ai >= 0 ? "pos" : "neg"}">${fmtPct(g.ai)} (α ${fmtPct(g.aiAlpha, 1)})</strong></div>
          <div class="ec-tip-row"><span class="ec-tip-lbl"><span class="ec-tip-swatch is-hatched"></span>VN-Index</span><strong class="mono ${g.vni >= 0 ? "pos" : "neg"}">${fmtPct(g.vni)}</strong></div>
          <div class="ec-tip-row"><span class="ec-tip-lbl">Tỷ trọng CP TB</span><span class="mono">AI ${g.expAi.toFixed(0)}%${g.expW1c !== null ? ` · W1c ${g.expW1c.toFixed(0)}%` : ""}</span></div>
        `);
      });
      grp.addEventListener("mousemove", positionTooltip);
      grp.addEventListener("mouseleave", () => {
        svgEl.classList.remove("has-hover");
        grp.classList.remove("is-hovered");
        vLine.classList.remove("is-visible");
        hideTooltip();
      });
    });
  }

  /* ==================== 4. TAB 4: MONTHLY ALPHA HEATMAP + VIEW SWITCHER ==================== */
  function renderEvilMonthlyAlpha(payload) {
    const monTbl = document.getElementById("paper-monthly-vs-vni");
    if (!monTbl || !payload || !payload.live) return;
    const tblWrap = monTbl.closest(".table-wrap");
    const panel = monTbl.closest(".panel");
    if (!panel || !tblWrap) return;

    const header = panel.querySelector(".panel-header");
    if (header && !header.querySelector("#ec-monthly-switch")) {
      const sw = document.createElement("div");
      sw.id = "ec-monthly-switch";
      sw.className = "ec-view-switch";
      sw.innerHTML = `
        <button type="button" class="ec-view-btn active" data-mview="chart">Heatmap</button>
        <button type="button" class="ec-view-btn" data-mview="table">Bảng số</button>
      `;
      header.appendChild(sw);
      sw.querySelectorAll(".ec-view-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          EC.monthlyMode = btn.dataset.mview || "chart";
          sw.querySelectorAll(".ec-view-btn").forEach((b) => b.classList.toggle("active", b === btn));
          syncMonthlyViewMode(panel, tblWrap);
        });
      });
    }

    let visWrap = panel.querySelector("#ec-monthly-visual-wrap");
    if (!visWrap) {
      visWrap = document.createElement("div");
      visWrap.id = "ec-monthly-visual-wrap";
      visWrap.className = "ec-monthly-visual-wrap";
      tblWrap.insertAdjacentElement("beforebegin", visWrap);
    }

    const pal = palette();
    const f5 = payload.live.summary || {};
    const w = (payload.candidate && payload.candidate.live && payload.candidate.live.summary) || null;
    const f5Mons = f5.monthly_vs_vnindex || [];
    const wMap = {};
    ((w && w.monthly_vs_vnindex) || []).forEach((x) => { wMap[x.month] = x; });

    if (!f5Mons.length) {
      visWrap.innerHTML = `<div style="padding:18px;text-align:center;color:var(--text-muted);">Chưa có thống kê theo tháng.</div>`;
      syncMonthlyViewMode(panel, tblWrap);
      return;
    }

    let maxAbs = 8;
    f5Mons.forEach((m) => {
      const wm = wMap[m.month];
      maxAbs = Math.max(maxAbs, Math.abs(m.vni_return_pct || 0), Math.abs(m.bot_return_pct || 0), wm ? Math.abs(wm.bot_return_pct || 0) : 0);
    });

    const heatClass = (alpha) => {
      if (alpha >= 6) return "heat-p3";
      if (alpha >= 2.5) return "heat-p2";
      if (alpha > 0) return "heat-p1";
      if (alpha <= -3) return "heat-n2";
      return "heat-n1";
    };

    const wBeat = w ? `${w.beat_vni_months ?? 0}/${w.total_months ?? f5Mons.length}` : "--";
    const aiBeat = `${f5.beat_vni_months ?? 0}/${f5.total_months ?? f5Mons.length}`;

    visWrap.innerHTML = `
      <div class="ec-monthly-summary-strip">
        <span>Thắng VN-Index: <strong class="pos">W1c ${wBeat} tháng</strong> · <strong class="accent-text">AI ${aiBeat} tháng</strong></span>
        <span>Màu nền ô = Cường độ Alpha vượt VN-Index</span>
      </div>
      <div class="ec-monthly-grid">
        ${f5Mons.map((fm) => {
          const wm = wMap[fm.month] || null;
          const leadAlpha = wm ? Math.max(Number(wm.alpha_pct || 0), Number(fm.alpha_pct || 0)) : Number(fm.alpha_pct || 0);
          const wRet = wm ? Number(wm.bot_return_pct || 0) : null;
          const aRet = Number(fm.bot_return_pct || 0);
          const vRet = Number(fm.vni_return_pct || 0);
          const wBar = wRet !== null ? Math.min(100, (Math.abs(wRet) / maxAbs) * 100) : 0;
          const aBar = Math.min(100, (Math.abs(aRet) / maxAbs) * 100);
          const vBar = Math.min(100, (Math.abs(vRet) / maxAbs) * 100);
          return `
            <div class="ec-month-cell ${heatClass(leadAlpha)}" data-month="${esc(fm.month)}" data-sess="${fm.sessions}" data-w="${wRet ?? ""}" data-wa="${wm ? wm.alpha_pct : ""}" data-a="${aRet}" data-aa="${fm.alpha_pct}" data-v="${vRet}">
              <div class="ec-month-head mono">
                <span>${esc(fm.month)}</span>
                <span class="${leadAlpha >= 0 ? "pos" : "neg"}">α ${fmtPct(leadAlpha, 1)}</span>
              </div>
              <div class="ec-month-bars">
                ${wRet !== null ? `
                  <div class="ec-mbar-row">
                    <span style="color:var(--text-secondary);">W1c</span>
                    <div class="ec-mbar-track"><div class="ec-mbar-fill" style="width:${wBar.toFixed(1)}%;background:${wRet >= 0 ? pal.emerald : pal.rose};"></div></div>
                    <strong class="${wRet >= 0 ? "pos" : "neg"}" style="text-align:right;">${fmtPct(wRet, 1)}</strong>
                  </div>
                ` : ""}
                <div class="ec-mbar-row">
                  <span style="color:var(--text-secondary);">AI</span>
                  <div class="ec-mbar-track"><div class="ec-mbar-fill" style="width:${aBar.toFixed(1)}%;background:${aRet >= 0 ? pal.blue : pal.rose};"></div></div>
                  <span class="${aRet >= 0 ? "pos" : "neg"}" style="text-align:right;">${fmtPct(aRet, 1)}</span>
                </div>
                <div class="ec-mbar-row">
                  <span style="color:var(--text-muted);">VNI</span>
                  <div class="ec-mbar-track"><div class="ec-mbar-fill" style="width:${vBar.toFixed(1)}%;background:${pal.amber};opacity:0.75;"></div></div>
                  <span class="${vRet >= 0 ? "pos" : "neg"}" style="text-align:right;">${fmtPct(vRet, 1)}</span>
                </div>
              </div>
            </div>
          `;
        }).join("")}
      </div>
    `;

    visWrap.querySelectorAll(".ec-month-cell").forEach((cell) => {
      cell.addEventListener("mouseenter", (ev) => {
        const wv = cell.dataset.w !== "" ? Number(cell.dataset.w) : null;
        const wav = cell.dataset.wa !== "" ? Number(cell.dataset.wa) : null;
        const av = Number(cell.dataset.a);
        const aav = Number(cell.dataset.aa);
        const vv = Number(cell.dataset.v);
        showTooltip(ev, `
          <div class="ec-tip-title"><span>Tháng ${esc(cell.dataset.month)}</span><span class="mono">${esc(cell.dataset.sess)} phiên</span></div>
          ${wv !== null ? `<div class="ec-tip-row"><span class="ec-tip-lbl"><span class="ec-tip-swatch" style="background:${pal.emerald}"></span>Bot W1c</span><strong class="mono ${wv >= 0 ? "pos" : "neg"}">${fmtPct(wv)} (α ${fmtPct(wav)})</strong></div>` : ""}
          <div class="ec-tip-row"><span class="ec-tip-lbl"><span class="ec-tip-swatch" style="background:${pal.blue}"></span>Bot AI</span><strong class="mono ${av >= 0 ? "pos" : "neg"}">${fmtPct(av)} (α ${fmtPct(aav)})</strong></div>
          <div class="ec-tip-row"><span class="ec-tip-lbl"><span class="ec-tip-swatch is-hatched"></span>VN-Index</span><strong class="mono ${vv >= 0 ? "pos" : "neg"}">${fmtPct(vv)}</strong></div>
        `);
      });
      cell.addEventListener("mousemove", positionTooltip);
      cell.addEventListener("mouseleave", hideTooltip);
    });

    syncMonthlyViewMode(panel, tblWrap);
  }

  function syncMonthlyViewMode(panel, tblWrap) {
    const visWrap = panel.querySelector("#ec-monthly-visual-wrap");
    if (!visWrap || !tblWrap) return;
    const isChart = EC.monthlyMode === "chart";
    visWrap.style.display = isChart ? "" : "none";
    tblWrap.style.display = isChart ? "none" : "";
  }

  /* ==================== 5. TAB 1: GLOWING 7-AXIS WYCKOFF POLYGON RADAR & MICRO-BARS ==================== */
  function shortRadarAxisLabel(raw, idx) {
    const s = String(raw || "");
    const low = s.toLowerCase();
    if (low.includes("cấu trúc nền")) return "Cấu trúc nền";
    if (low.includes("suy yếu") || low.includes("áp lực bán") || low.includes("cạn cung")) return "Cạn cung";
    if (low.includes("hành vi khối lượng") || low.includes("cung cầu")) return "Cung cầu KL";
    if (low.includes("đáy cao") || low.includes("sát kháng cự")) return "Đáy cao & KC";
    if (low.includes("sức mạnh tương đối") || low.includes("rs ")) return "Sức mạnh RS";
    if (low.includes("sos") || low.includes("lps")) return "SOS / LPS";
    if (low.includes("thanh khoản") || low.includes("lợi nhuận/rủi ro")) return "TK & R/R";
    if (low.includes("xu hướng") && low.includes("ma")) return "Xu hướng MA";
    if (low.includes("nhịp chỉnh") || low.includes("tái tích lũy")) return "Tái tích lũy";
    if (low.includes("dòng tiền") || low.includes("nỗ lực")) return "Dòng tiền";
    if (low.includes("kiệt sức")) return "Kiệt sức bán";
    if (low.includes("phân phối")) return "Áp lực PP";
    if (s.length <= 14) return s;
    const clean = s.split("(")[0].trim();
    if (clean.length <= 14) return clean;
    const words = clean.split(/\s+/);
    return words.slice(0, 3).join(" ");
  }

  function renderWyckoffRubricRadar(detail) {
    const barsEl = document.getElementById("score-bars-container");
    if (!barsEl || !detail) return;
    ensureEvilDefs();
    const pal = palette();
    const cy = detail.cycle || {};
    const stageNum = Number(cy.cycle_stage_num || 1);
    const rubric = cy.stage_rubric || null;

    const shortLabels = ["Cấu trúc nền", "Cạn cung", "Cung cầu KL", "Đáy cao & KC", "Sức mạnh RS", "SOS / LPS", "TK & R/R"];
    const axes = rubric && Array.isArray(rubric.bars) && rubric.bars.length >= 3
      ? rubric.bars.map((b, i) => ({
          short: shortRadarAxisLabel(b.label, i),
          full: `${i + 1}. ${b.label}`,
          val: Number(b.val || 0),
          max: Math.max(1, Number(b.max || 10)),
        }))
      : [
          { short: shortLabels[0], full: "1. Cấu trúc nền & thời gian", val: Number(detail.scores?.base_structure || 0), max: 20 },
          { short: shortLabels[1], full: "2. Suy yếu áp lực bán", val: Number(detail.scores?.selling_weakness || 0), max: 20 },
          { short: shortLabels[2], full: "3. Hành vi KL & cung cầu", val: Number(detail.scores?.volume_supply_demand || 0), max: 15 },
          { short: shortLabels[3], full: "4. Đáy cao dần & gần kháng cự", val: Number(detail.scores?.hl_and_proximity || 0), max: 15 },
          { short: shortLabels[4], full: "5. Sức mạnh tương đối (RS)", val: Number(detail.scores?.relative_strength || 0), max: 10 },
          { short: shortLabels[5], full: "6. Dấu hiệu SOS / LPS / Spring", val: Number(detail.scores?.sos_lps_breakout || 0), max: 10 },
          { short: shortLabels[6], full: "7. Thanh khoản & R/R", val: Number(detail.scores?.liquidity_rr || 0), max: 10 },
        ];

    const isRisk = Boolean(rubric && rubric.is_risk_rubric);
    const strokeCol = isRisk || stageNum >= 3 ? (stageNum === 4 ? pal.rose : pal.amber) : (stageNum === 2 ? pal.blue : pal.emerald);
    const fillCol = isRisk || stageNum >= 3 ? (stageNum === 4 ? pal.roseSoft : pal.amberSoft) : (stageNum === 2 ? pal.blueSoft : pal.emeraldSoft);
    const glowId = isRisk || stageNum >= 3 ? (stageNum === 4 ? "ec-glow-rose" : "ec-glow-amber") : (stageNum === 2 ? "ec-glow-blue" : "ec-glow-emerald");

    let radarBox = document.getElementById("ec-rubric-radar-wrap");
    if (!radarBox) {
      radarBox = document.createElement("div");
      radarBox.id = "ec-rubric-radar-wrap";
      radarBox.className = "ec-rubric-radar-wrap";
      barsEl.insertAdjacentElement("beforebegin", radarBox);
    }

    const W = 286;
    const H = 220;
    const cx = W / 2;
    const cyMid = H / 2 + 4;
    const R = 74;
    const N = axes.length;
    const angleAt = (i) => -Math.PI / 2 + (i * 2 * Math.PI) / N;
    const ptAt = (i, ratio) => {
      const a = angleAt(i);
      return [cx + R * ratio * Math.cos(a), cyMid + R * ratio * Math.sin(a)];
    };

    const polyStr = (ratioFn) =>
      axes.map((ax, i) => {
        const [x, y] = ptAt(i, ratioFn(ax, i));
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      }).join(" ");

    radarBox.innerHTML = `
      <svg class="ec-radar-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Đồ thị Radar đa trục thang điểm Wyckoff">
        ${[0.33, 0.66, 1.0].map((lv) => `
          <polygon points="${polyStr(() => lv)}" fill="none" stroke="${lv === 0.66 ? pal.amber : pal.grid}" stroke-width="${lv === 0.66 ? 1.15 : 1}" ${lv === 0.66 ? 'stroke-dasharray="3 3"' : ""}></polygon>
        `).join("")}
        ${axes.map((_, i) => {
          const [x, y] = ptAt(i, 1.0);
          return `<line x1="${cx}" y1="${cyMid}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${pal.grid}" stroke-width="1"></line>`;
        }).join("")}
        <polygon points="${polyStr((ax) => Math.max(0.06, Math.min(1, ax.val / ax.max)))}" fill="${fillCol}" stroke="${strokeCol}" stroke-width="2" stroke-linejoin="round" filter="url(#${glowId})"></polygon>
        ${axes.map((ax, i) => {
          const ratio = Math.max(0.06, Math.min(1, ax.val / ax.max));
          const [vx, vy] = ptAt(i, ratio);
          const [lx, ly] = ptAt(i, 1.24);
          const anchor = Math.abs(lx - cx) < 10 ? "middle" : (lx > cx ? "start" : "end");
          return `
            <circle class="ec-radar-vertex" data-axidx="${i}" cx="${vx.toFixed(1)}" cy="${vy.toFixed(1)}" r="3.8" fill="${strokeCol}" stroke="${pal.surface}" stroke-width="1.6"></circle>
            <text x="${lx.toFixed(1)}" y="${(ly + 3.5).toFixed(1)}" text-anchor="${anchor}" fill="${pal.textSub}" font-size="11.5" font-weight="600">${esc(ax.short)}</text>
          `;
        }).join("")}
      </svg>
    `;

    const barRows = barsEl.querySelectorAll(".score-bar-row");
    const vertices = radarBox.querySelectorAll(".ec-radar-vertex");
    vertices.forEach((vEl) => {
      const idx = Number(vEl.dataset.axidx);
      const ax = axes[idx];
      vEl.addEventListener("mouseenter", (ev) => {
        vEl.setAttribute("r", "5.5");
        if (barRows[idx]) barRows[idx].classList.add("ec-bar-highlight");
        const pct = Math.round((ax.val / ax.max) * 100);
        showTooltip(ev, `
          <div class="ec-tip-title"><span>${esc(ax.full)}</span><strong class="mono">${pct}%</strong></div>
          <div class="ec-tip-row"><span class="ec-tip-lbl">Điểm thành phần</span><strong class="mono">${ax.val.toFixed(1)} / ${ax.max}</strong></div>
        `);
      });
      vEl.addEventListener("mousemove", positionTooltip);
      vEl.addEventListener("mouseleave", () => {
        vEl.setAttribute("r", "3.8");
        if (barRows[idx]) barRows[idx].classList.remove("ec-bar-highlight");
        hideTooltip();
      });
    });

    barRows.forEach((rowEl, idx) => {
      if (rowEl.dataset.ecRadarWired === "1") return;
      rowEl.dataset.ecRadarWired = "1";
      rowEl.addEventListener("mouseenter", () => {
        const vEl = radarBox.querySelector(`.ec-radar-vertex[data-axidx="${idx}"]`);
        if (vEl) vEl.setAttribute("r", "5.8");
        rowEl.classList.add("ec-bar-highlight");
      });
      rowEl.addEventListener("mouseleave", () => {
        const vEl = radarBox.querySelector(`.ec-radar-vertex[data-axidx="${idx}"]`);
        if (vEl) vEl.setAttribute("r", "3.8");
        rowEl.classList.remove("ec-bar-highlight");
      });
    });
  }

  function renderVrMicroCell(td, vrVal, vrTextOverride) {
    if (!td || !Number.isFinite(vrVal)) return;
    const pal = palette();
    const txt = vrTextOverride || `${vrVal.toFixed(2)}x`;
    const vrPct = Math.max(10, Math.min(100, (vrVal / 2.4) * 100));
    const col = vrVal >= 1.3 ? pal.emerald : (vrVal >= 0.9 ? pal.blue : pal.neutral);
    td.innerHTML = `
      <span class="ec-cell-stack">
        <span>${esc(txt)}</span>
        <span class="ec-micro-track"><span class="ec-micro-fill" style="width:${vrPct.toFixed(0)}%;background:${col};"></span></span>
      </span>
    `;
  }
  window.ecRenderVrMicroCell = renderVrMicroCell;

  function enhanceScreenerMicroVisuals() {
    const tbody = document.getElementById("screener-tbody");
    if (!tbody) return;
    const pal = palette();
    tbody.querySelectorAll("tr[data-code]").forEach((tr) => {
      if (tr.dataset.ecMicro === "1") return;
      const tds = tr.children;
      if (tds.length < 9) return;
      tr.dataset.ecMicro = "1";

      // Column 7: Cách KC (-1.5%..+6.0% sweet spot)
      const distTxt = (tds[7].textContent || "").trim();
      const distVal = parseFloat(distTxt.replace("+", ""));
      if (Number.isFinite(distVal)) {
        const inSweet = distVal >= -1.5 && distVal <= 6.0;
        const fillPct = Math.max(12, Math.min(100, 100 - (Math.abs(distVal) / 15) * 100));
        const col = inSweet ? pal.emerald : (distVal < -1.5 ? pal.blue : pal.neutral);
        tds[7].innerHTML = `
          <span class="ec-cell-stack">
            <span>${esc(distTxt)}</span>
            <span class="ec-micro-track"><span class="ec-micro-fill" style="width:${fillPct.toFixed(0)}%;background:${col};"></span></span>
          </span>
        `;
      }

      // Column 8: KL/TB20 (>= 1.30x breakout effort)
      const vrTxt = (tds[8].textContent || "").trim();
      const vrVal = parseFloat(vrTxt);
      if (Number.isFinite(vrVal)) {
        renderVrMicroCell(tds[8], vrVal, vrTxt);
      }
    });
  }

  /* ==================== 6. TAB 2: GAPPED ROUNDED CYCLE DONUT, GATE GAUGES & 19-SECTOR HATCHED BARS ==================== */
  function buildDonutArcsSvg(segments, size, radius, strokeW) {
    const cx = size / 2;
    const cy = size / 2;
    const C = 2 * Math.PI * radius;
    const activeSegs = segments.filter((s) => s.value > 0);
    const total = activeSegs.reduce((acc, s) => acc + s.value, 0) || 1;
    const gapPx = activeSegs.length > 1 ? 7 : 0;
    let offsetAcc = 0;

    return activeSegs.map((s, idx) => {
      const segLen = (s.value / total) * C;
      const drawLen = Math.max(2, segLen - gapPx);
      const dashArray = `${drawLen.toFixed(2)} ${(C - drawLen).toFixed(2)}`;
      const dashOffset = (-offsetAcc).toFixed(2);
      offsetAcc += segLen;
      return `
        <circle
          class="ec-donut-arc"
          data-didx="${idx}"
          data-key="${esc(s.key || "")}"
          cx="${cx}" cy="${cy}" r="${radius}"
          fill="none"
          stroke="${s.color}"
          stroke-width="${strokeW}"
          stroke-linecap="round"
          stroke-dasharray="${dashArray}"
          stroke-dashoffset="${dashOffset}"
          transform="rotate(-90 ${cx} ${cy})"
        ></circle>
      `;
    }).join("");
  }

  function renderEvilMarketTab() {
    if (typeof state === "undefined" || !state.overview) return;
    ensureEvilDefs();
    const ov = state.overview;
    const cb = ov.cycle_breadth || {};
    const pal = palette();

    // 6A. Gapped Rounded 4-Stage Cycle Donut
    const mktCbEl = document.getElementById("mkt-cycle-breadth-box");
    if (mktCbEl && cb.total) {
      const segs = [
        { key: "STAGE_1_ACCUMULATION", label: "GĐ 1 Tích lũy", count: Number(cb.stage1_count || 0), pct: Number(cb.stage1_pct || 0), color: pal.emerald, cls: "gd1-text", value: Number(cb.stage1_count || 0) },
        { key: "STAGE_2_MARKUP", label: "GĐ 2 Đẩy giá & Tái TL", count: Number(cb.stage2_count || 0), pct: Number(cb.stage2_pct || 0), color: pal.blue, cls: "gd2-text", value: Number(cb.stage2_count || 0) },
        { key: "STAGE_3_DISTRIBUTION", label: "GĐ 3 Phân phối", count: Number(cb.stage3_count || 0), pct: Number(cb.stage3_pct || 0), color: pal.amber, cls: "gd3-text", value: Number(cb.stage3_count || 0) },
        { key: "STAGE_4_MARKDOWN", label: "GĐ 4 Đè giá (Blacklist)", count: Number(cb.stage4_count || 0), pct: Number(cb.stage4_pct || 0), color: pal.rose, cls: "gd4-text", value: Number(cb.stage4_count || 0) },
      ];

      mktCbEl.innerHTML = `
        <div class="ec-cycle-donut-layout">
          <div class="ec-donut-box">
            <svg class="ec-donut-svg" viewBox="0 0 196 196" role="img" aria-label="Vòng tròn phân bổ 4 giai đoạn cổ phiếu HOSE">
              <circle cx="98" cy="98" r="72" fill="none" stroke="${pal.grid}" stroke-width="18"></circle>
              ${buildDonutArcsSvg(segs, 196, 72, 18)}
            </svg>
            <div class="ec-donut-center">
              <div class="ec-donut-center-val mono" id="ec-mkt-donut-val">${cb.total}</div>
              <div class="ec-donut-center-lbl" id="ec-mkt-donut-lbl">Mã đủ chuẩn HOSE</div>
            </div>
          </div>
          <div class="ec-cycle-legend-grid">
            ${segs.map((s, idx) => `
              <div class="ec-cycle-stage-row" role="button" tabindex="0" data-didx="${idx}" data-stage="${s.key}">
                <div>
                  <div style="font-weight:650;" class="${s.cls}">${esc(s.label)}</div>
                  <div style="font-size:12px;color:var(--text-muted);">Bấm để mở danh sách lọc mã</div>
                </div>
                <div style="text-align:right;" class="mono">
                  <strong style="font-size:14px;">${s.count} mã</strong>
                  <div style="font-size:12px;color:var(--text-secondary);">${s.pct}%</div>
                </div>
              </div>
            `).join("")}
            <div class="ec-cycle-stage-row" role="button" tabindex="0" data-stage="STAGE_4_MARKDOWN" data-phase="Phase E">
              <div>
                <div style="font-weight:650;" class="gdex-text">Danh sách theo dõi Kiệt sức bán</div>
                <div style="font-size:12px;color:var(--text-muted);">GĐ 4 cuối chu kỳ · Chờ tạo đáy</div>
              </div>
              <div style="text-align:right;" class="mono">
                <strong style="font-size:14px;">${cb.late_watchlist_count || 0} mã</strong>
                <div style="font-size:12px;color:var(--text-secondary);">Điểm &ge; 70</div>
              </div>
            </div>
          </div>
        </div>
      `;

      const dSvg = mktCbEl.querySelector(".ec-donut-svg");
      const cVal = mktCbEl.querySelector("#ec-mkt-donut-val");
      const cLbl = mktCbEl.querySelector("#ec-mkt-donut-lbl");
      const rows = mktCbEl.querySelectorAll(".ec-cycle-stage-row[data-didx]");
      const arcs = mktCbEl.querySelectorAll(".ec-donut-arc");

      const setHoverStage = (idx) => {
        if (idx < 0 || !segs[idx]) {
          dSvg.classList.remove("has-hover");
          arcs.forEach((a) => a.classList.remove("is-hovered"));
          rows.forEach((r) => r.classList.remove("is-hovered"));
          cVal.textContent = String(cb.total);
          cVal.style.color = "";
          cLbl.textContent = "Mã đủ chuẩn HOSE";
          return;
        }
        const s = segs[idx];
        dSvg.classList.add("has-hover");
        arcs.forEach((a) => a.classList.toggle("is-hovered", Number(a.dataset.didx) === idx));
        rows.forEach((r) => r.classList.toggle("is-hovered", Number(r.dataset.didx) === idx));
        cVal.textContent = `${s.pct}%`;
        cVal.style.color = s.color;
        cLbl.textContent = `${s.label} (${s.count} mã)`;
      };

      const jumpStage = (stKey, phKey = "") => {
        if (typeof applyTabLayout === "function") applyTabLayout("screener");
        if (typeof setActiveStage === "function") setActiveStage(stKey, { top15Only: false, phase: phKey });
      };

      arcs.forEach((arc) => {
        const idx = Number(arc.dataset.didx);
        arc.addEventListener("mouseenter", () => setHoverStage(idx));
        arc.addEventListener("mouseleave", () => setHoverStage(-1));
        arc.addEventListener("click", () => jumpStage(segs[idx].key));
      });
      mktCbEl.querySelectorAll(".ec-cycle-stage-row").forEach((row) => {
        const idx = row.dataset.didx !== undefined ? Number(row.dataset.didx) : -1;
        if (idx >= 0) {
          row.addEventListener("mouseenter", () => setHoverStage(idx));
          row.addEventListener("mouseleave", () => setHoverStage(-1));
        }
        row.addEventListener("click", () => jumpStage(row.dataset.stage, row.dataset.phase || ""));
        row.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            jumpStage(row.dataset.stage, row.dataset.phase || "");
          }
        });
      });
    }

    // 6B. Market Gate V2 Polarity Meters inside Radar Box
    const radarBox = document.getElementById("mkt-radar-box");
    if (radarBox && ov.market_radar && ov.market_radar.available && !radarBox.querySelector(".ec-gate-meter")) {
      const r = ov.market_radar;
      const d = r.derivatives_vn30f1m || {};
      const cells = radarBox.querySelectorAll(".radar-cell");
      if (cells[0] && d.basis_pts !== undefined) {
        const bVal = Number(d.basis_pts || 0);
        const pctPos = Math.max(4, Math.min(96, ((bVal + 20) / 40) * 100));
        const threshPos = ((-8 + 20) / 40) * 100; // -8.0 caution threshold
        cells[0].insertAdjacentHTML("beforeend", `
          <div class="ec-gate-meter">
            <div class="ec-gate-track">
              <div class="ec-gate-fill" style="width:${pctPos.toFixed(1)}%;background:${bVal <= -8 ? pal.rose : (bVal >= 0 ? pal.emerald : pal.blue)};"></div>
              <span class="ec-gate-thresh" style="left:${threshPos}%;" title="Ngưỡng cảnh báo Phái sinh Basis ≤ -8đ"></span>
            </div>
            <div class="ec-gate-caption"><span>-20đ</span><span>Cảnh báo ≤ -8đ</span><span>+20đ</span></div>
          </div>
        `);
      }
      if (cells[1] && r.mcclellan_osc !== undefined) {
        const mcVal = Number(r.mcclellan_osc || 0);
        const pctPos = Math.max(4, Math.min(96, ((mcVal + 40) / 80) * 100));
        const threshPos = ((-6 + 40) / 80) * 100; // -6.0 caution threshold
        cells[1].insertAdjacentHTML("beforeend", `
          <div class="ec-gate-meter">
            <div class="ec-gate-track">
              <div class="ec-gate-fill" style="width:${pctPos.toFixed(1)}%;background:${mcVal < -6 ? pal.rose : (mcVal >= 0 ? pal.emerald : pal.amber)};"></div>
              <span class="ec-gate-thresh" style="left:${threshPos}%;" title="Ngưỡng Market Gate V2: McClellan < -6"></span>
            </div>
            <div class="ec-gate-caption"><span>-40</span><span>Gate V2: -6.0</span><span>+40</span></div>
          </div>
        `);
      }
    }

    // 6C. 19-Sector ICB2 Duotone + Hatched Momentum Chart
    const secTbody = document.getElementById("sectors-tbody");
    if (secTbody && Array.isArray(ov.sectors) && ov.sectors.length) {
      const tblWrap = secTbody.closest(".table-wrap");
      const panel = secTbody.closest(".panel");
      if (panel && tblWrap) {
        const header = panel.querySelector(".panel-header");
        if (header && !header.querySelector("#ec-sector-switch")) {
          const sw = document.createElement("div");
          sw.id = "ec-sector-switch";
          sw.className = "ec-view-switch";
          sw.innerHTML = `
            <button type="button" class="ec-view-btn active" data-sview="chart">Biểu đồ</button>
            <button type="button" class="ec-view-btn" data-sview="table">Bảng số</button>
          `;
          header.appendChild(sw);
          sw.querySelectorAll(".ec-view-btn").forEach((btn) => {
            btn.addEventListener("click", () => {
              EC.sectorMode = btn.dataset.sview || "chart";
              sw.querySelectorAll(".ec-view-btn").forEach((b) => b.classList.toggle("active", b === btn));
              visSec.style.display = EC.sectorMode === "chart" ? "" : "none";
              tblWrap.style.display = EC.sectorMode === "chart" ? "none" : "";
            });
          });
        }

        let visSec = panel.querySelector("#ec-sector-chart-wrap");
        if (!visSec) {
          visSec = document.createElement("div");
          visSec.id = "ec-sector-chart-wrap";
          visSec.className = "ec-sector-chart-wrap";
          tblWrap.insertAdjacentElement("beforebegin", visSec);
        }

        let maxSpan = 10;
        ov.sectors.forEach((s) => {
          maxSpan = Math.max(maxSpan, Math.abs(Number(s.avg_ret_20d || 0)), Math.abs(Number(s.avg_ret_60d || 0)));
        });
        maxSpan = Math.ceil(maxSpan * 1.12);

        const segStyle = (val) => {
          const wPct = Math.max(1.2, (Math.abs(val) / (2 * maxSpan)) * 100);
          return val >= 0
            ? `left:50%;width:${wPct.toFixed(2)}%;`
            : `left:${(50 - wPct).toFixed(2)}%;width:${wPct.toFixed(2)}%;`;
        };

        visSec.innerHTML = `
          <div class="ec-sector-legend">
            <span>Thanh đặc = <strong>TB 20 phiên</strong> · Thanh vân gạch chéo = <strong>TB 60 phiên</strong></span>
            <span>Bấm vào ngành để lọc cổ phiếu</span>
          </div>
          <div class="ec-sector-col-head" aria-hidden="true">
            <span>#</span>
            <span>Nhóm ngành ICB</span>
            <span style="text-align:center;">Biên độ 20p / 60p</span>
            <span style="text-align:right;">TB 20p</span>
            <span class="ec-sec-ma50-col" style="text-align:right;" title="Tỷ lệ cổ phiếu nằm trên đường MA50">&gt;MA50</span>
          </div>
          <div class="ec-sector-list">
            ${ov.sectors.map((s) => {
              const r20 = Number(s.avg_ret_20d || 0);
              const r60 = Number(s.avg_ret_60d || 0);
              const ma50 = Number(s.pct_above_ma50 || 0);
              return `
                <div class="ec-sector-row" role="button" tabindex="0" title="${esc(s.sector)} (${s.stock_count} mã)" data-sector="${esc(s.sector)}" data-cnt="${s.stock_count}" data-r20="${r20}" data-r60="${r60}" data-ma50="${ma50}">
                  <span class="mono" style="font-size:12px;color:var(--text-muted);">#${s.rank}</span>
                  <strong style="font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${esc(s.sector)}">${esc(s.sector)}</strong>
                  <div class="ec-sec-bars-dual">
                    <span class="ec-sec-zero" style="left:50%;"></span>
                    <div class="ec-sec-bar-line">
                      <span class="ec-sec-bar-seg" style="${segStyle(r20)}background:${r20 >= 0 ? pal.emerald : pal.rose};"></span>
                    </div>
                    <div class="ec-sec-bar-line">
                      <span class="ec-sec-bar-seg is-hatched-60d" style="${segStyle(r60)}"></span>
                    </div>
                  </div>
                  <strong class="mono ${r20 >= 0 ? "pos" : "neg"}" style="font-size:12px;text-align:right;">${fmtPct(r20, 1)}</strong>
                  <span class="mono ec-sec-ma50-col" style="font-size:12px;text-align:right;color:${ma50 >= 50 ? pal.emerald : pal.textMuted};">${ma50.toFixed(0)}%</span>
                </div>
              `;
            }).join("")}
          </div>
        `;

        visSec.querySelectorAll(".ec-sector-row").forEach((row) => {
          row.addEventListener("mouseenter", (ev) => {
            visSec.querySelector(".ec-sector-list")?.classList.add("has-hover");
            const r20 = Number(row.dataset.r20);
            const r60 = Number(row.dataset.r60);
            showTooltip(ev, `
              <div class="ec-tip-title"><span>${esc(row.dataset.sector)}</span><span class="mono">${esc(row.dataset.cnt)} mã</span></div>
              <div class="ec-tip-row"><span class="ec-tip-lbl"><span class="ec-tip-swatch" style="background:${r20 >= 0 ? pal.emerald : pal.rose}"></span>Sức mạnh 20 phiên</span><strong class="mono ${r20 >= 0 ? "pos" : "neg"}">${fmtPct(r20)}</strong></div>
              <div class="ec-tip-row"><span class="ec-tip-lbl"><span class="ec-tip-swatch is-hatched"></span>Nền 60 phiên</span><strong class="mono ${r60 >= 0 ? "pos" : "neg"}">${fmtPct(r60)}</strong></div>
              <div class="ec-tip-row"><span class="ec-tip-lbl">Tỷ lệ mã &gt; MA50</span><strong class="mono">${Number(row.dataset.ma50).toFixed(0)}%</strong></div>
            `);
          });
          row.addEventListener("mousemove", positionTooltip);
          row.addEventListener("mouseleave", () => {
            visSec.querySelector(".ec-sector-list")?.classList.remove("has-hover");
            hideTooltip();
          });
          row.addEventListener("click", () => {
            const sec = row.dataset.sector;
            if (typeof applyTabLayout === "function") applyTabLayout("screener");
            const sel = document.getElementById("filter-sector");
            const chkTop = document.getElementById("chk-top15-only");
            if (chkTop) chkTop.checked = false;
            if (sel) {
              sel.value = sec;
              sel.dispatchEvent(new Event("change", { bubbles: true }));
            }
          });
          row.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter" || ev.key === " ") {
              ev.preventDefault();
              row.click();
            }
          });
        });

        visSec.style.display = EC.sectorMode === "chart" ? "" : "none";
        tblWrap.style.display = EC.sectorMode === "chart" ? "none" : "";
      }
    }
  }

  /* ==================== 7. TAB 5: DYNAMIC CASH-SLOTS (4x25%) & ALLOCATION DONUT ==================== */
  function renderEvilPersonalDeck(payload) {
    const kpiGrid = document.getElementById("w1c-summary-grid");
    if (!kpiGrid || !payload) return;
    ensureEvilDefs();
    const pal = palette();

    let deck = document.getElementById("ec-personal-deck");
    if (!deck) {
      deck = document.createElement("div");
      deck.id = "ec-personal-deck";
      deck.className = "ec-personal-deck block-gap";
      kpiGrid.insertAdjacentElement("afterend", deck);
    }

    const acct = payload.account || {};
    const gate = payload.market_gate || {};
    const adtv = payload.adtv_policy || {};
    const positions = payload.positions_advice || [];
    const nav = Math.max(0, Number(acct.nav_vnd || 0));
    const cash = Math.max(0, Number(acct.cash_vnd || 0));
    const rawMaxPos = gate.max_pos_allowed !== undefined && gate.max_pos_allowed !== null ? Number(gate.max_pos_allowed) : 4;
    const isDowntrendDef = rawMaxPos === 0;
    const maxPos = isDowntrendDef ? 1 : Math.max(1, rawMaxPos);
    const usedSlots = Math.max(0, Number(gate.used_slots || 0));
    const freeAfterSell = Math.max(0, Number(gate.slots_free_after_sell ?? gate.slots_free ?? 0));
    const usedAfterSell = Math.max(0, maxPos - freeAfterSell);

    // 4 chambers (each 1.0 slot = 25% NAV)
    const chambers = [0, 1, 2, 3].map((i) => {
      const active = i < maxPos;
      const curFill = Math.max(0, Math.min(1, usedSlots - i)) * 100;
      const afterFill = Math.max(0, Math.min(1, usedAfterSell - i)) * 100;
      const isReleasing = curFill > afterFill + 2;
      const lbl = active
        ? (isDowntrendDef && i === 0 ? `S1 GĐ4 · ${curFill.toFixed(0)}%` : `S${i + 1} · ${curFill.toFixed(0)}%`)
        : `S${i + 1} Khóa TT`;
      return { idx: i + 1, active, curFill, isReleasing, lbl };
    });

    // Capital sweet-spot marker position (log scale 30M .. 30B)
    const navClamped = Math.max(30e6, Math.min(30e9, nav || 500e6));
    const logPos = ((Math.log10(navClamped) - Math.log10(30e6)) / (Math.log10(30e9) - Math.log10(30e6))) * 100;
    let zoneLabel = "Chưa nạp vốn ( Chuẩn Vùng Vàng: 200 triệu – 2 tỷ VNĐ )";
    if (nav > 0) {
      if (nav < 75e6) zoneLabel = "Vốn nhỏ (< 75 tr): Dễ vướng lô chẵn 100 cp khi tách TP50";
      else if (nav <= 2e9) zoneLabel = "Vùng Vàng Tối Ưu (200 tr – 2 tỷ): Đặt thẳng 1 lệnh 14:30 ATC";
      else if (nav <= 15e9) zoneLabel = "Vốn Lớn (2 – 15 tỷ): Nên chia nhỏ lệnh LO (14:00) + ATC cho Midcap";
      else zoneLabel = "Trên 15 tỷ: Chú ý trần thanh khoản ADTV nhóm Midcap";
    }

    // Allocation breakdown by strategy engine
    let mvLeader = 0;
    let mvWyckoff = 0;
    let mvGd4 = 0;
    positions.forEach((p) => {
      const mv = Math.max(0, Number(p.market_value_vnd || 0));
      if (p.position_type === "leader") mvLeader += mv;
      else if (p.position_type === "gd4c" || p.position_type === "sw_gd4") mvGd4 += mv;
      else mvWyckoff += mv;
    });

    const totalBase = nav > 0 ? nav : 1;
    const allocSegs = nav > 0
      ? [
          { label: "Super-Leader", value: mvLeader, pct: (mvLeader / totalBase) * 100, color: pal.emerald },
          { label: "Wyckoff GĐ1/2", value: mvWyckoff, pct: (mvWyckoff / totalBase) * 100, color: pal.blue },
          { label: "Bắt đáy GĐ4", value: mvGd4, pct: (mvGd4 / totalBase) * 100, color: pal.amber },
          { label: "Tiền mặt", value: cash, pct: (cash / totalBase) * 100, color: pal.neutral },
        ]
      : [{ label: "Chưa nạp vốn", value: 1, pct: 100, color: pal.grid }];

    deck.innerHTML = `
      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">Quản Trị 4 Slot Tĩnh Chống Nhiễu (W1C-OMEGA-V8+)</h2>
          <span class="badge ${isDowntrendDef ? "badge-warn" : "badge-pass"} mono">${isDowntrendDef ? `Phòng thủ · ${usedSlots.toFixed(2)}/1.00 suất GĐ4` : `${usedSlots.toFixed(2)} / ${maxPos}.00 suất`}</span>
        </div>
        <div class="panel-body">
          <div style="font-size:12px;color:var(--text-secondary);">Tính theo tỷ lệ vốn giải ngân thực tế (mỗi khoang = <strong>25% NAV</strong>), tự mở khóa phần vốn dư khi lệnh bị cắt trần ADTV.</div>
          <div class="ec-slot-chambers">
            ${chambers.map((c) => `
              <div class="ec-chamber" style="${c.active ? "" : "opacity:0.48;"}" title="${c.active ? `Khoang ${c.idx} (25% NAV): Đã dùng ${c.curFill.toFixed(0)}%` : "Khoang tạm khóa do chế độ thị trường"}">
                <div class="ec-chamber-fill ${c.isReleasing ? "is-releasing" : ""}" style="width:${c.curFill.toFixed(1)}%;"></div>
                <span class="ec-chamber-lbl mono"><span class="ec-chamber-lbl-pill">${esc(c.lbl)}</span></span>
              </div>
            `).join("")}
          </div>
          <div class="ec-capacity-zone-bar">
            <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;">
              <span style="font-weight:600;color:var(--text-primary);">${esc(zoneLabel)}</span>
              <span class="mono" style="color:var(--text-secondary);">Trần ADTV: <strong>${Number(adtv.effective_pct || 10).toFixed(1)}%</strong></span>
            </div>
            <div class="ec-zone-track">
              <span class="ec-zone-marker" style="left:${logPos.toFixed(1)}%;"></span>
            </div>
            <div class="ec-gate-caption"><span>50 tr</span><span>Vùng Vàng 200 tr – 2 tỷ</span><span>5 – 12 tỷ (Chia LO)</span><span>20+ tỷ</span></div>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <h2 class="panel-title">Cơ Cấu Phân Bổ Nguồn Vốn</h2>
          <span class="badge badge-info mono">${positions.length} vị thế</span>
        </div>
        <div class="panel-body">
          <div class="ec-alloc-flex">
            <div class="ec-alloc-donut-mini">
              <svg class="ec-donut-svg" viewBox="0 0 128 128" aria-label="Cơ cấu phân bổ danh mục cá nhân">
                <circle cx="64" cy="64" r="48" fill="none" stroke="${pal.grid}" stroke-width="14"></circle>
                ${nav > 0 ? buildDonutArcsSvg(allocSegs, 128, 48, 14) : ""}
              </svg>
              <div class="ec-donut-center" style="padding:12px;">
                <div class="ec-donut-center-val mono" style="font-size:15px;">${nav > 0 ? `${(100 - (cash / totalBase) * 100).toFixed(0)}%` : "0%"}</div>
                <div class="ec-donut-center-lbl" style="font-size:11.5px;">Tỷ trọng CP</div>
              </div>
            </div>
            <div style="display:flex;flex-direction:column;gap:6px;font-size:12px;">
              ${(nav > 0 ? allocSegs : [
                { label: "Super-Leader", value: 0, pct: 0, color: pal.emerald },
                { label: "Wyckoff GĐ1/2", value: 0, pct: 0, color: pal.blue },
                { label: "Bắt đáy GĐ4", value: 0, pct: 0, color: pal.amber },
                { label: "Tiền mặt", value: 0, pct: 0, color: pal.neutral },
              ]).map((s) => `
                <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                  <span style="display:inline-flex;align-items:center;gap:6px;color:var(--text-secondary);">
                    <span class="ec-tip-swatch" style="background:${s.color};"></span>${esc(s.label)}
                  </span>
                  <strong class="mono">${s.pct.toFixed(1)}% <span style="font-weight:500;color:var(--text-muted);">(${fmtVndShort(s.value)})</span></strong>
                </div>
              `).join("")}
            </div>
          </div>
        </div>
      </div>
    `;
  }

  /* ==================== 8. TAB 3: OOS VISUAL SUMMARY DECK & SENSITIVITY HEATMAP ==================== */
  function renderEvilBacktestDeck(bt) {
    const grid = document.getElementById("bt-tables-grid");
    if (!grid || !bt || !bt.available) return;
    ensureEvilDefs();
    const pal = palette();

    let deck = document.getElementById("ec-bt-visual-deck");
    if (!deck) {
      deck = document.createElement("div");
      deck.id = "ec-bt-visual-deck";
      deck.className = "block-gap";
      grid.insertAdjacentElement("beforebegin", deck);
    }

    if (EC.btGroup === "sens") {
      const sens = (bt.sensitivity || []).filter((r) => String(r.group).includes("65") || String(r.group).includes("QUAL"));
      const rowsUse = sens.length ? sens : (bt.sensitivity || []);
      let bestPf = -Infinity;
      rowsUse.forEach((r) => { if (Number(r.profit_factor || 0) > bestPf) bestPf = Number(r.profit_factor || 0); });

      deck.innerHTML = `
        <div class="panel">
          <div class="panel-header">
            <h2 class="panel-title">Ma Trận Nhiệt Độ Nhạy Chốt Lời / Cắt Lỗ (Profit Factor &amp; Lãi Ròng TB)</h2>
            <span class="badge badge-pass">Viền xanh = Cao nguyên tối ưu</span>
          </div>
          <div class="panel-body">
            <div class="ec-sens-heatmap">
              ${rowsUse.map((r) => {
                const pf = Number(r.profit_factor || 0);
                const avgR = Number(r.avg_net_ret_pct || 0);
                const isBest = Math.abs(pf - bestPf) < 0.03;
                const cls = pf >= 1.8 ? "heat-p3" : (pf >= 1.45 ? "heat-p2" : (pf >= 1.15 ? "heat-p1" : "heat-n1"));
                return `
                  <div class="ec-sens-cell ${cls} ${isBest ? "is-best" : ""}">
                    <div style="display:flex;justify-content:space-between;font-size:12px;font-weight:650;margin-bottom:4px;">
                      <span>TP +${r.target_pct}% / SL -${r.stop_pct}%</span>
                      <strong class="mono pos">PF ${pf.toFixed(2)}</strong>
                    </div>
                    <div class="mono" style="font-size:11.5px;color:var(--text-secondary);">
                      Thắng <strong>${r.win_rate_pct}%</strong> · TB <strong class="${avgR >= 0 ? "pos" : "neg"}">${fmtPct(avgR)}</strong> · ${r.trades} lệnh
                    </div>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
        </div>
      `;
      return;
    }

    if (EC.btGroup === "stages") {
      const trs = bt.stage2_trailing || [];
      const s3 = bt.stage3_dist || [];
      deck.innerHTML = `
        <div class="ec-bt-visual-grid">
          <div class="panel">
            <div class="panel-header"><h2 class="panel-title">GĐ 2: Hiệu Quả 3 Quy Tắc Trailing Stop</h2></div>
            <div class="panel-body" style="display:flex;flex-direction:column;gap:10px;">
              ${trs.map((r) => {
                const pf = Number(r.profit_factor || 0);
                const wPct = Math.min(100, (pf / 3.2) * 100);
                return `
                  <div>
                    <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:4px;">
                      <strong>${esc(r.rule)}</strong>
                      <span class="mono">PF <strong class="pos">${pf.toFixed(2)}</strong> · TB <strong>${fmtPct(r.avg_net_ret_pct)}</strong></span>
                    </div>
                    <div class="bar-track" style="height:8px;"><div class="bar-fill" style="width:${wPct.toFixed(1)}%;background:${pal.blue};"></div></div>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
          <div class="panel">
            <div class="panel-header"><h2 class="panel-title">GĐ 3: Mức Sụt Giảm Tránh Được Nhờ Cảnh Báo Phân Phối</h2></div>
            <div class="panel-body" style="display:flex;flex-direction:column;gap:10px;">
              ${s3.map((r) => {
                const av = Math.abs(Number(r.avg_avoided_dd_pct || 0));
                const wPct = Math.min(100, (av / 18) * 100);
                return `
                  <div>
                    <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:4px;">
                      <strong>${esc(r.group)} (${r.signals} tín hiệu)</strong>
                      <span class="mono pos">Tránh được <strong>+${av.toFixed(2)}% DD</strong></span>
                    </div>
                    <div class="bar-track" style="height:8px;"><div class="bar-fill" style="width:${wPct.toFixed(1)}%;background:${pal.emerald};"></div></div>
                  </div>
                `;
              }).join("")}
            </div>
          </div>
        </div>
      `;
      return;
    }

    // Default "core": Cohort comparison (>=80 vs >=65 vs Control <50 Hatched)
    const ovRows = bt.overall || [];
    const hRows = (bt.horizons || []).filter((r) => String(r.horizon).includes("20"));
    if (!ovRows.length) {
      deck.innerHTML = "";
      return;
    }
    const maxWr = Math.max(70, ...ovRows.map((r) => Number(r.win_rate_pct || 0)));

    deck.innerHTML = `
      <div class="ec-bt-visual-grid">
        <div class="panel">
          <div class="panel-header">
            <h2 class="panel-title">Đối Chiếu Nhóm Điểm Cao vs Nhóm Đối Chứng (&lt;50đ Vân Chéo)</h2>
          </div>
          <div class="panel-body ec-plot-surface" style="display:flex;flex-direction:column;gap:11px;">
            ${ovRows.map((r) => {
              const g = String(r.group || "");
              const isCtrl = g.includes("CONTROL") || g.includes("50");
              const isHigh = g.includes("80");
              const lbl = g.replace("ALL_QUALIFIED_65+", "Đạt chuẩn (≥ 65đ)").replace("HIGH_80+", "Điểm cao (≥ 80đ)").replace("PRE_BO_65_79", "Pre-Breakout (65–79đ)").replace("CONTROL_<50", "Đối chứng (< 50đ)");
              const wr = Number(r.win_rate_pct || 0);
              const pf = Number(r.profit_factor || 0);
              const avgR = Number(r.avg_net_ret_pct || 0);
              const wPct = Math.min(100, (wr / maxWr) * 100);
              const barStyle = isCtrl
                ? `width:${wPct.toFixed(1)}%;background:repeating-linear-gradient(-45deg,${pal.neutral},${pal.neutral} 2px,transparent 2px,transparent 4.5px);border:1px solid ${pal.neutral};`
                : `width:${wPct.toFixed(1)}%;background:${isHigh ? pal.blue : pal.emerald};`;
              return `
                <div>
                  <div style="display:flex;justify-content:space-between;align-items:center;font-size:12px;margin-bottom:4px;">
                    <strong>${esc(lbl)} <span style="font-weight:400;color:var(--text-muted);">(${r.trades} lệnh)</span></strong>
                    <span class="mono">Thắng <strong>${wr.toFixed(1)}%</strong> · PF <strong class="${pf >= 1.3 ? "pos" : "neg"}">${pf.toFixed(2)}</strong> · TB <strong class="${avgR >= 0 ? "pos" : "neg"}">${fmtPct(avgR)}</strong></span>
                  </div>
                  <div class="bar-track" style="height:9px;"><div class="bar-fill" style="${barStyle}"></div></div>
                </div>
              `;
            }).join("")}
          </div>
        </div>

        <div class="panel">
          <div class="panel-header">
            <h2 class="panel-title">Xác Suất Bứt Phá Chạm Mục Tiêu Sau 20 Phiên</h2>
          </div>
          <div class="panel-body ec-plot-surface" style="display:flex;flex-direction:column;gap:11px;">
            ${hRows.map((r) => {
              const g = String(r.group || "");
              const isCtrl = g.includes("CONTROL") || g.includes("50");
              const isHigh = g.includes("80");
              const hit = Number(r.breakout_success_pct || 0);
              const barStyle = isCtrl
                ? `width:${Math.min(100, hit).toFixed(1)}%;background:repeating-linear-gradient(-45deg,${pal.neutral},${pal.neutral} 2px,transparent 2px,transparent 4.5px);border:1px solid ${pal.neutral};`
                : `width:${Math.min(100, hit).toFixed(1)}%;background:${isHigh ? pal.blue : pal.emerald};`;
              return `
                <div>
                  <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:4px;">
                    <strong>${esc(g.replace("ALL_QUALIFIED_65+", "Đạt chuẩn (≥ 65đ)").replace("HIGH_80+", "Điểm cao (≥ 80đ)").replace("CONTROL_<50", "Đối chứng (< 50đ)"))}</strong>
                    <strong class="mono ${isCtrl ? "" : (isHigh ? "accent-text" : "pos")}">${hit.toFixed(1)}% chạm Target</strong>
                  </div>
                  <div class="bar-track" style="height:9px;"><div class="bar-fill" style="${barStyle}"></div></div>
                </div>
              `;
            }).join("")}
          </div>
        </div>
      </div>
    `;
  }

  /* ==================== 9. CLEAN FUNCTION WRAPPERS & THEME RE-RENDER HOOKS ==================== */
  function hookRenderFunctions() {
    ensureEvilDefs();

    // 1. Wrap renderScreenerTable -> micro-indicators
    if (typeof window.renderScreenerTable === "function" && !window.renderScreenerTable._ecWrapped) {
      const orig = window.renderScreenerTable;
      const wrapped = function () {
        const res = orig.apply(this, arguments);
        enhanceScreenerMicroVisuals();
        return res;
      };
      wrapped._ecWrapped = true;
      window.renderScreenerTable = wrapped;
    }

    // 2. Wrap renderStockChartAndDetails -> 7-Axis Glowing Wyckoff Radar
    if (typeof window.renderStockChartAndDetails === "function" && !window.renderStockChartAndDetails._ecWrapped) {
      const orig = window.renderStockChartAndDetails;
      const wrapped = function (detail) {
        const res = orig.apply(this, arguments);
        renderWyckoffRubricRadar(detail);
        return res;
      };
      wrapped._ecWrapped = true;
      window.renderStockChartAndDetails = wrapped;
    }

    // 3. Wrap renderMarketTab -> Gapped Donut, Gate Gauges & 19-Sector Hatched Bars
    if (typeof window.renderMarketTab === "function" && !window.renderMarketTab._ecWrapped) {
      const orig = window.renderMarketTab;
      const wrapped = function () {
        const res = orig.apply(this, arguments);
        setTimeout(renderEvilMarketTab, 0);
        return res;
      };
      wrapped._ecWrapped = true;
      window.renderMarketTab = wrapped;
    }

    // 4. Wrap renderPaperTrading -> Scrubbing Header, Underwater Drawdown, 3-Regime Hatched SVG & Monthly Alpha Heatmap
    if (typeof window.renderPaperTrading === "function" && !window.renderPaperTrading._ecWrapped) {
      const orig = window.renderPaperTrading;
      const wrapped = function (payload) {
        const res = orig.apply(this, arguments);
        renderPaperUnderwaterAndScrub(payload);
        renderEvilRegimeChart(payload);
        renderEvilMonthlyAlpha(payload);
        return res;
      };
      wrapped._ecWrapped = true;
      window.renderPaperTrading = wrapped;
    }

    // 5. Wrap renderW1cPersonalBot -> Dynamic Cash-Slots (4x25%) & Allocation Donut
    if (typeof window.renderW1cPersonalBot === "function" && !window.renderW1cPersonalBot._ecWrapped) {
      const orig = window.renderW1cPersonalBot;
      const wrapped = function (payload) {
        const res = orig.apply(this, arguments);
        renderEvilPersonalDeck(payload);
        return res;
      };
      wrapped._ecWrapped = true;
      window.renderW1cPersonalBot = wrapped;
    }

    // 6. Wrap renderBacktest -> OOS Cohort Hatched Comparison & Sensitivity Heatmap
    if (typeof window.renderBacktest === "function" && !window.renderBacktest._ecWrapped) {
      const orig = window.renderBacktest;
      const wrapped = function (bt) {
        const res = orig.apply(this, arguments);
        renderEvilBacktestDeck(bt);
        return res;
      };
      wrapped._ecWrapped = true;
      window.renderBacktest = wrapped;
    }

    // Hook OOS subtabs to switch OOS Visual Deck in lockstep
    document.querySelectorAll("#bt-subtabs-bar .chip").forEach((ch) => {
      ch.addEventListener("click", () => {
        EC.btGroup = ch.dataset.btGroup || "core";
        if (typeof state !== "undefined" && state.backtest) {
          renderEvilBacktestDeck(state.backtest);
        }
      });
    });

    // Initial catch-up render if data already loaded before script boot
    enhanceScreenerMicroVisuals();
    const scrTbody = document.getElementById("screener-tbody");
    if (scrTbody && typeof MutationObserver !== "undefined") {
      let microQueued = false;
      const scrObs = new MutationObserver(() => {
        if (microQueued) return;
        microQueued = true;
        requestAnimationFrame(() => {
          microQueued = false;
          enhanceScreenerMicroVisuals();
        });
      });
      scrObs.observe(scrTbody, { childList: true });
    }
    if (typeof state !== "undefined") {
      if (state.currentDetail) renderWyckoffRubricRadar(state.currentDetail);
      if (state.overview && document.getElementById("tab-market")?.classList.contains("active")) renderEvilMarketTab();
      if (state.paper) {
        renderPaperUnderwaterAndScrub(state.paper);
        renderEvilRegimeChart(state.paper);
        renderEvilMonthlyAlpha(state.paper);
      }
      if (state.backtest) renderEvilBacktestDeck(state.backtest);
    }
    if (typeof w1cState !== "undefined" && w1cState.data) {
      renderEvilPersonalDeck(w1cState.data);
    }

    // Re-render SVG palettes & canvases seamlessly whenever Light / Dark theme toggles
    const themeObs = new MutationObserver(() => {
      ensureEvilDefs();
      drawUnderwaterCanvas();
      if (typeof state !== "undefined") {
        if (state.currentDetail) renderWyckoffRubricRadar(state.currentDetail);
        if (state.overview) renderEvilMarketTab();
        if (state.paper) {
          renderEvilRegimeChart(state.paper);
          renderEvilMonthlyAlpha(state.paper);
        }
        if (state.backtest) renderEvilBacktestDeck(state.backtest);
      }
      if (typeof w1cState !== "undefined" && w1cState.data) {
        renderEvilPersonalDeck(w1cState.data);
      }
    });
    themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    window.ecRenderPersonalDeck = renderEvilPersonalDeck;
    window.ecRenderMarketTab = renderEvilMarketTab;

    window.addEventListener("resize", () => {
      drawUnderwaterCanvas();
      hideTooltip();
    }, { passive: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", hookRenderFunctions);
  } else {
    hookRenderFunctions();
  }
})();
