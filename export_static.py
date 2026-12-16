"""Static site exporter generating a zero-backend GitHub Pages / Cloudflare Pages bundle."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
from pathlib import Path

from backtesting import BacktestSummary, run_out_of_sample_backtest
from config import DEFAULT_CONFIG
from web_app import ScannerService, _sanitize_for_json

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
DEFAULT_OUT_DIR = BASE_DIR / "site"


def _write_compact_json(path: Path, payload: object) -> None:
    clean = _sanitize_for_json(payload)
    path.write_text(json.dumps(clean, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def export_static_site(
    out_dir: Path = DEFAULT_OUT_DIR,
    lookback_bars: int = 400,
    run_backtest_if_missing: bool = True,
    force_backtest: bool = False,
) -> dict:
    """Export static HTML/JS/CSS + JSON/CSV payloads for all evaluated HOSE stocks."""
    svc = ScannerService(DEFAULT_CONFIG)
    svc.initialize(force_refresh=False)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "data" / "stocks").mkdir(parents=True, exist_ok=True)

    # Copy static assets (CSS, app.js, lightweight-charts.js)
    shutil.copytree(WEB_DIR / "static", out_dir / "static")

    # Build static index.html enabling WQ_STATIC_MODE = true & cache-busting asset/data version
    build_v = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d%H%M%S")
    html_src = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    html_static = (
        html_src
        .replace(
            "window.WQ_STATIC_MODE = false; window.WQ_BUILD_VERSION = \"\";",
            f"window.WQ_STATIC_MODE = true; window.WQ_BUILD_VERSION = \"{build_v}\";",
        )
        .replace("./static/styles.css", f"./static/styles.css?v={build_v}")
        .replace("./static/lightweight-charts.js", f"./static/lightweight-charts.js?v={build_v}")
        .replace("./static/app.js", f"./static/app.js?v={build_v}")
    )
    (out_dir / "index.html").write_text(html_static, encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    # Export overview.json
    overview = svc.get_overview()
    _write_compact_json(out_dir / "data" / "overview.json", overview)

    # Export backtest.json (run if requested or absent)
    if force_backtest or (run_backtest_if_missing and svc.backtest_payload is None):
        bt_summary: BacktestSummary = run_out_of_sample_backtest(svc.cleaned, svc.features, svc.config)
        bt_payload = {
            "available": True,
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
            "equity_curves": svc._compute_equity_curves(bt_summary.trades_df),
            "params": {"target_pct": 0.07, "stop_pct": 0.05, "max_horizon": 20},
        }
    elif svc.backtest_payload is not None:
        bt_payload = {"available": True, **svc.backtest_payload}
    else:
        bt_payload = {"available": False}

    _write_compact_json(out_dir / "data" / "backtest.json", bt_payload)

    # Export paper_trading.json (live persistent ledger + 90-session shadow simulation)
    paper_payload = svc.get_paper_trading()
    _write_compact_json(out_dir / "data" / "paper_trading.json", paper_payload)

    # Export per-stock chart & Wyckoff detail JSONs (400 bars each)
    exported_stocks = 0
    for code in svc.records_by_code:
        detail = svc.get_stock_detail(code, lookback_bars=lookback_bars)
        _write_compact_json(out_dir / "data" / "stocks" / f"{code}.json", detail)
        exported_stocks += 1

    # Copy latest CSV exports so CSV download buttons work on GitHub Pages
    scan_date = svc.cleaned.latest_date
    top15_csv = svc.config.output_dir / f"hose_top15_{scan_date}.csv"
    full_csv = svc.config.output_dir / f"hose_full_scan_{scan_date}.csv"
    paper_trades_csv = svc.config.base_dir / "paper_trading" / "live_trades.csv"
    paper_actions_csv = svc.config.base_dir / "paper_trading" / "live_actions.csv"
    if top15_csv.exists():
        shutil.copy2(top15_csv, out_dir / "data" / "top15.csv")
    if full_csv.exists():
        shutil.copy2(full_csv, out_dir / "data" / "full_scan.csv")
    if paper_trades_csv.exists():
        shutil.copy2(paper_trades_csv, out_dir / "data" / "paper_trades.csv")
    if paper_actions_csv.exists():
        shutil.copy2(paper_actions_csv, out_dir / "data" / "paper_actions.csv")
    for w1c_name in ("w1c_trades.csv", "w1c_actions.csv"):
        w1c_csv = svc.config.base_dir / "paper_trading" / w1c_name
        if w1c_csv.exists():
            shutil.copy2(w1c_csv, out_dir / "data" / w1c_name)
    for slug, fn_prefix in [
        ("stage2", "hose_stage2_top15"),
        ("stage3", "hose_stage3_dist_top15"),
        ("stage4_blacklist", "hose_stage4_blacklist_top15"),
        ("stage4_watchlist", "hose_stage4_late_watchlist"),
    ]:
        p_extra = svc.config.output_dir / f"{fn_prefix}_{scan_date}.csv"
        if p_extra.exists():
            shutil.copy2(p_extra, out_dir / "data" / f"{slug}.csv")

    total_mb = sum(f.stat().st_size for f in out_dir.rglob("*") if f.is_file()) / (1024 * 1024)
    return {
        "output_dir": str(out_dir),
        "scan_date": scan_date,
        "exported_stocks": exported_stocks,
        "lookback_bars": lookback_bars,
        "backtest_included": bool(bt_payload.get("available")),
        "total_size_mb": round(total_mb, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export HOSE Wyckoff Dashboard as a static site")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output folder (default: ./site)")
    parser.add_argument("--lookback", type=int, default=400, help="Candles per stock JSON (default: 400)")
    parser.add_argument("--force-backtest", action="store_true", help="Re-run OOS backtest before exporting")
    args = parser.parse_args()

    res = export_static_site(
        out_dir=args.out_dir,
        lookback_bars=args.lookback,
        force_backtest=args.force_backtest,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
