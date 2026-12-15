"""Automated EOD Paper-Trading Simulator integrating Wyckoff V4.1 F5 (3-Regime Adaptive, 4 Stages x 5 Phases A-E)."""

from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from accumulation_detector import detect_accumulation_base
from config import DEFAULT_CONFIG, ScannerConfig
from cycle_and_phase_classifier import (
    CYCLE_NUM_MAP,
    CYCLE_STAGE_1,
    CYCLE_STAGE_2,
    CYCLE_STAGE_3,
    CYCLE_STAGE_4,
    _decide_raw_cycle,
    _fast_causal_stage_bar,
    _resolve_canonical_cycle_phase,
)
from data_cleaning import CleanedMarketData
from indicator_engine import MarketContext, StockFeatureSeries, compute_market_context
from macro_provider import build_macro_m9_map
from phase_classifier import LABEL_E, classify_wyckoff_phase, is_bearish_invalid_wyckoff
from risk_engine import RiskAssessment, evaluate_stock_risk
from scoring_engine import StockScoreResult, score_stock_candidate
from stage234_analyzers import analyze_stage2_markup, analyze_stage3_distribution, analyze_stage4_markdown
from structure_detector import (
    MultiStageStructures,
    detect_distribution_box,
    detect_reaccumulation_box,
    detect_redistribution_box,
)
from wyckoff_v3 import build_market_distribution_map


STRATEGY_VERSION = "V4-1"


@dataclass
class PaperTradingRules:
    """Deterministic entry, exit, sizing, and HOSE execution rules for Wyckoff V4.1 F5 (3-Regime Adaptive)."""

    initial_capital_vnd: float = 1_000_000_000.0  # 1 billion VND
    max_positions: int = 5
    max_positions_sideways: int = 2               # F5: Cap to 2 slots (40% NAV) during SIDEWAYS
    max_weight_normal: float = 0.20               # 20% NAV per slot in UPTREND/SIDEWAYS
    max_weight_downtrend: float = 0.15            # 15% NAV per slot in DOWNTREND
    max_positions_downtrend: int = 0              # Lock 0 new slots in FastBear / DOWNTREND
    fast_bear_vni_ret_5d: float = -2.0
    fast_bear_breadth_ma20: float = 35.0
    min_score_normal: float = 70.0
    min_score_downtrend: float = 74.0
    min_expected_rr: float = 1.75                 # Bot-capped R/R minimum
    require_pos_resilience_always: bool = True    # Require down_market_resilience > 0 in all regimes
    min_close_pos: float = 0.40
    min_dist_to_res_pct: float = -1.5
    max_dist_to_res_pct: float = 6.0
    allow_early_breakout: bool = False            # V3-3: No extended Phase E chase; focus Phase D P1 & Phase D Re-Accum P2
    early_bo_min_dist_to_res_pct: float = -3.5
    use_bot_capped_rr: bool = True
    breakout_min_vol_ratio: float = 1.30
    min_target_pct: float = 0.07
    max_stop_loss_pct: float = 0.075
    trailing_trigger_pct: float = 0.065
    trailing_drawdown_pct: float = 0.060
    trailing_drawdown_after_tp_pct: float = 0.065
    trailing_profit_floor_pct: float = 0.015
    fail_fast_bars: int = 5
    fail_fast_max_peak_pct: float = 1.0
    fail_fast_max_ret_pct: float = -3.0
    early_time_stop_bars: int = 10
    early_time_stop_max_ret_pct: float = -2.5
    time_stop_bars: int = 25
    time_stop_min_ret_pct: float = 2.0
    min_hold_bars_t_plus: int = 3
    cooldown_bars: int = 5
    lot_size: int = 100
    partial_tp_ratio: float = 0.50
    move_stop_to_breakeven_after_tp: bool = True
    rotation_min_new_score: float = 80.0
    rotation_score_gap: float = 7.0
    safe_rotation_guard: bool = True
    explicit_deleverage_mode: str = "conditional"  # "off" | "conditional" | "always" | "fastbear"
    enable_macro_m9: bool = True
    macro_m9_max_positions: int = 1
    macro_m9_score_bonus: float = 4.0
    # Wyckoff 4-Stage (GĐ 1–4 × Phase A–E) Entry/Exit controls (V4.0)
    enable_part2_reaccum: bool = True
    part2_min_score: float = 72.0
    allow_part2_phase_c: bool = False
    part2_require_vni_above_ma20: bool = True
    part2_block_on_m9: bool = True
    block_stage3_max_risk: float = 60.0
    block_stage4_downtrend: bool = True
    enable_part3_stock_exit: bool = True
    part3_exit_min_profit_pct: float = 4.0
    stage3_exit_min_risk: float = 65.0
    stage4_invalid_min_risk: float = 65.0
    enable_part3_market_guard: bool = True
    part3_market_max_positions: int = 2
    # F5 3-Regime (UPTREND / SIDEWAYS / DOWNTREND) adaptive controls (V4.1)
    downgrade_uptrend_below_ma20: bool = True
    min_target_pct_uptrend: float = 0.10
    trailing_trigger_pct_uptrend: float = 0.070
    trailing_drawdown_pct_uptrend: float = 0.070
    trailing_drawdown_after_tp_pct_uptrend: float = 0.075
    sideways_min_close_pos: float = 0.60
    sideways_require_vni_above_ma20: bool = True
    sideways_min_inst_net_20d_bn: float = -50.0
    sideways_min_ma200_ratio: float = 0.97
    allow_rotation_in_sideways: bool = False


DEFAULT_PAPER_RULES = PaperTradingRules()


@dataclass
class OpenPosition:
    """Active paper-traded equity holding with HOSE T+2.5 & risk state."""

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
    """Completed round-trip sell event for accuracy (Win Rate) and P&L statistics."""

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
    """Chronological BUY / SELL audit entry."""

    date: str
    action: str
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


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        f = float(val)
        return default if np.isnan(f) else f
    except (TypeError, ValueError):
        return default


def resolve_effective_market_context(
    mkt_ctx: MarketContext,
    rules: PaperTradingRules,
) -> MarketContext:
    """Apply F5 regime guard: downgrade raw UPTREND to SIDEWAYS if VN-Index closes below MA20."""
    if (
        rules.downgrade_uptrend_below_ma20
        and mkt_ctx.vnindex_regime == "UPTREND"
        and mkt_ctx.vnindex_close < mkt_ctx.vnindex_ma20
    ):
        return replace(mkt_ctx, vnindex_regime="SIDEWAYS")
    return mkt_ctx


