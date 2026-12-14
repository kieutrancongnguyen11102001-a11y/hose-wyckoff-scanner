"""Automated end-of-day (EOD) paper-trading simulator & persistent live portfolio ledger for HOSE."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from accumulation_detector import detect_accumulation_base
from config import DEFAULT_CONFIG, ScannerConfig
from data_cleaning import CleanedMarketData
from indicator_engine import MarketContext, StockFeatureSeries, compute_market_context
from macro_provider import build_macro_m9_map
from phase_classifier import LABEL_E, classify_wyckoff_phase
from risk_engine import RiskAssessment, evaluate_stock_risk
from scoring_engine import StockScoreResult, score_stock_candidate


@dataclass
class PaperTradingRules:
    """Deterministic entry, exit, sizing, and HOSE execution rules for automated EOD paper trading."""

    initial_capital_vnd: float = 1_000_000_000.0  # 1 billion VND
    max_positions: int = 5
    max_positions_sideways: int = 3               # Cap to 3 slots (60% NAV) during SIDEWAYS
    max_weight_normal: float = 0.20               # 20% NAV per position in UPTREND/SIDEWAYS
    max_weight_downtrend: float = 0.15            # 15% NAV per position in DOWNTREND
    max_positions_downtrend: int = 0              # Lock 0 new slots (100% cash switch) in FastBear/DOWNTREND
    fast_bear_vni_ret_5d: float = -2.0
    fast_bear_breadth_ma20: float = 35.0
    min_score_normal: float = 70.0
    min_score_downtrend: float = 74.0
    min_expected_rr: float = 1.75
    require_pos_resilience_always: bool = True
    min_close_pos: float = 0.40
    min_dist_to_res_pct: float = -1.5
    max_dist_to_res_pct: float = 6.0
    breakout_min_vol_ratio: float = 1.30
    min_target_pct: float = 0.07                  # At least +7% target
    max_stop_loss_pct: float = 0.075              # Hard cap stop at -7.5% below entry
    trailing_trigger_pct: float = 0.065           # Activate trailing stop after +6.5% peak gain
    trailing_drawdown_pct: float = 0.060          # Exit if pulls back 6.0% from peak (pre-TP)
    trailing_drawdown_after_tp_pct: float = 0.065 # Relax trailing to 6.5% on remaining 50% after TP
    trailing_profit_floor_pct: float = 0.015      # Raise stop to +1.5% profit floor once peak >= +6.5%
    fail_fast_bars: int = 5                       # Cut early at T+5 if never >= +1% and < -3% below MA20
    fail_fast_max_peak_pct: float = 1.0
    fail_fast_max_ret_pct: float = -3.0
    early_time_stop_bars: int = 10                # Exit weak laggards after 10 sessions if < -2.5% & < MA20
    early_time_stop_max_ret_pct: float = -2.5
    time_stop_bars: int = 25                      # Exit stagnant positions after 25 sessions if < +2%
    time_stop_min_ret_pct: float = 2.0
    min_hold_bars_t_plus: int = 3                 # Respect Vietnam T+2.5 (earliest EOD sell at T+3)
    cooldown_bars: int = 5                        # Avoid re-buying same stock for 5 sessions after exit
    lot_size: int = 100                           # HOSE board lot = 100 shares
    partial_tp_ratio: float = 0.50                # Realize 50% at Target, let 50% ride Trailing Stop
    move_stop_to_breakeven_after_tp: bool = True  # Raise stop to entry price after 50% partial TP
    rotation_min_new_score: float = 80.0          # Allow rotating weak slot when a >= 80 candidate appears
    rotation_score_gap: float = 7.0               # New candidate must outscore held laggard by >= 7 pts
    enable_macro_m9: bool = True                  # Method M9: cap to 1 slot & +4 score when >=2/3 VN macro stressors active
    macro_m9_max_positions: int = 1
    macro_m9_score_bonus: float = 4.0


DEFAULT_PAPER_RULES = PaperTradingRules()


@dataclass
class OpenPosition:
    """Active paper-traded position currently held in portfolio."""

    code: str
    sector: str
    entry_date: str
    entry_adj_price: float
    entry_raw_price: float
    shares: int
    cost_basis_vnd: float
    entry_fee_vnd: float
    entry_score: float
    entry_phase: str
    entry_reason: str
    stop_price: float
    target_price: float
    peak_adj_price: float
    trailing_active: bool
    bars_held: int
    earliest_sell_bar_left: int
    current_adj_price: float
    current_raw_price: float
    current_score: float
    current_phase: str
    unrealized_pnl_vnd: float
    unrealized_pnl_pct: float
    last_updated: str
    partial_tp_taken: bool = False
    pending_sell: bool = False
    pending_sell_reason: str = ""
    slot_weight: float = 1.0


@dataclass
class ClosedTrade:
    """Completed round-trip simulated paper trade."""

    code: str
    sector: str
    entry_date: str
    exit_date: str
    entry_adj_price: float
    exit_adj_price: float
    entry_raw_price: float
    exit_raw_price: float
    shares: int
    entry_score: float
    entry_phase: str
    entry_reason: str
    exit_reason: str
    bars_held: int
    net_pnl_vnd: float
    net_pnl_pct: float
    is_win: bool


@dataclass
class TradeActionLog:
    """Chronological buy/sell execution log entry."""

    date: str
    action: str          # BUY, SELL
    code: str
    price: float
    raw_price: float
    shares: int
    value_vnd: float
    fee_vnd: float
    score: float
    phase: str
    reason: str
    pnl_pct: Optional[float] = None


def _is_eod_ceiling_locked(feat: StockFeatureSeries, idx: int) -> bool:
    if feat.volume[idx] <= 0:
        return True
    ceil_p = feat.ceiling[idx]
    if np.isnan(ceil_p) or ceil_p <= 0:
        return False
    return bool(feat.raw_close[idx] >= ceil_p * 0.998 and feat.raw_low[idx] >= ceil_p * 0.998)


def _is_eod_floor_locked(feat: StockFeatureSeries, idx: int) -> bool:
    if feat.volume[idx] <= 0:
        return True
    floor_p = feat.floor[idx]
    if np.isnan(floor_p) or floor_p <= 0:
        return False
    return bool(feat.raw_close[idx] <= floor_p * 1.002 and feat.raw_high[idx] <= floor_p * 1.002)


def _evaluate_buy_signal(
    feat: StockFeatureSeries,
    wy_phase_e_status: str,
    is_pre_breakout: bool,
    has_trigger_footprint: bool,
    risk: RiskAssessment,
    score: StockScoreResult,
    mkt_ctx: MarketContext,
    idx: int,
    rules: PaperTradingRules,
    score_bonus: float = 0.0,
) -> Tuple[bool, str]:
    """Check whether ticker satisfies strict automated EOD entry criteria."""
    if risk.disqualified:
        return False, ""
    is_phase_d_or_early_bo = (score.current_phase == "Phase D" and is_pre_breakout) or (
        wy_phase_e_status == "E_EARLY_BREAKOUT" and score.proximity_to_resistance_pct >= rules.min_dist_to_res_pct
    )
    if not is_phase_d_or_early_bo:
        return False, ""
    if not has_trigger_footprint:
        return False, ""

    is_down = mkt_ctx.vnindex_regime == "DOWNTREND"
    min_sc = (rules.min_score_downtrend if is_down else rules.min_score_normal) + score_bonus
    if score.score_total < min_sc:
        return False, ""
    if risk.down_market_resilience <= 0.0 and (is_down or rules.require_pos_resilience_always):
        return False, ""
    if is_down:
        sec_stat = mkt_ctx.sector_stats.get(score.sector)
        if sec_stat is None or sec_stat.avg_ret_20d <= mkt_ctx.vnindex_ret_20d:
            return False, ""

    if risk.expected_rr < rules.min_expected_rr:
        return False, ""
    if not (rules.min_dist_to_res_pct <= score.proximity_to_resistance_pct <= rules.max_dist_to_res_pct):
        return False, ""
    # Require >= 1.3x volume confirmation if stock has already nudged slightly above resistance (KC < 0%)
    if score.proximity_to_resistance_pct < 0.0:
        vr = float(feat.vol_ratio20[idx]) if not np.isnan(feat.vol_ratio20[idx]) else 0.0
        if vr < rules.breakout_min_vol_ratio:
            return False, ""
    if feat.close_pos[idx] < rules.min_close_pos:
        return False, ""
    if _is_eod_ceiling_locked(feat, idx):
        return False, ""

    reason = (
        f"Điểm {score.score_total:.1f} ({score.current_phase}), cách KC {score.proximity_to_resistance_pct:+.1f}%, "
        f"R/R {risk.expected_rr:.2f}x, RS chịu thị trường {risk.down_market_resilience:+.2f}%"
    )
    return True, reason


def _step_day_portfolio(
    ledger: Dict[str, Any],
    date_str: str,
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    config: ScannerConfig,
    rules: PaperTradingRules,
    listed_only: bool = True,
    macro_by_date: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Advance paper-trading ledger by exactly one trading session (EOD close pricing)."""
    if ledger.get("last_processed_date") and date_str <= str(ledger["last_processed_date"]):
        return ledger

    mkt_ctx = compute_market_context(date_str, cleaned, features, listed_only=listed_only)

    # 1. Evaluate every eligible ticker once for this session (strictly causal at date_str)
    eval_map: Dict[str, Tuple[StockFeatureSeries, int, Any, Any, RiskAssessment, StockScoreResult]] = {}
    for code, feat in features.items():
        meta = cleaned.stock_meta.get(code)
        if listed_only and (meta is None or not meta.is_listed):
            continue
        idx = feat.date_to_idx.get(date_str)
        if idx is None or idx < 220:
            continue
        base = detect_accumulation_base(feat, idx, config)
        wy = classify_wyckoff_phase(feat, base, idx)
        risk = evaluate_stock_risk(
            feat, meta, base, wy, mkt_ctx, idx, config, check_events_and_admin=listed_only
        )
        sc = score_stock_candidate(feat, meta, base, wy, risk, mkt_ctx, idx, config)
        eval_map[code] = (feat, idx, base, wy, risk, sc)

    cash = float(ledger["cash_vnd"])
    open_positions: List[Dict[str, Any]] = list(ledger.get("open_positions", []))
    closed_trades: List[Dict[str, Any]] = list(ledger.get("closed_trades", []))
    action_log: List[Dict[str, Any]] = list(ledger.get("action_log", []))
    cooldowns: Dict[str, int] = {k: max(0, int(v) - 1) for k, v in ledger.get("cooldowns", {}).items() if int(v) > 1}

    # 2. Update existing positions & check automated EOD SELL rules (respecting T+2.5 and floor lock)
    surviving_positions: List[Dict[str, Any]] = []
    for pos in open_positions:
        code = pos["code"]
        ev = eval_map.get(code)
        if ev is None:
            # Keep if bar missing on this date (e.g. halted/missing)
            surviving_positions.append(pos)
            continue

        feat, idx, base, wy, risk, sc = ev
        cur_adj = float(feat.close[idx])
        cur_raw = float(feat.raw_close[idx])
        pos["bars_held"] = int(pos["bars_held"]) + 1
        pos["earliest_sell_bar_left"] = max(0, rules.min_hold_bars_t_plus - pos["bars_held"])
        pos["current_adj_price"] = round(cur_adj, 2)
        pos["current_raw_price"] = round(cur_raw, 2)
        pos["current_score"] = sc.score_total
        pos["current_phase"] = wy.current_phase
        pos["last_updated"] = date_str

        if cur_adj > float(pos["peak_adj_price"]):
            pos["peak_adj_price"] = round(cur_adj, 2)

        entry_adj = float(pos["entry_adj_price"])
        cur_gross_ret = (cur_adj / entry_adj - 1.0) if entry_adj > 0 else 0.0
        peak_ret = (float(pos["peak_adj_price"]) / entry_adj - 1.0) if entry_adj > 0 else 0.0
        if peak_ret >= rules.trailing_trigger_pct:
            pos["trailing_active"] = True
            if not pos.get("partial_tp_taken", False):
                pos["stop_price"] = round(
                    max(float(pos["stop_price"]), entry_adj * (1.0 + rules.trailing_profit_floor_pct)),
                    2,
                )

        # Mark-to-market unrealized P&L (net of estimated exit fee/tax)
        gross_val_vnd = float(pos["shares"]) * cur_adj * 1000.0
        est_exit_fee = gross_val_vnd * (config.sell_fee_rate + config.sell_tax_rate)
        pos["unrealized_pnl_vnd"] = round(gross_val_vnd - est_exit_fee - float(pos["cost_basis_vnd"]), 0)
        pos["unrealized_pnl_pct"] = round(
            (pos["unrealized_pnl_vnd"] / max(float(pos["cost_basis_vnd"]), 1.0)) * 100.0, 2
        )

        trail_dd = (
            rules.trailing_drawdown_after_tp_pct
            if pos.get("partial_tp_taken", False)
            else rules.trailing_drawdown_pct
        )

        # Evaluate protective / full exit triggers once T+2.5 is settled
        full_exit_reason = ""
        if pos["bars_held"] >= rules.min_hold_bars_t_plus:
            if pos.get("pending_sell"):
                base_r = str(pos.get("pending_sell_reason") or "Lệnh chờ bán từ phiên kẹt sàn")
                full_exit_reason = f"{base_r} (Khớp sau phiên kẹt sàn)"
            elif cur_adj <= float(pos["stop_price"]):
                full_exit_reason = f"CẮT LỖ KỶ LUẬT (Thủng {cur_adj:.2f} <= {pos['stop_price']:.2f})"
            elif pos["trailing_active"] and cur_adj <= float(pos["peak_adj_price"]) * (1.0 - trail_dd):
                full_exit_reason = f"CHỐT LÃI TRAILING STOP (Chỉnh >{trail_dd*100:.1f}% từ đỉnh {pos['peak_adj_price']:.2f})"
            elif (
                (wy.stage_label == LABEL_E or wy.phase_c.breakdown_hazard or sc.score_total < 48.0)
                and cur_gross_ret < rules.trailing_trigger_pct
            ):
                full_exit_reason = f"VÔ HIỆU HÓA WYCKOFF ({wy.current_phase}, điểm tụt còn {sc.score_total:.1f})"
            elif (
                pos["bars_held"] >= rules.fail_fast_bars
                and (peak_ret * 100.0) < rules.fail_fast_max_peak_pct
                and (cur_gross_ret * 100.0) < rules.fail_fast_max_ret_pct
                and (not np.isnan(feat.ma20[idx]) and cur_adj < float(feat.ma20[idx]))
            ):
                full_exit_reason = (
                    f"CẮT SỚM T+{pos['bars_held']} (Chưa từng xanh +1%, lỗ {cur_gross_ret*100:+.1f}% dưới MA20)"
                )
            elif (
                pos["bars_held"] >= rules.early_time_stop_bars
                and (cur_gross_ret * 100.0) < rules.early_time_stop_max_ret_pct
                and (not np.isnan(feat.ma20[idx]) and cur_adj < float(feat.ma20[idx]))
            ):
                full_exit_reason = (
                    f"CƠ CẤU SỚM (Nắm {pos['bars_held']}p lỗ {cur_gross_ret*100:+.1f}% dưới MA20)"
                )
            elif pos["bars_held"] >= rules.time_stop_bars and (cur_gross_ret * 100.0) < rules.time_stop_min_ret_pct:
                full_exit_reason = f"CƠ CẤU VỐN (Nắm {pos['bars_held']} phiên chậm tiến triển {cur_gross_ret*100:+.1f}%)"

        is_floor_locked = _is_eod_floor_locked(feat, idx)

        if full_exit_reason and is_floor_locked:
            # Store pending_sell flag so a minor dead-cat bounce next session won't cancel the exit
            if not pos.get("pending_sell"):
                pos["pending_sell"] = True
                pos["pending_sell_reason"] = full_exit_reason
            surviving_positions.append(pos)
            continue

        # Check partial 50% profit-taking at Target (only if not exiting in full & not floor-locked)
        if (
            not full_exit_reason
            and pos["bars_held"] >= rules.min_hold_bars_t_plus
            and not is_floor_locked
            and cur_adj >= float(pos["target_price"])
            and not pos.get("partial_tp_taken", False)
        ):
            total_shares = int(pos["shares"])
            half_shares = (int(total_shares * rules.partial_tp_ratio) // rules.lot_size) * rules.lot_size
            rem_shares = total_shares - half_shares
            if half_shares >= rules.lot_size and rem_shares >= rules.lot_size:
                sell_ratio = half_shares / float(total_shares)
                sell_cost_basis = float(pos["cost_basis_vnd"]) * sell_ratio
                rem_cost_basis = float(pos["cost_basis_vnd"]) - sell_cost_basis

                part_gross = half_shares * cur_adj * 1000.0
                part_fee = part_gross * (config.sell_fee_rate + config.sell_tax_rate)
                part_net = part_gross - part_fee
                part_pnl_vnd = part_net - sell_cost_basis
                part_pnl_pct = (part_pnl_vnd / max(sell_cost_basis, 1.0)) * 100.0
                cash += part_net

                part_reason = (
                    f"CHỐT LỜI 50% TARGET (Đạt {cur_adj:.2f} >= {pos['target_price']:.2f}; "
                    f"giữ {rem_shares:,} cp chạy Trailing Stop)"
                )
                closed_trades.append(asdict(ClosedTrade(
                    code=code,
                    sector=pos["sector"],
                    entry_date=pos["entry_date"],
                    exit_date=date_str,
                    entry_adj_price=float(pos["entry_adj_price"]),
                    exit_adj_price=round(cur_adj, 2),
                    entry_raw_price=float(pos["entry_raw_price"]),
                    exit_raw_price=round(cur_raw, 2),
                    shares=half_shares,
                    entry_score=float(pos["entry_score"]),
                    entry_phase=pos["entry_phase"],
                    entry_reason=pos["entry_reason"],
                    exit_reason=part_reason,
                    bars_held=int(pos["bars_held"]),
                    net_pnl_vnd=round(part_pnl_vnd, 0),
                    net_pnl_pct=round(part_pnl_pct, 2),
                    is_win=bool(part_pnl_vnd > 0),
                )))
                action_log.append(asdict(TradeActionLog(
                    date=date_str,
                    action="SELL",
                    code=code,
                    price=round(cur_adj, 2),
                    raw_price=round(cur_raw, 2),
                    shares=half_shares,
                    value_vnd=round(part_gross, 0),
                    fee_vnd=round(part_fee, 0),
                    score=sc.score_total,
                    phase=wy.current_phase,
                    reason=part_reason,
                    pnl_pct=round(part_pnl_pct, 2),
                )))

                pos["shares"] = rem_shares
                pos["cost_basis_vnd"] = round(rem_cost_basis, 0)
                pos["partial_tp_taken"] = True
                pos["slot_weight"] = round(float(pos.get("slot_weight", 1.0)) * 0.5, 2)
                pos["trailing_active"] = True
                if rules.move_stop_to_breakeven_after_tp:
                    pos["stop_price"] = round(max(float(pos["stop_price"]), float(pos["entry_adj_price"])), 2)

                rem_gross = float(rem_shares) * cur_adj * 1000.0
                rem_exit_fee = rem_gross * (config.sell_fee_rate + config.sell_tax_rate)
                pos["unrealized_pnl_vnd"] = round(rem_gross - rem_exit_fee - float(pos["cost_basis_vnd"]), 0)
                pos["unrealized_pnl_pct"] = round(
                    (pos["unrealized_pnl_vnd"] / max(float(pos["cost_basis_vnd"]), 1.0)) * 100.0, 2
                )
            else:
                full_exit_reason = f"CHỐT LỜI MỤC TIÊU (Đạt {cur_adj:.2f} >= {pos['target_price']:.2f})"

        exit_reason = full_exit_reason if not is_floor_locked else ""

        if exit_reason:
            exit_fee = gross_val_vnd * (config.sell_fee_rate + config.sell_tax_rate)
            net_proceeds = gross_val_vnd - exit_fee
            net_pnl_vnd = net_proceeds - float(pos["cost_basis_vnd"])
            net_pnl_pct = (net_pnl_vnd / max(float(pos["cost_basis_vnd"]), 1.0)) * 100.0
            cash += net_proceeds

            closed_trades.append(asdict(ClosedTrade(
                code=code,
                sector=pos["sector"],
                entry_date=pos["entry_date"],
                exit_date=date_str,
                entry_adj_price=float(pos["entry_adj_price"]),
                exit_adj_price=round(cur_adj, 2),
                entry_raw_price=float(pos["entry_raw_price"]),
                exit_raw_price=round(cur_raw, 2),
                shares=int(pos["shares"]),
                entry_score=float(pos["entry_score"]),
                entry_phase=pos["entry_phase"],
                entry_reason=pos["entry_reason"],
                exit_reason=exit_reason,
                bars_held=int(pos["bars_held"]),
                net_pnl_vnd=round(net_pnl_vnd, 0),
                net_pnl_pct=round(net_pnl_pct, 2),
                is_win=bool(net_pnl_vnd > 0),
            )))
            action_log.append(asdict(TradeActionLog(
                date=date_str,
                action="SELL",
                code=code,
                price=round(cur_adj, 2),
                raw_price=round(cur_raw, 2),
                shares=int(pos["shares"]),
                value_vnd=round(gross_val_vnd, 0),
                fee_vnd=round(exit_fee, 0),
                score=sc.score_total,
                phase=wy.current_phase,
                reason=exit_reason,
                pnl_pct=round(net_pnl_pct, 2),
            )))
            cooldowns[code] = rules.cooldown_bars
        else:
            surviving_positions.append(pos)

    # 3. Calculate current NAV & check automated EOD BUY opportunities
    holdings_mv = sum(float(p["shares"]) * float(p["current_adj_price"]) * 1000.0 for p in surviving_positions)
    nav_now = cash + holdings_mv

    is_down_regime = mkt_ctx.vnindex_regime == "DOWNTREND"
    is_up_regime = mkt_ctx.vnindex_regime == "UPTREND"
    is_fast_bear = is_down_regime or (
        mkt_ctx.vnindex_close < mkt_ctx.vnindex_ma20
        and (
            mkt_ctx.vnindex_ret_5d < rules.fast_bear_vni_ret_5d
            or mkt_ctx.pct_above_ma20 < rules.fast_bear_breadth_ma20
        )
    )
    if is_fast_bear:
        max_pos_allowed = rules.max_positions_downtrend
    elif mkt_ctx.vnindex_regime == "SIDEWAYS":
        max_pos_allowed = rules.max_positions_sideways
    else:
        max_pos_allowed = rules.max_positions

    macro_score_bonus = 0.0
    macro_info = (macro_by_date or {}).get(date_str)
    if rules.enable_macro_m9 and macro_info and macro_info.get("m9_active") and max_pos_allowed > 0:
        max_pos_allowed = min(max_pos_allowed, rules.macro_m9_max_positions)
        macro_score_bonus = rules.macro_m9_score_bonus

    pos_weight = rules.max_weight_downtrend if (is_down_regime or is_fast_bear) else rules.max_weight_normal
    held_codes = {p["code"] for p in surviving_positions}
    used_slots = sum(
        float(p.get("slot_weight", 0.5 if p.get("partial_tp_taken") else 1.0))
        for p in surviving_positions
    )
    slots_free = round(float(max_pos_allowed) - used_slots, 2)

    buy_candidates: List[Tuple[float, str, str, StockFeatureSeries, int, Any, Any, RiskAssessment, StockScoreResult]] = []
    if max_pos_allowed > 0 and (slots_free >= 0.5 or len(surviving_positions) > 0):
        for code, (feat, idx, base, wy, risk, sc) in eval_map.items():
            if code in held_codes or code in cooldowns:
                continue
            has_footprint = bool(wy.phase_d.sos_detected or wy.phase_d.lps_detected or wy.phase_c.spring_detected)
            ok, reason = _evaluate_buy_signal(
                feat,
                wy.phase_e.status,
                wy.is_pre_breakout,
                has_footprint,
                risk,
                sc,
                mkt_ctx,
                idx,
                rules,
                score_bonus=macro_score_bonus,
            )
            if ok:
                buy_candidates.append((sc.score_total, code, reason, feat, idx, base, wy, risk, sc))

        # Deterministic tie-breaker: Total Score -> Down-Market RS -> Expected R/R -> Pre-Breakout -> ADTV20
        buy_candidates.sort(
            key=lambda x: (
                round(x[0], 4),
                round(x[7].down_market_resilience, 4),
                round(x[7].expected_rr, 4),
                1 if x[6].is_pre_breakout else 0,
                round(x[7].adtv20_vnd, 0),
            ),
            reverse=True,
        )

    # Portfolio Rotation: if full, swap out weakest stagnant position for a clearly superior (>=80) leader
    if max_pos_allowed > 0 and slots_free < 0.5 and buy_candidates and buy_candidates[0][0] >= rules.rotation_min_new_score:
        top_score, top_code = buy_candidates[0][0], buy_candidates[0][1]
        rot_candidates: List[Tuple[float, float, Dict[str, Any]]] = []
        for p in surviving_positions:
            p_code = p["code"]
            if (
                int(p["bars_held"]) >= max(rules.min_hold_bars_t_plus, 5)
                and not p.get("partial_tp_taken", False)
                and float(p.get("unrealized_pnl_pct", 0.0)) < 1.0
                and (top_score - float(p.get("current_score", p["entry_score"]))) >= rules.rotation_score_gap
                and p_code in eval_map
            ):
                p_feat, p_idx, _, _, _, _ = eval_map[p_code]
                if not _is_eod_floor_locked(p_feat, p_idx):
                    rot_candidates.append((float(p.get("current_score", p["entry_score"])), float(p.get("unrealized_pnl_pct", 0.0)), p))
        if rot_candidates:
            rot_candidates.sort(key=lambda item: (item[0], item[1]))
            weak_pos = rot_candidates[0][2]
            w_code = weak_pos["code"]
            w_feat, w_idx, _, w_wy, _, w_sc = eval_map[w_code]
            w_adj = float(w_feat.close[w_idx])
            w_raw = float(w_feat.raw_close[w_idx])
            w_gross = float(weak_pos["shares"]) * w_adj * 1000.0
            w_fee = w_gross * (config.sell_fee_rate + config.sell_tax_rate)
            w_net = w_gross - w_fee
            w_pnl_vnd = w_net - float(weak_pos["cost_basis_vnd"])
            w_pnl_pct = (w_pnl_vnd / max(float(weak_pos["cost_basis_vnd"]), 1.0)) * 100.0
            w_reason = (
                f"ĐẢO HÀNG NÂNG CẤP (Nhường slot cho {top_code} {top_score:.1f}đ vs {w_sc.score_total:.1f}đ)"
            )
            cash += w_net
            closed_trades.append(asdict(ClosedTrade(
                code=w_code,
                sector=weak_pos["sector"],
                entry_date=weak_pos["entry_date"],
                exit_date=date_str,
                entry_adj_price=float(weak_pos["entry_adj_price"]),
                exit_adj_price=round(w_adj, 2),
                entry_raw_price=float(weak_pos["entry_raw_price"]),
                exit_raw_price=round(w_raw, 2),
                shares=int(weak_pos["shares"]),
                entry_score=float(weak_pos["entry_score"]),
                entry_phase=weak_pos["entry_phase"],
                entry_reason=weak_pos["entry_reason"],
                exit_reason=w_reason,
                bars_held=int(weak_pos["bars_held"]),
                net_pnl_vnd=round(w_pnl_vnd, 0),
                net_pnl_pct=round(w_pnl_pct, 2),
                is_win=bool(w_pnl_vnd > 0),
            )))
            action_log.append(asdict(TradeActionLog(
                date=date_str,
                action="SELL",
                code=w_code,
                price=round(w_adj, 2),
                raw_price=round(w_raw, 2),
                shares=int(weak_pos["shares"]),
                value_vnd=round(w_gross, 0),
                fee_vnd=round(w_fee, 0),
                score=w_sc.score_total,
                phase=w_wy.current_phase,
                reason=w_reason,
                pnl_pct=round(w_pnl_pct, 2),
            )))
            cooldowns[w_code] = rules.cooldown_bars
            surviving_positions = [p for p in surviving_positions if p["code"] != w_code]
            used_slots = sum(
                float(p.get("slot_weight", 0.5 if p.get("partial_tp_taken") else 1.0))
                for p in surviving_positions
            )
            slots_free = round(float(max_pos_allowed) - used_slots, 2)

    if max_pos_allowed > 0 and slots_free >= 0.5 and cash > 5_000_000.0 and buy_candidates:
        for _, code, reason, feat, idx, base, wy, risk, sc in buy_candidates:
            if slots_free < 0.5:
                break
            desired_slot = 1.5 if (is_up_regime and sc.score_total >= 80.0) else (0.5 if sc.score_total < 78.0 else 1.0)
            if desired_slot >= 1.5 and slots_free >= 1.5:
                alloc_slot = 1.5
            elif desired_slot >= 1.0 and slots_free >= 1.0:
                alloc_slot = 1.0
            else:
                alloc_slot = 0.5
            target_alloc = min(nav_now * pos_weight * alloc_slot, cash / (1.0 + config.buy_fee_rate))
            # Respect HOSE liquidity cap (<= 5% of ADTV20)
            target_alloc = min(target_alloc, risk.adtv20_vnd * config.max_adtv_participation)
            px_adj = float(feat.close[idx])
            px_raw = float(feat.raw_close[idx])
            if px_adj <= 0:
                continue
            raw_shares = int(target_alloc / (px_adj * 1000.0))
            shares = (raw_shares // rules.lot_size) * rules.lot_size
            if shares < rules.lot_size:
                continue

            gross_buy_vnd = shares * px_adj * 1000.0
            buy_fee = gross_buy_vnd * config.buy_fee_rate
            total_cost_vnd = gross_buy_vnd + buy_fee
            if total_cost_vnd > cash:
                continue

            cash -= total_cost_vnd
            slots_free = round(slots_free - alloc_slot, 2)
            slot_note = f" [{alloc_slot:g} suất]" if alloc_slot != 1.0 else ""
            full_entry_reason = f"{reason}{slot_note}"
            stop_px = max(risk.invalidation_price, px_adj * (1.0 - rules.max_stop_loss_pct))
            target_px = max(risk.target_low, px_adj * (1.0 + rules.min_target_pct))

            surviving_positions.append(asdict(OpenPosition(
                code=code,
                sector=sc.sector,
                entry_date=date_str,
                entry_adj_price=round(px_adj, 2),
                entry_raw_price=round(px_raw, 2),
                shares=shares,
                cost_basis_vnd=round(total_cost_vnd, 0),
                entry_fee_vnd=round(buy_fee, 0),
                entry_score=sc.score_total,
                entry_phase=wy.current_phase,
                entry_reason=full_entry_reason,
                stop_price=round(stop_px, 2),
                target_price=round(target_px, 2),
                peak_adj_price=round(px_adj, 2),
                trailing_active=False,
                bars_held=0,
                earliest_sell_bar_left=rules.min_hold_bars_t_plus,
                current_adj_price=round(px_adj, 2),
                current_raw_price=round(px_raw, 2),
                current_score=sc.score_total,
                current_phase=wy.current_phase,
                unrealized_pnl_vnd=round(-buy_fee, 0),
                unrealized_pnl_pct=round((-buy_fee / total_cost_vnd) * 100.0, 2),
                last_updated=date_str,
                slot_weight=alloc_slot,
            )))
            action_log.append(asdict(TradeActionLog(
                date=date_str,
                action="BUY",
                code=code,
                price=round(px_adj, 2),
                raw_price=round(px_raw, 2),
                shares=shares,
                value_vnd=round(gross_buy_vnd, 0),
                fee_vnd=round(buy_fee, 0),
                score=sc.score_total,
                phase=wy.current_phase,
                reason=full_entry_reason,
                pnl_pct=None,
            )))

    # 4. Append daily NAV snapshot
    holdings_mv_end = sum(float(p["shares"]) * float(p["current_adj_price"]) * 1000.0 for p in surviving_positions)
    nav_end = cash + holdings_mv_end
    nav_history: List[Dict[str, Any]] = list(ledger.get("nav_history", []))
    nav_history.append({
        "time": date_str,
        "nav_vnd": round(nav_end, 0),
        "nav_index": round((nav_end / float(ledger["initial_capital_vnd"])) * 100.0, 2),
        "vnindex": round(mkt_ctx.vnindex_close, 2),
        "cash_vnd": round(cash, 0),
        "positions_count": len(surviving_positions),
        "regime": mkt_ctx.vnindex_regime,
    })

    ledger["last_processed_date"] = date_str
    ledger["cash_vnd"] = round(cash, 0)
    ledger["open_positions"] = surviving_positions
    ledger["closed_trades"] = closed_trades
    ledger["action_log"] = action_log
    ledger["nav_history"] = nav_history
    ledger["cooldowns"] = cooldowns
    return ledger


def summarize_paper_ledger(ledger: Dict[str, Any]) -> Dict[str, Any]:
    """Compute live accuracy, P&L, drawdown, and benchmark comparison from a ledger."""
    init_cap = float(ledger.get("initial_capital_vnd", 1_000_000_000.0))
    cash = float(ledger.get("cash_vnd", init_cap))
    open_pos = ledger.get("open_positions", [])
    closed = ledger.get("closed_trades", [])
    nav_hist = ledger.get("nav_history", [])

    holdings_val = sum(float(p["shares"]) * float(p["current_adj_price"]) * 1000.0 for p in open_pos)
    nav = cash + holdings_val
    total_ret_pct = (nav / init_cap - 1.0) * 100.0 if init_cap > 0 else 0.0

    # Closed trade accuracy
    n_closed = len(closed)
    wins = [t for t in closed if t["is_win"]]
    losses = [t for t in closed if not t["is_win"]]
    win_rate_pct = round(len(wins) / n_closed * 100.0, 1) if n_closed > 0 else None
    avg_pnl_pct = round(float(np.mean([t["net_pnl_pct"] for t in closed])), 2) if n_closed > 0 else 0.0
    realized_pnl_vnd = round(sum(float(t["net_pnl_vnd"]) for t in closed), 0)
    unrealized_pnl_vnd = round(sum(float(p["unrealized_pnl_vnd"]) for p in open_pos), 0)

    gross_win = sum(float(t["net_pnl_vnd"]) for t in wins)
    gross_loss = abs(sum(float(t["net_pnl_vnd"]) for t in losses))
    profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_win > 0 else None)

    # Max Drawdown from NAV curve
    max_dd_pct = 0.0
    if nav_hist:
        arr = np.array([float(x["nav_vnd"]) for x in nav_hist], dtype=np.float64)
        peaks = np.maximum.accumulate(arr)
        dds = (arr / np.maximum(peaks, 1.0) - 1.0) * 100.0
        max_dd_pct = round(float(np.min(dds)), 2)

    # VN-Index return over exact same start..end period
    vni_ret_pct = 0.0
    vni_curve: List[Dict[str, Any]] = []
    if nav_hist:
        vni0 = float(nav_hist[0]["vnindex"])
        vni_last = float(nav_hist[-1]["vnindex"])
        vni_ret_pct = round((vni_last / vni0 - 1.0) * 100.0, 2) if vni0 > 0 else 0.0
        vni_curve = [{"time": x["time"], "value": round((float(x["vnindex"]) / vni0) * 100.0, 2)} for x in nav_hist]

    nav_curve = [{"time": x["time"], "value": float(x["nav_index"])} for x in nav_hist]

    return {
        "start_date": ledger.get("start_date"),
        "last_processed_date": ledger.get("last_processed_date"),
        "initial_capital_vnd": init_cap,
        "nav_vnd": round(nav, 0),
        "cash_vnd": round(cash, 0),
        "holdings_value_vnd": round(holdings_val, 0),
        "cash_pct": round((cash / nav * 100.0) if nav > 0 else 100.0, 1),
        "total_return_pct": round(total_ret_pct, 2),
        "vnindex_return_pct": vni_ret_pct,
        "realized_pnl_vnd": realized_pnl_vnd,
        "unrealized_pnl_vnd": unrealized_pnl_vnd,
        "open_count": len(open_pos),
        "closed_count": n_closed,
        "win_count": len(wins),
        "loss_count": len(losses),
        "win_rate_pct": win_rate_pct,
        "avg_closed_ret_pct": avg_pnl_pct,
        "profit_factor": profit_factor,
        "max_drawdown_pct": max_dd_pct,
        "nav_curve": nav_curve,
        "vni_curve": vni_curve,
    }


def _new_empty_ledger(start_date: str, rules: PaperTradingRules) -> Dict[str, Any]:
    return {
        "start_date": start_date,
        "last_processed_date": "",
        "initial_capital_vnd": rules.initial_capital_vnd,
        "cash_vnd": rules.initial_capital_vnd,
        "open_positions": [],
        "closed_trades": [],
        "action_log": [],
        "nav_history": [],
        "cooldowns": {},
    }


def update_live_paper_trading(
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    config: ScannerConfig = DEFAULT_CONFIG,
    rules: PaperTradingRules = DEFAULT_PAPER_RULES,
    ledger_dir: Optional[Path] = None,
    seed_lookback_sessions: int = 90,
    seed_start_date: Optional[str] = "2026-01-01",
    macro_by_date: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Load persistent unified paper ledger, seed from start of 2026 (or trailing 90 sessions) on init, and advance."""
    base_dir = ledger_dir or (config.base_dir / "paper_trading")
    base_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = base_dir / "live_ledger.json"
    trades_csv_path = base_dir / "live_trades.csv"

    vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= cleaned.latest_date]
    latest_date = cleaned.latest_date

    if ledger_path.exists():
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        last_done = str(ledger.get("last_processed_date") or "")
        pending_dates = [d for d in vni_dates if d > last_done and d <= latest_date]
    else:
        if len(vni_dates) >= 260:
            ytd_dates = [d for d in vni_dates[250:] if seed_start_date and d >= seed_start_date]
            sim_dates = ytd_dates if ytd_dates else vni_dates[-min(seed_lookback_sessions, len(vni_dates) - 250) :]
        else:
            sim_dates = [latest_date]
        ledger = _new_empty_ledger(start_date=sim_dates[0], rules=rules)
        pending_dates = sim_dates

    if rules.enable_macro_m9 and macro_by_date is None and pending_dates:
        macro_by_date = build_macro_m9_map(vni_dates, cache_dir=config.cache_dir)

    for d_str in pending_dates:
        ledger = _step_day_portfolio(
            ledger, d_str, cleaned, features, config, rules, listed_only=True, macro_by_date=macro_by_date
        )

    ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    trade_cols = [
        "code", "sector", "entry_date", "exit_date", "entry_adj_price", "exit_adj_price",
        "entry_raw_price", "exit_raw_price", "shares", "entry_score", "entry_phase",
        "entry_reason", "exit_reason", "bars_held", "net_pnl_vnd", "net_pnl_pct", "is_win",
    ]
    trades_df = pd.DataFrame(ledger["closed_trades"]) if ledger["closed_trades"] else pd.DataFrame(columns=trade_cols)
    trades_df.to_csv(trades_csv_path, index=False, encoding="utf-8-sig")

    actions_csv_path = base_dir / "live_actions.csv"
    action_cols = [
        "date", "action", "code", "price", "raw_price", "shares", "value_vnd",
        "fee_vnd", "score", "phase", "reason", "pnl_pct",
    ]
    actions_df = pd.DataFrame(ledger["action_log"]) if ledger["action_log"] else pd.DataFrame(columns=action_cols)
    actions_df.to_csv(actions_csv_path, index=False, encoding="utf-8-sig")

    return ledger


def run_shadow_paper_simulation(
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    config: ScannerConfig = DEFAULT_CONFIG,
    rules: PaperTradingRules = DEFAULT_PAPER_RULES,
    lookback_sessions: int = 90,
) -> Dict[str, Any]:
    """Run exact same automated bot rules causally over trailing N sessions for immediate accuracy audit."""
    vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= cleaned.latest_date]
    if len(vni_dates) < 260:
        return _new_empty_ledger(start_date=cleaned.latest_date, rules=rules)

    sim_dates = vni_dates[-min(lookback_sessions, len(vni_dates) - 250) :]
    ledger = _new_empty_ledger(start_date=sim_dates[0], rules=rules)
    for d_str in sim_dates:
        ledger = _step_day_portfolio(ledger, d_str, cleaned, features, config, rules, listed_only=False)
    return ledger


def build_paper_trading_payload(
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    config: ScannerConfig = DEFAULT_CONFIG,
    rules: PaperTradingRules = DEFAULT_PAPER_RULES,
    ledger_dir: Optional[Path] = None,
    force_recompute_shadow: bool = False,
    macro_by_date: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Return unified persistent paper trading payload (90-session seeded + daily forward EOD)."""
    del force_recompute_shadow
    live_ledger = update_live_paper_trading(
        cleaned, features, config, rules, ledger_dir=ledger_dir, macro_by_date=macro_by_date
    )

    return {
        "rules": {
            "initial_capital_vnd": rules.initial_capital_vnd,
            "max_positions_normal": rules.max_positions,
            "max_positions_sideways": rules.max_positions_sideways,
            "max_weight_normal_pct": round(rules.max_weight_normal * 100, 0),
            "max_positions_downtrend": rules.max_positions_downtrend,
            "max_weight_downtrend_pct": round(rules.max_weight_downtrend * 100, 0),
            "min_score_normal": rules.min_score_normal,
            "min_score_downtrend": rules.min_score_downtrend,
            "min_expected_rr": rules.min_expected_rr,
            "min_target_pct": round(rules.min_target_pct * 100, 1),
            "max_stop_loss_pct": round(rules.max_stop_loss_pct * 100, 1),
            "trailing_trigger_pct": round(rules.trailing_trigger_pct * 100, 1),
            "trailing_drawdown_pct": round(rules.trailing_drawdown_pct * 100, 1),
            "trailing_drawdown_after_tp_pct": round(rules.trailing_drawdown_after_tp_pct * 100, 1),
            "time_stop_bars": rules.time_stop_bars,
            "t_plus_min_hold_bars": rules.min_hold_bars_t_plus,
            "partial_tp_pct": round(rules.partial_tp_ratio * 100, 0),
            "enable_macro_m9": rules.enable_macro_m9,
            "macro_m9_max_positions": rules.macro_m9_max_positions,
            "macro_m9_score_bonus": rules.macro_m9_score_bonus,
        },
        "live": {
            "summary": summarize_paper_ledger(live_ledger),
            "open_positions": live_ledger["open_positions"],
            "closed_trades": list(reversed(live_ledger["closed_trades"])),
            "action_log": list(reversed(live_ledger["action_log"])),
        },
    }
