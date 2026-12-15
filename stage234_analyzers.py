"""Quantitative Wyckoff Stage 2 (Markup), Stage 3 (Distribution), and Stage 4 (Markdown) analyzers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np

from indicator_engine import StockFeatureSeries
from structure_detector import (
    DistributionBoxStructure,
    MultiStageStructures,
    ReaccumBoxStructure,
    RedistributionBoxStructure,
)

# ==================== LABELS ====================

LABEL_M_A = "M-A. Mới thoát nền — kiểm tra lại hỗ trợ (Backup / BUEC)"
LABEL_M_B = "M-B. Tái tích lũy cuối nền — sát điểm bứt phá tiếp diễn"
LABEL_M_C = "M-C. Điều chỉnh lành mạnh về MA20/MA50 cạn cung"
LABEL_M_D = "M-D. Đang trong sóng đẩy bền vững — nâng chặn lãi (Trailing)"
LABEL_M_E = "M-E. Tăng quá mở rộng / nước rút — cảnh báo chốt lời dần"
LABEL_M_F = "M-F. Gãy cấu trúc tăng — chuyển kiểm tra Phân phối"

LABEL_D3_A = "D3-A. Phân phối sớm (Phase A / đầu Phase B)"
LABEL_D3_B = "D3-B. Phân phối giữa nền (Dao động lỏng, churning rõ)"
LABEL_D3_C = "D3-C. Phân phối cuối nền — sát điểm gãy (UTAD / LPSY)"
LABEL_D3_D = "D3-D. Đang phá vỡ nền (Breakdown / đầu Phase E)"
LABEL_D3_E = "D3-E. Hủy kịch bản phân phối (Chuyển Tái tích lũy / Vượt đỉnh)"
LABEL_D3_F = "D3-F. Chưa đủ bằng chứng phân phối"

LABEL_MD_A = "MD-A. Mới vào sóng giảm (Vừa gãy nền/MA lớn — Tránh tuyệt đối)"
LABEL_MD_B = "MD-B. Đang đè giá kéo dài (Cấu trúc LH/LL rõ — Blacklist)"
LABEL_MD_C = "MD-C. Tái phân phối / Bẫy hồi kỹ thuật (Cấm bắt đáy)"
LABEL_MD_D = "MD-D. Bán tháo cao trào / Quá bán sâu (Chỉ quan sát)"
LABEL_MD_E = "MD-E. Chững đà giảm & cạn cung (Chuyển sang Watchlist Phase A GĐ1)"
LABEL_MD_F = "MD-F. Chưa đủ bằng chứng xu hướng giảm"


# ==================== RESULT DATACLASSES ====================


@dataclass
class MarkupAssessment:
    """Complete Stage-2 Markup & Continuation quantitative diagnostic."""

    active: bool
    markup_state: str            # NHIP_1_BUEC, NHIP_2_SUSTAINED, NHIP_3_REACCUM, NHIP_4_OVEREXTENDED, BROKEN, NONE
    markup_label: str            # LABEL_M_A .. LABEL_M_F
    is_continuation: bool        # CONTINUATION / PULLBACK ENTRY priority group
    action_group: str            # One of 4 required action buckets
    score_total: float           # 0 - 100
    score_trend_20: float
    score_quality_20: float
    score_volume_15: float
    score_extension_15: float
    score_rs_15: float
    score_liq_rr_15: float
    score_band: str
    ext_ma20_pct: float
    ext_ma50_pct: float
    climax_risk: float           # 0 - 100
    hh_hl_count: int
    trailing_stop: float
    trailing_method: str         # Chandelier / MA20 / MA50
    support_level: float
    resistance_level: float
    dist_to_resistance_pct: float
    invalidation_price: float
    target_low: float
    target_high: float
    expected_rr: float
    dist_days_20: int
    false_signal_flags: List[str] = field(default_factory=list)
    highlights: List[str] = field(default_factory=list)
    missing_confirmations: List[str] = field(default_factory=list)
    stage_phase: str = "Phase B"
    stage_phase_desc: str = ""
    pullback_depth_pct: float = 0.0
    pullback_vol_contraction: float = 1.0
    up_down_vol_ratio_20: float = 1.0
    buec_spread_shrinking: bool = False
    buec_vol_below_ma20: bool = False
    buec_holding_above_base: bool = False
    ma_aligned_rising: bool = False
    reaccum_sos_detected: bool = False
    clv_weakening_at_high: bool = False
    ceil_days_20: int = 0
    rs_rank_20d: float = 50.0
    rs_rank_60d: float = 50.0
    stop_dist_pct: float = 0.0
    trailing_ma20: float = 0.0
    trailing_ma50: float = 0.0
    trailing_chandelier: float = 0.0


@dataclass
class DistributionV4Assessment:
    """Complete Stage-3 Distribution (Phase A-E) & Pre-Breakdown quantitative diagnostic."""

    active: bool
    dist_phase: str              # Phase A..E (Dist) or NONE
    phase_e_substate: str        # NONE, E1_EARLY_BREAKDOWN, E2_CONFIRMED_BREAKDOWN, E3_OVERSOLD_DROP, E4_SPRING_CANCELLED
    dist_label: str              # LABEL_D3_A .. LABEL_D3_F
    is_pre_breakdown: bool       # PRE-BREAKDOWN warning group
    action_group: str            # One of 4 required action buckets
    risk_score: float            # 0 - 100 (higher = higher breakdown hazard)
    score_context_20: float
    score_supply_20: float
    score_vol_imb_15: float
    score_lh_press_15: float
    score_rs_10: float
    score_utad_sow_10: float
    score_flow_liq_10: float
    risk_band: str
    phase_confidence: float
    reaccum_overlap_pct: float
    box_window: int
    support_level: float         # Bottom of distribution box (AR)
    resistance_level: float      # Top of distribution box (BC)
    dist_to_support_pct: float
    down_up_vol_ratio: float
    breakdown_trigger: float
    confirm_rule: str
    invalidation_price: float    # Above box top where distribution is negated
    next_support_if_broken: float
    est_downside_pct: float
    rs_status: str
    buying_climax: bool
    churning: bool
    utad_detected: bool
    sow_detected: bool
    lpsy_detected: bool
    false_signal_notes: List[str] = field(default_factory=list)
    highlights: List[str] = field(default_factory=list)
    missing_confirmations: List[str] = field(default_factory=list)
    stage_phase: str = "Phase A"
    stage_phase_desc: str = ""
    psy_detected: bool = False
    ar_detected: bool = False
    ar_drop_pct: float = 0.0
    st_detected: bool = False
    atr_expanding: bool = False
    box_width_pct: float = 0.0
    prior_rally_pct: float = 0.0
    churning_count: int = 0
    upper_wick_count: int = 0
    dist_days_20: int = 0
    weak_rally_vol: bool = False
    utad_excess_pct: float = 0.0
    utad_pullback_bars: int = 0
    utad_vol_ratio: float = 0.0
    utad_next_test_weak: bool = False
    lh_weak_test_detected: bool = False
    lh_count: int = 0
    failed_retest_floor: bool = False
    phase_e_substate_vi: str = "Chưa thủng hỗ trợ đáy hộp"


@dataclass
class MarkdownAssessment:
    """Complete Stage-4 Markdown, Blacklist & Late-Markdown Exhaustion Handoff diagnostic."""

    active: bool
    markdown_state: str          # NHIP_1_EARLY, NHIP_2_SUSTAINED, NHIP_3_REDIST, NHIP_4_EXHAUSTION, NONE
    markdown_label: str          # LABEL_MD_A .. LABEL_MD_F
    group_type: str              # BLACKLIST_AVOID, LATE_MARKDOWN_WATCHLIST, NONE
    risk_score: float            # 0 - 100 (higher = deeper downtrend / trap risk)
    exhaustion_score: float      # 0 - 100 (>= 70 qualifies for Late Markdown Watchlist)
    score_lh_ll_20: float
    score_sell_bars_20: float
    score_redist_15: float
    score_rs_weak_15: float
    score_liq_flow_15: float
    score_no_bottom_15: float
    risk_band: str
    ma20_slope_5d: float
    ma50_slope_10d: float
    heavy_down_days_30: int
    floor_days_20: int
    bounce_trap_resistance: float
    threatened_low: float
    dist_to_low_pct: float
    up_down_vol_ratio: float
    invalidation_price: float    # Price above which downtrend hypothesis cancels
    action_note: str
    missing_phase_a_signals: List[str] = field(default_factory=list)
    false_signal_notes: List[str] = field(default_factory=list)
    highlights: List[str] = field(default_factory=list)
    stage_phase: str = "Phase A"
    stage_phase_desc: str = ""
    broke_floor_or_ma_high_vol: bool = False
    ma_bear_aligned_falling: bool = False
    ma100_slope_10d: float = 0.0
    lh_ll_count: int = 0
    rejection_count_ma: int = 0
    redist_green_vol_weak: bool = False
    redist_no_hl_chain: bool = False
    redist_new_sow: bool = False
    rs_rank_20d: float = 50.0
    rs_bottom_20pct: bool = False
    ext_ma20_pct: float = 0.0
    rsi14: float = 50.0
    capitulation_sc_prelim: bool = False
    selling_dryup_divergence: bool = False
    bull_rsi_divergence: bool = False


# ==================== HELPERS ====================


def _clip(v: float, lo: float, hi: float) -> float:
    return float(max(lo, min(hi, v)))


def _lin(val: float, lo_x: float, hi_x: float, max_pts: float) -> float:
    if hi_x == lo_x:
        return 0.0
    return _clip((val - lo_x) / (hi_x - lo_x), 0.0, 1.0) * max_pts


def _swing_points(arr: np.ndarray, is_high: bool, order: int = 3) -> List[Tuple[int, float]]:
    pts: List[Tuple[int, float]] = []
    n = len(arr)
    if n < 2 * order + 1:
        return pts
    for i in range(order, n - order):
        sl = arr[i - order : i + order + 1]
        cond = arr[i] >= np.max(sl) if is_high else arr[i] <= np.min(sl)
        if cond and (not pts or i - pts[-1][0] >= 4):
            pts.append((i, float(arr[i])))
    return pts


def _count_hh_hl(feat: StockFeatureSeries, idx: int, lookback: int = 90) -> Tuple[int, int]:
    """Return (hh_hl_bull_pairs, lh_ll_bear_pairs) over lookback bars up to idx."""
    s = max(0, idx - lookback + 1)
    hi_pts = _swing_points(feat.high[s : idx + 1], is_high=True, order=3)
    lo_pts = _swing_points(feat.low[s : idx + 1], is_high=False, order=3)
    hh = sum(1 for k in range(1, len(hi_pts)) if hi_pts[k][1] > hi_pts[k - 1][1] * 1.005)
    hl = sum(1 for k in range(1, len(lo_pts)) if lo_pts[k][1] > lo_pts[k - 1][1] * 1.005)
    lh = sum(1 for k in range(1, len(hi_pts)) if hi_pts[k][1] < hi_pts[k - 1][1] * 0.995)
    ll = sum(1 for k in range(1, len(lo_pts)) if lo_pts[k][1] < lo_pts[k - 1][1] * 0.995)
    return min(hh, hl), min(lh, ll)


# ==================== STAGE 2: MARKUP & RE-ACCUMULATION ====================


def analyze_stage2_markup(
    feat: StockFeatureSeries,
    idx: int,
    structures: MultiStageStructures,
    precomputed_dist_v4: Optional[DistributionV4Assessment] = None,
) -> MarkupAssessment:
    """Evaluate Stage-2 Markup states (BUEC, Sustained, Re-accum 15/25/40/60, Overextended) & score 0-100."""
    c_now = float(feat.close[idx])
    ma20 = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else c_now
    ma50 = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else c_now
    ma100 = float(feat.ma100[idx]) if not np.isnan(feat.ma100[idx]) else ma50
    ma200 = float(feat.ma200[idx]) if not np.isnan(feat.ma200[idx]) else ma100
    atr = float(feat.atr14[idx]) if not np.isnan(feat.atr14[idx]) else c_now * 0.025
    ext20 = float(feat.ext_ma20_pct[idx]) if len(feat.ext_ma20_pct) > idx else ((c_now / max(ma20, 1e-9) - 1.0) * 100.0)
    ext50 = float(feat.ext_ma50_pct[idx]) if len(feat.ext_ma50_pct) > idx else ((c_now / max(ma50, 1e-9) - 1.0) * 100.0)
    s20 = float(feat.ma20_slope_5d[idx]) if len(feat.ma20_slope_5d) > idx else 0.0
    s50 = float(feat.ma50_slope_10d[idx]) if len(feat.ma50_slope_10d) > idx else 0.0
    s100 = float(feat.ma100_slope_10d[idx]) if len(feat.ma100_slope_10d) > idx else 0.0

    # Trailing stop (Chandelier Exit HH22 - 2.5*ATR vs MA20)
    hh22 = float(np.max(feat.high[max(0, idx - 21) : idx + 1]))
    chandelier = max(0.01, hh22 - 2.5 * atr)
    trailing_stop = round(max(chandelier, ma50 * 0.985) if c_now > ma50 else chandelier, 2)
    trailing_method = "Chandelier (HH22-2.5ATR)" if trailing_stop == round(chandelier, 2) else "MA50 Động"

    hh_hl, _ = _count_hh_hl(feat, idx, lookback=90)
    ma_stack_bull = bool(ma50 > ma200 * 1.005 and ma50 >= ma100 * 0.99 and s50 > -0.2)
    ma_aligned_rising = bool(c_now >= ma20 * 0.985 and ma20 > ma50 and ma50 > ma100 and s20 >= -0.15 and s50 > 0.0 and s100 >= -0.15)
    in_uptrend_zone = bool(c_now >= ma50 * 0.95 and (ma_stack_bull or (c_now > ma200 * 1.01 and ma20 > ma50)))
    clv_arr = feat.clv if len(feat.clv) > idx else feat.close_pos

    # BUEC check: broke above Stage-1 resistance in last 18 bars, now gently testing near base top
    base = structures.accum_base
    is_buec = False
    buec_spread_shrinking = bool(float(np.nanmean(feat.spread_atr[max(0, idx - 3) : idx + 1])) <= 0.98)
    buec_vol_below_ma20 = bool(float(np.mean(feat.vol_ratio20[max(0, idx - 2) : idx + 1])) < 1.0)
    buec_holding_above_base = False
    if base.found and idx - base.start_idx >= 30 and c_now >= base.resistance_level * 0.985:
        recent_bo = any(feat.close[k] > base.resistance_level * 1.015 for k in range(max(base.start_idx, idx - 18), idx + 1))
        dist_above_base_r = (c_now / base.resistance_level - 1.0) * 100.0 if base.resistance_level > 0 else 99.0
        buec_holding_above_base = bool(recent_bo and c_now >= base.resistance_level * 0.985)
        if recent_bo and -1.5 <= dist_above_base_r <= 5.5 and feat.vol_ratio20[idx] <= 1.25 and ma20 >= ma50 * 0.985:
            is_buec = True

    rebox: ReaccumBoxStructure = structures.reaccum_box
    dist_days20 = int(feat.dist_days_20[idx]) if len(feat.dist_days_20) > idx else 0
    ceil20 = int(feat.ceil_days_20[idx]) if len(feat.ceil_days_20) > idx else 0

    reaccum_sos_detected = False
    if rebox.found and idx > rebox.start_idx + 4:
        half_i = rebox.start_idx + max(2, rebox.window_size // 2)
        for k in range(min(half_i, idx), idx + 1):
            if feat.ret[k] >= 0.018 and clv_arr[k] >= 0.60 and feat.vol_ratio20[k] >= 1.22:
                reaccum_sos_detected = True
                break

    clv_weakening_at_high = bool(
        ext20 >= 10.0
        and np.any((feat.vol_ratio20[max(0, idx - 4) : idx + 1] >= 1.8) & (clv_arr[max(0, idx - 4) : idx + 1] < 0.45))
    )

    # Climax Risk (0-100): overextension above MA20/MA50 + ceiling bursts + weak close on massive vol
    climax = 0.0
    if ext20 >= 15.0:
        climax += min(40.0, 15.0 + (ext20 - 15.0) * 2.5)
    elif ext20 >= 11.0:
        climax += (ext20 - 11.0) * 3.0
    if ext50 >= 30.0:
        climax += min(30.0, 12.0 + (ext50 - 30.0) * 1.2)
    if ceil20 >= 2:
        climax += min(20.0, ceil20 * 7.5)
    if feat.vol_ratio20[idx] >= 2.2 and feat.close_pos[idx] < 0.45 and ext20 >= 10.0:
        climax += 20.0
    climax = round(min(100.0, climax), 1)

    # Anti-false-signal checks for Stage 2
    false_flags: List[str] = []
    # 1. Negative effort-result divergence: rising price peaks with shrinking volume trend
    neg_vol_div = False
    if idx >= 35:
        v_early = float(np.mean(feat.volume[idx - 34 : idx - 15]))
        v_late = float(np.mean(feat.volume[idx - 14 : idx + 1]))
        p_early = float(np.max(feat.high[idx - 34 : idx - 15]))
        p_late = float(np.max(feat.high[idx - 14 : idx + 1]))
        if p_late > p_early * 1.04 and v_late < v_early * 0.72:
            neg_vol_div = True
            false_flags.append("Phân kỳ âm khối lượng qua nhịp tăng gần nhất")

    # 2. >= 3 distribution days in 20 bars
    if dist_days20 >= 3:
        false_flags.append(f"Xuất hiện {dist_days20} phiên phân phối trong 20 phiên")

    # 3. Closed below MA20 >=2 bars with heavy vol break (>= 1.5x MA20)
    ma20_break = False
    if idx >= 5:
        below20_bars = int(np.sum(feat.close[idx - 2 : idx + 1] < feat.ma20[idx - 2 : idx + 1]))
        heavy_break = any(
            feat.close[k] < feat.ma20[k] and feat.vol_ratio20[k] >= 1.50
            for k in range(idx - 4, idx + 1)
        )
        if below20_bars >= 2 and heavy_break:
            ma20_break = True
            false_flags.append("Thủng MA20 kèm khối lượng bán >= 1.5x TB20 chưa lấy lại được")

    # 4. Repeated upper wicks near top
    upper_wicks = int(np.sum((feat.close_pos[max(0, idx - 9) : idx + 1] < 0.35) & (feat.vol_ratio20[max(0, idx - 9) : idx + 1] >= 1.25)))
    if upper_wicks >= 3:
        false_flags.append(f"Biến động lỏng: {upper_wicks} phiên râu nến trên dài KL cao")

    # Support / Resistance / Invalidation / R:R for Stage 2
    if is_buec:
        sup = round(base.resistance_level * 0.99, 2)
        res = round(float(np.max(feat.high[max(base.start_idx, idx - 15) : idx + 1])), 2)
    elif rebox.found:
        sup = rebox.support_level
        res = rebox.resistance_level
    else:
        sup = round(max(ma20 * 0.98, float(np.min(feat.low[max(0, idx - 14) : idx + 1]))), 2)
        res = round(float(np.max(feat.high[max(0, idx - 19) : idx + 1])), 2)
    res = max(res, c_now * 1.005)
    inv_px = round(max(0.01, min(sup * 0.985, c_now - max(1.3 * atr, 0.03 * c_now))), 2)
    stop_dist_pct = (c_now - inv_px) / c_now * 100.0 if c_now > 0 else 0.0
    if stop_dist_pct > 10.5 and in_uptrend_zone:
        false_flags.append(f"Khoảng cách cắt lỗ quá xa ({stop_dist_pct:.1f}% > 10%) dễ kẹt biên ±7%/T+2.5")

    dist_r = (res - c_now) / c_now * 100.0 if c_now > 0 else 0.0
    box_h = max(res - sup, 2.5 * atr)
    tgt_lo = round(max(res * 1.05, c_now + 0.8 * box_h, c_now * 1.08), 2)
    tgt_hi = round(max(res * 1.10, c_now + 1.3 * box_h, c_now * 1.14), 2)
    rr = round(max(0.0, 0.5 * (tgt_lo + tgt_hi) - c_now) / max(c_now - inv_px, c_now * 0.02), 2)

    # Determine 1 of 4 Markup States (+ Broken)
    is_broken = bool((c_now < ma50 * 0.97 and s50 < 0) or (ma20_break and c_now < ma50))
    healthy_ma20_pb = bool(
        in_uptrend_zone
        and not is_broken
        and float(np.min(feat.low[max(0, idx - 4) : idx + 1])) <= ma20 * 1.015
        and c_now >= ma20 * 0.98
        and -1.0 <= ext20 <= 4.5
        and float(np.mean(feat.vol_ratio20[max(0, idx - 3) : idx + 1])) <= 0.95
    )

    if not in_uptrend_zone and not is_buec:
        state = "NONE"
        label = LABEL_M_F
        active = False
    elif is_broken or (precomputed_dist_v4 is not None and precomputed_dist_v4.risk_score >= 65.0):
        state = "BROKEN"
        label = LABEL_M_F
        active = False
    elif ext20 >= 15.0 or ext50 >= 30.0 or climax >= 55.0:
        state = "NHIP_4_OVEREXTENDED"
        label = LABEL_M_E
        active = True
    elif is_buec:
        state = "NHIP_1_BUEC"
        label = LABEL_M_A
        active = True
    elif rebox.found:
        state = "NHIP_3_REACCUM"
        label = LABEL_M_B if (-1.5 <= rebox.dist_to_resistance_pct <= 5.5 and rebox.atr_contraction <= 1.02) else LABEL_M_C
        active = True
    elif healthy_ma20_pb:
        state = "NHIP_2_SUSTAINED"
        label = LABEL_M_C
        active = True
    else:
        state = "NHIP_2_SUSTAINED"
        label = LABEL_M_D
        active = True

    # Score /100 (exact Stage-2 rubric: 20 + 20 + 15 + 15 + 15 + 15)
    # 1. Trend structure HH/HL & MA alignment (20)
    ma_align_pts = (3.5 if c_now > ma20 else 0.0) + (3.5 if ma20 > ma50 else 0.0) + (3.0 if ma50 > ma100 > ma200 else (1.5 if ma50 > ma200 else 0.0))
    slope_pts = _lin(s50, -0.5, 2.5, 5.0) + _lin(s20, -0.5, 2.5, 2.0)
    hh_pts = _clip(hh_hl * 1.5, 0.0, 3.0)
    sc_trend = _clip(ma_align_pts + slope_pts + hh_pts, 0.0, 20.0)

    # 2. Re-accumulation / Pullback quality (20)
    if rebox.found:
        tight_pts = _lin(rebox.width_pct, 16.5, 6.5, 10.0)
        atr_c_pts = _lin(rebox.atr_contraction, 1.08, 0.65, 6.0)
        dur_pts = 4.0 if 20 <= rebox.window_size <= 45 else 2.5
        sc_qual = _clip(tight_pts + atr_c_pts + dur_pts, 0.0, 20.0)
    elif is_buec or healthy_ma20_pb:
        pb_depth = max(0.0, (float(np.max(feat.high[max(0, idx - 19) : idx + 1])) - c_now) / max(c_now, 1e-9) * 100.0)
        sc_qual = _clip(_lin(pb_depth, 14.0, 3.0, 12.0) + (6.0 if is_buec else 4.5), 0.0, 20.0)
    else:
        sc_qual = 8.0 if active else 3.0

    # 3. Volume & supply/demand behavior (15)
    up_20 = feat.vol_ratio20[max(0, idx - 19) : idx + 1][feat.ret[max(0, idx - 19) : idx + 1] > 0.002]
    dn_20 = feat.vol_ratio20[max(0, idx - 19) : idx + 1][feat.ret[max(0, idx - 19) : idx + 1] < -0.002]
    up_m = float(np.mean(up_20)) if len(up_20) else 0.9
    dn_m = float(np.mean(dn_20)) if len(dn_20) else 0.9
    up_dn_20 = up_m / max(dn_m, 0.1)
    dry_low_pts = _lin(dn_m, 1.15, 0.55, 6.0)
    sc_vol = _clip(_lin(up_dn_20, 0.85, 1.65, 9.0) + dry_low_pts, 0.0, 15.0)

    # 4. Extension & proximity to entry pivot (15): reward 0..5% above MA20/pivot, penalize > 12-15%
    if 0.0 <= ext20 <= 5.5:
        ext_pts = 9.0
    elif -1.5 <= ext20 < 0.0 or (5.5 < ext20 <= 9.0):
        ext_pts = 6.0
    elif ext20 > 12.0:
        ext_pts = max(0.0, 4.0 - (ext20 - 12.0) * 0.6)
    else:
        ext_pts = 3.0
    piv_prox_pts = 6.0 if -1.0 <= dist_r <= 5.0 else _lin(abs(dist_r - 2.0), 12.0, 2.0, 6.0)
    sc_ext = _clip(ext_pts + piv_prox_pts, 0.0, 15.0)

    # 5. RS percentile vs VN-Index (15)
    rk20 = float(feat.rs_rank_20d[idx]) if len(feat.rs_rank_20d) > idx else 50.0
    rk60 = float(feat.rs_rank_60d[idx]) if len(feat.rs_rank_60d) > idx else 50.0
    sc_rs = _clip(0.55 * (rk20 / 100.0 * 15.0) + 0.45 * (rk60 / 100.0 * 15.0), 0.0, 15.0)

    # 6. Liquidity & R:R at continuation pivot (15)
    adtv_bn = float(feat.val_ma20[idx]) / 1e9 if not np.isnan(feat.val_ma20[idx]) else 0.0
    liq_pts = 7.0 if adtv_bn >= 20.0 else (5.5 if adtv_bn >= 8.0 else _lin(adtv_bn, 2.0, 8.0, 5.5))
    rr_pts = _lin(rr, 1.0, 2.3, 8.0)
    sc_liq_rr = _clip(liq_pts + rr_pts, 0.0, 15.0)

    penalty = len(false_flags) * 7.5 + (12.0 if state == "NHIP_4_OVEREXTENDED" else 0.0)
    total = _clip(sc_trend + sc_qual + sc_vol + sc_ext + sc_rs + sc_liq_rr - penalty, 0.0, 100.0)
    if state in ("BROKEN", "NONE"):
        total = min(total, 44.0)
    elif state == "NHIP_4_OVEREXTENDED":
        total = min(total, 62.0)
    if adtv_bn < 2.0:
        total = min(total, 42.0)

    # Target group & action classification
    pk_w_start = max(0, idx - 24)
    pk_idx = pk_w_start + int(np.argmax(feat.high[pk_w_start : idx + 1]))
    raw_pb_depth = max(0.0, (float(feat.high[pk_idx]) - float(np.min(feat.low[pk_idx : idx + 1]))) / max(float(feat.high[pk_idx]), 1e-9) * 100.0)
    pullback_depth_pct = round(rebox.width_pct if rebox.found else raw_pb_depth, 2)

    if rebox.found and rebox.start_idx >= 10:
        imp_slice_v = feat.volume[max(0, rebox.start_idx - 15) : rebox.start_idx]
        imp_slice_r = feat.ret[max(0, rebox.start_idx - 15) : rebox.start_idx]
        imp_up = imp_slice_v[imp_slice_r > 0]
        imp_vol = float(np.mean(imp_up)) if len(imp_up) else float(np.mean(imp_slice_v))
        box_dn_v = feat.volume[rebox.start_idx : idx + 1][feat.ret[rebox.start_idx : idx + 1] <= 0.002]
        pb_vol = float(np.mean(box_dn_v)) if len(box_dn_v) else float(np.mean(feat.volume[rebox.start_idx : idx + 1]))
        ratio_vs_imp = pb_vol / max(imp_vol, 1.0)
        ratio_in_box = rebox.down_vol_ratio20 / max(rebox.up_vol_ratio20, 0.15)
        pullback_vol_contraction = round(min(ratio_vs_imp, ratio_in_box), 2)
    else:
        pullback_vol_contraction = round(dn_m / max(up_m, 0.15), 2)

    pb_vol_drop_ok = bool(pullback_vol_contraction <= 0.75) or bool(rebox.found and rebox.down_vol_ratio20 <= rebox.up_vol_ratio20 * 0.78) or (dn_m <= up_m * 0.80)
    is_cont = bool(
        active
        and state in ("NHIP_1_BUEC", "NHIP_3_REACCUM", "NHIP_2_SUSTAINED")
        and label in (LABEL_M_A, LABEL_M_B, LABEL_M_C)
        and s50 > 0.0
        and pb_vol_drop_ok
        and max(rk20, rk60) >= 60.0
        and stop_dist_pct <= 10.0
        and rr >= 1.6
        and total >= 65.0
        and len(false_flags) == 0
    )

    if state == "NHIP_4_OVEREXTENDED":
        action_grp = "Cảnh báo quá mở rộng"
    elif label in (LABEL_M_A, LABEL_M_B) and -1.5 <= dist_r <= 5.5 and stop_dist_pct <= 10.0 and total >= 65.0:
        action_grp = "Điểm mua tiếp diễn / gia tăng ngay"
    elif ext20 > 5.5 and ext20 < 15.0 and active and s50 > 0:
        action_grp = "Chờ điều chỉnh về hỗ trợ động"
    else:
        action_grp = "Chỉ nắm giữ, nâng chặn lãi"

    if total >= 80.0:
        band = "80-100: Ứng viên tiếp diễn / tái tích lũy mạnh"
    elif total >= 65.0:
        band = "65-79: Theo dõi điểm mua thứ cấp"
    elif total >= 50.0:
        band = "50-64: Chỉ nắm giữ nếu đã có hàng"
    else:
        band = "<50: Loại khỏi danh sách mua mới"

    hls: List[str] = []
    if is_buec:
        hls.append(f"Backup / BUEC sau breakout nền {base.window_size}p với KL kiểm tra cạn dần")
    if rebox.found:
        hls.append(
            f"Hộp Tái tích lũy {rebox.window_size}p (rộng {rebox.width_pct:.1f}%, ATR co {rebox.atr_contraction:.2f}x, nhịp trước +{rebox.prior_advance_pct:.0f}%)"
        )
    if s50 > 0 and ma20 > ma50:
        hls.append(f"Xu hướng tăng đồng thuận ({hh_hl} cặp HH/HL, dốc MA50 {s50:+.1f}%, mở rộng MA20 {ext20:+.1f}%)")
    if climax >= 45:
        hls.append(f"Cảnh báo Climax Risk {climax:.0f}/100 — giá cách MA20 {ext20:+.1f}% / MA50 {ext50:+.1f}%")

    missing: List[str] = []
    if state == "NHIP_3_REACCUM" and dist_r > 2.0:
        missing.append(f"Còn cách đỉnh hộp tiếp diễn {dist_r:.1f}% — chờ phiên bứt phá KL >= 1.3x TB20")
    elif state == "NHIP_2_SUSTAINED" and ext20 > 6.0:
        missing.append(f"Đang cách MA20 +{ext20:.1f}% — chờ kéo nhịp chỉnh nông về hỗ trợ động")
    elif state == "BROKEN":
        missing.append("Đã mất cấu trúc tăng — chuyển theo dõi rủi ro Phân phối Giai đoạn 3")

    if not active or state in ("BROKEN", "NONE"):
        m_phase = "Phase A"
        m_phase_desc = "Chưa xác nhận hoặc kiểm tra mép nền"
    elif state == "NHIP_1_BUEC" or label == LABEL_M_A:
        m_phase = "Phase A"
        m_phase_desc = "Hậu bứt phá kiểm tra hỗ trợ (Backup / BUEC)"
    elif state == "NHIP_4_OVEREXTENDED" or label == LABEL_M_E:
        m_phase = "Phase E"
        m_phase_desc = "Tăng quá mở rộng / Rủi ro nước rút (Climax)"
    elif (state == "NHIP_3_REACCUM" and label == LABEL_M_B and (reaccum_sos_detected or rebox.box_position >= 0.58)) or (
        state == "NHIP_2_SUSTAINED" and label == LABEL_M_D
    ):
        m_phase = "Phase D"
        m_phase_desc = "Sóng đẩy bền vững / Bật tăng tiếp diễn (SOS)"
    elif label == LABEL_M_C or (state == "NHIP_3_REACCUM" and (rebox.has_mini_spring or pullback_vol_contraction <= 0.78)):
        m_phase = "Phase C"
        m_phase_desc = "Test cung / Mini-Spring hoặc kéo về MA20 cạn cung"
    else:
        m_phase = "Phase B"
        m_phase_desc = "Xây hộp Tái tích lũy hấp thụ cung chốt lời"

    return MarkupAssessment(
        active=active,
        markup_state=state,
        markup_label=label,
        is_continuation=is_cont,
        action_group=action_grp,
        score_total=round(total, 1),
        score_trend_20=round(sc_trend, 1),
        score_quality_20=round(sc_qual, 1),
        score_volume_15=round(sc_vol, 1),
        score_extension_15=round(sc_ext, 1),
        score_rs_15=round(sc_rs, 1),
        score_liq_rr_15=round(sc_liq_rr, 1),
        score_band=band,
        ext_ma20_pct=round(ext20, 2),
        ext_ma50_pct=round(ext50, 2),
        climax_risk=climax,
        hh_hl_count=hh_hl,
        trailing_stop=trailing_stop,
        trailing_method=trailing_method,
        support_level=round(sup, 2),
        resistance_level=round(res, 2),
        dist_to_resistance_pct=round(dist_r, 2),
        invalidation_price=inv_px,
        target_low=tgt_lo,
        target_high=tgt_hi,
        expected_rr=rr,
        dist_days_20=dist_days20,
        false_signal_flags=false_flags,
        highlights=hls,
        missing_confirmations=missing,
        stage_phase=m_phase,
        stage_phase_desc=m_phase_desc,
        pullback_depth_pct=pullback_depth_pct,
        pullback_vol_contraction=pullback_vol_contraction,
        up_down_vol_ratio_20=round(up_dn_20, 2),
        buec_spread_shrinking=buec_spread_shrinking,
        buec_vol_below_ma20=buec_vol_below_ma20,
        buec_holding_above_base=buec_holding_above_base,
        ma_aligned_rising=ma_aligned_rising,
        reaccum_sos_detected=reaccum_sos_detected,
        clv_weakening_at_high=clv_weakening_at_high,
        ceil_days_20=ceil20,
        rs_rank_20d=round(rk20, 1),
        rs_rank_60d=round(rk60, 1),
        stop_dist_pct=round(stop_dist_pct, 2),
        trailing_ma20=round(ma20, 2),
        trailing_ma50=round(ma50, 2),
        trailing_chandelier=round(chandelier, 2),
    )


# ==================== STAGE 3: DISTRIBUTION (PHASE A-E) ====================


def analyze_stage3_distribution(
    feat: StockFeatureSeries,
    idx: int,
    structures: MultiStageStructures,
    p3_dist_ev: Optional[object] = None,
) -> DistributionV4Assessment:
    """Evaluate Stage-3 Distribution Phases A-E (30/50/80/100 windows, overlap check & 0-100 Risk Score)."""
    c_now = float(feat.close[idx])
    ma20 = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else c_now
    ma50 = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else c_now
    atr = float(feat.atr14[idx]) if not np.isnan(feat.atr14[idx]) else c_now * 0.025
    dbox: DistributionBoxStructure = structures.dist_box

    sup = dbox.support_level if dbox.found else float(getattr(p3_dist_ev, "ar_support", 0.0) or np.min(feat.low[max(0, idx - 29) : idx + 1]))
    res = dbox.resistance_level if dbox.found else float(getattr(p3_dist_ev, "bc_resistance", 0.0) or np.max(feat.high[max(0, idx - 29) : idx + 1]))
    prior_rally = dbox.prior_rally_pct if dbox.found else (
        (float(np.max(feat.high[max(0, idx - 60) : idx + 1])) / max(float(np.min(feat.low[max(0, idx - 120) : max(1, idx - 20)])), 1e-9) - 1.0) * 100.0
    )

    buying_climax = bool(getattr(p3_dist_ev, "buying_climax", False))
    utad = bool(getattr(p3_dist_ev, "utad_detected", False))
    sow = bool(getattr(p3_dist_ev, "sow_detected", False))
    lpsy = bool(getattr(p3_dist_ev, "lpsy_detected", False))
    churning = bool(getattr(p3_dist_ev, "churning_detected", False) or (dbox.found and dbox.churning_bars >= 3))
    clv_arr = feat.clv if len(feat.clv) > idx else feat.close_pos

    w_start = dbox.start_idx if dbox.found else max(0, idx - 34)
    pre_start = max(0, w_start - 8)
    box_h_slice = feat.high[pre_start : idx + 1]
    peak_rel = int(np.argmax(box_h_slice)) if len(box_h_slice) else 0
    bc_i = pre_start + peak_rel
    peak_h = float(feat.high[bc_i]) if len(box_h_slice) else res

    # Phase A: PSY, Buying Climax (BC), Automatic Reaction (AR), Secondary Test (ST)
    psy_detected = False
    for k in range(pre_start, max(pre_start, bc_i - 1)):
        if feat.vol_ratio20[k] >= 1.30 and (clv_arr[k] < 0.50 or feat.ret[k] < -0.008) and peak_h > float(feat.high[k]) * 1.015:
            psy_detected = True
            break

    bc_vol_r = float(feat.vol_ratio20[bc_i]) if bc_i <= idx else 1.0
    if not buying_climax:
        for m in range(max(0, bc_i - 2), min(idx + 1, bc_i + 3)):
            rev_next = bool(m + 1 <= idx and feat.ret[m + 1] <= -0.018)
            if feat.vol_ratio20[m] >= 1.75 and feat.spread_atr[m] >= 1.10 and (clv_arr[m] < 0.48 or rev_next):
                buying_climax = True
                bc_vol_r = max(bc_vol_r, float(feat.vol_ratio20[m]))
                break

    ar_detected = False
    ar_drop_pct = 0.0
    ar_idx = bc_i
    if bc_i + 1 <= idx:
        ar_end = min(idx + 1, bc_i + 16)
        ar_slice_l = feat.low[bc_i + 1 : ar_end]
        if len(ar_slice_l):
            ar_rel = int(np.argmin(ar_slice_l))
            ar_idx = bc_i + 1 + ar_rel
            ar_low = float(ar_slice_l[ar_rel])
            ar_drop_pct = round(max(0.0, (peak_h - ar_low) / max(peak_h, 1e-9) * 100.0), 1)
            ar_detected = bool(ar_drop_pct >= 4.5)

    st_detected = False
    if ar_detected and ar_idx + 2 <= idx:
        for q in range(ar_idx + 2, idx + 1):
            if feat.high[q] >= res * 0.962 and (feat.vol_ratio20[q] < max(1.15, bc_vol_r * 0.88) or clv_arr[q] < 0.45):
                st_detected = True
                break

    # Phase C: 4-metric UTAD & No-UTAD Lower-High weak rally test; Phase D: SOW & LPSY across dbox
    utad_excess_pct = 0.0
    utad_pullback_bars = 0
    utad_vol_ratio = 0.0
    utad_next_test_weak = False
    ut_scan_start = max(w_start + 8, idx - 22) if dbox.found else max(0, idx - 18)
    if idx >= ut_scan_start:
        for k in range(ut_scan_start, idx + 1):
            if feat.high[k] >= res * 1.008:
                for m in range(k, min(idx + 1, k + 4)):
                    max_vr = float(np.max(feat.vol_ratio20[k : m + 1]))
                    if feat.close[m] < res * 0.996 and max_vr >= 1.22 and (clv_arr[k] < 0.48 or feat.ret[m] <= -0.010):
                        utad = True
                        utad_excess_pct = round((float(feat.high[k]) / max(res, 1e-9) - 1.0) * 100.0, 2)
                        utad_pullback_bars = max(1, int(m - k + (1 if m == k else 0)))
                        utad_vol_ratio = round(max_vr, 2)
                        if m + 1 <= idx:
                            nxt_end = min(idx + 1, m + 5)
                            utad_next_test_weak = bool(
                                np.all(feat.close[m + 1 : nxt_end] < res)
                                and float(np.mean(feat.vol_ratio20[m + 1 : nxt_end])) <= max_vr * 0.92
                            )
                        else:
                            utad_next_test_weak = bool(c_now < res * 0.988)
                        break
                if utad_vol_ratio > 0:
                    break
    if utad and utad_vol_ratio == 0.0:
        sp_slice = feat.high[max(0, idx - 18) : idx + 1]
        sp_k = max(0, idx - 18) + int(np.argmax(sp_slice))
        utad_excess_pct = round(max(0.5, (float(feat.high[sp_k]) / max(res, 1e-9) - 1.0) * 100.0), 2)
        utad_pullback_bars = 1
        utad_vol_ratio = round(float(feat.vol_ratio20[sp_k]), 2)
        utad_next_test_weak = bool(c_now < res * 0.99)

    sow_last_idx: Optional[int] = None
    sow_start = max(w_start, idx - 18)
    for k in range(sow_start, idx + 1):
        if feat.ret[k] <= -0.02 and feat.vol_ratio20[k] >= 1.48 and clv_arr[k] < 0.38:
            sow_last_idx = k
            if c_now < ma20 or (dbox.found and dbox.box_position <= 0.50):
                sow = True
    if sow_last_idx is not None and sow_last_idx + 1 <= idx and not lpsy:
        aft_r = feat.ret[sow_last_idx + 1 : idx + 1]
        aft_v = feat.vol_ratio20[sow_last_idx + 1 : idx + 1]
        aft_h = feat.high[sow_last_idx + 1 : idx + 1]
        up_aft = aft_v[aft_r > 0.002]
        mid_cap = max(ma20 * 1.008, sup + 0.58 * max(res - sup, atr))
        if len(up_aft) >= 1 and float(np.mean(up_aft)) <= 0.95 and float(np.max(aft_h)) <= mid_cap and c_now <= ma20:
            lpsy = True

    hi_pts_60 = _swing_points(feat.high[max(0, idx - 60) : idx + 1], is_high=True, order=3)
    lh_count = sum(1 for k in range(1, len(hi_pts_60)) if hi_pts_60[k][1] < hi_pts_60[k - 1][1] * 0.995)

    _, lh_ll_pairs = _count_hh_hl(feat, idx, lookback=60)
    dist_days_20 = int(feat.dist_days_20[idx]) if len(feat.dist_days_20) > idx else 0
    down_up_ratio = dbox.down_up_vol_ratio if dbox.found else 1.0
    overlap_pct = dbox.reaccum_overlap_pct if dbox.found else 50.0
    box_pos = dbox.box_position if dbox.found else ((c_now - sup) / max(res - sup, 1e-9))
    dist_sup_pct = ((c_now - sup) / sup * 100.0) if sup > 0 else 0.0
    box_width_pct = round(dbox.width_pct if dbox.found else ((res - sup) / max(sup, 1e-9) * 100.0), 1)
    atr_expanding = bool(dbox.found and (dbox.atr_expansion >= 0.98 or dbox.range_expansion >= 1.0 or dbox.width_pct >= 13.5))

    late_start = max(w_start + (idx - w_start) // 2, idx - 16)
    late_up_v = feat.vol_ratio20[late_start : idx + 1][feat.ret[late_start : idx + 1] > 0.002]
    weak_rally_vol = bool((len(late_up_v) >= 1 and float(np.mean(late_up_v)) < 0.95) or down_up_ratio >= 1.10)
    late_max_h = float(np.max(feat.high[late_start : idx + 1])) if late_start <= idx else c_now
    lh_weak_test_detected = bool(
        not utad
        and res > 0
        and res * 0.935 <= late_max_h < res * 0.998
        and (lh_count >= 1 or late_max_h < peak_h * 0.992)
        and weak_rally_vol
        and c_now < late_max_h * 0.985
    )

    # False-signal guards (Stage 3 Section 5)
    false_notes: List[str] = []
    if prior_rally < 18.0:
        false_notes.append("Chưa có nhịp tăng >=18-25% trước đó — tránh gán nhầm Phân phối đỉnh cho nền đáy")
    if idx >= 3 and len(feat.ex_event_flag) > idx and np.any(feat.ex_event_flag[idx - 3 : idx + 1]) and c_now >= sup * 0.99:
        false_notes.append("Có ngày GDKHQ / chia tách gần đây được giá hấp thụ lại")
    adtv_bn = float(feat.val_ma20[idx]) / 1e9 if not np.isnan(feat.val_ma20[idx]) else 0.0
    if adtv_bn < 2.0:
        false_notes.append("Thanh khoản quá thấp (< 2 tỷ/phiên), dễ nhiễu râu nến cuối phiên")

    # Cross-check: Re-accumulation vs Distribution
    reaccum_override = bool(dbox.found and overlap_pct >= 75.0 and not utad and not sow and c_now >= ma50)
    if reaccum_override:
        false_notes.append(f"Đối chiếu: Giá giữ chặt phần trên & ATR co hẹp (Overlap Tái tích lũy {overlap_pct:.0f}%)")

    # 7-component Stage 3 Distribution Risk Score (0-100: 20+20+15+15+10+10+10)
    s_ctx = _clip(_lin(prior_rally, 15.0, 50.0, 9.0) + (6.0 if dbox.found and dbox.atr_expansion >= 1.02 else 2.0) + (5.0 if dbox.found and dbox.width_pct >= 12.0 else 1.0), 0.0, 20.0)
    churn_cnt = dbox.churning_bars if dbox.found else int(churning) * 3
    wick_cnt = dbox.upper_wick_rejections if dbox.found else 0
    s_sup = _clip(_lin(dist_days_20, 0.0, 5.0, 9.0) + _lin(churn_cnt + wick_cnt, 1.0, 7.0, 11.0), 0.0, 20.0)
    s_imb = _clip(_lin(down_up_ratio, 0.85, 1.55, 11.0) + (4.0 if dbox.found and dbox.box_position < 0.45 else 0.0), 0.0, 15.0)
    lh_pts = _clip(lh_ll_pairs * 2.5, 0.0, 7.0)
    press_pts = _lin(dist_sup_pct, 8.0, 0.5, 8.0) if (dbox.found or box_pos < 0.5) else 0.0
    s_lhp = _clip(lh_pts + press_pts, 0.0, 15.0)

    rs_slp = float(feat.rs_slope_10d[idx]) if len(feat.rs_slope_10d) > idx else 0.0
    rs_below_ma = bool(not np.isnan(feat.rs_ma20[idx]) and feat.rs_line[idx] < feat.rs_ma20[idx])
    s_rs = _clip((5.0 if rs_below_ma else 0.0) + _lin(-rs_slp, -1.0, 5.0, 5.0), 0.0, 10.0)
    s_pat = _clip((4.0 if utad else (2.0 if lh_weak_test_detected else 0.0)) + (4.0 if sow else 0.0) + (2.0 if lpsy else 0.0), 0.0, 10.0)

    f20 = float(np.sum(feat.foreign_net_val[max(0, idx - 19) : idx + 1])) / 1e9
    p20 = float(np.sum(feat.prop_net_val[max(0, idx - 19) : idx + 1])) / 1e9
    net_out_pts = _lin(-(f20 + p20), 0.0, 60.0, 6.0)
    liq_slip_pts = 4.0 if len(feat.floor_days_20) > idx and feat.floor_days_20[idx] >= 1 else (2.0 if adtv_bn < 5.0 else 0.0)
    s_flow = _clip(net_out_pts + liq_slip_pts, 0.0, 10.0)

    risk_total = round(_clip(s_ctx + s_sup + s_imb + s_lhp + s_rs + s_pat + s_flow, 0.0, 100.0), 1)
    if reaccum_override or prior_rally < 18.0:
        risk_total = min(risk_total, 42.0)

    # Determine Phase A..E & Breakdown 4 sub-states
    broken_floor = bool(sup > 0 and c_now < sup * 0.985 and (sow or utad or down_up_ratio >= 1.15))
    e_sub = "NONE"
    dist_phase = "NONE"

    # Check if recent false breakdown bounced back cleanly above support (Phase E sub-state 4: Spring)
    if dbox.found and idx >= 5:
        broke_recently = any(feat.close[k] < sup * 0.985 for k in range(max(dbox.start_idx, idx - 5), idx))
        if broke_recently and c_now >= sup * 1.005 and feat.close_pos[idx] >= 0.60:
            e_sub = "E4_SPRING_CANCELLED"
            dist_phase = "NONE"

    if e_sub != "E4_SPRING_CANCELLED":
        p3_raw_phase = str(getattr(p3_dist_ev, "dist_phase", "NONE") or "NONE")
        if broken_floor and risk_total >= 55.0:
            dist_phase = "Phase E (Dist)"
            if feat.rsi14[idx] < 32.0:
                e_sub = "E3_OVERSOLD_DROP"
            elif c_now < sup * 0.955 and float(np.sum(feat.close[max(0, idx - 3) : idx + 1] < sup * 0.99)) >= 2:
                e_sub = "E2_CONFIRMED_BREAKDOWN"
            else:
                e_sub = "E1_EARLY_BREAKDOWN"
        elif (sow and lpsy) or (p3_raw_phase == "Phase D (Dist)") or (sow and risk_total >= 58.0):
            dist_phase = "Phase D (Dist)"
        elif utad or (lh_weak_test_detected and risk_total >= 56.0) or p3_raw_phase == "Phase C (Dist)" or risk_total >= 65.0:
            dist_phase = "Phase C (Dist)"
        elif (churning or dbox.found) and risk_total >= 50.0:
            dist_phase = "Phase B (Dist)"
        elif buying_climax or dist_days_20 >= 2 or risk_total >= 42.0:
            if prior_rally >= 22.0 and not reaccum_override:
                dist_phase = "Phase A (Dist)"

    active = bool(dist_phase != "NONE" and not reaccum_override and prior_rally >= 18.0 and adtv_bn >= 2.0)
    if e_sub == "E4_SPRING_CANCELLED" or (dbox.found and c_now > res * 1.02 and feat.vol_ratio20[idx] >= 1.3 and not utad):
        d_label = LABEL_D3_E
    elif dist_phase == "Phase E (Dist)":
        d_label = LABEL_D3_D
    elif dist_phase in ("Phase C (Dist)", "Phase D (Dist)"):
        d_label = LABEL_D3_C
    elif dist_phase == "Phase B (Dist)":
        d_label = LABEL_D3_B
    elif dist_phase == "Phase A (Dist)":
        d_label = LABEL_D3_A
    else:
        d_label = LABEL_D3_F

    is_pre_bd = bool(active and dist_phase in ("Phase C (Dist)", "Phase D (Dist)") and box_pos <= 0.55 and down_up_ratio >= 1.05 and risk_total >= 58.0)

    if dist_phase == "Phase E (Dist)":
        action_grp = "Đã gãy nền Phase E (tuyệt đối không bình quân giá)"
    elif utad and sow and dist_sup_pct <= 5.0:
        action_grp = "Cảnh báo hạ tỷ trọng / chốt lời ngay"
    elif sow and not lpsy and c_now < ma20 * 0.96:
        action_grp = "Canh nhịp hồi LPSY để giảm vị thế"
    else:
        action_grp = "Siết chặt dừng lỗ tại đáy hộp"

    if risk_total >= 80.0:
        rband = "80-100: Cảnh báo đỏ — nguy cơ gãy nền rất cao"
    elif risk_total >= 65.0:
        rband = "65-79: Cảnh báo cam — hạ tỷ trọng / siết chặn lãi"
    elif risk_total >= 50.0:
        rband = "50-64: Theo dõi thêm (kiểm tra nhầm Tái tích lũy)"
    else:
        rband = "<50: Chưa đủ dấu hiệu phân phối"

    next_sup = float(np.min(feat.low[max(0, idx - 120) : max(1, idx - 30)])) if idx > 40 else sup * 0.85
    next_sup = round(min(next_sup, sup * 0.92), 2)
    est_drop = round((next_sup / max(c_now, 1e-9) - 1.0) * 100.0, 1)
    bd_trig = round(sup * 0.985, 2)
    inv_px = round(res * 1.02 + 0.35 * atr, 2)
    rs_str = f"Yếu (RS rank {feat.rs_rank_20d[idx]:.0f}%, dưới MA20)" if rs_below_ma else f"Ổn định (RS rank {feat.rs_rank_20d[idx]:.0f}%)"

    hls: List[str] = list(getattr(p3_dist_ev, "signals", []) or [])
    if not hls and active:
        hls.append(f"Hộp đỉnh {dbox.window_size or 30}p ({sup:.2f}–{res:.2f}), KL giảm/tăng {down_up_ratio:.2f}x, {dist_days_20}p phân phối")
    missing = list(getattr(p3_dist_ev, "missing_confirmations", []) or [])
    if not missing and active:
        missing.append("Chờ thủng hẳn đáy AR" if dist_phase != "Phase E (Dist)" else "Đã gãy hỗ trợ xác nhận Phase E")

    _e_sub_vi_map = {
        "E1_EARLY_BREAKDOWN": "(1) Mới bắt đầu phá vỡ nền",
        "E2_CONFIRMED_BREAKDOWN": "(2) Phá vỡ nền đã được xác nhận",
        "E3_OVERSOLD_DROP": "(3) Đã giảm sâu quá bán ngắn hạn",
        "E4_SPRING_CANCELLED": "(4) Phá đáy giả (Spring) — hủy phân phối",
        "NONE": "Chưa thủng hỗ trợ đáy hộp",
    }
    e_sub_vi = _e_sub_vi_map.get(e_sub, "Chưa thủng hỗ trợ đáy hộp")
    failed_retest_floor = False
    if broken_floor and idx >= 4:
        for k in range(max(0, idx - 6), idx):
            if feat.close[k] < sup * 0.988:
                for m in range(k + 1, idx + 1):
                    if feat.high[m] >= sup * 0.982 and feat.close[m] < sup * 0.992:
                        failed_retest_floor = True
                        break
                break

    _dist_desc_map = {
        "Phase A (Dist)": ("Phase A", "Chặn đà tăng (PSY / Buying Climax / AR / ST)"),
        "Phase B (Dist)": ("Phase B", "Dao động lỏng đỉnh hộp (Churning)"),
        "Phase C (Dist)": ("Phase C", "Bẫy vượt đỉnh giả (Upthrust / UTAD)"),
        "Phase D (Dist)": ("Phase D", "Phe bán áp đảo sát đáy hộp (SOW / LPSY)"),
        "Phase E (Dist)": ("Phase E", "Phá vỡ nền phân phối (Breakdown)"),
    }
    d_stage_phase, d_stage_desc = _dist_desc_map.get(dist_phase, ("Phase A", "Chưa đủ bằng chứng phân phối"))

    return DistributionV4Assessment(
        active=active,
        dist_phase=dist_phase,
        phase_e_substate=e_sub,
        dist_label=d_label,
        is_pre_breakdown=is_pre_bd,
        action_group=action_grp,
        risk_score=risk_total,
        score_context_20=round(s_ctx, 1),
        score_supply_20=round(s_sup, 1),
        score_vol_imb_15=round(s_imb, 1),
        score_lh_press_15=round(s_lhp, 1),
        score_rs_10=round(s_rs, 1),
        score_utad_sow_10=round(s_pat, 1),
        score_flow_liq_10=round(s_flow, 1),
        risk_band=rband,
        phase_confidence=float(getattr(p3_dist_ev, "phase_confidence", 65.0) or 65.0),
        reaccum_overlap_pct=round(overlap_pct, 1),
        box_window=dbox.window_size if dbox.found else 30,
        support_level=round(sup, 2),
        resistance_level=round(res, 2),
        dist_to_support_pct=round(dist_sup_pct, 2),
        down_up_vol_ratio=round(down_up_ratio, 2),
        breakdown_trigger=bd_trig,
        confirm_rule=f"Đóng cửa < {bd_trig:.2f} kèm KL bán >= 1.3x TB20 ({float(feat.vol_ma20[idx])*1.3:,.0f} cp)",
        invalidation_price=inv_px,
        next_support_if_broken=next_sup,
        est_downside_pct=est_drop,
        rs_status=rs_str,
        buying_climax=buying_climax,
        churning=churning,
        utad_detected=utad,
        sow_detected=sow,
        lpsy_detected=lpsy,
        false_signal_notes=false_notes,
        highlights=hls,
        missing_confirmations=missing,
        stage_phase=d_stage_phase,
        stage_phase_desc=d_stage_desc,
        psy_detected=psy_detected,
        ar_detected=ar_detected,
        ar_drop_pct=ar_drop_pct,
        st_detected=st_detected,
        atr_expanding=atr_expanding,
        box_width_pct=box_width_pct,
        prior_rally_pct=round(prior_rally, 1),
        churning_count=int(churn_cnt),
        upper_wick_count=int(wick_cnt),
        dist_days_20=dist_days_20,
        weak_rally_vol=weak_rally_vol,
        utad_excess_pct=utad_excess_pct,
        utad_pullback_bars=utad_pullback_bars,
        utad_vol_ratio=utad_vol_ratio,
        utad_next_test_weak=utad_next_test_weak,
        lh_weak_test_detected=lh_weak_test_detected,
        lh_count=lh_count,
        failed_retest_floor=failed_retest_floor,
        phase_e_substate_vi=e_sub_vi,
    )


# ==================== STAGE 4: MARKDOWN & EXHAUSTION ====================


def analyze_stage4_markdown(
    feat: StockFeatureSeries,
    idx: int,
    structures: MultiStageStructures,
) -> MarkdownAssessment:
    """Evaluate Stage-4 Markdown states, 0-100 Blacklist Risk Score & 0-100 Exhaustion Score."""
    c_now = float(feat.close[idx])
    ma20 = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else c_now
    ma50 = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else c_now
    ma100 = float(feat.ma100[idx]) if not np.isnan(feat.ma100[idx]) else ma50
    ma200 = float(feat.ma200[idx]) if not np.isnan(feat.ma200[idx]) else ma100

    s20 = float(feat.ma20_slope_5d[idx]) if len(feat.ma20_slope_5d) > idx else 0.0
    s50 = float(feat.ma50_slope_10d[idx]) if len(feat.ma50_slope_10d) > idx else 0.0
    s100 = float(feat.ma100_slope_10d[idx]) if len(feat.ma100_slope_10d) > idx else 0.0
    ext20 = float(feat.ext_ma20_pct[idx]) if len(feat.ext_ma20_pct) > idx else ((c_now / max(ma20, 1e-9) - 1.0) * 100.0)
    ext50 = float(feat.ext_ma50_pct[idx]) if len(feat.ext_ma50_pct) > idx else ((c_now / max(ma50, 1e-9) - 1.0) * 100.0)
    rsi = float(feat.rsi14[idx])

    _, lh_ll_pairs = _count_hh_hl(feat, idx, lookback=100)
    rdbox: RedistributionBoxStructure = structures.redist_box

    # False-signal filter: healthy pullback inside primary long-term Uptrend (above rising MA100/MA200)
    false_notes: List[str] = []
    ma200_rising = idx >= 20 and not np.isnan(feat.ma200[idx - 20]) and ma200 > float(feat.ma200[idx - 20])
    primary_uptrend_pullback = bool(c_now >= ma100 * 0.99 and c_now >= ma200 * 1.02 and (s100 > 0 or ma200_rising))
    if primary_uptrend_pullback:
        false_notes.append("Giá vẫn giữ trên MA100/MA200 hướng lên — đây là nhịp chỉnh trong Uptrend, không gán Đè giá")

    if idx >= 3 and len(feat.ex_event_flag) > idx and np.any(feat.ex_event_flag[idx - 3 : idx + 1]):
        false_notes.append("Có ngày chia cổ tức tiền mặt / tách cổ phiếu gần đây — đã lọc bằng giá điều chỉnh")

    # Detect heavy down bars (-4% or floor) in trailing 30d excluding ex-div events
    s30 = max(0, idx - 29)
    r30 = feat.ret[s30 : idx + 1]
    vr30 = feat.vol_ratio20[s30 : idx + 1]
    ex30 = feat.ex_event_flag[s30 : idx + 1] if len(feat.ex_event_flag) > idx else np.zeros(len(r30), dtype=bool)
    heavy_dn30 = int(np.sum((r30 <= -0.04) & (vr30 >= 1.0) & (~ex30)))
    floor20 = int(feat.floor_days_20[idx]) if len(feat.floor_days_20) > idx else 0

    up_30 = vr30[(r30 > 0.002) & (~ex30)]
    dn_30 = vr30[(r30 < -0.002) & (~ex30)]
    up_m = float(np.mean(up_30)) if len(up_30) else 0.85
    dn_m = float(np.mean(dn_30)) if len(dn_30) else 1.0
    up_dn = round(up_m / max(dn_m, 0.1), 2)

    # Rejection count under MA20/MA50
    rej_cnt = int(np.sum(
        (feat.high[max(0, idx - 24) : idx + 1] >= feat.ma20[max(0, idx - 24) : idx + 1] * 0.985)
        & (feat.close[max(0, idx - 24) : idx + 1] < feat.ma20[max(0, idx - 24) : idx + 1])
        & (feat.close_pos[max(0, idx - 24) : idx + 1] < 0.42)
    ))

    in_downtrend = bool(
        not primary_uptrend_pullback
        and ((c_now < ma50 and s50 < -0.1) or (c_now < ma20 and ma20 < ma50 and ma50 < ma100))
        and c_now <= ma50 * 1.02
    )

    # ===== 1. Markdown Risk Score (0-100: 20+20+15+15+15+15) =====
    ma_bear_pts = (3.5 if c_now < ma20 else 0.0) + (3.5 if ma20 < ma50 else 0.0) + (3.0 if ma50 < ma100 else 0.0) + _lin(-s50, 0.0, 2.5, 4.0) + _lin(-s20, 0.0, 2.5, 2.0)
    sc_lh_ll = _clip(ma_bear_pts + min(4.0, lh_ll_pairs * 1.5), 0.0, 20.0)
    sc_sell = _clip(_lin(heavy_dn30, 0.0, 4.0, 14.0) + _lin(floor20, 0.0, 2.0, 6.0), 0.0, 20.0)
    sc_redist = _clip((6.0 if rdbox.found else 0.0) + min(5.0, rej_cnt * 2.0) + _lin(1.1 - up_dn, 0.0, 0.45, 4.0), 0.0, 15.0)

    rk20 = float(feat.rs_rank_20d[idx]) if len(feat.rs_rank_20d) > idx else 50.0
    rk60 = float(feat.rs_rank_60d[idx]) if len(feat.rs_rank_60d) > idx else 50.0
    sc_rs = _clip(_lin(100.0 - 0.5 * (rk20 + rk60), 40.0, 92.0, 15.0), 0.0, 15.0)

    f20 = float(np.sum(feat.foreign_net_val[max(0, idx - 19) : idx + 1])) / 1e9
    atr_pct_now = float(feat.atr_pct[idx]) * 100.0 if not np.isnan(feat.atr_pct[idx]) else 2.5
    sc_liq = _clip((6.0 if floor20 >= 1 else 0.0) + _lin(atr_pct_now, 2.5, 5.5, 5.0) + _lin(-f20, 0.0, 40.0, 4.0), 0.0, 15.0)

    # 2. Compute Exhaustion Score (0-100) cleanly first (mandatory sub-score!)
    # Depth below MA20/MA50 + RSI oversold + climactic lower-wick SC + shrinking down-spread/dry vol + RSI bullish div
    depth_pts = _clip(_lin(-ext20, 6.0, 20.0, 15.0) + _lin(-ext50, 12.0, 30.0, 10.0), 0.0, 25.0)
    rsi_pts = _lin(38.0 - rsi, 0.0, 18.0, 20.0)

    hammer_sc = bool(
        np.any(
            (feat.vol_ratio20[max(0, idx - 4) : idx + 1] >= 2.2)
            & (feat.close_pos[max(0, idx - 4) : idx + 1] >= 0.50)
            & (feat.ext_ma20_pct[max(0, idx - 4) : idx + 1] <= -8.0)
        )
    )
    sc_cap_pts = 20.0 if hammer_sc else (8.0 if float(np.max(feat.vol_ratio20[max(0, idx - 4) : idx + 1])) >= 1.8 and ext20 <= -10.0 else 0.0)

    atr_early = float(np.nanmean(feat.atr_pct[max(0, idx - 24) : max(1, idx - 8)]))
    atr_late = float(np.nanmean(feat.atr_pct[max(0, idx - 7) : idx + 1]))
    spread_dry = bool(atr_early > 0 and (atr_late / atr_early) <= 0.85 and dn_m <= 0.90)
    dry_pts = 18.0 if spread_dry else (_lin(1.0 - dn_m, 0.0, 0.35, 12.0))

    # Bullish RSI / price divergence over 25 bars
    bull_div = False
    if idx >= 25:
        p1_i = max(0, idx - 24) + int(np.argmin(feat.low[max(0, idx - 24) : max(1, idx - 9)]))
        p2_i = max(0, idx - 9) + int(np.argmin(feat.low[max(0, idx - 9) : idx + 1]))
        if feat.low[p2_i] <= feat.low[p1_i] * 1.005 and feat.rsi14[p2_i] > feat.rsi14[p1_i] + 4.0 and rsi < 42.0:
            bull_div = True
    div_pts = 17.0 if bull_div else 0.0

    exhaustion_score = round(_clip(depth_pts + rsi_pts + sc_cap_pts + dry_pts + div_pts, 0.0, 100.0), 1)

    no_bot_pts = 15.0 if exhaustion_score < 40.0 else _lin(70.0 - exhaustion_score, 0.0, 40.0, 15.0)
    risk_total = round(_clip(sc_lh_ll + sc_sell + sc_redist + sc_rs + sc_liq + no_bot_pts, 0.0, 100.0), 1)
    if primary_uptrend_pullback:
        risk_total = min(risk_total, 38.0)

    # Determine Stage 4 State (4 Nhịp) & Label A..F
    low_20 = float(feat.low_20[idx]) if not np.isnan(feat.low_20[idx]) else float(np.min(feat.low[max(0, idx - 19) : idx + 1]))
    recent_floor_break = bool(idx >= 15 and float(np.min(feat.low[idx - 9 : idx + 1])) < float(np.min(feat.low[idx - 35 : idx - 9])) * 0.99 and c_now < ma50)
    recent_ma_break_hv = bool(
        idx >= 12
        and any(
            feat.close[k] < feat.ma50[k] * 0.99 and feat.vol_ratio20[k] >= 1.30 and feat.ret[k] <= -0.022
            for k in range(max(1, idx - 12), idx + 1)
            if not np.isnan(feat.ma50[k])
        )
    )
    broke_floor_or_ma_high_vol = bool(recent_floor_break or recent_ma_break_hv)
    ma_bear_aligned_falling = bool(c_now < ma20 and ma20 < ma50 and ma50 < ma100 and s20 < 0 and s50 < 0)
    rs_bottom_20pct = bool(rk20 <= 20.0)
    redist_green_vol_weak = bool((rdbox.found and rdbox.up_vol_ratio20 < 0.90) or up_m < 0.90)
    hh_hl_bull_35, _ = _count_hh_hl(feat, idx, lookback=35)
    redist_no_hl_chain = bool(hh_hl_bull_35 == 0)
    redist_new_sow = bool(
        np.any(
            (feat.ret[max(0, idx - 5) : idx + 1] <= -0.022)
            & (feat.vol_ratio20[max(0, idx - 5) : idx + 1] >= 1.25)
            & (feat.close_pos[max(0, idx - 5) : idx + 1] < 0.38)
        )
    )

    if not in_downtrend or risk_total < 45.0:
        state = "NONE"
        label = LABEL_MD_F
        grp = "NONE"
        active = False
    elif exhaustion_score >= 70.0 or (ext20 <= -15.0 and rsi <= 28.0) or hammer_sc:
        state = "NHIP_4_EXHAUSTION"
        label = LABEL_MD_E if exhaustion_score >= 70.0 else LABEL_MD_D
        grp = "LATE_MARKDOWN_WATCHLIST" if exhaustion_score >= 70.0 else "BLACKLIST_AVOID"
        active = True
    elif rdbox.found:
        state = "NHIP_3_REDIST"
        label = LABEL_MD_C
        grp = "BLACKLIST_AVOID"
        active = True
    elif recent_floor_break and heavy_dn30 >= 1 and s50 > -2.5:
        state = "NHIP_1_EARLY"
        label = LABEL_MD_A
        grp = "BLACKLIST_AVOID"
        active = True
    else:
        state = "NHIP_2_SUSTAINED"
        label = LABEL_MD_B
        grp = "BLACKLIST_AVOID"
        active = True

    if risk_total >= 80.0:
        rband = "80-100: Blacklist nghiêm ngặt — tuyệt đối tránh"
    elif risk_total >= 65.0:
        rband = "65-79: Xu hướng giảm rõ / Nguy cơ bẫy hồi cao"
    elif risk_total >= 50.0:
        rband = "50-64: Yếu, chỉ quan sát"
    else:
        rband = "<50: Có thể đang chuyển pha chững giảm"

    bounce_res = round(rdbox.resistance_level if rdbox.found else max(ma20, c_now * 1.03), 2)
    threat_low = round(rdbox.support_level if rdbox.found else low_20, 2)
    dist_low = round((c_now / max(threat_low, 1e-9) - 1.0) * 100.0, 2)
    inv_px = round(max(ma50 * 1.015, bounce_res * 1.02), 2)

    missing_pa: List[str] = []
    if state == "NHIP_4_EXHAUSTION":
        missing_pa.append("KHÔNG MUA SỚM ở Nhịp 4: Chờ hồi tự động (AR) tạo biên trên")
        missing_pa.append("Chờ Secondary Test (ST) kiểm tra lại đáy với khối lượng cạn kiệt")
    elif rdbox.found:
        missing_pa.append("Đi ngang dưới MA20/MA50 yếu — thiếu cầu vượt MA50, nguy cơ SOW phá đáy")

    if grp == "LATE_MARKDOWN_WATCHLIST":
        act_note = "WATCHLIST CHUYỂN GIAO (Chờ AR + ST sang Phase A GĐ1 — CẤM MUA)"
    elif state == "NHIP_3_REDIST":
        act_note = "CẤM BẮT ĐÁY — Bẫy Tái phân phối dưới kháng cự động"
    else:
        act_note = "BLACKLIST — Tránh bắt dao rơi / Đứng ngoài"

    hls: List[str] = []
    if active:
        hls.append(f"Điểm rủi ro giảm {risk_total:.0f}/100 (Kiệt sức {exhaustion_score:.0f}/100) • Dốc MA20 {s20:+.1f}% / MA50 {s50:+.1f}%")
    if rdbox.found:
        hls.append(f"Hộp Tái phân phối {rdbox.window_size}p ({rdbox.support_level:.2f}–{rdbox.resistance_level:.2f}) sau nhịp rơi {rdbox.prior_drop_pct:.1f}%")
    if hammer_sc:
        hls.append("Xuất hiện nến rút chân khối lượng lớn >=2.2x vùng quá bán (SC sơ bộ)")
    if bull_div:
        hls.append("Phân kỳ dương RSI(14) ở vùng đáy")

    if state == "NHIP_1_EARLY":
        md_phase = "Phase A"
        md_desc = "Khởi đầu Đè giá — Vừa gãy nền / MA lớn"
    elif state == "NHIP_3_REDIST":
        if rdbox.mini_utad_detected or rej_cnt >= 2:
            md_phase = "Phase C"
            md_desc = "Bẫy hồi yếu dưới MA (Mini-UTAD) — Cấm bắt đáy"
        else:
            md_phase = "Phase B"
            md_desc = "Xây hộp Tái phân phối (Hồi kỹ thuật yếu)"
    elif state == "NHIP_4_EXHAUSTION":
        md_phase = "Phase E"
        md_desc = (
            "Kiệt sức cung — Watchlist chờ chuyển sang GĐ 1 (Phase A)"
            if exhaustion_score >= 70.0
            else "Bán tháo cao trào / Quá bán sâu — Chưa tạo đáy"
        )
    elif state == "NHIP_2_SUSTAINED":
        md_phase = "Phase D"
        md_desc = "Đè giá kéo dài phá đáy liên tiếp (LH / LL)"
    else:
        md_phase = "Phase A"
        md_desc = "Chưa đủ bằng chứng xu hướng giảm"

    return MarkdownAssessment(
        active=active,
        markdown_state=state,
        markdown_label=label,
        group_type=grp,
        risk_score=risk_total,
        exhaustion_score=exhaustion_score,
        score_lh_ll_20=round(sc_lh_ll, 1),
        score_sell_bars_20=round(sc_sell, 1),
        score_redist_15=round(sc_redist, 1),
        score_rs_weak_15=round(sc_rs, 1),
        score_liq_flow_15=round(sc_liq, 1),
        score_no_bottom_15=round(no_bot_pts, 1),
        risk_band=rband,
        ma20_slope_5d=round(s20, 2),
        ma50_slope_10d=round(s50, 2),
        heavy_down_days_30=heavy_dn30,
        floor_days_20=floor20,
        bounce_trap_resistance=bounce_res,
        threatened_low=threat_low,
        dist_to_low_pct=dist_low,
        up_down_vol_ratio=up_dn,
        invalidation_price=inv_px,
        action_note=act_note,
        missing_phase_a_signals=missing_pa,
        false_signal_notes=false_notes,
        highlights=hls,
        stage_phase=md_phase,
        stage_phase_desc=md_desc,
        broke_floor_or_ma_high_vol=broke_floor_or_ma_high_vol,
        ma_bear_aligned_falling=ma_bear_aligned_falling,
        ma100_slope_10d=round(s100, 2),
        lh_ll_count=lh_ll_pairs,
        rejection_count_ma=rej_cnt,
        redist_green_vol_weak=redist_green_vol_weak,
        redist_no_hl_chain=redist_no_hl_chain,
        redist_new_sow=redist_new_sow,
        rs_rank_20d=round(rk20, 1),
        rs_bottom_20pct=rs_bottom_20pct,
        ext_ma20_pct=round(ext20, 2),
        rsi14=round(rsi, 1),
        capitulation_sc_prelim=hammer_sc,
        selling_dryup_divergence=bool(spread_dry or bull_div),
        bull_rsi_divergence=bull_div,
    )
