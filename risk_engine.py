"""Risk evaluation, false-signal & distribution detector, and conditional trade levels."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np

from accumulation_detector import BaseStructure
from config import DEFAULT_CONFIG, ScannerConfig
from data_cleaning import StockMetadata
from indicator_engine import MarketContext, StockFeatureSeries
from phase_classifier import WyckoffClassification


@dataclass
class RiskAssessment:
    """Comprehensive risk & false-signal diagnostics for a single HOSE stock."""

    disqualified: bool
    disqualify_reasons: List[str]
    warnings: List[str]
    breakdown_risk_score: float       # 0-100 (higher = worse)
    distribution_risk_score: float    # 0-100 (higher = worse)
    liquidity_ok: bool
    adtv20_vnd: float
    avg_vol20: float
    zero_vol_days_20: int
    down_market_resilience: float     # Mean (stock_ret - vni_ret) on VNI down days (40d), in %
    breakout_trigger_low: float
    breakout_trigger_high: float
    breakout_confirm_rule: str
    invalidation_price: float
    stop_loss_low: float
    stop_loss_high: float
    target_low: float
    target_high: float
    expected_rr: float
    top_risk_note: str
    market_context_penalty: float     # Points deducted if market headwind without resilience
    bot_capped_rr: float = 0.0        # R/R calculated using bot max -7.5% stop cap
    trailing_stop_chandelier: float = 0.0
    trailing_stop_ma20: float = 0.0
    recommended_trailing_stop: float = 0.0
    hose_stop_distance_pct: float = 0.0
    hose_limit_trap_risk: bool = False
    t_plus_trap_note: str = ""
    price_adjust_events: List[str] = field(default_factory=list)


def evaluate_stock_risk(
    feat: StockFeatureSeries,
    meta: Optional[StockMetadata],
    base: BaseStructure,
    wyckoff: WyckoffClassification,
    market_ctx: Optional[MarketContext],
    idx: int,
    config: ScannerConfig = DEFAULT_CONFIG,
    check_events_and_admin: bool = True,
) -> RiskAssessment:
    """Evaluate false signals, distribution risk, liquidity, and conditional trade levels."""
    disqualify_reasons: List[str] = []
    warnings: List[str] = []

    c_now = float(feat.close[idx])
    atr_now = float(feat.atr14[idx]) if not np.isnan(feat.atr14[idx]) else c_now * 0.025
    adtv20 = float(feat.val_ma20[idx]) if not np.isnan(feat.val_ma20[idx]) else 0.0
    avg_vol20 = float(feat.vol_ma20[idx]) if not np.isnan(feat.vol_ma20[idx]) else 0.0
    zero_days20 = int(feat.zero_vol_20[idx]) if not np.isnan(feat.zero_vol_20[idx]) else 0

    # 1. Liquidity & trading status checks
    liquidity_ok = bool(
        adtv20 >= config.min_adtv20_vnd
        and avg_vol20 >= config.min_avg_vol20
        and zero_days20 <= config.max_zero_vol_days_20
    )
    if not liquidity_ok:
        disqualify_reasons.append(
            f"Thanh khoản thấp (GTGD TB20={adtv20/1e9:.2f} tỷ, KL TB20={avg_vol20:,.0f}, phiên 0 KL={zero_days20})"
        )

    price_adj_events: List[str] = []
    if check_events_and_admin and meta is not None:
        if meta.perma_halt:
            disqualify_reasons.append("Cổ phiếu đang tạm ngừng/đình chỉ giao dịch")
        if meta.admin_status in ("RES", "CTR", "WID"):
            disqualify_reasons.append(f"Trạng thái kiểm soát/hạn chế ({meta.admin_status})")
        elif meta.admin_status in ("WFR", "WOV"):
            warnings.append(f"Cảnh báo diện theo dõi ({meta.admin_status})")
        if meta.upcoming_events:
            warnings.append(f"Sắp có sự kiện doanh nghiệp: {meta.upcoming_events[0]}")
        price_adj_events = list(getattr(meta, "price_adjust_events", []) or [])

    # 2. Breakdown risk score (0-100)
    bd_risk = 0.0
    if wyckoff.phase_c.breakdown_hazard:
        bd_risk += 45.0
    if wyckoff.phase_e.status == "E_FAILED_BREAKOUT":
        bd_risk += 40.0
    if base.stage4_downtrend_warning:
        bd_risk += 25.0
    if base.found and c_now < base.support_level * 0.99:
        bd_risk += 20.0
    if base.down_vol_contraction > 1.25:
        bd_risk += 15.0
    # Persistent lower lows in last 20 bars
    if idx >= 40:
        low_recent_15 = float(np.min(feat.low[idx - 14 : idx + 1]))
        low_prev_25 = float(np.min(feat.low[idx - 39 : idx - 14]))
        if low_recent_15 < low_prev_25 * 0.97 and c_now < feat.ma20[idx]:
            bd_risk += 20.0
    bd_risk = min(100.0, bd_risk)

    if bd_risk >= 60.0:
        disqualify_reasons.append(f"Rủi ro phá vỡ nền / thất bại cao ({bd_risk:.0f}/100)")

    # 3. Distribution risk score (0-100)
    dist_risk = 0.0
    tail_n = min(20, idx + 1)
    h_20 = feat.high[idx - tail_n + 1 : idx + 1]
    c_20 = feat.close[idx - tail_n + 1 : idx + 1]
    r_20 = feat.ret[idx - tail_n + 1 : idx + 1]
    vr_20 = feat.vol_ratio20[idx - tail_n + 1 : idx + 1]
    cp_20 = feat.close_pos[idx - tail_n + 1 : idx + 1]

    R = base.resistance_level if base.found else float(np.max(h_20))
    S = base.support_level if base.found else float(np.min(feat.low[idx - tail_n + 1 : idx + 1]))

    # Churning: high volume near top without progress
    if idx >= 10:
        ret_10d = (c_now / feat.close[idx - 10] - 1.0) * 100.0 if feat.close[idx - 10] > 0 else 0.0
        avg_vr_10 = float(np.mean(feat.vol_ratio20[idx - 9 : idx + 1]))
        if avg_vr_10 >= 1.35 and abs(ret_10d) < 1.5 and base.base_position >= 0.70:
            dist_risk += 25.0
            warnings.append("Thanh khoản cao ở vùng trên nhưng giá chậm tiến triển (nguy cơ churning)")

    # Upper-wick rejections at resistance with heavy volume
    upper_rejections = int(np.sum((h_20 >= R * 0.985) & (cp_20 < 0.38) & (vr_20 >= 1.15)))
    if upper_rejections >= 3:
        dist_risk += 35.0
        warnings.append(f"Bị bán ngược {upper_rejections} lần tại vùng kháng cự với KL lớn")
    elif upper_rejections == 2:
        dist_risk += 18.0

    # Heavy down-bars in upper third of base
    heavy_upper_sells = int(np.sum((c_20 >= S + 0.65 * (R - S)) & (r_20 <= -0.018) & (vr_20 >= 1.35) & (cp_20 < 0.35)))
    if heavy_upper_sells >= 2:
        dist_risk += 30.0
        warnings.append("Xuất hiện lực bán mạnh khối lượng lớn ở vùng giá cao")
    elif heavy_upper_sells == 1:
        dist_risk += 12.0

    # Weak breakout on thin volume followed by reversal
    weak_spike = int(np.sum((r_20 >= 0.03) & (vr_20 < 0.85)))
    if weak_spike >= 1 and base.base_position > 0.7:
        dist_risk += 10.0

    dist_risk = min(100.0, dist_risk)
    if dist_risk >= 65.0:
        disqualify_reasons.append(f"Tín hiệu nghi ngờ phân phối vùng đỉnh cao ({dist_risk:.0f}/100)")

    # Integrate Part 3 Stock Distribution Phases & Risk
    part3 = getattr(wyckoff, "part3_dist", None)
    if part3 is not None and part3.dist_phase != "NONE":
        if part3.dist_score >= 50.0 or part3.has_distribution:
            dist_risk = float(round(max(dist_risk, part3.dist_score), 1))
        if part3.has_distribution:
            msg = f"Phân phối {part3.dist_phase} ({part3.dist_score:.0f}/100): {part3.signals[0] if part3.signals else 'Rủi ro xả hàng'}"
            if msg not in disqualify_reasons:
                disqualify_reasons.append(msg)
        elif part3.dist_phase in ("Phase A (Dist)", "Phase B (Dist)") and part3.signals:
            w_msg = f"Cảnh báo {part3.dist_phase} ({part3.dist_score:.0f}/100): {part3.signals[0]}"
            if w_msg not in warnings:
                warnings.append(w_msg)

    # 4. Extended price / abnormal volatility checks
    if wyckoff.phase_e.status == "E_CONFIRMED_EXTENDED":
        warnings.append(f"Giá đã vượt nền +{wyckoff.phase_e.dist_above_resistance_pct:.1f}%, không còn điểm mua tích lũy sớm")
    if not np.isnan(feat.atr_pct[idx]) and feat.atr_pct[idx] > 0.055:
        warnings.append(f"Biến động ATR(14) cao ({feat.atr_pct[idx]*100:.1f}%/phiên), dễ quét dừng lỗ")

    # 5. Down-market resilience vs VN-Index over trailing 40 bars
    lb_res = min(40, idx)
    r_stock_40 = feat.ret[idx - lb_res + 1 : idx + 1]
    r_vni_40 = feat.vni_ret[idx - lb_res + 1 : idx + 1]
    down_mask = r_vni_40 <= -0.005
    if np.any(down_mask):
        down_resilience = float(np.mean(r_stock_40[down_mask] - r_vni_40[down_mask])) * 100.0
    else:
        down_resilience = 0.0

    # 6. Conditional Trade Plan (Invalidation, Stop, Trigger, Target, R/R)
    trigger_low = R * 0.995
    trigger_high = R * 1.015
    confirm_rule = f"Đóng cửa > {R * 1.015:.2f} (close_pos >= 0.65) kèm KL >= 1.4x TB20 ({avg_vol20 * 1.4:,.0f} cp)"

    # Structural invalidation: below LPS/higher low (if confirmed) or base support
    if wyckoff.phase_d.lps_detected and wyckoff.phase_d.lps_low >= S * 0.98:
        structural_floor = wyckoff.phase_d.lps_low
        if wyckoff.phase_c.higher_low_detected and wyckoff.last_higher_low >= S * 0.98:
            structural_floor = min(structural_floor, wyckoff.last_higher_low)
    elif wyckoff.phase_c.higher_low_detected and wyckoff.last_higher_low >= S * 0.98:
        structural_floor = wyckoff.last_higher_low
    else:
        structural_floor = S

    invalidation = structural_floor - 0.35 * atr_now
    # Ensure invalidation sits safely outside routine 1.3x ATR daily noise
    max_allowed_inv = c_now - max(1.3 * atr_now, 0.035 * c_now)
    if invalidation > max_allowed_inv:
        invalidation = min(S * 0.99, max_allowed_inv)
    invalidation = max(0.01, invalidation)

    stop_low = invalidation * 0.992
    stop_high = invalidation * 1.005

    base_height = max(R - S, 2.0 * atr_now)
    target_low = max(R * 1.03, R + 0.65 * base_height)
    target_high = max(R * 1.06, R + 1.00 * base_height)

    # Check if 200d high sits near target_low as natural overhead supply
    h200 = float(feat.high_200[idx]) if not np.isnan(feat.high_200[idx]) else target_high
    if h200 > R * 1.03 and h200 < target_high:
        warnings.append(f"Lưu ý đỉnh 200 phiên tại {h200:.2f} có thể tạo vùng cung cản trung hạn")

    target_mid = 0.5 * (target_low + target_high)
    risk_per_share = max(c_now - invalidation, c_now * 0.02)
    reward_per_share = max(0.0, target_mid - c_now)
    expected_rr = reward_per_share / risk_per_share

    # Integrate Part 2 (Re-Accumulation A-E) structural trade levels
    reaccum = getattr(wyckoff, "reaccum", None)
    if (
        getattr(wyckoff, "current_phase", "").endswith("(Re-Accum)")
        and reaccum is not None
        and reaccum.found
        and reaccum.support_level > 0
        and reaccum.resistance_level > reaccum.support_level
    ):
        s_re = float(reaccum.support_level)
        r_re = float(reaccum.resistance_level)
        inv = s_re - 0.35 * atr_now
        max_allowed_inv = c_now - max(1.3 * atr_now, 0.035 * c_now)
        if inv > max_allowed_inv:
            inv = min(s_re * 0.99, max_allowed_inv)
        inv = max(0.01, inv)

        box_h = max(r_re - s_re, 2.0 * atr_now)
        t_lo = max(r_re * 1.04, c_now * 1.075, r_re + 0.70 * box_h)
        t_hi = max(r_re * 1.08, c_now * 1.115, r_re + 1.15 * box_h)
        r_share = max(c_now - inv, c_now * 0.02)
        rew_share = max(0.0, 0.5 * (t_lo + t_hi) - c_now)

        trigger_low = r_re * 0.995
        trigger_high = r_re * 1.015
        confirm_rule = f"Đóng cửa > {r_re * 1.015:.2f} (close_pos >= 0.65) kèm KL >= 1.25x TB20 ({avg_vol20 * 1.25:,.0f} cp)"
        invalidation = inv
        stop_low = inv * 0.992
        stop_high = inv * 1.005
        target_low = t_lo
        target_high = t_hi
        target_mid = 0.5 * (t_lo + t_hi)
        expected_rr = rew_share / r_share

    capped_stop = max(invalidation, c_now * (1.0 - 0.075))
    risk_capped = max(c_now - capped_stop, c_now * 0.02)
    bot_capped_rr = round(max(0.0, target_mid - c_now) / risk_capped, 2)

    # Stage 2 Trailing Stop (Chandelier Exit HH22 - 2.5*ATR vs MA20) & HOSE ±7%/T+2.5 trap diagnostics
    hh22 = float(np.max(feat.high[max(0, idx - 21) : idx + 1]))
    ts_chandelier = round(max(0.01, hh22 - 2.5 * atr_now), 2)
    ma20_v = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else c_now
    ts_ma20 = round(max(0.01, ma20_v * 0.99), 2)
    rec_ts = round(max(ts_chandelier, float(feat.ma50[idx]) * 0.985) if (not np.isnan(feat.ma50[idx]) and c_now > feat.ma50[idx]) else ts_chandelier, 2)
    stop_dist_pct = round((c_now - invalidation) / max(c_now, 1e-9) * 100.0, 2)
    fl_20 = int(feat.floor_days_20[idx]) if len(getattr(feat, "floor_days_20", [])) > idx else 0
    zero_bid = bool(meta is not None and (getattr(meta, "ssi_bu_vol", 1.0) == 0.0 and getattr(meta, "ssi_sd_vol", 0.0) > 0.0))
    limit_trap = bool(stop_dist_pct > 10.5 or fl_20 >= 1 or zero_bid)
    trap_parts: List[str] = []
    if stop_dist_pct > 10.5:
        trap_parts.append(f"Khoảng cách SL {stop_dist_pct:.1f}% > 10.5% dễ kẹt 2 phiên sàn T+2.5")
    if fl_20 >= 1:
        trap_parts.append(f"Có {fl_20} phiên sàn gần ±7% trong 20p")
    if zero_bid:
        trap_parts.append("Trạng thái dư bán sàn / trắng bên mua phiên cuối")
    t_plus_note = "; ".join(trap_parts) if trap_parts else "Rủi ro biên độ ±7% / kẹt T+2.5 ở mức kiểm soát"

    if expected_rr < 1.3 and not wyckoff.phase_e.status.startswith("E_"):
        warnings.append(f"Tỷ lệ Lợi nhuận/Rủi ro đến vùng mục tiêu còn thấp ({expected_rr:.2f}x)")

    # 7. Market context penalty (without auto-eliminating strong RS stocks)
    mkt_penalty = 0.0
    if market_ctx is not None:
        if market_ctx.vnindex_regime == "DOWNTREND":
            if down_resilience > 0.15 and wyckoff.phase_d.rs_improving:
                mkt_penalty = 2.0
                warnings.append("VN-Index đang trong xu hướng giảm — cổ phiếu giữ sức mạnh tương đối tốt nhưng cần siết kỷ luật xác nhận")
            else:
                mkt_penalty = 6.0
                warnings.append("Bối cảnh VN-Index giảm làm tăng rủi ro breakout giả")
        elif market_ctx.vnindex_regime == "SIDEWAYS" and down_resilience < 0:
            mkt_penalty = 2.0

    # Top risk summary
    if disqualify_reasons:
        top_risk = disqualify_reasons[0]
    elif warnings:
        top_risk = warnings[0]
    else:
        top_risk = f"Thủng vùng vô hiệu hóa {invalidation:.2f} kèm khối lượng bán tăng"

    return RiskAssessment(
        disqualified=len(disqualify_reasons) > 0,
        disqualify_reasons=disqualify_reasons,
        warnings=warnings,
        breakdown_risk_score=float(round(bd_risk, 1)),
        distribution_risk_score=float(round(dist_risk, 1)),
        liquidity_ok=liquidity_ok,
        adtv20_vnd=adtv20,
        avg_vol20=avg_vol20,
        zero_vol_days_20=zero_days20,
        down_market_resilience=float(round(down_resilience, 2)),
        breakout_trigger_low=float(round(trigger_low, 2)),
        breakout_trigger_high=float(round(trigger_high, 2)),
        breakout_confirm_rule=confirm_rule,
        invalidation_price=float(round(invalidation, 2)),
        stop_loss_low=float(round(stop_low, 2)),
        stop_loss_high=float(round(stop_high, 2)),
        target_low=float(round(target_low, 2)),
        target_high=float(round(target_high, 2)),
        expected_rr=float(round(expected_rr, 2)),
        top_risk_note=top_risk,
        market_context_penalty=mkt_penalty,
        bot_capped_rr=bot_capped_rr,
        trailing_stop_chandelier=ts_chandelier,
        trailing_stop_ma20=ts_ma20,
        recommended_trailing_stop=rec_ts,
        hose_stop_distance_pct=stop_dist_pct,
        hose_limit_trap_risk=limit_trap,
        t_plus_trap_note=t_plus_note,
        price_adjust_events=price_adj_events,
    )
