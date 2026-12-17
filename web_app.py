"""FastAPI web server powering the HOSE Wyckoff Accumulation & Phase Chart Dashboard."""

from __future__ import annotations

from contextlib import asynccontextmanager
import json
import math
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from atc_screener import build_atc_buy_watchlist
from accumulation_detector import detect_all_structures
from backtesting import BacktestSummary, run_out_of_sample_backtest
from chart_engine import build_wyckoff_chart_payload
from config import DEFAULT_CONFIG, ScannerConfig
from cycle_and_phase_classifier import (
    CANONICAL_PHASES,
    CYCLE_NAMES_VI,
    CYCLE_STAGE_1,
    STAGE_PHASE_GUIDE,
    classify_cycle_and_phase,
)
from data_cleaning import CleanedMarketData, clean_market_data
from data_provider import HOSEDataProvider, MarketDataBundle, now_ict
from git_sync import sync_scan_and_bot_to_git
from indicator_engine import MarketContext, StockFeatureSeries, build_feature_universe, compute_market_context
from macro_provider import build_macro_m9_map
from paper_trader import build_paper_trading_payload
from report_generator import (
    CandidateRecord,
    generate_markdown_report,
    save_daily_snapshots_and_diff,
    select_stage_rankings,
)
from risk_engine import evaluate_stock_risk
from scoring_engine import score_all_stages, score_stock_candidate
from wyckoff_v3 import build_market_distribution_map

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
STATIC_DIR = WEB_DIR / "static"


