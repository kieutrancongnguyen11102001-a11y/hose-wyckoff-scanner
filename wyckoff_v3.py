"""Wyckoff Part 2 (Re-accumulation Phases A-E) and Part 3 (Distribution Phases A-E & Market Guard)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from indicator_engine import StockFeatureSeries


@dataclass
class ReAccumulationEvidence:
    """Wyckoff Part 2 (Markup Re-accumulation / VCP / MA20 Pullback) full Phase A-E assessment."""

    found: bool
    reaccum_phase: str            # NONE, Phase A (Re-Accum)..Phase E (Re-Accum)
    reaccum_substatus: str        # NONE, BOX_A, BOX_B, SPRING_OR_DRYUP_C, MA20_TEST_C, DEMAND_BOX_D, MA20_BOUNCE_D, E_REACCUM_EXTENDED, E_REACCUM_FAILED
    pattern_type: str             # NONE, REACCUM_BOX, MA20_PULLBACK
    window_size: int
    start_idx: int
    support_level: float
    resistance_level: float
    width_pct: float
    contraction_ratio: float
    pullback_dn_vol_ratio: float
    reclaim_vol_ratio: float
    dist_to_resistance_pct: float
    trend_strength_score: float   # 0 - 10
    phase_confidence: float       # 0 - 100
    spring_or_dryup_ok: bool = False
    demand_trigger_ok: bool = False
    highlights: List[str] = field(default_factory=list)
    missing_confirmations: List[str] = field(default_factory=list)


@dataclass
class DistributionEvidence:
    """Wyckoff Part 3 (Buying Climax, Churning, UTAD, SOW/LPSY, Markdown) full Phase A-E assessment."""

    dist_phase: str               # NONE, Phase A (Dist)..Phase E (Dist)
    dist_score: float             # 0 - 100 (higher = stronger distribution)
    has_distribution: bool        # Confirmed Phase C/D/E (Dist) >= 55 or dist_score >= 60
    mild_warning: bool            # Warning-level Phase B/C/D (Dist) below hard disqualify threshold
    buying_climax: bool
    utad_detected: bool
    churning_detected: bool
    sow_detected: bool
    lpsy_detected: bool
    vol_inversion: bool
    broken_support_detected: bool
    ar_support: float
    bc_resistance: float
    phase_confidence: float
    signals: List[str] = field(default_factory=list)
    missing_confirmations: List[str] = field(default_factory=list)


def detect_stock_distribution(
    feat: StockFeatureSeries,
    idx: int,
    base_resistance: Optional[float] = None,
) -> DistributionEvidence:
    """Detect Wyckoff Part 3 Distribution Phases A-E (PSY/BC -> Churning -> UTAD -> SOW/LPSY -> Markdown)."""
    empty = DistributionEvidence(
        dist_phase="NONE", dist_score=0.0, has_distribution=False, mild_warning=False,
        buying_climax=False, utad_detected=False, churning_detected=False,
        sow_detected=False, lpsy_detected=False, vol_inversion=False,
        broken_support_detected=False, ar_support=0.0, bc_resistance=0.0,
        phase_confidence=0.0, signals=[], missing_confirmations=[],
    )
    if idx < 60:
        return empty

    c_now = float(feat.close[idx])
    ma20 = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else c_now
    ma50 = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else c_now
    ma200 = float(feat.ma200[idx]) if not np.isnan(feat.ma200[idx]) else ma50

    h20 = feat.high[idx - 19 : idx + 1]
    l20 = feat.low[idx - 19 : idx + 1]
    r20 = feat.ret[idx - 19 : idx + 1]
    vr20 = feat.vol_ratio20[idx - 19 : idx + 1]
    cp20 = feat.close_pos[idx - 19 : idx + 1]
    spr20 = feat.spread_atr[idx - 19 : idx + 1]

    h40_max = float(np.max(feat.high[idx - 39 : idx + 1]))
    l40_min = float(np.min(feat.low[idx - 39 : idx + 1]))
    l100_min = float(np.min(feat.low[max(0, idx - 99) : idx + 1]))
    pos40 = (c_now - l40_min) / max(h40_max - l40_min, 1e-9)

    ret_25 = (c_now / feat.close[idx - 25] - 1.0) * 100.0 if feat.close[idx - 25] > 0 else 0.0
    ext_above_ma50 = (c_now / ma50 - 1.0) * 100.0 if ma50 > 0 else 0.0
    peak_rally_100 = (h40_max / l100_min - 1.0) * 100.0 if l100_min > 0 else 0.0
    in_extended_zone = bool(
        ext_above_ma50 >= 14.0
        or (ext_above_ma50 >= 10.0 and ret_25 >= 14.0)
        or (peak_rally_100 >= 32.0 and ma50 > ma200 * 1.02 and (h40_max / max(ma50, 1e-9) - 1.0) >= 0.14)
    )
    if not in_extended_zone:
        return empty

    signals: List[str] = []
    score = 0.0
    bc_resistance = float(np.max(h20))
    ar_support = float(np.percentile(l20, 15.0))

    # Phase A (Dist): Buying Climax (BC) & preliminary supply after steep rally
    bc_mask = (vr20[-10:] >= 2.0) & (spr20[-10:] >= 1.4) & (cp20[-10:] < 0.45)
    buying_climax = bool((ext_above_ma50 >= 14.0 or ret_25 >= 18.0 or peak_rally_100 >= 35.0) and np.any(bc_mask))
    if buying_climax:
        score += 24.0
        signals.append("P3-A Buying Climax (KL đột biến >=2x vùng nóng, đóng cửa yếu)")

    # Phase C (Dist): UTAD fake breakout above established ceiling (>=5 bars old)
    utad_detected = False
    for k in range(max(25, idx - 7), idx + 1):
        prior_h25_slice = feat.high[k - 25 : k]
        peak_rel = int(np.argmax(prior_h25_slice))
        prior_h25 = float(prior_h25_slice[peak_rel])
        if (
            (len(prior_h25_slice) - peak_rel) >= 5
            and feat.high[k] >= prior_h25 * 1.01
            and feat.close[k] < prior_h25 * 0.996
            and feat.close_pos[k] < 0.42
            and feat.vol_ratio20[k] >= 1.30
        ):
            utad_detected = True
            break
    if utad_detected:
        score += 30.0
        signals.append("P3-C UTAD (Bẫy vượt đỉnh giả KL lớn rồi đóng cửa tụt ngược)")

    # Phase B (Dist): Churning, upper-wick rejections, and supply volume dominance
    ret_10d = (c_now / feat.close[idx - 10] - 1.0) * 100.0 if feat.close[idx - 10] > 0 else 0.0
    avg_vr_10 = float(np.mean(vr20[-10:]))
    churning_detected = bool(pos40 >= 0.68 and avg_vr_10 >= 1.35 and ret_10d < 1.5 and ext_above_ma50 >= 6.0)
    if churning_detected:
        score += 22.0
        signals.append("P3-B Churning vùng đỉnh (KL cao >=1.35x nhưng giá chững/giảm)")

    ref_top = max(float(np.max(h20[:-1])) if len(h20) > 1 else c_now, base_resistance or 0.0)
    upper_rej = int(np.sum((h20 >= ref_top * 0.985) & (cp20 < 0.36) & (vr20 >= 1.15)))
    if upper_rej >= 3:
        score += 24.0
        signals.append(f"P3-B Xả râu nến trên {upper_rej} lần tại vùng đỉnh")
    elif upper_rej == 2:
        score += 12.0

    up_15 = feat.vol_ratio20[idx - 14 : idx + 1][feat.ret[idx - 14 : idx + 1] > 0.002]
    dn_15 = feat.vol_ratio20[idx - 14 : idx + 1][feat.ret[idx - 14 : idx + 1] < -0.002]
    up_m = float(np.mean(up_15)) if len(up_15) > 0 else 1.0
    dn_m = float(np.mean(dn_15)) if len(dn_15) > 0 else 0.8
    vol_inversion = bool(len(dn_15) >= 3 and (dn_m / max(up_m, 0.1)) >= 1.28 and pos40 >= 0.65)
    if vol_inversion:
        score += 16.0
        signals.append(f"P3-B KL bán lấn át KL mua vùng cao ({dn_m/max(up_m, 0.1):.2f}x)")

    # Phase D (Dist): Sign of Weakness (SOW) & Last Point of Supply (LPSY)
    heavy_sell_mask = (r20 <= -0.018) & (vr20 >= 1.35) & (cp20 < 0.38)
    heavy_sell_cnt = int(np.sum(heavy_sell_mask[-15:]))
    ma20_break_heavy = bool(c_now < ma20 * 0.99 and feat.ret[idx] <= -0.015 and feat.vol_ratio20[idx] >= 1.30)
    sow_detected = bool(heavy_sell_cnt >= 2 or (heavy_sell_cnt >= 1 and ma20_break_heavy))
    if sow_detected:
        score += 30.0
        signals.append(f"P3-D SOW bán xả mạnh ({heavy_sell_cnt} phiên giảm >=1.8% KL >=1.35x)")
    elif heavy_sell_cnt == 1 and pos40 >= 0.70:
        score += 10.0

    lpsy_detected = bool(
        (sow_detected or utad_detected)
        and c_now < min(bc_resistance * 0.985, ma20 * 0.995)
        and feat.ret[idx] > -0.005
        and feat.vol_ratio20[idx] < 0.90
        and feat.close_pos[idx] < 0.50
    )
    if lpsy_detected:
        if not sow_detected:
            score += 14.0
        signals.append("P3-D LPSY (Hồi yếu KL thấp dưới MA20 & đỉnh hộp sau SOW/UTAD)")

    dist_score = min(100.0, float(round(score, 1)))

    # Phase E (Dist): Support breakdown below AR floor / MA50 into Markdown
    broken_support_detected = bool(
        (utad_detected or sow_detected or churning_detected or dist_score >= 52.0)
        and (c_now < ar_support * 0.99 or (c_now < ma50 * 0.985 and c_now < ma20))
    )
    if broken_support_detected:
        signals.append(f"P3-E Thủng hỗ trợ phân phối AR ({ar_support:.2f}) / MA50 vào Markdown")

    missing: List[str] = []
    if broken_support_detected and (sow_detected or dist_score >= 55.0):
        dist_phase = "Phase E (Dist)"
        conf = min(95.0, round(68.0 + dist_score * 0.25, 1))
    elif (sow_detected and dist_score >= 42.0) or (lpsy_detected and sow_detected):
        dist_phase = "Phase D (Dist)"
        conf = min(90.0, round(62.0 + dist_score * 0.25, 1))
        missing.append("Chờ xác nhận thủng vùng hỗ trợ AR để hoàn tất Phase E (Markdown)")
    elif (utad_detected and dist_score >= 42.0) or dist_score >= 60.0:
        dist_phase = "Phase C (Dist)"
        conf = min(88.0, round(58.0 + dist_score * 0.28, 1))
        missing.append("Chưa có phiên SOW/LPSY gãy xuống Phase D Phân phối")
    elif dist_score >= 36.0 and (churning_detected or vol_inversion or upper_rej >= 3):
        dist_phase = "Phase B (Dist)"
        conf = min(80.0, round(50.0 + dist_score * 0.35, 1))
        missing.append("Chưa có bẫy UTAD hoặc SOW để xác nhận phân phối Phase C/D")
    elif buying_climax or heavy_sell_cnt >= 1 or utad_detected or upper_rej >= 2 or dist_score >= 20.0:
        dist_phase = "Phase A (Dist)"
        conf = min(70.0, round(45.0 + dist_score * 0.40, 1))
        missing.append("Mới xuất hiện cảnh báo cung sơ bộ (BC/PSY); cần theo dõi thêm Phase B")
    else:
        return empty

    has_dist = bool(
        dist_score >= 55.0
        and dist_phase in ("Phase C (Dist)", "Phase D (Dist)", "Phase E (Dist)")
    ) or dist_score >= 60.0
    mild_warn = bool((not has_dist) and dist_phase in ("Phase B (Dist)", "Phase C (Dist)", "Phase D (Dist)"))
    return DistributionEvidence(
        dist_phase=dist_phase,
        dist_score=dist_score,
        has_distribution=has_dist,
        mild_warning=mild_warn,
        buying_climax=buying_climax,
        utad_detected=utad_detected,
        churning_detected=churning_detected,
        sow_detected=sow_detected,
        lpsy_detected=lpsy_detected,
        vol_inversion=vol_inversion,
        broken_support_detected=broken_support_detected,
        ar_support=round(ar_support, 2),
        bc_resistance=round(bc_resistance, 2),
        phase_confidence=conf,
        signals=signals,
        missing_confirmations=missing,
    )


def detect_reaccumulation(
    feat: StockFeatureSeries,
    idx: int,
    dist_ev: DistributionEvidence,
) -> ReAccumulationEvidence:
    """Detect Wyckoff Part 2 Re-accumulation Phases A-E (BOX_A -> BOX_B -> SPRING/MA20_TEST C -> DEMAND D -> EXTENDED/FAILED E)."""
    empty = ReAccumulationEvidence(
        found=False, reaccum_phase="NONE", reaccum_substatus="NONE", pattern_type="NONE",
        window_size=0, start_idx=idx, support_level=0.0, resistance_level=0.0,
        width_pct=0.0, contraction_ratio=1.0, pullback_dn_vol_ratio=1.0, reclaim_vol_ratio=1.0,
        dist_to_resistance_pct=0.0, trend_strength_score=0.0, phase_confidence=0.0,
    )
    if idx < 220 or dist_ev.has_distribution or dist_ev.dist_phase == "Phase B (Dist)":
        return empty

    c_now = float(feat.close[idx])
    ma20 = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else 0.0
    ma50 = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else 0.0
    ma100 = float(feat.ma100[idx]) if not np.isnan(feat.ma100[idx]) else 0.0
    ma200 = float(feat.ma200[idx]) if not np.isnan(feat.ma200[idx]) else 0.0
    rs20 = float(feat.rs_ret_20[idx]) if not np.isnan(feat.rs_ret_20[idx]) else 0.0

    # Stage-2 Uptrend prerequisite
    if ma50 <= 0 or ma200 <= 0:
        return empty
    if not (c_now >= ma50 * 0.94 and ma50 >= ma100 * 0.995 and ma50 > ma200 * 1.005):
        return empty
    if rs20 < -0.005 or dist_ev.utad_detected or dist_ev.sow_detected:
        return empty

    ext_above_ma50 = (c_now / ma50 - 1.0) * 100.0 if ma50 > 0 else 0.0
    if ext_above_ma50 > 45.0:
        return empty

    trend_pts = 0.0
    if c_now > ma20:
        trend_pts += 3.0
    if ma20 > ma50:
        trend_pts += 3.0
    if rs20 > 0.02:
        trend_pts += 2.0
    if c_now >= float(feat.high_200[idx]) * 0.90:
        trend_pts += 2.0

    # Scan candidate short boxes (12-25 bars) after prior advance
    best_box: Optional[Dict[str, float]] = None
    best_fit = -1.0
    for w in (12, 16, 20, 25):
        start = idx - w + 1
        if start < 30:
            continue
        prior_base = float(feat.close[max(0, start - 25)])
        if prior_base <= 0 or (float(feat.close[start]) / prior_base - 1.0) < 0.05:
            continue
        anchor_end = max(start + 8, idx - 1)
        h_anc = feat.high[start:anchor_end]
        l_anc = feat.low[start:anchor_end]
        c_anc = feat.close[start:anchor_end]
        s_box = float(np.percentile(l_anc, 10.0))
        r_box = float(np.percentile(h_anc, 90.0))
        if s_box <= 0 or r_box <= s_box:
            continue
        width_pct = (r_box - s_box) / s_box * 100.0
        if width_pct < 3.5 or width_pct > 18.0:
            continue
        containment = float(np.mean((c_anc >= s_box * 0.985) & (c_anc <= r_box * 1.015)))
        if containment < 0.72:
            continue
        box_hi_prior = float(np.max(feat.high[start : max(start + 1, idx)]))
        early_hi = float(np.max(feat.high[start : max(start + 2, idx - 8)]))
        if early_hi < box_hi_prior * 0.982:
            continue

        half = max(5, w // 2)
        atr_early = float(np.nanmean(feat.atr_pct[start : start + half]))
        atr_late = float(np.nanmean(feat.atr_pct[idx - half + 1 : idx + 1]))
        contraction = (atr_late / atr_early) if atr_early > 1e-9 else 1.0

        r_slice = feat.ret[start : idx + 1]
        vr_slice = feat.vol_ratio20[start : idx + 1]
        dn_mask = r_slice < -0.002
        dn_vol = float(np.mean(vr_slice[dn_mask])) if np.any(dn_mask) else 0.85
        dist_r = (r_box - c_now) / c_now * 100.0

        fit = containment * 30.0 + (1.1 - contraction) * 15.0 + (1.2 - dn_vol) * 10.0 + w * 0.4 - max(0.0, width_pct - 10.0)
        if fit > best_fit:
            best_fit = fit
            best_box = {
                "w": float(w), "start": float(start), "s_box": s_box, "r_box": r_box,
                "width_pct": width_pct, "contraction": contraction, "dn_vol": dn_vol,
                "dist_r": dist_r, "containment": containment,
            }

    recent_6_low = float(np.min(feat.low[idx - 5 : idx + 1]))
    recent_20_high = float(np.max(feat.high[idx - 19 : idx + 1]))
    touched_ma20 = recent_6_low <= ma20 * 1.015 and float(np.min(feat.close[idx - 5 : idx + 1])) >= ma20 * 0.97
    prior_swing_ok = recent_20_high >= ma20 * 1.020
    pb_r = feat.ret[idx - 6 : idx]
    pb_vr = feat.vol_ratio20[idx - 6 : idx]
    dn_pb = pb_vr[pb_r < 0]
    pb_dn_vol = float(np.mean(dn_pb)) if len(dn_pb) > 0 else 0.75
    s_ma = min(ma20 * 0.985, recent_6_low)
    w_ma_pct = (recent_20_high - s_ma) / max(s_ma, 1e-9) * 100.0
    dist_h20 = (recent_20_high - c_now) / c_now * 100.0
    bounce_ok = feat.ret[idx] >= 0.012 and feat.close_pos[idx] >= 0.65 and feat.vol_ratio20[idx] >= 1.25
    ma20_pb_base_ok = bool(
        ma20 > ma50 * 1.01
        and c_now >= ma50 * 0.995
        and ext_above_ma50 <= 38.0
        and touched_ma20
        and prior_swing_ok
        and pb_dn_vol <= 0.92
        and w_ma_pct <= 24.0
    )

    # Phase E (Re-Accum): Failed box breakdown OR Extended > +4% past box resistance
    if best_box is not None:
        s_b, r_b = best_box["s_box"], best_box["r_box"]
        d_r = best_box["dist_r"]
        if c_now < s_b * 0.975 or (c_now < ma50 * 0.985 and feat.vol_ratio20[idx] >= 1.15):
            return ReAccumulationEvidence(
                found=True, reaccum_phase="Phase E (Re-Accum)", reaccum_substatus="E_REACCUM_FAILED",
                pattern_type="REACCUM_BOX", window_size=int(best_box["w"]), start_idx=int(best_box["start"]),
                support_level=round(s_b, 2), resistance_level=round(r_b, 2),
                width_pct=round(best_box["width_pct"], 2), contraction_ratio=round(best_box["contraction"], 2),
                pullback_dn_vol_ratio=round(best_box["dn_vol"], 2), reclaim_vol_ratio=round(float(feat.vol_ratio20[idx]), 2),
                dist_to_resistance_pct=round(d_r, 2), trend_strength_score=round(trend_pts, 1), phase_confidence=82.0,
                highlights=[f"P2-E Hộp tái tích lũy {int(best_box['w'])}p bị phá vỡ dưới hỗ trợ {s_b:.2f}"],
                missing_confirmations=["Cấu trúc tái tích lũy thất bại — chờ hình thành nền mới"],
            )
        if d_r < -4.0:
            return ReAccumulationEvidence(
                found=True, reaccum_phase="Phase E (Re-Accum)", reaccum_substatus="E_REACCUM_EXTENDED",
                pattern_type="REACCUM_BOX", window_size=int(best_box["w"]), start_idx=int(best_box["start"]),
                support_level=round(s_b, 2), resistance_level=round(r_b, 2),
                width_pct=round(best_box["width_pct"], 2), contraction_ratio=round(best_box["contraction"], 2),
                pullback_dn_vol_ratio=round(best_box["dn_vol"], 2), reclaim_vol_ratio=round(float(feat.vol_ratio20[idx]), 2),
                dist_to_resistance_pct=round(d_r, 2), trend_strength_score=round(trend_pts, 1), phase_confidence=85.0,
                highlights=[f"P2-E Đã thoát hộp tái tích lũy +{abs(d_r):.1f}% trên kháng cự {r_b:.2f}"],
                missing_confirmations=["Đã chạy xa điểm mua hộp tái tích lũy (chờ nhịp dừng mới)"],
            )

    if c_now < ma50 * 0.995 or ext_above_ma50 > 38.0:
        return empty

    # Phase D (Re-Accum): Active demand breakout / bounce confirmation
    if (
        best_box is not None
        and -1.5 <= best_box["dist_r"] <= 5.5
        and best_box["contraction"] <= 1.05
        and best_box["dn_vol"] <= 1.05
        and c_now >= best_box["s_box"] * 0.99
        and feat.ret[idx] >= 0.008
        and feat.close_pos[idx] >= 0.60
        and feat.vol_ratio20[idx] >= 1.15
    ):
        w_i = int(best_box["w"])
        return ReAccumulationEvidence(
            found=True, reaccum_phase="Phase D (Re-Accum)", reaccum_substatus="DEMAND_BOX_D",
            pattern_type="REACCUM_BOX", window_size=w_i, start_idx=int(best_box["start"]),
            support_level=round(best_box["s_box"], 2), resistance_level=round(best_box["r_box"], 2),
            width_pct=round(best_box["width_pct"], 2), contraction_ratio=round(best_box["contraction"], 2),
            pullback_dn_vol_ratio=round(best_box["dn_vol"], 2), reclaim_vol_ratio=round(float(feat.vol_ratio20[idx]), 2),
            dist_to_resistance_pct=round(best_box["dist_r"], 2), trend_strength_score=round(trend_pts, 1),
            phase_confidence=round(min(92.0, 68.0 + trend_pts * 2.2), 1),
            spring_or_dryup_ok=True, demand_trigger_ok=True,
            highlights=[
                f"P2-D Hộp tái tích lũy {w_i}p (biên độ {best_box['width_pct']:.1f}%, co hẹp {best_box['contraction']:.2f}x)",
                f"Cầu chủ động đẩy giá {feat.ret[idx]*100:+.1f}% KL {feat.vol_ratio20[idx]:.2f}x",
            ],
            missing_confirmations=["Đang ở điểm kích hoạt P2 Phase D — theo dõi vượt kháng cự giữ vững"],
        )

    if ma20_pb_base_ok and c_now >= ma20 * 0.995 and bounce_ok and (-1.5 <= dist_h20 <= 6.5):
        return ReAccumulationEvidence(
            found=True, reaccum_phase="Phase D (Re-Accum)", reaccum_substatus="MA20_BOUNCE_D",
            pattern_type="MA20_PULLBACK", window_size=20, start_idx=idx - 19,
            support_level=round(s_ma, 2), resistance_level=round(recent_20_high, 2),
            width_pct=round(w_ma_pct, 2), contraction_ratio=0.80,
            pullback_dn_vol_ratio=round(pb_dn_vol, 2), reclaim_vol_ratio=round(float(feat.vol_ratio20[idx]), 2),
            dist_to_resistance_pct=round(dist_h20, 2), trend_strength_score=round(trend_pts, 1),
            phase_confidence=round(min(92.0, 68.0 + trend_pts * 2.2), 1),
            spring_or_dryup_ok=True, demand_trigger_ok=True,
            highlights=[
                f"P2-D Pullback MA20 cạn cung ({pb_dn_vol:.2f}x) & bật tăng {feat.ret[idx]*100:+.1f}% KL {feat.vol_ratio20[idx]:.2f}x",
            ],
            missing_confirmations=["Đang ở điểm kích hoạt P2 Phase D trên đà tăng"],
        )

    # Phase C (Re-Accum): Supply test / small Spring or dry-up MA20 test awaiting demand push
    if (
        best_box is not None
        and -1.5 <= best_box["dist_r"] <= 8.0
        and best_box["contraction"] <= 1.05
        and best_box["dn_vol"] <= 1.05
        and c_now >= best_box["s_box"] * 0.988
    ):
        box_low5 = float(np.min(feat.low[idx - 4 : idx + 1]))
        has_box_spring = bool(box_low5 <= best_box["s_box"] * 1.005 and c_now >= best_box["s_box"])
        dry_days = int(np.sum((feat.vol_ratio20[idx - 4 : idx + 1] < 0.85) & (feat.spread_atr[idx - 4 : idx + 1] < 0.95)))
        if has_box_spring or dry_days >= 2 or best_box["dn_vol"] <= 0.85:
            w_i = int(best_box["w"])
            return ReAccumulationEvidence(
                found=True, reaccum_phase="Phase C (Re-Accum)", reaccum_substatus="SPRING_OR_DRYUP_C",
                pattern_type="REACCUM_BOX", window_size=w_i, start_idx=int(best_box["start"]),
                support_level=round(best_box["s_box"], 2), resistance_level=round(best_box["r_box"], 2),
                width_pct=round(best_box["width_pct"], 2), contraction_ratio=round(best_box["contraction"], 2),
                pullback_dn_vol_ratio=round(best_box["dn_vol"], 2), reclaim_vol_ratio=round(float(feat.vol_ratio20[idx]), 2),
                dist_to_resistance_pct=round(best_box["dist_r"], 2), trend_strength_score=round(trend_pts, 1),
                phase_confidence=round(min(82.0, 58.0 + trend_pts * 1.8), 1),
                spring_or_dryup_ok=True, demand_trigger_ok=False,
                highlights=[f"P2-C Hộp {w_i}p test cung cạn kiệt (KL giảm {best_box['dn_vol']:.2f}x, {dry_days}p cạn cung)"],
                missing_confirmations=["Chờ phiên cầu bật tăng >= +0.8% kèm KL >= 1.15x xác nhận sang P2 Phase D"],
            )

    if ma20_pb_base_ok and c_now >= ma20 * 0.985 and (-1.5 <= dist_h20 <= 10.5):
        return ReAccumulationEvidence(
            found=True, reaccum_phase="Phase C (Re-Accum)", reaccum_substatus="MA20_TEST_C",
            pattern_type="MA20_PULLBACK", window_size=20, start_idx=idx - 19,
            support_level=round(s_ma, 2), resistance_level=round(recent_20_high, 2),
            width_pct=round(w_ma_pct, 2), contraction_ratio=0.84,
            pullback_dn_vol_ratio=round(pb_dn_vol, 2), reclaim_vol_ratio=round(float(feat.vol_ratio20[idx]), 2),
            dist_to_resistance_pct=round(dist_h20, 2), trend_strength_score=round(trend_pts, 1),
            phase_confidence=round(min(80.0, 56.0 + trend_pts * 1.8), 1),
            spring_or_dryup_ok=True, demand_trigger_ok=False,
            highlights=[f"P2-C Đang test MA20 cạn cung (KL chỉnh {pb_dn_vol:.2f}x TB20)"],
            missing_confirmations=["Chờ phiên bật tăng từ MA20 >= +1.2% kèm KL >= 1.25x sang P2 Phase D"],
        )

    # Phase B (Re-Accum): Building consolidation box in Stage 2 Uptrend
    if (
        best_box is not None
        and -1.5 <= best_box["dist_r"] <= 12.0
        and best_box["contraction"] <= 1.12
        and c_now >= best_box["s_box"] * 0.985
    ):
        w_i = int(best_box["w"])
        return ReAccumulationEvidence(
            found=True, reaccum_phase="Phase B (Re-Accum)", reaccum_substatus="BOX_B",
            pattern_type="REACCUM_BOX", window_size=w_i, start_idx=int(best_box["start"]),
            support_level=round(best_box["s_box"], 2), resistance_level=round(best_box["r_box"], 2),
            width_pct=round(best_box["width_pct"], 2), contraction_ratio=round(best_box["contraction"], 2),
            pullback_dn_vol_ratio=round(best_box["dn_vol"], 2), reclaim_vol_ratio=round(float(feat.vol_ratio20[idx]), 2),
            dist_to_resistance_pct=round(best_box["dist_r"], 2), trend_strength_score=round(trend_pts, 1),
            phase_confidence=round(min(72.0, 50.0 + trend_pts * 1.5), 1),
            spring_or_dryup_ok=False, demand_trigger_ok=False,
            highlights=[f"P2-B Đang xây hộp tái tích lũy {w_i}p (biên độ {best_box['width_pct']:.1f}%)"],
            missing_confirmations=["Chờ cạn cung / test hỗ trợ P2 Phase C rồi bật tăng sang P2 Phase D"],
        )

    # Phase A (Re-Accum): Early pause / cooling pullback (5-11 bars) after steep advance
    prior_surge_base = float(feat.close[max(0, idx - 40)])
    peak_before = float(np.max(feat.high[idx - 11 : idx + 1]))
    prior_advance = (peak_before / prior_surge_base - 1.0) if prior_surge_base > 0 else 0.0
    pb_depth = (peak_before - c_now) / peak_before * 100.0 if peak_before > 0 else 0.0
    if prior_advance >= 0.08 and 1.5 <= pb_depth <= 14.0 and c_now >= ma50 * 0.995:
        s_a = float(np.min(feat.low[idx - 10 : idx + 1]))
        w_a = (peak_before - s_a) / max(s_a, 1e-9) * 100.0
        if 3.0 <= w_a <= 20.0:
            return ReAccumulationEvidence(
                found=True, reaccum_phase="Phase A (Re-Accum)", reaccum_substatus="BOX_A",
                pattern_type="REACCUM_BOX", window_size=11, start_idx=idx - 10,
                support_level=round(s_a, 2), resistance_level=round(peak_before, 2),
                width_pct=round(w_a, 2), contraction_ratio=1.0,
                pullback_dn_vol_ratio=round(pb_dn_vol, 2), reclaim_vol_ratio=round(float(feat.vol_ratio20[idx]), 2),
                dist_to_resistance_pct=round((peak_before - c_now) / c_now * 100.0, 2),
                trend_strength_score=round(trend_pts, 1), phase_confidence=52.0,
                highlights=[f"P2-A Chặn nhịp chỉnh sơ bộ sau sóng tăng +{prior_advance*100:.1f}%"],
                missing_confirmations=["Cần đi ngang tối thiểu 12 phiên để xây hộp P2 Phase B"],
            )

    return empty


def build_market_distribution_map(vni_df: pd.DataFrame) -> Dict[str, Dict[str, object]]:
    """Compute rolling 20-day IBD/Wyckoff Distribution Day count on VN-Index (strictly causal)."""
    df = vni_df.sort_values("date").reset_index(drop=True).copy()
    closes = pd.to_numeric(df["close"], errors="coerce").to_numpy(dtype=float)
    vols = pd.to_numeric(df.get("nmVolume", pd.Series(0.0, index=df.index)), errors="coerce").fillna(0.0).to_numpy(dtype=float)
    dates = df["date"].astype(str).tolist()

    vol_ma20 = pd.Series(vols).rolling(20, min_periods=5).mean().to_numpy(dtype=float)
    dist_flags = np.zeros(len(df), dtype=int)
    for i in range(1, len(df)):
        ret = (closes[i] / closes[i - 1] - 1.0) if closes[i - 1] > 0 else 0.0
        vol_up = vols[i] > vols[i - 1] and vols[i] > 0
        is_dist_bar = (ret <= -0.0035 and vol_up)
        is_churn_bar = (abs(ret) <= 0.0018 and vol_ma20[i] > 0 and vols[i] >= vol_ma20[i] * 1.28)
        if is_dist_bar or is_churn_bar:
            dist_flags[i] = 1

    rolling_20 = pd.Series(dist_flags).rolling(20, min_periods=1).sum().to_numpy(dtype=int)
    out: Dict[str, Dict[str, object]] = {}
    for i, d_str in enumerate(dates):
        cnt = int(rolling_20[i])
        out[d_str] = {
            "dist_days_20": cnt,
            "is_dist_day": bool(dist_flags[i]),
            "market_part3_warning": bool(cnt >= 6),
        }
    return out
