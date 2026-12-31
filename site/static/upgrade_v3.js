/* ==========================================================================
   IMPECCABLE UI CONTROLLER ENHANCEMENTS (`staging_ui_impeccable`)
   - Concise Flat 3-Cell Market Pulse Bar (zero nested cards, zero side stripes)
   - Segmented Stock Detail Inspector (`Kế hoạch & Điểm số` | `Chỉ báo & Cơ bản` | `Bằng chứng 5 Phase` | `Xem tất cả`)
   - Keyboard Accelerators (`/` quick ticker search, `Esc` dismiss modal/menu/fullscreen)
   - Flat Hairline Derivatives & Cap-Rotation Matrix on Tab 2
   - Dynamic Stage CSV links, Pre-15:05 ICT EOD guard, 1-Click Add to Personal, Static Mode Fallback
   ========================================================================== */

(function () {
  "use strict";

  function fmtDerivContractLabel(rawCode) {
    const s = String(rawCode || "").trim();
    if (!s || /^41I/i.test(s)) return "VN30F1M";
    return s;
  }

  function regShortVi(reg) {
    if (reg === "UPTREND") return "Xu hướng Tăng · Ưu tiên mở vị thế";
    if (reg === "DOWNTREND") return "Phòng thủ Giảm · Ưu tiên giữ tiền";
    return "Đi ngang Chọn lọc · Kỷ luật nền chặt";
  }

  function regBadgeClass(reg) {
    if (reg === "UPTREND") return "badge-pass";
    if (reg === "DOWNTREND") return "badge-fail";
    return "badge-warn";
  }

  function updateDynamicStageCsvLink() {
    const link = document.getElementById("export-top15-link");
    if (!link) return;
    const st = state.filterStage || "STAGE_1_ACCUMULATION";
    const phSel = document.getElementById("filter-phase");
    const curPhase = phSel ? phSel.value : "";
    const isStatic = Boolean(window.WQ_STATIC_MODE);
    const wrapUrl = (u) => (isStatic && typeof withCacheBust === "function" ? withCacheBust(u) : u);
    if (st === "STAGE_2_MARKUP") {
      link.href = wrapUrl(isStatic ? "./data/stage2.csv" : "/api/export/stage2");
      link.textContent = "Tải CSV Top 15 GĐ 2 (Đẩy giá)";
    } else if (st === "STAGE_3_DISTRIBUTION") {
      link.href = wrapUrl(isStatic ? "./data/stage3.csv" : "/api/export/stage3");
      link.textContent = "Tải CSV Top 15 GĐ 3 (Phân phối)";
    } else if (st === "STAGE_4_MARKDOWN") {
      if (curPhase === "Phase E") {
        link.href = wrapUrl(isStatic ? "./data/stage4_watchlist.csv" : "/api/export/stage4-watchlist");
        link.textContent = "Tải CSV GĐ 4 (Kiệt sức)";
      } else {
        link.href = wrapUrl(isStatic ? "./data/stage4_blacklist.csv" : "/api/export/stage4-blacklist");
        link.textContent = "Tải CSV GĐ 4 (Cảnh báo Đè giá)";
      }
    } else {
      link.href = wrapUrl(isStatic ? "./data/top15.csv" : "/api/export/top15");
      link.textContent = "Tải CSV Top 15 GĐ 1 (Tích lũy)";
    }
  }

  function renderTraderBriefing(ov) {
    const box = document.getElementById("trader-briefing-bar");
    if (!box || !ov) return;
    const ctx = ov.market_context || {};
    const atc = ov.atc_watchlist || {};
    const gate = atc.market_gate || {};
    const radar = ov.market_radar || {};
    const deriv = radar.derivatives_vn30f1m || {};

    const effReg = gate.effective_regime || ctx.vnindex_regime || "SIDEWAYS";
    const maxSlots = gate.max_positions_allowed ?? (effReg === "UPTREND" ? 4 : (effReg === "SIDEWAYS" ? 2 : 0));
    const maxPct = Math.min(100, maxSlots * 25);

    const buyCnt = Number(atc.buy_ready_count ?? (atc.buy_ready || []).length);
    const nearCnt = Number(atc.near_watch_count ?? (atc.near_watch || []).length);
    const sellCnt = Number(atc.sell_alerts_count ?? (atc.sell_alerts || []).length);

    let radarMain = `Mã >MA50: ${ctx.pct_above_ma50 ?? "--"}% · PP: ${ctx.dist_days_20 ?? 0}/20p`;
    let radarSub = `Ngành dẫn đầu: ${(ov.sectors && ov.sectors[0]) ? ov.sectors[0].sector + " (" + fmtSign(ov.sectors[0].avg_ret_20d) + ")" : "--"}`;
    if (radar.available && deriv.close) {
      const bSign = deriv.basis_pts >= 0 ? "+" : "";
      const cName = fmtDerivContractLabel(deriv.contract);
      radarMain = `${cName}: ${deriv.close} (Basis ${bSign}${deriv.basis_pts}đ) · OI ${Number(deriv.open_interest || 0).toLocaleString("en-US")}`;
      radarSub = `McClellan ${fmtSign(radar.mcclellan_osc, 1, "")} · Mid vs VN30 ${fmtSign(radar.vnmid_vs_vn30_20d_pct)} · PS/CS ${deriv.deriv_to_spot_ratio}x`;
    }

    const regimeViTag = effReg === "UPTREND" ? "Thuận xu hướng" : (effReg === "DOWNTREND" ? "Phòng thủ vốn" : "Chọn lọc chặt");
    const allocSubHtml = (effReg === "DOWNTREND" || maxSlots <= 0)
      ? `Khóa mua xu hướng · Tối đa <strong>1 suất Bắt đáy GĐ4 (15% NAV)</strong>`
      : `Trần giải ngân: <strong>${maxPct}% NAV (${maxSlots} vị thế)</strong>${gate.fast_bear_active ? " · Phòng vệ hẹp" : ""}`;
    box.innerHTML = `
      <div class="tb-cell">
        <div class="tb-head"><span>Tỷ trọng Khuyến nghị</span><span class="badge ${regBadgeClass(effReg)}">${regimeViTag}</span></div>
        <div class="tb-main">${regShortVi(effReg)}</div>
        <div class="tb-sub">${allocSubHtml}</div>
      </div>
      <div class="tb-cell">
        <div class="tb-head"><span>Phái sinh &amp; Dòng tiền</span><button class="tb-pill-btn" type="button" data-goto-tab="market">Thị trường</button></div>
        <div class="tb-main mono">${radarMain}</div>
        <div class="tb-sub">${radarSub}</div>
      </div>
      <div class="tb-cell">
        <div class="tb-head"><span>Tín hiệu ATC Hôm nay</span><button class="tb-pill-btn" type="button" data-goto-tab="paper">2 Bot Thực chiến</button></div>
        <div class="tb-main">
          <span class="pos">${buyCnt} MUA</span> ·
          <span class="gold-text">${nearCnt} Theo dõi</span> ·
          <span class="${sellCnt > 0 ? "neg" : ""}">${sellCnt} BÁN</span>
        </div>
        <div class="tb-actions">
          <button class="tb-pill-btn" type="button" data-jump-atc="buy_ready">MUA (${buyCnt})</button>
          <button class="tb-pill-btn" type="button" data-jump-atc="near_watch">Sát điểm nổ (${nearCnt})</button>
          <button class="tb-pill-btn" type="button" data-jump-atc="sell_alerts">Cảnh báo BÁN (${sellCnt})</button>
        </div>
      </div>
    `;

    box.querySelectorAll("[data-goto-tab]").forEach((btn) => {
      btn.addEventListener("click", () => applyTabLayout(btn.dataset.gotoTab));
    });
    box.querySelectorAll("[data-jump-atc]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.atcTab = btn.dataset.jumpAtc;
        state._userToggledAtc = true;
        if (state.atcCollapsed) {
          document.getElementById("btn-toggle-atc-panel")?.click();
        }
        renderSessionAndAtcPanel(state.overview);
        document.getElementById("atc-screener-panel")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
    });

    // Auto-collapse ATC table body when 0 buys and 0 sell alerts so Screener + Chart appear right above the fold
    if (buyCnt === 0 && sellCnt === 0 && !state._userToggledAtc) {
      state.atcTab = "near_watch";
      state.atcCollapsed = true;
      const body = document.getElementById("atc-panel-body");
      const btnT = document.getElementById("btn-toggle-atc-panel");
      if (body) body.style.display = "none";
      if (btnT) btnT.textContent = "Mở rộng";
      renderSessionAndAtcPanel(ov);
    }
  }

  function renderMarketRadarPanel(ov) {
    const panel = document.getElementById("mkt-radar-panel");
    const box = document.getElementById("mkt-radar-box");
    if (!panel || !box || !ov || !ov.market_radar || !ov.market_radar.available) return;
    const r = ov.market_radar;
    const d = r.derivatives_vn30f1m || {};
    const idx = r.cap_and_exchange_indices || {};
    panel.style.display = "";

    const fmtIdxCell = (code, title) => {
      const it = idx[code];
      if (!it) return "";
      const gtgdHtml = Number(it.nm_value_bn || 0) > 0
        ? ` · GTGD ${Number(it.nm_value_bn).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} tỷ`
        : "";
      return `
        <div class="radar-cell">
          <div class="radar-tile-lbl">${title} (${code})</div>
          <div class="radar-tile-val mono">${Number(it.close || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} <span class="${it.ret_1d_pct >= 0 ? "pos" : "neg"}">${fmtSign(it.ret_1d_pct)}</span></div>
          <div class="radar-tile-sub mono">20p: <span class="${it.ret_20d_pct >= 0 ? "pos" : "neg"}">${fmtSign(it.ret_20d_pct)}</span>${gtgdHtml}</div>
        </div>
      `;
    };

    const derivLbl = fmtDerivContractLabel(d.contract);
    const derivRawTip = d.contract && d.contract !== derivLbl ? ` title="Mã hợp đồng KRX: ${escHtml(d.contract)}"` : "";
    box.innerHTML = `
      <div class="radar-matrix">
        <div class="radar-cell">
          <div class="radar-tile-lbl"${derivRawTip}>Phái sinh (${escHtml(derivLbl)})</div>
          <div class="radar-tile-val mono">${d.close != null ? Number(d.close).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) : "--"} <span class="${(d.basis_pts || 0) >= 0 ? "pos" : "gold-text"}"><abbr class="q-term" tabindex="0" title="Chênh lệch VN30F1M trừ VN30 cơ sở">Basis</abbr> ${fmtSign(d.basis_pts, 1, "đ")}</span></div>
          <div class="radar-tile-sub mono"><abbr class="q-term" tabindex="0" title="Hợp đồng mở qua đêm (Open Interest) và điểm chuẩn hóa Z-score 20 phiên">OI</abbr> ${Number(d.open_interest || 0).toLocaleString("en-US")} (Z=${d.oi_z20}) · <abbr class="q-term" tabindex="0" title="Tỷ lệ thanh khoản Phái sinh / Cơ sở VN30">PS/CS</abbr> ${d.deriv_to_spot_ratio}x</div>
        </div>
        <div class="radar-cell">
          <div class="radar-tile-lbl">Dao động <abbr class="q-term" tabindex="0" title="Chỉ báo xung lượng độ rộng thị trường dựa trên chênh lệch mã tăng/giảm">McClellan</abbr> (HOSE+HNX)</div>
          <div class="radar-tile-val mono ${r.mcclellan_osc >= 0 ? "pos" : "neg"}">${fmtSign(r.mcclellan_osc, 2, "")}</div>
          <div class="radar-tile-sub"><abbr class="q-term" tabindex="0" title="Trung bình động 10 phiên tỷ lệ mã tăng ròng">EMA10 A/D</abbr>: <strong>${r.broad_ad_ema10_pct}%</strong> · Ngành &gt;MA20: <strong>${r.icb2_pct_above_ma20}%</strong></div>
        </div>
        <div class="radar-cell">
          <div class="radar-tile-lbl">Xoay trục Vốn hóa &amp; Thỏa thuận</div>
          <div class="radar-tile-val mono ${r.vnmid_vs_vn30_20d_pct >= 0 ? "pos" : "gold-text"}">Mid vs VN30: ${fmtSign(r.vnmid_vs_vn30_20d_pct)}</div>
          <div class="radar-tile-sub mono">Small vs VN30: ${fmtSign(r.vnsml_vs_vn30_20d_pct)} · Thỏa thuận: ${r.mkt_put_through_20d_pct}%</div>
        </div>
        ${fmtIdxCell("VNDIAMOND", "Rổ Kín Room")}
        ${fmtIdxCell("VNMID", "MidCap HOSE")}
        ${fmtIdxCell("VNSML", "SmallCap HOSE")}
        ${fmtIdxCell("HNX", "Sàn HNX")}
        ${fmtIdxCell("UPCOM", "Sàn UPCOM")}
      </div>
    `;
  }

  function renderStockFundamentalsCard(detail) {
    const card = document.getElementById("det-fundamentals-card");
    const kv = document.getElementById("fundamentals-kv");
    const qtr = document.getElementById("det-fund-quarter");
    if (!card || !kv) return;
    const f = (detail && detail.fundamentals) || (state.overview && state.overview.stock_fundamentals && state.overview.stock_fundamentals[detail?.code]);
    if (!f) {
      card.style.display = "none";
      return;
    }
    card.style.display = "";
    if (qtr) qtr.textContent = `BCTC: ${f.report_date || "--"}`;

    const row = (k, v, cls = "mono") => `<div class="kv-row"><span class="k">${k}</span><span class="v ${cls}">${v}</span></div>`;
    const capTier = f.market_cap_bn >= 25000 ? "LargeCap" : (f.market_cap_bn >= 5000 ? "MidCap" : "SmallCap");
    kv.innerHTML = [
      row("Vốn hóa thị trường", f.market_cap_bn ? `${Number(f.market_cap_bn).toLocaleString("en-US", { maximumFractionDigits: 1 })} tỷ (${capTier})` : "--"),
      row("Tỷ lệ Free-Float", f.free_float_pct !== null && f.free_float_pct !== undefined ? `${f.free_float_pct}%` : "--"),
      row("Vòng quay Free-Float (20p)", f.ff_turnover_20d_pct !== null && f.ff_turnover_20d_pct !== undefined ? `${f.ff_turnover_20d_pct}% ${f.ff_turnover_20d_pct > 35 ? "(Nóng)" : "(Cung chặt)"}` : "--", `mono ${f.ff_turnover_20d_pct > 35 ? "warn" : "pos"}`),
      row("P/E · P/B", `${f.pe ?? "Âm"}x · ${f.pb ?? "--"}x`),
      row("ROE (4 quý)", f.roae_pct !== null && f.roae_pct !== undefined ? `${f.roae_pct}%` : "--", `mono ${(f.roae_pct || 0) >= 12 ? "pos" : ((f.roae_pct || 0) < 0 ? "neg" : "")}`),
      row("Tăng trưởng LN ròng YoY", f.net_profit_yoy_pct !== null && f.net_profit_yoy_pct !== undefined ? fmtSign(f.net_profit_yoy_pct, 1) : "--", `mono ${(f.net_profit_yoy_pct || 0) >= 0 ? "pos" : "neg"}`),
      row("Nợ vay / Vốn chủ (D/E)", f.debt_to_equity !== null && f.debt_to_equity !== undefined ? `${f.debt_to_equity}x` : "--"),
      row("GD Thỏa thuận (20p)", `${f.put_through_20d_pct ?? 0}%${(f.put_through_20d_pct || 0) > 20 ? " (Cao)" : ""}`, `mono ${(f.put_through_20d_pct || 0) > 20 ? "warn" : ""}`),
      f.loss_trap_warning ? row("Sức khỏe Tài chính", "EPS âm & ROE âm (Chặn mua)", "neg") : row("Sức khỏe Tài chính", "Đạt chuẩn an toàn", "pos"),
    ].join("");
  }

  function initDetailSubtabs() {
    const bar = document.getElementById("detail-subtabs-bar");
    if (!bar) return;
    const panes = Array.from(document.querySelectorAll(".detail-section-pane[data-det-pane]"));
    const applyDetTab = (key) => {
      bar.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c.dataset.detTab === key));
      panes.forEach((p) => {
        p.style.display = p.dataset.detPane === key ? "" : "none";
      });
    };
    bar.querySelectorAll(".chip").forEach((c) => {
      c.addEventListener("click", () => applyDetTab(c.dataset.detTab || "plan"));
    });
    const qsDet = new URLSearchParams(window.location.search).get("det");
    applyDetTab(["plan", "metrics", "phases"].includes(qsDet) ? qsDet : "plan");
  }

  function syncThemeToggleUI() {
    const isLight = document.documentElement.getAttribute("data-theme") === "light";
    const sun = document.getElementById("theme-icon-sun");
    const moon = document.getElementById("theme-icon-moon");
    const lbl = document.getElementById("theme-toggle-label");
    if (sun) sun.style.display = isLight ? "none" : "";
    if (moon) moon.style.display = isLight ? "" : "none";
    if (lbl) lbl.textContent = isLight ? "Tối" : "Sáng";
  }

  function initThemeToggle() {
    syncThemeToggleUI();
    document.getElementById("btn-theme-toggle")?.addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
      const next = cur === "light" ? "dark" : "light";
      document.documentElement.setAttribute("data-theme", next);
      try {
        localStorage.setItem("wq_theme", next);
      } catch (_) {}
      syncThemeToggleUI();
      if (typeof window.applyThemeToAllCharts === "function") {
        window.applyThemeToAllCharts();
      }
    });
  }

  function promoteAiPlanAboveFolds() {
    const kpiGrid = document.getElementById("paper-kpi-grid");
    const aiPanel = document.getElementById("paper-ai-panel");
    if (kpiGrid && aiPanel && kpiGrid.parentNode === aiPanel.parentNode) {
      kpiGrid.insertAdjacentElement("afterend", aiPanel);
    }
  }

  function initBacktestSubtabs() {
    const bar = document.getElementById("bt-subtabs-bar");
    const grid = document.getElementById("bt-tables-grid");
    if (!bar || !grid) return;
    const panels = Array.from(grid.querySelectorAll(":scope > .panel"));
    if (panels.length < 9) return;
    const groups = { core: [0, 1, 2, 3], sens: [4], stages: [5, 6, 7, 8] };
    const applyGroup = (gKey) => {
      bar.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c.dataset.btGroup === gKey));
      const keep = new Set(groups[gKey] || groups.core);
      panels.forEach((p, idx) => {
        p.style.display = keep.has(idx) ? "" : "none";
      });
    };
    bar.querySelectorAll(".chip").forEach((ch) => {
      ch.addEventListener("click", () => applyGroup(ch.dataset.btGroup));
    });
    applyGroup("core");
  }

  function attachExtraChartResizeObservers() {
    const vniEl = document.getElementById("vni-chart");
    if (vniEl && typeof ResizeObserver !== "undefined") {
      new ResizeObserver(() => {
        if (state.charts.vni && vniEl.clientWidth > 0) {
          state.charts.vni.applyOptions({ width: vniEl.clientWidth, height: vniEl.clientHeight });
        }
      }).observe(vniEl);
    }
    const btEl = document.getElementById("bt-equity-chart");
    if (btEl && typeof ResizeObserver !== "undefined") {
      new ResizeObserver(() => {
        if (state.charts.bt && btEl.clientWidth > 0) {
          state.charts.bt.applyOptions({ width: btEl.clientWidth, height: btEl.clientHeight });
        }
      }).observe(btEl);
    }
  }

  function initKeyboardAccelerators() {
    document.addEventListener("keydown", (ev) => {
      const tag = (ev.target && ev.target.tagName) ? ev.target.tagName.toUpperCase() : "";
      const isTyping = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || ev.target?.isContentEditable;
      if (ev.key === "/" && !isTyping && !ev.ctrlKey && !ev.metaKey) {
        ev.preventDefault();
        const searchInp = document.getElementById("global-ticker-search");
        if (searchInp) {
          searchInp.focus();
          searchInp.select();
        }
      } else if (ev.key === "Escape") {
        const confirmModal = document.getElementById("confirm-modal-backdrop");
        if (confirmModal && confirmModal.style.display !== "none") {
          document.getElementById("btn-confirm-cancel")?.click();
          return;
        }
        const modal = document.getElementById("guide-modal-backdrop");
        if (modal && modal.style.display !== "none") {
          closeGuideModal();
          return;
        }
        const opsMenu = document.getElementById("ops-menu");
        if (opsMenu && opsMenu.classList.contains("open")) {
          opsMenu.classList.remove("open");
          document.getElementById("btn-ops-toggle")?.setAttribute("aria-expanded", "false");
          return;
        }
        if (state.expandedChart) {
          applyTabLayout("screener");
        }
      }
    });
  }

  function runStaticModePersonalW1c() {
    if (!window.WQ_STATIC_MODE || !state.overview) return;
    const ov = state.overview;
    const cashKey = "wq_personal_static_cash_vnd";
    let cashVnd = Number(localStorage.getItem(cashKey) || "100000000");
    if (Number.isNaN(cashVnd) || cashVnd < 0) cashVnd = 100000000;

    let rows = [];
    try {
      rows = JSON.parse(localStorage.getItem(w1cStorageKey()) || "[]") || [];
    } catch (_) {
      rows = [];
    }
    if (typeof w1cReadRows === "function" && document.querySelectorAll("#w1c-input-tbody tr").length > 0) {
      rows = w1cReadRows().filter((r) => r.code && r.shares > 0 && r.buy_price > 0);
    }

    const byCode = new Map((ov.all_stocks || []).map((r) => [r.code, r]));
    let mktVal = 0;
    let totalNetPnl = 0;
    const posResults = rows.map((r) => {
      const sym = String(r.code || "").toUpperCase();
      const sh = Number(r.shares || 0);
      const buyPx = Number(r.buy_price || 0);
      const info = byCode.get(sym);
      const curPx = info ? Number(info.raw_close || buyPx) : buyPx;
      const mv = sh * curPx * 1000;
      const cv = sh * buyPx * 1000 * 1.0015;
      mktVal += mv;
      const pnlVnd = mv * 0.9975 - cv;
      totalNetPnl += pnlVnd;
      const pnlPct = cv > 0 ? (pnlVnd / cv) * 100 : 0;
      const stNum = info ? Number(info.cycle_stage || 1) : 1;
      const slPx = Number((buyPx * 0.925).toFixed(2));
      const tpPx = Number((buyPx * 1.10).toFixed(2));
      let act = "GIỮ";
      let actCls = "badge-pass";
      let note = `SL ${slPx} · TP50 ${tpPx} · GĐ ${stNum}`;
      if (curPx <= slPx) {
        act = "CẮT LỖ ATC";
        actCls = "badge-fail";
        note = `Giá ${curPx.toFixed(2)} <= SL ${slPx}`;
      } else if (curPx >= tpPx && !r.partial_tp_taken) {
        act = "CHỐT 50% ATC";
        actCls = "badge-info";
        note = `Đạt mục tiêu +10% (${tpPx})`;
      } else if (stNum >= 3 && Number(info?.cycle_score || 0) >= 70) {
        act = "HẠ TỶ TRỌNG";
        actCls = "badge-warn";
        note = `Rủi ro GĐ ${stNum} cao (${info?.cycle_score}đ)`;
      }
      return { sym, sh, buyPx, curPx, pnlVnd, pnlPct, act, actCls, note };
    });

    const navVnd = cashVnd + mktVal;
    const sumGrid = document.getElementById("w1c-summary-grid");
    if (sumGrid) {
      sumGrid.innerHTML = `
        <div class="kpi-card"><div class="kpi-label">Tổng Tài sản (NAV)</div><div class="kpi-value mono">${(navVnd / 1e6).toFixed(1)} tr</div><div class="kpi-sub">Lưu trên trình duyệt</div></div>
        <div class="kpi-card"><div class="kpi-label">Tiền mặt Khả dụng</div><div class="kpi-value mono accent-text">${(cashVnd / 1e6).toFixed(1)} tr</div><div class="kpi-sub">${((cashVnd / Math.max(navVnd, 1)) * 100).toFixed(1)}% NAV</div></div>
        <div class="kpi-card"><div class="kpi-label">Giá trị Cổ phiếu</div><div class="kpi-value mono">${(mktVal / 1e6).toFixed(1)} tr</div><div class="kpi-sub">${posResults.length} mã nắm giữ</div></div>
        <div class="kpi-card"><div class="kpi-label">Lãi / Lỗ Ròng</div><div class="kpi-value mono ${totalNetPnl >= 0 ? "pos" : "neg"}">${(totalNetPnl / 1e6).toFixed(2)} tr</div><div class="kpi-sub">Đã trừ phí &amp; thuế 0.40%</div></div>
      `;
    }

    const resCnt = document.getElementById("w1c-result-count");
    if (resCnt) resCnt.textContent = String(posResults.length);
    const resTbl = document.getElementById("w1c-result-table");
    if (resTbl) {
      resTbl.innerHTML = posResults.length
        ? `<thead><tr><th>Mã</th><th>SL</th><th>Giá vốn</th><th>Hiện tại</th><th>Lãi/Lỗ</th><th>Khuyến nghị</th><th>Chi tiết</th></tr></thead>
           <tbody>${posResults.map((p) => `
             <tr>
               <td class="mono"><strong>${escHtml(p.sym)}</strong></td>
               <td class="mono">${p.sh.toLocaleString("vi-VN")}</td>
               <td class="mono">${fmtNum(p.buyPx, 2)}</td>
               <td class="mono">${fmtNum(p.curPx, 2)}</td>
               <td class="mono ${p.pnlPct >= 0 ? "pos" : "neg"}">${fmtSign(p.pnlPct, 2)}</td>
               <td><span class="badge ${p.actCls}">${escHtml(p.act)}</span></td>
               <td class="cell-note">${escHtml(p.note)}</td>
             </tr>`).join("")}</tbody>`
        : `<tbody><tr><td class="cell-note" style="padding:16px;text-align:center;">Nhập mã cổ phiếu bên trái và bấm "Lưu &amp; Tính lại".</td></tr></tbody>`;
    }

    const buyCands = (ov.atc_watchlist?.buy_ready || ov.top15 || []).slice(0, 8);
    const buyCntEl = document.getElementById("w1c-buy-count");
    if (buyCntEl) buyCntEl.textContent = String(buyCands.length);
    const buyTbl = document.getElementById("w1c-buy-table");
    if (buyTbl) {
      buyTbl.innerHTML = buyCands.length
        ? `<thead><tr><th>Mã</th><th>Ngành</th><th>Giá</th><th>Điểm</th><th>KL Dự kiến (25% NAV)</th><th>SL / Mục tiêu</th></tr></thead>
           <tbody>${buyCands.map((b) => {
             const px = Number(b.raw_close || 20);
             const budget = Math.min(navVnd * 0.25, cashVnd * 0.998);
             const sh = Math.max(0, Math.floor(budget / Math.max(px * 1000, 1) / 100) * 100);
             const sl = Number(b.stop_loss) > 0 ? fmtNum(b.stop_loss, 2) : (px * 0.925).toFixed(2);
             const tp = Number(b.target) > 0 ? fmtNum(b.target, 2) : (b.entry_kind === "leader" || b.target === 0 ? "MA50/Trail" : (px * 1.10).toFixed(2));
             return `<tr>
               <td class="mono"><strong class="pos">${escHtml(b.code)}</strong></td>
               <td>${escHtml(b.sector || "")}</td>
               <td class="mono">${fmtNum(px, 2)}</td>
               <td class="mono"><span class="score-pill score-high">${fmtNum(b.score ?? b.score_total, 1)}</span></td>
               <td class="mono">${sh.toLocaleString("vi-VN")} cp (~${((sh * px * 1000) / 1e6).toFixed(1)} tr)</td>
               <td class="mono"><span class="neg">${escHtml(sl)}</span> / <span class="pos">${escHtml(tp)}</span></td>
             </tr>`;
           }).join("")}</tbody>`
        : `<tbody><tr><td class="cell-note" style="padding:16px;text-align:center;">Chưa có ứng viên MUA mới phiên hôm nay.</td></tr></tbody>`;
    }

    if (typeof window.ecRenderPersonalDeck === "function") {
      const effReg = ov.atc_watchlist?.market_gate?.effective_regime || ov.market_context?.vnindex_regime || "SIDEWAYS";
      const maxPos = ov.atc_watchlist?.market_gate?.max_positions_allowed ?? (effReg === "UPTREND" ? 4 : (effReg === "SIDEWAYS" ? 2 : 0));
      const usedSlots = navVnd > 0 ? Math.min(maxPos, (mktVal / navVnd) / 0.25) : 0;
      window.ecRenderPersonalDeck({
        account: { nav_vnd: navVnd, cash_vnd: cashVnd },
        market_gate: { max_pos_allowed: maxPos, used_slots: usedSlots, slots_free_after_sell: Math.max(0, maxPos - usedSlots) },
        adtv_policy: { effective_pct: navVnd >= 10e9 ? 22 : (navVnd <= 2.5e9 ? 10 : 10 + ((navVnd - 2.5e9) / 7.5e9) * 12) },
        positions_advice: posResults.map((p) => ({ market_value_vnd: p.sh * p.curPx * 1000, position_type: "wyckoff" })),
      });
    }
  }

  function wireImpeccableEnhancements() {
    initThemeToggle();
    initDetailSubtabs();
    promoteAiPlanAboveFolds();
    initBacktestSubtabs();
    attachExtraChartResizeObservers();
    initKeyboardAccelerators();

    const opsBtn = document.getElementById("btn-ops-toggle");
    const opsMenu = document.getElementById("ops-menu");
    if (opsBtn && opsMenu) {
      opsBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const isOpen = opsMenu.classList.toggle("open");
        opsBtn.setAttribute("aria-expanded", String(isOpen));
      });
      document.addEventListener("click", (ev) => {
        if (!ev.target.closest("#ops-dropdown")) {
          opsMenu.classList.remove("open");
          opsBtn.setAttribute("aria-expanded", "false");
        }
      });
    }

    document.getElementById("filter-phase")?.addEventListener("change", updateDynamicStageCsvLink);

    const eodBtn = document.getElementById("btn-scan-eod");
    if (eodBtn) {
      eodBtn.addEventListener(
        "click",
        (ev) => {
          const ictDate = new Date(Date.now() + 7 * 3600 * 1000);
          const ictDay = ictDate.getUTCDay();
          const ictHour = ictDate.getUTCHours();
          const ictMin = ictDate.getUTCMinutes();
          const isTradingWindowBeforeEod =
            ictDay >= 1 && ictDay <= 5 && ((ictHour >= 9 && ictHour < 15) || (ictHour === 15 && ictMin < 5));
          if (isTradingWindowBeforeEod) {
            const ok = confirm(
              `Hiện đang trong giờ giao dịch (${String(ictHour).padStart(2, "0")}:${String(ictMin).padStart(2, "0")} ICT). Chốt EOD trước 15:05 có thể ghi giá tạm vào sổ. Bạn vẫn muốn tiếp tục?`
            );
            if (!ok) {
              ev.stopImmediatePropagation();
              ev.preventDefault();
            }
          }
        },
        true
      );
    }

    const modal = document.getElementById("guide-modal-backdrop");
    let guideReturnFocus = null;
    const openGuideModal = () => {
      if (!modal) return;
      guideReturnFocus = document.activeElement;
      modal.style.display = "flex";
      setTimeout(() => document.getElementById("btn-close-guide")?.focus(), 15);
    };
    const closeGuideModal = () => {
      if (!modal) return;
      modal.style.display = "none";
      if (guideReturnFocus && typeof guideReturnFocus.focus === "function") {
        try { guideReturnFocus.focus(); } catch (_) {}
        guideReturnFocus = null;
      }
    };
    window.closeGuideModal = closeGuideModal;
    document.getElementById("btn-open-guide")?.addEventListener("click", openGuideModal);
    document.getElementById("btn-close-guide")?.addEventListener("click", closeGuideModal);
    modal?.addEventListener("click", (ev) => {
      if (ev.target === modal) closeGuideModal();
    });
    modal?.addEventListener("keydown", (ev) => {
      if (ev.key === "Tab") {
        const focusables = Array.from(modal.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')).filter((el) => el.offsetParent !== null);
        if (!focusables.length) return;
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
    });

    document.getElementById("btn-add-to-personal")?.addEventListener("click", async () => {
      if (!state.currentDetail) return;
      const sym = String(state.currentDetail.code || "").trim().toUpperCase();
      const px = Number(state.currentDetail.summary?.raw_close || 0);
      applyTabLayout("w1c-advise");
      if (!window.WQ_STATIC_MODE && typeof loadW1cAdvisor === "function" && (!w1cState.data || w1cState.loadingPromise)) {
        try {
          await loadW1cAdvisor();
        } catch (_) {}
      }
      const tbody = document.getElementById("w1c-input-tbody");
      if (tbody) {
        tbody.querySelectorAll("tr").forEach((tr) => {
          const c = (tr.querySelector(".w1c-code")?.value || "").trim();
          const s = (tr.querySelector(".w1c-shares")?.value || "").trim();
          if (!c && !s) tr.remove();
        });
        const existingTr = Array.from(tbody.querySelectorAll("tr")).find(
          (tr) => (tr.querySelector(".w1c-code")?.value || "").trim().toUpperCase() === sym
        );
        if (existingTr) {
          existingTr.querySelector(".w1c-shares")?.focus();
          showToast(`Mã ${sym} đã có trong Danh mục Cá nhân.`);
          return;
        }
      }
      if (typeof w1cAddRow === "function") {
        w1cAddRow({ code: sym, shares: 100, buy_price: px, entry_date: state.overview?.market_context?.date || "" }, true);
        if (typeof w1cPersistLocal === "function") w1cPersistLocal();
        if (window.WQ_STATIC_MODE) runStaticModePersonalW1c();
        showToast(`Đã thêm ${sym} (giá ${px}) vào Danh mục Cá nhân.`);
      }
    });

    document.getElementById("btn-toggle-atc-panel")?.addEventListener("click", () => {
      state._userToggledAtc = true;
    });

    if (window.WQ_STATIC_MODE) {
      ["btn-w1c-save", "btn-w1c-advise"].forEach((id) => {
        document.getElementById(id)?.addEventListener("click", (ev) => {
          ev.stopImmediatePropagation();
          if (typeof w1cPersistLocal === "function") w1cPersistLocal();
          if (typeof w1cSetDirty === "function") w1cSetDirty(false);
          runStaticModePersonalW1c();
          showToast("Đã lưu danh mục trên trình duyệt & cập nhật khuyến nghị.");
        }, true);
      });
      document.getElementById("btn-w1c-clear")?.addEventListener("click", () => setTimeout(() => runStaticModePersonalW1c(), 0));
      document.getElementById("btn-w1c-paste")?.addEventListener("click", () => setTimeout(() => runStaticModePersonalW1c(), 0));
      document.getElementById("w1c-input-tbody")?.addEventListener("click", (ev) => {
        if (ev.target.closest(".w1c-del-row")) setTimeout(() => runStaticModePersonalW1c(), 0);
      });
      ["btn-w1c-deposit", "btn-w1c-withdraw", "btn-w1c-set-cash"].forEach((id) => {
        document.getElementById(id)?.addEventListener("click", async (ev) => {
          ev.stopImmediatePropagation();
          const tr = parseFloat(document.getElementById("w1c-cf-amount-tr")?.value || "0") || 0;
          if (tr <= 0 && id !== "btn-w1c-set-cash") {
            showToast("Vui lòng nhập số tiền hợp lệ (> 0 triệu VND).", { type: "error" });
            return;
          }
          const cashKey = "wq_personal_static_cash_vnd";
          let cur = Number(localStorage.getItem(cashKey) || "100000000");
          const amountVnd = Math.max(0, Math.round(tr * 1e6));
          if (typeof askConfirmModal === "function" && (id === "btn-w1c-set-cash" || id === "btn-w1c-withdraw")) {
            const curFmt = cur.toLocaleString("en-US");
            const amtFmt = amountVnd.toLocaleString("en-US");
            const ok = await askConfirmModal({
              title: id === "btn-w1c-set-cash" ? "Xác nhận ghi đè số dư tiền mặt" : "Xác nhận rút tiền mặt",
              html: id === "btn-w1c-set-cash"
                ? `Thao tác này sẽ ghi đè số dư tiền mặt hiện tại (<strong>${curFmt} đ</strong>) thành <strong>${amtFmt} đ</strong>.`
                : `Rút <strong>${amtFmt} đ</strong> khỏi số dư tiền mặt hiện tại (<strong>${curFmt} đ</strong>)?`,
              confirmText: id === "btn-w1c-set-cash" ? "Đặt lại số dư" : "Xác nhận rút",
              danger: id === "btn-w1c-set-cash",
            });
            if (!ok) return;
          }
          if (id === "btn-w1c-deposit") cur += amountVnd;
          else if (id === "btn-w1c-withdraw") cur = Math.max(0, cur - amountVnd);
          else cur = amountVnd;
          localStorage.setItem(cashKey, String(cur));
          runStaticModePersonalW1c();
          showToast(`Số dư tiền mặt trình duyệt: ${(cur / 1e6).toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} triệu đ`);
        }, true);
      });
    }

    const origRenderOverview = window.renderOverview;
    if (typeof origRenderOverview === "function") {
      window.renderOverview = function (ov) {
        origRenderOverview(ov);
        renderTraderBriefing(ov);
        updateDynamicStageCsvLink();
        if (!state._urlTabApplied) {
          state._urlTabApplied = true;
          try {
            const qTab = new URLSearchParams(window.location.search).get("tab");
            if (qTab && typeof applyTabLayout === "function") applyTabLayout(qTab);
          } catch (_) {}
        }
      };
    }

    const origSetActiveStage = window.setActiveStage;
    if (typeof origSetActiveStage === "function") {
      window.setActiveStage = function (stageKey, opts) {
        origSetActiveStage(stageKey, opts);
        updateDynamicStageCsvLink();
      };
    }

    const origRenderDetail = window.renderStockChartAndDetails;
    if (typeof origRenderDetail === "function") {
      window.renderStockChartAndDetails = function (detail) {
        origRenderDetail(detail);
        renderStockFundamentalsCard(detail);
      };
    }

    const origRenderMarket = window.renderMarketTab;
    if (typeof origRenderMarket === "function") {
      window.renderMarketTab = function () {
        origRenderMarket();
        renderMarketRadarPanel(state.overview);
      };
    }

    const origLoadW1c = window.loadW1cAdvisor;
    if (typeof origLoadW1c === "function") {
      window.loadW1cAdvisor = async function () {
        await origLoadW1c();
        if (window.WQ_STATIC_MODE) runStaticModePersonalW1c();
      };
    }

    if (state.overview) {
      renderTraderBriefing(state.overview);
      updateDynamicStageCsvLink();
      if (state.currentDetail) renderStockFundamentalsCard(state.currentDetail);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wireImpeccableEnhancements);
  } else {
    wireImpeccableEnhancements();
  }
})();
