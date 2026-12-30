/* HOSE Wyckoff Quant Terminal V7 Enhancements:
 * 1. CSRF X-Requested-With header wrapper on mutating local fetch calls
 * 2. Deep-Link Hash Routing (#/stock/CODE, #/tab/market|backtest|paper|w1c-advise)
 * 3. Live Data Freshness Badge & HOSE Session Countdown (ATC 14:30 / Close 15:00 ICT)
 * 4. Starred Watchlist (localStorage) + Keyboard Navigation (j / k / s)
 * 5. Personal Portfolio JSON Backup Export & Import (both Static & Server modes)
 * 6. Interactive Clickable Sector Heatmap in Market Tab
 * 7. Debounced Screener Search & PWA Service Worker Registration
 */
(function () {
  "use strict";

  const WATCHLIST_KEY = "wq_starred_watchlist_v7";
  let _suppressHashSync = false;

  // 1. Attach X-Requested-With header automatically on same-origin mutating API calls
  const _origFetch = window.fetch;
  if (typeof _origFetch === "function") {
    window.fetch = function (input, init) {
      const opts = init ? { ...init } : {};
      const method = String(opts.method || "GET").toUpperCase();
      const urlStr = typeof input === "string" ? input : (input && input.url ? input.url : "");
      if (
        (method === "POST" || method === "PUT" || method === "PATCH" || method === "DELETE") &&
        (urlStr.startsWith("/") || urlStr.startsWith(window.location.origin))
      ) {
        const hdrs = new Headers(opts.headers || {});
        if (!hdrs.has("X-Requested-With")) {
          hdrs.set("X-Requested-With", "WQTerminal");
        }
        opts.headers = hdrs;
      }
      return _origFetch.call(this, input, opts);
    };
  }

  // Watchlist storage helpers
  function loadWatchlistSet() {
    try {
      const arr = JSON.parse(localStorage.getItem(WATCHLIST_KEY) || "[]");
      return new Set(Array.isArray(arr) ? arr.map((x) => String(x).toUpperCase()) : []);
    } catch (_) {
      return new Set();
    }
  }

  function saveWatchlistSet(setObj) {
    try {
      localStorage.setItem(WATCHLIST_KEY, JSON.stringify(Array.from(setObj).sort()));
    } catch (_) {}
  }

  function toggleWatchlistTicker(code) {
    if (!code) return false;
    const sym = String(code).toUpperCase().trim();
    const wl = loadWatchlistSet();
    let added = false;
    if (wl.has(sym)) {
      wl.delete(sym);
    } else {
      wl.add(sym);
      added = true;
    }
    saveWatchlistSet(wl);
    syncStarButtons();
    if (state._watchlistOnly && typeof renderScreenerTable === "function") {
      renderScreenerTable();
    }
    if (typeof showToast === "function") {
      showToast(added ? `★ Đã thêm ${sym} vào danh sách theo dõi` : `Đã gỡ ${sym} khỏi danh sách theo dõi`, 2200);
    }
    return added;
  }

  // 2. Freshness & HOSE Session Countdown Pill
  function updateFreshnessAndCountdown() {
    const ov = window.state && window.state.overview;
    if (!ov) return;
    const strip = document.getElementById("market-strip");
    if (!strip) return;

    let pill = document.getElementById("wq-freshness-pill");
    if (!pill) {
      pill = document.createElement("div");
      pill.id = "wq-freshness-pill";
      pill.className = "metric-pill";
      strip.appendChild(pill);
    }

    const fetchedUtc = ov.audit && ov.audit.fetched_at_utc;
    const latestDate = ov.market_context && ov.market_context.date;
    let ageText = latestDate || "--";
    let isStale = false;

    if (fetchedUtc) {
      const ts = Date.parse(fetchedUtc);
      if (!Number.isNaN(ts)) {
        const diffMin = Math.max(0, Math.round((Date.now() - ts) / 60000));
        if (diffMin < 60) ageText = `${diffMin}p trước`;
        else if (diffMin < 1440) ageText = `${(diffMin / 60).toFixed(1)}h trước`;
        else {
          const days = Math.floor(diffMin / 1440);
          ageText = `${days} ngày trước`;
          if (days >= 4 || (days >= 2 && new Date().getDay() >= 2 && new Date().getDay() <= 5)) {
            isStale = true;
          }
        }
      }
    }

    // Compute Vietnam ICT time (UTC+7) for ATC 14:30 / Close 15:00 countdown
    const nowUtcMs = Date.now();
    const ictDate = new Date(nowUtcMs + 7 * 3600 * 1000);
    const dow = ictDate.getUTCDay();
    const mins = ictDate.getUTCHours() * 60 + ictDate.getUTCMinutes();
    let sessLabel = "";
    if (dow >= 1 && dow <= 5) {
      if (mins >= 540 && mins < 870) {
        const left = 870 - mins;
        const h = Math.floor(left / 60);
        const m = left % 60;
        sessLabel = ` • ATC sau ${h > 0 ? h + "h" : ""}${m}p`;
      } else if (mins >= 870 && mins < 885) {
        sessLabel = ` • Đang phiên ATC (${885 - mins}p)`;
      }
    }

    pill.innerHTML = `<span class="lbl">Độ tươi</span> <span class="mono ${isStale ? "warn" : "pos"}" title="Phiên dữ liệu: ${escHtml(latestDate || "")}">${escHtml(ageText)}${escHtml(sessLabel)}</span>`;
  }

  // 3. Watchlist Star button & Screener Filter chip
  function syncStarButtons() {
    const wl = loadWatchlistSet();
    const cur = window.state && window.state.currentCode;
    const starBtn = document.getElementById("btn-star-current-stock");
    if (starBtn && cur) {
      const starred = wl.has(cur);
      starBtn.textContent = starred ? "★ Đang theo dõi" : "☆ Theo dõi";
      starBtn.classList.toggle("btn-amber", starred);
    }
    const wlBtn = document.getElementById("btn-filter-watchlist");
    if (wlBtn) {
      wlBtn.textContent = `★ Theo dõi (${wl.size})`;
      wlBtn.classList.toggle("btn-accent", Boolean(window.state && window.state._watchlistOnly));
    }
  }

  function injectWatchlistControls() {
    // Filter toolbar button
    const resetBtn = document.getElementById("btn-reset-filters");
    if (resetBtn && !document.getElementById("btn-filter-watchlist")) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.id = "btn-filter-watchlist";
      btn.className = "btn btn-sm";
      btn.title = "Chỉ hiện các mã đã gắn sao theo dõi (phím S để gắn sao mã đang xem)";
      btn.addEventListener("click", () => {
        if (!window.state) return;
        window.state._watchlistOnly = !window.state._watchlistOnly;
        if (window.state._watchlistOnly) {
          const chkTop = document.getElementById("chk-top15-only");
          if (chkTop) chkTop.checked = false;
        }
        syncStarButtons();
        if (typeof window.renderScreenerTable === "function") window.renderScreenerTable();
      });
      resetBtn.parentNode.insertBefore(btn, resetBtn);
    }

    // Stock chart header star button
    const lbSel = document.getElementById("chart-lookback");
    if (lbSel && !document.getElementById("btn-star-current-stock")) {
      const sBtn = document.createElement("button");
      sBtn.type = "button";
      sBtn.id = "btn-star-current-stock";
      sBtn.className = "btn btn-sm";
      sBtn.title = "Gắn sao / bỏ sao mã đang chọn (Phím tắt: S)";
      sBtn.textContent = "☆ Theo dõi";
      sBtn.addEventListener("click", () => {
        if (window.state && window.state.currentCode) {
          toggleWatchlistTicker(window.state.currentCode);
        }
      });
      lbSel.parentNode.insertBefore(sBtn, lbSel);
    }
    syncStarButtons();
  }

  // Filter rows when _watchlistOnly is active
  function applyWatchlistDomFilter() {
    if (!window.state) return;
    const onlyWl = Boolean(window.state._watchlistOnly);
    const wl = loadWatchlistSet();
    document.querySelectorAll("#screener-tbody tr[data-code]").forEach((tr) => {
      const code = String(tr.dataset.code || "").toUpperCase();
      if (onlyWl && !wl.has(code)) {
        tr.style.display = "none";
      } else if (tr.style.display === "none") {
        tr.style.display = "";
      }
    });
    document.querySelectorAll("#mobile-stock-cards .m-stock-card[data-code]").forEach((card) => {
      const code = String(card.dataset.code || "").toUpperCase();
      card.style.display = onlyWl && !wl.has(code) ? "none" : "";
    });
  }

  // 4. Personal Portfolio JSON Export & Import (protects static GitHub Pages localStorage users)
  function injectPersonalPortfolioBackupButtons() {
    const saveBtn = document.getElementById("btn-w1c-save");
    if (!saveBtn || document.getElementById("btn-w1c-export-json")) return;

    const expBtn = document.createElement("button");
    expBtn.type = "button";
    expBtn.id = "btn-w1c-export-json";
    expBtn.className = "btn btn-sm";
    expBtn.textContent = "Xuất JSON";
    expBtn.title = "Tải tệp sao lưu danh mục cá nhân & tiền mặt về máy";
    expBtn.addEventListener("click", async () => {
      try {
        let payload;
        if (window.WQ_STATIC_MODE) {
          const storageKey = typeof window.w1cStorageKey === "function" ? window.w1cStorageKey() : "wq_w1c_portfolio_v1";
          payload = {
            exported_at: new Date().toISOString(),
            mode: "static_localStorage",
            cash_vnd: Number(localStorage.getItem("wq_personal_static_cash_vnd") || "100000000"),
            positions: JSON.parse(localStorage.getItem(storageKey) || "[]"),
            watchlist: Array.from(loadWatchlistSet()),
          };
        } else {
          const r = await fetch("/api/w1c-bot");
          const d = await r.json();
          payload = {
            exported_at: new Date().toISOString(),
            mode: "server_ledger",
            cash_vnd: Number(d?.account?.cash_vnd || 0),
            positions: (d?.open_positions || []).map((p) => ({
              code: p.code,
              shares: p.shares,
              buy_price: p.entry_raw_price || p.buy_price || 0,
              position_type: p.position_type || p.entry_type || "auto",
              entry_date: p.entry_date || "",
              t_plus_mode: p.t_plus_mode || "auto",
              partial_tp_taken: Boolean(p.partial_tp_taken),
            })),
            watchlist: Array.from(loadWatchlistSet()),
          };
        }
        const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `hose_danh_muc_w1c_${new Date().toISOString().slice(0, 10)}.json`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 2000);
        if (typeof showToast === "function") showToast("Đã xuất tệp JSON sao lưu danh mục cá nhân.");
      } catch (e) {
        if (typeof showToast === "function") showToast(`Lỗi xuất JSON: ${e.message}`, 4000, { isError: true });
      }
    });

    const impInput = document.createElement("input");
    impInput.type = "file";
    impInput.accept = "application/json,.json";
    impInput.style.display = "none";
    impInput.id = "w1c-import-json-input";

    const impBtn = document.createElement("button");
    impBtn.type = "button";
    impBtn.id = "btn-w1c-import-json";
    impBtn.className = "btn btn-sm";
    impBtn.textContent = "Nhập JSON";
    impBtn.title = "Khôi phục danh mục cá nhân từ tệp sao lưu JSON";
    impBtn.addEventListener("click", () => impInput.click());

    impInput.addEventListener("change", async () => {
      const file = impInput.files && impInput.files[0];
      impInput.value = "";
      if (!file) return;
      try {
        const parsed = JSON.parse(await file.text());
        const positions = Array.isArray(parsed.positions) ? parsed.positions : [];
        const cashVnd = Number(parsed.cash_vnd || 0);
        if (Array.isArray(parsed.watchlist) && parsed.watchlist.length) {
          const wl = loadWatchlistSet();
          parsed.watchlist.forEach((c) => wl.add(String(c).toUpperCase()));
          saveWatchlistSet(wl);
          syncStarButtons();
        }
        if (window.WQ_STATIC_MODE) {
          const storageKey = typeof window.w1cStorageKey === "function" ? window.w1cStorageKey() : "wq_w1c_portfolio_v1";
          localStorage.setItem(storageKey, JSON.stringify(positions));
          if (!Number.isNaN(cashVnd) && cashVnd >= 0) {
            localStorage.setItem("wq_personal_static_cash_vnd", String(Math.round(cashVnd)));
          }
          if (typeof window.loadW1cAdvisor === "function") await window.loadW1cAdvisor();
        } else {
          if (!Number.isNaN(cashVnd) && cashVnd >= 0) {
            await fetch("/api/w1c-bot/cashflow", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ action: "set_cash", amount_vnd: cashVnd, note: "Nhập từ JSON backup" }),
            });
          }
          await fetch("/api/w1c-bot/portfolio", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ positions, fetch_live: false }),
          });
          if (typeof window.loadW1cAdvisor === "function") await window.loadW1cAdvisor();
        }
        if (typeof showToast === "function") showToast(`Đã khôi phục ${positions.length} vị thế từ tệp JSON.`);
      } catch (e) {
        if (typeof showToast === "function") showToast(`Tệp JSON không hợp lệ: ${e.message}`, 5000, { isError: true });
      }
    });

    saveBtn.parentNode.appendChild(expBtn);
    saveBtn.parentNode.appendChild(impBtn);
    saveBtn.parentNode.appendChild(impInput);
  }

  // 5. Interactive Clickable Sector Heatmap in Market Tab
  function renderSectorHeatmap(ov) {
    if (!ov || !Array.isArray(ov.sectors) || !ov.sectors.length) return;
    const mktTab = document.getElementById("tab-market");
    if (!mktTab) return;

    let wrap = document.getElementById("wq-sector-heatmap-card");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.id = "wq-sector-heatmap-card";
      wrap.className = "card";
      wrap.style.marginTop = "14px";
      mktTab.appendChild(wrap);
    }

    const tilesHtml = ov.sectors
      .map((s) => {
        const r20 = Number(s.avg_ret_20d || 0);
        const ab50 = Number(s.pct_above_ma50 || 0);
        const bg =
          r20 >= 5
            ? "rgba(16, 185, 129, 0.22)"
            : r20 >= 0
            ? "rgba(16, 185, 129, 0.10)"
            : r20 >= -4
            ? "rgba(245, 158, 11, 0.12)"
            : "rgba(239, 68, 68, 0.18)";
        const border =
          r20 >= 5 ? "#10b981" : r20 >= 0 ? "rgba(16,185,129,0.45)" : r20 >= -4 ? "#f59e0b" : "#ef4444";
        const sign = r20 >= 0 ? "+" : "";
        return `
          <button type="button" class="wq-heatmap-tile" data-sector="${escHtml(s.sector)}"
            style="text-align:left;padding:10px 12px;border-radius:10px;border:1px solid ${border};background:${bg};cursor:pointer;color:var(--text-primary);display:flex;flex-direction:column;gap:4px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
              <strong style="font-size:12.5px;">#${s.rank} ${escHtml(s.sector)}</strong>
              <span class="mono" style="font-size:11px;opacity:0.8;">${s.stock_count} mã</span>
            </div>
            <div class="mono" style="font-size:14px;font-weight:700;" class="${r20 >= 0 ? "pos" : "neg"}">${sign}${fmtNum(r20, 2)}% <span style="font-size:11px;font-weight:400;opacity:0.8;">(20p)</span></div>
            <div class="mono" style="font-size:11px;opacity:0.85;">&gt;MA50: ${fmtNum(ab50, 0)}%</div>
          </button>
        `;
      })
      .join("");

    wrap.innerHTML = `
      <div class="card-header" style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
        <h3 style="margin:0;font-size:14px;">Bản đồ nhiệt Dòng tiền Ngành ICB (Bấm vào ngành để lọc cổ phiếu)</h3>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(175px,1fr));gap:8px;">
        ${tilesHtml}
      </div>
    `;

    wrap.querySelectorAll(".wq-heatmap-tile[data-sector]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sec = btn.getAttribute("data-sector") || "";
        const secSel = document.getElementById("filter-sector");
        const chkTop = document.getElementById("chk-top15-only");
        if (secSel) secSel.value = sec;
        if (chkTop) chkTop.checked = false;
        if (typeof window.applyTabLayout === "function") window.applyTabLayout("screener");
        if (typeof window.renderScreenerTable === "function") window.renderScreenerTable();
      });
    });
  }

  // 6. Deep-link Hash Routing (#/stock/FPT, #/tab/market)
  function applyHashRoute() {
    const h = (window.location.hash || "").trim();
    if (!h.startsWith("#/")) return;
    _suppressHashSync = true;
    try {
      const parts = h.slice(2).split("/").filter(Boolean);
      if (parts[0] === "stock" && parts[1]) {
        const code = decodeURIComponent(parts[1]).toUpperCase();
        if (typeof window.applyTabLayout === "function") window.applyTabLayout("screener");
        if (window.state && window.state.currentCode !== code && typeof window.selectStock === "function") {
          window.selectStock(code);
        }
      } else if (parts[0] === "tab" && parts[1]) {
        const tabName = decodeURIComponent(parts[1]);
        if (typeof window.applyTabLayout === "function") window.applyTabLayout(tabName);
      }
    } finally {
      _suppressHashSync = false;
    }
  }

  function setRouteHash(newHash) {
    if (_suppressHashSync || window.location.hash === newHash) return;
    try {
      history.replaceState(null, "", newHash);
    } catch (_) {}
  }

  // 7. Keyboard Navigation (j/k next/prev stock in table, s to star current stock)
  function wireKeyboardNavigation() {
    document.addEventListener("keydown", (ev) => {
      const tag = (ev.target && ev.target.tagName) ? ev.target.tagName.toLowerCase() : "";
      if (tag === "input" || tag === "textarea" || tag === "select" || ev.ctrlKey || ev.metaKey || ev.altKey) {
        return;
      }
      if (ev.key === "s" || ev.key === "S") {
        if (window.state && window.state.currentCode) {
          ev.preventDefault();
          toggleWatchlistTicker(window.state.currentCode);
        }
        return;
      }
      if (ev.key === "j" || ev.key === "k") {
        const visibleRows = Array.from(document.querySelectorAll("#screener-tbody tr[data-code]")).filter(
          (tr) => tr.style.display !== "none"
        );
        if (!visibleRows.length) return;
        ev.preventDefault();
        const cur = window.state && window.state.currentCode;
        const curIdx = visibleRows.findIndex((tr) => tr.dataset.code === cur);
        const nextIdx =
          ev.key === "j"
            ? Math.min(visibleRows.length - 1, curIdx + 1)
            : Math.max(0, curIdx <= 0 ? 0 : curIdx - 1);
        const targetRow = visibleRows[nextIdx];
        if (targetRow && targetRow.dataset.code) {
          targetRow.scrollIntoView({ block: "nearest" });
          if (typeof window.selectStock === "function") window.selectStock(targetRow.dataset.code);
        }
      }
    });
  }

  function initTerminalV7() {
    injectWatchlistControls();
    injectPersonalPortfolioBackupButtons();
    wireKeyboardNavigation();

    // Debounce screener search input & aria-sort headers
    const searchEl = document.getElementById("filter-search");
    if (searchEl) {
      let timer = null;
      searchEl.addEventListener(
        "input",
        (ev) => {
          ev.stopImmediatePropagation();
          clearTimeout(timer);
          timer = setTimeout(() => {
            if (typeof window.renderScreenerTable === "function") window.renderScreenerTable();
          }, 120);
        },
        true
      );
    }

    // Hook renderers cleanly
    const prevRenderScreener = window.renderScreenerTable;
    if (typeof prevRenderScreener === "function") {
      window.renderScreenerTable = function () {
        prevRenderScreener.apply(this, arguments);
        applyWatchlistDomFilter();
        syncStarButtons();
        // Update aria-sort on screener sortable headers
        const stSort = window.state && window.state.screenerSort;
        document.querySelectorAll("#screener-thead th[data-sort]").forEach((th) => {
          const col = th.getAttribute("data-sort");
          if (stSort && stSort.col === col) {
            th.setAttribute("aria-sort", stSort.dir === "asc" ? "ascending" : "descending");
          } else {
            th.setAttribute("aria-sort", "none");
          }
        });
      };
    }

    const prevRenderDetail = window.renderStockChartAndDetails;
    if (typeof prevRenderDetail === "function") {
      window.renderStockChartAndDetails = function (detail) {
        prevRenderDetail.apply(this, arguments);
        syncStarButtons();
        if (detail && detail.code) {
          setRouteHash(`#/stock/${encodeURIComponent(detail.code)}`);
        }
      };
    }

    const prevApplyTab = window.applyTabLayout;
    if (typeof prevApplyTab === "function") {
      window.applyTabLayout = function (tabName) {
        prevApplyTab.apply(this, arguments);
        if (tabName && tabName !== "screener" && tabName !== "chart-full") {
          setRouteHash(`#/tab/${encodeURIComponent(tabName)}`);
        }
      };
    }

    const prevRenderMarket = window.renderMarketTab;
    if (typeof prevRenderMarket === "function") {
      window.renderMarketTab = function () {
        prevRenderMarket.apply(this, arguments);
        if (window.state && window.state.overview) {
          renderSectorHeatmap(window.state.overview);
        }
      };
    }

    const prevRenderOverview = window.renderOverview;
    if (typeof prevRenderOverview === "function") {
      window.renderOverview = function (ov) {
        prevRenderOverview.apply(this, arguments);
        updateFreshnessAndCountdown();
        renderSectorHeatmap(ov);
        applyHashRoute();
      };
    }

    window.addEventListener("hashchange", applyHashRoute);
    setInterval(updateFreshnessAndCountdown, 30000);

    if (window.state && window.state.overview) {
      updateFreshnessAndCountdown();
      renderSectorHeatmap(window.state.overview);
      applyHashRoute();
    }

    // Register PWA Service Worker
    if ("serviceWorker" in navigator && (window.location.protocol === "https:" || window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1")) {
      navigator.serviceWorker.register("./sw.js").catch(() => {});
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTerminalV7);
  } else {
    initTerminalV7();
  }
})();