def _sanitize_for_json(obj: Any) -> Any:
    """Recursively replace NaN/Inf with None and convert NumPy scalars to native Python."""
    if isinstance(obj, dict):
        return {str(k): _sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_for_json(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return None if (math.isnan(v) or math.isinf(v)) else v
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj


class ScanRequest(BaseModel):
    refresh: bool = False
    mode: str = "auto"  # "auto" | "atc" | "eod"


class SchedulerToggleRequest(BaseModel):
    enabled: bool = True
    atc_time: Optional[str] = None
    eod_time: Optional[str] = None


class BacktestRequest(BaseModel):
    target_pct: float = 0.07
    stop_pct: float = 0.05
    max_horizon: int = 20


class ScannerService:
    """Thread-safe state container holding cleaned HOSE data, features, and scan results."""

    def __init__(self, config: ScannerConfig = DEFAULT_CONFIG):
        self.config = config
        self._lock = threading.RLock()
        self._ready_event = threading.Event()
        self.init_error: Optional[str] = None
        self.bundle: Optional[MarketDataBundle] = None
        self.cleaned: Optional[CleanedMarketData] = None
        self.features: Dict[str, StockFeatureSeries] = {}
        self.market_ctx: Optional[MarketContext] = None
        self.records_by_code: Dict[str, CandidateRecord] = {}
        self.all_records: List[CandidateRecord] = []
        self.top15_records: List[CandidateRecord] = []
        self.stage_rankings: Dict[str, Any] = {}
        self.backtest_payload: Optional[Dict[str, Any]] = None
        self.paper_trading_payload: Optional[Dict[str, Any]] = None
        self.atc_watchlist_payload: Optional[Dict[str, Any]] = None
        self.macro_by_date: Dict[str, Dict[str, Any]] = {}
        self.mkt_dist_by_date: Dict[str, Dict[str, Any]] = {}
        self.manual_scan_job: Optional[str] = None
        self._live_cache_ts: float = 0.0
        self._live_cache_payload: Optional[Dict[str, Any]] = None
        self.last_git_sync: Optional[Dict[str, Any]] = None

    def sync_to_git(self, scan_mode: str = "auto") -> Dict[str, Any]:
        """Commit & push scan outputs + paper trading bot ledgers to GitHub."""
        scan_date = self.cleaned.latest_date if self.cleaned else now_ict().date().isoformat()
        res = sync_scan_and_bot_to_git(self.config.base_dir, scan_date=scan_date, scan_mode=scan_mode)
        self.last_git_sync = res
        return res

    def start_background_init(self) -> None:
        """Warm up cached HOSE data in background so HTTP server binds port immediately."""
        if self._ready_event.is_set():
            return

        def _bg() -> None:
            try:
                self.initialize(force_refresh=False)
            except Exception as exc:  # noqa: BLE001
                self.init_error = str(exc)
            finally:
                self._ready_event.set()

        t = threading.Thread(target=_bg, daemon=True)
        t.start()

    def wait_until_ready(self) -> None:
        if not self._ready_event.is_set():
            self._ready_event.wait(timeout=120.0)
        if self.init_error:
            raise RuntimeError(f"Scanner initialization failed: {self.init_error}")

    def initialize(
        self,
        force_refresh: bool = False,
        tail_refresh: bool = False,
        scan_mode: str = "auto",
    ) -> None:
        """Load cached or fresh HOSE data and compute latest scan state (supports 'atc' & 'eod')."""
        with self._lock:
            provider = HOSEDataProvider(self.config)
            bundle = provider.load_all_data(
                force_refresh=force_refresh,
                tail_refresh=tail_refresh,
                scan_mode=scan_mode,
            )
            cleaned = clean_market_data(bundle, self.config)
            features = build_feature_universe(cleaned)
            scan_date = cleaned.latest_date
            market_ctx = compute_market_context(scan_date, cleaned, features, listed_only=True)

            all_records: List[CandidateRecord] = []
            by_code: Dict[str, CandidateRecord] = {}
            for code, feat in features.items():
                meta = cleaned.stock_meta.get(code)
                if meta is None or not meta.is_listed:
                    continue
                idx = feat.date_to_idx.get(scan_date)
                if idx is None or idx < 220:
                    continue
                structures = detect_all_structures(feat, idx, self.config)
                cycle = classify_cycle_and_phase(feat, idx, structures=structures)
                base = structures.accum_base
                wy = cycle.wyckoff
                risk = evaluate_stock_risk(feat, meta, base, wy, market_ctx, idx, self.config, check_events_and_admin=True)
                score = score_stock_candidate(feat, meta, base, wy, risk, market_ctx, idx, self.config)
                st_scores = score_all_stages(cycle, score)
                rec = CandidateRecord(feat, meta, base, wy, risk, score, idx, cycle_cls=cycle, stage_scores=st_scores)
                all_records.append(rec)
                by_code[code] = rec

            rankings = select_stage_rankings(all_records, self.config)
            top15 = rankings["stage1_top15"]
            all_records.sort(
                key=lambda r: (not r.risk.disqualified, r.wyckoff.is_pre_breakout, r.score.score_total),
                reverse=True,
            )

            self.bundle = bundle
            self.cleaned = cleaned
            self.features = features
            self.market_ctx = market_ctx
            self.records_by_code = by_code
            self.all_records = all_records
            self.top15_records = top15
            self.stage_rankings = rankings

            # Save latest scan snapshots cleanly (overwrites provisional 14:30 files on 15:30 EOD settle)
            full_df = pd.DataFrame([r.to_flat_row() for r in all_records])
            top15_df = pd.DataFrame([r.to_top15_row() for r in top15])
            stage_dfs = {
                "stage2_top15": pd.DataFrame([r.to_stage2_top15_row() for r in rankings["stage2_top15"]]),
                "stage3_dist_top15": pd.DataFrame([r.to_stage3_top15_row() for r in rankings["stage3_top15"]]),
                "stage4_blacklist_top15": pd.DataFrame([r.to_stage4_top15_row() for r in rankings["stage4_blacklist_top15"]]),
                "stage4_late_watchlist": pd.DataFrame([r.to_stage4_watchlist_row() for r in rankings["stage4_watchlist_top10"]]),
            }
            snap_paths = save_daily_snapshots_and_diff(full_df, top15_df, scan_date, self.config, stage_dfs=stage_dfs)

            # Macro & market distribution context
            vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= scan_date]
            eff_mode = str(bundle.audit_info.get("scan_mode") or "EOD_FINAL")
            is_prov = bool(bundle.audit_info.get("is_provisional", False))
            refresh_macro = bool(
                force_refresh or tail_refresh or scan_mode in ("atc", "eod") or eff_mode in ("ATC_INTRADAY", "INTRADAY_WAIT_ATC")
            )
            macro_by_date = build_macro_m9_map(
                vni_dates,
                cache_dir=self.config.cache_dir,
                force_refresh_latest=refresh_macro,
            )
            mkt_dist_map = build_market_distribution_map(cleaned.vnindex_df)
            self.macro_by_date = macro_by_date
            self.mkt_dist_by_date = mkt_dist_map

            # Load existing backtest summary & trades if present on disk
            self._load_cached_backtest(scan_date)
            if eff_mode == "ATC_INTRADAY":
                paper_session_mode = "ATC_PROVISIONAL"
            elif is_prov or eff_mode == "INTRADAY_WAIT_ATC":
                paper_session_mode = "INTRADAY_WAIT_ATC"
            else:
                paper_session_mode = "EOD_FINAL"
            self.paper_trading_payload = build_paper_trading_payload(
                cleaned,
                features,
                self.config,
                macro_by_date=macro_by_date,
                session_mode=paper_session_mode,
            )
            self.atc_watchlist_payload = build_atc_buy_watchlist(
                cleaned=cleaned,
                records=all_records,
                market_ctx=market_ctx,
                audit_info=bundle.audit_info,
                macro_latest=macro_by_date.get(scan_date),
                mkt_dist_latest=mkt_dist_map.get(scan_date),
                paper_live=self.paper_trading_payload.get("live"),
                config=self.config,
            )
            # Export ATC buy watchlist CSV cleanly
            atc_csv_path = self.config.output_dir / f"hose_atc_buy_{scan_date}.csv"
            pd.DataFrame(self.atc_watchlist_payload.get("buy_ready") or []).to_csv(
                atc_csv_path, index=False, encoding="utf-8-sig"
            )

            report_path = self.config.output_dir / f"hose_wyckoff_report_{scan_date}.md"
            if refresh_macro or scan_mode in ("atc", "eod") or not report_path.exists():
                generate_markdown_report(
                    records=all_records,
                    top15_records=top15,
                    cleaned=cleaned,
                    market_ctx=market_ctx,
                    backtest_summary=None,
                    audit_info=bundle.audit_info,
                    snapshot_paths=snap_paths,
                    config=self.config,
                    stage_rankings=rankings,
                )
            self._ready_event.set()

    def get_atc_watchlist(self) -> Dict[str, Any]:
        """Return latest Pre-ATC buy/sell watchlist & provisional vs EOD session metadata."""
        self.wait_until_ready()
        with self._lock:
            if self.atc_watchlist_payload is None:
                assert self.cleaned is not None and self.market_ctx is not None and self.bundle is not None
                pt_live = self.get_paper_trading().get("live")
                d = self.cleaned.latest_date
                self.atc_watchlist_payload = build_atc_buy_watchlist(
                    cleaned=self.cleaned,
                    records=self.all_records,
                    market_ctx=self.market_ctx,
                    audit_info=self.bundle.audit_info,
                    macro_latest=self.macro_by_date.get(d),
                    mkt_dist_latest=self.mkt_dist_by_date.get(d),
                    paper_live=pt_live,
                    config=self.config,
                )
            return self.atc_watchlist_payload

    def _compute_equity_curves(self, trades_df: pd.DataFrame) -> Dict[str, List[Dict[str, Any]]]:
        """Build simulated equal-slot equity curves from backtest trades."""
        curves: Dict[str, List[Dict[str, Any]]] = {}
        if trades_df.empty:
            return curves
        for grp in ["ALL_QUALIFIED_65+", "HIGH_80+", "CONTROL_<50"]:
            sub = trades_df[trades_df["group"] == grp]
            if sub.empty:
                continue
            by_date = sub.groupby("signal_date", sort=True)["net_ret_pct"].mean()
            eq = 100.0
            pts: List[Dict[str, Any]] = []
            for dt_str, avg_ret in by_date.items():
                eq *= 1.0 + (float(avg_ret) / 100.0) * 0.25
                pts.append({"time": str(dt_str), "value": round(eq, 2)})
            curves[grp] = pts
        return curves

    def _load_cached_backtest(self, scan_date: str) -> None:
        json_path = self.config.output_dir / f"backtest_summary_{scan_date}.json"
        csv_path = self.config.output_dir / f"backtest_trades_{scan_date}.csv"
        if not json_path.exists():
            candidates = sorted(self.config.output_dir.glob("backtest_summary_*.json"))
            if candidates:
                json_path = candidates[-1]
                matched_date = json_path.stem.replace("backtest_summary_", "")
                csv_path = self.config.output_dir / f"backtest_trades_{matched_date}.csv"
        if json_path.exists():
            data = json.loads(json_path.read_text(encoding="utf-8"))
            curves = {}
            if csv_path.exists():
                tdf = pd.read_csv(csv_path)
                curves = self._compute_equity_curves(tdf)
            data["equity_curves"] = curves
            data["params"] = {"target_pct": 0.07, "stop_pct": 0.05, "max_horizon": 20}
            self.backtest_payload = data

    def get_paper_trading(self) -> Dict[str, Any]:
        """Return automated simulated EOD paper trading payload."""
        self.wait_until_ready()
        with self._lock:
            if self.paper_trading_payload is None:
                assert self.cleaned is not None
                self.paper_trading_payload = build_paper_trading_payload(self.cleaned, self.features, self.config)
            return self.paper_trading_payload

    def run_backtest(self, req: BacktestRequest) -> Dict[str, Any]:
        with self._lock:
            if self.cleaned is None or not self.features:
                self.initialize(False)
            summary: BacktestSummary = run_out_of_sample_backtest(
                self.cleaned,
                self.features,
                self.config,
                primary_target=req.target_pct,
                primary_stop=req.stop_pct,
                max_horizon=req.max_horizon,
            )
            scan_date = self.cleaned.latest_date
            payload = {
                "unfilled_stats": summary.unfilled_stats,
                "overall": summary.overall_table.to_dict("records"),
                "horizons": summary.horizon_table.to_dict("records"),
                "regimes": summary.regime_table.to_dict("records"),
                "periods": summary.period_table.to_dict("records"),
                "sensitivity": summary.sensitivity_table.to_dict("records"),
                "stage2_horizons": summary.stage2_horizons.to_dict("records"),
                "stage2_trailing": summary.stage2_trailing_compare.to_dict("records"),
                "stage3_dist": summary.stage3_distribution_stats.to_dict("records"),
                "stage4_markdown": summary.stage4_markdown_stats.to_dict("records"),
                "equity_curves": self._compute_equity_curves(summary.trades_df),
                "params": {
                    "target_pct": req.target_pct,
                    "stop_pct": req.stop_pct,
                    "max_horizon": req.max_horizon,
                },
            }
            (self.config.output_dir / f"backtest_summary_{scan_date}.json").write_text(
                json.dumps(
                    {k: v for k, v in payload.items() if k not in ("equity_curves", "params")},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            summary.trades_df.to_csv(
                self.config.output_dir / f"backtest_trades_{scan_date}.csv",
                index=False,
                encoding="utf-8-sig",
            )
            self.backtest_payload = payload
            return payload

    def _serialize_summary_row(
        self,
        rec: CandidateRecord,
        is_top15: bool = False,
        top15_stage_codes: Optional[Dict[int, set]] = None,
    ) -> Dict[str, Any]:
        row = rec.to_flat_row()
        re = getattr(rec.wyckoff, "reaccum", None)
        is_p2 = bool(rec.wyckoff.current_phase.endswith("(Re-Accum)") and re is not None and re.found)
        cc = rec.cycle_cls
        stage_num = cc.cycle_stage_num if cc is not None else 1
        c_phase = cc.cycle_phase if cc is not None else "Phase A"
        c_desc = cc.cycle_phase_desc if cc is not None else ""
        c_score = round(rec.score.score_total, 1) if (cc is None or stage_num == 1) else round(cc.cycle_score, 1)
        c_action = cc.cycle_action if cc is not None else rec.score.action_bucket

        row["cycle_stage"] = stage_num
        row["primary_cycle"] = cc.primary_cycle if cc is not None else CYCLE_STAGE_1
        row["cycle_name_vi"] = cc.cycle_name_vi if cc is not None else CYCLE_NAMES_VI[CYCLE_STAGE_1]
        row["cycle_phase"] = c_phase
        row["cycle_phase_desc"] = c_desc
        row["cycle_score"] = c_score
        row["cycle_action"] = c_action
        stage_codes = (top15_stage_codes or {}).get(stage_num, set())
        row["in_stage_top15"] = bool(is_top15 or (rec.score.code in stage_codes))

        if cc is not None and stage_num == 2:
            mk = cc.markup
            rb = cc.structures.reaccum_box
            row["stage_box_window"] = rb.window_size if rb.found else (rec.base.window_size or 25)
            row["stage_dist_pct"] = round(mk.dist_to_resistance_pct, 2)
            row["support_zone"] = f"{mk.support_level * 0.99:.2f} - {mk.support_level * 1.01:.2f}"
            row["resistance_zone"] = f"{mk.resistance_level * 0.99:.2f} - {mk.resistance_level * 1.01:.2f}"
        elif cc is not None and stage_num == 3:
            d3 = cc.distribution_v4
            row["stage_box_window"] = d3.box_window or 30
            row["stage_dist_pct"] = round(d3.dist_to_support_pct, 2)
            row["support_zone"] = f"{d3.support_level * 0.99:.2f} - {d3.support_level * 1.01:.2f}"
            row["resistance_zone"] = f"{d3.resistance_level * 0.99:.2f} - {d3.resistance_level * 1.01:.2f}"
        elif cc is not None and stage_num == 4:
            md4 = cc.markdown
            rb4 = cc.structures.redist_box
            row["stage_box_window"] = rb4.window_size if rb4.found else 30
            row["stage_dist_pct"] = round(md4.dist_to_low_pct, 2)
            row["support_zone"] = f"{md4.threatened_low * 0.99:.2f} - {md4.threatened_low * 1.01:.2f}"
            row["resistance_zone"] = f"{md4.bounce_trap_resistance * 0.99:.2f} - {md4.bounce_trap_resistance * 1.01:.2f}"
        elif is_p2:
            assert re is not None
            row["stage_box_window"] = re.window_size
            row["stage_dist_pct"] = round(re.dist_to_resistance_pct, 2)
            row["support_zone"] = f"{re.support_level * 0.99:.2f} - {re.support_level * 1.01:.2f}"
            row["resistance_zone"] = f"{re.resistance_level * 0.99:.2f} - {re.resistance_level * 1.01:.2f}"
        else:
            row["stage_box_window"] = rec.base.window_size
            row["stage_dist_pct"] = round(rec.score.proximity_to_resistance_pct, 2)
            row["support_zone"] = f"{rec.base.support_zone_low:.2f} - {rec.base.support_zone_high:.2f}"
            row["resistance_zone"] = f"{rec.base.resistance_zone_low:.2f} - {rec.base.resistance_zone_high:.2f}"

        row["company_name"] = rec.meta.company_name
        row["admin_status"] = rec.meta.admin_status
        row["upcoming_events"] = rec.meta.upcoming_events
        row["is_top15"] = is_top15
        row["is_part2"] = stage_num == 2 or is_p2
        row["is_part3"] = stage_num == 3
        row["trigger_zone"] = f"{rec.risk.breakout_trigger_low:.2f} - {rec.risk.breakout_trigger_high:.2f}"
        row["stop_zone"] = f"{rec.risk.stop_loss_low:.2f} - {rec.risk.stop_loss_high:.2f}"
        row["target_zone"] = f"{rec.risk.target_low:.2f} - {rec.risk.target_high:.2f}"
        row["confirm_rule"] = rec.risk.breakout_confirm_rule
        row["top_highlight"] = "; ".join(rec.wyckoff.highlights[:2]) if rec.wyckoff.highlights else "Đang tích lũy"
        row["missing_confirmation"] = (
            rec.wyckoff.missing_confirmations[0] if rec.wyckoff.missing_confirmations else "Đã đủ xác nhận sơ bộ"
        )
        row["pct_change_1d"] = round(float(rec.feat.ret[rec.idx] * 100.0), 2)
        row["rs_20d_pct"] = (
            round(float(rec.feat.rs_ret_20[rec.idx] * 100.0), 2)
            if not np.isnan(rec.feat.rs_ret_20[rec.idx])
            else 0.0
        )
        row["spring_detected"] = rec.wyckoff.phase_c.spring_detected
        row["sos_detected"] = rec.wyckoff.phase_d.sos_detected
        row["lps_detected"] = rec.wyckoff.phase_d.lps_detected
        if cc is not None:
            row["t_plus_trap_note"] = rec.risk.t_plus_trap_note
            row["hose_limit_trap_risk"] = rec.risk.hose_limit_trap_risk
            row["markdown_action_note"] = cc.markdown.action_note
            row["dist_action_group"] = cc.distribution_v4.action_group
            row["markup_action_group"] = cc.markup.action_group
            row["dist_next_support"] = cc.distribution_v4.next_support_if_broken
            row["dist_est_downside_pct"] = cc.distribution_v4.est_downside_pct
            row["markdown_invalidation"] = cc.markdown.invalidation_price
            row["markdown_threatened_low"] = cc.markdown.threatened_low
            row["markdown_bounce_trap_res"] = cc.markdown.bounce_trap_resistance
        return row

    def get_overview(self) -> Dict[str, Any]:
        self.wait_until_ready()
        with self._lock:
            if self.cleaned is None:
                self.initialize(False)
            ctx = self.market_ctx
            top15_codes = {r.score.code for r in self.top15_records}

            label_counts: Dict[str, int] = {}
            bucket_counts: Dict[str, int] = {}
            pre_bo_cnt = 0
            qual_65_cnt = 0
            disq_cnt = 0
            for r in self.all_records:
                lbl = r.wyckoff.stage_label
                label_counts[lbl] = label_counts.get(lbl, 0) + 1
                if r.risk.disqualified:
                    disq_cnt += 1
                else:
                    bucket_counts[r.score.action_bucket] = bucket_counts.get(r.score.action_bucket, 0) + 1
                    if r.score.score_total >= self.config.min_qualifying_score:
                        qual_65_cnt += 1
                if r.wyckoff.is_pre_breakout:
                    pre_bo_cnt += 1

            # VN-Index chart tail (last 220 bars)
            vni_df = self.cleaned.vnindex_df.tail(220).copy()
            vni_df["ma20"] = vni_df["close"].rolling(20, min_periods=1).mean()
            vni_df["ma50"] = vni_df["close"].rolling(50, min_periods=1).mean()
            vni_df["ma200"] = vni_df["close"].rolling(200, min_periods=1).mean()
            vni_series = [
                {
                    "time": str(row["date"]),
                    "open": round(float(row["open"]), 2),
                    "high": round(float(row["high"]), 2),
                    "low": round(float(row["low"]), 2),
                    "close": round(float(row["close"]), 2),
                    "ma20": round(float(row["ma20"]), 2),
                    "ma50": round(float(row["ma50"]), 2),
                    "ma200": round(float(row["ma200"]), 2),
                }
                for _, row in vni_df.iterrows()
            ]

            sectors = [
                {
                    "rank": st.rank,
                    "sector": st.sector,
                    "stock_count": st.stock_count,
                    "avg_ret_20d": round(st.avg_ret_20d, 2),
                    "avg_ret_60d": round(st.avg_ret_60d, 2),
                    "pct_above_ma50": round(st.pct_above_ma50, 1),
                }
                for st in sorted(ctx.sector_stats.values(), key=lambda x: x.rank)
            ]

            vni_dates = [d for d in self.cleaned.vnindex_df["date"].astype(str).tolist() if d <= self.cleaned.latest_date]
            mkt_dist_map = self.mkt_dist_by_date or build_market_distribution_map(self.cleaned.vnindex_df)
            cur_dist = mkt_dist_map.get(ctx.date, {})
            macro_map = self.macro_by_date or build_macro_m9_map(vni_dates, cache_dir=self.config.cache_dir)
            cur_macro = macro_map.get(ctx.date, {})

            sr = self.stage_rankings or {}
            top15_stage_codes = {
                1: top15_codes,
                2: {r.score.code for r in sr.get("stage2_top15", [])},
                3: {r.score.code for r in sr.get("stage3_top15", [])},
                4: {r.score.code for r in sr.get("stage4_blacklist_top15", [])} | {r.score.code for r in sr.get("stage4_watchlist_top10", [])},
            }

            if self.atc_watchlist_payload is None:
                self.atc_watchlist_payload = self.get_atc_watchlist()
            pt_live = (self.paper_trading_payload or {}).get("live") or {}

            return {
                "audit": self.bundle.audit_info,
                "session_status": {
                    "scan_date": ctx.date,
                    "scan_mode": str(self.bundle.audit_info.get("scan_mode") or "EOD_FINAL"),
                    "is_provisional": bool(self.bundle.audit_info.get("is_provisional", False)),
                    "scan_timestamp_ict": str(self.bundle.audit_info.get("scan_timestamp_ict") or ""),
                    "session_note_vi": str(self.bundle.audit_info.get("session_note_vi") or ""),
                    "provisional_date": str(pt_live.get("provisional_date") or ""),
                    "provisional_session": str(pt_live.get("provisional_session") or "EOD_1530"),
                    "provisional_note_vi": str(pt_live.get("provisional_note_vi") or ""),
                    "scheduler": scheduler.get_status(),
                    "git_sync": self.last_git_sync,
                },
                "atc_watchlist": self.atc_watchlist_payload,
                "cleaning": self.cleaned.cleaning_stats,
                "excluded_under_250": sorted(self.cleaned.excluded_insufficient_history.keys()),
                "market_context": {
                    "date": ctx.date,
                    "vnindex_close": round(ctx.vnindex_close, 2),
                    "vnindex_ma20": round(ctx.vnindex_ma20, 2),
                    "vnindex_ma50": round(ctx.vnindex_ma50, 2),
                    "vnindex_ma200": round(ctx.vnindex_ma200, 2),
                    "vnindex_ret_5d": round(ctx.vnindex_ret_5d, 2),
                    "vnindex_ret_20d": round(ctx.vnindex_ret_20d, 2),
                    "vnindex_ret_60d": round(ctx.vnindex_ret_60d, 2),
                    "vnindex_regime": ctx.vnindex_regime,
                    "dist_days_20": int(cur_dist.get("dist_days_20", 0)),
                    "market_part3_warning": bool(cur_dist.get("market_part3_warning", False)),
                    "macro_m9_active": bool(cur_macro.get("m9_active", False)),
                    "macro_m9_stress_count": int(cur_macro.get("m9_stress_count", 0)),
                    "vn30_close": round(ctx.vn30_close, 2),
                    "vn30_ret_20d": round(ctx.vn30_ret_20d, 2),
                    "advances": ctx.advances,
                    "declines": ctx.declines,
                    "no_change": ctx.no_change,
                    "ceiling_stocks": ctx.ceiling_stocks,
                    "floor_stocks": ctx.floor_stocks,
                    "pct_above_ma20": round(ctx.pct_above_ma20, 1),
                    "pct_above_ma50": round(ctx.pct_above_ma50, 1),
                    "pct_above_ma200": round(ctx.pct_above_ma200, 1),
                    "regime_note": ctx.regime_note,
                },
                "stats": {
                    "evaluated_count": len(self.all_records),
                    "disqualified_count": disq_cnt,
                    "pre_breakout_count": pre_bo_cnt,
                    "qualifying_65_count": qual_65_cnt,
                    "top15_count": len(self.top15_records),
                    "label_counts": label_counts,
                    "bucket_counts": bucket_counts,
                },
                "phase_guide": STAGE_PHASE_GUIDE,
                "cycle_breadth": sr.get("cycle_breadth", {}),
                "stage_lists": {
                    "stage2_top15": [self._serialize_summary_row(r, top15_stage_codes=top15_stage_codes) for r in sr.get("stage2_top15", [])],
                    "stage3_top15": [self._serialize_summary_row(r, top15_stage_codes=top15_stage_codes) for r in sr.get("stage3_top15", [])],
                    "stage4_blacklist_top15": [self._serialize_summary_row(r, top15_stage_codes=top15_stage_codes) for r in sr.get("stage4_blacklist_top15", [])],
                    "stage4_watchlist_top10": [self._serialize_summary_row(r, top15_stage_codes=top15_stage_codes) for r in sr.get("stage4_watchlist_top10", [])],
                },
                "sectors": sectors,
                "vnindex_series": vni_series,
                "top15": [self._serialize_summary_row(r, is_top15=True, top15_stage_codes=top15_stage_codes) for r in self.top15_records],
                "all_stocks": [
                    self._serialize_summary_row(
                        r,
                        is_top15=(r.score.code in top15_codes),
                        top15_stage_codes=top15_stage_codes,
                    )
                    for r in self.all_records
                ],
                "has_backtest": self.backtest_payload is not None,
            }

    def get_stock_detail(self, code: str, lookback_bars: int = 260) -> Dict[str, Any]:
        self.wait_until_ready()
        with self._lock:
            if self.cleaned is None:
                self.initialize(False)
            sym = code.upper().strip()
            rec = self.records_by_code.get(sym)
            if rec is None:
                raise HTTPException(status_code=404, detail=f"Không tìm thấy mã {sym} trong tập HOSE đủ >= 250 phiên.")
            return build_wyckoff_chart_payload(
                feat=rec.feat,
                meta=rec.meta,
                base=rec.base,
                wyckoff=rec.wyckoff,
                risk=rec.risk,
                score=rec.score,
                market_ctx=self.market_ctx,
                idx=rec.idx,
                lookback_bars=lookback_bars,
                cycle_cls=rec.cycle_cls,
            )


class LocalMarketScheduler:
    """Background local scheduler running Pre-ATC buy scan (14:30 ICT) and EOD repair scan (15:30 ICT)."""

    def __init__(self, svc: ScannerService):
        self.svc = svc
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.state_path = svc.config.cache_dir / "local_scheduler.json"
        self.enabled: bool = True
        self.atc_time: str = "14:30"
        self.eod_time: str = "15:30"
        self.last_atc_date: str = ""
        self.last_eod_date: str = ""
        self.last_event_note: str = "Sẵn sàng canh giờ phiên ATC (14:30) và Chốt sửa EOD (15:30)"
        self.running_job: Optional[str] = None
        self._load_state()

    def _load_state(self) -> None:
        if self.state_path.exists():
            try:
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                self.enabled = bool(data.get("enabled", True))
                self.atc_time = str(data.get("atc_time") or "14:30")
                self.eod_time = str(data.get("eod_time") or "15:30")
                self.last_atc_date = str(data.get("last_atc_date") or "")
                self.last_eod_date = str(data.get("last_eod_date") or "")
                self.last_event_note = str(data.get("last_event_note") or self.last_event_note)
            except Exception:
                pass

    def _save_state(self) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(
                json.dumps(
                    {
                        "enabled": self.enabled,
                        "atc_time": self.atc_time,
                        "eod_time": self.eod_time,
                        "last_atc_date": self.last_atc_date,
                        "last_eod_date": self.last_eod_date,
                        "last_event_note": self.last_event_note,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    def mark_run(
        self,
        mode_tag: str,
        trading_date: str,
        note: str = "",
        at_dt: Optional[Any] = None,
    ) -> None:
        with self._lock:
            ref_dt = at_dt if at_dt is not None else now_ict()
            hhmm = ref_dt.strftime("%H:%M")
            today_str = ref_dt.date().isoformat()
            in_past = trading_date < today_str
            if mode_tag == "atc":
                if in_past or hhmm >= self.atc_time:
                    self.last_atc_date = trading_date
                    self.last_event_note = note or f"Đã quét đầu phiên ATC ngày {trading_date} lúc {hhmm} ICT"
                else:
                    self.last_event_note = (
                        note or f"Đã quét thử/trong phiên ATC lúc {hhmm} ICT — lịch tự động vẫn sẽ chạy lúc {self.atc_time}"
                    )
            elif mode_tag == "eod":
                if in_past or hhmm >= self.eod_time:
                    self.last_eod_date = trading_date
                    self.last_event_note = note or f"Đã quét sửa & chốt dữ liệu EOD ngày {trading_date} lúc {hhmm} ICT"
                else:
                    self.last_event_note = (
                        note or f"Đã cập nhật dữ liệu trong phiên lúc {hhmm} ICT — hệ thống vẫn sẽ sửa chốt lúc {self.eod_time}"
                    )
            self._save_state()

    def configure(self, enabled: bool, atc_time: Optional[str] = None, eod_time: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            self.enabled = bool(enabled)
            if atc_time and len(atc_time) == 5 and ":" in atc_time:
                self.atc_time = atc_time
            if eod_time and len(eod_time) == 5 and ":" in eod_time:
                self.eod_time = eod_time
            self.last_event_note = (
                f"Đã BẬT lịch tự động ({self.atc_time} ATC • {self.eod_time} EOD)"
                if self.enabled
                else "Đã TẮT lịch tự động — chỉ quét khi bạn bấm nút"
            )
            self._save_state()
            return self.get_status()

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            now_vn = now_ict()
            hhmm = now_vn.strftime("%H:%M")
            today_str = now_vn.date().isoformat()
            is_weekday = now_vn.weekday() < 5
            if not self.enabled:
                next_run = "Đang tắt"
            elif not is_weekday:
                next_run = f"Thứ 2 tới lúc {self.atc_time} (ATC)"
            elif hhmm < self.atc_time:
                next_run = f"Hôm nay {self.atc_time} ICT (Đầu phiên ATC)"
            elif hhmm < self.eod_time:
                next_run = f"Hôm nay {self.eod_time} ICT (Chốt & sửa EOD)"
            else:
                next_run = f"Phiên kế tiếp {self.atc_time} ICT (ATC)"
            return {
                "enabled": self.enabled,
                "atc_time": self.atc_time,
                "eod_time": self.eod_time,
                "now_ict": now_vn.strftime("%Y-%m-%d %H:%M:%S ICT"),
                "today_ict": today_str,
                "is_weekday": is_weekday,
                "last_atc_date": self.last_atc_date,
                "last_eod_date": self.last_eod_date,
                "running_job": self.running_job,
                "next_run_label": next_run,
                "last_event_note": self.last_event_note,
            }

    def check_and_run_due(self, current_dt: Optional[Any] = None) -> Optional[str]:
        """Execute 14:30 ATC scan or 15:30 EOD repair scan if due on a trading weekday."""
        now_vn = current_dt if current_dt is not None else now_ict()
        if not self.enabled or now_vn.weekday() >= 5:
            return None
        if not self.svc._ready_event.is_set() or self.svc.cleaned is None:
            return None

        hhmm = now_vn.strftime("%H:%M")
        today_str = now_vn.date().isoformat()
        cur_audit = (self.svc.bundle.audit_info if self.svc.bundle else {}) or {}
        is_prov_today = bool(cur_audit.get("is_provisional")) and str(cur_audit.get("latest_trading_date")) == today_str

        atc_end = min(self.eod_time, "15:10")
        job_to_run: Optional[str] = None
        with self._lock:
            if self.running_job is not None:
                return None
            if hhmm >= self.eod_time and (self.last_eod_date != today_str or is_prov_today):
                job_to_run = "eod"
                self.running_job = "eod"
            elif self.atc_time <= hhmm < atc_end and self.last_atc_date != today_str:
                job_to_run = "atc"
                self.running_job = "atc"

        if job_to_run is None:
            return None

        try:
            self.svc.initialize(force_refresh=False, tail_refresh=True, scan_mode=job_to_run)
            d_done = self.svc.cleaned.latest_date if self.svc.cleaned else today_str
            sync_fn = getattr(self.svc, "sync_to_git", None)
            git_note = ""
            if callable(sync_fn):
                g_res = sync_fn(job_to_run)
                if g_res and g_res.get("message"):
                    git_note = f" • {g_res['message']}"
            note = (
                f"Tự động quét đầu phiên ATC ({hhmm} ICT) & vĩ mô M9 ngày {d_done}{git_note}"
                if job_to_run == "atc"
                else f"Tự động sửa & chốt dữ liệu EOD ({hhmm} ICT) ngày {d_done} (Bot không giao dịch){git_note}"
            )
            self.mark_run(job_to_run, today_str, note=note, at_dt=now_vn)
            return job_to_run
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self.last_event_note = f"Lỗi chạy tự động {job_to_run.upper()}: {exc}"
                self._save_state()
            return None
        finally:
            with self._lock:
                self.running_job = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            # Wait briefly after app boot so startup initialization & unit tests finish cleanly first
            while not self._stop_event.wait(10.0):
                self.check_and_run_due()

        self._thread = threading.Thread(target=_loop, name="local-hose-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()


service = ScannerService()
scheduler = LocalMarketScheduler(service)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    service.start_background_init()
    scheduler.start()
    try:
        yield
    finally:
        scheduler.stop()


app = FastAPI(title="HOSE Wyckoff Accumulation & Phase Analyzer", version="1.0.0", lifespan=lifespan)
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/api/status")
def api_status() -> JSONResponse:
    return JSONResponse({
        "ready": service._ready_event.is_set() and service.cleaned is not None,
        "error": service.init_error,
    })


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    html_file = WEB_DIR / "index.html"
    if not html_file.exists():
        raise HTTPException(status_code=500, detail="Frontend web/index.html missing")
    html = html_file.read_text(encoding="utf-8")
    css_file = STATIC_DIR / "styles.css"
    js_file = STATIC_DIR / "app.js"
    css_v = int(css_file.stat().st_mtime) if css_file.exists() else 1
    js_v = int(js_file.stat().st_mtime) if js_file.exists() else 1
    html = (
        html
        .replace("./static/styles.css", f"./static/styles.css?v={css_v}")
        .replace("./static/app.js", f"./static/app.js?v={js_v}")
    )
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


@app.get("/api/overview")
def api_overview() -> JSONResponse:
    return JSONResponse(_sanitize_for_json(service.get_overview()))


@app.get("/api/stocks")
def api_stocks(
    search: str = Query(default=""),
    sector: str = Query(default=""),
    phase: str = Query(default=""),
    cycle: str = Query(default=""),
    bucket: str = Query(default=""),
    min_score: float = Query(default=0.0),
    top15_only: bool = Query(default=False),
    include_disqualified: bool = Query(default=False),
) -> JSONResponse:
    ov = service.get_overview()
    rows = ov["all_stocks"]
    q = search.strip().upper()
    filtered = []
    for r in rows:
        if not include_disqualified and r["disqualified"] and r.get("cycle_stage", 1) == 1:
            continue
        if top15_only and not r.get("in_stage_top15"):
            continue
        if q and q not in r["code"] and q not in str(r["company_name"]).upper():
            continue
        if sector and r["sector"] != sector:
            continue
        if cycle and r.get("primary_cycle", CYCLE_STAGE_1) != cycle:
            continue
        if phase and r.get("cycle_phase", "") != phase and phase not in r["current_phase"]:
            continue
        if bucket and r["action_bucket"] != bucket:
            continue
        eff_score = float(r.get("cycle_score", r["score_total"]))
        if eff_score < min_score:
            continue
        filtered.append(r)
    return JSONResponse(_sanitize_for_json({"count": len(filtered), "stocks": filtered}))


@app.get("/api/stock/{code}")
def api_stock_detail(code: str, lookback: int = Query(default=260, ge=80, le=750)) -> JSONResponse:
    return JSONResponse(_sanitize_for_json(service.get_stock_detail(code, lookback_bars=lookback)))


@app.post("/api/scan")
def api_rescan(req: ScanRequest) -> JSONResponse:
    mode = str(req.mode or "auto").lower().strip()
    if mode not in ("auto", "atc", "eod"):
        raise HTTPException(status_code=400, detail="mode must be one of auto | atc | eod")
    now_vn = now_ict()
    eff_req_mode = mode
    if mode == "auto" and req.refresh:
        is_intraday_live = now_vn.weekday() < 5 and now_vn.strftime("%H:%M") < "15:15"
        eff_req_mode = "auto" if is_intraday_live else "eod"
    service.manual_scan_job = eff_req_mode
    try:
        service.initialize(force_refresh=False, tail_refresh=req.refresh or (eff_req_mode in ("atc", "eod")), scan_mode=eff_req_mode)
        if eff_req_mode in ("atc", "eod"):
            scheduler.mark_run(eff_req_mode, now_vn.date().isoformat(), at_dt=now_vn)
        service.sync_to_git(eff_req_mode)
    finally:
        service.manual_scan_job = None
    return JSONResponse(_sanitize_for_json(service.get_overview()))


@app.post("/api/git-sync")
def api_git_sync() -> JSONResponse:
    """Manually trigger git commit & push of scan outputs and trading bot ledgers."""
    return JSONResponse(_sanitize_for_json(service.sync_to_git("manual")))


@app.get("/api/atc-watchlist")
def api_atc_watchlist() -> JSONResponse:
    return JSONResponse(_sanitize_for_json(service.get_atc_watchlist()))


@app.get("/api/scheduler/status")
def api_scheduler_status() -> JSONResponse:
    cur_audit = (service.bundle.audit_info if service.bundle else {}) or {}
    sched_st = scheduler.get_status()
    if not sched_st.get("running_job") and service.manual_scan_job:
        sched_st["running_job"] = service.manual_scan_job
    return JSONResponse(
        _sanitize_for_json({
            "scheduler": sched_st,
            "is_provisional": bool(cur_audit.get("is_provisional", False)),
            "scan_mode": str(cur_audit.get("scan_mode") or "EOD_FINAL"),
            "scan_timestamp_ict": str(cur_audit.get("scan_timestamp_ict") or ""),
            "session_note_vi": str(cur_audit.get("session_note_vi") or ""),
            "git_sync": service.last_git_sync,
        })
    )


@app.get("/api/live-quotes")
def api_live_quotes() -> JSONResponse:
    """Return lightweight realtime HOSE quotes from SSI iBoard, or lock state during 14:30/15:30 bot runs."""
    active_job = scheduler.running_job or service.manual_scan_job
    now_vn = now_ict()
    hhmm = now_vn.strftime("%H:%M")
    today_str = now_vn.date().isoformat()
    is_weekday = now_vn.weekday() < 5
    cur_audit = (service.bundle.audit_info if service.bundle else {}) or {}
    is_eod_settled = (
        str(cur_audit.get("scan_mode") or "") == "EOD_FINAL"
        and not bool(cur_audit.get("is_provisional", False))
        and str(cur_audit.get("latest_trading_date") or "") == today_str
    )

    if active_job is not None:
        if active_job == "atc":
            reason = "Đang khóa trạng thái (14:30) — Bot quét giao dịch & chạy suy đoán Wyckoff..."
        elif active_job == "eod":
            reason = "Đang khóa trạng thái (15:30) — Bot sửa & chốt đúng số liệu EOD..."
        else:
            reason = "Đang khóa trạng thái — Hệ thống đang quét lại dữ liệu Wyckoff..."
        return JSONResponse(
            _sanitize_for_json({
                "locked": True,
                "running_job": active_job,
                "lock_reason": reason,
                "live_active": False,
                "session_state": "LOCKED",
                "now_ict": now_vn.strftime("%H:%M:%S"),
                "scan_timestamp_ict": str(cur_audit.get("scan_timestamp_ict") or ""),
                "quotes": {},
            })
        )

    if not is_weekday or hhmm < "08:55" or hhmm >= "15:30" or is_eod_settled:
        return JSONResponse(
            _sanitize_for_json({
                "locked": False,
                "running_job": None,
                "live_active": False,
                "eod_settled": is_eod_settled,
                "session_state": "EOD_SETTLED" if is_eod_settled else "CLOSED",
                "now_ict": now_vn.strftime("%H:%M:%S"),
                "scan_timestamp_ict": str(cur_audit.get("scan_timestamp_ict") or ""),
                "quotes": {},
            })
        )

    now_ts = time.time()
    cached = service._live_cache_payload
    if cached is not None and (now_ts - service._live_cache_ts) < 3.0:
        return JSONResponse(_sanitize_for_json(cached))

    try:
        ssi_df = HOSEDataProvider(service.config).fetch_ssi_snapshot()
        avg_vol_map: Dict[str, float] = {}
        with service._lock:
            for code, rec in service.records_by_code.items():
                avg_vol_map[code] = float(getattr(rec, "avg_vol20", 0.0) or 0.0)

        quotes: Dict[str, Dict[str, Any]] = {}
        if ssi_df is not None and not ssi_df.empty:
            for row in ssi_df.itertuples(index=False):
                code = str(getattr(row, "code", "") or "").strip().upper()
                if not code:
                    continue
                ref_raw = float(getattr(row, "refPrice", 0.0) or getattr(row, "priorClosePrice", 0.0) or 0.0)
                matched_raw = float(getattr(row, "matchedPrice", 0.0) or 0.0)
                exp_raw = float(getattr(row, "expectedMatchedPrice", 0.0) or 0.0)
                close_raw = matched_raw if matched_raw > 0 else (exp_raw if exp_raw > 0 else ref_raw)
                if close_raw <= 0:
                    continue
                open_raw = float(getattr(row, "openPrice", 0.0) or 0.0) or close_raw
                high_raw = float(getattr(row, "highest", 0.0) or 0.0) or max(open_raw, close_raw)
                low_raw = float(getattr(row, "lowest", 0.0) or 0.0) or min(open_raw, close_raw)

                p = round(close_raw / 1000.0, 2)
                o = round(open_raw / 1000.0, 2)
                h = round(high_raw / 1000.0, 2)
                l = round(low_raw / 1000.0, 2)
                ref = round(ref_raw / 1000.0, 2) if ref_raw > 0 else p
                chg = round(((close_raw - ref_raw) / ref_raw) * 100.0, 2) if ref_raw > 0 else 0.0
                vol = float(getattr(row, "nmTotalTradedQty", 0.0) or 0.0)
                avg_v = avg_vol_map.get(code, 0.0)
                vr = round(vol / avg_v, 2) if avg_v > 0 else None

                bu = float(getattr(row, "stockBUVol", 0.0) or 0.0)
                sd = float(getattr(row, "stockSDVol", 0.0) or 0.0)
                bu_pct = round((bu / (bu + sd)) * 100.0, 1) if (bu + sd) > 0 else None

                td_raw = str(getattr(row, "tradingDate", "") or "").strip()
                td_iso = f"{td_raw[:4]}-{td_raw[4:6]}-{td_raw[6:8]}" if len(td_raw) == 8 and td_raw.isdigit() else today_str

                quotes[code] = {
                    "p": p,
                    "o": o,
                    "h": h,
                    "l": l,
                    "ref": ref,
                    "chg": chg,
                    "v": vol,
                    "vr": vr,
                    "bu": bu_pct,
                    "s": str(getattr(row, "session", "") or ""),
                    "d": td_iso,
                }

        sess_state = "LUNCH" if "11:31" <= hhmm < "12:59" else "LIVE"
        payload = {
            "locked": False,
            "running_job": None,
            "live_active": True,
            "session_state": sess_state,
            "now_ict": now_vn.strftime("%H:%M:%S"),
            "trading_date": today_str,
            "scan_timestamp_ict": str(cur_audit.get("scan_timestamp_ict") or ""),
            "count": len(quotes),
            "quotes": quotes,
        }
        service._live_cache_ts = now_ts
        service._live_cache_payload = payload
        return JSONResponse(_sanitize_for_json(payload))
    except Exception as exc:  # noqa: BLE001
        return JSONResponse(
            _sanitize_for_json({
                "locked": False,
                "running_job": None,
                "live_active": False,
                "session_state": "ERROR",
                "error": str(exc),
                "now_ict": now_vn.strftime("%H:%M:%S"),
                "quotes": {},
            })
        )


@app.post("/api/scheduler/toggle")
def api_scheduler_toggle(req: SchedulerToggleRequest) -> JSONResponse:
    st = scheduler.configure(enabled=req.enabled, atc_time=req.atc_time, eod_time=req.eod_time)
    return JSONResponse(_sanitize_for_json({"scheduler": st}))


@app.get("/api/backtest")
def api_get_backtest() -> JSONResponse:
    if service.backtest_payload is None:
        return JSONResponse({"available": False})
    return JSONResponse(_sanitize_for_json({"available": True, **service.backtest_payload}))


@app.get("/api/paper-trading")
def api_get_paper_trading() -> JSONResponse:
    return JSONResponse(_sanitize_for_json(service.get_paper_trading()))


@app.post("/api/backtest/run")
def api_run_backtest(req: BacktestRequest) -> JSONResponse:
    data = service.run_backtest(req)
    return JSONResponse(_sanitize_for_json({"available": True, **data}))


@app.get("/api/export/{kind}")
def api_export_csv(kind: str) -> FileResponse:
    if service.cleaned is None:
        service.initialize(False)
    d = service.cleaned.latest_date
    if kind == "top15":
        path = service.config.output_dir / f"hose_top15_{d}.csv"
    elif kind == "full":
        path = service.config.output_dir / f"hose_full_scan_{d}.csv"
    elif kind == "stage2":
        path = service.config.output_dir / f"hose_stage2_top15_{d}.csv"
    elif kind == "stage3":
        path = service.config.output_dir / f"hose_stage3_dist_top15_{d}.csv"
    elif kind == "stage4-blacklist":
        path = service.config.output_dir / f"hose_stage4_blacklist_top15_{d}.csv"
    elif kind == "stage4-watchlist":
        path = service.config.output_dir / f"hose_stage4_late_watchlist_{d}.csv"
    elif kind == "paper-trades":
        path = service.config.base_dir / "paper_trading" / "live_trades.csv"
    elif kind == "paper-actions":
        path = service.config.base_dir / "paper_trading" / "live_actions.csv"
    elif kind == "w1c-trades":
        path = service.config.base_dir / "paper_trading" / "w1c_trades.csv"
    elif kind == "w1c-actions":
        path = service.config.base_dir / "paper_trading" / "w1c_actions.csv"
    elif kind == "atc-buy":
        path = service.config.output_dir / f"hose_atc_buy_{d}.csv"
    else:
        raise HTTPException(status_code=400, detail="Unsupported export kind")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Export file not generated yet")
    return FileResponse(str(path), filename=path.name, media_type="text/csv")


if __name__ == "__main__":
    uvicorn.run("web_app:app", host="127.0.0.1", port=8000, reload=False)
