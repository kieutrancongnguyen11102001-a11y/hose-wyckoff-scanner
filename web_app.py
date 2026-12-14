"""FastAPI web server powering the HOSE Wyckoff Accumulation & Phase Chart Dashboard."""

from __future__ import annotations

from contextlib import asynccontextmanager
import json
import math
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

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
from data_provider import HOSEDataProvider, MarketDataBundle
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

    def initialize(self, force_refresh: bool = False, tail_refresh: bool = False) -> None:
        """Load cached or fresh HOSE data and compute latest scan state."""
        with self._lock:
            provider = HOSEDataProvider(self.config)
            bundle = provider.load_all_data(force_refresh=force_refresh, tail_refresh=tail_refresh)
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

            # Save latest scan snapshots cleanly if not yet archived for today
            full_df = pd.DataFrame([r.to_flat_row() for r in all_records])
            top15_df = pd.DataFrame([r.to_top15_row() for r in top15])
            stage_dfs = {
                "stage2_top15": pd.DataFrame([r.to_stage2_top15_row() for r in rankings["stage2_top15"]]),
                "stage3_dist_top15": pd.DataFrame([r.to_stage3_top15_row() for r in rankings["stage3_top15"]]),
                "stage4_blacklist_top15": pd.DataFrame([r.to_stage4_top15_row() for r in rankings["stage4_blacklist_top15"]]),
                "stage4_late_watchlist": pd.DataFrame([r.to_stage4_watchlist_row() for r in rankings["stage4_watchlist_top10"]]),
            }
            snap_paths = save_daily_snapshots_and_diff(full_df, top15_df, scan_date, self.config, stage_dfs=stage_dfs)

            # Load existing backtest summary & trades if present on disk
            self._load_cached_backtest(scan_date)
            self.paper_trading_payload = build_paper_trading_payload(cleaned, features, self.config)
            if not (self.config.output_dir / f"hose_wyckoff_report_{scan_date}.md").exists():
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
            mkt_dist_map = build_market_distribution_map(self.cleaned.vnindex_df)
            cur_dist = mkt_dist_map.get(ctx.date, {})
            macro_map = build_macro_m9_map(vni_dates, cache_dir=self.config.cache_dir)
            cur_macro = macro_map.get(ctx.date, {})

            sr = self.stage_rankings or {}
            top15_stage_codes = {
                1: top15_codes,
                2: {r.score.code for r in sr.get("stage2_top15", [])},
                3: {r.score.code for r in sr.get("stage3_top15", [])},
                4: {r.score.code for r in sr.get("stage4_blacklist_top15", [])} | {r.score.code for r in sr.get("stage4_watchlist_top10", [])},
            }

            return {
                "audit": self.bundle.audit_info,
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


service = ScannerService()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    service.start_background_init()
    yield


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
    return HTMLResponse(html_file.read_text(encoding="utf-8"))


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
    service.initialize(force_refresh=False, tail_refresh=req.refresh)
    return JSONResponse(_sanitize_for_json(service.get_overview()))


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
    else:
        raise HTTPException(status_code=400, detail="Unsupported export kind")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Export file not generated yet")
    return FileResponse(str(path), filename=path.name, media_type="text/csv")


if __name__ == "__main__":
    uvicorn.run("web_app:app", host="127.0.0.1", port=8000, reload=False)
