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
from cycle_and_phase_classifier import (
    CYCLE_STAGE_2,
    CYCLE_STAGE_3,
    CYCLE_STAGE_4,
    classify_cycle_and_phase,
)
from phase_classifier import classify_wyckoff_phase
from risk_engine import evaluate_stock_risk
from scoring_engine import score_stock_candidate
from stage234_analyzers import LABEL_M_A, LABEL_M_B, LABEL_M_C
from structure_detector import detect_all_structures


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
    stage2_horizons: pd.DataFrame = field(default_factory=pd.DataFrame)
    stage2_trailing_compare: pd.DataFrame = field(default_factory=pd.DataFrame)
    stage3_distribution_stats: pd.DataFrame = field(default_factory=pd.DataFrame)
    stage4_markdown_stats: pd.DataFrame = field(default_factory=pd.DataFrame)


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


def _simulate_trailing_exit(
    feat: StockFeatureSeries,
    sig_idx: int,
    rule_kind: str,  # "MA20" | "MA50" | "CHANDELIER"
    config: ScannerConfig,
    max_bars: int = 40,
    hard_stop_pct: float = 0.075,
) -> Optional[Tuple[float, float]]:
    """Simulate a single Stage-2 trade exiting by Trailing Stop (MA20, MA50, or Chandelier HH22-2.5*ATR) under T+2.5.

    Returns (net_ret_pct, profit_giveback_pct) or None if unfilled / insufficient forward bars.
    """
    entry_idx = sig_idx + 1
    if entry_idx + 15 >= len(feat.close) or _is_ceiling_locked(feat, entry_idx):
        return None
    entry_px = float(feat.open[entry_idx]) * (1.0 + config.slippage_per_side)
    if entry_px <= 0:
        return None

    hard_stop = entry_px * (1.0 - hard_stop_pct)
    earliest_sell = entry_idx + 3
    end_idx = min(len(feat.close) - 1, entry_idx + max_bars - 1)
    peak_px = entry_px
    pending_sell = False
    exit_px = float(feat.close[end_idx])

    for k in range(entry_idx, end_idx + 1):
        c_k = float(feat.close[k])
        h_k = float(feat.high[k])
        l_k = float(feat.low[k])
        o_k = float(feat.open[k])
        if h_k > peak_px:
            peak_px = h_k

        atr_k = float(feat.atr14[k]) if not np.isnan(feat.atr14[k]) else c_k * 0.025
        hh22 = float(np.max(feat.high[max(0, k - 21) : k + 1]))
        chand_stop = hh22 - 2.5 * atr_k
        ma20_k = float(feat.ma20[k]) if not np.isnan(feat.ma20[k]) else c_k
        ma50_k = float(feat.ma50[k]) if not np.isnan(feat.ma50[k]) else c_k

        if k < earliest_sell:
            if l_k <= hard_stop:
                pending_sell = True
            continue

        if pending_sell:
            if _is_floor_locked(feat, k):
                continue
            exit_px = o_k
            break

        if l_k <= hard_stop or o_k <= hard_stop:
            if _is_floor_locked(feat, k):
                pending_sell = True
                continue
            exit_px = min(o_k, hard_stop) if o_k <= hard_stop else hard_stop
            break

        trigger_trail = False
        if rule_kind == "MA20" and c_k < ma20_k:
            trigger_trail = True
        elif rule_kind == "MA50" and c_k < ma50_k:
            trigger_trail = True
        elif rule_kind == "CHANDELIER" and c_k <= chand_stop:
            trigger_trail = True

        if trigger_trail:
            if _is_floor_locked(feat, k):
                pending_sell = True
                continue
            exit_px = c_k
            break

    exit_px_net = exit_px * (1.0 - config.slippage_per_side)
    net_ret = ((exit_px_net * (1.0 - config.sell_fee_rate - config.sell_tax_rate)) / (entry_px * (1.0 + config.buy_fee_rate)) - 1.0) * 100.0
    peak_ret = (peak_px / entry_px - 1.0) * 100.0
    giveback = max(0.0, peak_ret - net_ret)
    return float(net_ret), float(giveback)


