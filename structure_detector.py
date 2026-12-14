"""Multi-structure Wyckoff detector across all 4 market cycles (strictly causal, point-in-time).

Detects:
- Stage 1: Accumulation base (40, 60, 90, 120 sessions)
- Stage 2: Re-accumulation box (15, 25, 40, 60 sessions)
- Stage 3: Top Distribution box (30, 50, 80, 100 sessions) + Re-accum overlap check
- Stage 4: Re-distribution / Dead-Cat Bounce trap box (10..35 sessions)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np

from config import DEFAULT_CONFIG, ScannerConfig
from indicator_engine import StockFeatureSeries


@dataclass
class BaseStructure:
    """Detected Stage-1 consolidation/accumulation base metrics at evaluation bar idx."""

    found: bool
    window_size: int
    start_idx: int
    end_idx: int
    start_date: str
    end_date: str
    support_level: float
    support_zone_low: float
    support_zone_high: float
    resistance_level: float
    resistance_zone_low: float
    resistance_zone_high: float
    abs_min_low: float
    abs_max_high: float
    base_width_pct: float
    containment_ratio: float
    support_tests: int
    resistance_tests: int
    atr_pct_early: float
    atr_pct_late: float
    volatility_contraction: float
    range_contraction: float
    up_vol_early: float
    down_vol_early: float
    up_vol_late: float
    down_vol_late: float
    down_vol_contraction: float
    up_down_vol_ratio_late: float
    dist_to_resistance_pct: float
    base_position: float
    prior_decline_pct: float
    ma200_slope_20d_pct: float
    stage4_downtrend_warning: bool
    fit_score: float
    reject_reason: str = ""


@dataclass
class ReaccumBoxStructure:
    """Detected Stage-2 Markup Re-accumulation box (15, 25, 40, 60 sessions)."""

    found: bool
    window_size: int
    start_idx: int
    end_idx: int
    start_date: str
    end_date: str
    support_level: float
    resistance_level: float
    width_pct: float
    containment_ratio: float
    prior_advance_pct: float
    atr_contraction: float
    up_down_vol_ratio: float
    down_vol_ratio20: float
    up_vol_ratio20: float
    dist_to_resistance_pct: float
    box_position: float
    has_mini_spring: bool
    fit_score: float


@dataclass
class DistributionBoxStructure:
    """Detected Stage-3 Top Distribution box (30, 50, 80, 100 sessions) & Re-accum overlap."""

    found: bool
    window_size: int
    start_idx: int
    end_idx: int
    start_date: str
    end_date: str
    support_level: float
    resistance_level: float
    width_pct: float
    containment_ratio: float
    prior_rally_pct: float
    atr_expansion: float
    range_expansion: float
    down_up_vol_ratio: float
    churning_bars: int
    upper_wick_rejections: int
    support_tests: int
    resistance_tests: int
    box_position: float
    dist_to_support_pct: float
    reaccum_overlap_pct: float
    fit_score: float


@dataclass
class RedistributionBoxStructure:
    """Detected Stage-4 Re-distribution / Dead-Cat Bounce box (10..35 sessions)."""

    found: bool
    window_size: int
    start_idx: int
    end_idx: int
    start_date: str
    end_date: str
    support_level: float
    resistance_level: float
    width_pct: float
    prior_drop_pct: float
    up_down_vol_ratio: float
    up_vol_ratio20: float
    capped_below_ma20_or_ma50: bool
    mini_utad_detected: bool
    dist_to_support_pct: float
    fit_score: float


@dataclass
class MultiStageStructures:
    """Container holding candidate structural boxes across Stages 1 to 4."""

    accum_base: BaseStructure
    reaccum_box: ReaccumBoxStructure
    dist_box: DistributionBoxStructure
    redist_box: RedistributionBoxStructure


def _count_clustered_touches(
    series: np.ndarray,
    threshold: float,
    is_upper: bool,
    min_gap: int = 4,
) -> int:
    """Count distinct swing test clusters touching support (<= thresh) or resistance (>= thresh)."""
    hits = np.where(series >= threshold)[0] if is_upper else np.where(series <= threshold)[0]
    if len(hits) == 0:
        return 0
    clusters = 1
    last_hit = int(hits[0])
    for pos in hits[1:]:
        if int(pos) - last_hit >= min_gap:
            clusters += 1
            last_hit = int(pos)
    return clusters


def _linear_trend_stats(closes: np.ndarray) -> Tuple[float, float]:
    """Return total linear trend % change across slice and R-squared."""
    n = len(closes)
    if n < 10 or np.nanmean(closes) <= 0:
        return 0.0, 0.0
    x = np.arange(n, dtype=np.float64)
    x_mean = x.mean()
    y_mean = closes.mean()
    ss_xx = np.sum((x - x_mean) ** 2)
    ss_yy = np.sum((closes - y_mean) ** 2)
    if ss_xx <= 1e-12 or ss_yy <= 1e-12:
        return 0.0, 0.0
    slope = np.sum((x - x_mean) * (closes - y_mean)) / ss_xx
    r2 = (slope**2 * ss_xx) / ss_yy
    total_pct = (slope * (n - 1)) / y_mean * 100.0
    return float(total_pct), float(r2)


def _up_down_vols(vols: np.ndarray, rets: np.ndarray) -> Tuple[float, float]:
    up_mask = rets > 0.002
    dn_mask = rets < -0.002
    u = float(np.mean(vols[up_mask])) if np.any(up_mask) else float(np.mean(vols)) * 0.8
    d = float(np.mean(vols[dn_mask])) if np.any(dn_mask) else float(np.mean(vols)) * 0.8
    return u, d


def _evaluate_candidate_window(
    feat: StockFeatureSeries,
    idx: int,
    window: int,
    config: ScannerConfig,
) -> Optional[BaseStructure]:
    """Evaluate a single Stage-1 candidate window [idx - window + 1 .. idx] for base structure."""
    start = idx - window + 1
    if start < 20:
        return None

    anchor_end = max(start + 15, idx - 2)
    h_anchor = feat.high[start:anchor_end]
    l_anchor = feat.low[start:anchor_end]
    c_anchor = feat.close[start:anchor_end]

    s_q = float(np.percentile(l_anchor, 7.0))
    r_q = float(np.percentile(h_anchor, 93.0))
    if s_q <= 0 or r_q <= s_q:
        return None

    near_s = l_anchor[l_anchor <= s_q * 1.015]
    near_r = h_anchor[h_anchor >= r_q * 0.985]
    support = float(np.median(near_s)) if len(near_s) > 0 else s_q
    resistance = float(np.median(near_r)) if len(near_r) > 0 else r_q
    if support <= 0 or resistance <= support:
        return None

    width_pct = (resistance - support) / support
    if width_pct < config.min_base_width_pct or width_pct > config.max_base_width_pct:
        return None

    containment = float(np.mean((c_anchor >= support * 0.985) & (c_anchor <= resistance * 1.015)))
    if containment < 0.72:
        return None

    trend_pct, r2 = _linear_trend_stats(c_anchor)
    if trend_pct < -8.0 and r2 > 0.55:
        return None
    if trend_pct > 18.0 and r2 > 0.70 and containment < 0.82:
        return None

    h_full = feat.high[start : idx + 1]
    l_full = feat.low[start : idx + 1]
    c_full = feat.close[start : idx + 1]
    v_full = feat.volume[start : idx + 1]
    r_full = feat.ret[start : idx + 1]
    atr_pct_full = feat.atr_pct[start : idx + 1]

    abs_min_low = float(np.min(l_full))
    abs_max_high = float(np.max(h_full))

    cur_atr = float(feat.atr14[idx]) if not np.isnan(feat.atr14[idx]) else support * 0.025
    tol_s = max(support * 0.015, cur_atr * 0.65)
    tol_r = max(resistance * 0.015, cur_atr * 0.65)
    support_tests = _count_clustered_touches(l_full, support + tol_s, is_upper=False, min_gap=4)
    resistance_tests = _count_clustered_touches(h_full, resistance - tol_r, is_upper=True, min_gap=4)

    split_early = max(12, window // 2)
    late_len = max(12, window // 3)
    atr_early = float(np.nanmean(atr_pct_full[:split_early]))
    atr_late = float(np.nanmean(atr_pct_full[-late_len:]))
    vol_contraction = (atr_late / atr_early) if atr_early > 1e-9 else 1.0

    early_range_pct = (np.max(h_full[:split_early]) - np.min(l_full[:split_early])) / max(np.mean(c_full[:split_early]), 1e-9)
    late_range_pct = (np.max(h_full[-late_len:]) - np.min(l_full[-late_len:])) / max(np.mean(c_full[-late_len:]), 1e-9)
    range_contraction = float(late_range_pct / early_range_pct) if early_range_pct > 1e-9 else 1.0

    up_early, dn_early = _up_down_vols(v_full[:split_early], r_full[:split_early])
    up_late, dn_late = _up_down_vols(v_full[-late_len:], r_full[-late_len:])
    dn_vol_contraction = dn_late / max(dn_early, 1.0)
    up_dn_ratio_late = up_late / max(dn_late, 1.0)

    cur_close = float(feat.close[idx])
    dist_to_r = (resistance - cur_close) / cur_close * 100.0
    base_pos = (cur_close - support) / max(resistance - support, 1e-9)

    pre_start = max(0, start - 90)
    pre_end = min(idx, start + 10)
    prior_peak = float(np.max(feat.high[pre_start:pre_end])) if pre_end > pre_start else resistance
    prior_decline_pct = (abs_min_low / prior_peak - 1.0) * 100.0 if prior_peak > 0 else 0.0

    ma200_now = float(feat.ma200[idx]) if not np.isnan(feat.ma200[idx]) else np.nan
    ma200_prev = float(feat.ma200[idx - 20]) if idx >= 20 and not np.isnan(feat.ma200[idx - 20]) else ma200_now
    ma200_slope = ((ma200_now / ma200_prev) - 1.0) * 100.0 if (not np.isnan(ma200_now) and ma200_prev > 0) else 0.0

    ma50_now = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else cur_close
    ma100_now = float(feat.ma100[idx]) if not np.isnan(feat.ma100[idx]) else cur_close
    stage4_warning = bool(
        not np.isnan(ma200_now)
        and cur_close < ma200_now * 0.91
        and ma200_slope < -0.5
        and ma50_now < ma100_now < ma200_now
        and cur_close < ma50_now * 0.97
    )

    touch_score = min(support_tests, 4) * 3.0 + min(resistance_tests, 4) * 3.0
    width_penalty = max(0.0, (width_pct - 0.26) * 40.0)
    contraction_bonus = max(0.0, min(10.0, (1.1 - vol_contraction) * 15.0))
    duration_bonus = {40: 2.0, 60: 5.0, 90: 7.5, 120: 8.5}.get(window, 4.0)
    sideways_bonus = max(0.0, (1.0 - r2) * 8.0) if trend_pct < 0 else max(0.0, (1.0 - max(0.0, r2 - 0.35)) * 8.0)
    fit_score = (containment * 40.0) + touch_score + contraction_bonus + duration_bonus + sideways_bonus - width_penalty

    return BaseStructure(
        found=True,
        window_size=window,
        start_idx=start,
        end_idx=idx,
        start_date=str(feat.dates[start]),
        end_date=str(feat.dates[idx]),
        support_level=support,
        support_zone_low=min(support * 0.985, support - 0.3 * cur_atr),
        support_zone_high=max(support * 1.015, support + 0.3 * cur_atr),
        resistance_level=resistance,
        resistance_zone_low=min(resistance * 0.985, resistance - 0.3 * cur_atr),
        resistance_zone_high=max(resistance * 1.015, resistance + 0.3 * cur_atr),
        abs_min_low=abs_min_low,
        abs_max_high=abs_max_high,
        base_width_pct=width_pct * 100.0,
        containment_ratio=containment,
        support_tests=support_tests,
        resistance_tests=resistance_tests,
        atr_pct_early=atr_early * 100.0,
        atr_pct_late=atr_late * 100.0,
        volatility_contraction=vol_contraction,
        range_contraction=range_contraction,
        up_vol_early=up_early,
        down_vol_early=dn_early,
        up_vol_late=up_late,
        down_vol_late=dn_late,
        down_vol_contraction=dn_vol_contraction,
        up_down_vol_ratio_late=up_dn_ratio_late,
        dist_to_resistance_pct=dist_to_r,
        base_position=base_pos,
        prior_decline_pct=prior_decline_pct,
        ma200_slope_20d_pct=ma200_slope,
        stage4_downtrend_warning=stage4_warning,
        fit_score=fit_score,
    )


def detect_accumulation_base(
    feat: StockFeatureSeries,
    idx: int,
    config: ScannerConfig = DEFAULT_CONFIG,
) -> BaseStructure:
    """Test candidate Stage-1 base windows (40, 60, 90, 120) and select best structure."""
    candidates: List[BaseStructure] = []
    for w in config.candidate_base_windows:
        cand = _evaluate_candidate_window(feat, idx, w, config)
        if cand is not None:
            candidates.append(cand)

    if candidates:
        candidates.sort(key=lambda b: b.fit_score, reverse=True)
        return candidates[0]

    w_fb = min(60, idx)
    start = max(0, idx - w_fb + 1)
    h_fb = feat.high[start : idx + 1]
    l_fb = feat.low[start : idx + 1]
    c_now = float(feat.close[idx])
    s_fb = float(np.min(l_fb))
    r_fb = float(np.max(h_fb))
    width_fb = ((r_fb - s_fb) / s_fb * 100.0) if s_fb > 0 else 0.0
    ma200_now = float(feat.ma200[idx]) if not np.isnan(feat.ma200[idx]) else np.nan
    ma200_prev = float(feat.ma200[idx - 20]) if idx >= 20 and not np.isnan(feat.ma200[idx - 20]) else ma200_now
    ma200_slope = ((ma200_now / ma200_prev) - 1.0) * 100.0 if (not np.isnan(ma200_now) and ma200_prev > 0) else 0.0

    return BaseStructure(
        found=False,
        window_size=w_fb,
        start_idx=start,
        end_idx=idx,
        start_date=str(feat.dates[start]),
        end_date=str(feat.dates[idx]),
        support_level=s_fb,
        support_zone_low=s_fb * 0.985,
        support_zone_high=s_fb * 1.015,
        resistance_level=r_fb,
        resistance_zone_low=r_fb * 0.985,
        resistance_zone_high=r_fb * 1.015,
        abs_min_low=s_fb,
        abs_max_high=r_fb,
        base_width_pct=width_fb,
        containment_ratio=0.0,
        support_tests=0,
        resistance_tests=0,
        atr_pct_early=0.0,
        atr_pct_late=0.0,
        volatility_contraction=1.0,
        range_contraction=1.0,
        up_vol_early=0.0,
        down_vol_early=0.0,
        up_vol_late=0.0,
        down_vol_late=0.0,
        down_vol_contraction=1.0,
        up_down_vol_ratio_late=1.0,
        dist_to_resistance_pct=(r_fb - c_now) / c_now * 100.0 if c_now > 0 else 0.0,
        base_position=(c_now - s_fb) / max(r_fb - s_fb, 1e-9),
        prior_decline_pct=0.0,
        ma200_slope_20d_pct=ma200_slope,
        stage4_downtrend_warning=False,
        fit_score=0.0,
        reject_reason="Không hình thành vùng nền tích lũy đạt độ co hẹp và chứa giá ổn định (40-120 phiên).",
    )


def detect_reaccumulation_box(
    feat: StockFeatureSeries,
    idx: int,
    windows: Tuple[int, ...] = (15, 25, 40, 60),
) -> ReaccumBoxStructure:
    """Detect Stage-2 Markup Re-accumulation box (15, 25, 40, 60 sessions) after a prior rally."""
    empty = ReaccumBoxStructure(
        found=False, window_size=0, start_idx=idx, end_idx=idx,
        start_date=str(feat.dates[idx]), end_date=str(feat.dates[idx]),
        support_level=0.0, resistance_level=0.0, width_pct=0.0, containment_ratio=0.0,
        prior_advance_pct=0.0, atr_contraction=1.0, up_down_vol_ratio=1.0,
        down_vol_ratio20=1.0, up_vol_ratio20=1.0, dist_to_resistance_pct=0.0,
        box_position=0.5, has_mini_spring=False, fit_score=0.0,
    )
    if idx < 80:
        return empty

    c_now = float(feat.close[idx])
    ma50_now = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else c_now
    if c_now < ma50_now * 0.92:
        return empty

    best: Optional[ReaccumBoxStructure] = None
    best_fit = -1e9

    for w in windows:
        start = idx - w + 1
        if start < 35:
            continue
        pre_s = max(0, start - 45)
        pre_low = float(np.min(feat.low[pre_s : start + 3]))
        pre_hi = float(np.max(feat.high[start : min(idx + 1, start + 10)]))
        prior_adv = ((pre_hi / pre_low) - 1.0) * 100.0 if pre_low > 0 else 0.0
        if prior_adv < 8.0:
            continue

        anchor_end = max(start + 10, idx - 1)
        h_anc = feat.high[start:anchor_end]
        l_anc = feat.low[start:anchor_end]
        c_anc = feat.close[start:anchor_end]
        s_box = float(np.percentile(l_anc, 8.0))
        r_box = float(np.percentile(h_anc, 92.0))
        if s_box <= 0 or r_box <= s_box:
            continue

        width_pct = (r_box - s_box) / s_box * 100.0
        if width_pct < 3.5 or width_pct > 18.0:
            continue

        contain = float(np.mean((c_anc >= s_box * 0.985) & (c_anc <= r_box * 1.015)))
        if contain < 0.72:
            continue

        trend_pct, r2 = _linear_trend_stats(c_anc)
        if trend_pct < -7.5 and r2 > 0.55:
            continue

        half = max(6, w // 2)
        atr_e = float(np.nanmean(feat.atr_pct[start : start + half]))
        atr_l = float(np.nanmean(feat.atr_pct[idx - half + 1 : idx + 1]))
        atr_contract = (atr_l / atr_e) if atr_e > 1e-9 else 1.0

        vr_sl = feat.vol_ratio20[start : idx + 1]
        r_sl = feat.ret[start : idx + 1]
        up_sl = vr_sl[r_sl > 0.002]
        dn_sl = vr_sl[r_sl < -0.002]
        up_vr = float(np.mean(up_sl)) if len(up_sl) > 0 else 0.9
        dn_vr = float(np.mean(dn_sl)) if len(dn_sl) > 0 else 0.85
        up_dn = up_vr / max(dn_vr, 0.1)

        l_tail = feat.low[max(start, idx - 5) : idx + 1]
        has_mini_spring = bool(float(np.min(l_tail)) <= s_box * 1.005 and c_now >= s_box * 0.992)

        dist_r = (r_box - c_now) / c_now * 100.0 if c_now > 0 else 0.0
        box_pos = (c_now - s_box) / max(r_box - s_box, 1e-9)

        tight_bonus = max(0.0, (16.0 - width_pct) * 1.6)
        adv_bonus = min(10.0, max(0.0, (prior_adv - 12.0) * 0.45))
        contract_bonus = max(0.0, min(14.0, (1.08 - atr_contract) * 35.0))
        vol_bonus = max(0.0, min(10.0, (up_dn - 0.9) * 12.0))
        fit = contain * 35.0 + tight_bonus + adv_bonus + contract_bonus + vol_bonus + (w * 0.15)
        if width_pct > 15.0:
            fit -= (width_pct - 15.0) * 3.0

        if fit > best_fit:
            best_fit = fit
            best = ReaccumBoxStructure(
                found=True,
                window_size=w,
                start_idx=start,
                end_idx=idx,
                start_date=str(feat.dates[start]),
                end_date=str(feat.dates[idx]),
                support_level=round(s_box, 2),
                resistance_level=round(r_box, 2),
                width_pct=round(width_pct, 2),
                containment_ratio=round(contain, 3),
                prior_advance_pct=round(prior_adv, 2),
                atr_contraction=round(atr_contract, 3),
                up_down_vol_ratio=round(up_dn, 2),
                down_vol_ratio20=round(dn_vr, 2),
                up_vol_ratio20=round(up_vr, 2),
                dist_to_resistance_pct=round(dist_r, 2),
                box_position=round(box_pos, 3),
                has_mini_spring=has_mini_spring,
                fit_score=round(fit, 2),
            )

    return best if best is not None else empty


def detect_distribution_box(
    feat: StockFeatureSeries,
    idx: int,
    windows: Tuple[int, ...] = (30, 50, 80, 100),
) -> DistributionBoxStructure:
    """Detect Stage-3 Distribution ceiling box (30, 50, 80, 100 bars) with Re-accum overlap check."""
    empty = DistributionBoxStructure(
        found=False, window_size=0, start_idx=idx, end_idx=idx,
        start_date=str(feat.dates[idx]), end_date=str(feat.dates[idx]),
        support_level=0.0, resistance_level=0.0, width_pct=0.0, containment_ratio=0.0,
        prior_rally_pct=0.0, atr_expansion=1.0, range_expansion=1.0, down_up_vol_ratio=1.0,
        churning_bars=0, upper_wick_rejections=0, support_tests=0, resistance_tests=0,
        box_position=0.5, dist_to_support_pct=0.0, reaccum_overlap_pct=0.0, fit_score=0.0,
    )
    if idx < 110:
        return empty

    c_now = float(feat.close[idx])
    ma50_now = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else c_now
    ma200_now = float(feat.ma200[idx]) if not np.isnan(feat.ma200[idx]) else ma50_now

    best: Optional[DistributionBoxStructure] = None
    best_fit = -1e9

    for w in windows:
        start = idx - w + 1
        if start < 60:
            continue

        pre_start = max(0, start - 90)
        pre_low = float(np.min(feat.low[pre_start : start + 5]))
        box_peak = float(np.max(feat.high[start : idx + 1]))
        prior_rally = ((box_peak / pre_low) - 1.0) * 100.0 if pre_low > 0 else 0.0
        if prior_rally < 18.0:
            continue
        if ma50_now <= ma200_now * 0.96 and prior_rally < 28.0:
            continue

        anchor_end = max(start + 18, idx - 2)
        h_anc = feat.high[start:anchor_end]
        l_anc = feat.low[start:anchor_end]
        c_anc = feat.close[start:anchor_end]
        s_box = float(np.percentile(l_anc, 8.0))
        r_box = float(np.percentile(h_anc, 93.0))
        if s_box <= 0 or r_box <= s_box:
            continue

        width_pct = (r_box - s_box) / s_box * 100.0
        if width_pct < 7.0 or width_pct > 36.0:
            continue

        contain = float(np.mean((c_anc >= s_box * 0.975) & (c_anc <= r_box * 1.02)))
        if contain < 0.65:
            continue

        half = max(10, w // 2)
        late_n = max(10, w // 3)
        atr_e = float(np.nanmean(feat.atr_pct[start : start + half]))
        atr_l = float(np.nanmean(feat.atr_pct[idx - late_n + 1 : idx + 1]))
        atr_exp = (atr_l / atr_e) if atr_e > 1e-9 else 1.0

        rng_e = (np.max(feat.high[start : start + half]) - np.min(feat.low[start : start + half])) / max(np.mean(feat.close[start : start + half]), 1e-9)
        rng_l = (np.max(feat.high[idx - late_n + 1 : idx + 1]) - np.min(feat.low[idx - late_n + 1 : idx + 1])) / max(np.mean(feat.close[idx - late_n + 1 : idx + 1]), 1e-9)
        rng_exp = (rng_l / rng_e) if rng_e > 1e-9 else 1.0

        r_sl = feat.ret[start : idx + 1]
        vr_sl = feat.vol_ratio20[start : idx + 1]
        cp_sl = feat.close_pos[start : idx + 1]
        h_sl = feat.high[start : idx + 1]
        l_sl = feat.low[start : idx + 1]

        up_vr = float(np.mean(vr_sl[r_sl > 0.002])) if np.any(r_sl > 0.002) else 1.0
        dn_vr = float(np.mean(vr_sl[r_sl < -0.002])) if np.any(r_sl < -0.002) else 0.9
        dn_up_ratio = dn_vr / max(up_vr, 0.1)

        churn_bars = int(np.sum((vr_sl >= 1.30) & (cp_sl < 0.48) & (r_sl < 0.012)))
        upper_rej = int(np.sum((h_sl >= r_box * 0.98) & (cp_sl < 0.38) & (vr_sl >= 1.15)))
        sup_tests = _count_clustered_touches(l_sl, s_box * 1.02, is_upper=False, min_gap=4)
        res_tests = _count_clustered_touches(h_sl, r_box * 0.98, is_upper=True, min_gap=4)

        box_pos = (c_now - s_box) / max(r_box - s_box, 1e-9)
        dist_sup = (c_now - s_box) / s_box * 100.0 if s_box > 0 else 0.0

        # Cross-check: Re-accumulation Overlap (0..100%): upper half + shrinking ATR + drying down-vol
        overlap = 0.0
        if box_pos >= 0.55 and c_now >= ma50_now * 0.99:
            overlap += 35.0
        if atr_exp <= 0.92:
            overlap += 30.0
        if dn_up_ratio <= 0.95:
            overlap += 25.0
        if upper_rej <= 1 and churn_bars <= 2:
            overlap += 10.0

        fit = (
            contain * 28.0
            + min(prior_rally, 60.0) * 0.3
            + min(churn_bars, 6) * 3.0
            + min(upper_rej, 4) * 3.5
            + max(0.0, (dn_up_ratio - 0.95) * 20.0)
            + max(0.0, (atr_exp - 0.90) * 15.0)
        )
        if fit > best_fit:
            best_fit = fit
            best = DistributionBoxStructure(
                found=True,
                window_size=w,
                start_idx=start,
                end_idx=idx,
                start_date=str(feat.dates[start]),
                end_date=str(feat.dates[idx]),
                support_level=round(s_box, 2),
                resistance_level=round(r_box, 2),
                width_pct=round(width_pct, 2),
                containment_ratio=round(contain, 3),
                prior_rally_pct=round(prior_rally, 2),
                atr_expansion=round(atr_exp, 3),
                range_expansion=round(float(rng_exp), 3),
                down_up_vol_ratio=round(dn_up_ratio, 2),
                churning_bars=churn_bars,
                upper_wick_rejections=upper_rej,
                support_tests=sup_tests,
                resistance_tests=res_tests,
                box_position=round(box_pos, 3),
                dist_to_support_pct=round(dist_sup, 2),
                reaccum_overlap_pct=round(min(100.0, overlap), 1),
                fit_score=round(fit, 2),
            )

    return best if best is not None else empty


def detect_redistribution_box(
    feat: StockFeatureSeries,
    idx: int,
    windows: Tuple[int, ...] = (12, 20, 28, 35),
) -> RedistributionBoxStructure:
    """Detect Stage-4 Re-distribution / Dead-Cat Bounce trap (10..35 bars) after >=12-15% decline."""
    empty = RedistributionBoxStructure(
        found=False, window_size=0, start_idx=idx, end_idx=idx,
        start_date=str(feat.dates[idx]), end_date=str(feat.dates[idx]),
        support_level=0.0, resistance_level=0.0, width_pct=0.0,
        prior_drop_pct=0.0, up_down_vol_ratio=1.0, up_vol_ratio20=1.0,
        capped_below_ma20_or_ma50=False, mini_utad_detected=False,
        dist_to_support_pct=0.0, fit_score=0.0,
    )
    if idx < 80:
        return empty

    c_now = float(feat.close[idx])
    ma20_now = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else c_now
    ma50_now = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else c_now
    if c_now > ma50_now * 1.03 and feat.ma50_slope_10d[idx] >= 0.0:
        return empty

    best: Optional[RedistributionBoxStructure] = None
    best_fit = -1e9

    for w in windows:
        start = idx - w + 1
        if start < 40:
            continue
        pre_s = max(0, start - 50)
        pre_peak = float(np.max(feat.high[pre_s : start + 3]))
        box_low = float(np.min(feat.low[start : idx + 1]))
        prior_drop = ((box_low / pre_peak) - 1.0) * 100.0 if pre_peak > 0 else 0.0
        if prior_drop > -12.0:
            continue

        h_sl = feat.high[start : idx + 1]
        l_sl = feat.low[start : idx + 1]
        c_sl = feat.close[start : idx + 1]
        r_sl = feat.ret[start : idx + 1]
        vr_sl = feat.vol_ratio20[start : idx + 1]
        cp_sl = feat.close_pos[start : idx + 1]

        s_box = float(np.percentile(l_sl, 8.0))
        r_box = float(np.percentile(h_sl, 92.0))
        if s_box <= 0 or r_box <= s_box:
            continue
        width_pct = (r_box - s_box) / s_box * 100.0
        if width_pct < 3.5 or width_pct > 26.0:
            continue

        contain = float(np.mean((c_sl >= s_box * 0.975) & (c_sl <= r_box * 1.02)))
        if contain < 0.65:
            continue

        up_vr = float(np.mean(vr_sl[r_sl > 0.002])) if np.any(r_sl > 0.002) else 0.8
        dn_vr = float(np.mean(vr_sl[r_sl < -0.002])) if np.any(r_sl < -0.002) else 1.0
        up_dn = up_vr / max(dn_vr, 0.1)

        capped_ma = bool(c_now < ma50_now * 1.005 and (c_now <= ma20_now * 1.01 or feat.ma20_slope_5d[idx] < 0))
        mini_utad = bool(np.any((h_sl >= r_box * 0.995) & (cp_sl < 0.38) & (c_sl < ma50_now)))
        dist_sup = (c_now - s_box) / s_box * 100.0 if s_box > 0 else 0.0

        fit = contain * 30.0 + min(abs(prior_drop), 40.0) * 0.6 + (1.2 - up_dn) * 15.0 + (8.0 if capped_ma else 0.0)
        if fit > best_fit:
            best_fit = fit
            best = RedistributionBoxStructure(
                found=True,
                window_size=w,
                start_idx=start,
                end_idx=idx,
                start_date=str(feat.dates[start]),
                end_date=str(feat.dates[idx]),
                support_level=round(s_box, 2),
                resistance_level=round(r_box, 2),
                width_pct=round(width_pct, 2),
                prior_drop_pct=round(prior_drop, 2),
                up_down_vol_ratio=round(up_dn, 2),
                up_vol_ratio20=round(up_vr, 2),
                capped_below_ma20_or_ma50=capped_ma,
                mini_utad_detected=mini_utad,
                dist_to_support_pct=round(dist_sup, 2),
                fit_score=round(fit, 2),
            )

    return best if best is not None else empty


def detect_all_structures(
    feat: StockFeatureSeries,
    idx: int,
    config: ScannerConfig = DEFAULT_CONFIG,
) -> MultiStageStructures:
    """Run all 4 structural box detectors strictly at bar idx."""
    return MultiStageStructures(
        accum_base=detect_accumulation_base(feat, idx, config),
        reaccum_box=detect_reaccumulation_box(feat, idx),
        dist_box=detect_distribution_box(feat, idx),
        redist_box=detect_redistribution_box(feat, idx),
    )