def compute_regime_buy_gates(
    mkt_ctx: MarketContext,
    rules: PaperTradingRules,
    macro_info: Optional[Dict[str, Any]] = None,
    mkt_dist_info: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute F5 effective regime, VN-Index FastBear, Macro M9, and Part-3 Market Distribution slot caps."""
    eff_ctx = resolve_effective_market_context(mkt_ctx, rules)
    is_down_regime = eff_ctx.vnindex_regime == "DOWNTREND"
    is_up_regime = eff_ctx.vnindex_regime == "UPTREND"
    is_fast_bear = is_down_regime or (
        eff_ctx.vnindex_close < eff_ctx.vnindex_ma20
        and (
            eff_ctx.vnindex_ret_5d < rules.fast_bear_vni_ret_5d
            or eff_ctx.pct_above_ma20 < rules.fast_bear_breadth_ma20
        )
    )
    if is_fast_bear:
        max_pos_allowed = rules.max_positions_downtrend
    elif eff_ctx.vnindex_regime == "SIDEWAYS":
        max_pos_allowed = rules.max_positions_sideways
    else:
        max_pos_allowed = rules.max_positions

    macro_score_bonus = 0.0
    m9_triggered = bool(rules.enable_macro_m9 and macro_info and macro_info.get("m9_active") and max_pos_allowed > 0)
    if m9_triggered:
        max_pos_allowed = min(max_pos_allowed, rules.macro_m9_max_positions)
        macro_score_bonus = rules.macro_m9_score_bonus

    mkt_part3_warning = bool(
        rules.enable_part3_market_guard and mkt_dist_info and mkt_dist_info.get("market_part3_warning")
    )
    if mkt_part3_warning and max_pos_allowed > 0:
        max_pos_allowed = min(max_pos_allowed, rules.part3_market_max_positions)

    allow_part2_today = bool(
        rules.enable_part2_reaccum
        and is_up_regime
        and not is_fast_bear
        and not mkt_part3_warning
        and (not rules.part2_require_vni_above_ma20 or eff_ctx.vnindex_close >= eff_ctx.vnindex_ma20)
        and (not rules.part2_block_on_m9 or not m9_triggered)
    )
    sideways_buy_paused_ma20 = bool(
        eff_ctx.vnindex_regime == "SIDEWAYS"
        and rules.sideways_require_vni_above_ma20
        and eff_ctx.vnindex_close < eff_ctx.vnindex_ma20
    )
    pos_weight = rules.max_weight_downtrend if (is_down_regime or is_fast_bear) else rules.max_weight_normal
    return {
        "raw_regime": mkt_ctx.vnindex_regime,
        "effective_regime": eff_ctx.vnindex_regime,
        "downgraded_below_ma20": eff_ctx.vnindex_regime != mkt_ctx.vnindex_regime,
        "sideways_buy_paused_ma20": sideways_buy_paused_ma20,
        "is_down_regime": is_down_regime,
        "is_up_regime": is_up_regime,
        "is_fast_bear": is_fast_bear,
        "max_pos_allowed": max_pos_allowed,
        "macro_score_bonus": macro_score_bonus,
        "m9_triggered": m9_triggered,
        "mkt_part3_warning": mkt_part3_warning,
        "allow_part2_today": allow_part2_today,
        "pos_weight": pos_weight,
    }


def _reconcile_ex_date_adjustment(pos: Dict[str, Any], feat: StockFeatureSeries) -> None:
    """Adjust open position prices & shares if VNDirect retroactively adjusted adClose on ex-date."""
    prev_date = str(pos.get("last_updated") or "")
    prev_stored_adj = float(pos.get("current_adj_price") or 0.0)
    if not prev_date or prev_stored_adj <= 0.0:
        return
    prev_idx = feat.date_to_idx.get(prev_date)
    if prev_idx is None:
        return
    prev_current_adj = float(feat.close[prev_idx])
    if prev_current_adj <= 0.0:
        return
    ratio = prev_current_adj / prev_stored_adj
    if abs(ratio - 1.0) > 0.005:
        pos["entry_adj_price"] = round(float(pos["entry_adj_price"]) * ratio, 4)
        pos["stop_price"] = round(float(pos["stop_price"]) * ratio, 4)
        pos["target_price"] = round(float(pos["target_price"]) * ratio, 4)
        pos["peak_adj_price"] = round(float(pos["peak_adj_price"]) * ratio, 4)
        pos["current_adj_price"] = round(prev_current_adj, 4)
        pos["shares"] = max(1, int(round(float(pos["shares"]) / ratio)))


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
    allow_part2_today: bool = False,
    cycle_stage_num: int = 1,
    dist_v4_risk: float = 0.0,
    dist_v4_active: bool = False,
) -> Tuple[bool, str]:
    """Check whether a candidate passes Wyckoff V4.1 F5 (3-Regime Adaptive, 4 Stages x Phase A-E) buy filters."""
    if risk.disqualified:
        return False, ""

    if rules.block_stage4_downtrend and cycle_stage_num == 4:
        return False, ""
    if dist_v4_risk >= rules.block_stage3_max_risk or (cycle_stage_num == 3 and dist_v4_active):
        return False, ""

    eff_ctx = resolve_effective_market_context(mkt_ctx, rules)
    is_down = eff_ctx.vnindex_regime == "DOWNTREND"
    is_sideways = eff_ctx.vnindex_regime == "SIDEWAYS"
    if is_down and rules.max_positions_downtrend <= 0:
        return False, ""
    if is_sideways and rules.sideways_require_vni_above_ma20 and eff_ctx.vnindex_close < eff_ctx.vnindex_ma20:
        return False, ""

    is_p2_d = score.current_phase == "Phase D (Re-Accum)" and is_pre_breakout
    is_p2_c = bool(
        rules.allow_part2_phase_c
        and score.current_phase == "Phase C (Re-Accum)"
        and is_pre_breakout
        and feat.ret[idx] > 0.0
        and feat.close_pos[idx] >= 0.50
    )
    is_part2 = is_p2_d or is_p2_c
    is_phase_d = score.current_phase == "Phase D" and is_pre_breakout
    is_early_bo = bool(rules.allow_early_breakout and wy_phase_e_status == "E_EARLY_BREAKOUT")

    if is_part2:
        if not allow_part2_today:
            return False, ""
    elif not (is_phase_d or is_early_bo):
        return False, ""

    if not is_part2 and not has_trigger_footprint:
        return False, ""

    base_min_sc = rules.part2_min_score if is_part2 else (rules.min_score_downtrend if is_down else rules.min_score_normal)
    min_sc = base_min_sc + score_bonus
    if score.score_total < min_sc:
        return False, ""

    if risk.down_market_resilience <= 0.0 and (is_down or rules.require_pos_resilience_always):
        return False, ""

    if is_down:
        sec_stat = eff_ctx.sector_stats.get(score.sector)
        if sec_stat is None or sec_stat.avg_ret_20d <= eff_ctx.vnindex_ret_20d:
            return False, ""

    if is_sideways:
        inst_net_20d_bn = (
            _safe_float(getattr(score, "foreign_net_20d_bn", 0.0))
            + _safe_float(getattr(score, "prop_net_20d_bn", 0.0))
        )
        if inst_net_20d_bn < rules.sideways_min_inst_net_20d_bn:
            return False, ""
        ma200_arr = getattr(feat, "ma200", None)
        if ma200_arr is not None:
            ma200_val = float(ma200_arr[idx])
            if np.isnan(ma200_val) or float(feat.close[idx]) < ma200_val * rules.sideways_min_ma200_ratio:
                return False, ""

    rr_val = float(getattr(risk, "bot_capped_rr", risk.expected_rr)) if rules.use_bot_capped_rr else risk.expected_rr
    if rr_val < rules.min_expected_rr:
        return False, ""

    dist_r = score.proximity_to_resistance_pct
    if is_early_bo:
        if not (rules.early_bo_min_dist_to_res_pct <= dist_r <= rules.max_dist_to_res_pct):
            return False, ""
        vr = float(feat.vol_ratio20[idx]) if not np.isnan(feat.vol_ratio20[idx]) else 0.0
        if vr < rules.breakout_min_vol_ratio:
            return False, ""
    else:
        if not (rules.min_dist_to_res_pct <= dist_r <= rules.max_dist_to_res_pct):
            return False, ""
        if dist_r < 0.0:
            vr = float(feat.vol_ratio20[idx]) if not np.isnan(feat.vol_ratio20[idx]) else 0.0
            if vr < rules.breakout_min_vol_ratio:
                return False, ""

    base_min_cp = rules.sideways_min_close_pos if is_sideways else rules.min_close_pos
    min_cp = max(base_min_cp, 0.45) if is_part2 else base_min_cp
    if feat.close_pos[idx] < min_cp:
        return False, ""
    if _is_eod_ceiling_locked(feat, idx):
        return False, ""

    tag = "[GĐ 2 • Tái tích lũy] " if is_part2 else "[GĐ 1 • Tích lũy] "
    reason = (
        f"{tag}Phase D • Điểm {score.score_total:.1f}, cách KC {dist_r:+.1f}%, "
        f"R/R {rr_val:.2f}x, RS chịu thị trường {risk.down_market_resilience:+.2f}%"
    )
    return True, reason


def _estimate_alloc_slot(is_up_regime: bool, score_val: float, slots_free: float, is_part2: bool = False) -> float:
    if is_part2:
        desired_slot = 1.0 if score_val >= 78.0 else 0.5
    else:
        desired_slot = 1.5 if (is_up_regime and score_val >= 80.0) else (0.5 if score_val < 78.0 else 1.0)
    if desired_slot >= 1.5 and slots_free >= 1.5:
        return 1.5
    if desired_slot >= 1.0 and slots_free >= 1.0:
        return 1.0
    return 0.5


def _can_fill_candidate(
    cand: Tuple[float, str, str, StockFeatureSeries, int, Any, Any, RiskAssessment, StockScoreResult],
    cash_avail: float,
    nav_now: float,
    pos_weight: float,
    is_up_regime: bool,
    slots_free_after_sale: float,
    config: ScannerConfig,
    rules: PaperTradingRules,
) -> bool:
    if slots_free_after_sale < 0.5:
        return False
    _, _, _, feat, idx, _, _, risk, sc = cand
    px_adj = float(feat.close[idx])
    if px_adj <= 0:
        return False
    is_part2_cand = sc.current_phase.endswith("(Re-Accum)")
    alloc_slot = _estimate_alloc_slot(is_up_regime, sc.score_total, slots_free_after_sale, is_part2=is_part2_cand)
    target_alloc = min(nav_now * pos_weight * alloc_slot, cash_avail / (1.0 + config.buy_fee_rate))
    target_alloc = min(target_alloc, risk.adtv20_vnd * config.max_adtv_participation)
    shares = (int(target_alloc / (px_adj * 1000.0)) // rules.lot_size) * rules.lot_size
    return shares >= rules.lot_size and (shares * px_adj * 1000.0 * (1.0 + config.buy_fee_rate)) <= cash_avail


def _eval_4stage_for_pos(
    feat: StockFeatureSeries,
    idx: int,
    base: Any,
    wy: Any,
) -> Tuple[int, str, Any, Any]:
    """Compute Stage 1-4 cycle stage, canonical Phase A-E, DistributionV4 & Markdown using precomputed Wyckoff/Base."""
    st_4 = MultiStageStructures(
        accum_base=base,
        reaccum_box=detect_reaccumulation_box(feat, idx),
        dist_box=detect_distribution_box(feat, idx),
        redist_box=detect_redistribution_box(feat, idx),
    )
    p3_ev = getattr(wy, "part3_dist", None)
    d3 = analyze_stage3_distribution(feat, idx, st_4, p3_dist_ev=p3_ev)
    mk = analyze_stage2_markup(feat, idx, st_4, precomputed_dist_v4=d3)
    md4 = analyze_stage4_markdown(feat, idx, st_4)
    raw_cycle = _decide_raw_cycle(wy, base, mk, d3, md4)

    high_vol = bool(feat.vol_ratio20[idx] >= 2.0)
    prev1 = _fast_causal_stage_bar(feat, max(0, idx - 1))
    prev2 = _fast_causal_stage_bar(feat, max(0, idx - 2))
    votes = [prev2, prev1, raw_cycle]
    if high_vol or votes.count(raw_cycle) >= 2 or prev1 == raw_cycle:
        prim = raw_cycle
    elif raw_cycle == CYCLE_STAGE_3 and d3.active and (d3.is_pre_breakdown or d3.risk_score >= 60.0):
        prim = CYCLE_STAGE_3
    else:
        prim = prev1
    if prim == CYCLE_STAGE_3 and d3.phase_e_substate == "E4_SPRING_CANCELLED" and mk.active:
        prim = CYCLE_STAGE_2

    st_num = CYCLE_NUM_MAP.get(prim, 1)
    c_phase, _, _, _ = _resolve_canonical_cycle_phase(prim, wy, mk, d3, md4)
    return st_num, c_phase, d3, md4


def _step_day_portfolio(
    ledger: Dict[str, Any],
    date_str: str,
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    config: ScannerConfig,
    rules: PaperTradingRules,
    listed_only: bool = True,
    macro_by_date: Optional[Dict[str, Dict[str, Any]]] = None,
    mkt_dist_by_date: Optional[Dict[str, Dict[str, Any]]] = None,
    precomputed_day: Optional[Tuple[MarketContext, Dict[str, Tuple[StockFeatureSeries, int, Any, Any, RiskAssessment, StockScoreResult]]]] = None,
) -> Dict[str, Any]:
    """Advance simulated paper-trading portfolio by one HOSE EOD session cleanly (no look-ahead)."""
    if ledger.get("last_processed_date") and date_str <= str(ledger["last_processed_date"]):
        return ledger

    open_positions: List[Dict[str, Any]] = list(ledger.get("open_positions", []))
    held_init = {p["code"] for p in open_positions}

    if precomputed_day is not None:
        mkt_ctx, eval_map = precomputed_day
    else:
        mkt_ctx = compute_market_context(date_str, cleaned, features, listed_only=listed_only)
        is_down_tmp = mkt_ctx.vnindex_regime == "DOWNTREND"
        is_fb_tmp = is_down_tmp or (
            mkt_ctx.vnindex_close < mkt_ctx.vnindex_ma20
            and (
                mkt_ctx.vnindex_ret_5d < rules.fast_bear_vni_ret_5d
                or mkt_ctx.pct_above_ma20 < rules.fast_bear_breadth_ma20
            )
        )
        scan_universe = not (is_fb_tmp and rules.max_positions_downtrend <= 0)
        eval_map = {}
        for code, feat in features.items():
            if not scan_universe and code not in held_init:
                continue
            meta = cleaned.stock_meta.get(code)
            if listed_only and (meta is None or not meta.is_listed):
                continue
            idx = feat.date_to_idx.get(date_str)
            if idx is None or idx < 220:
                continue
            val20 = float(feat.val_ma20[idx]) if not np.isnan(feat.val_ma20[idx]) else 0.0
            if val20 < 1.5e9 and code not in held_init:
                continue
            base = detect_accumulation_base(feat, idx, config)
            wy = classify_wyckoff_phase(feat, base, idx)
            risk = evaluate_stock_risk(
                feat, meta, base, wy, mkt_ctx, idx, config, check_events_and_admin=listed_only
            )
            sc = score_stock_candidate(feat, meta, base, wy, risk, mkt_ctx, idx, config)
            eval_map[code] = (feat, idx, base, wy, risk, sc)

    eff_ctx = resolve_effective_market_context(mkt_ctx, rules)
    is_eff_uptrend = eff_ctx.vnindex_regime == "UPTREND"
    eff_trail_trigger = rules.trailing_trigger_pct_uptrend if is_eff_uptrend else rules.trailing_trigger_pct
    eff_trail_dd = rules.trailing_drawdown_pct_uptrend if is_eff_uptrend else rules.trailing_drawdown_pct
    eff_trail_dd_after_tp = (
        rules.trailing_drawdown_after_tp_pct_uptrend if is_eff_uptrend else rules.trailing_drawdown_after_tp_pct
    )
    eff_min_target = rules.min_target_pct_uptrend if is_eff_uptrend else rules.min_target_pct

    cash = float(ledger["cash_vnd"])
    closed_trades: List[Dict[str, Any]] = list(ledger.get("closed_trades", []))
    action_log: List[Dict[str, Any]] = list(ledger.get("action_log", []))
    cooldowns: Dict[str, int] = {k: max(0, int(v) - 1) for k, v in ledger.get("cooldowns", {}).items() if int(v) > 1}

    # 1. Mark-to-market & evaluate SELL conditions on open positions (4-Stage Wyckoff V4.1 F5)
    surviving_positions: List[Dict[str, Any]] = []
    for pos in open_positions:
        code = pos["code"]
        ev = eval_map.get(code)
        if ev is None:
            surviving_positions.append(pos)
            continue

        feat, idx, base, wy, risk, sc = ev
        _reconcile_ex_date_adjustment(pos, feat)
        st_num, c_phase, d3, md4 = _eval_4stage_for_pos(feat, idx, base, wy)
        disp_phase = f"GĐ{st_num} • {c_phase}"

        cur_adj = float(feat.close[idx])
        cur_raw = float(feat.raw_close[idx])
        pos["bars_held"] = int(pos["bars_held"]) + 1
        pos["earliest_sell_bar_left"] = max(0, rules.min_hold_bars_t_plus - pos["bars_held"])
        pos["current_adj_price"] = round(cur_adj, 2)
        pos["current_raw_price"] = round(cur_raw, 2)
        pos["current_score"] = sc.score_total
        pos["current_phase"] = disp_phase
        pos["last_updated"] = date_str

        if cur_adj > float(pos["peak_adj_price"]):
            pos["peak_adj_price"] = round(cur_adj, 2)

        entry_adj = float(pos["entry_adj_price"])
        cur_gross_ret = (cur_adj / entry_adj - 1.0) if entry_adj > 0 else 0.0
        peak_ret = (float(pos["peak_adj_price"]) / entry_adj - 1.0) if entry_adj > 0 else 0.0
        if peak_ret >= eff_trail_trigger:
            pos["trailing_active"] = True
            if not pos.get("partial_tp_taken", False):
                pos["stop_price"] = round(
                    max(float(pos["stop_price"]), entry_adj * (1.0 + rules.trailing_profit_floor_pct)),
                    2,
                )

        gross_val_vnd = float(pos["shares"]) * cur_adj * 1000.0
        est_exit_fee = gross_val_vnd * (config.sell_fee_rate + config.sell_tax_rate)
        pos["unrealized_pnl_vnd"] = round(gross_val_vnd - est_exit_fee - float(pos["cost_basis_vnd"]), 0)
        pos["unrealized_pnl_pct"] = round(
            (pos["unrealized_pnl_vnd"] / max(float(pos["cost_basis_vnd"]), 1.0)) * 100.0, 2
        )

        trail_dd = (
            eff_trail_dd_after_tp
            if pos.get("partial_tp_taken", False)
            else eff_trail_dd
        )

        ma20_now = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else cur_adj
        ma50_now = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else cur_adj
        is_dist_close_today = bool(
            float(feat.close_pos[idx]) < 0.45
            or float(feat.ret[idx]) <= -0.010
            or cur_adj < ma20_now * 0.995
        )
        stage3_exit_hit = bool(
            rules.enable_part3_stock_exit
            and d3.active
            and d3.stage_phase in ("Phase C", "Phase D", "Phase E")
            and d3.risk_score >= rules.stage3_exit_min_risk
            and is_dist_close_today
            and (cur_gross_ret * 100.0) >= rules.part3_exit_min_profit_pct
        )

        entry_ph_str = str(pos.get("entry_phase") or "")
        is_part2_pos = entry_ph_str.endswith("(Re-Accum)") or entry_ph_str.startswith("GĐ2")
        gd4_invalid_hit = bool(st_num == 4 and md4.risk_score >= rules.stage4_invalid_min_risk)
        wyckoff_invalid_hit = bool(
            gd4_invalid_hit
            or is_bearish_invalid_wyckoff(wy)
            or (
                is_part2_pos
                and cur_adj < ma50_now * 0.99
                and cur_gross_ret < 0.0
            )
            or (
                not is_part2_pos
                and (wy.phase_c.breakdown_hazard or sc.score_total < 48.0)
            )
        )

        full_exit_reason = ""
        if pos["bars_held"] >= rules.min_hold_bars_t_plus:
            if pos.get("pending_sell"):
                base_r = str(pos.get("pending_sell_reason") or "Lệnh chờ bán từ phiên kẹt sàn")
                full_exit_reason = f"{base_r} (Khớp sau phiên kẹt sàn)"
            elif cur_adj <= float(pos["stop_price"]):
                full_exit_reason = f"CẮT LỖ KỶ LUẬT (Thủng {cur_adj:.2f} <= {pos['stop_price']:.2f})"
            elif pos["trailing_active"] and cur_adj <= float(pos["peak_adj_price"]) * (1.0 - trail_dd):
                full_exit_reason = f"CHỐT LÃI TRAILING STOP (Chỉnh >{trail_dd*100:.1f}% từ đỉnh {pos['peak_adj_price']:.2f})"
            elif stage3_exit_hit:
                full_exit_reason = (
                    f"CHỐT ĐỈNH GĐ 3 PHÂN PHỐI ({d3.stage_phase}, rủi ro {d3.risk_score:.0f}/100)"
                )
            elif wyckoff_invalid_hit and cur_gross_ret < eff_trail_trigger:
                inv_tag = f"Chuyển GĐ 4 ({md4.stage_phase}, {md4.risk_score:.0f}đ)" if gd4_invalid_hit else f"{disp_phase}, điểm tụt còn {sc.score_total:.1f}"
                full_exit_reason = f"VÔ HIỆU HÓA WYCKOFF ({inv_tag})"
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
            if not pos.get("pending_sell"):
                pos["pending_sell"] = True
                pos["pending_sell_reason"] = full_exit_reason
            surviving_positions.append(pos)
            continue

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
                    code=code, sector=pos["sector"], entry_date=pos["entry_date"], exit_date=date_str,
                    entry_adj_price=float(pos["entry_adj_price"]), exit_adj_price=round(cur_adj, 2),
                    entry_raw_price=float(pos["entry_raw_price"]), exit_raw_price=round(cur_raw, 2),
                    shares=half_shares, entry_score=float(pos["entry_score"]), entry_phase=pos["entry_phase"],
                    entry_reason=pos["entry_reason"], exit_reason=part_reason, bars_held=int(pos["bars_held"]),
                    net_pnl_vnd=round(part_pnl_vnd, 0), net_pnl_pct=round(part_pnl_pct, 2), is_win=bool(part_pnl_vnd > 0),
                )))
                action_log.append(asdict(TradeActionLog(
                    date=date_str, action="SELL", code=code, price=round(cur_adj, 2), raw_price=round(cur_raw, 2),
                    shares=half_shares, value_vnd=round(part_gross, 0), fee_vnd=round(part_fee, 0),
                    score=sc.score_total, phase=disp_phase, reason=part_reason, pnl_pct=round(part_pnl_pct, 2),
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
                code=code, sector=pos["sector"], entry_date=pos["entry_date"], exit_date=date_str,
                entry_adj_price=float(pos["entry_adj_price"]), exit_adj_price=round(cur_adj, 2),
                entry_raw_price=float(pos["entry_raw_price"]), exit_raw_price=round(cur_raw, 2),
                shares=int(pos["shares"]), entry_score=float(pos["entry_score"]), entry_phase=pos["entry_phase"],
                entry_reason=pos["entry_reason"], exit_reason=exit_reason, bars_held=int(pos["bars_held"]),
                net_pnl_vnd=round(net_pnl_vnd, 0), net_pnl_pct=round(net_pnl_pct, 2), is_win=bool(net_pnl_vnd > 0),
            )))
            action_log.append(asdict(TradeActionLog(
                date=date_str, action="SELL", code=code, price=round(cur_adj, 2), raw_price=round(cur_raw, 2),
                shares=int(pos["shares"]), value_vnd=round(gross_val_vnd, 0), fee_vnd=round(exit_fee, 0),
                score=sc.score_total, phase=disp_phase, reason=exit_reason, pnl_pct=round(net_pnl_pct, 2),
            )))
            cooldowns[code] = rules.cooldown_bars
        else:
            surviving_positions.append(pos)

    # 2. Compute regime caps (FastBear + Macro M9 + Part 3 Market Distribution Guard)
    holdings_mv = sum(float(p["shares"]) * float(p["current_adj_price"]) * 1000.0 for p in surviving_positions)
    nav_now = cash + holdings_mv

    gates = compute_regime_buy_gates(
        eff_ctx,
        rules,
        macro_info=(macro_by_date or {}).get(date_str),
        mkt_dist_info=(mkt_dist_by_date or {}).get(date_str),
    )
    is_down_regime = gates["is_down_regime"]
    is_up_regime = gates["is_up_regime"]
    is_fast_bear = gates["is_fast_bear"]
    max_pos_allowed = gates["max_pos_allowed"]
    macro_score_bonus = gates["macro_score_bonus"]
    m9_triggered = gates["m9_triggered"]
    mkt_part3_warning = gates["mkt_part3_warning"]
    allow_part2_today = gates["allow_part2_today"]
    pos_weight = gates["pos_weight"]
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
            ok_pre, _ = _evaluate_buy_signal(
                feat, wy.phase_e.status, wy.is_pre_breakout, has_footprint, risk, sc, eff_ctx, idx, rules,
                score_bonus=macro_score_bonus,
                allow_part2_today=allow_part2_today,
            )
            if ok_pre:
                st_num, _, d3, _ = _eval_4stage_for_pos(feat, idx, base, wy)
                ok, reason = _evaluate_buy_signal(
                    feat, wy.phase_e.status, wy.is_pre_breakout, has_footprint, risk, sc, eff_ctx, idx, rules,
                    score_bonus=macro_score_bonus,
                    allow_part2_today=allow_part2_today,
                    cycle_stage_num=st_num,
                    dist_v4_risk=d3.risk_score,
                    dist_v4_active=d3.active,
                )
                if ok:
                    buy_candidates.append((sc.score_total, code, reason, feat, idx, base, wy, risk, sc))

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

    def _execute_forced_sell(weak_pos: Dict[str, Any], sell_reason: str) -> None:
        nonlocal cash, surviving_positions, used_slots, slots_free
        w_code = weak_pos["code"]
        w_feat, w_idx, _, w_wy, _, w_sc = eval_map[w_code]
        w_adj = float(w_feat.close[w_idx])
        w_raw = float(w_feat.raw_close[w_idx])
        w_gross = float(weak_pos["shares"]) * w_adj * 1000.0
        w_fee = w_gross * (config.sell_fee_rate + config.sell_tax_rate)
        w_net = w_gross - w_fee
        w_pnl_vnd = w_net - float(weak_pos["cost_basis_vnd"])
        w_pnl_pct = (w_pnl_vnd / max(float(weak_pos["cost_basis_vnd"]), 1.0)) * 100.0
        cash += w_net
        closed_trades.append(asdict(ClosedTrade(
            code=w_code, sector=weak_pos["sector"], entry_date=weak_pos["entry_date"], exit_date=date_str,
            entry_adj_price=float(weak_pos["entry_adj_price"]), exit_adj_price=round(w_adj, 2),
            entry_raw_price=float(weak_pos["entry_raw_price"]), exit_raw_price=round(w_raw, 2),
            shares=int(weak_pos["shares"]), entry_score=float(weak_pos["entry_score"]),
            entry_phase=weak_pos["entry_phase"], entry_reason=weak_pos["entry_reason"], exit_reason=sell_reason,
            bars_held=int(weak_pos["bars_held"]), net_pnl_vnd=round(w_pnl_vnd, 0),
            net_pnl_pct=round(w_pnl_pct, 2), is_win=bool(w_pnl_vnd > 0),
        )))
        action_log.append(asdict(TradeActionLog(
            date=date_str, action="SELL", code=w_code, price=round(w_adj, 2), raw_price=round(w_raw, 2),
            shares=int(weak_pos["shares"]), value_vnd=round(w_gross, 0), fee_vnd=round(w_fee, 0),
            score=w_sc.score_total, phase=weak_pos.get("current_phase", w_wy.current_phase), reason=sell_reason, pnl_pct=round(w_pnl_pct, 2),
        )))
        cooldowns[w_code] = rules.cooldown_bars
        surviving_positions = [p for p in surviving_positions if p["code"] != w_code]
        used_slots = sum(float(p.get("slot_weight", 0.5 if p.get("partial_tp_taken") else 1.0)) for p in surviving_positions)
        slots_free = round(float(max_pos_allowed) - used_slots, 2)

    did_sell_today = False
    if slots_free < 0.0 and surviving_positions:
        trigger_delev = False
        reason_tag = "Vĩ mô M9" if m9_triggered else ("Phân phối TT GĐ3" if mkt_part3_warning else ("FastBear" if is_fast_bear else eff_ctx.vnindex_regime))
        if rules.explicit_deleverage_mode == "always" and max_pos_allowed > 0:
            trigger_delev = True
        elif rules.explicit_deleverage_mode == "fastbear":
            trigger_delev = True
        elif rules.explicit_deleverage_mode == "conditional" and max_pos_allowed > 0 and buy_candidates and buy_candidates[0][0] >= rules.rotation_min_new_score:
            trigger_delev = True

        if trigger_delev:
            delev_cands: List[Tuple[float, float, Dict[str, Any]]] = []
            for p in surviving_positions:
                p_code = p["code"]
                if (
                    int(p["bars_held"]) >= max(rules.min_hold_bars_t_plus, 5)
                    and not p.get("partial_tp_taken", False)
                    and float(p.get("unrealized_pnl_pct", 0.0)) < 1.0
                    and p_code in eval_map
                ):
                    if rules.explicit_deleverage_mode == "conditional" and buy_candidates:
                        if (buy_candidates[0][0] - float(p.get("current_score", p["entry_score"]))) < rules.rotation_score_gap:
                            continue
                    p_feat, p_idx, _, _, _, _ = eval_map[p_code]
                    if not _is_eod_floor_locked(p_feat, p_idx):
                        delev_cands.append((float(p.get("current_score", p["entry_score"])), float(p.get("unrealized_pnl_pct", 0.0)), p))
            if delev_cands:
                delev_cands.sort(key=lambda item: (item[0], item[1]))
                weak_p = delev_cands[0][2]
                cur_sc = delev_cands[0][0]
                _execute_forced_sell(
                    weak_p,
                    f"HẠ TỶ TRỌNG CO SLOT ({reason_tag} giới hạn {max_pos_allowed} slot; cắt mã yếu {cur_sc:.1f}đ)",
                )
                did_sell_today = True

    can_rotate_today = rules.allow_rotation_in_sideways or eff_ctx.vnindex_regime != "SIDEWAYS"
    if not did_sell_today and can_rotate_today and max_pos_allowed > 0 and slots_free < 0.5 and buy_candidates and buy_candidates[0][0] >= rules.rotation_min_new_score:
        top_cand = buy_candidates[0]
        top_score, top_code = top_cand[0], top_cand[1]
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
                if _is_eod_floor_locked(p_feat, p_idx):
                    continue
                if rules.safe_rotation_guard:
                    p_slot = float(p.get("slot_weight", 1.0))
                    post_sale_slots = round(slots_free + p_slot, 2)
                    p_net = float(p["shares"]) * float(p_feat.close[p_idx]) * 1000.0 * (1.0 - config.sell_fee_rate - config.sell_tax_rate)
                    if not _can_fill_candidate(
                        top_cand, cash + p_net, nav_now, pos_weight, is_up_regime, post_sale_slots, config, rules
                    ):
                        continue
                rot_candidates.append((float(p.get("current_score", p["entry_score"])), float(p.get("unrealized_pnl_pct", 0.0)), p))
        if rot_candidates:
            rot_candidates.sort(key=lambda item: (item[0], item[1]))
            weak_pos = rot_candidates[0][2]
            w_sc_val = float(rot_candidates[0][0])
            _execute_forced_sell(
                weak_pos,
                f"ĐẢO HÀNG NÂNG CẤP (Nhường slot cho {top_code} {top_score:.1f}đ vs {w_sc_val:.1f}đ)",
            )

    if max_pos_allowed > 0 and slots_free >= 0.5 and cash > 5_000_000.0 and buy_candidates:
        for _, code, reason, feat, idx, base, wy, risk, sc in buy_candidates:
            if slots_free < 0.5:
                break
            is_part2_cand = sc.current_phase.endswith("(Re-Accum)")
            alloc_slot = _estimate_alloc_slot(is_up_regime, sc.score_total, slots_free, is_part2=is_part2_cand)
            target_alloc = min(nav_now * pos_weight * alloc_slot, cash / (1.0 + config.buy_fee_rate))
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
            target_px = max(risk.target_low, px_adj * (1.0 + eff_min_target))

            is_s2_buy = sc.current_phase.endswith("(Re-Accum)")
            entry_disp_phase = "GĐ2 • Phase D" if is_s2_buy else "GĐ1 • Phase D"
            surviving_positions.append(asdict(OpenPosition(
                code=code, sector=sc.sector, entry_date=date_str,
                entry_adj_price=round(px_adj, 2), entry_raw_price=round(px_raw, 2),
                shares=shares, cost_basis_vnd=round(total_cost_vnd, 0), entry_fee_vnd=round(buy_fee, 0),
                entry_score=sc.score_total, entry_phase=entry_disp_phase, entry_reason=full_entry_reason,
                stop_price=round(stop_px, 2), target_price=round(target_px, 2), peak_adj_price=round(px_adj, 2),
                trailing_active=False, bars_held=0, earliest_sell_bar_left=rules.min_hold_bars_t_plus,
                current_adj_price=round(px_adj, 2), current_raw_price=round(px_raw, 2),
                current_score=sc.score_total, current_phase=entry_disp_phase,
                unrealized_pnl_vnd=round(-buy_fee, 0),
                unrealized_pnl_pct=round((-buy_fee / total_cost_vnd) * 100.0, 2),
                last_updated=date_str, slot_weight=alloc_slot,
            )))
            action_log.append(asdict(TradeActionLog(
                date=date_str, action="BUY", code=code, price=round(px_adj, 2), raw_price=round(px_raw, 2),
                shares=shares, value_vnd=round(gross_buy_vnd, 0), fee_vnd=round(buy_fee, 0),
                score=sc.score_total, phase=entry_disp_phase, reason=full_entry_reason, pnl_pct=None,
            )))

    # Append daily NAV snapshot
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
        "regime": eff_ctx.vnindex_regime,
        "raw_regime": mkt_ctx.vnindex_regime,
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

    max_dd_pct = 0.0
    if nav_hist:
        arr = np.array([float(x["nav_vnd"]) for x in nav_hist], dtype=np.float64)
        peaks = np.maximum.accumulate(arr)
        dds = (arr / np.maximum(peaks, 1.0) - 1.0) * 100.0
        max_dd_pct = round(float(np.min(dds)), 2)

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
        "alpha_pct": round(total_ret_pct - vni_ret_pct, 2),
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
        "strategy_version": STRATEGY_VERSION,
        "start_date": start_date,
        "last_processed_date": "",
        "provisional_date": "",
        "provisional_session": "EOD_1530",
        "provisional_note_vi": "",
        "pre_provisional_snapshot": None,
        "initial_capital_vnd": rules.initial_capital_vnd,
        "cash_vnd": rules.initial_capital_vnd,
        "open_positions": [],
        "closed_trades": [],
        "action_log": [],
        "nav_history": [],
        "cooldowns": {},
    }


def _strip_provisional_meta(ledger: Dict[str, Any]) -> Dict[str, Any]:
    return {
        k: copy.deepcopy(v)
        for k, v in ledger.items()
        if k not in ("pre_provisional_snapshot", "provisional_date", "provisional_session", "provisional_note_vi")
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
    mkt_dist_by_date: Optional[Dict[str, Dict[str, Any]]] = None,
    session_mode: str = "EOD_FINAL",
) -> Dict[str, Any]:
    """Load persistent paper ledger supporting provisional 14:30 ATC execution & 15:30 EOD reconciliation."""
    base_dir = ledger_dir or (config.base_dir / "paper_trading")
    base_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = base_dir / "live_ledger.json"
    trades_csv_path = base_dir / "live_trades.csv"

    vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= cleaned.latest_date]
    latest_date = cleaned.latest_date
    norm_mode = "ATC_PROVISIONAL" if str(session_mode).upper().startswith("ATC") else "EOD_FINAL"

    existing_ledger = None
    if ledger_path.exists():
        loaded = json.loads(ledger_path.read_text(encoding="utf-8"))
        if loaded.get("strategy_version") == STRATEGY_VERSION:
            existing_ledger = loaded

    if existing_ledger is not None:
        ledger = existing_ledger
        prov_date = str(ledger.get("provisional_date") or "")
        pre_snap = ledger.get("pre_provisional_snapshot")
        # Roll back provisional snapshot before recomputing provisional ATC (14:30) or settling EOD (15:30)
        if isinstance(pre_snap, dict) and prov_date and prov_date <= latest_date:
            ledger = copy.deepcopy(pre_snap)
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
        macro_by_date = build_macro_m9_map(
            vni_dates,
            cache_dir=config.cache_dir,
            force_refresh_latest=True,
        )
    if rules.enable_part3_market_guard and mkt_dist_by_date is None and pending_dates:
        mkt_dist_by_date = build_market_distribution_map(cleaned.vnindex_df)

    prior_snap_for_prov: Optional[Dict[str, Any]] = None
    for d_str in pending_dates:
        if norm_mode == "ATC_PROVISIONAL" and d_str == latest_date:
            prior_snap_for_prov = _strip_provisional_meta(ledger)
        ledger = _step_day_portfolio(
            ledger, d_str, cleaned, features, config, rules,
            listed_only=True, macro_by_date=macro_by_date, mkt_dist_by_date=mkt_dist_by_date,
        )

    if norm_mode == "ATC_PROVISIONAL":
        if prior_snap_for_prov is not None:
            ledger["provisional_date"] = latest_date
            ledger["provisional_session"] = "ATC_1430"
            ledger["provisional_note_vi"] = (
                f"Đang tạm khớp phiên ATC ngày {latest_date} — sẽ tự sửa khớp đúng giá đóng cửa EOD lúc 15:30"
            )
            ledger["pre_provisional_snapshot"] = prior_snap_for_prov
            for pos in ledger.get("open_positions", []):
                if pos.get("entry_date") == latest_date and "[Tạm ATC 14:30]" not in str(pos.get("entry_reason", "")):
                    pos["entry_reason"] = f"[Tạm ATC 14:30] {pos.get('entry_reason', '')}".strip()
            for act in ledger.get("action_log", []):
                if act.get("date") == latest_date and "[Tạm ATC 14:30]" not in str(act.get("reason", "")):
                    act["reason"] = f"[Tạm ATC 14:30] {act.get('reason', '')}".strip()
        else:
            ledger.setdefault("provisional_date", "")
            ledger["provisional_session"] = "ATC_1430"
            ledger["provisional_note_vi"] = (
                f"Đã chốt phiên {latest_date} trước đó; đang theo dõi tín hiệu ATC trong phiên"
            )
            ledger["pre_provisional_snapshot"] = None
    else:
        ledger["provisional_date"] = ""
        ledger["provisional_session"] = "EOD_1530"
        ledger["provisional_note_vi"] = f"Đã chốt & đối chiếu chuẩn giá đóng cửa EOD ngày {latest_date}"
        ledger["pre_provisional_snapshot"] = None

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
    """Run exact same automated bot rules causally over trailing N sessions."""
    vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= cleaned.latest_date]
    if len(vni_dates) < 260:
        return _new_empty_ledger(start_date=cleaned.latest_date, rules=rules)

    sim_dates = vni_dates[-min(lookback_sessions, len(vni_dates) - 250) :]
    mkt_dist = build_market_distribution_map(cleaned.vnindex_df) if rules.enable_part3_market_guard else None
    ledger = _new_empty_ledger(start_date=sim_dates[0], rules=rules)
    for d_str in sim_dates:
        ledger = _step_day_portfolio(ledger, d_str, cleaned, features, config, rules, listed_only=False, mkt_dist_by_date=mkt_dist)
    return ledger


def build_paper_trading_payload(
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    config: ScannerConfig = DEFAULT_CONFIG,
    rules: PaperTradingRules = DEFAULT_PAPER_RULES,
    ledger_dir: Optional[Path] = None,
    force_recompute_shadow: bool = False,
    macro_by_date: Optional[Dict[str, Dict[str, Any]]] = None,
    session_mode: str = "EOD_FINAL",
) -> Dict[str, Any]:
    """Return unified persistent paper trading payload (V4.1 F5 strategy + provisional ATC / EOD state)."""
    del force_recompute_shadow
    vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= cleaned.latest_date]
    mkt_dist = build_market_distribution_map(cleaned.vnindex_df)
    if macro_by_date is None and rules.enable_macro_m9:
        macro_by_date = build_macro_m9_map(vni_dates, cache_dir=config.cache_dir)

    live_ledger = update_live_paper_trading(
        cleaned, features, config, rules, ledger_dir=ledger_dir,
        macro_by_date=macro_by_date, mkt_dist_by_date=mkt_dist,
        session_mode=session_mode,
    )

    latest_d = cleaned.latest_date
    latest_mkt_dist = mkt_dist.get(latest_d, {})
    latest_macro = (macro_by_date or {}).get(latest_d, {})

    return {
        "rules": {
            "strategy_version": STRATEGY_VERSION,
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
            "downgrade_uptrend_below_ma20": rules.downgrade_uptrend_below_ma20,
            "min_target_pct_uptrend": round(rules.min_target_pct_uptrend * 100, 1),
            "trailing_trigger_pct_uptrend": round(rules.trailing_trigger_pct_uptrend * 100, 1),
            "trailing_drawdown_pct_uptrend": round(rules.trailing_drawdown_pct_uptrend * 100, 1),
            "trailing_drawdown_after_tp_pct_uptrend": round(rules.trailing_drawdown_after_tp_pct_uptrend * 100, 1),
            "sideways_min_close_pos_pct": round(rules.sideways_min_close_pos * 100, 0),
            "sideways_require_vni_above_ma20": rules.sideways_require_vni_above_ma20,
            "sideways_min_inst_net_20d_bn": rules.sideways_min_inst_net_20d_bn,
            "sideways_min_ma200_ratio_pct": round(rules.sideways_min_ma200_ratio * 100, 0),
            "allow_rotation_in_sideways": rules.allow_rotation_in_sideways,
            "time_stop_bars": rules.time_stop_bars,
            "t_plus_min_hold_bars": rules.min_hold_bars_t_plus,
            "partial_tp_pct": round(rules.partial_tp_ratio * 100, 0),
            "allow_early_breakout": rules.allow_early_breakout,
            "use_bot_capped_rr": rules.use_bot_capped_rr,
            "enable_macro_m9": rules.enable_macro_m9,
            "macro_m9_max_positions": rules.macro_m9_max_positions,
            "macro_m9_score_bonus": rules.macro_m9_score_bonus,
            "macro_m9_active_today": bool(latest_macro.get("m9_active", False)),
            "enable_part2_reaccum": rules.enable_part2_reaccum,
            "part2_min_score": rules.part2_min_score,
            "block_stage3_max_risk": rules.block_stage3_max_risk,
            "block_stage4_downtrend": rules.block_stage4_downtrend,
            "enable_part3_stock_exit": rules.enable_part3_stock_exit,
            "part3_exit_min_profit_pct": rules.part3_exit_min_profit_pct,
            "stage3_exit_min_risk": rules.stage3_exit_min_risk,
            "stage4_invalid_min_risk": rules.stage4_invalid_min_risk,
            "enable_part3_market_guard": rules.enable_part3_market_guard,
            "part3_market_max_positions": rules.part3_market_max_positions,
            "market_part3_dist_days": int(latest_mkt_dist.get("dist_days_20", 0)),
            "market_part3_warning_today": bool(latest_mkt_dist.get("market_part3_warning", False)),
            "provisional_date": str(live_ledger.get("provisional_date") or ""),
            "provisional_session": str(live_ledger.get("provisional_session") or "EOD_1530"),
            "provisional_note_vi": str(live_ledger.get("provisional_note_vi") or ""),
        },
        "live": {
            "summary": summarize_paper_ledger(live_ledger),
            "provisional_date": str(live_ledger.get("provisional_date") or ""),
            "provisional_session": str(live_ledger.get("provisional_session") or "EOD_1530"),
            "provisional_note_vi": str(live_ledger.get("provisional_note_vi") or ""),
            "open_positions": live_ledger["open_positions"],
            "closed_trades": list(reversed(live_ledger["closed_trades"])),
            "action_log": list(reversed(live_ledger["action_log"])),
        },
    }
