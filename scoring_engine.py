"""V3 Scoring Engine: Phase-driven 0-100 scoring across Part 1 (A-E), Part 2 (Re-Accum A-E), and Part 3 (Dist A-E)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from accumulation_detector import BaseStructure
from config import DEFAULT_CONFIG, ScannerConfig
from data_cleaning import StockMetadata
from indicator_engine import MarketContext, StockFeatureSeries
from phase_classifier import (
    LABEL_P3_B,
    LABEL_P3_D,
    LABEL_P3_E,
    WyckoffClassification,
    is_bearish_invalid_wyckoff,
)
from risk_engine import RiskAssessment


@dataclass
class StockScoreResult:
    code: str
    sector: str
    date: str
    close: float
    raw_close: float
    score_total: float
    score_base_structure: float        # /20
    score_selling_weakness: float      # /20
    score_volume_supply_demand: float  # /15
    score_hl_and_proximity: float      # /15
    score_relative_strength: float     # /10
    score_sos_lps_breakout: float      # /10
    score_liquidity_rr: float          # /10
    score_band: str
    current_phase: str
    stage_label: str
    phase_confidence: float
    is_pre_breakout: bool
    breakdown_risk_score: float
    distribution_risk_score: float
    proximity_to_resistance_pct: float
    breakout_confirmation_pct: float
    expected_rr: float
    action_bucket: str
    vol_ratio20: float
    adtv20_bn: float
    foreign_net_20d_bn: float
    prop_net_20d_bn: float
    ssi_bu_ratio_latest: float


@dataclass
class MultiStageScores:
    """Four independent Wyckoff Stage scorers + Stage-4 Exhaustion Score (0-100)."""

    stage1_accum_score: float
    stage2_markup_score: float
    stage3_dist_risk_score: float
    stage4_markdown_risk_score: float
    stage4_exhaustion_score: float


def score_all_stages(
    cycle_cls: "CycleClassification",  # type: ignore[name-defined]
    accum_score: StockScoreResult,
) -> MultiStageScores:
    """Assemble the 4 independent stage scores and mandatory Stage-4 Exhaustion Score."""
    return MultiStageScores(
        stage1_accum_score=accum_score.score_total,
        stage2_markup_score=cycle_cls.markup.score_total,
        stage3_dist_risk_score=cycle_cls.distribution_v4.risk_score,
        stage4_markdown_risk_score=cycle_cls.markdown.risk_score,
        stage4_exhaustion_score=cycle_cls.markdown.exhaustion_score,
    )


def _clip(val: float, lo: float, hi: float) -> float:
    return float(max(lo, min(hi, val)))


def _linear_score(val: float, low_x: float, high_x: float, max_pts: float) -> float:
    if high_x == low_x:
        return 0.0
    ratio = (val - low_x) / (high_x - low_x)
    return _clip(ratio, 0.0, 1.0) * max_pts


def score_stock_candidate(
    feat: StockFeatureSeries,
    meta: Optional[StockMetadata],
    base: BaseStructure,
    wyckoff: WyckoffClassification,
    risk: RiskAssessment,
    market_ctx: Optional[MarketContext],
    idx: int,
    config: ScannerConfig = DEFAULT_CONFIG,
) -> StockScoreResult:
    """Score stock 0-100 directly from detected Part 1 / Part 2 / Part 3 Wyckoff Phase A-E evidence."""
    code = feat.code
    c_now = float(feat.close[idx])
    rc_now = float(feat.raw_close[idx])
    sector = meta.sector if meta else "Khác"

    reaccum = getattr(wyckoff, "reaccum", None)
    part3 = getattr(wyckoff, "part3_dist", None)
    p2_phase = wyckoff.current_phase if (wyckoff.current_phase.endswith("(Re-Accum)") and reaccum is not None and reaccum.found) else ""
    is_part2 = bool(p2_phase)
    p3_phase = part3.dist_phase if part3 is not None else "NONE"

    # 1. Cấu trúc nền (/20)
    if is_part2:
        assert reaccum is not None
        trend_pts = _clip(reaccum.trend_strength_score, 0.0, 8.0)
        tight_pts = _linear_score(reaccum.width_pct, 18.0, 7.0, 6.0)
        contract_pts = _linear_score(reaccum.contraction_ratio, 1.05, 0.65, 6.0)
        s1 = _clip(trend_pts + tight_pts + contract_pts, 0.0, config.weight_base_structure)
    elif not base.found:
        s1 = 2.0
    else:
        dur_pts = {40: 3.0, 60: 4.5, 90: 5.5, 120: 6.0}.get(base.window_size, 4.0)
        contain_pts = _linear_score(base.containment_ratio, 0.72, 0.94, 5.0)
        width_pts = 4.0 if base.base_width_pct <= 24.0 else _linear_score(base.base_width_pct, 38.0, 24.0, 4.0)
        vol_contract_pts = _linear_score(base.volatility_contraction, 1.15, 0.72, 5.0)
        s1 = dur_pts + contain_pts + width_pts + vol_contract_pts
        if base.stage4_downtrend_warning:
            s1 = max(0.0, s1 - 6.0)
        s1 = _clip(s1, 0.0, config.weight_base_structure)

    # 2. Sự suy yếu áp lực bán & an toàn Phân phối Phần 3 (/20)
    clean_risk_pts = _clip(
        6.0 - 0.08 * (0.5 * risk.breakdown_risk_score + 0.5 * risk.distribution_risk_score), 0.0, 6.0
    )
    if is_part2:
        assert reaccum is not None
        pb_dryup_pts = _linear_score(reaccum.pullback_dn_vol_ratio, 1.10, 0.58, 12.8)
        s2 = _clip(pb_dryup_pts + clean_risk_pts, 0.0, config.weight_selling_weakness)
    elif not base.found:
        s2 = _clip(2.0 + clean_risk_pts * 0.5, 0.0, config.weight_selling_weakness)
    else:
        dn_vol_pts = _linear_score(base.down_vol_contraction, 1.25, 0.68, 8.0)
        dryup_pts = _linear_score(float(wyckoff.phase_c.supply_dryup_days), 0.0, 3.0, 6.0)
        s2 = _clip(dn_vol_pts + dryup_pts + clean_risk_pts, 0.0, config.weight_selling_weakness)

    # 3. Hành vi khối lượng & cung cầu (/15)
    if is_part2:
        assert reaccum is not None
        win_start = reaccum.start_idx
        up_dn_pts = _linear_score(reaccum.reclaim_vol_ratio / max(reaccum.pullback_dn_vol_ratio, 0.35), 0.90, 1.75, 6.0)
    else:
        win_start = base.start_idx if base.found else max(0, idx - 20)
        up_dn_pts = _linear_score(base.up_down_vol_ratio_late, 0.85, 1.45, 6.0) if base.found else 1.5

    obv_pts = 0.0
    if idx - win_start >= 10:
        obv_slice = feat.obv[win_start : idx + 1]
        adl_slice = feat.adl[win_start : idx + 1]
        obv_span = np.max(obv_slice) - np.min(obv_slice)
        obv_pos = (obv_slice[-1] - np.min(obv_slice)) / obv_span if obv_span > 1e-9 else 0.5
        adl_up = 1.0 if adl_slice[-1] > adl_slice[0] else 0.0
        obv_pts = _clip(obv_pos * 3.5 + adl_up * 1.5, 0.0, 5.0)

    lb20 = min(20, idx + 1)
    f_net20 = float(np.sum(feat.foreign_net_val[idx - lb20 + 1 : idx + 1]))
    p_net20 = float(np.sum(feat.prop_net_val[idx - lb20 + 1 : idx + 1]))
    tot_val20 = max(float(np.sum(feat.value[idx - lb20 + 1 : idx + 1])), 1.0)
    inst_ratio = (f_net20 + p_net20) / tot_val20
    flow_pts = _clip(2.0 + inst_ratio * 20.0, 0.5, 4.0)
    s3 = _clip(up_dn_pts + obv_pts + flow_pts, 0.0, config.weight_volume_supply_demand)

    # 4. Cấu trúc đáy cao dần & vị trí gần kháng cự (/15)
    dist_r = float(reaccum.dist_to_resistance_pct) if is_part2 else float(base.dist_to_resistance_pct)
    if is_part2:
        hl_pts = 4.5 if p2_phase in ("Phase C (Re-Accum)", "Phase D (Re-Accum)") else 2.5
    else:
        hl_pts = 5.0 if (wyckoff.phase_c.higher_low_detected or wyckoff.phase_d.higher_lows_structure) else 1.0
    if -1.0 <= dist_r <= 5.5:
        prox_pts = 6.0
    elif 5.5 < dist_r <= 13.0:
        prox_pts = _linear_score(dist_r, 13.0, 5.5, 6.0)
    elif -4.0 <= dist_r < -1.0:
        prox_pts = 4.0
    elif dist_r < -4.0:
        prox_pts = max(0.5, 4.0 - abs(dist_r + 4.0) * 0.5)
    else:
        prox_pts = 0.0

    ma20 = float(feat.ma20[idx]) if not np.isnan(feat.ma20[idx]) else c_now
    ma50 = float(feat.ma50[idx]) if not np.isnan(feat.ma50[idx]) else c_now
    ma_pts = (2.0 if c_now > ma20 else 0.0) + (1.5 if c_now > ma50 else 0.0)
    if (is_part2 and p2_phase != "Phase E (Re-Accum)") or wyckoff.phase_d.ma_bullish_alignment:
        ma_pts += 0.5
    s4 = _clip(hl_pts + prox_pts + ma_pts, 0.0, config.weight_higher_low_proximity)

    # 5. Sức mạnh tương đối so với VN-Index và ngành (/10)
    rs20 = float(feat.rs_ret_20[idx]) * 100.0 if not np.isnan(feat.rs_ret_20[idx]) else 0.0
    rs_pts = _linear_score(rs20, -4.0, 6.0, 4.0)
    resilience_pts = _linear_score(risk.down_market_resilience, -0.3, 0.6, 3.0)
    sector_pts = 1.5
    if market_ctx is not None and sector in market_ctx.sector_stats and idx >= 20:
        stock_ret20 = (c_now / feat.close[idx - 20] - 1.0) * 100.0 if feat.close[idx - 20] > 0 else 0.0
        sec_stat = market_ctx.sector_stats[sector]
        excess_sec = stock_ret20 - sec_stat.avg_ret_20d
        sector_pts = _linear_score(excess_sec, -4.0, 5.0, 3.0)
    s5 = _clip(rs_pts + resilience_pts + sector_pts, 0.0, config.weight_relative_strength)

    # 6. Dấu hiệu kích hoạt theo từng Phase (/10)
    if is_part2:
        assert reaccum is not None
        if p2_phase == "Phase D (Re-Accum)":
            reclaim_pts = _linear_score(reaccum.reclaim_vol_ratio, 0.90, 1.60, 5.0)
            setup_pts = 3.0 if (reaccum.pattern_type == "MA20_PULLBACK" or reaccum.contraction_ratio <= 0.85) else 2.0
            close_pts = 2.0 if feat.close_pos[idx] >= 0.60 else (1.0 if feat.close_pos[idx] >= 0.45 else 0.0)
            s6 = _clip(reclaim_pts + setup_pts + close_pts, 0.0, config.weight_sos_lps_breakout)
        elif p2_phase == "Phase C (Re-Accum)":
            dry_pts = _linear_score(reaccum.pullback_dn_vol_ratio, 0.95, 0.55, 3.0)
            s6 = _clip(2.5 + dry_pts, 0.0, 5.5)
        elif p2_phase == "Phase B (Re-Accum)":
            s6 = 2.0
        elif p2_phase == "Phase A (Re-Accum)":
            s6 = 0.5
        else:
            s6 = 4.0 if reaccum.reaccum_substatus == "E_REACCUM_EXTENDED" else 0.0
    else:
        sos_pts = 3.5 if wyckoff.phase_d.sos_detected else 0.0
        lps_pts = 3.0 if wyckoff.phase_d.lps_detected else 0.0
        spring_pts = 2.0 if (wyckoff.phase_c.spring_detected and wyckoff.phase_c.post_spring_test_ok) else (
            1.0 if wyckoff.phase_c.spring_detected else 0.0
        )
        absorb_pts = 1.5 if wyckoff.phase_d.resistance_absorption else (0.7 if base.resistance_tests >= 2 else 0.0)
        s6 = _clip(sos_pts + lps_pts + spring_pts + absorb_pts, 0.0, config.weight_sos_lps_breakout)

    # 7. Thanh khoản & tỷ lệ R/R (/10)
    adtv_bn = risk.adtv20_vnd / 1e9
    if not risk.liquidity_ok:
        liq_pts = 0.0
    elif adtv_bn >= 20.0:
        liq_pts = 5.0
    elif adtv_bn >= 10.0:
        liq_pts = 4.3
    elif adtv_bn >= 5.0:
        liq_pts = 3.5
    else:
        liq_pts = _linear_score(adtv_bn, 2.0, 5.0, 3.5)

    rr_pts = _linear_score(risk.expected_rr, 1.0, 2.5, 5.0)
    s7 = _clip(liq_pts + rr_pts, 0.0, config.weight_liquidity_rr)

    raw_total = s1 + s2 + s3 + s4 + s5 + s6 + s7
    rr_penalty = 6.0 if (risk.expected_rr < 0.90 and not is_part2 and wyckoff.phase_e.status == "NONE") else 0.0

    part3_penalty = 0.0
    if part3 is not None and part3.dist_score >= 48.0:
        part3_penalty = (part3.dist_score - 44.0) * 0.45

    total = _clip(raw_total - risk.market_context_penalty - rr_penalty - part3_penalty, 0.0, 100.0)

    # Apply strict Phase-maturity score ceilings across Part 1, Part 2, Part 3
    if wyckoff.stage_label == LABEL_P3_E or (part3 is not None and part3.has_distribution and p3_phase == "Phase E (Dist)"):
        total = min(total, 30.0)
    elif wyckoff.stage_label == LABEL_P3_D or (part3 is not None and part3.has_distribution and p3_phase == "Phase D (Dist)"):
        total = min(total, 36.0)
    elif is_bearish_invalid_wyckoff(wyckoff):
        total = min(total, 42.0)
    elif wyckoff.stage_label == LABEL_P3_B:
        total = min(total, 62.0)
    elif risk.disqualified:
        total = min(total, 48.0)
    elif is_part2:
        assert reaccum is not None
        if p2_phase == "Phase A (Re-Accum)":
            total = min(total, 60.0)
        elif p2_phase == "Phase B (Re-Accum)":
            total = min(total, 68.0)
        elif p2_phase == "Phase C (Re-Accum)":
            total = min(total, 76.0)
        elif p2_phase == "Phase E (Re-Accum)":
            total = min(total, 42.0 if reaccum.reaccum_substatus == "E_REACCUM_FAILED" else 58.0)
    elif wyckoff.phase_e.status == "E_CONFIRMED_EXTENDED":
        total = min(total, 58.0)

    if total >= 80.0:
        band = "80-100: Ứng viên tích lũy cuối nền mạnh"
    elif total >= 65.0:
        band = "65-79: Ứng viên tiềm năng (theo dõi)"
    elif total >= 50.0:
        band = "50-64: Chưa đủ bằng chứng"
    else:
        band = "<50: Loại khỏi danh sách ưu tiên"

    if wyckoff.current_phase in ("Phase C (Dist)", "Phase D (Dist)", "Phase E (Dist)") or (part3 is not None and part3.has_distribution):
        bo_conf = 5.0
    elif wyckoff.current_phase == "Phase B (Dist)":
        bo_conf = 20.0
    elif is_part2:
        assert reaccum is not None
        if p2_phase == "Phase D (Re-Accum)":
            bo_conf = 75.0 if dist_r <= 2.5 and reaccum.reclaim_vol_ratio >= 1.15 else 65.0
        elif p2_phase == "Phase C (Re-Accum)":
            bo_conf = 45.0
        elif p2_phase == "Phase B (Re-Accum)":
            bo_conf = 25.0
        elif p2_phase == "Phase E (Re-Accum)":
            bo_conf = 90.0 if reaccum.reaccum_substatus == "E_REACCUM_EXTENDED" else 10.0
        else:
            bo_conf = 15.0
    elif wyckoff.phase_e.status == "E_CONFIRMED_EXTENDED":
        bo_conf = 95.0
    elif wyckoff.phase_e.status == "E_EARLY_BREAKOUT":
        bo_conf = 80.0 if wyckoff.phase_e.breakout_vol_ratio >= 1.25 else 55.0
    elif wyckoff.phase_e.status == "E_FAILED_BREAKOUT":
        bo_conf = 10.0
    else:
        bo_conf = 15.0 + (20.0 if wyckoff.phase_d.sos_detected else 0.0) + (
            15.0 if wyckoff.phase_d.lps_detected else 0.0
        ) + (15.0 if dist_r <= 3.5 else 0.0)

    if wyckoff.current_phase in ("Phase C (Dist)", "Phase D (Dist)", "Phase E (Dist)") or (part3 is not None and part3.has_distribution):
        bucket = f"Phân phối đỉnh {p3_phase} (P3) — Cấm mua / Rủi ro đảo chiều"
    elif wyckoff.current_phase == "Phase B (Dist)":
        bucket = "Nghi ngờ Phân phối đỉnh P3 Phase B — Hạn chế mua mới"
    elif risk.disqualified or is_bearish_invalid_wyckoff(wyckoff) or total < 50.0:
        bucket = "Loại / Chưa đạt điều kiện"
    elif is_part2:
        if p2_phase == "Phase D (Re-Accum)" and -1.5 <= dist_r <= 6.5 and risk.expected_rr >= 1.5:
            bucket = "Tái tích lũy P2 Phase D — Đủ điều kiện mua Uptrend"
        elif p2_phase == "Phase C (Re-Accum)":
            bucket = "Tái tích lũy P2 Phase C — Đang test cung/MA20 (Chờ bật tăng)"
        elif p2_phase in ("Phase A (Re-Accum)", "Phase B (Re-Accum)"):
            bucket = f"Tái tích lũy {p2_phase} — Chờ xây xong nền"
        else:
            bucket = "Tái tích lũy P2 Phase E — Đã vượt xa điểm mua"
    elif wyckoff.phase_e.status == "E_CONFIRMED_EXTENDED" or dist_r < -4.5:
        bucket = "Mã đã tăng quá xa và không còn điểm vào hấp dẫn"
    elif wyckoff.phase_e.status == "E_EARLY_BREAKOUT":
        if wyckoff.phase_e.breakout_vol_ratio >= 1.25:
            bucket = "Mã đang breakout sớm (kiểm tra retest/giữ trên đỉnh nền)"
        else:
            bucket = "Mã chỉ nên mua khi vượt kháng cự có xác nhận"
    elif wyckoff.is_pre_breakout and -1.0 <= dist_r <= 4.5 and risk.expected_rr >= 1.5 and (
        wyckoff.phase_d.sos_detected or wyckoff.phase_d.lps_detected or wyckoff.phase_c.spring_detected
    ):
        if market_ctx is not None and market_ctx.vnindex_regime == "DOWNTREND" and not wyckoff.phase_d.lps_detected:
            bucket = "Mã chỉ nên mua khi vượt kháng cự có xác nhận"
        else:
            bucket = "Mã đáng theo dõi ngay"
    elif wyckoff.is_pre_breakout and dist_r <= 8.0 and risk.expected_rr >= 1.3:
        bucket = "Mã chỉ nên mua khi vượt kháng cự có xác nhận"
    else:
        bucket = "Mã chờ kiểm tra lại hỗ trợ"

    bu_ratio = np.nan
    if meta is not None and not np.isnan(meta.ssi_bu_vol) and not np.isnan(meta.ssi_sd_vol):
        denom = meta.ssi_bu_vol + meta.ssi_sd_vol
        if denom > 0:
            bu_ratio = round(meta.ssi_bu_vol / denom * 100.0, 1)

    return StockScoreResult(
        code=code, sector=sector, date=str(feat.dates[idx]), close=round(c_now, 2), raw_close=round(rc_now, 2),
        score_total=round(total, 1), score_base_structure=round(s1, 1), score_selling_weakness=round(s2, 1),
        score_volume_supply_demand=round(s3, 1), score_hl_and_proximity=round(s4, 1),
        score_relative_strength=round(s5, 1), score_sos_lps_breakout=round(s6, 1), score_liquidity_rr=round(s7, 1),
        score_band=band, current_phase=wyckoff.current_phase, stage_label=wyckoff.stage_label,
        phase_confidence=wyckoff.phase_confidence, is_pre_breakout=wyckoff.is_pre_breakout,
        breakdown_risk_score=risk.breakdown_risk_score, distribution_risk_score=risk.distribution_risk_score,
        proximity_to_resistance_pct=round(dist_r, 2), breakout_confirmation_pct=round(bo_conf, 1),
        expected_rr=risk.expected_rr, action_bucket=bucket, vol_ratio20=round(float(feat.vol_ratio20[idx]), 2),
        adtv20_bn=round(adtv_bn, 2), foreign_net_20d_bn=round(f_net20 / 1e9, 2),
        prop_net_20d_bn=round(p_net20 / 1e9, 2), ssi_bu_ratio_latest=bu_ratio,
    )
