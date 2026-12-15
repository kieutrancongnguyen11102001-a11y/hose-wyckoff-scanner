"""Unified 4-Stage Wyckoff Cycle Router with causal hysteresis & Phase A-E classification.

Supports:
- Stage 1: Accumulation (Phase A-E)
- Stage 2: Markup & Re-accumulation (Nhịp 1 BUEC, Nhịp 2 Sustained, Nhịp 3 Re-Accum 15-60d, Nhịp 4 Overextended)
- Stage 3: Distribution (Phase A-E + Re-Accum cross-check + Breakdown sub-states)
- Stage 4: Markdown & Re-distribution (Nhịp 1-4, Blacklist + Late Markdown Exhaustion Watchlist)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np

from indicator_engine import StockFeatureSeries
from stage234_analyzers import (
    DistributionV4Assessment,
    MarkdownAssessment,
    MarkupAssessment,
    analyze_stage2_markup,
    analyze_stage3_distribution,
    analyze_stage4_markdown,
)
from structure_detector import BaseStructure, MultiStageStructures, detect_all_structures

# ==================== STAGE 1 & V3 LABELS ====================

LABEL_A = "A. Tích lũy sớm"
LABEL_B = "B. Tích lũy giữa nền"
LABEL_C = "C. Tích lũy cuối nền — đang tiến gần điểm bứt phá"
LABEL_D = "D. Đang breakout"
LABEL_E = "E. Breakout thất bại hoặc nền tích lũy bị phá vỡ"
LABEL_F = "F. Chưa đủ bằng chứng"

LABEL_P2_A = "R-A. Tái tích lũy sớm — Chặn nhịp chỉnh (P2)"
LABEL_P2_B = "R-B. Đang xây hộp tái tích lũy (P2)"
LABEL_P2_C = "R-C. Tái tích lũy test cung / MA20 (P2)"
LABEL_P2_D = "R-D. Tái tích lũy sẵn sàng bứt phá (P2)"
LABEL_P2_E = "R-E. Tái tích lũy đã thoát xa hoặc thất bại (P2)"
LABEL_REACCUM = LABEL_P2_D

LABEL_P3_A = "P3-A. Cảnh báo sớm Buying Climax / PSY (P3)"
LABEL_P3_B = "P3-B. Xây vùng phân phối đỉnh / Churning (P3)"
LABEL_P3_C = "P3-C. Bẫy vượt đỉnh giả UTAD (P3)"
LABEL_P3_D = "P3-D. SOW / LPSY phe bán áp đảo (P3)"
LABEL_P3_E = "P3-E. Xác nhận phân phối xong — Markdown (P3)"

_P2_LABEL_MAP = {
    "Phase A (Re-Accum)": LABEL_P2_A,
    "Phase B (Re-Accum)": LABEL_P2_B,
    "Phase C (Re-Accum)": LABEL_P2_C,
    "Phase D (Re-Accum)": LABEL_P2_D,
    "Phase E (Re-Accum)": LABEL_P2_E,
}

_P3_LABEL_MAP = {
    "Phase A (Dist)": LABEL_P3_A,
    "Phase B (Dist)": LABEL_P3_B,
    "Phase C (Dist)": LABEL_P3_C,
    "Phase D (Dist)": LABEL_P3_D,
    "Phase E (Dist)": LABEL_P3_E,
}

CYCLE_STAGE_1 = "STAGE_1_ACCUMULATION"
CYCLE_STAGE_2 = "STAGE_2_MARKUP"
CYCLE_STAGE_3 = "STAGE_3_DISTRIBUTION"
CYCLE_STAGE_4 = "STAGE_4_MARKDOWN"

CYCLE_NAMES_VI = {
    CYCLE_STAGE_1: "GĐ 1 — Tích lũy",
    CYCLE_STAGE_2: "GĐ 2 — Đẩy giá & Tái tích lũy",
    CYCLE_STAGE_3: "GĐ 3 — Phân phối",
    CYCLE_STAGE_4: "GĐ 4 — Đè giá & Tái phân phối",
}

CYCLE_NUM_MAP = {
    CYCLE_STAGE_1: 1,
    CYCLE_STAGE_2: 2,
    CYCLE_STAGE_3: 3,
    CYCLE_STAGE_4: 4,
}

CANONICAL_PHASES: Tuple[str, ...] = ("Phase A", "Phase B", "Phase C", "Phase D", "Phase E")

# Unified 4 Stages x 5 Phases guide shared by backend classifier, chart engine, and Web UI
STAGE_PHASE_GUIDE = {
    1: {
        "Phase A": ("Chặn đà giảm", "PS / SC / AR / ST chặn nhịp giảm trước đó"),
        "Phase B": ("Xây nền tích lũy", "Dao động ngang, biên độ và lực bán thu hẹp dần"),
        "Phase C": ("Test cung / Rũ bỏ", "Spring hoặc kiểm tra hỗ trợ tạo đáy sau cao hơn"),
        "Phase D": ("Cầu thắng thế", "SOS bật tăng kèm LPS giữ nền áp sát kháng cự"),
        "Phase E": ("Thoát nền breakout", "Đóng cửa vượt kháng cự kèm thanh khoản xác nhận"),
    },
    2: {
        "Phase A": ("Hậu bứt phá (BUEC)", "Kiểm tra lại mép trên nền cũ với khối lượng cạn dần"),
        "Phase B": ("Xây hộp Tái tích lũy", "Đi ngang hấp thụ lực cung chốt lời trong xu hướng tăng"),
        "Phase C": ("Test cung / Kéo về MA20", "Rũ bỏ ngắn hoặc điều chỉnh lành mạnh về MA20 cạn cung"),
        "Phase D": ("Sóng đẩy tiếp diễn (SOS)", "Đỉnh/đáy cao dần hoặc bật vượt hộp tái tích lũy"),
        "Phase E": ("Tăng quá mở rộng (Climax)", "Cách xa MA20/MA50 — cảnh báo chốt lời dần, tránh mua đuổi"),
    },
    3: {
        "Phase A": ("Chặn đà tăng (PSY/BC/AR)", "Buying Climax khối lượng lớn, Automatic Reaction tạo đáy hộp"),
        "Phase B": ("Dao động lỏng đỉnh hộp", "Churning — khối lượng lớn nhưng giá tiến triển kém"),
        "Phase C": ("Bẫy vượt đỉnh giả (UTAD)", "Vượt đỉnh hộp giả kích FOMO rồi kéo ngược đóng yếu"),
        "Phase D": ("Phe bán áp đảo (SOW/LPSY)", "Giảm mạnh về đáy hộp, nhịp hồi LPSY khối lượng yếu"),
        "Phase E": ("Phá vỡ nền phân phối", "Đóng cửa thủng hỗ trợ đáy hộp xác nhận Breakdown"),
    },
    4: {
        "Phase A": ("Khởi đầu Đè giá", "Vừa gãy nền phân phối hoặc phá vỡ đồng loạt MA50/MA200"),
        "Phase B": ("Xây hộp Tái phân phối", "Đi ngang tạm thời sau nhịp rơi 15–30%, phục hồi yếu dưới MA"),
        "Phase C": ("Bẫy hồi yếu (Mini-UTAD)", "Hồi chạm MA20/MA50 bị bán ngược — CẤM bắt đáy"),
        "Phase D": ("Đè giá kéo dài (LH/LL)", "Đỉnh sau thấp hơn đỉnh trước, phá đáy liên tiếp"),
        "Phase E": ("Cao trào / Kiệt sức cung", "Bán tháo quá bán sâu — Watchlist chờ chuyển sang GĐ 1"),
    },
}


def is_bearish_invalid_wyckoff(wy: "WyckoffClassification") -> bool:
    """True when stock entered failed breakout or Part 3 confirmed distribution/markdown (Phase C/D/E)."""
    if wy.stage_label in (LABEL_E, LABEL_P3_C, LABEL_P3_D, LABEL_P3_E):
        return True
    re = getattr(wy, "reaccum", None)
    if re is not None and re.reaccum_substatus == "E_REACCUM_FAILED":
        return True
    p3 = getattr(wy, "part3_dist", None)
    return bool(p3 is not None and p3.has_distribution)


@dataclass
class PhaseAEvidence:
    has_evidence: bool
    prior_decline_ok: bool
    has_ps_or_sc: bool
    has_ar: bool
    has_st: bool
    prelim_support: float
    prelim_resistance: float
    confidence: float
    missing_signals: List[str] = field(default_factory=list)
    deceleration_ok: bool = False
    has_ps: bool = False
    has_sc: bool = False
    sc_vol_ratio: float = 0.0
    sc_clv: float = 0.0
    ar_gain_pct: float = 0.0
    st_vol_or_spread_shrinking: bool = False


@dataclass
class PhaseBEvidence:
    has_evidence: bool
    sideways_duration_ok: bool
    volatility_shrinking: bool
    selling_vol_shrinking: bool
    demand_improving: bool
    no_breakdown: bool
    recovery_improving: bool = False
    up_impulse_improving: bool = False
    not_weak_downtrend_pause: bool = True


@dataclass
class PhaseCEvidence:
    has_evidence: bool
    spring_detected: bool
    spring_date: str
    spring_penetration_pct: float
    spring_penetration_atr: float
    spring_reclaim_bars: int
    spring_vol_ratio: float
    post_spring_test_ok: bool
    higher_low_detected: bool
    supply_dryup_days: int
    breakdown_hazard: bool
    effort_no_drop_days: int = 0


@dataclass
class PhaseDEvidence:
    has_evidence: bool
    higher_lows_structure: bool
    in_upper_base: bool
    sos_detected: bool
    sos_date: str
    lps_detected: bool
    lps_low: float
    ma_bullish_alignment: bool
    rs_improving: bool
    resistance_absorption: bool
    shallow_pullback_after_sos: bool = False
    no_deep_rejection_at_res: bool = False


@dataclass
class PhaseEEvidence:
    status: str  # NONE, E_EARLY_BREAKOUT, E_CONFIRMED_EXTENDED, E_FAILED_BREAKOUT
    breakout_date: str
    breakout_vol_ratio: float
    dist_above_resistance_pct: float
    holding_above_pivot: bool
    substate_4: str = "NONE"
    substate_label_vi: str = "Chưa thoát nền"
    retest_held: bool = False


@dataclass
class WyckoffClassification:
    current_phase: str          # Phase A, Phase B, Phase C, Phase D, Phase E, Undefined, or P2/P3
    stage_label: str            # One of LABEL_A .. LABEL_F / P2 / P3
    phase_confidence: float     # 0 - 100
    is_pre_breakout: bool
    last_higher_low: float
    phase_a: PhaseAEvidence
    phase_b: PhaseBEvidence
    phase_c: PhaseCEvidence
    phase_d: PhaseDEvidence
    phase_e: PhaseEEvidence
    highlights: List[str] = field(default_factory=list)
    missing_confirmations: List[str] = field(default_factory=list)


@dataclass
class CycleClassification:
    """Unified 4-stage cycle classification bundling Stages 1-4 diagnostics and hysteresis state."""

    primary_cycle: str                 # STAGE_1_ACCUMULATION .. STAGE_4_MARKDOWN
    cycle_stage_num: int               # 1, 2, 3, or 4
    cycle_name_vi: str
    raw_cycle: str
    hysteresis_confirmed: bool
    transition_note: str
    structures: MultiStageStructures
    wyckoff: WyckoffClassification
    markup: MarkupAssessment
    distribution_v4: DistributionV4Assessment
    markdown: MarkdownAssessment
    cycle_phase: str = "Phase A"          # Always one of Phase A .. Phase E
    cycle_phase_desc: str = ""
    cycle_score: float = 0.0              # Canonical /100 score for primary_cycle
    cycle_action: str = ""                # Concise action guidance for primary_cycle


def _find_swing_lows(lows: np.ndarray, order: int = 3) -> List[tuple[int, float]]:
    """Find local swing lows within a slice using causal neighborhood check."""
    swings: List[tuple[int, float]] = []
    n = len(lows)
    if n < 2 * order + 1:
        return swings
    for i in range(order, n - order):
        window = lows[i - order : i + order + 1]
        if lows[i] <= np.min(window):
            if not swings or i - swings[-1][0] >= 4:
                swings.append((i, float(lows[i])))
    return swings


def _evaluate_phase_a(feat: StockFeatureSeries, base: BaseStructure, idx: int) -> PhaseAEvidence:
    """Assess Phase A evidence (prior decline, PS/SC, AR, ST)."""
    start = base.start_idx
    search_start = max(0, start - 15)
    search_end = min(idx + 1, start + max(20, int(base.window_size * 0.45)))

    l_slice = feat.low[search_start:search_end]
    h_slice = feat.high[search_start:search_end]
    c_slice = feat.close[search_start:search_end]
    v_ratio = feat.vol_ratio20[search_start:search_end]
    c_pos = feat.close_pos[search_start:search_end]
    spr_atr = feat.spread_atr[search_start:search_end]

    prior_decline_ok = base.prior_decline_pct <= -10.0

    # Check deceleration of prior decline around base entry
    deceleration_ok = False
    if start >= 20:
        early_drop = (float(feat.close[max(0, start - 10)]) / max(float(feat.close[max(0, start - 25)]), 1e-9) - 1.0) * 100.0
        late_drop = (float(feat.close[min(idx, start + 5)]) / max(float(feat.close[max(0, start - 10)]), 1e-9) - 1.0) * 100.0
        deceleration_ok = bool(late_drop > early_drop + 1.5 or late_drop >= -3.5)
    elif prior_decline_ok:
        deceleration_ok = True

    sc_idx_rel: Optional[int] = None
    best_sc_score = -1.0
    has_ps = False
    has_sc = False
    sc_clv = 0.0
    for i in range(len(l_slice)):
        if l_slice[i] <= base.support_level * 1.05 and v_ratio[i] >= 1.15 and c_pos[i] >= 0.35:
            has_ps = True
        if l_slice[i] <= base.support_level * 1.03 and v_ratio[i] >= 1.35 and c_pos[i] >= 0.35:
            score = v_ratio[i] * (0.5 + c_pos[i]) * (0.8 + 0.2 * spr_atr[i])
            if score > best_sc_score:
                best_sc_score = score
                sc_idx_rel = i
        if l_slice[i] <= base.support_level * 1.035 and v_ratio[i] >= 1.55 and spr_atr[i] >= 1.10 and c_pos[i] >= 0.42:
            has_sc = True

    has_ps_or_sc = sc_idx_rel is not None
    low_anchor_rel = sc_idx_rel if sc_idx_rel is not None else (int(np.argmin(l_slice)) if len(l_slice) else 0)
    prelim_support = float(l_slice[low_anchor_rel]) if len(l_slice) else base.support_level
    sc_vol_r = float(v_ratio[low_anchor_rel]) if len(v_ratio) else 1.0
    sc_clv = float(c_pos[low_anchor_rel]) if len(c_pos) else 0.5
    sc_spr = float(spr_atr[low_anchor_rel]) if len(spr_atr) else 1.0

    ar_slice_h = h_slice[low_anchor_rel : min(len(h_slice), low_anchor_rel + 16)]
    prelim_resistance = float(np.max(ar_slice_h)) if len(ar_slice_h) > 0 else base.resistance_level
    ar_gain_pct = (prelim_resistance / prelim_support - 1.0) * 100.0 if prelim_support > 0 else 0.0
    has_ar = ar_gain_pct >= 4.5

    has_st = False
    st_vol_or_spread_shrinking = False
    for j in range(low_anchor_rel + 4, len(l_slice)):
        if l_slice[j] <= prelim_support * 1.035 and c_slice[j] >= prelim_support * 0.985:
            vol_shrunk = bool(v_ratio[j] < max(0.95, sc_vol_r * 0.85))
            spr_shrunk = bool(spr_atr[j] < max(0.92, sc_spr * 0.82))
            if vol_shrunk or spr_shrunk:
                st_vol_or_spread_shrinking = True
            if vol_shrunk:
                has_st = True
                break

    conf = 0.0
    if prior_decline_ok:
        conf += 30.0
    if has_ps_or_sc:
        conf += 25.0
    if has_ar:
        conf += 25.0
    if has_st or st_vol_or_spread_shrinking:
        conf += 20.0 if has_st else 14.0

    missing: List[str] = []
    if not prior_decline_ok:
        missing.append("Chưa thấy nhịp giảm trước đó đủ rõ (>=10%)")
    if not has_ps_or_sc:
        missing.append("Không có phiên Selling Climax khối lượng đột biến rõ nét (không bắt buộc)")
    if not has_ar:
        missing.append("Nhịp hồi tự động (AR) tạo biên trên chưa rõ")
    if not (has_st or st_vol_or_spread_shrinking):
        missing.append("Chưa có Secondary Test khối lượng/biên độ suy giảm về vùng đáy")

    has_ev = prior_decline_ok and (has_ar or has_st or st_vol_or_spread_shrinking or has_ps_or_sc)
    return PhaseAEvidence(
        has_evidence=has_ev,
        prior_decline_ok=prior_decline_ok,
        has_ps_or_sc=has_ps_or_sc,
        has_ar=has_ar,
        has_st=has_st,
        prelim_support=prelim_support,
        prelim_resistance=prelim_resistance,
        confidence=conf,
        missing_signals=missing,
        deceleration_ok=deceleration_ok,
        has_ps=has_ps,
        has_sc=has_sc,
        sc_vol_ratio=round(sc_vol_r, 2),
        sc_clv=round(sc_clv, 2),
        ar_gain_pct=round(ar_gain_pct, 1),
        st_vol_or_spread_shrinking=st_vol_or_spread_shrinking,
    )


def _evaluate_phase_b(feat: StockFeatureSeries, base: BaseStructure, idx: int) -> PhaseBEvidence:
    """Assess Phase B sideways cause-building & supply absorption."""
    duration_ok = base.found and base.window_size >= 40 and base.containment_ratio >= 0.72
    vol_shrink = base.volatility_contraction < 1.02 or base.range_contraction < 0.92
    sell_shrink = base.down_vol_contraction < 1.02
    demand_imp = base.up_down_vol_ratio_late >= 1.0
    recent_c = feat.close[max(base.start_idx, idx - 19) : idx + 1]
    breakdown_cnt = int(np.sum(recent_c < base.support_level * 0.97))
    no_bd = breakdown_cnt == 0

    up_imp_ok = bool(base.up_vol_late >= base.up_vol_early * 0.96 or base.up_down_vol_ratio_late >= 1.05)
    recovery_imp = False
    if base.found and idx > base.start_idx + 16:
        mid_i = base.start_idx + (idx - base.start_idx) // 2
        r_early_up = feat.ret[base.start_idx : mid_i][feat.ret[base.start_idx : mid_i] > 0]
        r_late_up = feat.ret[mid_i : idx + 1][feat.ret[mid_i : idx + 1] > 0]
        m_eu = float(np.mean(r_early_up)) if len(r_early_up) else 0.01
        m_lu = float(np.mean(r_late_up)) if len(r_late_up) else 0.0
        recovery_imp = bool(m_lu >= m_eu * 0.98 or base.base_position >= 0.52)
    not_weak_dt = not base.stage4_downtrend_warning

    has_ev = duration_ok and no_bd and (vol_shrink or sell_shrink)
    return PhaseBEvidence(
        has_evidence=has_ev,
        sideways_duration_ok=duration_ok,
        volatility_shrinking=vol_shrink,
        selling_vol_shrinking=sell_shrink,
        demand_improving=demand_imp,
        no_breakdown=no_bd,
        recovery_improving=recovery_imp,
        up_impulse_improving=up_imp_ok,
        not_weak_downtrend_pause=not_weak_dt,
    )


def _evaluate_phase_c(
    feat: StockFeatureSeries,
    base: BaseStructure,
    idx: int,
) -> tuple[PhaseCEvidence, float]:
    """Assess Phase C (Spring/Shakeout or Higher-Low + Supply Dry-Up) and return last swing low."""
    start = base.start_idx
    l_base = feat.low[start : idx + 1]
    c_base = feat.close[start : idx + 1]
    v_ratio_base = feat.vol_ratio20[start : idx + 1]
    spr_atr_base = feat.spread_atr[start : idx + 1]
    r_base = feat.ret[start : idx + 1]
    dates_base = feat.dates[start : idx + 1]

    cur_atr = float(feat.atr14[idx]) if not np.isnan(feat.atr14[idx]) else base.support_level * 0.025
    S = base.support_level

    recent_10_c = feat.close[max(start, idx - 9) : idx + 1]
    recent_10_v = feat.vol_ratio20[max(start, idx - 9) : idx + 1]
    below_s_days = int(np.sum(recent_10_c < S * 0.975))
    cur_c = float(feat.close[idx])
    breakdown_hazard = bool(
        (below_s_days >= 3 and cur_c < S * 0.985)
        or (cur_c < S * 0.965 and float(np.mean(recent_10_v[-3:])) > 1.05)
    )

    scan_offset = max(0, len(l_base) - 35)
    spring_detected = False
    spring_date = ""
    pen_pct = 0.0
    pen_atr = 0.0
    reclaim_bars = 99
    spring_vol_r = 0.0
    post_test_ok = False

    if not breakdown_hazard and base.found:
        for i in range(len(l_base) - 1, scan_offset - 1, -1):
            if l_base[i] < S * 0.992:
                reclaim_idx: Optional[int] = None
                for k in range(i, min(len(c_base), i + 4)):
                    if c_base[k] >= S * 0.990:
                        reclaim_idx = k
                        break
                if reclaim_idx is None:
                    continue
                depth_pct = (S - l_base[i]) / S * 100.0
                depth_atr = (S - l_base[i]) / max(cur_atr, 1e-9)
                if depth_pct > 12.0 or depth_atr > 3.5:
                    continue
                spring_detected = True
                spring_date = str(dates_base[i])
                pen_pct = float(depth_pct)
                pen_atr = float(depth_atr)
                reclaim_bars = int(reclaim_idx - i)
                spring_vol_r = float(v_ratio_base[i])
                if reclaim_idx + 1 < len(c_base):
                    post_c = c_base[reclaim_idx + 1 :]
                    post_v = v_ratio_base[reclaim_idx + 1 :]
                    post_r = r_base[reclaim_idx + 1 :]
                    dn_post = post_v[post_r < 0]
                    post_test_ok = bool(
                        np.all(post_c >= S * 0.985)
                        and (len(dn_post) == 0 or float(np.mean(dn_post)) < max(1.0, spring_vol_r * 0.85))
                    )
                else:
                    post_test_ok = bool(feat.close_pos[idx] >= 0.55)
                break

    swings = _find_swing_lows(l_base, order=3)
    higher_low = False
    last_hl = float(np.min(l_base[-min(15, len(l_base)) :]))
    if len(swings) >= 2:
        prev_low = swings[-2][1]
        last_low = swings[-1][1]
        higher_low = last_low > prev_low * 1.005 and last_low >= S * 0.985
        last_hl = last_low
    elif len(l_base) >= 30:
        first_half_low = float(np.min(l_base[: len(l_base) // 2]))
        recent_low = float(np.min(l_base[-15:]))
        higher_low = recent_low > first_half_low * 1.015
        last_hl = recent_low

    tail_n = min(20, len(c_base))
    dryup_mask = (
        (r_base[-tail_n:] <= 0.002)
        & (v_ratio_base[-tail_n:] < 0.78)
        & (spr_atr_base[-tail_n:] < 0.85)
        & (l_base[-tail_n:] >= S * 0.985)
    )
    supply_dryup_days = int(np.sum(dryup_mask))

    cpos_base = feat.close_pos[start : idx + 1]
    effort_no_drop_mask = (
        (r_base[-tail_n:] <= 0.002)
        & (r_base[-tail_n:] >= -0.009)
        & (v_ratio_base[-tail_n:] >= 0.90)
        & (cpos_base[-tail_n:] >= 0.42)
        & (l_base[-tail_n:] >= S * 0.985)
    )
    effort_no_drop_days = int(np.sum(effort_no_drop_mask))

    has_ev = (not breakdown_hazard) and base.found and (
        spring_detected or (higher_low and (supply_dryup_days >= 1 or effort_no_drop_days >= 2))
    )

    return (
        PhaseCEvidence(
            has_evidence=has_ev,
            spring_detected=spring_detected,
            spring_date=spring_date,
            spring_penetration_pct=pen_pct,
            spring_penetration_atr=pen_atr,
            spring_reclaim_bars=reclaim_bars,
            spring_vol_ratio=spring_vol_r,
            post_spring_test_ok=post_test_ok,
            higher_low_detected=higher_low,
            supply_dryup_days=supply_dryup_days,
            breakdown_hazard=breakdown_hazard,
            effort_no_drop_days=effort_no_drop_days,
        ),
        last_hl,
    )


def _evaluate_phase_d(
    feat: StockFeatureSeries,
    base: BaseStructure,
    phase_c: PhaseCEvidence,
    idx: int,
) -> PhaseDEvidence:
    """Assess Phase D (SOS, LPS, higher lows, upper base positioning, RS)."""
    R = base.resistance_level
    S = base.support_level
    c_now = float(feat.close[idx])

    in_upper_base = base.found and base.base_position >= 0.55 and base.dist_to_resistance_pct >= -1.5

    low_20 = float(feat.low_20[idx]) if not np.isnan(feat.low_20[idx]) else c_now
    hl_struct = phase_c.higher_low_detected or (low_20 >= base.abs_min_low * 1.025 and c_now > S * 1.02)

    sos_start = max(base.start_idx, idx - 24)
    sos_idx: Optional[int] = None
    sos_date = ""
    for j in range(idx, sos_start - 1, -1):
        atr_p = float(feat.atr_pct[j]) if not np.isnan(feat.atr_pct[j]) else 0.02
        strong_bar = (
            feat.ret[j] >= max(0.018, 1.10 * atr_p)
            and feat.close_pos[j] >= 0.60
            and feat.vol_ratio20[j] >= 1.25
        )
        thrust_3d = False
        if j >= sos_start + 2 and feat.close[j - 2] > 0:
            ret_3d = feat.close[j] / feat.close[j - 2] - 1.0
            avg_vr = float(np.mean(feat.vol_ratio20[j - 2 : j + 1]))
            thrust_3d = ret_3d >= 0.045 and avg_vr >= 1.15 and feat.close_pos[j] >= 0.55
        if strong_bar or thrust_3d:
            sos_idx = j
            sos_date = str(feat.dates[j])
            break

    sos_detected = sos_idx is not None

    lps_detected = False
    lps_low = low_20
    if sos_idx is not None and idx - sos_idx >= 2:
        pb_l = feat.low[sos_idx + 1 : idx + 1]
        pb_r = feat.ret[sos_idx + 1 : idx + 1]
        pb_vr = feat.vol_ratio20[sos_idx + 1 : idx + 1]
        min_pb_low = float(np.min(pb_l))
        dn_pb = pb_vr[pb_r < 0]
        avg_dn_vr = float(np.mean(dn_pb)) if len(dn_pb) > 0 else 0.70
        mid_base = S + 0.40 * (R - S)
        if min_pb_low >= mid_base and avg_dn_vr <= 0.90 and c_now >= min_pb_low * 1.005:
            lps_detected = True
            lps_low = min_pb_low
    ma20_now = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else c_now
    ma20_prev = float(feat.ma20[idx - 5]) if idx >= 5 and not np.isnan(feat.ma20[idx - 5]) else ma20_now
    ma50_now = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else c_now
    ma_align = bool(c_now >= ma20_now * 0.995 and ma20_now >= ma20_prev * 0.997 and c_now >= ma50_now * 0.985)

    if not lps_detected and base.found and idx >= base.start_idx + 20 and ma_align and base.volatility_contraction <= 1.05:
        tail_l = feat.low[idx - 9 : idx + 1]
        tail_r = feat.ret[idx - 9 : idx + 1]
        tail_vr = feat.vol_ratio20[idx - 9 : idx + 1]
        dn_vr = tail_vr[tail_r < 0]
        if (
            float(np.min(tail_l)) >= S + 0.45 * (R - S)
            and (len(dn_vr) == 0 or float(np.mean(dn_vr)) <= 0.85)
            and phase_c.supply_dryup_days >= 1
        ):
            lps_detected = True
            lps_low = float(np.min(tail_l))

    rs20 = float(feat.rs_ret_20[idx]) if not np.isnan(feat.rs_ret_20[idx]) else 0.0
    rs_ma = float(feat.rs_ma20[idx]) if not np.isnan(feat.rs_ma20[idx]) else 0.0
    rs_improving = bool(rs20 > 0.005 or (rs_ma > 0 and feat.rs_line[idx] > rs_ma))
    res_absorption = bool(base.resistance_tests >= 2 and base.base_position >= 0.50)

    shallow_pb_after_sos = False
    if sos_idx is not None and idx > sos_idx:
        sos_vr = float(feat.vol_ratio20[sos_idx])
        pb_vr_all = feat.vol_ratio20[sos_idx + 1 : idx + 1]
        pb_min_l = float(np.min(feat.low[sos_idx + 1 : idx + 1]))
        shallow_pb_after_sos = bool(pb_min_l >= S + 0.42 * max(R - S, 1e-9) and float(np.mean(pb_vr_all)) < max(1.0, sos_vr * 0.85))
    no_deep_rej = bool(
        base.found
        and base.resistance_tests >= 1
        and float(np.min(feat.low[max(base.start_idx, idx - 11) : idx + 1])) >= S + 0.35 * max(R - S, 1e-9)
    )

    has_demand_trigger = bool(
        sos_detected
        or lps_detected
        or (phase_c.spring_detected and ma_align)
    )
    ev_score = sum([
        int(hl_struct),
        int(in_upper_base),
        int(sos_detected),
        int(lps_detected),
        int(ma_align),
        int(rs_improving),
    ])
    has_ev = (
        base.found
        and not phase_c.breakdown_hazard
        and in_upper_base
        and has_demand_trigger
        and (base.up_down_vol_ratio_late >= 0.85 or sos_detected)
        and ev_score >= 4
    )

    return PhaseDEvidence(
        has_evidence=has_ev,
        higher_lows_structure=hl_struct,
        in_upper_base=in_upper_base,
        sos_detected=sos_detected,
        sos_date=sos_date,
        lps_detected=lps_detected,
        lps_low=lps_low,
        ma_bullish_alignment=ma_align,
        rs_improving=rs_improving,
        resistance_absorption=res_absorption,
        shallow_pullback_after_sos=shallow_pb_after_sos,
        no_deep_rejection_at_res=no_deep_rej,
    )


def _evaluate_phase_e(
    feat: StockFeatureSeries,
    base: BaseStructure,
    idx: int,
) -> PhaseEEvidence:
    """Assess Phase E across all 4 required breakout states (early, confirmed, extended, failed)."""
    R = base.resistance_level
    c_now = float(feat.close[idx])
    dist_above = (c_now / R - 1.0) * 100.0 if R > 0 else 0.0

    if not base.found:
        return PhaseEEvidence("NONE", "", 0.0, dist_above, False, "NONE", "Chưa hình thành nền", False)

    lookback = max(base.start_idx, idx - 12)
    bo_idx: Optional[int] = None
    for j in range(lookback, idx + 1):
        if feat.close[j] > R * 1.015:
            bo_idx = j
            break

    if bo_idx is None:
        return PhaseEEvidence("NONE", "", 0.0, dist_above, False, "NONE", "Giá còn trong vùng nền tích lũy", False)

    bo_date = str(feat.dates[bo_idx])
    bo_vr = float(np.max(feat.vol_ratio20[bo_idx : idx + 1]))
    bo_confirmed = any(
        feat.vol_ratio20[k] >= 1.25 and feat.close_pos[k] >= 0.55 and feat.ret[k] > 0
        for k in range(bo_idx, idx + 1)
    )
    bars_since_bo = idx - bo_idx
    retest_held = bool(np.all(feat.close[bo_idx : idx + 1] >= R * 0.992))

    if c_now < R * 0.992 and bo_idx < idx:
        return PhaseEEvidence(
            "E_FAILED_BREAKOUT",
            bo_date,
            bo_vr,
            dist_above,
            False,
            "E4_FAILED_BREAKOUT",
            "(4) Breakout thất bại — giá rơi ngược vào trong nền",
            False,
        )

    if c_now > R * 1.015:
        if dist_above > 8.0:
            return PhaseEEvidence(
                "E_CONFIRMED_EXTENDED",
                bo_date,
                bo_vr,
                dist_above,
                True,
                "E3_EXTENDED",
                f"(3) Đã tăng quá xa khỏi nền (+{dist_above:.1f}% > 8% — R:R hết hấp dẫn)",
                retest_held,
            )
        if dist_above <= 5.0 and bo_confirmed and bars_since_bo <= 5:
            sub4 = "E2_CONFIRMED_BREAKOUT" if (bars_since_bo >= 2 and retest_held and dist_above >= 2.0) else "E1_EARLY_BREAKOUT"
            lbl4 = (
                f"(2) Breakout đã xác nhận (giữ trên KC {bars_since_bo + 1} phiên, +{dist_above:.1f}%)"
                if sub4 == "E2_CONFIRMED_BREAKOUT"
                else f"(1) Mới bắt đầu breakout (+{dist_above:.1f}% trên KC, KL {bo_vr:.2f}x)"
            )
            return PhaseEEvidence("E_EARLY_BREAKOUT", bo_date, bo_vr, dist_above, True, sub4, lbl4, retest_held)
        if dist_above > 5.0:
            return PhaseEEvidence(
                "E_CONFIRMED_EXTENDED",
                bo_date,
                bo_vr,
                dist_above,
                True,
                "E2_CONFIRMED_BREAKOUT",
                f"(2) Breakout đã xác nhận (+{dist_above:.1f}% trên KC, retest giữ vững)",
                retest_held,
            )
        return PhaseEEvidence(
            "E_EARLY_BREAKOUT",
            bo_date,
            bo_vr,
            dist_above,
            True,
            "E1_EARLY_BREAKOUT",
            f"(1) Mới vượt kháng cự (+{dist_above:.1f}%, cần thêm KL xác nhận)",
            retest_held,
        )

    return PhaseEEvidence("NONE", "", 0.0, dist_above, False, "NONE", "Giá đang kiểm tra sát kháng cự", False)


def classify_wyckoff_phase(
    feat: StockFeatureSeries,
    base: BaseStructure,
    idx: int,
) -> WyckoffClassification:
    """Synthesize Part 1 + V3 Part 2/Part 3 Phase A-E classification (100% compatible with V3-3)."""
    pa = _evaluate_phase_a(feat, base, idx)
    pb = _evaluate_phase_b(feat, base, idx)
    pc, last_hl = _evaluate_phase_c(feat, base, idx)
    pd_ev = _evaluate_phase_d(feat, base, pc, idx)
    pe = _evaluate_phase_e(feat, base, idx)

    highlights: List[str] = []
    missing: List[str] = []

    if base.found:
        highlights.append(
            f"Nền {base.window_size} phiên ({base.start_date}..{base.end_date}), biên độ {base.base_width_pct:.1f}%, "
            f"kiểm định hỗ trợ {base.support_tests}x / kháng cự {base.resistance_tests}x"
        )
    if pb.volatility_shrinking:
        highlights.append(f"Biến động thu hẹp (ATR% cuối/đầu = {base.volatility_contraction:.2f}x)")
    if pb.selling_vol_shrinking:
        highlights.append(f"Áp lực bán giảm dần (KL phiên giảm cuối/đầu = {base.down_vol_contraction:.2f}x)")
    if pc.spring_detected:
        highlights.append(
            f"Spring ngày {pc.spring_date}: xuyên hỗ trợ {pc.spring_penetration_pct:.1f}% "
            f"({pc.spring_penetration_atr:.2f} ATR), hồi lại sau {pc.spring_reclaim_bars} phiên"
        )
    if pc.higher_low_detected:
        highlights.append("Đáy sau cao hơn đáy trước (Higher Lows)")
    if pc.supply_dryup_days >= 2:
        highlights.append(f"Cạn cung ({pc.supply_dryup_days} phiên giảm biên hẹp & KL thấp trong 20 phiên)")
    if pd_ev.sos_detected:
        highlights.append(f"Sign of Strength (SOS) ngày {pd_ev.sos_date}")
    if pd_ev.lps_detected:
        highlights.append(f"Last Point of Support (LPS) giữ nền trên vùng {pd_ev.lps_low:.2f}")
    if pd_ev.rs_improving:
        rs20_pct = (feat.rs_ret_20[idx] * 100.0) if not np.isnan(feat.rs_ret_20[idx]) else 0.0
        highlights.append(f"RS 20 phiên vượt trội VN-Index ({rs20_pct:+.1f}%)")

    if pe.status == "E_FAILED_BREAKOUT" or pc.breakdown_hazard:
        phase = "Phase E (Failed)" if pe.status == "E_FAILED_BREAKOUT" else "Breakdown"
        label = LABEL_E
        conf = 75.0
        is_pre_bo = False
        if pc.breakdown_hazard:
            missing.append("Giá thủng vùng hỗ trợ nền và chưa phục hồi — rủi ro gãy nền")
        if pe.status == "E_FAILED_BREAKOUT":
            missing.append(f"Breakout ngày {pe.breakout_date} đã thất bại và quay lại dưới kháng cự")
    elif not base.found or (base.stage4_downtrend_warning and not pc.spring_detected and not pd_ev.sos_detected):
        phase = "Undefined"
        label = LABEL_F
        conf = 30.0
        is_pre_bo = False
        if base.stage4_downtrend_warning:
            missing.append("Cổ phiếu vẫn nằm trong xu hướng giảm dài hạn (dưới MA200 dốc xuống)")
        else:
            missing.append(base.reject_reason or "Chưa hình thành cấu trúc tích lũy rõ ràng")
    elif pe.status in ("E_EARLY_BREAKOUT", "E_CONFIRMED_EXTENDED"):
        phase = "Phase E"
        label = LABEL_D
        conf = 80.0 if pe.breakout_vol_ratio >= 1.25 else 62.0
        is_pre_bo = False
        if pe.status == "E_CONFIRMED_EXTENDED":
            missing.append(f"Đã vượt kháng cự +{pe.dist_above_resistance_pct:.1f}% (điểm mua nền đã qua)")
        if pe.breakout_vol_ratio < 1.25:
            missing.append("Khối lượng breakout chưa thực sự bùng nổ (>=1.25x TB20)")
    elif pd_ev.has_evidence or (
        pc.has_evidence
        and base.base_position >= 0.50
        and -1.5 <= base.dist_to_resistance_pct <= 10.5
        and pd_ev.ma_bullish_alignment
    ):
        phase = "Phase D" if pd_ev.has_evidence else "Phase C->D"
        label = LABEL_C
        is_pre_bo = True
        conf = 65.0
        if pd_ev.sos_detected:
            conf += 10.0
        if pd_ev.lps_detected:
            conf += 10.0
        if pc.spring_detected:
            conf += 8.0
        if pd_ev.rs_improving:
            conf += 5.0
        conf = min(95.0, conf)
        if not pd_ev.sos_detected:
            missing.append("Chưa có phiên SOS bùng nổ khối lượng rõ rệt gần đây")
        if base.dist_to_resistance_pct > 2.0:
            missing.append(f"Còn cách kháng cự {base.dist_to_resistance_pct:.1f}% — cần bứt phá kèm KL >= 1.4x TB20 để xác nhận")
        else:
            missing.append("Cần phiên đóng cửa vượt hẳn kháng cự với KL >= 1.4x TB20 để xác nhận Phase E")
    elif pc.has_evidence:
        phase = "Phase C"
        if base.base_position >= 0.48 and base.dist_to_resistance_pct <= 12.0 and pd_ev.rs_improving:
            label = LABEL_C
            is_pre_bo = True
        else:
            label = LABEL_B
            is_pre_bo = False
        conf = 62.0 + (12.0 if pc.post_spring_test_ok else 0.0) + (8.0 if pc.supply_dryup_days >= 2 else 0.0)
        missing.append("Cần thêm SOS và giá dịch chuyển lên phần trên của nền (Phase D)")
    elif pb.has_evidence:
        phase = "Phase B"
        if base.window_size <= 55 and pa.has_evidence and base.base_position < 0.45:
            label = LABEL_A
        else:
            label = LABEL_B
        is_pre_bo = False
        conf = 58.0 + (10.0 if pb.volatility_shrinking else 0.0) + (8.0 if pb.demand_improving else 0.0)
        missing.append("Chưa có tín hiệu Phase C (Spring/Higher-Low cạn cung) hoặc Phase D (SOS/LPS)")
    elif pa.has_evidence:
        phase = "Phase A"
        label = LABEL_A
        is_pre_bo = False
        conf = max(45.0, pa.confidence * 0.8)
        missing.append("Nền tích lũy Phase B mới hình thành, cần thêm thời gian hấp thụ cung")
    else:
        phase = "Undefined"
        label = LABEL_F
        is_pre_bo = False
        conf = 35.0
        missing.append("Chưa đủ bằng chứng Wyckoff đồng thuận giữa giá và khối lượng")

    wy = WyckoffClassification(
        current_phase=phase,
        stage_label=label,
        phase_confidence=float(round(min(98.0, conf), 1)),
        is_pre_breakout=is_pre_bo,
        last_higher_low=last_hl,
        phase_a=pa,
        phase_b=pb,
        phase_c=pc,
        phase_d=pd_ev,
        phase_e=pe,
        highlights=highlights,
        missing_confirmations=missing,
    )

    from wyckoff_v3 import detect_reaccumulation, detect_stock_distribution

    in_stage4_blocked = False
    if base.stage4_downtrend_warning:
        ma50_now = float(feat.ma50[idx]) if feat.ma50[idx] == feat.ma50[idx] else float(feat.close[idx])
        reclaimed_ma50 = float(feat.close[idx]) >= ma50_now * 0.995
        strong_reversal = bool(pc.spring_detected and pd_ev.sos_detected)
        if not (reclaimed_ma50 or strong_reversal) and wy.stage_label not in (LABEL_E, LABEL_F):
            wy.current_phase = "Undefined"
            wy.stage_label = LABEL_F
            wy.phase_confidence = 30.0
            wy.is_pre_breakout = False
            in_stage4_blocked = True
            msg = "Cổ phiếu đang trong xu hướng giảm Stage 4 (dưới MA200 dốc xuống & chưa vượt lại MA50)"
            if msg not in wy.missing_confirmations:
                wy.missing_confirmations.insert(0, msg)

    dist_ev = detect_stock_distribution(feat, idx, base_resistance=base.resistance_level if base.found else None)
    setattr(wy, "part3_dist", dist_ev)

    if dist_ev.has_distribution:
        p3_ph = dist_ev.dist_phase if dist_ev.dist_phase in _P3_LABEL_MAP else "Phase C (Dist)"
        wy.current_phase = p3_ph
        wy.stage_label = _P3_LABEL_MAP[p3_ph]
        wy.phase_confidence = dist_ev.phase_confidence
        wy.is_pre_breakout = False
        wy.highlights = list(dist_ev.signals)
        wy.missing_confirmations = list(dist_ev.missing_confirmations) or ["Đang phân phối vùng đỉnh (Phần 3)"]
        setattr(wy, "reaccum", detect_reaccumulation(feat, idx, dist_ev))
        return wy

    is_clean_p1_buy = bool(
        (wy.current_phase in ("Phase C", "Phase D") and wy.is_pre_breakout)
        or wy.phase_e.status == "E_EARLY_BREAKOUT"
    )

    if dist_ev.mild_warning and not is_clean_p1_buy:
        p3_w = dist_ev.dist_phase if dist_ev.dist_phase in _P3_LABEL_MAP else "Phase B (Dist)"
        wy.current_phase = p3_w
        wy.stage_label = _P3_LABEL_MAP[p3_w]
        wy.phase_confidence = dist_ev.phase_confidence
        wy.is_pre_breakout = False
        wy.highlights = list(dist_ev.signals) + [h for h in wy.highlights if h not in dist_ev.signals]
        wy.missing_confirmations = list(dist_ev.missing_confirmations)
        setattr(wy, "reaccum", detect_reaccumulation(feat, idx, dist_ev))
        return wy

    reaccum_ev = detect_reaccumulation(feat, idx, dist_ev)
    setattr(wy, "reaccum", reaccum_ev)

    is_failed_or_breakdown = (wy.stage_label == LABEL_E) or in_stage4_blocked or base.stage4_downtrend_warning
    if reaccum_ev.found and not is_clean_p1_buy and not is_failed_or_breakdown:
        p2_phase = reaccum_ev.reaccum_phase
        wy.current_phase = p2_phase
        wy.stage_label = _P2_LABEL_MAP.get(p2_phase, LABEL_P2_B)
        wy.phase_confidence = reaccum_ev.phase_confidence
        wy.is_pre_breakout = p2_phase in ("Phase C (Re-Accum)", "Phase D (Re-Accum)")
        wy.highlights = reaccum_ev.highlights + [h for h in wy.highlights if h not in reaccum_ev.highlights]
        wy.missing_confirmations = list(reaccum_ev.missing_confirmations)
    elif dist_ev.dist_phase == "Phase A (Dist)":
        for sig in dist_ev.signals:
            if sig not in wy.highlights:
                wy.highlights.append(sig)
        if wy.current_phase == "Undefined":
            wy.current_phase = "Phase A (Dist)"
            wy.stage_label = LABEL_P3_A
            wy.phase_confidence = dist_ev.phase_confidence
            wy.missing_confirmations = list(dist_ev.missing_confirmations)

    return wy


def _decide_raw_cycle(
    wy: WyckoffClassification,
    base: BaseStructure,
    markup: MarkupAssessment,
    dist_v4: DistributionV4Assessment,
    markdown: MarkdownAssessment,
) -> str:
    """Resolve instantaneous primary stage (1..4) from Stages 1-4 assessments with cross-checks."""
    # Cross-check: Distribution vs Re-accum cancellation
    if dist_v4.active and dist_v4.dist_phase != "NONE":
        if dist_v4.dist_phase == "Phase E (Dist)" and markdown.active and markdown.risk_score >= 60.0:
            return CYCLE_STAGE_4
        if dist_v4.dist_phase in ("Phase B (Dist)", "Phase C (Dist)", "Phase D (Dist)", "Phase E (Dist)") and dist_v4.risk_score >= 52.0:
            return CYCLE_STAGE_3

    # Clear Stage-4 Markdown / Blacklist (unless healthy Stage-1 base recovery without Stage-4 block)
    if markdown.active and (markdown.risk_score >= 52.0 or base.stage4_downtrend_warning or wy.stage_label == LABEL_E):
        if not (wy.is_pre_breakout and not wy.current_phase.endswith("(Re-Accum)") and markdown.risk_score < 62.0):
            return CYCLE_STAGE_4

    # Stage 2 Markup / BUEC / Re-Accum
    is_p2_reaccum = wy.current_phase.endswith("(Re-Accum)")
    if is_p2_reaccum or (
        markup.active
        and markup.markup_state in ("NHIP_1_BUEC", "NHIP_2_SUSTAINED", "NHIP_3_REACCUM", "NHIP_4_OVEREXTENDED")
        and (not base.found or base.prior_decline_pct > -10.0 or wy.phase_e.status != "NONE" or markup.markup_state == "NHIP_4_OVEREXTENDED")
    ):
        return CYCLE_STAGE_2

    # Stage 1 Accumulation (base 40-120d)
    if wy.stage_label in (LABEL_A, LABEL_B, LABEL_C, LABEL_D) and wy.phase_e.status in ("NONE", "E_EARLY_BREAKOUT"):
        return CYCLE_STAGE_1

    if markup.active:
        return CYCLE_STAGE_2
    if dist_v4.active:
        return CYCLE_STAGE_3
    if markdown.active or base.stage4_downtrend_warning:
        return CYCLE_STAGE_4
    return CYCLE_STAGE_1


def _resolve_canonical_cycle_phase(
    primary_cycle: str,
    wy: WyckoffClassification,
    markup: MarkupAssessment,
    dist_v4: DistributionV4Assessment,
    markdown: MarkdownAssessment,
) -> Tuple[str, str, float, str]:
    """Normalize primary stage into one canonical (Phase A..E, desc, stage_score, action) tuple."""
    stage_num = CYCLE_NUM_MAP.get(primary_cycle, 1)
    if stage_num == 2:
        ph = markup.stage_phase if markup.stage_phase in CANONICAL_PHASES else "Phase B"
        desc = markup.stage_phase_desc or STAGE_PHASE_GUIDE[2][ph][1]
        return ph, desc, float(markup.score_total), markup.action_group
    if stage_num == 3:
        ph = dist_v4.stage_phase if dist_v4.stage_phase in CANONICAL_PHASES else "Phase B"
        desc = dist_v4.stage_phase_desc or STAGE_PHASE_GUIDE[3][ph][1]
        return ph, desc, float(dist_v4.risk_score), dist_v4.action_group
    if stage_num == 4:
        ph = markdown.stage_phase if markdown.stage_phase in CANONICAL_PHASES else "Phase D"
        desc = markdown.stage_phase_desc or STAGE_PHASE_GUIDE[4][ph][1]
        return ph, desc, float(markdown.risk_score), markdown.action_note

    # Stage 1 Accumulation: normalize internal Wyckoff phase labels onto Phase A..E
    raw_ph = wy.current_phase or ""
    if raw_ph.startswith("Phase E") or raw_ph == "Breakdown":
        ph = "Phase E"
        desc = (
            "Breakout thất bại / Phá vỡ nền"
            if (raw_ph != "Phase E" or wy.stage_label == LABEL_E)
            else "Đóng cửa vượt kháng cự kèm thanh khoản xác nhận"
        )
    elif raw_ph in ("Phase D", "Phase C->D") or raw_ph.startswith("Phase D"):
        ph = "Phase D"
        desc = STAGE_PHASE_GUIDE[1]["Phase D"][1]
    elif raw_ph.startswith("Phase C"):
        ph = "Phase C"
        desc = STAGE_PHASE_GUIDE[1]["Phase C"][1]
    elif raw_ph.startswith("Phase B"):
        ph = "Phase B"
        desc = STAGE_PHASE_GUIDE[1]["Phase B"][1]
    else:
        ph = "Phase A"
        desc = (
            "Chưa đủ bằng chứng tạo nền tích lũy rõ ràng"
            if raw_ph == "Undefined"
            else STAGE_PHASE_GUIDE[1]["Phase A"][1]
        )
    act = (
        "Breakout thất bại / Phá nền — Không mua"
        if wy.stage_label == LABEL_E
        else ("Theo dõi sát vùng nổ / LPS" if wy.is_pre_breakout else "Chờ đủ bằng chứng nền")
    )
    return ph, desc, round(float(wy.phase_confidence), 1), act


def _item(label: str, ok: bool, detail: str) -> dict:
    return {"label": label, "ok": bool(ok), "detail": detail}


def build_stage_phase_cards(cycle_cls: "CycleClassification") -> List[dict]:
    """Build a uniform 5-card (Phase A..E) diagnostic list with detailed quantitative checklists per Stage."""
    s_num = cycle_cls.cycle_stage_num
    cur_ph = cycle_cls.cycle_phase if cycle_cls.cycle_phase in CANONICAL_PHASES else "Phase A"
    cur_idx = CANONICAL_PHASES.index(cur_ph)
    guide = STAGE_PHASE_GUIDE.get(s_num, STAGE_PHASE_GUIDE[1])
    wy = cycle_cls.wyckoff
    st = cycle_cls.structures
    mk = cycle_cls.markup
    d3 = cycle_cls.distribution_v4
    md = cycle_cls.markdown

    cards: List[dict] = []
    for idx_ph, ph in enumerate(CANONICAL_PHASES):
        title, default_sum = guide[ph]
        is_current = ph == cur_ph
        has_ev = False
        evidence = ""
        missing = ""
        items: List[dict] = []

        if s_num == 1:
            base = st.accum_base
            pa, pb, pc, pd_ev, pe = wy.phase_a, wy.phase_b, wy.phase_c, wy.phase_d, wy.phase_e
            if ph == "Phase A":
                has_ev = pa.has_evidence
                items = [
                    _item(
                        "Nhịp giảm trước & Chững đà rơi",
                        pa.prior_decline_ok and pa.deceleration_ok,
                        f"Giảm trước nền {base.prior_decline_pct:.1f}% • {'Tốc độ rơi đã chững lại' if pa.deceleration_ok else 'Chưa giảm tốc rõ'}",
                    ),
                    _item(
                        "Hỗ trợ sơ bộ (PS)",
                        pa.has_ps or pa.has_ps_or_sc,
                        f"Vùng hỗ trợ sơ bộ PS quanh {pa.prelim_support:.2f}",
                    ),
                    _item(
                        "Selling Climax (SC — không bắt buộc)",
                        pa.has_sc or pa.has_ps_or_sc,
                        f"KL {pa.sc_vol_ratio:.2f}x TB20, đóng cửa phục hồi CLV {pa.sc_clv * 100:.0f}%"
                        if pa.has_sc
                        else ("Cụm hấp thụ PS/SC quanh đáy" if pa.has_ps_or_sc else "Không có SC đột biến (hấp thụ êm)"),
                    ),
                    _item(
                        "Automatic Rally (AR) tạo kháng cự",
                        pa.has_ar,
                        f"Hồi +{pa.ar_gain_pct:.1f}% xác lập KC sơ bộ {pa.prelim_resistance:.2f}",
                    ),
                    _item(
                        "Secondary Test (ST) lực bán suy giảm",
                        pa.has_st or pa.st_vol_or_spread_shrinking,
                        "Quay về test đáy với KL / biên độ thu hẹp đạt chuẩn"
                        if (pa.has_st or pa.st_vol_or_spread_shrinking)
                        else "Chưa có nhịp ST cạn cung rõ rệt",
                    ),
                ]
                evidence = f"PS/SC {pa.prelim_support:.2f} → AR {pa.prelim_resistance:.2f} (+{pa.ar_gain_pct:.1f}%) • Tin cậy {pa.confidence:.0f}%"
                if not (pa.has_st or pa.st_vol_or_spread_shrinking):
                    missing = "Thiếu Secondary Test (ST) khối lượng / biên độ suy giảm"
                elif not pa.has_ar:
                    missing = "Nhịp hồi tự động AR chưa đủ biên độ >=4.5%"
            elif ph == "Phase B":
                has_ev = pb.has_evidence
                items = [
                    _item(
                        "Vùng nền 40–120p xác định rõ",
                        pb.sideways_duration_ok,
                        f"{base.window_size} phiên ({base.support_level:.2f}–{base.resistance_level:.2f}), rộng {base.base_width_pct:.1f}%, giữ nền {base.containment_ratio * 100:.0f}%"
                        if base.found
                        else "Chưa đủ số phiên đi ngang chuẩn 40–120p",
                    ),
                    _item(
                        "Biên độ & ATR thu hẹp cuối nền",
                        pb.volatility_shrinking,
                        f"ATR cuối/đầu = {base.volatility_contraction:.2f}x • Biên nến = {base.range_contraction:.2f}x"
                        if base.found
                        else "Đang đo độ co hẹp ATR(14)",
                    ),
                    _item(
                        "Khối lượng bán ở nhịp giảm suy yếu",
                        pb.selling_vol_shrinking,
                        f"KL giảm cuối/đầu = {base.down_vol_contraction:.2f}x • Test hỗ trợ {base.support_tests} lần"
                        if base.found
                        else "Chưa đủ mẫu so sánh KL bán",
                    ),
                    _item(
                        "Phục hồi & xung lực phiên tăng cải thiện",
                        pb.demand_improving or pb.recovery_improving or pb.up_impulse_improving,
                        f"KL Tăng/Giảm cuối nền = {base.up_down_vol_ratio_late:.2f}x • Test KC {base.resistance_tests} lần"
                        if base.found
                        else "Chưa thấy cầu phiên tăng áp đảo",
                    ),
                    _item(
                        "Giữ đáy nền & không bị khóa xu hướng giảm",
                        pb.no_breakdown and pb.not_weak_downtrend_pause,
                        "Không phá đáy KL lớn; tách biệt với đi ngang yếu dưới MA200"
                        if (pb.no_breakdown and pb.not_weak_downtrend_pause)
                        else "Cảnh báo: Vi phạm đáy nền hoặc vẫn dưới MA200 dốc xuống",
                    ),
                ]
                evidence = (
                    f"Nền {base.window_size}p ({base.support_level:.2f}–{base.resistance_level:.2f}, rộng {base.base_width_pct:.1f}%)"
                    if base.found
                    else "Đang kiểm tra cấu trúc nền 40–120p"
                )
                if base.found and not pb.volatility_shrinking:
                    missing = "ATR cuối nền chưa thu hẹp (<1.02x đầu nền)"
                elif not pb.sideways_duration_ok:
                    missing = "Cần tích lũy đủ >=40 phiên giữ trong biên hộp"
            elif ph == "Phase C":
                has_ev = pc.has_evidence
                items = [
                    _item(
                        "Spring / Shakeout rũ bỏ xuyên hỗ trợ",
                        pc.spring_detected,
                        f"Ngày {pc.spring_date}: xuyên {pc.spring_penetration_pct:.1f}% ({pc.spring_penetration_atr:.2f} ATR), KL {pc.spring_vol_ratio:.2f}x, vá nền sau {pc.spring_reclaim_bars}p"
                        if pc.spring_detected
                        else "Không có Spring (không bắt buộc nếu test HL cạn cung)",
                    ),
                    _item(
                        "Kiểm tra lại sau Spring / Test hỗ trợ",
                        pc.post_spring_test_ok if pc.spring_detected else (pc.higher_low_detected and pc.supply_dryup_days >= 1),
                        "Test lại sau Spring với KL thấp & giữ trên hỗ trợ"
                        if pc.post_spring_test_ok
                        else ("Test hỗ trợ thành công không cần Spring" if (pc.higher_low_detected and pc.supply_dryup_days >= 1) else "Chưa hoàn tất nhịp test lại đáy"),
                    ),
                    _item(
                        "Cấu trúc đáy sau cao hơn đáy trước (HL)",
                        pc.higher_low_detected,
                        f"Đáy gần nhất {wy.last_higher_low:.2f} vs hỗ trợ nền {base.support_level:.2f}",
                    ),
                    _item(
                        "Cạn cung & Hấp thụ (KL có nhưng không rơi sâu)",
                        pc.supply_dryup_days >= 1 or pc.effort_no_drop_days >= 2,
                        f"{pc.supply_dryup_days} phiên cạn cung • {pc.effort_no_drop_days} phiên hấp thụ không giảm đáng kể",
                    ),
                    _item(
                        "Không bị gãy nền kéo dài (loại Spring giả)",
                        not pc.breakdown_hazard,
                        "Giữ vững cấu trúc nền tích lũy"
                        if not pc.breakdown_hazard
                        else "NGUY CƠ PHÁ VỠ NỀN — nằm dưới hỗ trợ nhiều phiên KL tăng",
                    ),
                ]
                evidence = (
                    f"Spring ngày {pc.spring_date} (-{pc.spring_penetration_pct:.1f}%)"
                    if pc.spring_detected
                    else ("Đáy cao hơn + Cạn cung hấp thụ" if pc.higher_low_detected else "Chưa ghi nhận Spring / HL cạn cung")
                )
                if not has_ev:
                    missing = "Cần Spring rút chân nhanh hoặc nhịp test hỗ trợ tạo đáy cao hơn (HL)"
            elif ph == "Phase D":
                has_ev = pd_ev.has_evidence
                items = [
                    _item(
                        "Đáy nâng dần & Tiến lên nửa trên nền",
                        pd_ev.higher_lows_structure and pd_ev.in_upper_base,
                        f"Vị trí trong nền {base.base_position * 100:.0f}% • Cách KC {base.dist_to_resistance_pct:+.1f}%",
                    ),
                    _item(
                        "Sign of Strength (SOS) nến tăng đóng cao",
                        pd_ev.sos_detected,
                        f"SOS ngày {pd_ev.sos_date} (cầu chủ động, KL cải thiện)"
                        if pd_ev.sos_detected
                        else "Chưa có phiên / cụm phiên SOS bùng nổ gần đây",
                    ),
                    _item(
                        "Chỉnh nông sau SOS & Last Point of Support (LPS)",
                        pd_ev.lps_detected or pd_ev.shallow_pullback_after_sos,
                        f"LPS giữ trên {pd_ev.lps_low:.2f} với khối lượng bán thấp"
                        if pd_ev.lps_detected
                        else ("Nhịp chỉnh sau SOS nông & KL giảm" if pd_ev.shallow_pullback_after_sos else "Chưa tạo điểm tựa LPS rõ"),
                    ),
                    _item(
                        "Vượt MA ngắn hạn hướng lên & RS cải thiện",
                        pd_ev.ma_bullish_alignment and pd_ev.rs_improving,
                        f"Giá/MA20: {'Trên MA hướng lên' if pd_ev.ma_bullish_alignment else 'Chưa vượt MA'} • RS vs VNI: {'Cải thiện' if pd_ev.rs_improving else 'Yếu'}",
                    ),
                    _item(
                        "Kiểm tra KC không bị bán dội ngược sâu",
                        pd_ev.no_deep_rejection_at_res or pd_ev.resistance_absorption,
                        f"Test KC {base.resistance_tests} lần • {'Giữ áp sát KC, không dội về đáy' if pd_ev.no_deep_rejection_at_res else 'Chưa hấp thụ sát KC'}",
                    ),
                ]
                evidence = (
                    ("SOS " + pd_ev.sos_date if pd_ev.sos_detected else "MA & Cầu dốc lên")
                    + (f" • LPS {pd_ev.lps_low:.2f}" if pd_ev.lps_detected else "")
                ) if has_ev else "Chưa hội tụ đủ SOS/LPS ở nửa trên nền"
                if not pd_ev.sos_detected:
                    missing = "Chờ phiên SOS tăng mạnh đóng gần đỉnh kèm KL >= 1.25x TB20"
                elif base.dist_to_resistance_pct > 2.0:
                    missing = f"Còn cách KC {base.dist_to_resistance_pct:.1f}% — theo dõi LPS / điểm nổ"
            elif ph == "Phase E":
                has_ev = pe.status in ("E_EARLY_BREAKOUT", "E_CONFIRMED_EXTENDED", "E_FAILED_BREAKOUT")
                items = [
                    _item(
                        "Giá đóng cửa vượt kháng cự nền",
                        pe.status in ("E_EARLY_BREAKOUT", "E_CONFIRMED_EXTENDED"),
                        f"So với KC ({base.resistance_level:.2f}): {pe.dist_above_resistance_pct:+.1f}%",
                    ),
                    _item(
                        "Khối lượng xác nhận mức tăng breakout",
                        pe.status != "NONE" and pe.breakout_vol_ratio >= 1.25,
                        f"KL phiên bứt phá tối đa {pe.breakout_vol_ratio:.2f}x TB20"
                        if pe.status != "NONE"
                        else "Chưa phát sinh phiên vượt kháng cự",
                    ),
                    _item(
                        "Duy trì trên KC & Retest không xuyên lại nền",
                        pe.holding_above_pivot and pe.retest_held,
                        "Giữ vững phía trên kháng cự cũ" if (pe.holding_above_pivot and pe.retest_held) else "Chưa vượt hoặc chưa giữ trên KC",
                    ),
                    _item(
                        "Phân biệt 4 trạng thái Breakout",
                        pe.substate_4 in ("E1_EARLY_BREAKOUT", "E2_CONFIRMED_BREAKOUT"),
                        pe.substate_label_vi,
                    ),
                ]
                evidence = pe.substate_label_vi if has_ev else "Giá còn nằm trong vùng nền tích lũy"
                if pe.status == "E_FAILED_BREAKOUT":
                    missing = "Breakout thất bại — đã quay ngược vào trong nền"
                elif pe.substate_4 == "E3_EXTENDED":
                    missing = "Đã tăng xa >8% khỏi nền — R:R mua nền không còn hấp dẫn"
                elif not has_ev:
                    missing = f"Cần đóng cửa > {base.resistance_level * 1.015:.2f} với KL >= 1.4x TB20"

        elif s_num == 2:
            rebox = st.reaccum_box
            if ph == "Phase A":
                has_ev = idx_ph <= cur_idx or mk.markup_state == "NHIP_1_BUEC"
                items = [
                    _item(
                        "Vượt KC nền cũ & quay lại kiểm tra (BUEC)",
                        mk.markup_state == "NHIP_1_BUEC" or mk.buec_holding_above_base or idx_ph < cur_idx,
                        f"Hỗ trợ mép nền / động {mk.support_level:.2f} • Không xuyên sâu lại nền cũ",
                    ),
                    _item(
                        "Biên độ nến thu hẹp khi test lại",
                        mk.buec_spread_shrinking,
                        "Biên độ nến (Spread/ATR) co hẹp lành mạnh" if mk.buec_spread_shrinking else "Biên độ nến còn dao động rộng",
                    ),
                    _item(
                        "Khối lượng kiểm tra thấp hơn TB 20 phiên",
                        mk.buec_vol_below_ma20,
                        "KL nhịp lùi < 1.0x TB20 (áp lực chốt lời yếu)" if mk.buec_vol_below_ma20 else "KL nhịp lùi chưa xuống dưới TB20",
                    ),
                    _item(
                        "Rủi ro dừng lỗ trong ngưỡng an toàn (<=10%)",
                        mk.stop_dist_pct <= 10.0,
                        f"Vô hiệu hóa {mk.invalidation_price:.2f} (cách giá hiện tại -{mk.stop_dist_pct:.1f}%)",
                    ),
                ]
                evidence = f"Hỗ trợ BUEC {mk.support_level:.2f} • Rủi ro SL -{mk.stop_dist_pct:.1f}%"
                if is_current and not mk.buec_vol_below_ma20:
                    missing = "Chờ khối lượng test mép nền giảm xuống dưới TB 20 phiên"
            elif ph == "Phase B":
                has_ev = rebox.found or idx_ph <= cur_idx
                items = [
                    _item(
                        "Nhịp đẩy trước hộp 15–35%+ (Mini Phase A–E)",
                        rebox.found and rebox.prior_advance_pct >= 12.0,
                        f"Nhịp tăng trước +{rebox.prior_advance_pct:.1f}% • Hộp {rebox.window_size} phiên (thử 15/25/40/60p)"
                        if rebox.found
                        else "Đang đẩy theo kênh MA, chưa đóng hộp ngang 15–60p",
                    ),
                    _item(
                        "Độ rộng nền Tái tích lũy hẹp (<= 12–15%)",
                        rebox.found and rebox.width_pct <= 15.0,
                        f"Biên {rebox.support_level:.2f}–{rebox.resistance_level:.2f} (rộng {rebox.width_pct:.1f}%, giữ hộp {rebox.containment_ratio * 100:.0f}%)"
                        if rebox.found
                        else "Chưa hình thành hộp hẹp <=15%",
                    ),
                    _item(
                        "ATR(14) thu hẹp dần về cuối hộp",
                        rebox.found and rebox.atr_contraction <= 1.02,
                        f"Tỷ lệ co hẹp ATR cuối/đầu = {rebox.atr_contraction:.2f}x"
                        if rebox.found
                        else "Đang theo dõi quá trình siết biên ATR",
                    ),
                    _item(
                        "Không xuất hiện >= 3 phiên phân phối",
                        mk.dist_days_20 < 3,
                        f"Ghi nhận {mk.dist_days_20} phiên phân phối trong 20 phiên gần nhất",
                    ),
                ]
                evidence = (
                    f"Hộp Tái tích lũy {rebox.window_size}p ({rebox.support_level:.2f}–{rebox.resistance_level:.2f}, rộng {rebox.width_pct:.1f}%)"
                    if rebox.found
                    else default_sum
                )
                if rebox.found and rebox.atr_contraction > 1.02:
                    missing = "Cần biên độ ATR cuối hộp siết chặt hơn nữa"
            elif ph == "Phase C":
                has_ev = is_current or idx_ph < cur_idx or (rebox.found and rebox.has_mini_spring)
                items = [
                    _item(
                        "Độ sâu nhịp chỉnh nông (ưu tiên <= 8–12%)",
                        mk.pullback_depth_pct <= 12.0,
                        f"Độ sâu nhịp điều chỉnh gần nhất: {mk.pullback_depth_pct:.1f}%",
                    ),
                    _item(
                        "KL điều chỉnh thấp hơn >=25% so với nhịp đẩy",
                        mk.pullback_vol_contraction <= 0.75,
                        f"KL chỉnh / KL nhịp đẩy = {mk.pullback_vol_contraction:.2f}x (chuẩn <= 0.75x)",
                    ),
                    _item(
                        "Mini-Spring hoặc test hỗ trợ động MA20/MA50",
                        (rebox.found and rebox.has_mini_spring) or (-1.5 <= mk.ext_ma20_pct <= 5.5),
                        "Xuất hiện Mini-Spring rũ bỏ ngắn trong hộp"
                        if (rebox.found and rebox.has_mini_spring)
                        else f"Độ mở rộng so với MA20: {mk.ext_ma20_pct:+.1f}%",
                    ),
                    _item(
                        "Đạt chuẩn nhóm ưu tiên CONTINUATION",
                        mk.is_continuation,
                        "ĐẠT nhóm CONTINUATION / PULLBACK ENTRY" if mk.is_continuation else "Chưa hội tụ trọn vẹn bộ lọc Continuation",
                    ),
                ]
                evidence = f"Chỉnh sâu {mk.pullback_depth_pct:.1f}% • KL chỉnh/đẩy {mk.pullback_vol_contraction:.2f}x • MA20 {mk.ext_ma20_pct:+.1f}%"
                if mk.pullback_vol_contraction > 0.75:
                    missing = "Cần khối lượng điều chỉnh cạn thêm (<= 75% nhịp đẩy trước)"
            elif ph == "Phase D":
                has_ev = idx_ph <= cur_idx
                items = [
                    _item(
                        "Cấu trúc Đỉnh/Đáy cao dần (HH / HL)",
                        mk.hh_hl_count >= 1,
                        f"{mk.hh_hl_count} cặp HH/HL hợp lệ trong 90 phiên",
                    ),
                    _item(
                        "MA20, MA50, MA100 sắp xếp hướng lên đồng thuận",
                        mk.ma_aligned_rising,
                        "MA20 > MA50 > MA100 cùng dốc lên" if mk.ma_aligned_rising else "Các đường MA chưa đồng thuận tuyệt đối",
                    ),
                    _item(
                        "KL mở rộng phiên tăng & co hẹp tự nhiên khi chỉnh",
                        mk.up_down_vol_ratio_20 >= 1.05,
                        f"Tỷ lệ KL TB phiên tăng / phiên giảm (20p) = {mk.up_down_vol_ratio_20:.2f}x",
                    ),
                    _item(
                        "SOS tiếp diễn & Sức mạnh RS nhóm dẫn dắt",
                        max(mk.rs_rank_20d, mk.rs_rank_60d) >= 60.0,
                        f"RS Rank 20p: {mk.rs_rank_20d:.0f}% | 60p: {mk.rs_rank_60d:.0f}%"
                        + (" • Có SOS hộp tái tích lũy" if mk.reaccum_sos_detected else ""),
                    ),
                    _item(
                        "Quản trị nâng chặn lãi (Trailing Stop)",
                        mk.active,
                        f"{mk.trailing_method}: {mk.trailing_stop:.2f} (MA20 {mk.trailing_ma20:.2f} | MA50 {mk.trailing_ma50:.2f})",
                    ),
                ]
                evidence = f"{mk.hh_hl_count} cặp HH/HL • Cách KC {mk.dist_to_resistance_pct:+.1f}% • Trailing {mk.trailing_stop:.2f}"
                if cur_idx < 3 and mk.dist_to_resistance_pct > 1.5:
                    missing = f"Còn cách kháng cự tiếp diễn {mk.dist_to_resistance_pct:.1f}% — chờ SOS vượt đỉnh hộp"
            elif ph == "Phase E":
                has_ev = is_current or mk.climax_risk >= 55.0
                items = [
                    _item(
                        "Chạy dốc xa MA20 (>15%) hoặc MA50 (>30%)",
                        mk.ext_ma20_pct >= 15.0 or mk.ext_ma50_pct >= 30.0,
                        f"Cách MA20 {mk.ext_ma20_pct:+.1f}% • Cách MA50 {mk.ext_ma50_pct:+.1f}%",
                    ),
                    _item(
                        "Nhiều phiên tăng trần / biên rộng hưng phấn",
                        mk.ceil_days_20 >= 2,
                        f"{mk.ceil_days_20} phiên tăng trần trong 20 phiên gần nhất",
                    ),
                    _item(
                        "Khối lượng cực đại nhưng giá đóng cửa suy yếu",
                        mk.clv_weakening_at_high,
                        "Phát hiện nến KL >=1.8x đóng lùi sâu (CLV < 45%)" if mk.clv_weakening_at_high else "Chưa xuất hiện nến xả cao trào CLV thấp",
                    ),
                    _item(
                        "Điểm rủi ro chạy nước rút (Climax Risk)",
                        mk.climax_risk >= 55.0,
                        f"Climax Risk {mk.climax_risk:.0f}/100 ({'Cảnh báo chuyển giao GĐ 3 Phân phối — Không mua mới' if mk.climax_risk >= 55 else 'Chưa quá nóng'})",
                    ),
                ]
                evidence = f"Climax Risk {mk.climax_risk:.0f}/100 • Mở rộng MA20 {mk.ext_ma20_pct:+.1f}% / MA50 {mk.ext_ma50_pct:+.1f}%"
                if is_current:
                    missing = "Vùng cảnh báo chuyển sang GĐ 3 (Phân phối) — ưu tiên chốt lời từng phần"

        elif s_num == 3:
            if ph == "Phase A":
                has_ev = d3.buying_climax or d3.psy_detected or idx_ph <= cur_idx
                items = [
                    _item(
                        "Nhịp tăng đáng kể trước vùng đỉnh (>=20–25%)",
                        d3.prior_rally_pct >= 22.0,
                        f"Mức tăng tích lũy trước vùng đỉnh: +{d3.prior_rally_pct:.1f}%",
                    ),
                    _item(
                        "Preliminary Supply (PSY) lực bán chặn đầu tiên",
                        d3.psy_detected,
                        "Xuất hiện lực cung chặn sớm KL tăng trước đỉnh" if d3.psy_detected else "Chưa tách biệt phiên PSY riêng lẻ",
                    ),
                    _item(
                        "Buying Climax (BC) cao trào mua hưng phấn",
                        d3.buying_climax,
                        "Phát hiện BC biên rộng KL cực đại, đóng lùi sâu / đảo chiều kế tiếp"
                        if d3.buying_climax
                        else "Đỉnh phân phối tù, không có phiên BC đơn lẻ",
                    ),
                    _item(
                        "Automatic Reaction (AR) tạo hỗ trợ đáy hộp",
                        d3.ar_detected,
                        f"Nhịp bán AR -{d3.ar_drop_pct:.1f}% xác lập đáy hộp {d3.support_level:.2f}",
                    ),
                    _item(
                        "Secondary Test (ST) hồi đỉnh BC xung lực yếu",
                        d3.st_detected,
                        "Giá hồi test vùng đỉnh BC với KL / động lượng suy giảm" if d3.st_detected else "Chưa hoàn tất nhịp ST vùng đỉnh",
                    ),
                ]
                evidence = f"Hộp đỉnh {d3.box_window}p ({d3.support_level:.2f}–{d3.resistance_level:.2f}) sau nhịp tăng +{d3.prior_rally_pct:.0f}%"
            elif ph == "Phase B":
                has_ev = d3.churning or idx_ph <= cur_idx
                items = [
                    _item(
                        "Khung dao động đỉnh lỏng lẻo / ATR mở rộng",
                        d3.atr_expanding,
                        f"Cửa sổ {d3.box_window}p (thử 30/50/80/100p) • Biên rộng {d3.box_width_pct:.1f}%",
                    ),
                    _item(
                        "Phiên Churning (KL lớn, giá đứng yên / đóng thấp)",
                        d3.churning_count >= 2 or d3.upper_wick_count >= 2,
                        f"{d3.churning_count} phiên churning • {d3.upper_wick_count} phiên râu trên dài • {d3.dist_days_20}p phân phối/20p",
                    ),
                    _item(
                        "KL trung bình phiên giảm > phiên tăng",
                        d3.down_up_vol_ratio > 1.0,
                        f"Tỷ lệ KL Giảm / Tăng = {d3.down_up_vol_ratio:.2f}x",
                    ),
                    _item(
                        "Kiểm tra chéo Phân phối vs. Tái tích lũy",
                        d3.reaccum_overlap_pct < 65.0,
                        f"Xác suất nhầm Tái tích lũy: {d3.reaccum_overlap_pct:.0f}% ({'Phân phối rõ' if d3.reaccum_overlap_pct < 65 else 'Cảnh giác nhầm Tái tích lũy'})",
                    ),
                ]
                evidence = f"Churning {d3.churning_count}p • KL giảm/tăng {d3.down_up_vol_ratio:.2f}x • Overlap Tái TL {d3.reaccum_overlap_pct:.0f}%"
            elif ph == "Phase C":
                has_ev = d3.utad_detected or d3.lh_weak_test_detected or is_current
                items = [
                    _item(
                        "Upthrust / UTAD vượt giả đỉnh hộp kích FOMO",
                        d3.utad_detected,
                        f"Vượt giả +{d3.utad_excess_pct:.1f}% trên đỉnh hộp {d3.resistance_level:.2f} rồi đóng ngược vào nền"
                        if d3.utad_detected
                        else "Không có cú nhử vượt đỉnh UTAD",
                    ),
                    _item(
                        "4 chỉ tiêu UTAD (số phiên lùi, KL, test sau)",
                        d3.utad_detected and 1 <= d3.utad_pullback_bars <= 3,
                        f"Kéo ngược trong {d3.utad_pullback_bars}p • KL {d3.utad_vol_ratio:.2f}x TB20 • Phiên test sau {'suy yếu' if d3.utad_next_test_weak else 'đang theo dõi'}"
                        if d3.utad_detected
                        else "Chỉ áp dụng khi phát sinh UT / UTAD",
                    ),
                    _item(
                        "Nếu không UTAD: Hồi test KC yếu tạo đỉnh thấp hơn",
                        d3.lh_weak_test_detected,
                        "Hồi kiểm tra kháng cự tạo LH kèm khối lượng suy kiệt"
                        if d3.lh_weak_test_detected
                        else "Chưa ghi nhận mẫu hình test LH cạn cầu thay thế",
                    ),
                    _item(
                        "Suy kiệt lực cầu ở các nhịp hồi vùng cao",
                        d3.weak_rally_vol,
                        "Khối lượng các nhịp hồi lên kháng cự suy giảm rõ" if d3.weak_rally_vol else "Cầu vùng cao vẫn còn đối ứng",
                    ),
                ]
                evidence = (
                    f"Bẫy UTAD vượt +{d3.utad_excess_pct:.1f}%, lùi trong {d3.utad_pullback_bars}p (KL {d3.utad_vol_ratio:.2f}x)"
                    if d3.utad_detected
                    else ("Test KC yếu tạo đỉnh thấp hơn (LH) cạn cầu" if d3.lh_weak_test_detected else default_sum)
                )
            elif ph == "Phase D":
                has_ev = d3.sow_detected or d3.lpsy_detected or idx_ph <= cur_idx
                items = [
                    _item(
                        "Cấu trúc đỉnh thấp dần (LH) & Ép sát đáy hộp",
                        d3.lh_count >= 1 and d3.dist_to_support_pct <= 5.5,
                        f"{d3.lh_count} nhịp đỉnh thấp dần • Cách đáy hộp {d3.dist_to_support_pct:+.1f}%",
                    ),
                    _item(
                        "Sign of Weakness (SOW) giảm mạnh biên rộng KL vọt",
                        d3.sow_detected,
                        "Phát hiện SOW đóng gần đáy phiên, KL >= 1.5x TB20" if d3.sow_detected else "Chưa xuất hiện nến SOW gãy mạnh",
                    ),
                    _item(
                        "Last Point of Supply (LPSY) hồi yếu dưới MA20/50",
                        d3.lpsy_detected,
                        "Nhịp hồi kỹ thuật KL thấp, biên hẹp bị chặn dưới MA20/giữa hộp"
                        if d3.lpsy_detected
                        else "Chưa hình thành nhịp hồi yếu LPSY sau SOW",
                    ),
                    _item(
                        "RS gãy xu hướng & Cảnh báo PRE-BREAKDOWN",
                        d3.is_pre_breakdown,
                        f"{d3.rs_status} • {'THUỘC NHÓM CẢNH BÁO PRE-BREAKDOWN' if d3.is_pre_breakdown else 'Theo dõi sát phản ứng đáy hộp'}",
                    ),
                ]
                evidence = f"Cách đáy hộp {d3.dist_to_support_pct:.1f}% • SOW={'Có' if d3.sow_detected else 'Chưa'} • LPSY={'Có' if d3.lpsy_detected else 'Chưa'}"
                if cur_idx < 4:
                    missing = f"Kích hoạt Breakdown nếu đóng cửa < {d3.breakdown_trigger:.2f}"
            elif ph == "Phase E":
                has_ev = is_current or d3.dist_phase == "Phase E (Dist)"
                items = [
                    _item(
                        "Đóng cửa xuyên thủng hỗ trợ đáy hộp",
                        d3.dist_phase == "Phase E (Dist)",
                        f"Ngưỡng gãy {d3.breakdown_trigger:.2f} (đáy hộp AR {d3.support_level:.2f})",
                    ),
                    _item(
                        "Hồi kiểm tra lại đáy hộp cũ (kháng cự) thất bại",
                        d3.failed_retest_floor,
                        "Nhịp hồi test đáy cũ bị bán dội xuống xác nhận gãy"
                        if d3.failed_retest_floor
                        else "Chưa có nhịp pullback test lại đáy hộp cũ",
                    ),
                    _item(
                        "Phân biệt 4 trạng thái Breakdown",
                        d3.phase_e_substate in ("E1_EARLY_BREAKDOWN", "E2_CONFIRMED_BREAKDOWN", "E3_OVERSOLD_DROP"),
                        d3.phase_e_substate_vi,
                    ),
                    _item(
                        "Vùng hỗ trợ kế tiếp & Mức hủy kịch bản",
                        d3.dist_phase == "Phase E (Dist)",
                        f"Hỗ trợ kế {d3.next_support_if_broken:.2f} ({d3.est_downside_pct:+.1f}%) • Hủy PP nếu > {d3.invalidation_price:.2f}",
                    ),
                ]
                evidence = f"{d3.phase_e_substate_vi} • Mục tiêu giảm {d3.next_support_if_broken:.2f} ({d3.est_downside_pct:+.1f}%)"
                if not is_current:
                    missing = f"Hủy kịch bản phân phối nếu vượt dứt khoát > {d3.invalidation_price:.2f}"

        else:
            rdbox = st.redist_box
            if ph == "Phase A":
                has_ev = md.broke_floor_or_ma_high_vol or md.heavy_down_days_30 >= 1 or idx_ph <= cur_idx
                items = [
                    _item(
                        "Xuyên thủng nền Phân phối hoặc MA50/MA200 KL lớn",
                        md.broke_floor_or_ma_high_vol,
                        "Phá vỡ hỗ trợ lớn / MA50-MA200 kèm áp lực bán mạnh"
                        if md.broke_floor_or_ma_high_vol
                        else "Đã đi qua nhịp gãy khởi đầu",
                    ),
                    _item(
                        "Phiên giảm biên rộng (>4%) hoặc giảm sàn ±7%",
                        md.heavy_down_days_30 >= 1 or md.floor_days_20 >= 1,
                        f"{md.heavy_down_days_30} phiên giảm >4% (30p) • {md.floor_days_20} phiên chạm sàn (20p)",
                    ),
                    _item(
                        "Loại trừ nhịp chỉnh kỹ thuật trong Uptrend dài hạn",
                        md.active,
                        "Xác nhận xu hướng giảm chủ đạo (không còn giữ MA100/200 dốc lên)"
                        if md.active
                        else "Giá vẫn trên MA100/MA200 hướng lên",
                    ),
                    _item(
                        "Phân nhóm phòng thủ BLACKLIST",
                        md.group_type == "BLACKLIST_AVOID",
                        "BLACKLIST — Cấm bắt dao rơi sớm" if md.group_type == "BLACKLIST_AVOID" else md.action_note,
                    ),
                ]
                evidence = f"{md.heavy_down_days_30} phiên bán >4% (30p) • {md.floor_days_20} phiên sàn (20p)"
            elif ph == "Phase B":
                has_ev = rdbox.found or idx_ph <= cur_idx
                items = [
                    _item(
                        "Chững lại đi ngang 10–35p sau nhịp rơi 15–30%",
                        rdbox.found,
                        f"Hộp {rdbox.window_size}p ({rdbox.support_level:.2f}–{rdbox.resistance_level:.2f}) sau nhịp rơi {rdbox.prior_drop_pct:.1f}%"
                        if rdbox.found
                        else "Giá trượt giảm trực tiếp, không tạo hộp nghỉ 10–35p",
                    ),
                    _item(
                        "Nhịp hồi không vượt được MA20 / MA50",
                        (rdbox.found and rdbox.capped_below_ma20_or_ma50) or md.rejection_count_ma >= 1,
                        f"Kháng cự bẫy hồi {md.bounce_trap_resistance:.2f} ({md.rejection_count_ma} lần bị từ chối tại MA)",
                    ),
                    _item(
                        "KL ở các phiên xanh thấp hơn rõ rệt TB20",
                        md.redist_green_vol_weak,
                        f"Tỷ lệ KL phiên hồi / phiên giảm = {md.up_down_vol_ratio:.2f}x",
                    ),
                    _item(
                        "Không tạo được cấu trúc đáy cao dần bền vững",
                        md.redist_no_hl_chain,
                        "Thiếu chuỗi đáy cao dần (HL) — dễ nhầm là tạo đáy" if md.redist_no_hl_chain else "Đang quan sát phản ứng đáy ngắn hạn",
                    ),
                ]
                evidence = (
                    f"Hộp Tái phân phối {rdbox.window_size}p ({rdbox.support_level:.2f}–{rdbox.resistance_level:.2f})"
                    if rdbox.found
                    else default_sum
                )
            elif ph == "Phase C":
                has_ev = is_current or (rdbox.found and rdbox.mini_utad_detected)
                items = [
                    _item(
                        "Mini-UTAD chớm vượt MA20/50 rồi bị bán ngược",
                        (rdbox.found and rdbox.mini_utad_detected) or md.rejection_count_ma >= 2,
                        "Phát hiện bẫy hồi kỹ thuật (Dead Cat Bounce / Mini-UTAD)"
                        if ((rdbox.found and rdbox.mini_utad_detected) or md.rejection_count_ma >= 2)
                        else "Chưa xuất hiện phiên nhử vượt MA",
                    ),
                    _item(
                        "SOW mới đe dọa xuyên thủng đáy gần nhất",
                        md.redist_new_sow or md.dist_to_low_pct <= 3.5,
                        f"Đáy hỗ trợ sắp bị đe dọa: {md.threatened_low:.2f} (cách đáy +{md.dist_to_low_pct:.1f}%)",
                    ),
                    _item(
                        "Điều kiện bắt buộc để hủy kịch bản đè giá",
                        False,
                        f"Chỉ hủy xu hướng giảm nếu vượt vững > {md.invalidation_price:.2f} kèm cầu xác nhận",
                    ),
                ]
                evidence = f"Kháng cự bẫy hồi {md.bounce_trap_resistance:.2f} • KL hồi/giảm {md.up_down_vol_ratio:.2f}x"
            elif ph == "Phase D":
                has_ev = idx_ph <= cur_idx
                items = [
                    _item(
                        "Cấu trúc đỉnh thấp hơn & đáy thấp hơn (LH / LL)",
                        md.lh_ll_count >= 1,
                        f"{md.lh_ll_count} cặp LH/LL phá đáy mới trong 100 phiên",
                    ),
                    _item(
                        "Giá < MA20 < MA50 < MA100 đều dốc xuống",
                        md.ma_bear_aligned_falling,
                        f"Dốc MA20 {md.ma20_slope_5d:+.1f}% • MA50 {md.ma50_slope_10d:+.1f}% • MA100 {md.ma100_slope_10d:+.1f}%",
                    ),
                    _item(
                        "Phiên giảm giữ KL duy trì, phiên hồi yếu ớt",
                        md.up_down_vol_ratio < 0.95,
                        f"Tỷ lệ KL Tăng / Giảm 30p = {md.up_down_vol_ratio:.2f}x",
                    ),
                    _item(
                        "Độ yếu tương đối (20% RS yếu nhất sàn HOSE)",
                        md.rs_bottom_20pct,
                        f"RS Rank 20p: {md.rs_rank_20d:.0f}% ({'Nhóm 20% yếu nhất sàn' if md.rs_bottom_20pct else 'Yếu hơn trung bình thị trường'})",
                    ),
                ]
                evidence = f"Dốc MA20 {md.ma20_slope_5d:+.1f}% / MA50 {md.ma50_slope_10d:+.1f}% • Đáy đe dọa {md.threatened_low:.2f}"
            elif ph == "Phase E":
                has_ev = is_current or md.exhaustion_score >= 70.0
                items = [
                    _item(
                        "Rơi sâu xa MA20 (>15%) & RSI(14) quá bán (<30)",
                        md.ext_ma20_pct <= -15.0 or md.rsi14 <= 30.0,
                        f"Độ lệch MA20: {md.ext_ma20_pct:+.1f}% • RSI(14) = {md.rsi14:.1f}",
                    ),
                    _item(
                        "Kịch bản 1: Bán tháo cao trào rút chân (SC sơ bộ)",
                        md.capitulation_sc_prelim,
                        "KL đột biến >=2.2x TB20 nhưng rút chân đóng phần trên phiên"
                        if md.capitulation_sc_prelim
                        else "Chưa có phiên Selling Climax rút chân KL cực đại",
                    ),
                    _item(
                        "Kịch bản 2: Biên giảm thu hẹp, cạn cung & phân kỳ RSI",
                        md.selling_dryup_divergence,
                        "Biên độ giảm co hẹp / Phân kỳ dương RSI vùng đáy"
                        if md.selling_dryup_divergence
                        else "Chưa có phân kỳ dương hoặc thu hẹp biên giảm rõ",
                    ),
                    _item(
                        "Exhaustion Score >= 70 (Chuyển Watchlist GĐ 1)",
                        md.exhaustion_score >= 70.0,
                        f"Điểm Kiệt sức bán: {md.exhaustion_score:.1f}/100 ({'ĐỦ CHUẨN Watchlist Phase A GĐ1 — CẤM MUA SỚM' if md.exhaustion_score >= 70 else 'Chưa đủ 70đ chuyển giao'})",
                    ),
                ]
                evidence = f"Exhaustion Score {md.exhaustion_score:.0f}/100 ({'Watchlist chuyển giao GĐ1' if md.exhaustion_score >= 70 else 'Chưa đủ kiệt sức'})"
                if md.missing_phase_a_signals:
                    missing = md.missing_phase_a_signals[0]
                elif md.exhaustion_score < 70.0:
                    missing = "Tuyệt đối không bắt đáy ở Nhịp 4 — chờ AR + ST xác nhận Phase A GĐ 1"

        passed_cnt = sum(1 for it in items if it["ok"])
        total_cnt = len(items)
        if is_current:
            status_badge = "PHA HIỆN TẠI"
        elif has_ev and passed_cnt >= max(2, (total_cnt + 1) // 2):
            status_badge = "ĐÃ XÁC NHẬN"
        elif passed_cnt >= 1:
            status_badge = "CÓ DẤU HIỆU"
        else:
            status_badge = "CHƯA XẢY RA"

        cards.append(
            {
                "phase": ph,
                "title": title,
                "summary": default_sum,
                "has_evidence": bool(has_ev),
                "is_current": is_current,
                "status_badge": status_badge,
                "passed_count": passed_cnt,
                "total_checks": total_cnt,
                "items": items,
                "evidence": evidence or default_sum,
                "missing": missing,
            }
        )
    return cards


def _fast_causal_stage_bar(feat: StockFeatureSeries, k: int) -> str:
    """Fast causal bar-level proxy checking close + volume for 2-3 bar hysteresis verification at [idx-2, idx-1]."""
    c = float(feat.close[k])
    ma20 = float(feat.ma20[k]) if not np.isnan(feat.ma20[k]) else c
    ma50 = float(feat.ma50[k]) if not np.isnan(feat.ma50[k]) else c
    ma100 = float(feat.ma100[k]) if not np.isnan(feat.ma100[k]) else ma50
    ma200 = float(feat.ma200[k]) if not np.isnan(feat.ma200[k]) else ma100
    s50 = float(feat.ma50_slope_10d[k]) if len(feat.ma50_slope_10d) > k else 0.0
    d20 = int(feat.dist_days_20[k]) if len(feat.dist_days_20) > k else 0
    vr5 = float(np.mean(feat.vol_ratio20[max(0, k - 4) : k + 1])) if len(feat.vol_ratio20) > k else 1.0

    if k >= 60:
        peak80 = float(np.max(feat.high[max(0, k - 79) : k + 1]))
        low140 = float(np.min(feat.low[max(0, k - 140) : max(1, k - 25)]))
        rally = (peak80 / max(low140, 1e-9) - 1.0) * 100.0
        if rally >= 20.0 and c >= peak80 * 0.78 and (d20 >= 3 or (c < ma20 and c >= ma50 * 0.90 and vr5 >= 0.85)):
            return CYCLE_STAGE_3

    if c < ma50 * 0.975 and s50 < -0.15 and c < ma100:
        return CYCLE_STAGE_4
    if ma50 > ma200 * 1.005 and c >= ma50 * 0.96 and s50 > -0.1:
        return CYCLE_STAGE_2
    return CYCLE_STAGE_1


def classify_cycle_and_phase(
    feat: StockFeatureSeries,
    idx: int,
    structures: Optional[MultiStageStructures] = None,
) -> CycleClassification:
    """Run full 4-Stage structure detection, Cycle Router with 2-3 bar hysteresis, and Phase classification."""
    st = structures if structures is not None else detect_all_structures(feat, idx)
    wy = classify_wyckoff_phase(feat, st.accum_base, idx)
    p3_ev = getattr(wy, "part3_dist", None)

    dist_v4 = analyze_stage3_distribution(feat, idx, st, p3_dist_ev=p3_ev)
    markup = analyze_stage2_markup(feat, idx, st, precomputed_dist_v4=dist_v4)
    markdown = analyze_stage4_markdown(feat, idx, st)

    raw_cycle = _decide_raw_cycle(wy, st.accum_base, markup, dist_v4, markdown)

    # 2-3 bar causal hysteresis check on close + volume (unless >= 2.0x volume breakout/breakdown event today)
    high_vol_override = bool(feat.vol_ratio20[idx] >= 2.0)
    prev1 = _fast_causal_stage_bar(feat, max(0, idx - 1))
    prev2 = _fast_causal_stage_bar(feat, max(0, idx - 2))
    votes = [prev2, prev1, raw_cycle]
    if high_vol_override or votes.count(raw_cycle) >= 2 or prev1 == raw_cycle:
        primary_cycle = raw_cycle
        hyst_ok = True
        note = "Đột biến KL >=2x xác nhận tức thì" if (high_vol_override and votes.count(raw_cycle) < 2) else "Xác nhận trễ >=2/3 phiên (giá & KL)"
    elif raw_cycle == CYCLE_STAGE_3 and dist_v4.active and (dist_v4.is_pre_breakdown or dist_v4.risk_score >= 60.0):
        primary_cycle = CYCLE_STAGE_3
        hyst_ok = True
        note = "Ưu tiên cảnh báo phân phối vùng đỉnh"
    else:
        primary_cycle = prev1
        hyst_ok = False
        note = f"Chờ xác nhận trễ sang {CYCLE_NAMES_VI[raw_cycle]} (giữ {CYCLE_NAMES_VI[prev1]})"

    # Exception flow 1: Distribution canceled by Spring or sustained upside breakout -> Stage 2 Markup / Re-Accum
    dbox = st.dist_box
    c_now = float(feat.close[idx])
    sustained_upside_cancel = bool(
        dbox.found
        and c_now > dbox.resistance_level * 1.02
        and not dist_v4.utad_detected
        and (
            feat.vol_ratio20[idx] >= 1.35
            or (idx >= 1 and float(feat.close[idx - 1]) > dbox.resistance_level * 1.01)
        )
    )
    if primary_cycle == CYCLE_STAGE_3 and markup.active and (
        dist_v4.phase_e_substate == "E4_SPRING_CANCELLED" or sustained_upside_cancel
    ):
        primary_cycle = CYCLE_STAGE_2
        note = (
            "Vượt đỉnh hộp kèm cầu bền vững hủy Phân phối -> chuyển GĐ 2 Đẩy giá"
            if sustained_upside_cancel
            else "Phá đáy giả (Spring) hủy Phân phối -> chuyển GĐ 2 Tái tích lũy"
        )

    # Exception flow 2: Accumulation failed support breakdown -> Stage 4 Markdown
    if primary_cycle == CYCLE_STAGE_1 and wy.phase_c.breakdown_hazard and (
        markdown.active or (st.accum_base.found and c_now < st.accum_base.support_level * 0.965)
    ):
        primary_cycle = CYCLE_STAGE_4
        note = "Thủng đáy nền Tích lũy thất bại -> chuyển GĐ 4 Đè giá"

    c_phase, c_desc, c_score, c_action = _resolve_canonical_cycle_phase(
        primary_cycle, wy, markup, dist_v4, markdown
    )

    return CycleClassification(
        primary_cycle=primary_cycle,
        cycle_stage_num=CYCLE_NUM_MAP[primary_cycle],
        cycle_name_vi=CYCLE_NAMES_VI[primary_cycle],
        raw_cycle=raw_cycle,
        hysteresis_confirmed=hyst_ok,
        transition_note=note,
        structures=st,
        wyckoff=wy,
        markup=markup,
        distribution_v4=dist_v4,
        markdown=markdown,
        cycle_phase=c_phase,
        cycle_phase_desc=c_desc,
        cycle_score=c_score,
        cycle_action=c_action,
    )
