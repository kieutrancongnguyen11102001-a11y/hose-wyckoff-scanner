"""Automated CLI entrypoint for daily HOSE Wyckoff accumulation scanning and backtesting."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import List, Optional

import pandas as pd

from accumulation_detector import detect_accumulation_base
from backtesting import BacktestSummary, run_out_of_sample_backtest
from config import DEFAULT_CONFIG, ScannerConfig
from data_cleaning import clean_market_data
from data_provider import HOSEDataProvider
from indicator_engine import build_feature_universe, compute_market_context
from macro_provider import build_macro_m9_map
from phase_classifier import LABEL_F, classify_wyckoff_phase, is_bearish_invalid_wyckoff
from report_generator import (
    CandidateRecord,
    generate_markdown_report,
    save_daily_snapshots_and_diff,
)
from risk_engine import evaluate_stock_risk
from scoring_engine import score_stock_candidate
from paper_trader import build_paper_trading_payload


def run_pipeline(
    force_refresh: bool = False,
    run_backtest: bool = True,
    target_date: Optional[str] = None,
    config: ScannerConfig = DEFAULT_CONFIG,
) -> dict:
    """Execute full HOSE Wyckoff pipeline: ingest -> clean -> indicators -> Wyckoff -> score -> backtest -> report."""
    provider = HOSEDataProvider(config)
    bundle = provider.load_all_data(force_refresh=force_refresh)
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

        base = detect_accumulation_base(feat, idx, config)
        wy = classify_wyckoff_phase(feat, base, idx)
        risk = evaluate_stock_risk(feat, meta, base, wy, market_ctx, idx, config, check_events_and_admin=True)
        score = score_stock_candidate(feat, meta, base, wy, risk, market_ctx, idx, config)
        all_records.append(CandidateRecord(feat, meta, base, wy, risk, score, idx))

    # Filter and rank TOP 15 late-base (Part 1 Phase C/D) & Re-Accumulation (Part 2 Phase D) candidates
    qualifying = [
        rec
        for rec in all_records
        if not rec.risk.disqualified
        and not is_bearish_invalid_wyckoff(rec.wyckoff)
        and rec.wyckoff.stage_label != LABEL_F
        and rec.wyckoff.current_phase != "Phase E (Re-Accum)"
        and rec.score.score_total >= config.min_qualifying_score
        and rec.wyckoff.phase_e.status != "E_CONFIRMED_EXTENDED"
        and rec.score.proximity_to_resistance_pct >= -4.5
    ]

    qualifying.sort(
        key=lambda r: (
            r.wyckoff.is_pre_breakout,
            r.risk.expected_rr >= 1.25,
            r.score.score_total,
        ),
        reverse=True,
    )
    top15_records = qualifying[: config.top_n_output]

    all_records.sort(key=lambda r: (not r.risk.disqualified, r.wyckoff.is_pre_breakout, r.score.score_total), reverse=True)
    full_df = pd.DataFrame([r.to_flat_row() for r in all_records])
    top15_df = pd.DataFrame([r.to_top15_row() for r in top15_records])

    snapshot_paths = save_daily_snapshots_and_diff(full_df, top15_df, scan_date, config)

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
    )

    vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= scan_date]
    macro_by_date = build_macro_m9_map(vni_dates, cache_dir=config.cache_dir)

    paper_payload = build_paper_trading_payload(
        cleaned,
        features,
        config=config,
        force_recompute_shadow=True,
        macro_by_date=macro_by_date,
    )

    return {
        "scan_date": scan_date,
        "evaluated_count": len(all_records),
        "qualifying_count": len(qualifying),
        "top15_codes": [r.score.code for r in top15_records],
        "report_path": str(report_path),
        "snapshot_paths": snapshot_paths,
        "market_regime": market_ctx.vnindex_regime,
        "macro_latest": macro_by_date.get(scan_date, {}),
        "paper_live_summary": paper_payload["live"]["summary"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="HOSE Wyckoff Accumulation & Pre-Breakout Scanner")
    parser.add_argument("--refresh", action="store_true", help="Force full re-download from APIs instead of incremental cache")
    parser.add_argument("--skip-backtest", action="store_true", help="Skip historical out-of-sample backtest")
    parser.add_argument("--date", type=str, default=None, help="Historical point-in-time scan date (YYYY-MM-DD)")
    args = parser.parse_args()

    result = run_pipeline(
        force_refresh=args.refresh,
        run_backtest=not args.skip_backtest,
        target_date=args.date,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
