"""Point-in-time out-of-sample HOSE backtesting engine with Vietnam T+2.5, +/-7% limit, and liquidity simulation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from accumulation_detector import detect_accumulation_base
from config import DEFAULT_CONFIG, ScannerConfig
from data_cleaning import CleanedMarketData
from indicator_engine import MarketContext, StockFeatureSeries, compute_market_context
from phase_classifier import classify_wyckoff_phase
from risk_engine import evaluate_stock_risk
from scoring_engine import score_stock_candidate


@dataclass
class SimulatedTrade:
    """Single simulated HOSE trade record respecting T+2.5 and +/-7% limits."""

    signal_date: str
    entry_date: str
    code: str
    group: str            # HIGH_SCORE_80, PRE_BREAKOUT_65, CONTROL_LOW
    regime: str           # UPTREND, SIDEWAYS, DOWNTREND
    period: str           # IN_SAMPLE, OUT_OF_SAMPLE
    score: float
    entry_price: float
    exit_date: str
    exit_price: float
    exit_reason: str      # TARGET, STOP, HORIZON_CLOSE, FLOOR_DELAYED_STOP
    holding_bars: int
    gross_ret_pct: float
    net_ret_pct: float
    hit_target_5d: bool
    hit_target_10d: bool
    hit_target_20d: bool
    floor_delayed: bool


@dataclass
class BacktestSummary:
    """Aggregated backtest statistics across groups, horizons, regimes, and sensitivity thresholds."""

    overall_table: pd.DataFrame
    horizon_table: pd.DataFrame
    regime_table: pd.DataFrame
    period_table: pd.DataFrame
    sensitivity_table: pd.DataFrame
    unfilled_stats: Dict[str, Any]
    trades_df: pd.DataFrame


def _is_ceiling_locked(feat: StockFeatureSeries, bar_idx: int) -> bool:
    """Check if stock is locked at HOSE ceiling price or has zero volume."""
    if feat.volume[bar_idx] <= 0:
        return True
    ceil_p = feat.ceiling[bar_idx]
    if np.isnan(ceil_p) or ceil_p <= 0:
        return False
    return bool(feat.raw_open[bar_idx] >= ceil_p * 0.998 and feat.raw_low[bar_idx] >= ceil_p * 0.998)


def _is_floor_locked(feat: StockFeatureSeries, bar_idx: int) -> bool:
    """Check if stock is locked at HOSE floor price (unable to sell)."""
    if feat.volume[bar_idx] <= 0:
        return True
    floor_p = feat.floor[bar_idx]
    if np.isnan(floor_p) or floor_p <= 0:
        return False
    return bool(feat.raw_open[bar_idx] <= floor_p * 1.002 and feat.raw_high[bar_idx] <= floor_p * 1.002)


def _simulate_single_trade(
    feat: StockFeatureSeries,
    sig_idx: int,
    group: str,
    regime: str,
    period: str,
    score: float,
    target_pct: float,
    stop_pct: float,
    max_horizon: int,
    config: ScannerConfig,
) -> Tuple[Optional[SimulatedTrade], str]:
    """Simulate entering at sig_idx + 1 open and holding up to max_horizon bars under HOSE rules."""
    entry_idx = sig_idx + 1
    if entry_idx + max_horizon >= len(feat.close):
        return None, "insufficient_forward_bars"

    if _is_ceiling_locked(feat, entry_idx):
        return None, "unfilled_ceiling_or_zero_vol"

    # Entry execution using adjusted open + slippage
    entry_px = float(feat.open[entry_idx]) * (1.0 + config.slippage_per_side)
    if entry_px <= 0:
        return None, "invalid_entry_price"

    target_px = entry_px * (1.0 + target_pct)
    stop_px = entry_px * (1.0 - stop_pct)

    # Vietnam T+2.5 settlement: shares bought on T0 (entry_idx) settle T+2 afternoon;
    # full-session stop/target execution begins at T+3 (entry_idx + 3).
    earliest_sell_idx = entry_idx + 3

    exit_idx = entry_idx + max_horizon - 1
    exit_px = float(feat.close[exit_idx])
    exit_reason = "HORIZON_CLOSE"
    floor_delayed = False
    pending_forced_stop = False

    hit_5 = False
    hit_10 = False
    hit_20 = False

    # First check raw forward target hits at 5, 10, 20 before stop
    for offset in range(max_horizon):
        k = entry_idx + offset
        bar_h = float(feat.high[k])
        bar_l = float(feat.low[k])
        bar_o = float(feat.open[k])
        bar_c = float(feat.close[k])

        if k < earliest_sell_idx:
            # Cannot sell during T+2 settlement lock; record if target touched or stop breached
            if bar_l <= stop_px:
                pending_forced_stop = True
            continue

        # Exitable day (k >= earliest_sell_idx)
        if pending_forced_stop:
            if _is_floor_locked(feat, k):
                floor_delayed = True
                continue
            exit_idx = k
            exit_px = min(bar_o, stop_px) if bar_o <= stop_px else bar_o
            exit_reason = "FLOOR_DELAYED_STOP" if floor_delayed else "STOP"
            break

        # Conservative intraday ordering: check stop before target if both in same bar
        if bar_o <= stop_px or bar_l <= stop_px:
            if _is_floor_locked(feat, k):
                pending_forced_stop = True
                floor_delayed = True
                continue
            exit_idx = k
            exit_px = bar_o if bar_o <= stop_px else stop_px
            exit_reason = "STOP"
            break

        if bar_h >= target_px:
            if _is_ceiling_locked(feat, k):
                # Actually seller CAN sell at ceiling!
                pass
            exit_idx = k
            exit_px = max(bar_o, target_px) if bar_o >= target_px else target_px
            exit_reason = "TARGET"
            if offset < 5:
                hit_5 = hit_10 = hit_20 = True
            elif offset < 10:
                hit_10 = hit_20 = True
            else:
                hit_20 = True
            break

        # Also check positive finish markers if target was hit on exit
        if offset == max_horizon - 1:
            exit_idx = k
            exit_px = bar_c
            exit_reason = "HORIZON_CLOSE"

    # Apply sell slippage & fees
    if exit_reason == "HORIZON_CLOSE" and _is_floor_locked(feat, exit_idx):
        # Delay close until next non-floor bar if possible
        for m in range(exit_idx + 1, min(len(feat.close), exit_idx + 5)):
            if not _is_floor_locked(feat, m):
                exit_idx = m
                exit_px = float(feat.open[m])
                floor_delayed = True
                break

    exit_px_net = exit_px * (1.0 - config.slippage_per_side)
    gross_ret = (exit_px / entry_px - 1.0) * 100.0
    net_ret = ((exit_px_net * (1.0 - config.sell_fee_rate - config.sell_tax_rate)) / (entry_px * (1.0 + config.buy_fee_rate)) - 1.0) * 100.0

    # Fallback horizon breakout evaluation (did net gain >= target_pct/2 at horizon if didn't stop?)
    return (
        SimulatedTrade(
            signal_date=str(feat.dates[sig_idx]),
            entry_date=str(feat.dates[entry_idx]),
            code=feat.code,
            group=group,
            regime=regime,
            period=period,
            score=score,
            entry_price=round(entry_px, 2),
            exit_date=str(feat.dates[exit_idx]),
            exit_price=round(exit_px, 2),
            exit_reason=exit_reason,
            holding_bars=int(exit_idx - entry_idx + 1),
            gross_ret_pct=round(gross_ret, 2),
            net_ret_pct=round(net_ret, 2),
            hit_target_5d=hit_5,
            hit_target_10d=hit_10,
            hit_target_20d=hit_20,
            floor_delayed=floor_delayed,
        ),
        "filled",
    )


def _summarize_trades(df: pd.DataFrame) -> Dict[str, Any]:
    """Compute realistic performance & risk metrics from simulated trade log."""
    if df.empty:
        return {
            "trades": 0,
            "win_rate_pct": 0.0,
            "target_hit_rate_pct": 0.0,
            "avg_net_ret_pct": 0.0,
            "median_net_ret_pct": 0.0,
            "profit_factor": 0.0,
            "win_loss_ratio": 0.0,
            "max_drawdown_pct": 0.0,
            "hit_5d_pct": 0.0,
            "hit_10d_pct": 0.0,
            "hit_20d_pct": 0.0,
        }
    rets = df["net_ret_pct"].to_numpy(dtype=np.float64)
    wins = rets[rets > 0]
    losses = rets[rets <= 0]
    win_rate = float(np.mean(rets > 0) * 100.0)
    target_rate = float(np.mean(df["exit_reason"] == "TARGET") * 100.0)
    avg_ret = float(np.mean(rets))
    med_ret = float(np.median(rets))
    gross_win = float(np.sum(wins)) if len(wins) else 0.0
    gross_loss = float(np.abs(np.sum(losses))) if len(losses) else 0.0
    pf = (gross_win / gross_loss) if gross_loss > 1e-9 else (99.0 if gross_win > 0 else 0.0)
    avg_win = float(np.mean(wins)) if len(wins) else 0.0
    avg_loss = float(np.abs(np.mean(losses))) if len(losses) else 0.0
    wl_ratio = (avg_win / avg_loss) if avg_loss > 1e-9 else 0.0

    # Portfolio-style date-grouped equal-weight equity curve for drawdown
    by_date = df.groupby("signal_date", sort=True)["net_ret_pct"].mean().to_numpy() / 100.0
    # Assume max 5 concurrent slots (20% allocation per weekly cohort) for realistic portfolio DD
    equity = np.cumprod(1.0 + by_date * 0.25)
    peaks = np.maximum.accumulate(equity)
    dd = (equity / peaks - 1.0) * 100.0
    max_dd = float(np.min(dd)) if len(dd) else 0.0

    return {
        "trades": int(len(df)),
        "win_rate_pct": round(win_rate, 1),
        "target_hit_rate_pct": round(target_rate, 1),
        "avg_net_ret_pct": round(avg_ret, 2),
        "median_net_ret_pct": round(med_ret, 2),
        "profit_factor": round(pf, 2),
        "win_loss_ratio": round(wl_ratio, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "hit_5d_pct": round(float(np.mean(df["hit_target_5d"]) * 100.0), 1),
        "hit_10d_pct": round(float(np.mean(df["hit_target_10d"]) * 100.0), 1),
        "hit_20d_pct": round(float(np.mean(df["hit_target_20d"]) * 100.0), 1),
    }


def run_out_of_sample_backtest(
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    config: ScannerConfig = DEFAULT_CONFIG,
    rebalance_step: int = 5,
    primary_target: float = 0.07,
    primary_stop: float = 0.05,
    max_horizon: int = 20,
) -> BacktestSummary:
    """Run causal walk-forward backtest across HOSE universe with OOS split & sensitivity grid."""
    vni_dates = cleaned.vnindex_df["date"].astype(str).tolist()
    if len(vni_dates) < 280:
        raise RuntimeError("Insufficient VN-Index history for out-of-sample backtest.")

    # Start after bar 250 so MA200 + 200d high/low + 120d base are warm; stop 22 bars before end
    eval_indices = list(range(250, len(vni_dates) - max_horizon - 2, rebalance_step))
    split_idx = eval_indices[len(eval_indices) // 2]
    split_date = vni_dates[split_idx]

    # Collect raw candidate snapshots at each rebalance date once (fast reuse for sensitivity grid!)
    snapshots: List[Tuple[str, str, str, StockFeatureSeries, int, float, str]] = []
    # (sig_date, period, regime, feat, stock_idx, score, group_tag)

    for v_idx in eval_indices:
        sig_date = vni_dates[v_idx]
        period = "IN_SAMPLE" if sig_date < split_date else "OUT_OF_SAMPLE"
        mkt_ctx = compute_market_context(sig_date, cleaned, features, listed_only=False)
        regime = mkt_ctx.vnindex_regime

        high_cands: List[Tuple[StockFeatureSeries, int, float, str]] = []
        ctrl_cands: List[Tuple[StockFeatureSeries, int, float, str]] = []

        for code, feat in features.items():
            s_idx = feat.date_to_idx.get(sig_date)
            if s_idx is None or s_idx < 220:
                continue
            # Require minimum liquidity before evaluating
            if np.isnan(feat.val_ma20[s_idx]) or feat.val_ma20[s_idx] < config.min_adtv20_vnd:
                continue
            if feat.zero_vol_20[s_idx] > config.max_zero_vol_days_20:
                continue

            meta = cleaned.stock_meta.get(code)
            base = detect_accumulation_base(feat, s_idx, config)
            wy = classify_wyckoff_phase(feat, base, s_idx)
            risk = evaluate_stock_risk(
                feat, meta, base, wy, mkt_ctx, s_idx, config, check_events_and_admin=False
            )
            sc = score_stock_candidate(feat, meta, base, wy, risk, mkt_ctx, s_idx, config)

            if not risk.disqualified and wy.is_pre_breakout and sc.score_total >= 65.0:
                tag = "HIGH_80+" if sc.score_total >= 80.0 else "PRE_BO_65_79"
                high_cands.append((feat, s_idx, sc.score_total, tag))
            elif not risk.disqualified and sc.score_total < 50.0:
                ctrl_cands.append((feat, s_idx, sc.score_total, "CONTROL_<50"))

        # Cap top 5 high-score candidates per date to mimic realistic portfolio capacity
        high_cands.sort(key=lambda x: x[2], reverse=True)
        for feat, s_idx, score, tag in high_cands[:5]:
            snapshots.append((sig_date, period, regime, feat, s_idx, score, tag))
            if tag == "HIGH_80+":
                snapshots.append((sig_date, period, regime, feat, s_idx, score, "ALL_QUALIFIED_65+"))
            else:
                snapshots.append((sig_date, period, regime, feat, s_idx, score, "ALL_QUALIFIED_65+"))

        # Deterministic evenly spaced control sample up to 5 per date on same dates/regimes
        if ctrl_cands:
            ctrl_cands.sort(key=lambda x: x[0].code)
            step_c = max(1, len(ctrl_cands) // 5)
            for feat, s_idx, score, tag in ctrl_cands[::step_c][:5]:
                snapshots.append((sig_date, period, regime, feat, s_idx, score, tag))

    # Run primary target/stop simulation
    trades: List[SimulatedTrade] = []
    unfilled_counts: Dict[str, int] = {"filled": 0, "unfilled_ceiling_or_zero_vol": 0, "other": 0}
    for sig_date, period, regime, feat, s_idx, score, tag in snapshots:
        tr, status = _simulate_single_trade(
            feat, s_idx, tag, regime, period, score,
            target_pct=primary_target,
            stop_pct=primary_stop,
            max_horizon=max_horizon,
            config=config,
        )
        if tag != "ALL_QUALIFIED_65+":
            unfilled_counts[status if status in unfilled_counts else "other"] += 1
        if tr is not None:
            trades.append(tr)

    trades_df = pd.DataFrame([t.__dict__ for t in trades])
    if trades_df.empty:
        return BacktestSummary(
            overall_table=pd.DataFrame(),
            horizon_table=pd.DataFrame(),
            regime_table=pd.DataFrame(),
            period_table=pd.DataFrame(),
            sensitivity_table=pd.DataFrame(),
            unfilled_stats=unfilled_counts,
            trades_df=trades_df,
        )

    # 1. Overall comparison table by group
    overall_rows = []
    for grp in ["HIGH_80+", "PRE_BO_65_79", "ALL_QUALIFIED_65+", "CONTROL_<50"]:
        sub = trades_df[trades_df["group"] == grp]
        row = {"group": grp, **_summarize_trades(sub)}
        overall_rows.append(row)
    overall_table = pd.DataFrame(overall_rows)

    # 2. Horizon table (5, 10, 20 sessions)
    horizon_rows = []
    for grp in ["ALL_QUALIFIED_65+", "HIGH_80+", "CONTROL_<50"]:
        sub = trades_df[trades_df["group"] == grp]
        if sub.empty:
            continue
        for h_label, col in [("5 phiên", "hit_target_5d"), ("10 phiên", "hit_target_10d"), ("20 phiên", "hit_target_20d")]:
            horizon_rows.append({
                "group": grp,
                "horizon": h_label,
                "trades": len(sub),
                "breakout_success_pct": round(float(np.mean(sub[col]) * 100.0), 1),
            })
    horizon_table = pd.DataFrame(horizon_rows)

    # 3. Regime breakdown
    regime_rows = []
    for grp in ["ALL_QUALIFIED_65+", "CONTROL_<50"]:
        for reg in ["UPTREND", "SIDEWAYS", "DOWNTREND"]:
            sub = trades_df[(trades_df["group"] == grp) & (trades_df["regime"] == reg)]
            regime_rows.append({"group": grp, "regime": reg, **_summarize_trades(sub)})
    regime_table = pd.DataFrame(regime_rows)

    # 4. In-Sample vs Out-of-Sample stability
    period_rows = []
    for grp in ["ALL_QUALIFIED_65+", "CONTROL_<50"]:
        for per in ["IN_SAMPLE", "OUT_OF_SAMPLE"]:
            sub = trades_df[(trades_df["group"] == grp) & (trades_df["period"] == per)]
            period_rows.append({"group": grp, "period": per, "split_date": split_date, **_summarize_trades(sub)})
    period_table = pd.DataFrame(period_rows)

    # 5. Sensitivity grid across target/stop thresholds (on ALL_QUALIFIED_65+ vs CONTROL_<50)
    sens_rows = []
    param_grid = [(0.05, 0.04), (0.07, 0.05), (0.10, 0.06), (0.12, 0.07)]
    for tgt, stp in param_grid:
        for grp_target in ["ALL_QUALIFIED_65+", "CONTROL_<50"]:
            g_trades = []
            for sig_date, period, regime, feat, s_idx, score, tag in snapshots:
                if tag != grp_target:
                    continue
                tr, _ = _simulate_single_trade(
                    feat, s_idx, tag, regime, period, score,
                    target_pct=tgt, stop_pct=stp, max_horizon=max_horizon, config=config,
                )
                if tr is not None:
                    g_trades.append(tr.__dict__)
            gdf = pd.DataFrame(g_trades)
            summ = _summarize_trades(gdf)
            sens_rows.append({
                "target_pct": f"+{tgt*100:.0f}%",
                "stop_pct": f"-{stp*100:.0f}%",
                "group": grp_target,
                **summ,
            })
    sensitivity_table = pd.DataFrame(sens_rows)

    return BacktestSummary(
        overall_table=overall_table,
        horizon_table=horizon_table,
        regime_table=regime_table,
        period_table=period_table,
        sensitivity_table=sensitivity_table,
        unfilled_stats={**unfilled_counts, "split_date": split_date},
        trades_df=trades_df,
    )
