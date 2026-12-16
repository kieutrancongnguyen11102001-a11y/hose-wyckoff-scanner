"""Automated EOD Paper-Trading Simulator integrating Wyckoff V4.1 F5 (3-Regime Adaptive, 4 Stages x 5 Phases A-E)."""

from __future__ import annotations

import copy
import datetime as dt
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
W1C_STRATEGY_VERSION = "W1C-1"  # Parallel paper-trading candidate: F5 + flat 25% slots + 1 Leader slot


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
    # Corporate action (dividend / bonus / split / rights) live buy guard — active from today onwards
    enable_dividend_buy_guard: bool = True
    dividend_guard_start_date: str = "2026-12-15"
    dividend_guard_lookahead_days: int = 12
    dividend_guard_lookback_days: int = 3
    dividend_guard_lookback_bars: int = 2
    # W1c candidate (chay giay song song): flat 25% NAV slots + 1 Leader slot. All OFF for the F5 bot.
    strategy_tag: str = ""                       # empty -> STRATEGY_VERSION
    flat_slot_sizing: bool = False               # True -> every F5 entry = 1.0 slot (no 0.5 / 1.5 sizing)
    leader_slots: int = 0                        # max concurrent Leader positions (W1c = 1)
    leader_top_liquidity: int = 30               # must rank in top-N by 20-day matched value
    leader_min_val20_vnd: float = 20_000_000_000.0
    leader_rank_universe_min_val20_vnd: float = 3_000_000_000.0
    leader_min_rank_120d: float = 80.0           # 120-day return percentile among liquid stocks
    leader_max_ext_ma20_pct: float = 30.0
    leader_stop_loss_pct: float = 0.10
    leader_trailing_pct: float = 0.20
    leader_exit_below_ma50_days: int = 2
    leader_exempt_deleverage: bool = True


DEFAULT_PAPER_RULES = PaperTradingRules()
W1C_PAPER_RULES = PaperTradingRules(
    strategy_tag=W1C_STRATEGY_VERSION,
    max_weight_normal=0.25,
    flat_slot_sizing=True,
    leader_slots=1,
)


def _strategy_version(rules: "PaperTradingRules") -> str:
    return rules.strategy_tag or STRATEGY_VERSION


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
    entry_type: str = "f5"          # "f5" (Wyckoff setup) | "leader" (W1c Leader slot)
    below_ma_count: int = 0         # consecutive closes below MA50 (Leader exit rule)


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


