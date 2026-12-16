"""Automated CLI entrypoint for daily HOSE Wyckoff accumulation scanning and backtesting."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import List, Optional

import pandas as pd

from atc_screener import build_atc_buy_watchlist
from accumulation_detector import detect_all_structures
from backtesting import BacktestSummary, run_out_of_sample_backtest
from config import DEFAULT_CONFIG, ScannerConfig
from cycle_and_phase_classifier import classify_cycle_and_phase
from data_cleaning import clean_market_data
from data_provider import HOSEDataProvider
from indicator_engine import build_feature_universe, compute_market_context
from macro_provider import build_macro_m9_map
from report_generator import (
    CandidateRecord,
    generate_markdown_report,
    save_daily_snapshots_and_diff,
    select_stage_rankings,
)
from risk_engine import evaluate_stock_risk
from scoring_engine import score_all_stages, score_stock_candidate
from paper_trader import build_paper_trading_payload
from wyckoff_v3 import build_market_distribution_map


def run_pipeline(
    force_refresh: bool = False,
    run_backtest: bool = True,
    target_date: Optional[str] = None,
    config: ScannerConfig = DEFAULT_CONFIG,
    scan_mode: str = "auto",
) -> dict:
    """Execute full HOSE Wyckoff pipeline supporting 'atc' (14:30 provisional) & 'eod' (15:30 settled repair)."""
    provider = HOSEDataProvider(config)
    bundle = provider.load_all_data(
        force_refresh=force_refresh,
        tail_refresh=(scan_mode in ("atc", "eod")),
        scan_mode=scan_mode,
    )
    cleaned = clean_market_data(bundle, config)
    features = build_feature_universe(cleaned)

    scan_date = target_date or cleaned.latest_date
    if target_date and target_date != cleaned.latest_date:
        cleaned.latest_date = target_date

    market_ctx = compute_market_context(scan_date, cleaned, features, listed_only=True)

    all_records: List[CandidateRecord] = []
    for code, feat in features.items():
        meta = cleaned.stock_meta.get(code)
        if meta is None or not meta.is_listed:
            continue
        idx = feat.date_to_idx.get(scan_date)
        if idx is None or idx < 220:
            continue

        structures = detect_all_structures(feat, idx, config)
        cycle = classify_cycle_and_phase(feat, idx, structures=structures)
        base = structures.accum_base
        wy = cycle.wyckoff
        risk = evaluate_stock_risk(feat, meta, base, wy, market_ctx, idx, config, check_events_and_admin=True)
        score = score_stock_candidate(feat, meta, base, wy, risk, market_ctx, idx, config)
        st_scores = score_all_stages(cycle, score)
        all_records.append(CandidateRecord(feat, meta, base, wy, risk, score, idx, cycle_cls=cycle, stage_scores=st_scores))

    rankings = select_stage_rankings(all_records, config)
    qualifying = rankings["stage1_qualifying"]
    top15_records = rankings["stage1_top15"]

    all_records.sort(key=lambda r: (not r.risk.disqualified, r.wyckoff.is_pre_breakout, r.score.score_total), reverse=True)
    full_df = pd.DataFrame([r.to_flat_row() for r in all_records])
    top15_df = pd.DataFrame([r.to_top15_row() for r in top15_records])

    stage_dfs = {
        "stage2_top15": pd.DataFrame([r.to_stage2_top15_row() for r in rankings["stage2_top15"]]),
        "stage3_dist_top15": pd.DataFrame([r.to_stage3_top15_row() for r in rankings["stage3_top15"]]),
        "stage4_blacklist_top15": pd.DataFrame([r.to_stage4_top15_row() for r in rankings["stage4_blacklist_top15"]]),
        "stage4_late_watchlist": pd.DataFrame([r.to_stage4_watchlist_row() for r in rankings["stage4_watchlist_top10"]]),
    }

    snapshot_paths = save_daily_snapshots_and_diff(full_df, top15_df, scan_date, config, stage_dfs=stage_dfs)

    bt_summary: Optional[BacktestSummary] = None
    if run_backtest:
        bt_summary = run_out_of_sample_backtest(cleaned, features, config)
        bt_out_json = config.output_dir / f"backtest_summary_{scan_date}.json"
        bt_out_trades = config.output_dir / f"backtest_trades_{scan_date}.csv"
        bt_summary.trades_df.to_csv(bt_out_trades, index=False, encoding="utf-8-sig")
        bt_out_json.write_text(
            json.dumps(
                {
                    "unfilled_stats": bt_summary.unfilled_stats,
                    "overall": bt_summary.overall_table.to_dict("records"),
                    "horizons": bt_summary.horizon_table.to_dict("records"),
                    "regimes": bt_summary.regime_table.to_dict("records"),
                    "periods": bt_summary.period_table.to_dict("records"),
                    "sensitivity": bt_summary.sensitivity_table.to_dict("records"),
                    "stage2_horizons": bt_summary.stage2_horizons.to_dict("records"),
                    "stage2_trailing": bt_summary.stage2_trailing_compare.to_dict("records"),
                    "stage3_dist": bt_summary.stage3_distribution_stats.to_dict("records"),
                    "stage4_markdown": bt_summary.stage4_markdown_stats.to_dict("records"),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    report_path = generate_markdown_report(
        records=all_records,
        top15_records=top15_records,
        cleaned=cleaned,
        market_ctx=market_ctx,
        backtest_summary=bt_summary,
        audit_info=bundle.audit_info,
        snapshot_paths=snapshot_paths,
        config=config,
        stage_rankings=rankings,
    )

    vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= scan_date]
    eff_session_mode = str(bundle.audit_info.get("scan_mode") or "EOD_FINAL")
    is_prov_cli = bool(bundle.audit_info.get("is_provisional", False))
    macro_by_date = build_macro_m9_map(
        vni_dates,
        cache_dir=config.cache_dir,
        force_refresh_latest=(scan_mode in ("atc", "eod") or bool(force_refresh) or eff_session_mode in ("ATC_INTRADAY", "INTRADAY_WAIT_ATC")),
    )
    if eff_session_mode == "ATC_INTRADAY":
        paper_mode = "ATC_PROVISIONAL"
    elif is_prov_cli or eff_session_mode == "INTRADAY_WAIT_ATC":
        paper_mode = "INTRADAY_WAIT_ATC"
    else:
        paper_mode = "EOD_FINAL"

    paper_payload = build_paper_trading_payload(
        cleaned,
        features,
        config=config,
        force_recompute_shadow=True,
        macro_by_date=macro_by_date,
        session_mode=paper_mode,
    )
    mkt_dist_map = build_market_distribution_map(cleaned.vnindex_df)
    atc_watchlist = build_atc_buy_watchlist(
        cleaned=cleaned,
        records=all_records,
        market_ctx=market_ctx,
        audit_info=bundle.audit_info,
        macro_latest=macro_by_date.get(scan_date),
        mkt_dist_latest=mkt_dist_map.get(scan_date),
        paper_live=paper_payload.get("live"),
        config=config,
    )

    return {
        "scan_date": scan_date,
        "scan_mode": eff_session_mode,
        "is_provisional": bool(bundle.audit_info.get("is_provisional", False)),
        "scan_timestamp_ict": str(bundle.audit_info.get("scan_timestamp_ict") or ""),
        "evaluated_count": len(all_records),
        "qualifying_count": len(qualifying),
        "atc_buy_ready_count": atc_watchlist["buy_ready_count"],
        "atc_buy_ready_codes": [x["code"] for x in atc_watchlist["buy_ready"]],
        "top15_codes": [r.score.code for r in top15_records],
        "stage2_top15_codes": [r.score.code for r in rankings["stage2_top15"]],
        "stage3_top15_codes": [r.score.code for r in rankings["stage3_top15"]],
        "stage4_blacklist_codes": [r.score.code for r in rankings["stage4_blacklist_top15"]],
        "stage4_watchlist_codes": [r.score.code for r in rankings["stage4_watchlist_top10"]],
        "cycle_breadth": rankings["cycle_breadth"],
        "report_path": str(report_path),
        "snapshot_paths": snapshot_paths,
        "market_regime": market_ctx.vnindex_regime,
        "macro_latest": macro_by_date.get(scan_date, {}),
        "paper_live_summary": paper_payload["live"]["summary"],
        "paper_w1c_candidate_summary": {
            k: v for k, v in ((paper_payload.get("candidate") or {}).get("live", {}).get("summary", {}) or {}).items()
            if k not in ("nav_curve", "vni_curve")
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="HOSE Wyckoff Accumulation & Pre-Breakout Scanner")
    parser.add_argument("--refresh", action="store_true", help="Force full re-download from APIs instead of incremental cache")
    parser.add_argument("--skip-backtest", action="store_true", help="Skip historical out-of-sample backtest")
    parser.add_argument("--date", type=str, default=None, help="Historical point-in-time scan date (YYYY-MM-DD)")
    parser.add_argument("--mode", choices=["auto", "atc", "eod"], default="auto", help="Session mode: atc (14:30 provisional) | eod (15:30 settled repair) | auto")
    args = parser.parse_args()

    result = run_pipeline(
        force_refresh=args.refresh,
        run_backtest=not args.skip_backtest,
        target_date=args.date,
        scan_mode=args.mode,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
