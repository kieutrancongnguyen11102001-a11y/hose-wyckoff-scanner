/* ==========================================================================
   STAGING V3 UI/UX CONTROLLER UPGRADE
   - Friendly Trader Quick-Briefing Strip (plain-Vietnamese actionable summary)
   - Topbar Operations Dropdown + Pre-15:05 EOD Safety Guard + Dynamic Stage CSV
   - Beginner/Pro Wyckoff & Derivatives Glossary Modal
   - Derivatives VN30F1M + Cap-Rotation (VN30/VNMID/VNSML/HNX) Radar on Tab 2
   - Stock Fundamental & Free-Float Profile Card + 1-Click Add to Personal Desk
   - Tab 3 Backtest 3-Group Sub-Tab Switcher + ResizeObservers on VNI & BT charts
   - Tab 4 Dual Bots: Promote Today's AI ATC Plan to top + Executable Status column
   - Tab 5 Personal W1c Desk: Full Client-Side Static Mode (GitHub Pages) Engine!
   ========================================================================== */

(function () {
  "use strict";

  function regLabelVi(reg) {
    if (reg === "UPTREND") return "Xu hướng Tăng (Mở giải ngân tối đa 5 mã)";
    if (reg === "DOWNTREND") return "Phòng thủ Giảm (Khóa mua thuận xu hướng • Ưu tiên giữ tiền)";
    return "Đi ngang Chọn lọc (Tối đa 2 mã • Chỉ giải ngân khi VNI > MA20)";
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
      link.textContent = "⬇ Tải CSV Top 15 GĐ 2 (Đẩy giá)";
    } else if (st === "STAGE_3_DISTRIBUTION") {
      link.href = wrapUrl(isStatic ? "./data/stage3.csv" : "/api/export/stage3");
      link.textContent = "⬇ Tải CSV Top 15 GĐ 3 (Phân phối)";
    } else if (st === "STAGE_4_MARKDOWN") {
      if (curPhase === "Phase E") {
        link.href = wrapUrl(isStatic ? "./data/stage4_watchlist.csv" : "/api/export/stage4-watchlist");
        link.textContent = "⬇ Tải CSV GĐ 4 (Watchlist Kiệt sức)";
      } else {
        link.href = wrapUrl(isStatic ? "./data/stage4_blacklist.csv" : "/api/export/stage4-blacklist");
        link.textContent = "⬇ Tải CSV GĐ 4 (Cảnh báo Đè giá)";
      }
    } else {
      link.href = wrapUrl(isStatic ? "./data/top15.csv" : "/api/export/top15");
      link.textContent = "⬇ Tải CSV Top 15 GĐ 1 (Tích lũy)";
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
    const accentReg = effReg === "UPTREND" ? "tb-card-accent-green" : (effReg === "DOWNTREND" ? "tb-card-accent-rose" : "tb-card-accent-amber");
    const maxSlots = gate.max_positions_allowed ?? (effReg === "UPTREND" ? 5 : (effReg === "SIDEWAYS" ? 2 : 0));
    const maxPct = Math.min(100, maxSlots * 25);

    const buyCnt = Number(atc.buy_ready_count ?? (atc.buy_ready || []).length);
    const nearCnt = Number(atc.near_watch_count ?? (atc.near_watch || []).length);
    const sellCnt = Number(atc.sell_alerts_count ?? (atc.sell_alerts || []).length);

    let radarMain = `Độ rộng >MA50: ${ctx.pct_above_ma50 ?? "--"}% • Phân phối TT: ${ctx.dist_days_20 ?? 0}/20p`;
    let radarSub = `Ngành dẫn sóng: ${(ov.sectors && ov.sectors[0]) ? ov.sectors[0].sector + " (" + fmtSign(ov.sectors[0].avg_ret_20d) + ")" : "--"}`;
    if (radar.available && deriv.close) {
      const bSign = deriv.basis_pts >= 0 ? "+" : "";
      radarMain = `Phái sinh ${deriv.contract}: ${deriv.close} (${bSign}${deriv.basis_pts}đ Basis) • OI ${Number(deriv.open_interest || 0).toLocaleString("vi-VN")}`;
      radarSub = `McClellan: ${fmtSign(radar.mcclellan_osc, 1, "")} • VNMID vs VN30 (20p): ${fmtSign(radar.vnmid_vs_vn30_20d_pct)} • Phái sinh/Cơ sở: ${deriv.deriv_to_spot_ratio}x`;
    }

    box.innerHTML = `
      <div class="tb-card ${accentReg}">
        <div class="tb-head"><span>1. Khuyến nghị Tỷ trọng Thị trường</span><span class="mono">${ctx.date || ""}</span></div>
        <div class="tb-main">${regLabelVi(effReg)}</div>
        <div class="tb-sub">Tỷ trọng cổ phiếu tối đa khuyến nghị hôm nay: <strong>${maxPct}% vốn (${maxSlots} mã)</strong> • ${gate.gate_summary_vi || ""}</div>
      </div>
      <div class="tb-card tb-card-accent-cyan">
        <div class="tb-head"><span>2. Radar Phái sinh &amp; Dòng tiền Vốn hóa</span><button class="tb-pill-btn" type="button" data-goto-tab="market">Chi tiết TT →</button></div>
        <div class="tb-main">${radarMain}</div>
        <div class="tb-sub">${radarSub}</div>
      </div>
      <div class="tb-card ${sellCnt > 0 ? "tb-card-accent-rose" : (buyCnt > 0 ? "tb-card-accent-green" : "tb-card-accent-amber")}">
        <div class="tb-head"><span>3. Tín hiệu Hành động Phiên Hôm nay</span><button class="tb-pill-btn" type="button" data-goto-tab="paper">Xem 2 Bot →</button></div>
        <div class="tb-main">
          <span class="pos">${buyCnt} mã đạt chuẩn MUA</span> •
          <span class="warn">${nearCnt} mã sắp nổ</span> •
          <span class="${sellCnt > 0 ? "neg" : ""}">${sellCnt} cảnh báo BÁN</span>
        </div>
        <div class="tb-actions">
          <button class="tb-pill-btn" type="button" data-jump-atc="buy_ready">Xem mã MUA (${buyCnt})</button>
          <button class="tb-pill-btn" type="button" data-jump-atc="near_watch">Theo dõi sát (${nearCnt})</button>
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
        const body = document.getElementById("atc-panel-body");
        if (body && body.style.display === "none") {
          document.getElementById("btn-toggle-atc-panel")?.click();
        }
        renderSessionAndAtcPanel(state.overview);
        document.getElementById("atc-screener-panel")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
    });

    // Auto-collapse big ATC table if 0 actionable buys AND 0 sell alerts so Screener + Chart sit right above the fold
    if (buyCnt === 0 && sellCnt === 0 && !state._userToggledAtc) {
      state.atcTab = "near_watch";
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

    const fmtIdxTile = (code, title) => {
      const it = idx[code];
      if (!it) return "";
      return `
        <div class="radar-tile">
          <div class="radar-tile-lbl">${title} (${code})</div>
          <div class="radar-tile-val mono">${fmtNum(it.close, 2)} <span class="${it.ret_1d_pct >= 0 ? "pos" : "neg"}" style="font-size:12px;">${fmtSign(it.ret_1d_pct)}</span></div>
          <div class="radar-tile-sub mono">20p: <span class="${it.ret_20d_pct >= 0 ? "pos" : "neg"}">${fmtSign(it.ret_20d_pct)}</span> • GTGD ${it.nm_value_bn} tỷ</div>
        </div>
      `;
    };

    box.innerHTML = `
      <div class="radar-grid">
        <div class="radar-tile" style="border-color:rgba(6,182,212,0.45);">
          <div class="radar-tile-lbl">HĐTL Phái sinh (${d.contract || "VN30F1M"})</div>
          <div class="radar-tile-val mono">${d.close ?? "--"} <span class="${(d.basis_pts || 0) >= 0 ? "pos" : "warn"}" style="font-size:12px;">Basis ${fmtSign(d.basis_pts, 1, "đ")}</span></div>
          <div class="radar-tile-sub mono">OI: ${Number(d.open_interest || 0).toLocaleString("vi-VN")} (Z=${d.oi_z20}) • PS/CS: ${d.deriv_to_spot_ratio}x</div>
        </div>
        <div class="radar-tile">
          <div class="radar-tile-lbl">Dao động Độ rộng McClellan (HOSE+HNX)</div>
          <div class="radar-tile-val mono ${r.mcclellan_osc >= 0 ? "pos" : "neg"}">${fmtSign(r.mcclellan_osc, 2, "")}</div>
          <div class="radar-tile-sub">EMA10 Tăng/Giảm: <strong>${r.broad_ad_ema10_pct}%</strong> • Ngành ICB2 &gt;MA20: <strong>${r.icb2_pct_above_ma20}%</strong></div>
        </div>
        <div class="radar-tile">
          <div class="radar-tile-lbl">Xoay trục Vốn hóa &amp; Thỏa thuận Tổ chức</div>
          <div class="radar-tile-val mono ${r.vnmid_vs_vn30_20d_pct >= 0 ? "pos" : "warn"}">Mid vs VN30: ${fmtSign(r.vnmid_vs_vn30_20d_pct)}</div>
          <div class="radar-tile-sub mono">Small vs VN30: ${fmtSign(r.vnsml_vs_vn30_20d_pct)} • Thỏa thuận 20p: ${r.mkt_put_through_20d_pct}%</div>
        </div>
        ${fmtIdxTile("VNDIAMOND", "Rổ Cổ phiếu Kín Room")}
        ${fmtIdxTile("VNMID", "Vốn hóa Vừa HOSE")}
        ${fmtIdxTile("VNSML", "Vốn hóa Nhỏ HOSE")}
        ${fmtIdxTile("HNX", "Sàn HNX")}
        ${fmtIdxTile("UPCOM", "Sàn UPCOM")}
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
    if (qtr) qtr.textContent = `Kỳ BCTC: ${f.report_date || "--"} (+45n chống rò rỉ)`;

    const row = (k, v, cls = "mono") => `<div class="kv-row"><span class="k">${k}</span><span class="v ${cls}">${v}</span></div>`;
    const capTier = f.market_cap_bn >= 25000 ? "LargeCap" : (f.market_cap_bn >= 5000 ? "MidCap" : "SmallCap");
    kv.innerHTML = [
      row("Vốn hóa thị trường thực", f.market_cap_bn ? `${Number(f.market_cap_bn).toLocaleString("vi-VN")} tỷ (${capTier})` : "--"),
      row("Tỷ lệ Free-Float", f.free_float_pct !== null && f.free_float_pct !== undefined ? `${f.free_float_pct}%` : "--"),
      row("Vòng quay Free-Float (20p)", f.ff_turnover_20d_pct !== null && f.ff_turnover_20d_pct !== undefined ? `${f.ff_turnover_20d_pct}% ${f.ff_turnover_20d_pct > 35 ? "⚠ Nóng" : "(Cung chặt)"}` : "--", `mono ${f.ff_turnover_20d_pct > 35 ? "warn" : "pos"}`),
      row("Định giá P/E • P/B", `${f.pe ?? "Âm/KĐ"}x • ${f.pb ?? "--"}x`),
      row("Hiệu quả ROE (4 quý)", f.roae_pct !== null && f.roae_pct !== undefined ? `${f.roae_pct}%` : "--", `mono ${(f.roae_pct || 0) >= 12 ? "pos" : ((f.roae_pct || 0) < 0 ? "neg" : "")}`),
      row("Tăng trưởng LN ròng YoY", f.net_profit_yoy_pct !== null && f.net_profit_yoy_pct !== undefined ? fmtSign(f.net_profit_yoy_pct, 1) : "--", `mono ${(f.net_profit_yoy_pct || 0) >= 0 ? "pos" : "neg"}`),
      row("Nợ vay / Vốn chủ (D/E)", f.debt_to_equity !== null && f.debt_to_equity !== undefined ? `${f.debt_to_equity}x` : "--"),
      row("Tỷ lệ GD Thỏa thuận (20p)", `${f.put_through_20d_pct ?? 0}% ${(f.put_through_20d_pct || 0) > 20 ? "⚠ Xả thỏa thuận" : ""}`, `mono ${(f.put_through_20d_pct || 0) > 20 ? "warn" : ""}`),
      f.loss_trap_warning ? row("Cảnh báo Bẫy Cơ bản", "EPS âm & ROE âm — Bot V3 chặn mua", "neg") : row("Sức khỏe Cơ bản", "Đạt chuẩn an toàn tài chính", "pos"),
    ].join("");
  }

  // Promote `#paper-ai-panel` (Today's ATC AI Trading Plan) right below `#paper-kpi-grid` on Tab 4!
  function promoteAiPlanAboveFolds() {
    const kpiGrid = document.getElementById("paper-kpi-grid");
    const aiPanel = document.getElementById("paper-ai-panel");
    if (kpiGrid && aiPanel && kpiGrid.parentNode === aiPanel.parentNode) {
      kpiGrid.insertAdjacentElement("afterend", aiPanel);
      aiPanel.style.marginTop = "0";
      aiPanel.style.marginBottom = "14px";
    }
  }

  // Group Tab 3 (Backtest) 9 tables into 3 clean sub-tabs
  function initBacktestSubtabs() {
    const bar = document.getElementById("bt-subtabs-bar");
    const grid = document.getElementById("bt-tables-grid");
    if (!bar || !grid) return;
    const panels = Array.from(grid.querySelectorAll(":scope > .panel"));
    if (panels.length < 9) return;
    const groups = {
      core: [0, 1, 2, 3],
      sens: [4],
      stages: [5, 6, 7, 8],
    };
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

  // Add ResizeObservers to Tab 2 (`vni-chart`) and Tab 3 (`bt-equity-chart`)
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

  // Full Client-Side Static Mode Fallback for Tab 5 (`Danh mục Cá nhân W1c`) on GitHub Pages!
  function runStaticModePersonalW1c() {
    if (!window.WQ_STATIC_MODE || !state.overview) return;
    const ov = state.overview;
    const cashKey = "wq_personal_static_cash_vnd";
    let cashVnd = Number(localStorage.getItem(cashKey) || "100000000"); // Default 100M VND demo cash on first visit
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
    let costVal = 0;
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
      costVal += cv;
      const pnlVnd = mv * 0.9975 - cv;
      totalNetPnl += pnlVnd;
      const pnlPct = cv > 0 ? (pnlVnd / cv) * 100 : 0;
      const stNum = info ? Number(info.cycle_stage || 1) : 1;
      const slPx = Number((buyPx * 0.925).toFixed(2));
      const tpPx = Number((buyPx * 1.10).toFixed(2));
      let act = "GIỮ THEO XU HƯỚNG";
      let actCls = "badge-phase-D";
      let note = `SL: ${slPx} • TP50: ${tpPx} • GĐ ${stNum}`;
      if (curPx <= slPx) {
        act = "CẮT LỖ KỶ LUẬT ATC";
        actCls = "badge-phase-Fail";
        note = `Giá ${curPx.toFixed(2)} <= SL ${slPx}`;
      } else if (curPx >= tpPx && !r.partial_tp_taken) {
        act = "CHỐT LỜI 50% ATC";
        actCls = "badge-phase-E";
        note = `Đạt mục tiêu +10% (${tpPx})`;
      } else if (stNum >= 3 && Number(info?.cycle_score || 0) >= 70) {
        act = "CẢNH BÁO PHÂN PHỐI / ĐÈ GIÁ";
        actCls = "badge-phase-A";
        note = `Rủi ro GĐ ${stNum} cao (${info?.cycle_score}đ) — cân nhắc hạ tỷ trọng`;
      }
      return { sym, sh, buyPx, curPx, pnlVnd, pnlPct, act, actCls, note };
    });

    const navVnd = cashVnd + mktVal;
    const sumGrid = document.getElementById("w1c-summary-grid");
    if (sumGrid) {
      sumGrid.innerHTML = `
        <div class="kpi-card"><div class="kpi-label">Tổng Tài sản (NAV Tạm tính)</div><div class="kpi-value mono">${(navVnd / 1e6).toFixed(1)} tr</div><div class="kpi-sub">Lưu trên trình duyệt của bạn</div></div>
        <div class="kpi-card"><div class="kpi-label">Tiền mặt Khả dụng</div><div class="kpi-value mono" style="color:var(--cyan);">${(cashVnd / 1e6).toFixed(1)} tr</div><div class="kpi-sub">Dùng ô Nạp/Đặt số dư bên dưới để đổi</div></div>
        <div class="kpi-card"><div class="kpi-label">Giá trị Cổ phiếu</div><div class="kpi-value mono">${(mktVal / 1e6).toFixed(1)} tr</div><div class="kpi-sub">${posResults.length} mã đang nắm giữ</div></div>
        <div class="kpi-card"><div class="kpi-label">Lãi / Lỗ Ròng Tạm tính</div><div class="kpi-value mono ${totalNetPnl >= 0 ? "pos" : "neg"}">${(totalNetPnl / 1e6).toFixed(2)} tr</div><div class="kpi-sub">Đã trừ đủ phí mua + bán + thuế 0.40%</div></div>
      `;
    }

    const resCnt = document.getElementById("w1c-result-count");
    if (resCnt) resCnt.textContent = String(posResults.length);
    const resTbl = document.getElementById("w1c-result-table");
    if (resTbl) {
      resTbl.innerHTML = posResults.length
        ? `<thead><tr><th>Mã</th><th>SL</th><th>Giá vốn</th><th>Giá hiện tại</th><th>Lãi/Lỗ</th><th>Khuyến nghị</th><th>Chi tiết</th></tr></thead>
           <tbody>${posResults.map((p) => `
             <tr>
               <td class="mono"><strong>${p.sym}</strong></td>
               <td class="mono">${p.sh.toLocaleString("vi-VN")}</td>
               <td class="mono">${p.buyPx.toFixed(2)}</td>
               <td class="mono">${p.curPx.toFixed(2)}</td>
               <td class="mono ${p.pnlPct >= 0 ? "pos" : "neg"}">${fmtSign(p.pnlPct, 2)}</td>
               <td><span class="badge ${p.actCls}">${p.act}</span></td>
               <td style="font-size:11.5px;">${p.note}</td>
             </tr>`).join("")}</tbody>`
        : `<tbody><tr><td style="padding:14px;color:var(--text-muted);text-align:center;">Nhập mã cổ phiếu bên trái và bấm "Lưu & Chạy ATC" để xem khuyến nghị BÁN / GIỮ ngay trên trình duyệt.</td></tr></tbody>`;
    }

    const buyCands = (ov.atc_watchlist?.buy_ready || ov.top15 || []).slice(0, 8);
    const buyCntEl = document.getElementById("w1c-buy-count");
    if (buyCntEl) buyCntEl.textContent = String(buyCands.length);
    const buyTbl = document.getElementById("w1c-buy-table");
    if (buyTbl) {
      buyTbl.innerHTML = buyCands.length
        ? `<thead><tr><th>Mã</th><th>Ngành</th><th>Giá</th><th>Điểm</th><th>KL Dự kiến (25% NAV)</th><th>Cắt lỗ / Mục tiêu</th></tr></thead>
           <tbody>${buyCands.map((b) => {
             const px = Number(b.raw_close || 20);
             const budget = Math.min(navVnd * 0.25, cashVnd * 0.998);
             const sh = Math.max(0, Math.floor(budget / Math.max(px * 1000, 1) / 100) * 100);
             const sl = Number(b.stop_loss) > 0 ? fmtNum(b.stop_loss, 2) : (px * 0.925).toFixed(2);
             const tp = Number(b.target) > 0 ? fmtNum(b.target, 2) : (b.entry_kind === "leader" || b.target === 0 ? "MA50/Trail" : (px * 1.10).toFixed(2));
             return `<tr>
               <td class="mono"><strong style="color:var(--emerald);">${b.code}</strong></td>
               <td>${b.sector || ""}</td>
               <td class="mono">${fmtNum(px, 2)}</td>
               <td class="mono"><span class="score-pill score-high">${fmtNum(b.score ?? b.score_total, 1)}</span></td>
               <td class="mono">${sh.toLocaleString("vi-VN")} cp (~${((sh * px * 1000) / 1e6).toFixed(1)} tr)</td>
               <td class="mono"><span class="neg">${sl}</span> / <span class="pos">${tp}</span></td>
             </tr>`;
           }).join("")}</tbody>`
        : `<tbody><tr><td style="padding:14px;color:var(--text-muted);text-align:center;">Chưa có ứng viên MUA mới phiên hôm nay.</td></tr></tbody>`;
    }
  }

  function wireUpgradeV3() {
    promoteAiPlanAboveFolds();
    initBacktestSubtabs();
    attachExtraChartResizeObservers();

    // Operations Dropdown Menu
    const opsBtn = document.getElementById("btn-ops-toggle");
    const opsMenu = document.getElementById("ops-menu");
    if (opsBtn && opsMenu) {
      opsBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        opsMenu.classList.toggle("open");
      });
      document.addEventListener("click", (ev) => {
        if (!ev.target.closest("#ops-dropdown")) opsMenu.classList.remove("open");
      });
    }

    // Refresh dynamic stage CSV link when Phase filter changes (e.g. Stage 4 Phase E Watchlist vs Blacklist)
    document.getElementById("filter-phase")?.addEventListener("change", updateDynamicStageCsvLink);

    // Pre-15:05 ICT EOD Safety Guard (only during active weekday trading hours 09:00–15:04 ICT, never overnight/weekends!)
    const eodBtn = document.getElementById("btn-scan-eod");
    if (eodBtn) {
      eodBtn.addEventListener(
        "click",
        (ev) => {
          const ictDate = new Date(Date.now() + 7 * 3600 * 1000);
          const ictDay = ictDate.getUTCDay(); // 1 = Mon .. 5 = Fri
          const ictHour = ictDate.getUTCHours();
          const ictMin = ictDate.getUTCMinutes();
          const isTradingWindowBeforeEod =
            ictDay >= 1 && ictDay <= 5 && ((ictHour >= 9 && ictHour < 15) || (ictHour === 15 && ictMin < 5));
          if (isTradingWindowBeforeEod) {
            const ok = confirm(
              `Hiện tại đang trong phiên giao dịch trước 15:05 giờ Việt Nam (${String(ictHour).padStart(2, "0")}:${String(ictMin).padStart(2, "0")}). Chốt EOD sớm có thể ghi giá chưa chốt phiên vào sổ lệnh. Bạn vẫn muốn tiếp tục?`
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

    // Beginner/Pro Glossary Modal
    const modal = document.getElementById("guide-modal-backdrop");
    document.getElementById("btn-open-guide")?.addEventListener("click", () => {
      if (modal) modal.style.display = "flex";
    });
    document.getElementById("btn-close-guide")?.addEventListener("click", () => {
      if (modal) modal.style.display = "none";
    });
    modal?.addEventListener("click", (ev) => {
      if (ev.target === modal) modal.style.display = "none";
    });

    // 1-Click Add Current Stock to Personal Desk (Tab 5) — awaits server ledger load first to prevent wiping existing holdings!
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
          showToast(`Mã ${sym} đã có trong bảng Danh mục Cá nhân — bạn có thể chỉnh trực tiếp số lượng & giá vốn!`);
          return;
        }
      }
      if (typeof w1cAddRow === "function") {
        w1cAddRow({ code: sym, shares: 100, buy_price: px, entry_date: state.overview?.market_context?.date || "" }, true);
        if (typeof w1cPersistLocal === "function") w1cPersistLocal();
        if (window.WQ_STATIC_MODE) runStaticModePersonalW1c();
        showToast(`Đã đưa ${sym} (giá ${px}) vào bảng Danh mục Cá nhân — hãy điều chỉnh số lượng & bấm Lưu!`);
      }
    });

    // Track explicit ATC toggle
    document.getElementById("btn-toggle-atc-panel")?.addEventListener("click", () => {
      state._userToggledAtc = true;
    });

    // Static-mode cashflow, paste, clear & save hooks on Tab 5
    if (window.WQ_STATIC_MODE) {
      ["btn-w1c-save", "btn-w1c-advise"].forEach((id) => {
        document.getElementById(id)?.addEventListener("click", (ev) => {
          ev.stopImmediatePropagation();
          if (typeof w1cPersistLocal === "function") w1cPersistLocal();
          if (typeof w1cSetDirty === "function") w1cSetDirty(false);
          runStaticModePersonalW1c();
          showToast("Đã lưu danh mục trên trình duyệt & cập nhật khuyến nghị BÁN/GIỮ/MUA!");
        }, true);
      });
      document.getElementById("btn-w1c-clear")?.addEventListener("click", () => {
        setTimeout(() => runStaticModePersonalW1c(), 0);
      });
      document.getElementById("btn-w1c-paste")?.addEventListener("click", () => {
        setTimeout(() => runStaticModePersonalW1c(), 0);
      });
      document.getElementById("w1c-input-tbody")?.addEventListener("click", (ev) => {
        if (ev.target.closest(".w1c-del-row")) {
          setTimeout(() => runStaticModePersonalW1c(), 0);
        }
      });
      ["btn-w1c-deposit", "btn-w1c-withdraw", "btn-w1c-set-cash"].forEach((id) => {
        document.getElementById(id)?.addEventListener("click", (ev) => {
          ev.stopImmediatePropagation();
          const tr = parseFloat(document.getElementById("w1c-cf-amount-tr")?.value || "0") || 0;
          const cashKey = "wq_personal_static_cash_vnd";
          let cur = Number(localStorage.getItem(cashKey) || "100000000");
          if (id === "btn-w1c-deposit") cur += Math.round(tr * 1e6);
          else if (id === "btn-w1c-withdraw") cur = Math.max(0, cur - Math.round(tr * 1e6));
          else cur = Math.max(0, Math.round(tr * 1e6));
          localStorage.setItem(cashKey, String(cur));
          runStaticModePersonalW1c();
          showToast(`Đã cập nhật số dư tiền mặt trên trình duyệt: ${(cur / 1e6).toFixed(1)} triệu đ`);
        }, true);
      });
    }

    // Wrap renderOverview, renderStockChartAndDetails, setActiveStage, renderMarketTab, and loadW1cAdvisor cleanly
    const origRenderOverview = window.renderOverview;
    if (typeof origRenderOverview === "function") {
      window.renderOverview = function (ov) {
        origRenderOverview(ov);
        renderTraderBriefing(ov);
        updateDynamicStageCsvLink();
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
    document.addEventListener("DOMContentLoaded", wireUpgradeV3);
  } else {
    wireUpgradeV3();
  }
})();