def check_dividend_buy_block(
    feat: StockFeatureSeries,
    risk: RiskAssessment,
    idx: int,
    rules: PaperTradingRules,
    eval_date_str: Optional[str] = None,
) -> Optional[str]:
    """Return block reason if a stock has upcoming/recent dividend, split, bonus, or rights adjustment."""
    if not rules.enable_dividend_buy_guard:
        return None
    cur_str = eval_date_str or (str(feat.dates[idx])[:10] if len(getattr(feat, "dates", [])) > idx else "")
    if cur_str and rules.dividend_guard_start_date and cur_str < rules.dividend_guard_start_date:
        return None

    try:
        cur_dt = dt.date.fromisoformat(cur_str[:10]) if cur_str else None
    except ValueError:
        cur_dt = None

    for ev in getattr(risk, "price_adjust_events", []) or []:
        ev_iso = str(ev)[:10]
        try:
            ev_dt = dt.date.fromisoformat(ev_iso)
        except ValueError:
            continue
        if cur_dt is None:
            return f"Chặn MUA cổ tức/cơ cấu giá ({ev})"
        delta_days = (ev_dt - cur_dt).days
        if -rules.dividend_guard_lookback_days <= delta_days <= rules.dividend_guard_lookahead_days:
            return f"Chặn MUA cổ tức/cơ cấu giá ({ev})"

    ex_arr = getattr(feat, "ex_event_flag", None)
    if ex_arr is not None and len(ex_arr) > idx:
        s_idx = max(0, idx - rules.dividend_guard_lookback_bars)
        if bool(np.any(ex_arr[s_idx : idx + 1])):
            return "Chặn MUA: Vừa qua phiên GDKHQ / chia tách trong 3 phiên"
    return None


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
    if check_dividend_buy_block(feat, risk, idx, rules) is not None:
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
    _, code, _, feat, idx, _, _, risk, sc = cand
    px_adj = float(feat.close[idx])
    if px_adj <= 0:
        return False
    is_part2_cand = sc.current_phase.endswith("(Re-Accum)")
    if rules.flat_slot_sizing:
        alloc_slot = 1.0 if slots_free_after_sale >= 1.0 else 0.5
    else:
        alloc_slot = _estimate_alloc_slot(is_up_regime, sc.score_total, slots_free_after_sale, is_part2=is_part2_cand)
    target_alloc = min(nav_now * pos_weight * alloc_slot, cash_avail / (1.0 + config.buy_fee_rate))
    target_alloc = min(target_alloc, risk.adtv20_vnd * config.max_adtv_participation)
    shares = (int(target_alloc / (px_adj * 1000.0)) // rules.lot_size) * rules.lot_size
    return shares >= rules.lot_size and (shares * px_adj * 1000.0 * (1.0 + config.buy_fee_rate)) <= cash_avail


def compute_leader_candidates(
    features: Dict[str, StockFeatureSeries],
    eval_map: Dict[str, Tuple[StockFeatureSeries, int, Any, Any, RiskAssessment, StockScoreResult]],
    date_str: str,
    rules: PaperTradingRules,
    excluded: Optional[set] = None,
) -> List[Dict[str, Any]]:
    """W1c Leader slot: top-liquidity stocks with top-20% 120-day strength in a clean MA20 > / MA50 > MA200 trend."""
    excluded = excluded or set()
    codes: List[str] = []
    ret120: List[float] = []
    val20: List[float] = []
    for code, feat in features.items():
        idx = feat.date_to_idx.get(date_str)
        if idx is None:
            continue
        v = float(feat.val_ma20[idx]) if not np.isnan(feat.val_ma20[idx]) else np.nan
        r = np.nan
        if idx >= 120:
            c0 = float(feat.close[idx - 120])
            if c0 > 0 and not np.isnan(c0):
                r = float(feat.close[idx]) / c0 - 1.0
        codes.append(code)
        ret120.append(r)
        val20.append(v)
    if not codes:
        return []
    s_ret = pd.Series(ret120, index=codes, dtype=float)
    s_val = pd.Series(val20, index=codes, dtype=float)
    rank120 = s_ret.where(s_val >= rules.leader_rank_universe_min_val20_vnd).rank(pct=True) * 100.0
    liq_order = s_val.fillna(-1.0).sort_values(ascending=False, kind="mergesort")
    liq_rank = {code: i + 1 for i, code in enumerate(liq_order.index[: max(0, rules.leader_top_liquidity)])}

    out: List[Dict[str, Any]] = []
    for code, lr in liq_rank.items():
        if code in excluded or code not in eval_map:
            continue
        feat, idx = eval_map[code][0], eval_map[code][1]
        rk = float(rank120.get(code, np.nan))
        v20 = float(s_val.get(code, np.nan))
        c = float(feat.close[idx])
        ma20, ma50, ma200 = float(feat.ma20[idx]), float(feat.ma50[idx]), float(feat.ma200[idx])
        if any(np.isnan(x) for x in (rk, v20, c, ma20, ma50, ma200)):
            continue
        if v20 < rules.leader_min_val20_vnd or rk < rules.leader_min_rank_120d:
            continue
        if not (c > ma20 and c > ma50 and ma50 > ma200):
            continue
        ext20 = (c / ma20 - 1.0) * 100.0 if ma20 > 0 else 999.0
        if ext20 > rules.leader_max_ext_ma20_pct:
            continue
        out.append({"code": code, "prio": 100.0 + rk * 0.1, "rank120": rk, "liq_rank": lr, "ext20": ext20, "val20": v20})
    out.sort(key=lambda x: (round(x["prio"], 4), round(x["val20"], 0)), reverse=True)
    return out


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


def _build_day_eval_map(
    date_str: str,
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    config: ScannerConfig,
    rules: PaperTradingRules,
    required_codes: Optional[set] = None,
    listed_only: bool = True,
    held_only: bool = False,
) -> Tuple[MarketContext, Dict[str, Tuple[StockFeatureSeries, int, Any, Any, RiskAssessment, StockScoreResult]]]:
    """Compute causal market context and per-stock quantitative Wyckoff evaluations for one date."""
    req_set = set(required_codes or set())
    mkt_ctx = compute_market_context(date_str, cleaned, features, listed_only=listed_only)
    is_down_tmp = mkt_ctx.vnindex_regime == "DOWNTREND"
    is_fb_tmp = is_down_tmp or (
        mkt_ctx.vnindex_close < mkt_ctx.vnindex_ma20
        and (
            mkt_ctx.vnindex_ret_5d < rules.fast_bear_vni_ret_5d
            or mkt_ctx.pct_above_ma20 < rules.fast_bear_breadth_ma20
        )
    )
    scan_universe = (not held_only) and (not (is_fb_tmp and rules.max_positions_downtrend <= 0))
    eval_map: Dict[str, Tuple[StockFeatureSeries, int, Any, Any, RiskAssessment, StockScoreResult]] = {}
    for code, feat in features.items():
        if not scan_universe and code not in req_set:
            continue
        meta = cleaned.stock_meta.get(code)
        if listed_only and (meta is None or not meta.is_listed):
            continue
        idx = feat.date_to_idx.get(date_str)
        if idx is None or idx < 220:
            continue
        val20 = float(feat.val_ma20[idx]) if not np.isnan(feat.val_ma20[idx]) else 0.0
        if val20 < 1.5e9 and code not in req_set:
            continue
        base = detect_accumulation_base(feat, idx, config)
        wy = classify_wyckoff_phase(feat, base, idx)
        risk = evaluate_stock_risk(
            feat, meta, base, wy, mkt_ctx, idx, config, check_events_and_admin=listed_only
        )
        sc = score_stock_candidate(feat, meta, base, wy, risk, mkt_ctx, idx, config)
        eval_map[code] = (feat, idx, base, wy, risk, sc)
    return mkt_ctx, eval_map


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
        mkt_ctx, eval_map = _build_day_eval_map(
            date_str, cleaned, features, config, rules,
            required_codes=held_init, listed_only=listed_only, held_only=False,
        )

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

        if str(pos.get("entry_type") or "f5") == "leader":
            # W1c Leader slot: hard stop, -20% trailing from peak, or 2 consecutive closes below MA50 (no partial TP)
            ld_entry = float(pos["entry_adj_price"])
            ld_gross = float(pos["shares"]) * cur_adj * 1000.0
            ld_fee_est = ld_gross * (config.sell_fee_rate + config.sell_tax_rate)
            pos["unrealized_pnl_vnd"] = round(ld_gross - ld_fee_est - float(pos["cost_basis_vnd"]), 0)
            pos["unrealized_pnl_pct"] = round((pos["unrealized_pnl_vnd"] / max(float(pos["cost_basis_vnd"]), 1.0)) * 100.0, 2)
            ld_ma50 = float(feat.ma50[idx])
            if not np.isnan(ld_ma50) and cur_adj < ld_ma50:
                pos["below_ma_count"] = int(pos.get("below_ma_count") or 0) + 1
            else:
                pos["below_ma_count"] = 0
            ld_peak = float(pos["peak_adj_price"])
            ld_reason = ""
            if pos["bars_held"] >= rules.min_hold_bars_t_plus:
                if pos.get("pending_sell"):
                    base_r = str(pos.get("pending_sell_reason") or "Lệnh chờ bán từ phiên kẹt sàn")
                    ld_reason = f"{base_r} (Khớp sau phiên kẹt sàn)"
                elif cur_adj <= float(pos["stop_price"]):
                    ld_reason = f"CẮT LỖ LEADER (Thủng {cur_adj:.2f} <= {float(pos['stop_price']):.2f})"
                elif ld_peak >= ld_entry and cur_adj <= ld_peak * (1.0 - rules.leader_trailing_pct):
                    ld_reason = f"CHỐT LEADER TRAILING (Chỉnh >{rules.leader_trailing_pct*100:.0f}% từ đỉnh {ld_peak:.2f})"
                elif int(pos["below_ma_count"]) >= rules.leader_exit_below_ma50_days:
                    ld_reason = f"THOÁT LEADER (Đóng cửa dưới MA50 {int(pos['below_ma_count'])} phiên liên tiếp)"
            if ld_reason and _is_eod_floor_locked(feat, idx):
                if not pos.get("pending_sell"):
                    pos["pending_sell"] = True
                    pos["pending_sell_reason"] = ld_reason
                surviving_positions.append(pos)
                continue
            if ld_reason:
                ld_net = ld_gross - ld_fee_est
                ld_pnl = ld_net - float(pos["cost_basis_vnd"])
                ld_pnl_pct = (ld_pnl / max(float(pos["cost_basis_vnd"]), 1.0)) * 100.0
                cash += ld_net
                closed_trades.append(asdict(ClosedTrade(
                    code=code, sector=pos["sector"], entry_date=pos["entry_date"], exit_date=date_str,
                    entry_adj_price=float(pos["entry_adj_price"]), exit_adj_price=round(cur_adj, 2),
                    entry_raw_price=float(pos["entry_raw_price"]), exit_raw_price=round(cur_raw, 2),
                    shares=int(pos["shares"]), entry_score=float(pos["entry_score"]), entry_phase=pos["entry_phase"],
                    entry_reason=pos["entry_reason"], exit_reason=ld_reason, bars_held=int(pos["bars_held"]),
                    net_pnl_vnd=round(ld_pnl, 0), net_pnl_pct=round(ld_pnl_pct, 2), is_win=bool(ld_pnl > 0),
                )))
                action_log.append(asdict(TradeActionLog(
                    date=date_str, action="SELL", code=code, price=round(cur_adj, 2), raw_price=round(cur_raw, 2),
                    shares=int(pos["shares"]), value_vnd=round(ld_gross, 0), fee_vnd=round(ld_fee_est, 0),
                    score=sc.score_total, phase=disp_phase, reason=ld_reason, pnl_pct=round(ld_pnl_pct, 2),
                )))
                cooldowns[code] = rules.cooldown_bars
            else:
                surviving_positions.append(pos)
            continue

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

    # W1c Leader slot candidates (only when leader_slots > 0 and effective regime is UPTREND); ranked ahead of F5 setups
    leader_candidates: List[Tuple[float, str, str, StockFeatureSeries, int, Any, Any, RiskAssessment, StockScoreResult]] = []
    if (
        rules.leader_slots > 0
        and max_pos_allowed > 0
        and eff_ctx.vnindex_regime == "UPTREND"
        and (slots_free >= 0.5 or len(surviving_positions) > 0)
    ):
        for row in compute_leader_candidates(features, eval_map, date_str, rules, excluded=held_codes | set(cooldowns)):
            feat_l, idx_l, base_l, wy_l, risk_l, sc_l = eval_map[row["code"]]
            reason_l = (
                f"[LEADER] Top {row['liq_rank']} thanh khoản khớp lệnh, RS 120 phiên {row['rank120']:.0f}/100, "
                f"giá > MA20 & MA50 > MA200 (cách MA20 {row['ext20']:+.1f}%)"
            )
            leader_candidates.append((row["prio"], row["code"], reason_l, feat_l, idx_l, base_l, wy_l, risk_l, sc_l))
    leader_code_set = {c[1] for c in leader_candidates}
    ranked_candidates = leader_candidates + buy_candidates
    ranked_kinds = ["leader"] * len(leader_candidates) + ["f5"] * len(buy_candidates)
    if buy_candidates:
        top_score: Optional[float] = buy_candidates[0][0]
    elif leader_candidates:
        top_score = leader_candidates[0][0]
    else:
        top_score = None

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
        elif rules.explicit_deleverage_mode == "conditional" and max_pos_allowed > 0 and top_score is not None and top_score >= rules.rotation_min_new_score:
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
                    and not (rules.leader_exempt_deleverage and str(p.get("entry_type") or "f5") == "leader")
                ):
                    if rules.explicit_deleverage_mode == "conditional" and top_score is not None:
                        if (top_score - float(p.get("current_score", p["entry_score"]))) < rules.rotation_score_gap:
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
    if not did_sell_today and can_rotate_today and max_pos_allowed > 0 and slots_free < 0.5 and top_score is not None and top_score >= rules.rotation_min_new_score:
        top_cand = ranked_candidates[0]
        top_code = top_cand[1]
        rot_candidates: List[Tuple[float, float, Dict[str, Any]]] = []
        for p in surviving_positions:
            p_code = p["code"]
            if (
                int(p["bars_held"]) >= max(rules.min_hold_bars_t_plus, 5)
                and not p.get("partial_tp_taken", False)
                and float(p.get("unrealized_pnl_pct", 0.0)) < 1.0
                and (top_score - float(p.get("current_score", p["entry_score"]))) >= rules.rotation_score_gap
                and p_code in eval_map
                and str(p.get("entry_type") or "f5") != "leader"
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
            rot_target = f"Leader {top_code}" if ranked_kinds[0] == "leader" else f"{top_code} {top_score:.1f}đ"
            _execute_forced_sell(
                weak_pos,
                f"ĐẢO HÀNG NÂNG CẤP (Nhường slot cho {rot_target} vs {w_sc_val:.1f}đ)",
            )

    if max_pos_allowed > 0 and slots_free >= 0.5 and cash > 5_000_000.0 and ranked_candidates:
        n_leader_open = sum(1 for p in surviving_positions if str(p.get("entry_type") or "f5") == "leader")
        for cand_kind, (_, code, reason, feat, idx, base, wy, risk, sc) in zip(ranked_kinds, ranked_candidates):
            if slots_free < 0.5:
                break
            if any(p["code"] == code for p in surviving_positions):
                continue
            is_leader_cand = cand_kind == "leader"
            is_part2_cand = sc.current_phase.endswith("(Re-Accum)")
            if is_leader_cand:
                if n_leader_open >= rules.leader_slots or _is_eod_ceiling_locked(feat, idx):
                    continue
                alloc_slot = 1.0 if slots_free >= 1.0 else 0.5
            elif rules.flat_slot_sizing:
                alloc_slot = 1.0 if slots_free >= 1.0 else 0.5
            else:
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
            if is_leader_cand:
                stop_px = px_adj * (1.0 - rules.leader_stop_loss_pct)
                target_px = 0.0  # Leader has no fixed target: rides trend until trailing / MA50 exit
                entry_disp_phase = "Leader dẫn dắt"
                n_leader_open += 1
            else:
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
                entry_type="leader" if is_leader_cand else "f5",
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
    """Compute live accuracy, P&L, drawdown, and detailed VN-Index benchmark statistics from a ledger."""
    init_cap = float(ledger.get("initial_capital_vnd", 1_000_000_000.0))
    cash = float(ledger.get("cash_vnd", init_cap))
    open_pos = ledger.get("open_positions", [])
    closed = ledger.get("closed_trades", [])
    nav_hist = ledger.get("nav_history", [])

    holdings_val = sum(float(p["shares"]) * float(p["current_adj_price"]) * 1000.0 for p in open_pos)
    nav = cash + holdings_val
    total_ret_pct = (nav / init_cap - 1.0) * 100.0 if init_cap > 0 else 0.0
    total_pnl_vnd = round(nav - init_cap, 0)

    n_closed = len(closed)
    wins = [t for t in closed if t["is_win"]]
    losses = [t for t in closed if not t["is_win"]]
    win_rate_pct = round(len(wins) / n_closed * 100.0, 1) if n_closed > 0 else None
    avg_pnl_pct = round(float(np.mean([t["net_pnl_pct"] for t in closed])), 2) if n_closed > 0 else 0.0
    realized_pnl_vnd = round(sum(float(t["net_pnl_vnd"]) for t in closed), 0)
    unrealized_pnl_vnd = round(sum(float(p["unrealized_pnl_vnd"]) for p in open_pos), 0)

    leader_closed = [
        t for t in closed
        if "Leader" in str(t.get("entry_phase", "")) or "[LEADER" in str(t.get("entry_reason", ""))
    ]
    leader_closed_count = len(leader_closed)
    leader_pnl_vnd = round(sum(float(t["net_pnl_vnd"]) for t in leader_closed), 0)

    gross_win = sum(float(t["net_pnl_vnd"]) for t in wins)
    gross_loss = abs(sum(float(t["net_pnl_vnd"]) for t in losses))
    profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_win > 0 else None)

    max_dd_pct = 0.0
    vni_max_dd_pct = 0.0
    vni_ret_pct = 0.0
    vni_start = 0.0
    vni_end = 0.0
    vni_curve: List[Dict[str, Any]] = []
    annual_vol_pct: Optional[float] = None
    vni_vol_pct: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    vni_sharpe_ratio: Optional[float] = None
    information_ratio: Optional[float] = None
    beta_vs_vni: Optional[float] = None
    corr_vs_vni: Optional[float] = None
    beat_vni_days = 0
    compare_vni_days = 0
    beat_vni_days_pct: Optional[float] = None
    avg_exposure_pct = 0.0
    monthly_vs_vnindex: List[Dict[str, Any]] = []
    regime_vs_vnindex: List[Dict[str, Any]] = []

    if nav_hist:
        arr = np.array([float(x["nav_vnd"]) for x in nav_hist], dtype=np.float64)
        peaks = np.maximum.accumulate(arr)
        dds = (arr / np.maximum(peaks, 1.0) - 1.0) * 100.0
        max_dd_pct = round(float(np.min(dds)), 2)

        vni_arr = np.array([float(x["vnindex"]) for x in nav_hist], dtype=np.float64)
        vni_peaks = np.maximum.accumulate(vni_arr)
        vni_dds = (vni_arr / np.maximum(vni_peaks, 1e-6) - 1.0) * 100.0
        vni_max_dd_pct = round(float(np.min(vni_dds)), 2)

        vni_start = float(vni_arr[0])
        vni_end = float(vni_arr[-1])
        vni_ret_pct = round((vni_end / vni_start - 1.0) * 100.0, 2) if vni_start > 0 else 0.0
        vni_curve = [
            {"time": x["time"], "value": round((float(x["vnindex"]) / vni_start) * 100.0, 2) if vni_start > 0 else 100.0}
            for x in nav_hist
        ]

        cash_arr = np.array([float(x.get("cash_vnd", 0.0)) for x in nav_hist], dtype=np.float64)
        eq_pcts = np.clip((1.0 - cash_arr / np.maximum(arr, 1.0)) * 100.0, 0.0, 100.0)
        avg_exposure_pct = round(float(np.mean(eq_pcts)), 1)

        nav_full = np.insert(arr, 0, init_cap if init_cap > 0 else arr[0])
        vni_full = np.insert(vni_arr, 0, vni_start if vni_start > 0 else 1.0)
        r_nav = nav_full[1:] / np.maximum(nav_full[:-1], 1.0) - 1.0
        r_vni = vni_full[1:] / np.maximum(vni_full[:-1], 1e-6) - 1.0

        if len(r_nav) >= 2:
            sd_nav = float(np.std(r_nav, ddof=1))
            sd_vni = float(np.std(r_vni, ddof=1))
            annual_vol_pct = round(sd_nav * np.sqrt(250.0) * 100.0, 2)
            vni_vol_pct = round(sd_vni * np.sqrt(250.0) * 100.0, 2)
            sharpe_ratio = round((float(np.mean(r_nav)) / sd_nav) * np.sqrt(250.0), 2) if sd_nav > 1e-12 else 0.0
            vni_sharpe_ratio = round((float(np.mean(r_vni)) / sd_vni) * np.sqrt(250.0), 2) if sd_vni > 1e-12 else 0.0

            active_diff = r_nav - r_vni
            sd_diff = float(np.std(active_diff, ddof=1))
            information_ratio = round((float(np.mean(active_diff)) / sd_diff) * np.sqrt(250.0), 2) if sd_diff > 1e-12 else 0.0

            var_vni = float(np.var(r_vni, ddof=1))
            if var_vni > 1e-12:
                cov_nv = float(np.cov(r_nav, r_vni)[0, 1])
                beta_vs_vni = round(cov_nv / var_vni, 2)
                corr_vs_vni = round(cov_nv / (sd_nav * sd_vni), 2) if (sd_nav > 1e-12 and sd_vni > 1e-12) else 0.0

            # Compare session-by-session returns after day-0 initial entry bar
            compare_vni_days = int(len(r_nav) - 1)
            beat_vni_days = int(np.sum(r_nav[1:] > r_vni[1:]))
            beat_vni_days_pct = round(beat_vni_days / compare_vni_days * 100.0, 1) if compare_vni_days > 0 else None

        # Monthly & Causal Ex-Ante 3-Regime Breakdown vs VN-Index
        month_buckets: Dict[str, List[float]] = {}
        reg_buckets: Dict[str, List[Any]] = {
            "UPTREND": [1.0, 1.0, 0, []],
            "SIDEWAYS": [1.0, 1.0, 0, []],
            "DOWNTREND": [1.0, 1.0, 0, []],
        }
        prev_nav = init_cap if init_cap > 0 else float(arr[0])
        prev_vni = vni_start if vni_start > 0 else 1.0
        prev_reg = str(nav_hist[0].get("regime") or "SIDEWAYS")
        prev_eq = 0.0

        for i_bar, snap in enumerate(nav_hist):
            cur_nav = float(snap["nav_vnd"])
            cur_vni = float(snap["vnindex"])
            g_nav = cur_nav / max(prev_nav, 1.0)
            g_vni = cur_vni / max(prev_vni, 1e-6)

            ym = str(snap.get("time") or "")[:7]
            if ym:
                if ym not in month_buckets:
                    month_buckets[ym] = [1.0, 1.0, 0.0]
                month_buckets[ym][0] *= g_nav
                month_buckets[ym][1] *= g_vni
                month_buckets[ym][2] += 1.0

            reg_key = prev_reg if prev_reg in reg_buckets else "SIDEWAYS"
            reg_buckets[reg_key][0] *= g_nav
            reg_buckets[reg_key][1] *= g_vni
            reg_buckets[reg_key][2] += 1
            reg_buckets[reg_key][3].append(prev_eq if i_bar > 0 else float(eq_pcts[0]))

            prev_nav = cur_nav
            prev_vni = cur_vni
            prev_reg = str(snap.get("regime") or "SIDEWAYS")
            prev_eq = float(eq_pcts[i_bar])

        for ym in sorted(month_buckets.keys()):
            b_ret = (month_buckets[ym][0] - 1.0) * 100.0
            v_ret = (month_buckets[ym][1] - 1.0) * 100.0
            monthly_vs_vnindex.append({
                "month": ym,
                "sessions": int(month_buckets[ym][2]),
                "bot_return_pct": round(b_ret, 2),
                "vni_return_pct": round(v_ret, 2),
                "alpha_pct": round(b_ret - v_ret, 2),
                "beat_vni": bool(b_ret > v_ret),
            })

        n_total_bars = max(len(nav_hist), 1)
        for reg_name in ("UPTREND", "SIDEWAYS", "DOWNTREND"):
            rb = reg_buckets[reg_name]
            cnt = int(rb[2])
            b_ret = (rb[0] - 1.0) * 100.0 if cnt > 0 else 0.0
            v_ret = (rb[1] - 1.0) * 100.0 if cnt > 0 else 0.0
            regime_vs_vnindex.append({
                "regime": reg_name,
                "sessions": cnt,
                "sessions_pct": round(cnt / n_total_bars * 100.0, 1),
                "bot_return_pct": round(b_ret, 2),
                "vni_return_pct": round(v_ret, 2),
                "alpha_pct": round(b_ret - v_ret, 2),
                "avg_exposure_pct": round(float(np.mean(rb[3])), 1) if rb[3] else 0.0,
                "beat_vni": bool(b_ret > v_ret) if cnt > 0 else False,
            })

    nav_curve = [{"time": x["time"], "value": float(x["nav_index"])} for x in nav_hist]
    vnindex_nav_vnd = round(init_cap * (1.0 + vni_ret_pct / 100.0), 0)
    vnindex_pnl_vnd = round(vnindex_nav_vnd - init_cap, 0)
    calmar_ratio = round(total_ret_pct / abs(max_dd_pct), 2) if abs(max_dd_pct) > 0.01 else None
    vni_calmar_ratio = round(vni_ret_pct / abs(vni_max_dd_pct), 2) if abs(vni_max_dd_pct) > 0.01 else None

    total_months = len(monthly_vs_vnindex)
    positive_months = sum(1 for m in monthly_vs_vnindex if m["bot_return_pct"] > 0)
    vni_positive_months = sum(1 for m in monthly_vs_vnindex if m["vni_return_pct"] > 0)
    beat_vni_months = sum(1 for m in monthly_vs_vnindex if m["beat_vni"])
    best_month_pct = max((m["bot_return_pct"] for m in monthly_vs_vnindex), default=None)
    worst_month_pct = min((m["bot_return_pct"] for m in monthly_vs_vnindex), default=None)
    vni_best_month_pct = max((m["vni_return_pct"] for m in monthly_vs_vnindex), default=None)
    vni_worst_month_pct = min((m["vni_return_pct"] for m in monthly_vs_vnindex), default=None)

    return {
        "start_date": ledger.get("start_date"),
        "last_processed_date": ledger.get("last_processed_date"),
        "sessions_count": len(nav_hist),
        "initial_capital_vnd": init_cap,
        "nav_vnd": round(nav, 0),
        "total_pnl_vnd": total_pnl_vnd,
        "cash_vnd": round(cash, 0),
        "holdings_value_vnd": round(holdings_val, 0),
        "cash_pct": round((cash / nav * 100.0) if nav > 0 else 100.0, 1),
        "avg_exposure_pct": avg_exposure_pct,
        "total_return_pct": round(total_ret_pct, 2),
        "vnindex_start": round(vni_start, 2),
        "vnindex_end": round(vni_end, 2),
        "vnindex_return_pct": vni_ret_pct,
        "vnindex_nav_vnd": vnindex_nav_vnd,
        "vnindex_pnl_vnd": vnindex_pnl_vnd,
        "alpha_pct": round(total_ret_pct - vni_ret_pct, 2),
        "alpha_pnl_vnd": round(total_pnl_vnd - vnindex_pnl_vnd, 0),
        "realized_pnl_vnd": realized_pnl_vnd,
        "unrealized_pnl_vnd": unrealized_pnl_vnd,
        "open_count": len(open_pos),
        "closed_count": n_closed,
        "win_count": len(wins),
        "loss_count": len(losses),
        "win_rate_pct": win_rate_pct,
        "avg_closed_ret_pct": avg_pnl_pct,
        "profit_factor": profit_factor,
        "leader_closed_count": leader_closed_count,
        "leader_pnl_vnd": leader_pnl_vnd,
        "max_drawdown_pct": max_dd_pct,
        "vnindex_max_drawdown_pct": vni_max_dd_pct,
        "drawdown_diff_vs_vni_pct": round(max_dd_pct - vni_max_dd_pct, 2),
        "calmar_ratio": calmar_ratio,
        "vnindex_calmar_ratio": vni_calmar_ratio,
        "annual_volatility_pct": annual_vol_pct,
        "vnindex_volatility_pct": vni_vol_pct,
        "sharpe_ratio": sharpe_ratio,
        "vnindex_sharpe_ratio": vni_sharpe_ratio,
        "information_ratio": information_ratio,
        "beta_vs_vnindex": beta_vs_vni,
        "correlation_vs_vnindex": corr_vs_vni,
        "beat_vni_days": beat_vni_days,
        "compare_vni_days": compare_vni_days,
        "beat_vni_days_pct": beat_vni_days_pct,
        "total_months": total_months,
        "positive_months": positive_months,
        "vni_positive_months": vni_positive_months,
        "beat_vni_months": beat_vni_months,
        "beat_vni_months_pct": round(beat_vni_months / total_months * 100.0, 1) if total_months > 0 else None,
        "best_month_pct": best_month_pct,
        "worst_month_pct": worst_month_pct,
        "vni_best_month_pct": vni_best_month_pct,
        "vni_worst_month_pct": vni_worst_month_pct,
        "monthly_vs_vnindex": monthly_vs_vnindex,
        "regime_vs_vnindex": regime_vs_vnindex,
        "nav_curve": nav_curve,
        "vni_curve": vni_curve,
    }