def _evaluate_stage3_signal(
    feat: StockFeatureSeries,
    sig_idx: int,
    box_resistance: float,
    config: ScannerConfig,
) -> Optional[Dict[str, float]]:
    """Measure Stage-3 Distribution warning outcome: True Positive (-10%/-15% in 15-30d), False Positive (+10% in 20d), Avoided DD."""
    entry_idx = sig_idx + 1
    if entry_idx + 30 >= len(feat.close):
        return None
    ref_close = float(feat.close[sig_idx])
    if ref_close <= 0:
        return None

    low_15 = float(np.min(feat.low[entry_idx : entry_idx + 15]))
    low_30 = float(np.min(feat.low[entry_idx : entry_idx + 30]))
    high_20 = float(np.max(feat.high[entry_idx : entry_idx + 20]))
    end_30_close = float(feat.close[entry_idx + 29])

    max_drop_15 = (low_15 / ref_close - 1.0) * 100.0
    max_drop_30 = (low_30 / ref_close - 1.0) * 100.0
    max_gain_20 = (high_20 / ref_close - 1.0) * 100.0
    ret_30 = (end_30_close / ref_close - 1.0) * 100.0

    tp_10 = 1.0 if (max_drop_30 <= -10.0) else 0.0
    tp_15 = 1.0 if (max_drop_30 <= -15.0) else 0.0
    fp_break = 1.0 if (max_gain_20 >= 10.0 and max(feat.close[entry_idx : entry_idx + 20]) > box_resistance * 1.01) else 0.0
    # Avoided drawdown if cutting position at sig+1 open vs holding 30d trough
    avoided_dd = max(0.0, -max_drop_30 - (config.sell_fee_rate + config.sell_tax_rate + config.slippage_per_side) * 100.0)
    return {
        "tp_10": tp_10,
        "tp_15": tp_15,
        "fp_break": fp_break,
        "max_drop_15": max_drop_15,
        "max_drop_30": max_drop_30,
        "ret_30": ret_30,
        "avoided_dd": avoided_dd,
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
    """Run causal walk-forward backtest across all 4 Wyckoff Stages with HOSE OOS splits."""
    vni_dates = cleaned.vnindex_df["date"].astype(str).tolist()
    if len(vni_dates) < 280:
        raise RuntimeError("Insufficient VN-Index history for out-of-sample backtest.")

    eval_indices = list(range(250, len(vni_dates) - max_horizon - 2, rebalance_step))
    split_idx = eval_indices[len(eval_indices) // 2]
    split_date = vni_dates[split_idx]

    snapshots: List[Tuple[str, str, str, StockFeatureSeries, int, float, str]] = []
    stage2_snaps: List[Tuple[StockFeatureSeries, int, float, str]] = []
    stage3_snaps: List[Tuple[StockFeatureSeries, int, float, float]] = []
    stage4_blacklist_snaps: List[Tuple[StockFeatureSeries, int, float]] = []
    stage4_watch_snaps: List[Tuple[StockFeatureSeries, int, float]] = []

    for v_idx in eval_indices:
        sig_date = vni_dates[v_idx]
        period = "IN_SAMPLE" if sig_date < split_date else "OUT_OF_SAMPLE"
        mkt_ctx = compute_market_context(sig_date, cleaned, features, listed_only=False)
        regime = mkt_ctx.vnindex_regime

        high_cands: List[Tuple[StockFeatureSeries, int, float, str]] = []
        ctrl_cands: List[Tuple[StockFeatureSeries, int, float, str]] = []
        s2_day: List[Tuple[StockFeatureSeries, int, float, str]] = []
        s3_day: List[Tuple[StockFeatureSeries, int, float, float]] = []
        s4_bl_day: List[Tuple[StockFeatureSeries, int, float]] = []
        s4_w_day: List[Tuple[StockFeatureSeries, int, float]] = []

        for code, feat in features.items():
            s_idx = feat.date_to_idx.get(sig_date)
            if s_idx is None or s_idx < 220:
                continue
            if np.isnan(feat.val_ma20[s_idx]) or feat.val_ma20[s_idx] < config.min_adtv20_vnd:
                continue
            if feat.zero_vol_20[s_idx] > config.max_zero_vol_days_20:
                continue

            meta = cleaned.stock_meta.get(code)
            structures = detect_all_structures(feat, s_idx, config)
            cycle = classify_cycle_and_phase(feat, s_idx, structures=structures)
            base = structures.accum_base
            wy = cycle.wyckoff
            risk = evaluate_stock_risk(
                feat, meta, base, wy, mkt_ctx, s_idx, config, check_events_and_admin=False
            )
            sc = score_stock_candidate(feat, meta, base, wy, risk, mkt_ctx, s_idx, config)

            # Stage 1 Accumulation candidates vs control
            if not risk.disqualified and wy.is_pre_breakout and sc.score_total >= 65.0:
                tag = "HIGH_80+" if sc.score_total >= 80.0 else "PRE_BO_65_79"
                high_cands.append((feat, s_idx, sc.score_total, tag))
            elif not risk.disqualified and sc.score_total < 50.0:
                ctrl_cands.append((feat, s_idx, sc.score_total, "CONTROL_<50"))

            # Stage 2 Markup continuation signals
            mk = cycle.markup
            if mk.active and mk.score_total >= 65.0 and mk.markup_label in (LABEL_M_A, LABEL_M_B, LABEL_M_C):
                s2_day.append((feat, s_idx, mk.score_total, mk.markup_label))

            # Stage 3 Distribution warning signals
            d3 = cycle.distribution_v4
            if (d3.active or cycle.primary_cycle == CYCLE_STAGE_3) and d3.risk_score >= 65.0:
                s3_day.append((feat, s_idx, d3.risk_score, d3.resistance_level))

            # Stage 4 Blacklist vs Late Markdown Watchlist
            md4 = cycle.markdown
            if (md4.active or cycle.primary_cycle == CYCLE_STAGE_4) and md4.risk_score >= 70.0:
                s4_bl_day.append((feat, s_idx, md4.risk_score))
            if md4.active and md4.exhaustion_score >= 70.0:
                s4_w_day.append((feat, s_idx, md4.exhaustion_score))

        high_cands.sort(key=lambda x: x[2], reverse=True)
        for feat, s_idx, score, tag in high_cands[:5]:
            snapshots.append((sig_date, period, regime, feat, s_idx, score, tag))
            snapshots.append((sig_date, period, regime, feat, s_idx, score, "ALL_QUALIFIED_65+"))

        if ctrl_cands:
            ctrl_cands.sort(key=lambda x: x[0].code)
            step_c = max(1, len(ctrl_cands) // 5)
            for feat, s_idx, score, tag in ctrl_cands[::step_c][:5]:
                snapshots.append((sig_date, period, regime, feat, s_idx, score, tag))

        s2_day.sort(key=lambda x: x[2], reverse=True)
        stage2_snaps.extend(s2_day[:5])
        s3_day.sort(key=lambda x: x[2], reverse=True)
        stage3_snaps.extend(s3_day[:5])
        s4_bl_day.sort(key=lambda x: x[2], reverse=True)
        stage4_blacklist_snaps.extend(s4_bl_day[:5])
        s4_w_day.sort(key=lambda x: x[2], reverse=True)
        stage4_watch_snaps.extend(s4_w_day[:5])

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

    # 6. Stage 2 Markup 10/20/40d +10%/+15% Targets & Trailing Stop Comparison
    s2_horizon_rows = []
    for h_len in (10, 20, 40):
        for tgt_pct, tgt_lbl in [(0.10, "+10%"), (0.15, "+15%")]:
            sub_t = []
            for feat, s_idx, score, lbl in stage2_snaps:
                tr, _ = _simulate_single_trade(
                    feat, s_idx, lbl, "MARKUP", "OUT_OF_SAMPLE", score,
                    target_pct=tgt_pct, stop_pct=0.07, max_horizon=h_len, config=config,
                )
                if tr is not None:
                    sub_t.append(tr.__dict__)
            sdf = pd.DataFrame(sub_t)
            sm = _summarize_trades(sdf)
            s2_horizon_rows.append({
                "horizon": f"{h_len} phiên",
                "target": tgt_lbl,
                "trades": sm["trades"],
                "target_hit_rate_pct": sm["target_hit_rate_pct"],
                "win_rate_pct": sm["win_rate_pct"],
                "avg_net_ret_pct": sm["avg_net_ret_pct"],
                "profit_factor": sm["profit_factor"],
            })
    stage2_horizons = pd.DataFrame(s2_horizon_rows)

    s2_trail_rows = []
    for rk, r_label in [("MA20", "Đóng cửa < MA20"), ("MA50", "Đóng cửa < MA50"), ("CHANDELIER", "Chandelier (HH22 - 2.5*ATR)")]:
        res_list = [r for feat, s_idx, _, _ in stage2_snaps if (r := _simulate_trailing_exit(feat, s_idx, rk, config)) is not None]
        if res_list:
            rets = np.array([x[0] for x in res_list], dtype=np.float64)
            gbs = np.array([x[1] for x in res_list], dtype=np.float64)
            gw = float(np.sum(rets[rets > 0]))
            gl = float(np.abs(np.sum(rets[rets <= 0])))
            s2_trail_rows.append({
                "rule": r_label,
                "trades": len(res_list),
                "win_rate_pct": round(float(np.mean(rets > 0) * 100.0), 1),
                "avg_net_ret_pct": round(float(np.mean(rets)), 2),
                "profit_factor": round(gw / gl if gl > 1e-9 else (99.0 if gw > 0 else 0.0), 2),
                "avg_profit_giveback_pct": round(float(np.mean(gbs)), 2),
            })
    stage2_trailing_compare = pd.DataFrame(s2_trail_rows)

    # 7. Stage 3 Distribution Verification (True Positive >=10%/15% drop in 15-30d, False Positive, Avoided Drawdown)
    s3_rows = []
    for min_r_sc, grp_lbl in [(65.0, "Cảnh báo Phân phối >=65đ"), (80.0, "Cảnh báo Đỏ Phân phối >=80đ")]:
        evals = [
            ev
            for feat, s_idx, r_sc, res_px in stage3_snaps
            if r_sc >= min_r_sc and (ev := _evaluate_stage3_signal(feat, s_idx, res_px, config)) is not None
        ]
        if evals:
            edf = pd.DataFrame(evals)
            s3_rows.append({
                "group": grp_lbl,
                "signals": len(edf),
                "true_pos_10pct_pct": round(float(edf["tp_10"].mean() * 100.0), 1),
                "true_pos_15pct_pct": round(float(edf["tp_15"].mean() * 100.0), 1),
                "false_pos_break_pct": round(float(edf["fp_break"].mean() * 100.0), 1),
                "avg_max_drop_30d_pct": round(float(edf["max_drop_30"].mean()), 2),
                "avg_avoided_dd_pct": round(float(edf["avoided_dd"].mean()), 2),
            })
    stage3_distribution_stats = pd.DataFrame(s3_rows)

    # 8. Stage 4 Markdown Blacklist Lower-Low Continuation & Late-Markdown Exhaustion Transition
    s4_rows = []
    for min_md, grp_lbl in [(70.0, "Blacklist Đè giá >=70đ"), (80.0, "Blacklist Nghiêm ngặt >=80đ")]:
        ll10, ll20, blind_rets = [], [], []
        for feat, s_idx, md_sc in stage4_blacklist_snaps:
            if md_sc < min_md or s_idx + 21 >= len(feat.close):
                continue
            ref_low = float(feat.low[s_idx])
            ll10.append(1.0 if float(np.min(feat.low[s_idx + 1 : s_idx + 11])) < ref_low else 0.0)
            ll20.append(1.0 if float(np.min(feat.low[s_idx + 1 : s_idx + 21])) < ref_low else 0.0)
            tr, _ = _simulate_single_trade(
                feat, s_idx, "BLACKLIST", "MARKDOWN", "OUT_OF_SAMPLE", md_sc,
                target_pct=0.07, stop_pct=0.07, max_horizon=20, config=config,
            )
            if tr is not None:
                blind_rets.append(tr.net_ret_pct)
        if ll10:
            s4_rows.append({
                "group": grp_lbl,
                "signals": len(ll10),
                "lower_low_10d_pct": round(float(np.mean(ll10) * 100.0), 1),
                "lower_low_20d_pct": round(float(np.mean(ll20) * 100.0), 1),
                "blind_catch_avg_ret_pct": round(float(np.mean(blind_rets)) if blind_rets else 0.0, 2),
                "stabilize_30_60d_pct": None,
            })

    if stage4_watch_snaps:
        stab_ok = []
        for feat, s_idx, _ex_sc in stage4_watch_snaps:
            if s_idx + 45 >= len(feat.close):
                continue
            end_w = min(len(feat.close), s_idx + 60)
            sig_low = float(feat.low[s_idx])
            fwd_min = float(np.min(feat.low[s_idx + 1 : end_w]))
            fwd_close = float(feat.close[end_w - 1])
            ma20_end = float(feat.ma20[end_w - 1]) if not np.isnan(feat.ma20[end_w - 1]) else fwd_close
            no_deep_new_low = fwd_min >= sig_low * 0.90
            base_stabilized = fwd_close >= sig_low * 1.02 or fwd_close >= ma20_end * 0.99
            stab_ok.append(1.0 if (no_deep_new_low and base_stabilized) else 0.0)
        if stab_ok:
            s4_rows.append({
                "group": "Watchlist Kiệt sức >=70đ (chuyển Phase A)",
                "signals": len(stab_ok),
                "lower_low_10d_pct": None,
                "lower_low_20d_pct": None,
                "blind_catch_avg_ret_pct": None,
                "stabilize_30_60d_pct": round(float(np.mean(stab_ok) * 100.0), 1),
            })
    stage4_markdown_stats = pd.DataFrame(s4_rows)

    return BacktestSummary(
        overall_table=overall_table,
        horizon_table=horizon_table,
        regime_table=regime_table,
        period_table=period_table,
        sensitivity_table=sensitivity_table,
        unfilled_stats={**unfilled_counts, "split_date": split_date},
        trades_df=trades_df,
        stage2_horizons=stage2_horizons,
        stage2_trailing_compare=stage2_trailing_compare,
        stage3_distribution_stats=stage3_distribution_stats,
        stage4_markdown_stats=stage4_markdown_stats,
    )
