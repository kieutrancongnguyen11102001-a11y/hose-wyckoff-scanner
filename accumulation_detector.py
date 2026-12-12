"""Multi-window Wyckoff accumulation base detector (strictly causal, point-in-time)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import numpy as np

from config import DEFAULT_CONFIG, ScannerConfig
from indicator_engine import StockFeatureSeries


@dataclass
class BaseStructure:
    """Detected consolidation/accumulation base metrics at evaluation bar idx."""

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


def _linear_trend_stats(closes: np.ndarray) -> tuple[float, float]:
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


def _evaluate_candidate_window(
    feat: StockFeatureSeries,
    idx: int,
    window: int,
    config: ScannerConfig,
) -> Optional[BaseStructure]:
    """Evaluate a single candidate window [idx - window + 1 .. idx] for base structure."""
    start = idx - window + 1
    if start < 20:
        return None

    # Use [start .. idx - 3] to anchor box boundaries so a recent 1-3 bar breakout/spring
    # does not immediately distort the base ceiling/floor.
    anchor_end = max(start + 15, idx - 2)
    h_anchor = feat.high[start:anchor_end]
    l_anchor = feat.low[start:anchor_end]
    c_anchor = feat.close[start:anchor_end]

    s_q = float(np.percentile(l_anchor, 7.0))
    r_q = float(np.percentile(h_anchor, 93.0))
    if s_q <= 0 or r_q <= s_q:
        return None

    # Snap support & resistance to actual swing clusters near the quantiles
    near_s = l_anchor[l_anchor <= s_q * 1.015]
    near_r = h_anchor[h_anchor >= r_q * 0.985]
    support = float(np.median(near_s)) if len(near_s) > 0 else s_q
    resistance = float(np.median(near_r)) if len(near_r) > 0 else r_q
    if support <= 0 or resistance <= support:
        return None

    width_pct = (resistance - support) / support
    if width_pct < config.min_base_width_pct or width_pct > config.max_base_width_pct:
        return None

    # Containment across anchor bars
    containment = float(np.mean((c_anchor >= support * 0.985) & (c_anchor <= resistance * 1.015)))
    if containment < 0.72:
        return None

    trend_pct, r2 = _linear_trend_stats(c_anchor)
    # Reject a steady monotonic downtrend masquerading as a wide box
    if trend_pct < -8.0 and r2 > 0.55:
        return None
    # Reject a pure monotonic vertical surge without sideways pause
    if trend_pct > 18.0 and r2 > 0.70 and containment < 0.82:
        return None

    # Full base window metrics up to idx (strictly causal)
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

    # Early half vs late third comparison
    split_early = max(12, window // 2)
    late_len = max(12, window // 3)
    atr_early = float(np.nanmean(atr_pct_full[:split_early]))
    atr_late = float(np.nanmean(atr_pct_full[-late_len:]))
    vol_contraction = (atr_late / atr_early) if atr_early > 1e-9 else 1.0

    early_range_pct = (np.max(h_full[:split_early]) - np.min(l_full[:split_early])) / max(np.mean(c_full[:split_early]), 1e-9)
    late_range_pct = (np.max(h_full[-late_len:]) - np.min(l_full[-late_len:])) / max(np.mean(c_full[-late_len:]), 1e-9)
    range_contraction = float(late_range_pct / early_range_pct) if early_range_pct > 1e-9 else 1.0

    # Up vs Down volume
    def _up_down_vols(vols: np.ndarray, rets: np.ndarray) -> tuple[float, float]:
        up_mask = rets > 0.002
        dn_mask = rets < -0.002
        u = float(np.mean(vols[up_mask])) if np.any(up_mask) else float(np.mean(vols)) * 0.8
        d = float(np.mean(vols[dn_mask])) if np.any(dn_mask) else float(np.mean(vols)) * 0.8
        return u, d

    up_early, dn_early = _up_down_vols(v_full[:split_early], r_full[:split_early])
    up_late, dn_late = _up_down_vols(v_full[-late_len:], r_full[-late_len:])
    dn_vol_contraction = dn_late / max(dn_early, 1.0)
    up_dn_ratio_late = up_late / max(dn_late, 1.0)

    cur_close = float(feat.close[idx])
    dist_to_r = (resistance - cur_close) / cur_close * 100.0
    base_pos = (cur_close - support) / max(resistance - support, 1e-9)

    # Prior decline before/entering base start
    pre_start = max(0, start - 90)
    pre_end = min(idx, start + 10)
    prior_peak = float(np.max(feat.high[pre_start:pre_end])) if pre_end > pre_start else resistance
    prior_decline_pct = (abs_min_low / prior_peak - 1.0) * 100.0 if prior_peak > 0 else 0.0

    # Check long-term MA200 slope & Stage-4 downtrend hazard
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

    # Fit score to pick best structural window among 40, 60, 90, 120
    # Favors high containment, clean multiple touches on both sides, tight width, volatility contraction,
    # and longer duration when still well-contained.
    touch_score = min(support_tests, 4) * 3.0 + min(resistance_tests, 4) * 3.0
    width_penalty = max(0.0, (width_pct - 0.26) * 40.0)
    contraction_bonus = max(0.0, min(10.0, (1.1 - vol_contraction) * 15.0))
    duration_bonus = {40: 2.0, 60: 5.0, 90: 7.5, 120: 8.5}.get(window, 4.0)
    # Penalize windows where half of the window is actually an older uptrend/downtrend prior to a fresher tight base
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
    """Test candidate base windows (40, 60, 90, 120) and select the best-fitting structure."""
    candidates: List[BaseStructure] = []
    for w in config.candidate_base_windows:
        cand = _evaluate_candidate_window(feat, idx, w, config)
        if cand is not None:
            candidates.append(cand)

    if candidates:
        candidates.sort(key=lambda b: b.fit_score, reverse=True)
        return candidates[0]

    # Fallback structure if no valid sideways box was found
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