def _new_empty_ledger(start_date: str, rules: PaperTradingRules) -> Dict[str, Any]:
    return {
        "strategy_version": _strategy_version(rules),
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


def _reconcile_day_metrics_only(
    ledger: Dict[str, Any],
    date_str: str,
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    config: ScannerConfig,
    rules: PaperTradingRules,
    listed_only: bool = True,
    pre_snap: Optional[Dict[str, Any]] = None,
    strip_atc_tags: bool = True,
) -> Dict[str, Any]:
    """Update settled prices, P&L, cash & NAV on date_str WITHOUT placing/cancelling new trades (15:30 EOD rule)."""
    open_positions: List[Dict[str, Any]] = list(ledger.get("open_positions", []))
    closed_trades: List[Dict[str, Any]] = list(ledger.get("closed_trades", []))
    action_log: List[Dict[str, Any]] = list(ledger.get("action_log", []))
    cash = float(ledger.get("cash_vnd", rules.initial_capital_vnd))

    req_codes = {p["code"] for p in open_positions}
    req_codes.update(str(t["code"]) for t in closed_trades if str(t.get("exit_date") or "") == date_str)
    req_codes.update(str(a["code"]) for a in action_log if str(a.get("date") or "") == date_str)

    mkt_ctx, eval_map = _build_day_eval_map(
        date_str, cleaned, features, config, rules,
        required_codes=req_codes, listed_only=listed_only, held_only=True,
    )
    eff_ctx = resolve_effective_market_context(mkt_ctx, rules)
    is_eff_uptrend = eff_ctx.vnindex_regime == "UPTREND"
    eff_trail_trigger = rules.trailing_trigger_pct_uptrend if is_eff_uptrend else rules.trailing_trigger_pct
    eff_min_target = rules.min_target_pct_uptrend if is_eff_uptrend else rules.min_target_pct
    pre_pos_by_code = {
        str(p["code"]): p for p in (pre_snap.get("open_positions", []) if isinstance(pre_snap, dict) else [])
    }

    def _clean_reason(text: Any) -> str:
        s = str(text or "")
        return s.replace("[Tạm ATC 14:30] ", "").replace("[Tạm ATC 14:30]", "").strip() if strip_atc_tags else s

    # 1. Reconcile fill prices of any SELLs already triggered today (e.g. at 14:30 ATC) without cancelling/adding sells
    for ct in closed_trades:
        if str(ct.get("exit_date") or "") != date_str:
            continue
        code = str(ct.get("code") or "")
        ct["exit_reason"] = _clean_reason(ct.get("exit_reason"))
        ev = eval_map.get(code)
        if ev is None:
            continue
        feat, idx, base, wy, _risk, sc = ev
        new_px = float(feat.close[idx])
        new_raw = float(feat.raw_close[idx])
        shares = int(ct.get("shares") or 0)
        if shares <= 0 or new_px <= 0:
            continue

        matched_act = next(
            (
                a for a in reversed(action_log)
                if str(a.get("date") or "") == date_str
                and a.get("action") == "SELL"
                and str(a.get("code") or "") == code
                and int(a.get("shares") or 0) == shares
            ),
            None,
        )
        old_val = float(matched_act["value_vnd"]) if matched_act is not None else float(shares) * float(ct["exit_adj_price"]) * 1000.0
        old_fee = float(matched_act["fee_vnd"]) if matched_act is not None else old_val * (config.sell_fee_rate + config.sell_tax_rate)
        old_net = old_val - old_fee
        orig_cost_basis = old_net - float(ct.get("net_pnl_vnd") or 0.0)

        new_val = float(shares) * new_px * 1000.0
        new_fee = new_val * (config.sell_fee_rate + config.sell_tax_rate)
        new_net = new_val - new_fee
        cash += (new_net - old_net)
        new_pnl_vnd = new_net - orig_cost_basis
        new_pnl_pct = (new_pnl_vnd / max(orig_cost_basis, 1.0)) * 100.0

        ct["exit_adj_price"] = round(new_px, 2)
        ct["exit_raw_price"] = round(new_raw, 2)
        ct["net_pnl_vnd"] = round(new_pnl_vnd, 0)
        ct["net_pnl_pct"] = round(new_pnl_pct, 2)
        ct["is_win"] = bool(new_pnl_vnd > 0)
        if matched_act is not None:
            st_num, c_phase, _d3, _md4 = _eval_4stage_for_pos(feat, idx, base, wy)
            matched_act["price"] = round(new_px, 2)
            matched_act["raw_price"] = round(new_raw, 2)
            matched_act["value_vnd"] = round(new_val, 0)
            matched_act["fee_vnd"] = round(new_fee, 0)
            matched_act["score"] = sc.score_total
            matched_act["phase"] = f"GĐ{st_num} • {c_phase}"
            matched_act["reason"] = _clean_reason(matched_act.get("reason"))
            matched_act["pnl_pct"] = round(new_pnl_pct, 2)

    # 2. Reconcile fill prices of any BUYs opened at 14:30 ATC & mark-to-market all held positions cleanly
    for pos in open_positions:
        code = str(pos.get("code") or "")
        pos["entry_reason"] = _clean_reason(pos.get("entry_reason"))
        ev = eval_map.get(code)
        if ev is None:
            continue
        feat, idx, base, wy, risk, sc = ev
        day_is_new = str(pos.get("last_updated") or "") != date_str
        if day_is_new:
            _reconcile_ex_date_adjustment(pos, feat)
            pos["bars_held"] = int(pos.get("bars_held") or 0) + 1
            pos["earliest_sell_bar_left"] = max(0, rules.min_hold_bars_t_plus - int(pos["bars_held"]))

        st_num, c_phase, _d3, _md4 = _eval_4stage_for_pos(feat, idx, base, wy)
        disp_phase = f"GĐ{st_num} • {c_phase}"
        cur_adj = float(feat.close[idx])
        cur_raw = float(feat.raw_close[idx])

        if str(pos.get("entry_date") or "") == date_str and cur_adj > 0:
            old_cost = float(pos.get("cost_basis_vnd") or 0.0)
            shares = int(pos.get("shares") or 0)
            unit_cost = cur_adj * 1000.0 * (1.0 + config.buy_fee_rate)
            avail_cash = cash + old_cost
            if shares * unit_cost > avail_cash and unit_cost > 0:
                shares = (int(avail_cash / unit_cost) // rules.lot_size) * rules.lot_size
            new_gross = float(shares) * cur_adj * 1000.0
            new_fee = new_gross * config.buy_fee_rate
            new_cost = new_gross + new_fee
            cash = avail_cash - new_cost

            pos["shares"] = shares
            pos["entry_adj_price"] = round(cur_adj, 2)
            pos["entry_raw_price"] = round(cur_raw, 2)
            pos["cost_basis_vnd"] = round(new_cost, 0)
            pos["entry_fee_vnd"] = round(new_fee, 0)
            pos["entry_score"] = sc.score_total
            if str(pos.get("entry_type") or "f5") == "leader":
                pos["stop_price"] = round(cur_adj * (1.0 - rules.leader_stop_loss_pct), 2)
                pos["target_price"] = 0.0
            else:
                pos["stop_price"] = round(max(risk.invalidation_price, cur_adj * (1.0 - rules.max_stop_loss_pct)), 2)
                pos["target_price"] = round(max(risk.target_low, cur_adj * (1.0 + eff_min_target)), 2)
            pos["peak_adj_price"] = round(cur_adj, 2)

            buy_act = next(
                (
                    a for a in reversed(action_log)
                    if str(a.get("date") or "") == date_str and a.get("action") == "BUY" and str(a.get("code") or "") == code
                ),
                None,
            )
            if buy_act is not None:
                buy_act["price"] = round(cur_adj, 2)
                buy_act["raw_price"] = round(cur_raw, 2)
                buy_act["shares"] = shares
                buy_act["value_vnd"] = round(new_gross, 0)
                buy_act["fee_vnd"] = round(new_fee, 0)
                buy_act["score"] = sc.score_total
                buy_act["reason"] = _clean_reason(buy_act.get("reason"))
        else:
            pre_pos = pre_pos_by_code.get(code)
            base_peak = float(pre_pos["peak_adj_price"]) if pre_pos is not None else float(pos.get("peak_adj_price") or cur_adj)
            pos["peak_adj_price"] = round(max(base_peak, cur_adj), 2)
            entry_adj = float(pos.get("entry_adj_price") or cur_adj)
            peak_ret = (float(pos["peak_adj_price"]) / entry_adj - 1.0) if entry_adj > 0 else 0.0
            if str(pos.get("entry_type") or "f5") == "leader":
                # Leader: fixed stop, no F5 trailing floor; keep consecutive below-MA50 counter causal per session
                ld_ma50 = float(feat.ma50[idx])
                below = bool(not np.isnan(ld_ma50) and cur_adj < ld_ma50)
                if pre_pos is not None:
                    base_cnt = int(pre_pos.get("below_ma_count") or 0)
                    pos["below_ma_count"] = base_cnt + 1 if below else 0
                elif day_is_new:
                    pos["below_ma_count"] = int(pos.get("below_ma_count") or 0) + 1 if below else 0
            elif pre_pos is not None and not pos.get("partial_tp_taken", False):
                base_trail = bool(pre_pos.get("trailing_active", False))
                base_stop = float(pre_pos.get("stop_price") or pos.get("stop_price") or 0.0)
                pos["trailing_active"] = bool(base_trail or peak_ret >= eff_trail_trigger)
                if pos["trailing_active"]:
                    pos["stop_price"] = round(max(base_stop, entry_adj * (1.0 + rules.trailing_profit_floor_pct)), 2)
                else:
                    pos["stop_price"] = round(base_stop, 2)
            elif peak_ret >= eff_trail_trigger:
                pos["trailing_active"] = True
                if not pos.get("partial_tp_taken", False):
                    pos["stop_price"] = round(max(float(pos["stop_price"]), entry_adj * (1.0 + rules.trailing_profit_floor_pct)), 2)

        pos["current_adj_price"] = round(cur_adj, 2)
        pos["current_raw_price"] = round(cur_raw, 2)
        pos["current_score"] = sc.score_total
        pos["current_phase"] = disp_phase
        pos["last_updated"] = date_str
        gross_val_vnd = float(pos["shares"]) * cur_adj * 1000.0
        exit_fee_est = gross_val_vnd * (config.sell_fee_rate + config.sell_tax_rate)
        pos["unrealized_pnl_vnd"] = round(gross_val_vnd - exit_fee_est - float(pos["cost_basis_vnd"]), 0)
        pos["unrealized_pnl_pct"] = round((pos["unrealized_pnl_vnd"] / max(float(pos["cost_basis_vnd"]), 1.0)) * 100.0, 2)

    if strip_atc_tags:
        for act in action_log:
            if str(act.get("date") or "") == date_str:
                act["reason"] = _clean_reason(act.get("reason"))

    holdings_mv_end = sum(float(p["shares"]) * float(p["current_adj_price"]) * 1000.0 for p in open_positions)
    nav_end = cash + holdings_mv_end
    nav_history: List[Dict[str, Any]] = [x for x in ledger.get("nav_history", []) if str(x.get("time") or "") != date_str]
    nav_history.append({
        "time": date_str,
        "nav_vnd": round(nav_end, 0),
        "nav_index": round((nav_end / float(ledger["initial_capital_vnd"])) * 100.0, 2),
        "vnindex": round(mkt_ctx.vnindex_close, 2),
        "cash_vnd": round(cash, 0),
        "positions_count": len(open_positions),
        "regime": eff_ctx.vnindex_regime,
        "raw_regime": mkt_ctx.vnindex_regime,
    })

    ledger["last_processed_date"] = date_str
    ledger["cash_vnd"] = round(cash, 0)
    ledger["open_positions"] = open_positions
    ledger["closed_trades"] = closed_trades
    ledger["action_log"] = action_log
    ledger["nav_history"] = nav_history
    return ledger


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
    ledger_name: str = "live",
) -> Dict[str, Any]:
    """Load persistent ledger: Bot trades at 14:30 ATC (with macro M9); 15:30 EOD updates metrics/prices only."""
    base_dir = ledger_dir or (config.base_dir / "paper_trading")
    base_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = base_dir / f"{ledger_name}_ledger.json"
    trades_csv_path = base_dir / f"{ledger_name}_trades.csv"

    vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= cleaned.latest_date]
    latest_date = vni_dates[-1] if vni_dates else cleaned.latest_date
    raw_mode = str(session_mode or "EOD_FINAL").upper().strip()
    if raw_mode.startswith("ATC"):
        norm_mode = "ATC_PROVISIONAL"
    elif "WAIT" in raw_mode or "PREVIEW" in raw_mode or raw_mode.startswith("INTRADAY"):
        norm_mode = "INTRADAY_WAIT_ATC"
    else:
        norm_mode = "EOD_FINAL"

    existing_ledger = None
    if ledger_path.exists():
        loaded = json.loads(ledger_path.read_text(encoding="utf-8"))
        if loaded.get("strategy_version") == _strategy_version(rules):
            existing_ledger = loaded

    if existing_ledger is not None:
        ledger = existing_ledger
        prov_date = str(ledger.get("provisional_date") or "")
        prov_sess = str(ledger.get("provisional_session") or "")
        pre_snap = ledger.get("pre_provisional_snapshot")
        # Roll back provisional snapshot ONLY before ATC trading or un-traded preview (15:30 keeps 14:30 ATC trades intact!)
        if isinstance(pre_snap, dict) and prov_date and prov_date <= latest_date:
            if norm_mode == "ATC_PROVISIONAL" or (prov_sess != "ATC_1430" and norm_mode in ("INTRADAY_WAIT_ATC", "EOD_FINAL")):
                ledger = copy.deepcopy(pre_snap)
                pre_snap_active: Optional[Dict[str, Any]] = None
            else:
                pre_snap_active = pre_snap
        else:
            pre_snap_active = None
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
        prov_date = ""
        prov_sess = ""
        pre_snap_active = None

    if rules.enable_macro_m9 and macro_by_date is None:
        macro_by_date = build_macro_m9_map(
            vni_dates,
            cache_dir=config.cache_dir,
            force_refresh_latest=(norm_mode == "ATC_PROVISIONAL" or bool(pending_dates)),
        )
    if rules.enable_part3_market_guard and mkt_dist_by_date is None and pending_dates:
        mkt_dist_by_date = build_market_distribution_map(cleaned.vnindex_df)

    prior_snap_for_prov: Optional[Dict[str, Any]] = None
    if norm_mode == "ATC_PROVISIONAL":
        for d_str in pending_dates:
            if d_str == latest_date:
                prior_snap_for_prov = _strip_provisional_meta(ledger)
            ledger = _step_day_portfolio(
                ledger, d_str, cleaned, features, config, rules,
                listed_only=True, macro_by_date=macro_by_date, mkt_dist_by_date=mkt_dist_by_date,
            )
        if prior_snap_for_prov is not None:
            ledger["provisional_date"] = latest_date
            ledger["provisional_session"] = "ATC_1430"
            ledger["provisional_note_vi"] = (
                f"Bot đã quét vĩ mô & chạy giao dịch phiên ATC ngày {latest_date} — lúc 15:30 sẽ chỉ cập nhật số liệu chốt phiên"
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
                f"Đã xử lý phiên {latest_date} trước đó; đang hiển thị tín hiệu ATC trong phiên"
            )
            ledger["pre_provisional_snapshot"] = None
    elif norm_mode == "INTRADAY_WAIT_ATC":
        for d_str in pending_dates:
            if d_str < latest_date:
                ledger = _step_day_portfolio(
                    ledger, d_str, cleaned, features, config, rules,
                    listed_only=True, macro_by_date=macro_by_date, mkt_dist_by_date=mkt_dist_by_date,
                )
            else:
                prior_snap_for_prov = _strip_provisional_meta(ledger)
                ledger = _reconcile_day_metrics_only(
                    ledger, latest_date, cleaned, features, config, rules,
                    listed_only=True, pre_snap=prior_snap_for_prov, strip_atc_tags=False,
                )
        if prior_snap_for_prov is None and str(ledger.get("last_processed_date") or "") == latest_date:
            # Update preview prices cleanly without losing existing pre_provisional_snapshot
            ledger = _reconcile_day_metrics_only(
                ledger, latest_date, cleaned, features, config, rules,
                listed_only=True, pre_snap=pre_snap_active, strip_atc_tags=False,
            )
            prior_snap_for_prov = pre_snap_active
        keep_atc_tag = prov_sess == "ATC_1430" and prov_date == latest_date
        ledger["provisional_date"] = latest_date
        ledger["provisional_session"] = "ATC_1430" if keep_atc_tag else "INTRADAY_WAIT_ATC"
        ledger["provisional_note_vi"] = (
            f"Bot đã khớp phiên ATC ngày {latest_date} — 15:30 sẽ cập nhật giá chốt phiên (không mở/đóng lệnh mới)"
            if keep_atc_tag
            else f"Đang theo dõi trong phiên {latest_date} (chỉ cập nhật giá xem trước) — Bot sẽ giao dịch lúc 14:30 ATC & sửa số liệu lúc 15:30"
        )
        ledger["pre_provisional_snapshot"] = prior_snap_for_prov
    else:
        # 15:30 EOD_FINAL: Catch up missed past historical days (< latest_date), then on latest_date ONLY update metrics (NO new BUY/SELL)
        for d_str in pending_dates:
            if d_str < latest_date:
                ledger = _step_day_portfolio(
                    ledger, d_str, cleaned, features, config, rules,
                    listed_only=True, macro_by_date=macro_by_date, mkt_dist_by_date=mkt_dist_by_date,
                )
        ledger = _reconcile_day_metrics_only(
            ledger, latest_date, cleaned, features, config, rules,
            listed_only=True, pre_snap=pre_snap_active, strip_atc_tags=True,
        )
        ledger["provisional_date"] = ""
        ledger["provisional_session"] = "EOD_1530"
        ledger["provisional_note_vi"] = (
            f"Đã sửa & cập nhật số liệu chốt phiên EOD ngày {latest_date} lúc 15:30 (Bot không giao dịch ở 15:30)"
        )
        ledger["pre_provisional_snapshot"] = None

    ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    trade_cols = [
        "code", "sector", "entry_date", "exit_date", "entry_adj_price", "exit_adj_price",
        "entry_raw_price", "exit_raw_price", "shares", "entry_score", "entry_phase",
        "entry_reason", "exit_reason", "bars_held", "net_pnl_vnd", "net_pnl_pct", "is_win",
    ]
    trades_df = pd.DataFrame(ledger["closed_trades"]) if ledger["closed_trades"] else pd.DataFrame(columns=trade_cols)
    trades_df.to_csv(trades_csv_path, index=False, encoding="utf-8-sig")

    actions_csv_path = base_dir / f"{ledger_name}_actions.csv"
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
    include_candidate: bool = True,
) -> Dict[str, Any]:
    """Return unified persistent paper trading payload (V4.1 F5 bot + W1c parallel candidate + provisional ATC / EOD state)."""
    del force_recompute_shadow
    vni_dates = [d for d in cleaned.vnindex_df["date"].astype(str).tolist() if d <= cleaned.latest_date]
    mkt_dist = build_market_distribution_map(cleaned.vnindex_df)
    if macro_by_date is None and rules.enable_macro_m9:
        macro_by_date = build_macro_m9_map(
            vni_dates,
            cache_dir=config.cache_dir,
            force_refresh_latest=str(session_mode).upper().startswith("ATC"),
        )

    live_ledger = update_live_paper_trading(
        cleaned, features, config, rules, ledger_dir=ledger_dir,
        macro_by_date=macro_by_date, mkt_dist_by_date=mkt_dist,
        session_mode=session_mode,
    )

    latest_d = cleaned.latest_date
    latest_mkt_dist = mkt_dist.get(latest_d, {})
    latest_macro = (macro_by_date or {}).get(latest_d, {})

    candidate_block: Optional[Dict[str, Any]] = None
    if include_candidate:
        cand_rules = W1C_PAPER_RULES
        cand_ledger = update_live_paper_trading(
            cleaned, features, config, cand_rules, ledger_dir=ledger_dir,
            macro_by_date=macro_by_date, mkt_dist_by_date=mkt_dist,
            session_mode=session_mode, ledger_name="w1c",
        )
        candidate_block = {
            "name": "W1c",
            "rules": {
                "strategy_version": _strategy_version(cand_rules),
                "description_vi": (
                    "F5 giữ nguyên chế độ thị trường & bộ lọc; mỗi mã cố định 25% NAV; thêm 1 slot Leader "
                    "(top 30 thanh khoản khớp lệnh, RS 120 phiên ≥ 80, giá > MA20, MA50 > MA200)"
                ),
                "max_positions_normal": cand_rules.max_positions,
                "max_positions_sideways": cand_rules.max_positions_sideways,
                "max_weight_normal_pct": round(cand_rules.max_weight_normal * 100, 0),
                "flat_slot_sizing": cand_rules.flat_slot_sizing,
                "leader_slots": cand_rules.leader_slots,
                "leader_top_liquidity": cand_rules.leader_top_liquidity,
                "leader_min_val20_bn": round(cand_rules.leader_min_val20_vnd / 1e9, 1),
                "leader_min_rank_120d": cand_rules.leader_min_rank_120d,
                "leader_stop_loss_pct": round(cand_rules.leader_stop_loss_pct * 100, 1),
                "leader_trailing_pct": round(cand_rules.leader_trailing_pct * 100, 1),
                "leader_exit_below_ma50_days": cand_rules.leader_exit_below_ma50_days,
            },
            "live": {
                "summary": summarize_paper_ledger(cand_ledger),
                "provisional_date": str(cand_ledger.get("provisional_date") or ""),
                "provisional_session": str(cand_ledger.get("provisional_session") or "EOD_1530"),
                "open_positions": cand_ledger["open_positions"],
                "closed_trades": list(reversed(cand_ledger["closed_trades"])),
                "action_log": list(reversed(cand_ledger["action_log"])),
            },
        }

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
            "enable_dividend_buy_guard": rules.enable_dividend_buy_guard,
            "dividend_guard_start_date": rules.dividend_guard_start_date,
            "dividend_guard_lookahead_days": rules.dividend_guard_lookahead_days,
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
        "candidate": candidate_block,
    }
