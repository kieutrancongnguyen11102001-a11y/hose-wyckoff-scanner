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


@dataclass
class PhaseBEvidence:
    has_evidence: bool
    sideways_duration_ok: bool
    volatility_shrinking: bool
    selling_vol_shrinking: bool
    demand_improving: bool
    no_breakdown: bool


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


@dataclass
class PhaseEEvidence:
    status: str  # NONE, E_EARLY_BREAKOUT, E_CONFIRMED_EXTENDED, E_FAILED_BREAKOUT
    breakout_date: str
    breakout_vol_ratio: float
    dist_above_resistance_pct: float
    holding_above_pivot: bool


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

    sc_idx_rel: Optional[int] = None
    best_sc_score = -1.0
    for i in range(len(l_slice)):
        if l_slice[i] <= base.support_level * 1.03 and v_ratio[i] >= 1.35 and c_pos[i] >= 0.35:
            score = v_ratio[i] * (0.5 + c_pos[i]) * (0.8 + 0.2 * spr_atr[i])
            if score > best_sc_score:
                best_sc_score = score
                sc_idx_rel = i

    has_ps_or_sc = sc_idx_rel is not None
    low_anchor_rel = sc_idx_rel if sc_idx_rel is not None else int(np.argmin(l_slice))
    prelim_support = float(l_slice[low_anchor_rel]) if len(l_slice) else base.support_level

    ar_slice_h = h_slice[low_anchor_rel : min(len(h_slice), low_anchor_rel + 16)]
    prelim_resistance = float(np.max(ar_slice_h)) if len(ar_slice_h) > 0 else base.resistance_level
    ar_gain_pct = (prelim_resistance / prelim_support - 1.0) * 100.0 if prelim_support > 0 else 0.0
    has_ar = ar_gain_pct >= 4.5

    has_st = False
    sc_vol_r = float(v_ratio[low_anchor_rel]) if len(v_ratio) else 1.0
    for j in range(low_anchor_rel + 4, len(l_slice)):
        if l_slice[j] <= prelim_support * 1.035 and c_slice[j] >= prelim_support * 0.985:
            if v_ratio[j] < max(0.95, sc_vol_r * 0.85):
                has_st = True
                break

    conf = 0.0
    if prior_decline_ok:
        conf += 30.0
    if has_ps_or_sc:
        conf += 25.0
    if has_ar:
        conf += 25.0
    if has_st:
        conf += 20.0

    missing: List[str] = []
    if not prior_decline_ok:
        missing.append("Chưa thấy nhịp giảm trước đó đủ rõ (>=10%)")
    if not has_ps_or_sc:
        missing.append("Không có phiên Selling Climax khối lượng đột biến rõ nét (không bắt buộc)")
    if not has_ar:
        missing.append("Nhịp hồi tự động (AR) tạo biên trên chưa rõ")
    if not has_st:
        missing.append("Chưa có Secondary Test khối lượng suy giảm về vùng đáy")

    has_ev = prior_decline_ok and (has_ar or has_st or has_ps_or_sc)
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

    has_ev = duration_ok and no_bd and (vol_shrink or sell_shrink)
    return PhaseBEvidence(
        has_evidence=has_ev,
        sideways_duration_ok=duration_ok,
        volatility_shrinking=vol_shrink,
        selling_vol_shrinking=sell_shrink,
        demand_improving=demand_imp,
        no_breakdown=no_bd,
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

    has_ev = (not breakdown_hazard) and base.found and (
        spring_detected or (higher_low and supply_dryup_days >= 1)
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
    )


def _evaluate_phase_e(
    feat: StockFeatureSeries,
    base: BaseStructure,
    idx: int,
) -> PhaseEEvidence:
    """Assess Phase E (early breakout, extended post-breakout, or failed breakout)."""
    R = base.resistance_level
    c_now = float(feat.close[idx])
    dist_above = (c_now / R - 1.0) * 100.0 if R > 0 else 0.0

    if not base.found:
        return PhaseEEvidence("NONE", "", 0.0, dist_above, False)

    lookback = max(base.start_idx, idx - 12)
    bo_idx: Optional[int] = None
    for j in range(lookback, idx + 1):
        if feat.close[j] > R * 1.015:
            bo_idx = j
            break

    if bo_idx is None:
        return PhaseEEvidence("NONE", "", 0.0, dist_above, False)

    bo_date = str(feat.dates[bo_idx])
    bo_vr = float(np.max(feat.vol_ratio20[bo_idx : idx + 1]))
    bo_confirmed = any(
        feat.vol_ratio20[k] >= 1.25 and feat.close_pos[k] >= 0.55 and feat.ret[k] > 0
        for k in range(bo_idx, idx + 1)
    )

    if c_now < R * 0.992 and bo_idx < idx:
        return PhaseEEvidence("E_FAILED_BREAKOUT", bo_date, bo_vr, dist_above, False)

    if c_now > R * 1.015:
        if dist_above <= 5.0 and bo_confirmed and (idx - bo_idx) <= 5:
            return PhaseEEvidence("E_EARLY_BREAKOUT", bo_date, bo_vr, dist_above, True)
        if dist_above > 5.0:
            return PhaseEEvidence("E_CONFIRMED_EXTENDED", bo_date, bo_vr, dist_above, True)
        return PhaseEEvidence("E_EARLY_BREAKOUT", bo_date, bo_vr, dist_above, True)

    return PhaseEEvidence("NONE", "", 0.0, dist_above, False)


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


def build_stage_phase_cards(cycle_cls: "CycleClassification") -> List[dict]:
    """Build a uniform 5-card (Phase A..E) diagnostic list tailored to the stock's primary Stage (1..4)."""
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

        if s_num == 1:
            if ph == "Phase A":
                has_ev = wy.phase_a.has_evidence
                evidence = (
                    f"Hỗ trợ {wy.phase_a.prelim_support:.2f}, KC {wy.phase_a.prelim_resistance:.2f}"
                    + (" • SC/PS" if wy.phase_a.has_ps_or_sc else "")
                    + (" • AR" if wy.phase_a.has_ar else "")
                    + (" • ST" if wy.phase_a.has_st else "")
                ) if has_ev else "Chưa rõ cụm dừng giảm PS/SC/AR"
                if not wy.phase_a.has_st:
                    missing = "Thiếu Secondary Test cạn cung"
            elif ph == "Phase B":
                has_ev = wy.phase_b.has_evidence
                base = st.accum_base
                evidence = (
                    f"Nền {base.window_size}p ({base.support_level:.2f}–{base.resistance_level:.2f}, rộng {base.base_width_pct:.1f}%)"
                    if base.found
                    else "Đang kiểm tra cấu trúc nền 40–120p"
                )
                if base.found and not wy.phase_b.volatility_shrinking:
                    missing = "ATR cuối nền chưa thu hẹp rõ"
            elif ph == "Phase C":
                has_ev = wy.phase_c.has_evidence
                evidence = (
                    f"Spring ngày {wy.phase_c.spring_date}"
                    if wy.phase_c.spring_detected
                    else ("Đáy sau cao hơn + Cạn cung" if wy.phase_c.higher_low_detected else "Chưa ghi nhận Spring/HL")
                )
                if not has_ev:
                    missing = "Cần nhịp test hỗ trợ cạn cung hoặc HL"
            elif ph == "Phase D":
                has_ev = wy.phase_d.has_evidence
                evidence = (
                    ("SOS " + wy.phase_d.sos_date if wy.phase_d.sos_detected else "MA & Cầu dốc lên")
                    + (f" • LPS {wy.phase_d.lps_low:.2f}" if wy.phase_d.lps_detected else "")
                ) if has_ev else "Chưa có SOS/LPS áp sát kháng cự"
                if not wy.phase_d.sos_detected:
                    missing = "Chờ phiên SOS khối lượng >= 1.3x TB20"
            elif ph == "Phase E":
                has_ev = wy.phase_e.status in ("E_EARLY_BREAKOUT", "E_CONFIRMED_EXTENDED", "E_FAILED_BREAKOUT")
                evidence = wy.phase_e.status.replace("E_", "") if has_ev else "Giá còn trong nền tích lũy"
                if wy.phase_e.status == "E_FAILED_BREAKOUT":
                    missing = "Breakout thất bại quay lại nền"
        elif s_num == 2:
            rebox = st.reaccum_box
            if ph == "Phase A":
                has_ev = idx_ph <= cur_idx or mk.markup_state == "NHIP_1_BUEC"
                evidence = f"Mép nền hỗ trợ {mk.support_level:.2f} • Hấp thụ áp lực chốt sau breakout" if has_ev else default_sum
            elif ph == "Phase B":
                has_ev = rebox.found or idx_ph <= cur_idx
                evidence = (
                    f"Hộp Tái tích lũy {rebox.window_size}p ({rebox.support_level:.2f}–{rebox.resistance_level:.2f}, rộng {rebox.width_pct:.1f}%)"
                    if rebox.found
                    else default_sum
                )
            elif ph == "Phase C":
                has_ev = is_current or idx_ph < cur_idx
                evidence = f"Cách MA20 {mk.ext_ma20_pct:+.1f}% • Test cầu vùng hỗ trợ động"
            elif ph == "Phase D":
                has_ev = idx_ph <= cur_idx
                evidence = f"{mk.hh_hl_count} cặp HH/HL • Cách KC {mk.dist_to_resistance_pct:+.1f}% • Chặn lãi {mk.trailing_stop:.2f}"
                if cur_idx < 3 and mk.dist_to_resistance_pct > 1.5:
                    missing = f"Còn cách đỉnh hộp {mk.dist_to_resistance_pct:.1f}% để kích hoạt sóng đẩy"
            elif ph == "Phase E":
                has_ev = is_current
                evidence = f"Climax Risk {mk.climax_risk:.0f}/100 • Cách MA20 {mk.ext_ma20_pct:+.1f}% / MA50 {mk.ext_ma50_pct:+.1f}%"
        elif s_num == 3:
            if ph == "Phase A":
                has_ev = d3.buying_climax or idx_ph <= cur_idx
                evidence = f"Hộp đỉnh {d3.box_window}p ({d3.support_level:.2f}–{d3.resistance_level:.2f})"
            elif ph == "Phase B":
                has_ev = d3.churning or idx_ph <= cur_idx
                evidence = f"KL giảm/tăng {d3.down_up_vol_ratio:.2f}x • Giao thoa tái tích lũy {d3.reaccum_overlap_pct:.0f}%"
            elif ph == "Phase C":
                has_ev = d3.utad_detected or is_current
                evidence = "Phát hiện bẫy vượt đỉnh UTAD kéo ngược" if d3.utad_detected else default_sum
            elif ph == "Phase D":
                has_ev = d3.sow_detected or d3.lpsy_detected or idx_ph <= cur_idx
                evidence = f"Cách đáy hộp {d3.dist_to_support_pct:.1f}% • SOW={d3.sow_detected}, LPSY={d3.lpsy_detected}"
                if cur_idx < 3:
                    missing = f"Chờ phản ứng tại đáy hộp {d3.breakdown_trigger:.2f}"
            elif ph == "Phase E":
                has_ev = is_current
                evidence = f"Ngưỡng gãy {d3.breakdown_trigger:.2f} • Rủi ro giảm ước tính {d3.est_downside_pct:.1f}%"
                if not is_current:
                    missing = f"Hủy phân phối nếu đóng vững > {d3.invalidation_price:.2f}"
        else:
            rdbox = st.redist_box
            if ph == "Phase A":
                has_ev = md.heavy_down_days_30 >= 1 or idx_ph <= cur_idx
                evidence = f"{md.heavy_down_days_30} phiên bán mạnh >4% (30p), {md.floor_days_20} phiên sàn (20p)"
            elif ph == "Phase B":
                has_ev = rdbox.found or idx_ph <= cur_idx
                evidence = (
                    f"Hộp Tái phân phối {rdbox.window_size}p ({rdbox.support_level:.2f}–{rdbox.resistance_level:.2f})"
                    if rdbox.found
                    else default_sum
                )
            elif ph == "Phase C":
                has_ev = is_current or (rdbox.found and rdbox.mini_utad_detected)
                evidence = f"Kháng cự bẫy hồi {md.bounce_trap_resistance:.2f} • KL tăng/giảm {md.up_down_vol_ratio:.2f}x"
            elif ph == "Phase D":
                has_ev = idx_ph <= cur_idx
                evidence = f"Dốc MA20 {md.ma20_slope_5d:+.1f}% / MA50 {md.ma50_slope_10d:+.1f}% • Đáy đe dọa {md.threatened_low:.2f}"
            elif ph == "Phase E":
                has_ev = is_current
                evidence = f"Điểm Kiệt sức bán {md.exhaustion_score:.0f}/100 ({'Đủ chuẩn Watchlist GĐ1' if md.exhaustion_score >= 70 else 'Chưa đủ kiệt sức'})"
                if md.missing_phase_a_signals:
                    missing = md.missing_phase_a_signals[0]

        cards.append(
            {
                "phase": ph,
                "title": title,
                "summary": default_sum,
                "has_evidence": bool(has_ev),
                "is_current": is_current,
                "evidence": evidence or default_sum,
                "missing": missing,
            }
        )
    return cards


def _fast_causal_stage_bar(feat: StockFeatureSeries, k: int) -> str:
    """Fast causal bar-level proxy used purely for 2-3 bar hysteresis verification at [idx-2, idx-1]."""
    c = float(feat.close[k])
    ma20 = float(feat.ma20[k]) if not np.isnan(feat.ma20[k]) else c
    ma50 = float(feat.ma50[k]) if not np.isnan(feat.ma50[k]) else c
    ma100 = float(feat.ma100[k]) if not np.isnan(feat.ma100[k]) else ma50
    ma200 = float(feat.ma200[k]) if not np.isnan(feat.ma200[k]) else ma100
    s50 = float(feat.ma50_slope_10d[k]) if len(feat.ma50_slope_10d) > k else 0.0
    d20 = int(feat.dist_days_20[k]) if len(feat.dist_days_20) > k else 0

    if k >= 60:
        peak80 = float(np.max(feat.high[max(0, k - 79) : k + 1]))
        low140 = float(np.min(feat.low[max(0, k - 140) : max(1, k - 25)]))
        rally = (peak80 / max(low140, 1e-9) - 1.0) * 100.0
        if rally >= 20.0 and c >= peak80 * 0.78 and (d20 >= 3 or (c < ma20 and c >= ma50 * 0.90)):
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

    # 2-3 bar causal hysteresis check (unless >= 2.0x volume breakout/breakdown event today)
    high_vol_override = bool(feat.vol_ratio20[idx] >= 2.0)
    prev1 = _fast_causal_stage_bar(feat, max(0, idx - 1))
    prev2 = _fast_causal_stage_bar(feat, max(0, idx - 2))
    votes = [prev2, prev1, raw_cycle]
    if high_vol_override or votes.count(raw_cycle) >= 2 or prev1 == raw_cycle:
        primary_cycle = raw_cycle
        hyst_ok = True
        note = "Đột biến KL >=2x xác nhận tức thì" if (high_vol_override and votes.count(raw_cycle) < 2) else "Xác nhận trễ >=2/3 phiên"
    elif raw_cycle == CYCLE_STAGE_3 and dist_v4.active and (dist_v4.is_pre_breakdown or dist_v4.risk_score >= 60.0):
        primary_cycle = CYCLE_STAGE_3
        hyst_ok = True
        note = "Ưu tiên cảnh báo phân phối vùng đỉnh"
    else:
        primary_cycle = prev1
        hyst_ok = False
        note = f"Chờ xác nhận trễ sang {CYCLE_NAMES_VI[raw_cycle]} (giữ {CYCLE_NAMES_VI[prev1]})"

    # Exception cross-check: Distribution canceled -> Markup Re-Accum
    if primary_cycle == CYCLE_STAGE_3 and dist_v4.phase_e_substate == "E4_SPRING_CANCELLED" and markup.active:
        primary_cycle = CYCLE_STAGE_2
        note = "Phá đáy giả (Spring) hủy phân phối -> chuyển GĐ 2 Tái tích lũy"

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
