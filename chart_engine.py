"""Chart data and Wyckoff Part 1, Part 2 (Re-Accum), & Part 3 (Dist) Phase A-E extractor for web visualization."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np

from accumulation_detector import BaseStructure
from cycle_and_phase_classifier import (
    CANONICAL_PHASES,
    CYCLE_STAGE_4,
    STAGE_PHASE_GUIDE,
    CycleClassification,
    build_stage_phase_cards,
)
from data_cleaning import StockMetadata
from indicator_engine import MarketContext, StockFeatureSeries
from phase_classifier import WyckoffClassification
from risk_engine import RiskAssessment
from scoring_engine import StockScoreResult


# Canonical 5-Phase visual palette shared across all 4 Wyckoff Stages
PHASE_COLORS = {
    "Pre-Base": {"bg": "rgba(148, 163, 184, 0.06)", "border": "#64748b", "label": "Xu hướng trước nền"},
    "Phase A": {"bg": "rgba(244, 63, 94, 0.11)", "border": "#f43f5e", "label": "Phase A: Khởi tạo / Chặn đà"},
    "Phase B": {"bg": "rgba(59, 130, 246, 0.10)", "border": "#3b82f6", "label": "Phase B: Xây vùng / Hấp thụ"},
    "Phase C": {"bg": "rgba(245, 158, 11, 0.13)", "border": "#f59e0b", "label": "Phase C: Kiểm tra cung-cầu / Bẫy"},
    "Phase D": {"bg": "rgba(16, 185, 129, 0.14)", "border": "#10b981", "label": "Phase D: Phe chủ đạo thắng thế"},
    "Phase E": {"bg": "rgba(6, 182, 212, 0.15)", "border": "#06b6d4", "label": "Phase E: Thoát nền / Chuyển pha"},
    "Phase E (Failed)": {"bg": "rgba(239, 68, 68, 0.16)", "border": "#ef4444", "label": "Phase E: Thất bại / Phá vỡ"},
}


def _find_date_idx(feat: StockFeatureSeries, date_str: str) -> Optional[int]:
    if not date_str:
        return None
    return feat.date_to_idx.get(date_str)


def _build_stage_rubric(
    cycle_cls: Optional[CycleClassification],
    score: StockScoreResult,
    risk: RiskAssessment,
    wyckoff: WyckoffClassification,
    base: BaseStructure,
) -> Optional[Dict[str, Any]]:
    """Return the active Stage's official 100-point rubric (Bộ 1..Bộ 4) + mandatory sub-indicators."""
    if cycle_cls is None:
        return None
    s_num = cycle_cls.cycle_stage_num
    if s_num == 2:
        mk = cycle_cls.markup
        return {
            "stage_num": 2,
            "rubric_title": "Bộ 2 — Thang 100 điểm Đẩy giá & Tái tích lũy (GĐ 2)",
            "is_risk_rubric": False,
            "total": mk.score_total,
            "band": mk.score_band,
            "target_group": "CONTINUATION / PULLBACK ENTRY" if mk.is_continuation else mk.markup_label,
            "exhaustion_score": None,
            "bars": [
                {"label": "Cấu trúc HH/HL & đồng thuận MA", "val": mk.score_trend_20, "max": 20},
                {"label": "Chất lượng Tái tích lũy / nhịp chỉnh", "val": mk.score_quality_20, "max": 20},
                {"label": "Hành vi khối lượng & cung cầu", "val": mk.score_volume_15, "max": 15},
                {"label": "Độ mở rộng giá & vị trí điểm vào", "val": mk.score_extension_15, "max": 15},
                {"label": "Sức mạnh tương đối (RS Rank 20/60p)", "val": mk.score_rs_15, "max": 15},
                {"label": "Thanh khoản & Tỷ lệ R:R tiếp diễn", "val": mk.score_liq_rr_15, "max": 15},
            ],
            "sub_metrics": [
                {"label": "Mở rộng vs MA20", "value": f"{mk.ext_ma20_pct:+.1f}%", "warn": mk.ext_ma20_pct >= 12.0},
                {"label": "Climax Risk (Nước rút)", "value": f"{mk.climax_risk:.0f}/100", "warn": mk.climax_risk >= 50.0},
                {"label": "Chặn lãi động", "value": f"{mk.trailing_stop:.2f}", "warn": False},
            ],
            "cross_check": f"Đối chiếu Tái tích lũy vs Phân phối: {mk.dist_days_20}p phân phối/20p • KL chỉnh/đẩy {mk.pullback_vol_contraction:.2f}x",
            "false_signal_warnings": list(mk.false_signal_flags),
        }
    if s_num == 3:
        d3 = cycle_cls.distribution_v4
        return {
            "stage_num": 3,
            "rubric_title": "Bộ 3 — Thang 100 điểm Rủi ro Phân phối (GĐ 3)",
            "is_risk_rubric": True,
            "total": d3.risk_score,
            "band": d3.risk_band,
            "target_group": "CẢNH BÁO PRE-BREAKDOWN" if d3.is_pre_breakdown else d3.dist_label,
            "exhaustion_score": None,
            "bars": [
                {"label": "Bối cảnh tăng trước & hộp đỉnh lỏng", "val": d3.score_context_20, "max": 20},
                {"label": "Cường độ cung & phiên phân phối", "val": d3.score_supply_20, "max": 20},
                {"label": "Mất cân đối KL Giảm / Tăng", "val": d3.score_vol_imb_15, "max": 15},
                {"label": "Đỉnh thấp dần (LH) & ép sát đáy hộp", "val": d3.score_lh_press_15, "max": 15},
                {"label": "Suy yếu sức mạnh tương đối (RS)", "val": d3.score_rs_10, "max": 10},
                {"label": "Dấu hiệu UT/UTAD, SOW & LPSY", "val": d3.score_utad_sow_10, "max": 10},
                {"label": "Áp lực dòng tiền lớn & trượt giá", "val": d3.score_flow_liq_10, "max": 10},
            ],
            "sub_metrics": [
                {"label": "Độ tin cậy Phase", "value": f"{d3.phase_confidence:.0f}%", "warn": False},
                {"label": "Trùng Tái tích lũy", "value": f"{d3.reaccum_overlap_pct:.0f}%", "warn": d3.reaccum_overlap_pct >= 65.0},
                {"label": "Ngưỡng gãy nền", "value": f"{d3.breakdown_trigger:.2f}", "warn": True},
            ],
            "cross_check": f"Đối chiếu Phân phối vs Tái tích lũy: Overlap {d3.reaccum_overlap_pct:.0f}% • KL Giảm/Tăng {d3.down_up_vol_ratio:.2f}x",
            "false_signal_warnings": list(d3.false_signal_notes),
        }
    if s_num == 4:
        md = cycle_cls.markdown
        return {
            "stage_num": 4,
            "rubric_title": "Bộ 4 — Thang 100 điểm Rủi ro Đè giá & Bẫy hồi (GĐ 4)",
            "is_risk_rubric": True,
            "total": md.risk_score,
            "band": md.risk_band,
            "target_group": "WATCHLIST CHUYỂN GIAO (KIỆT SỨC >=70)" if md.group_type == "LATE_MARKDOWN_WATCHLIST" else "BLACKLIST / TRÁNH BẮT ĐÁY",
            "exhaustion_score": md.exhaustion_score,
            "bars": [
                {"label": "Cấu trúc LH/LL & độ dốc MA giảm", "val": md.score_lh_ll_20, "max": 20},
                {"label": "Cường độ bán & phiên giảm >4% / sàn", "val": md.score_sell_bars_20, "max": 20},
                {"label": "Tái phân phối & từ chối tại MA20/50", "val": md.score_redist_15, "max": 15},
                {"label": "Độ yếu tương đối (20% RS yếu nhất)", "val": md.score_rs_weak_15, "max": 15},
                {"label": "Rủi ro thanh khoản & bán ròng ngoại", "val": md.score_liq_flow_15, "max": 15},
                {"label": "Mức độ thiếu vắng tín hiệu tạo đáy", "val": md.score_no_bottom_15, "max": 15},
            ],
            "sub_metrics": [
                {"label": "Kiệt sức bán (Exhaustion)", "value": f"{md.exhaustion_score:.1f}/100", "warn": md.exhaustion_score < 70.0},
                {"label": "Kháng cự bẫy hồi", "value": f"{md.bounce_trap_resistance:.2f}", "warn": True},
                {"label": "Hủy xu hướng giảm", "value": f">{md.invalidation_price:.2f}", "warn": False},
            ],
            "cross_check": "Đối chiếu Đè giá vs Chỉnh Uptrend: Đã gãy cấu trúc MA50/100 dốc âm" if md.active else "Giữ trên MA100/200 hướng lên — chỉ là nhịp chỉnh",
            "false_signal_warnings": list(md.false_signal_notes),
        }
    return {
        "stage_num": 1,
        "rubric_title": "Bộ 1 — Thang 100 điểm Tích lũy (GĐ 1)",
        "is_risk_rubric": False,
        "total": score.score_total,
        "band": score.score_band,
        "target_group": "NHÓM PRE-BREAKOUT" if wyckoff.is_pre_breakout else wyckoff.stage_label,
        "exhaustion_score": None,
        "bars": [
            {"label": "Cấu trúc nền & thời gian tích lũy", "val": score.score_base_structure, "max": 20},
            {"label": "Sự suy yếu của áp lực bán", "val": score.score_selling_weakness, "max": 20},
            {"label": "Hành vi khối lượng & cung cầu", "val": score.score_volume_supply_demand, "max": 15},
            {"label": "Đáy cao dần & vị trí sát kháng cự", "val": score.score_hl_and_proximity, "max": 15},
            {"label": "Sức mạnh tương đối (RS vs VNI & ngành)", "val": score.score_relative_strength, "max": 10},
            {"label": "Dấu hiệu SOS, LPS & khả năng breakout", "val": score.score_sos_lps_breakout, "max": 10},
            {"label": "Thanh khoản & Tỷ lệ Lợi nhuận/Rủi ro", "val": score.score_liquidity_rr, "max": 10},
        ],
        "sub_metrics": [
            {"label": "Độ tin cậy Phase", "value": f"{wyckoff.phase_confidence:.0f}%", "warn": False},
            {"label": "Rủi ro gãy nền", "value": f"{risk.breakdown_risk_score:.0f}/100", "warn": risk.breakdown_risk_score >= 45.0},
            {"label": "Rủi ro phân phối", "value": f"{risk.distribution_risk_score:.0f}/100", "warn": risk.distribution_risk_score >= 45.0},
        ],
        "cross_check": "Tách biệt với cổ phiếu yếu đi ngang trong xu hướng giảm (trên/vá MA50-200)" if not base.stage4_downtrend_warning else "Cảnh báo: Đi ngang dưới MA200 dốc xuống (Stage 4)",
        "false_signal_warnings": list(risk.warnings) + list(risk.disqualify_reasons),
    }


def _add_segment(
    segs: List[Dict[str, Any]],
    feat: StockFeatureSeries,
    key: str,
    s_i: int,
    e_i: int,
    stage_num: int = 1,
    custom_title: Optional[str] = None,
) -> None:
    if e_i < s_i or s_i < 0 or e_i >= len(feat.dates):
        return
    if segs:
        prev_end = _find_date_idx(feat, segs[-1]["endDate"])
        if prev_end is not None and s_i <= prev_end:
            s_i = prev_end + 1
    if e_i < s_i:
        return
    style = PHASE_COLORS.get(key, PHASE_COLORS["Pre-Base"])
    guide = STAGE_PHASE_GUIDE.get(stage_num, STAGE_PHASE_GUIDE[1])
    if custom_title:
        title = custom_title
    elif key in guide:
        title = f"{key}: {guide[key][0]}"
    else:
        title = style["label"]
    segs.append({
        "phase": key,
        "title": title,
        "startDate": str(feat.dates[s_i]),
        "endDate": str(feat.dates[e_i]),
        "bg": style["bg"],
        "border": style["border"],
        "label": title,
    })


def build_wyckoff_chart_payload(
    feat: StockFeatureSeries,
    meta: StockMetadata,
    base: BaseStructure,
    wyckoff: WyckoffClassification,
    risk: RiskAssessment,
    score: StockScoreResult,
    market_ctx: MarketContext,
    idx: int,
    lookback_bars: int = 260,
    cycle_cls: Optional[CycleClassification] = None,
) -> Dict[str, Any]:
    """Build OHLCV, MA, RS, flows, phase segments (Stages 1-4), and Wyckoff event markers for charting."""
    reaccum = getattr(wyckoff, "reaccum", None)
    part3 = getattr(wyckoff, "part3_dist", None)
    if cycle_cls is not None:
        stage_num = cycle_cls.cycle_stage_num
        part_mode = f"PART{stage_num}"
        is_p2_active = stage_num == 2
        is_p3_active = stage_num == 3
        is_s4_active = stage_num == 4
    else:
        is_p2_active = bool(wyckoff.current_phase.endswith("(Re-Accum)") and reaccum is not None and reaccum.found)
        is_p3_active = bool(wyckoff.current_phase.endswith("(Dist)") and part3 is not None and part3.dist_phase != "NONE")
        is_s4_active = False
        stage_num = 3 if is_p3_active else (2 if is_p2_active else 1)
        part_mode = f"PART{stage_num}"

    start_view = max(0, idx - lookback_bars + 1)
    if base.found and not is_p2_active:
        start_view = min(start_view, max(0, base.start_idx - 45))
    elif is_p2_active and reaccum is not None:
        start_view = min(start_view, max(0, reaccum.start_idx - 45))

    candles: List[Dict[str, Any]] = []
    volumes: List[Dict[str, Any]] = []
    ma20_pts: List[Dict[str, Any]] = []
    ma50_pts: List[Dict[str, Any]] = []
    ma200_pts: List[Dict[str, Any]] = []
    vol_ma20_pts: List[Dict[str, Any]] = []
    rs_pts: List[Dict[str, Any]] = []
    flow_pts: List[Dict[str, Any]] = []

    rs_base = float(feat.rs_line[start_view]) if not np.isnan(feat.rs_line[start_view]) and feat.rs_line[start_view] > 0 else 1.0

    for i in range(start_view, idx + 1):
        d = str(feat.dates[i])
        o, h, l, c = float(feat.open[i]), float(feat.high[i]), float(feat.low[i]), float(feat.close[i])
        vol = float(feat.volume[i])
        is_up = c >= o

        candles.append({
            "time": d,
            "open": round(o, 2),
            "high": round(h, 2),
            "low": round(l, 2),
            "close": round(c, 2),
            "raw_close": round(float(feat.raw_close[i]), 2),
            "pct_change": round(float(feat.ret[i] * 100.0), 2),
        })
        volumes.append({
            "time": d,
            "value": round(vol, 0),
            "color": "rgba(16, 185, 129, 0.55)" if is_up else "rgba(239, 68, 68, 0.55)",
        })
        if not np.isnan(feat.ma20[i]):
            ma20_pts.append({"time": d, "value": round(float(feat.ma20[i]), 2)})
        if not np.isnan(feat.ma50[i]):
            ma50_pts.append({"time": d, "value": round(float(feat.ma50[i]), 2)})
        if not np.isnan(feat.ma200[i]):
            ma200_pts.append({"time": d, "value": round(float(feat.ma200[i]), 2)})
        if not np.isnan(feat.vol_ma20[i]):
            vol_ma20_pts.append({"time": d, "value": round(float(feat.vol_ma20[i]), 0)})
        if not np.isnan(feat.rs_line[i]):
            rs_pts.append({"time": d, "value": round(float(feat.rs_line[i] / rs_base * 100.0), 2)})

        f_bn = float(feat.foreign_net_val[i] / 1e9)
        p_bn = float(feat.prop_net_val[i] / 1e9)
        net_bn = f_bn + p_bn
        flow_pts.append({
            "time": d,
            "foreign": round(f_bn, 3),
            "prop": round(p_bn, 3),
            "value": round(net_bn, 3),
            "color": "rgba(6, 182, 212, 0.75)" if net_bn >= 0 else "rgba(249, 115, 22, 0.75)",
        })

    markers_by_time: Dict[str, Dict[str, Any]] = {}
    phase_segments: List[Dict[str, Any]] = []

    def _put_marker(m: Dict[str, Any]) -> None:
        markers_by_time[m["time"]] = m

    # Build uniform Phase A-E segments & markers for active Stage (1..4)
    if part_mode == "PART3":
        d3_obj = cycle_cls.distribution_v4 if cycle_cls is not None else part3
        box_w = getattr(d3_obj, "box_window", 32) or 32
        p3_start = max(start_view, idx - min(box_w, 45))
        if p3_start > start_view:
            _add_segment(phase_segments, feat, "Pre-Base", start_view, p3_start - 1, stage_num=3)

        cur_ph = (
            cycle_cls.cycle_phase
            if cycle_cls is not None and cycle_cls.cycle_phase in CANONICAL_PHASES
            else (part3.dist_phase.replace(" (Dist)", "") if part3 is not None and part3.dist_phase != "NONE" else "Phase A")
        )
        cur_idx_ph = CANONICAL_PHASES.index(cur_ph) if cur_ph in CANONICAL_PHASES else 0
        span = max(3, idx - p3_start + 1)
        cuts = [
            p3_start,
            min(idx, p3_start + max(2, int(span * 0.28))),
            min(idx, p3_start + max(4, int(span * 0.56))),
            min(idx, p3_start + max(6, int(span * 0.78))),
            min(idx, max(p3_start + 7, idx - 2)),
        ]
        for k_i in range(cur_idx_ph + 1):
            s_k = cuts[k_i]
            e_k = (cuts[k_i + 1] - 1) if (k_i < cur_idx_ph) else idx
            _add_segment(phase_segments, feat, CANONICAL_PHASES[k_i], s_k, e_k, stage_num=3)

    elif part_mode == "PART2":
        p2_start = max(start_view, reaccum.start_idx if (reaccum is not None and reaccum.found) else max(start_view, idx - 35))
        if p2_start > start_view:
            _add_segment(phase_segments, feat, "Pre-Base", start_view, p2_start - 1, stage_num=2)
        raw_p2 = (
            cycle_cls.cycle_phase
            if cycle_cls is not None and cycle_cls.cycle_phase in CANONICAL_PHASES
            else wyckoff.current_phase.replace(" (Re-Accum)", "")
        )
        cur_ph = raw_p2 if raw_p2 in CANONICAL_PHASES else "Phase B"
        cur_idx_ph = CANONICAL_PHASES.index(cur_ph)
        span = max(3, idx - p2_start + 1)
        cuts = [
            p2_start,
            min(idx, p2_start + max(2, int(span * 0.22))),
            min(idx, p2_start + max(4, int(span * 0.62))),
            min(idx, p2_start + max(6, int(span * 0.85))),
            min(idx, max(p2_start + 7, idx - 2)),
        ]
        for k_i in range(cur_idx_ph + 1):
            s_k = cuts[k_i]
            e_k = (cuts[k_i + 1] - 1) if (k_i < cur_idx_ph) else idx
            _add_segment(phase_segments, feat, CANONICAL_PHASES[k_i], s_k, e_k, stage_num=2)

        if reaccum is not None and reaccum.found:
            low_rel = int(np.argmin(feat.low[max(p2_start, idx - 6) : idx + 1]))
            low_i = max(p2_start, idx - 6) + low_rel
            _put_marker({
                "time": str(feat.dates[low_i]),
                "position": "belowBar",
                "color": "#f59e0b",
                "shape": "arrowUp",
                "text": "TEST CUNG" if reaccum.pattern_type == "MA20_PULLBACK" else "SPRING",
                "price": round(float(feat.low[low_i]), 2),
            })
        if cur_ph in ("Phase D", "Phase E"):
            _put_marker({
                "time": str(feat.dates[idx]),
                "position": "aboveBar",
                "color": "#10b981" if cur_ph == "Phase D" else "#06b6d4",
                "shape": "arrowUp",
                "text": "SOS" if cur_ph == "Phase D" else "CLIMAX?",
                "price": round(float(feat.high[idx]), 2),
            })

    elif part_mode == "PART4":
        assert cycle_cls is not None
        md4 = cycle_cls.markdown
        s4_start = max(start_view, idx - 35)
        if s4_start > start_view:
            _add_segment(phase_segments, feat, "Pre-Base", start_view, s4_start - 1, stage_num=4)
        cur_ph = cycle_cls.cycle_phase if cycle_cls.cycle_phase in CANONICAL_PHASES else "Phase D"
        cur_idx_ph = CANONICAL_PHASES.index(cur_ph)
        span = max(3, idx - s4_start + 1)
        cuts = [
            s4_start,
            min(idx, s4_start + max(2, int(span * 0.22))),
            min(idx, s4_start + max(4, int(span * 0.45))),
            min(idx, s4_start + max(6, int(span * 0.65))),
            min(idx, max(s4_start + 7, idx - 3)),
        ]
        for k_i in range(cur_idx_ph + 1):
            s_k = cuts[k_i]
            e_k = (cuts[k_i + 1] - 1) if (k_i < cur_idx_ph) else idx
            _add_segment(phase_segments, feat, CANONICAL_PHASES[k_i], s_k, e_k, stage_num=4)
        _put_marker({
            "time": str(feat.dates[idx]),
            "position": "belowBar" if cur_ph == "Phase E" else "aboveBar",
            "color": "#06b6d4" if cur_ph == "Phase E" else "#f43f5e",
            "shape": "arrowUp" if cur_ph == "Phase E" else "arrowDown",
            "text": "KIET SUC?" if cur_ph == "Phase E" else ("BAY HOI" if cur_ph in ("Phase B", "Phase C") else "DE GIA"),
            "price": round(float(feat.low[idx] if cur_ph == "Phase E" else feat.high[idx]), 2),
        })

    elif base.found:
        b_start = max(start_view, base.start_idx)
        search_a_start = max(start_view, b_start - 10)
        search_a_end = min(idx + 1, b_start + max(18, int(base.window_size * 0.42)))
        l_sl = feat.low[search_a_start:search_a_end]
        vr_sl = feat.vol_ratio20[search_a_start:search_a_end]
        cp_sl = feat.close_pos[search_a_start:search_a_end]

        sc_rel = int(np.argmin(l_sl)) if len(l_sl) else 0
        best_sc = -1.0
        for j in range(len(l_sl)):
            if l_sl[j] <= base.support_level * 1.03 and vr_sl[j] >= 1.35 and cp_sl[j] >= 0.35:
                sc_score = float(vr_sl[j] * (0.5 + cp_sl[j]))
                if sc_score > best_sc:
                    best_sc = sc_score
                    sc_rel = j
        sc_idx = search_a_start + sc_rel
        _put_marker({
            "time": str(feat.dates[sc_idx]),
            "position": "belowBar",
            "color": "#f43f5e",
            "shape": "arrowUp",
            "text": "SC" if wyckoff.phase_a.has_ps_or_sc else "PS/Low",
            "price": round(float(feat.low[sc_idx]), 2),
        })

        ar_search_end = min(search_a_end, sc_idx + 16)
        ar_idx = sc_idx + 1 if sc_idx + 1 < ar_search_end else sc_idx
        if ar_search_end > sc_idx + 1:
            ar_idx = sc_idx + int(np.argmax(feat.high[sc_idx:ar_search_end]))
        if wyckoff.phase_a.has_ar and ar_idx > sc_idx:
            _put_marker({
                "time": str(feat.dates[ar_idx]),
                "position": "aboveBar",
                "color": "#fb7185",
                "shape": "circle",
                "text": "AR",
                "price": round(float(feat.high[ar_idx]), 2),
            })

        st_idx: Optional[int] = None
        if wyckoff.phase_a.has_st:
            for j in range(ar_idx + 2, search_a_end):
                if feat.low[j] <= wyckoff.phase_a.prelim_support * 1.038:
                    st_idx = j
                    break
        if st_idx is not None:
            _put_marker({
                "time": str(feat.dates[st_idx]),
                "position": "belowBar",
                "color": "#f43f5e",
                "shape": "circle",
                "text": "ST",
                "price": round(float(feat.low[st_idx]), 2),
            })

        pa_end = max(b_start + 5, st_idx if st_idx is not None else max(ar_idx, b_start + min(15, base.window_size // 4)))
        pa_end = min(pa_end, b_start + int(base.window_size * 0.40), idx)

        spr_idx = _find_date_idx(feat, wyckoff.phase_c.spring_date) if wyckoff.phase_c.spring_detected else None
        sos_idx = _find_date_idx(feat, wyckoff.phase_d.sos_date) if wyckoff.phase_d.sos_detected else None
        bo_idx = _find_date_idx(feat, wyckoff.phase_e.breakout_date) if wyckoff.phase_e.status != "NONE" else None

        if spr_idx is not None and spr_idx >= start_view:
            _put_marker({
                "time": str(feat.dates[spr_idx]),
                "position": "belowBar",
                "color": "#f59e0b",
                "shape": "arrowUp",
                "text": "SPRING",
                "price": round(float(feat.low[spr_idx]), 2),
            })
        if sos_idx is not None and sos_idx >= start_view:
            _put_marker({
                "time": str(feat.dates[sos_idx]),
                "position": "aboveBar",
                "color": "#10b981",
                "shape": "arrowUp",
                "text": "SOS",
                "price": round(float(feat.high[sos_idx]), 2),
            })
        if wyckoff.phase_d.lps_detected:
            lps_search_start = (sos_idx + 1) if (sos_idx is not None and sos_idx + 1 < idx) else max(b_start, idx - 10)
            lps_rel = int(np.argmin(feat.low[lps_search_start : idx + 1]))
            lps_idx = lps_search_start + lps_rel
            _put_marker({
                "time": str(feat.dates[lps_idx]),
                "position": "belowBar",
                "color": "#34d399",
                "shape": "arrowUp",
                "text": "LPS",
                "price": round(float(feat.low[lps_idx]), 2),
            })
        if bo_idx is not None and bo_idx >= start_view:
            is_fail = wyckoff.phase_e.status == "E_FAILED_BREAKOUT"
            _put_marker({
                "time": str(feat.dates[bo_idx]),
                "position": "aboveBar",
                "color": "#ef4444" if is_fail else "#06b6d4",
                "shape": "arrowDown" if is_fail else "arrowUp",
                "text": "FAIL BO" if is_fail else "BREAKOUT",
                "price": round(float(feat.high[bo_idx]), 2),
            })

        phase_a_start = max(start_view, min(b_start, sc_idx))
        if phase_a_start > start_view:
            _add_segment(phase_segments, feat, "Pre-Base", start_view, phase_a_start - 1)

        has_e = wyckoff.phase_e.status in ("E_EARLY_BREAKOUT", "E_CONFIRMED_EXTENDED", "E_FAILED_BREAKOUT") and bo_idx is not None
        has_d = wyckoff.current_phase in ("Phase D", "Phase C->D", "Phase E", "Phase E (Failed)")
        has_c = wyckoff.phase_c.has_evidence or has_d or wyckoff.current_phase == "Phase C"

        e_start = max(pa_end + 3, bo_idx) if has_e and bo_idx is not None else None
        d_end = (e_start - 1) if e_start is not None else idx
        if has_d:
            d_anchor = sos_idx if (sos_idx is not None and sos_idx > pa_end + 3) else max(pa_end + 4, d_end - max(10, base.window_size // 5))
            d_start = min(d_end, max(pa_end + 3, d_anchor))
        else:
            d_start = None

        c_end = (d_start - 1) if d_start is not None else ((e_start - 1) if e_start is not None else idx)
        if has_c and c_end > pa_end + 1:
            if spr_idx is not None and spr_idx > pa_end + 1:
                c_start = max(pa_end + 2, spr_idx - 2)
            else:
                c_start = max(pa_end + 2, c_end - max(10, base.window_size // 5))
            c_start = min(c_start, c_end)
        else:
            c_start = None

        b_end = (c_start - 1) if c_start is not None else ((d_start - 1) if d_start is not None else idx)
        if b_end > pa_end:
            b_start_seg = pa_end + 1
        else:
            pa_end = min(pa_end, idx)
            b_start_seg = None

        _add_segment(phase_segments, feat, "Phase A", phase_a_start, pa_end)
        if b_start_seg is not None:
            _add_segment(phase_segments, feat, "Phase B", b_start_seg, b_end)
        if c_start is not None:
            _add_segment(phase_segments, feat, "Phase C", c_start, c_end)
        if d_start is not None:
            _add_segment(phase_segments, feat, "Phase D", d_start, d_end)
        if e_start is not None and idx >= e_start:
            p_key = "Phase E (Failed)" if wyckoff.phase_e.status == "E_FAILED_BREAKOUT" else "Phase E"
            _add_segment(phase_segments, feat, p_key, e_start, idx)

    # Always inject Part 3 Distribution event markers when active (BC / UTAD / SOW / LPSY)
    if part3 is not None and part3.dist_phase != "NONE":
        if part3.buying_climax and idx >= 10:
            vr_bc = feat.vol_ratio20[idx - 9 : idx + 1]
            bc_i = (idx - 9) + int(np.argmax(vr_bc))
            if bc_i >= start_view:
                _put_marker({
                    "time": str(feat.dates[bc_i]),
                    "position": "aboveBar",
                    "color": "#fb923c",
                    "shape": "arrowDown",
                    "text": "BC",
                    "price": round(float(feat.high[bc_i]), 2),
                })
        if part3.utad_detected and idx >= 25:
            for k in range(max(start_view, idx - 7), idx + 1):
                h25 = feat.high[k - 25 : k]
                if len(h25) and feat.high[k] >= float(np.max(h25)) * 1.01 and feat.close[k] < float(np.max(h25)) * 0.996:
                    _put_marker({
                        "time": str(feat.dates[k]),
                        "position": "aboveBar",
                        "color": "#ef4444",
                        "shape": "arrowDown",
                        "text": "UTAD",
                        "price": round(float(feat.high[k]), 2),
                    })
                    break
        if part3.sow_detected:
            s_lo = max(start_view, idx - 14)
            s_rel = int(np.argmin(feat.ret[s_lo : idx + 1]))
            sow_i = s_lo + s_rel
            _put_marker({
                "time": str(feat.dates[sow_i]),
                "position": "aboveBar",
                "color": "#e11d48",
                "shape": "arrowDown",
                "text": "SOW",
                "price": round(float(feat.high[sow_i]), 2),
            })
        if part3.lpsy_detected:
            _put_marker({
                "time": str(feat.dates[idx]),
                "position": "aboveBar",
                "color": "#f43f5e",
                "shape": "arrowDown",
                "text": "LPSY",
                "price": round(float(feat.high[idx]), 2),
            })

    if not phase_segments:
        _add_segment(phase_segments, feat, "Pre-Base", start_view, idx)

    markers = sorted(markers_by_time.values(), key=lambda m: m["time"])

    # Build Part 2 & Part 3 structured evidence checklists alongside Part 1
    p2_cards = None
    if reaccum is not None and reaccum.found:
        p2_ph = reaccum.reaccum_phase
        p2_cards = {
            "phase_a": {
                "title": "P2 Phase A — Chặn nhịp chỉnh",
                "match": "Phase A (Re-Accum)",
                "confirmed": p2_ph in ("Phase A (Re-Accum)", "Phase B (Re-Accum)", "Phase C (Re-Accum)", "Phase D (Re-Accum)", "Phase E (Re-Accum)"),
                "items": [
                    {"label": "Xu hướng tăng Stage 2", "ok": reaccum.trend_strength_score >= 4.0, "detail": f"Sức mạnh trend {reaccum.trend_strength_score:.1f}/10"},
                    {"label": "Chặn đà chỉnh trên MA50", "ok": True, "detail": f"Khung nền từ {feat.dates[reaccum.start_idx]}"},
                ],
            },
            "phase_b": {
                "title": "P2 Phase B — Xây hộp ngắn",
                "match": "Phase B (Re-Accum)",
                "confirmed": p2_ph in ("Phase B (Re-Accum)", "Phase C (Re-Accum)", "Phase D (Re-Accum)", "Phase E (Re-Accum)") and reaccum.window_size >= 12,
                "items": [
                    {"label": "Thời gian & biên độ hộp", "ok": reaccum.window_size >= 12 and reaccum.width_pct <= 18.0, "detail": f"{reaccum.window_size}p (rộng {reaccum.width_pct:.1f}%)"},
                    {"label": "Biến động co hẹp", "ok": reaccum.contraction_ratio <= 1.05, "detail": f"Co hẹp {reaccum.contraction_ratio:.2f}x"},
                ],
            },
            "phase_c": {
                "title": "P2 Phase C — Test cung / MA20",
                "match": "Phase C (Re-Accum)",
                "confirmed": reaccum.spring_or_dryup_ok,
                "items": [
                    {"label": "Cạn cung nhịp chỉnh", "ok": reaccum.pullback_dn_vol_ratio <= 0.92, "detail": f"KL phiên giảm {reaccum.pullback_dn_vol_ratio:.2f}x TB20"},
                    {"label": "Kiểm tra hỗ trợ / MA20", "ok": reaccum.spring_or_dryup_ok, "detail": f"Mẫu hình {reaccum.pattern_type} ({reaccum.support_level:.2f})"},
                ],
            },
            "phase_d": {
                "title": "P2 Phase D — Cầu kích hoạt",
                "match": "Phase D (Re-Accum)",
                "confirmed": reaccum.demand_trigger_ok,
                "items": [
                    {"label": "Nến cầu chủ động bật tăng", "ok": reaccum.demand_trigger_ok, "detail": f"KL phiên bật {reaccum.reclaim_vol_ratio:.2f}x TB20"},
                    {"label": "Cách đỉnh tái tích lũy", "ok": -1.5 <= reaccum.dist_to_resistance_pct <= 6.5, "detail": f"{reaccum.dist_to_resistance_pct:+.2f}% quanh {reaccum.resistance_level:.2f}"},
                ],
            },
            "phase_e": {
                "status": reaccum.reaccum_substatus if p2_ph == "Phase E (Re-Accum)" else "NONE",
                "breakout_date": score.date if p2_ph == "Phase E (Re-Accum)" else "",
                "breakout_vol_ratio": reaccum.reclaim_vol_ratio,
                "dist_above_resistance_pct": round(-reaccum.dist_to_resistance_pct, 2),
            },
        }

    p3_cards = None
    if part3 is not None:
        p3_ph = part3.dist_phase
        p3_cards = {
            "dist_phase": p3_ph,
            "dist_score": part3.dist_score,
            "has_distribution": part3.has_distribution,
            "ar_support": part3.ar_support,
            "bc_resistance": part3.bc_resistance,
            "phase_a": {
                "title": "P3 Phase A — Buying Climax",
                "match": "Phase A (Dist)",
                "confirmed": part3.buying_climax or p3_ph != "NONE",
                "items": [
                    {"label": "Buying Climax (BC) vùng nóng", "ok": part3.buying_climax, "detail": f"Kháng cự đỉnh {part3.bc_resistance:.2f}" if part3.bc_resistance else "Chưa tạo climax"},
                    {"label": "Ngưỡng hỗ trợ AR ban đầu", "ok": part3.ar_support > 0, "detail": f"{part3.ar_support:.2f}" if part3.ar_support else "--"},
                ],
            },
            "phase_b": {
                "title": "P3 Phase B — Churning / Xả râu",
                "match": "Phase B (Dist)",
                "confirmed": part3.churning_detected or part3.vol_inversion or p3_ph in ("Phase B (Dist)", "Phase C (Dist)", "Phase D (Dist)", "Phase E (Dist)"),
                "items": [
                    {"label": "Churning giá chững KL cao", "ok": part3.churning_detected, "detail": "KL trung bình 10p >= 1.35x nhưng giá không tiến"},
                    {"label": "Nghịch đảo KL bán > KL mua", "ok": part3.vol_inversion, "detail": "Cung chiếm ưu thế ở nửa trên"},
                ],
            },
            "phase_c": {
                "title": "P3 Phase C — Bẫy đỉnh UTAD",
                "match": "Phase C (Dist)",
                "confirmed": part3.utad_detected,
                "items": [
                    {"label": "UTAD vượt đỉnh giả tụt ngược", "ok": part3.utad_detected, "detail": "Đẩy vượt đỉnh >=5p tuổi rồi đóng cửa thấp <0.42"},
                    {"label": "Điểm rủi ro phân phối P3", "ok": part3.dist_score >= 55.0, "detail": f"{part3.dist_score:.1f}/100"},
                ],
            },
            "phase_d": {
                "title": "P3 Phase D — SOW / LPSY xả mạnh",
                "match": "Phase D (Dist)",
                "confirmed": part3.sow_detected or part3.lpsy_detected,
                "items": [
                    {"label": "Sign of Weakness (SOW)", "ok": part3.sow_detected, "detail": "Phiên giảm sâu kèm khối lượng xả lớn"},
                    {"label": "Last Point of Supply (LPSY)", "ok": part3.lpsy_detected, "detail": "Hồi yếu dưới MA20 & đỉnh hộp"},
                ],
            },
            "phase_e": {
                "status": "E_MARKDOWN" if p3_ph == "Phase E (Dist)" else "NONE",
                "dist_score": part3.dist_score,
                "broken_support": part3.broken_support_detected,
                "ar_support": part3.ar_support,
            },
        }

    # Part 1 structured checklist
    phase_details = {
        "part_mode": part_mode,
        "phase_a": {
            "confirmed": wyckoff.phase_a.has_evidence,
            "confidence": wyckoff.phase_a.confidence,
            "items": [
                {"label": "Nhịp giảm trước nền (>=10%)", "ok": wyckoff.phase_a.prior_decline_ok, "detail": f"{base.prior_decline_pct:.1f}%"},
                {"label": "PS / Selling Climax (SC)", "ok": wyckoff.phase_a.has_ps_or_sc, "detail": f"Hỗ trợ sơ bộ {wyckoff.phase_a.prelim_support:.2f}"},
                {"label": "Automatic Rally (AR)", "ok": wyckoff.phase_a.has_ar, "detail": f"Kháng cự sơ bộ {wyckoff.phase_a.prelim_resistance:.2f}"},
                {"label": "Secondary Test (ST)", "ok": wyckoff.phase_a.has_st, "detail": "Kiểm tra lại vùng đáy với KL suy giảm"},
            ],
            "missing": wyckoff.phase_a.missing_signals,
        },
        "phase_b": {
            "confirmed": wyckoff.phase_b.has_evidence,
            "items": [
                {"label": "Thời gian & độ chứa nền", "ok": wyckoff.phase_b.sideways_duration_ok, "detail": f"{base.window_size} phiên (chứa {base.containment_ratio*100:.0f}%)"},
                {"label": "Biến động ATR thu hẹp", "ok": wyckoff.phase_b.volatility_shrinking, "detail": f"ATR% cuối/đầu = {base.volatility_contraction:.2f}x"},
                {"label": "Khối lượng bán giảm dần", "ok": wyckoff.phase_b.selling_vol_shrinking, "detail": f"KL giảm cuối/đầu = {base.down_vol_contraction:.2f}x"},
                {"label": "Cầu tăng giá cải thiện", "ok": wyckoff.phase_b.demand_improving, "detail": f"KL tăng/giảm cuối nền = {base.up_down_vol_ratio_late:.2f}x"},
                {"label": "Không gãy hỗ trợ liên tục", "ok": wyckoff.phase_b.no_breakdown, "detail": f"Kiểm định HT {base.support_tests}x / KC {base.resistance_tests}x"},
            ],
        },
        "phase_c": {
            "confirmed": wyckoff.phase_c.has_evidence,
            "items": [
                {"label": "Spring / Shakeout rút chân", "ok": wyckoff.phase_c.spring_detected, "detail": f"{wyckoff.phase_c.spring_date} (-{wyckoff.phase_c.spring_penetration_pct:.1f}%, hồi {wyckoff.phase_c.spring_reclaim_bars}p)" if wyckoff.phase_c.spring_detected else "Không bắt buộc nếu có Higher Low"},
                {"label": "Đáy sau cao hơn (Higher Low)", "ok": wyckoff.phase_c.higher_low_detected, "detail": f"Đáy gần nhất {wyckoff.last_higher_low:.2f}"},
                {"label": "Phiên cạn cung (No Supply)", "ok": wyckoff.phase_c.supply_dryup_days >= 2, "detail": f"{wyckoff.phase_c.supply_dryup_days} phiên trong 20 phiên gần nhất"},
                {"label": "An toàn trước nguy cơ gãy nền", "ok": not wyckoff.phase_c.breakdown_hazard, "detail": "Cảnh báo gãy nền!" if wyckoff.phase_c.breakdown_hazard else "Giữ vững cấu trúc hỗ trợ"},
            ],
        },
        "phase_d": {
            "confirmed": wyckoff.phase_d.has_evidence,
            "items": [
                {"label": "Giá nằm phần trên vùng nền", "ok": wyckoff.phase_d.in_upper_base, "detail": f"Vị trí {base.base_position*100:.0f}% (cách KC {score.proximity_to_resistance_pct:+.2f}%)"},
                {"label": "Sign of Strength (SOS)", "ok": wyckoff.phase_d.sos_detected, "detail": wyckoff.phase_d.sos_date if wyckoff.phase_d.sos_detected else "Chưa xuất hiện SOS rõ"},
                {"label": "Last Point of Support (LPS)", "ok": wyckoff.phase_d.lps_detected, "detail": f"Giữ nền trên {wyckoff.phase_d.lps_low:.2f}" if wyckoff.phase_d.lps_detected else "Đang theo dõi nhịp chỉnh nông"},
                {"label": "Xu hướng MA20/MA50 tích cực", "ok": wyckoff.phase_d.ma_bullish_alignment, "detail": f"MA20={feat.ma20[idx]:.2f}, MA50={feat.ma50[idx]:.2f}"},
                {"label": "Sức mạnh tương đối (RS vs VNI)", "ok": wyckoff.phase_d.rs_improving, "detail": f"RS 20p = {(feat.rs_ret_20[idx]*100 if not np.isnan(feat.rs_ret_20[idx]) else 0):+.1f}%"},
            ],
        },
        "phase_e": {
            "status": wyckoff.phase_e.status,
            "breakout_date": wyckoff.phase_e.breakout_date,
            "breakout_vol_ratio": round(wyckoff.phase_e.breakout_vol_ratio, 2),
            "dist_above_resistance_pct": round(wyckoff.phase_e.dist_above_resistance_pct, 2),
        },
        "part2": p2_cards,
        "part3": p3_cards,
        "part4": {
            "state": cycle_cls.markdown.markdown_state,
            "label": cycle_cls.markdown.markdown_label,
            "risk_score": cycle_cls.markdown.risk_score,
            "exhaustion_score": cycle_cls.markdown.exhaustion_score,
            "group_type": cycle_cls.markdown.group_type,
            "action_note": cycle_cls.markdown.action_note,
            "missing": cycle_cls.markdown.missing_phase_a_signals,
        } if cycle_cls is not None else None,
    }

    ma20_val = round(float(feat.ma20[idx]), 2) if not np.isnan(feat.ma20[idx]) else score.close
    ma50_val = round(float(feat.ma50[idx]), 2) if not np.isnan(feat.ma50[idx]) else score.close
    ma100_val = round(float(feat.ma100[idx]), 2) if not np.isnan(feat.ma100[idx]) else None
    ma200_val = round(float(feat.ma200[idx]), 2) if not np.isnan(feat.ma200[idx]) else None
    rsi_val = round(float(feat.rsi14[idx]), 1)
    atr_val = round(float(feat.atr14[idx]), 2) if not np.isnan(feat.atr14[idx]) else 0.0

    # Structural levels (supports Stage 1..4 & legacy Part 2/Part 3 boxes)
    if is_p2_active and ((reaccum is not None and reaccum.found) or (cycle_cls is not None and cycle_cls.structures.reaccum_box.found)):
        rb = cycle_cls.structures.reaccum_box if (cycle_cls is not None and cycle_cls.structures.reaccum_box.found) else reaccum
        assert rb is not None
        lv_found = True
        lv_window = rb.window_size
        lv_start = str(feat.dates[rb.start_idx])
        lv_end = str(feat.dates[idx])
        lv_width = round(rb.width_pct, 2)
        lv_sup = round(rb.support_level, 2)
        lv_res = round(rb.resistance_level, 2)
        lv_sup_lo, lv_sup_hi = round(lv_sup * 0.99, 2), round(lv_sup * 1.01, 2)
        lv_res_lo, lv_res_hi = round(lv_res * 0.99, 2), round(lv_res * 1.01, 2)
        lv_pos_pct = round(((score.close - lv_sup) / max(lv_res - lv_sup, 0.01)) * 100.0, 1)
        lv_contain = 85.0
    elif is_p2_active and cycle_cls is not None:
        mk = cycle_cls.markup
        lv_found = True
        lv_window = 25
        lv_start = str(feat.dates[max(0, idx - 24)])
        lv_end = str(feat.dates[idx])
        lv_sup = round(mk.support_level, 2)
        lv_res = round(mk.resistance_level, 2)
        lv_width = round((lv_res - lv_sup) / max(lv_sup, 0.01) * 100.0, 2)
        lv_sup_lo, lv_sup_hi = round(lv_sup * 0.99, 2), round(lv_sup * 1.01, 2)
        lv_res_lo, lv_res_hi = round(lv_res * 0.99, 2), round(lv_res * 1.01, 2)
        lv_pos_pct = round(((score.close - lv_sup) / max(lv_res - lv_sup, 0.01)) * 100.0, 1)
        lv_contain = 80.0
    elif is_p3_active and (part3 is not None or cycle_cls is not None) and not base.found:
        lv_found = True
        d3_lv = cycle_cls.distribution_v4 if cycle_cls is not None else None
        lv_window = (d3_lv.box_window if d3_lv is not None else 20) or 20
        lv_start = str(feat.dates[max(0, idx - lv_window + 1)])
        lv_end = str(feat.dates[idx])
        lv_sup = round(d3_lv.support_level if d3_lv is not None else part3.ar_support, 2)  # type: ignore[union-attr]
        lv_res = round(d3_lv.resistance_level if d3_lv is not None else part3.bc_resistance, 2)  # type: ignore[union-attr]
        lv_width = round((lv_res - lv_sup) / max(lv_sup, 0.01) * 100.0, 2)
        lv_sup_lo, lv_sup_hi = round(lv_sup * 0.99, 2), round(lv_sup * 1.01, 2)
        lv_res_lo, lv_res_hi = round(lv_res * 0.99, 2), round(lv_res * 1.01, 2)
        lv_pos_pct = round(((score.close - lv_sup) / max(lv_res - lv_sup, 0.01)) * 100.0, 1)
        lv_contain = 75.0
    elif is_s4_active and cycle_cls is not None:
        md4 = cycle_cls.markdown
        lv_found = True
        lv_window = 30
        lv_start = str(feat.dates[max(0, idx - 29)])
        lv_end = str(feat.dates[idx])
        lv_sup = round(md4.threatened_low, 2)
        lv_res = round(md4.bounce_trap_resistance, 2)
        lv_width = round((lv_res - lv_sup) / max(lv_sup, 0.01) * 100.0, 2)
        lv_sup_lo, lv_sup_hi = round(lv_sup * 0.99, 2), round(lv_sup * 1.01, 2)
        lv_res_lo, lv_res_hi = round(lv_res * 0.99, 2), round(lv_res * 1.01, 2)
        lv_pos_pct = round(((score.close - lv_sup) / max(lv_res - lv_sup, 0.01)) * 100.0, 1)
        lv_contain = 70.0
    else:
        lv_found = base.found
        lv_window = base.window_size
        lv_start = base.start_date
        lv_end = base.end_date
        lv_width = round(base.base_width_pct, 2)
        lv_sup = round(base.support_level, 2)
        lv_res = round(base.resistance_level, 2)
        lv_sup_lo, lv_sup_hi = round(base.support_zone_low, 2), round(base.support_zone_high, 2)
        lv_res_lo, lv_res_hi = round(base.resistance_zone_low, 2), round(base.resistance_zone_high, 2)
        lv_pos_pct = round(base.base_position * 100.0, 1)
        lv_contain = round(base.containment_ratio * 100.0, 1)

    if part_mode == "PART3" and part3 is not None:
        scenarios = {
            "bull": f"Phủ nhận phân phối nếu cầu hấp thụ mạnh và đóng cửa vượt dứt khoát đỉnh {lv_res:.2f} với KL >= 1.5x TB20 ({risk.avg_vol20*1.5:,.0f} cp) mà không bị bán ngược.",
            "neutral": f"Tiếp tục dao động phân phối giữa vùng hỗ trợ AR {lv_sup:.2f} và kháng cự đỉnh {lv_res:.2f}; cảnh giác với các nhịp kéo hồi khối lượng thấp (LPSY).",
            "bear": f"Xác nhận bước vào pha giảm (Markdown) nếu giá đóng cửa thủng hỗ trợ AR {lv_sup:.2f} hoặc MA50 ({ma50_val:.2f}) kèm KL bán tăng vọt — ưu tiên bảo vệ lợi nhuận / đứng ngoài.",
        }
    elif part_mode == "PART4" and cycle_cls is not None:
        md4 = cycle_cls.markdown
        scenarios = {
            "bull": f"Hủy kịch bản Đè giá chỉ khi vượt và giữ vững trên {md4.invalidation_price:.2f} (MA50) kèm thanh khoản mở rộng; nếu kiệt sức ({md4.exhaustion_score:.0f}đ) cần chờ AR + ST sang Phase A GĐ1.",
            "neutral": f"Hồi kỹ thuật yếu về kháng cự bẫy {md4.bounce_trap_resistance:.2f} với KL < TB20 — tuyệt đối không mua đuổi nhịp hồi Tái phân phối.",
            "bear": f"Thủng đáy đe dọa {md4.threatened_low:.2f} kích hoạt đợt đè giá mới (Điểm rủi ro {md4.risk_score:.0f}/100) — tiếp tục duy trì trong Blacklist đứng ngoài.",
        }
    elif part_mode == "PART2" and reaccum is not None:
        scenarios = {
            "bull": f"Đóng cửa vượt dứt khoát kháng cự hộp tái tích lũy {lv_res*1.015:.2f} với KL >= 1.25x TB20 ({risk.avg_vol20*1.25:,.0f} cp), hướng đến mục tiêu {risk.target_low:.2f} – {risk.target_high:.2f} (R/R {risk.expected_rr:.2f}x).",
            "neutral": f"Tiếp tục siết biên quanh MA20 ({ma20_val:.2f}) hoặc hỗ trợ ngắn {lv_sup:.2f} với khối lượng cạn dần (< 0.85x TB20) trước khi kích hoạt sang P2 Phase D.",
            "bear": f"Gãy xuống dưới vùng vô hiệu hóa {risk.invalidation_price:.2f} / thủng MA50 ({ma50_val:.2f}) với áp lực bán mạnh — vô hiệu hóa kịch bản tiếp diễn xu hướng tăng.",
        }
    else:
        scenarios = {
            "bull": f"Đóng cửa vượt dứt khoát {base.resistance_level*1.015:.2f} (close_pos >= 0.65) với KL >= 1.4x TB20 ({risk.avg_vol20*1.4:,.0f} cp), hướng về vùng mục tiêu {risk.target_low:.2f} – {risk.target_high:.2f} (R/R {risk.expected_rr:.2f}x).",
            "neutral": f"Đi ngang biên hẹp dưới kháng cự {base.resistance_level:.2f} hoặc kiểm tra lại hỗ trợ gần / MA20 ({ma20_val:.2f}) với KL thấp < 0.8x TB20, giữ vững đáy sau cao hơn.",
            "bear": f"Bị bán ngược khối lượng lớn tại kháng cự hoặc suy yếu theo VN-Index ({market_ctx.vnindex_regime}) khiến giá đóng cửa thủng ngưỡng vô hiệu hóa {risk.invalidation_price:.2f} (dừng lỗ tham khảo {risk.stop_loss_low:.2f} – {risk.stop_loss_high:.2f}).",
        }

    return {
        "code": score.code,
        "company_name": meta.company_name,
        "sector": score.sector,
        "sector_l3": meta.sector_l3,
        "admin_status": meta.admin_status,
        "upcoming_events": meta.upcoming_events,
        "latest_date": score.date,
        "summary": {
            "raw_close": score.raw_close,
            "adj_close": score.close,
            "pct_change_1d": round(float(feat.ret[idx] * 100.0), 2),
            "ret_20d_pct": round(float((feat.close[idx] / feat.close[idx - 20] - 1.0) * 100.0), 2) if idx >= 20 and feat.close[idx - 20] > 0 else 0.0,
            "rs_20d_pct": round(float(feat.rs_ret_20[idx] * 100.0), 2) if not np.isnan(feat.rs_ret_20[idx]) else 0.0,
            "rs_rank_20d": round(float(feat.rs_rank_20d[idx]), 1) if len(feat.rs_rank_20d) > idx else 50.0,
            "rs_rank_60d": round(float(feat.rs_rank_60d[idx]), 1) if len(feat.rs_rank_60d) > idx else 50.0,
            "rs_slope_10d": round(float(feat.rs_slope_10d[idx]), 2) if len(feat.rs_slope_10d) > idx else 0.0,
            "down_mkt_resilience": risk.down_market_resilience,
            "ma20": ma20_val,
            "ma50": ma50_val,
            "ma100": ma100_val,
            "ma200": ma200_val,
            "ma20_slope_5d": round(float(feat.ma20_slope_5d[idx]), 2) if len(feat.ma20_slope_5d) > idx else 0.0,
            "ma50_slope_10d": round(float(feat.ma50_slope_10d[idx]), 2) if len(feat.ma50_slope_10d) > idx else 0.0,
            "ma100_slope_10d": round(float(feat.ma100_slope_10d[idx]), 2) if len(feat.ma100_slope_10d) > idx else 0.0,
            "ext_ma20_pct": round(float(feat.ext_ma20_pct[idx]), 2) if len(feat.ext_ma20_pct) > idx else 0.0,
            "ext_ma50_pct": round(float(feat.ext_ma50_pct[idx]), 2) if len(feat.ext_ma50_pct) > idx else 0.0,
            "clv_latest": round(float(feat.clv[idx]), 2) if len(feat.clv) > idx and not np.isnan(feat.clv[idx]) else round(float(feat.close_pos[idx]), 2),
            "dist_days_20": int(feat.dist_days_20[idx]) if len(feat.dist_days_20) > idx else 0,
            "ceil_days_20": int(feat.ceil_days_20[idx]) if len(feat.ceil_days_20) > idx else 0,
            "floor_days_20": int(feat.floor_days_20[idx]) if len(feat.floor_days_20) > idx else 0,
            "ex_div_recent": bool(idx >= 5 and len(feat.ex_event_flag) > idx and np.any(feat.ex_event_flag[idx - 5 : idx + 1])),
            "rsi14": rsi_val,
            "atr14": atr_val,
            "atr_pct": round(float(atr_val / score.close * 100.0), 2) if score.close > 0 else 0.0,
            "adtv20_bn": score.adtv20_bn,
            "avg_vol20": round(risk.avg_vol20, 0),
            "vol_ratio20": score.vol_ratio20,
            "foreign_net_20d_bn": score.foreign_net_20d_bn,
            "prop_net_20d_bn": score.prop_net_20d_bn,
            "ssi_bu_ratio_latest": None if np.isnan(score.ssi_bu_ratio_latest) else score.ssi_bu_ratio_latest,
        },
        "scores": {
            "total": score.score_total,
            "band": score.score_band,
            "base_structure": score.score_base_structure,
            "selling_weakness": score.score_selling_weakness,
            "volume_supply_demand": score.score_volume_supply_demand,
            "hl_and_proximity": score.score_hl_and_proximity,
            "relative_strength": score.score_relative_strength,
            "sos_lps_breakout": score.score_sos_lps_breakout,
            "liquidity_rr": score.score_liquidity_rr,
            "breakdown_risk": risk.breakdown_risk_score,
            "distribution_risk": risk.distribution_risk_score,
        },
        "wyckoff": {
            "part_mode": part_mode,
            "current_phase": wyckoff.current_phase,
            "stage_label": wyckoff.stage_label,
            "phase_confidence": wyckoff.phase_confidence,
            "is_pre_breakout": wyckoff.is_pre_breakout,
            "action_bucket": score.action_bucket,
            "highlights": wyckoff.highlights,
            "missing_confirmations": wyckoff.missing_confirmations,
            "part2_phase": reaccum.reaccum_phase if (reaccum is not None and reaccum.found) else "NONE",
            "part3_phase": part3.dist_phase if part3 is not None else "NONE",
        },
        "cycle": {
            "primary_cycle": cycle_cls.primary_cycle,
            "cycle_stage_num": cycle_cls.cycle_stage_num,
            "cycle_name_vi": cycle_cls.cycle_name_vi,
            "cycle_phase": cycle_cls.cycle_phase,
            "cycle_phase_desc": cycle_cls.cycle_phase_desc,
            "cycle_score": round(score.score_total, 1) if cycle_cls.cycle_stage_num == 1 else cycle_cls.cycle_score,
            "cycle_action": cycle_cls.cycle_action,
            "phase_guide": {ph: STAGE_PHASE_GUIDE[cycle_cls.cycle_stage_num][ph][0] for ph in CANONICAL_PHASES},
            "hysteresis_confirmed": cycle_cls.hysteresis_confirmed,
            "transition_note": cycle_cls.transition_note,
            "trailing_stop": risk.recommended_trailing_stop,
            "trailing_chandelier": risk.trailing_stop_chandelier,
            "trailing_ma20": risk.trailing_stop_ma20,
            "hose_stop_distance_pct": risk.hose_stop_distance_pct,
            "hose_limit_trap_risk": risk.hose_limit_trap_risk,
            "t_plus_trap_note": risk.t_plus_trap_note,
            "stage_rubric": _build_stage_rubric(cycle_cls, score, risk, wyckoff, base),
            "markup": {
                "score": cycle_cls.markup.score_total,
                "stage_phase": cycle_cls.markup.stage_phase,
                "stage_phase_desc": cycle_cls.markup.stage_phase_desc,
                "markup_label": cycle_cls.markup.markup_label,
                "action_group": cycle_cls.markup.action_group,
                "is_continuation": cycle_cls.markup.is_continuation,
                "ext_ma20_pct": cycle_cls.markup.ext_ma20_pct,
                "ext_ma50_pct": cycle_cls.markup.ext_ma50_pct,
                "climax_risk": cycle_cls.markup.climax_risk,
                "hh_hl_count": cycle_cls.markup.hh_hl_count,
                "pullback_depth_pct": cycle_cls.markup.pullback_depth_pct,
                "pullback_vol_contraction": cycle_cls.markup.pullback_vol_contraction,
                "support_level": cycle_cls.markup.support_level,
                "resistance_level": cycle_cls.markup.resistance_level,
                "dist_to_resistance_pct": cycle_cls.markup.dist_to_resistance_pct,
                "invalidation_price": cycle_cls.markup.invalidation_price,
                "stop_dist_pct": cycle_cls.markup.stop_dist_pct,
                "target_low": cycle_cls.markup.target_low,
                "target_high": cycle_cls.markup.target_high,
                "expected_rr": cycle_cls.markup.expected_rr,
                "dist_days_20": cycle_cls.markup.dist_days_20,
                "trailing_stop": cycle_cls.markup.trailing_stop,
                "trailing_method": cycle_cls.markup.trailing_method,
                "trailing_ma20": cycle_cls.markup.trailing_ma20,
                "trailing_ma50": cycle_cls.markup.trailing_ma50,
                "trailing_chandelier": cycle_cls.markup.trailing_chandelier,
                "highlights": cycle_cls.markup.highlights,
                "false_flags": cycle_cls.markup.false_signal_flags,
            },
            "distribution_v4": {
                "score": cycle_cls.distribution_v4.risk_score,
                "phase": cycle_cls.distribution_v4.stage_phase,
                "stage_phase_desc": cycle_cls.distribution_v4.stage_phase_desc,
                "dist_label": cycle_cls.distribution_v4.dist_label,
                "substate": cycle_cls.distribution_v4.phase_e_substate,
                "substate_vi": cycle_cls.distribution_v4.phase_e_substate_vi,
                "action_group": cycle_cls.distribution_v4.action_group,
                "is_pre_breakdown": cycle_cls.distribution_v4.is_pre_breakdown,
                "reaccum_overlap_pct": cycle_cls.distribution_v4.reaccum_overlap_pct,
                "box_window": cycle_cls.distribution_v4.box_window,
                "support_level": cycle_cls.distribution_v4.support_level,
                "resistance_level": cycle_cls.distribution_v4.resistance_level,
                "dist_to_support_pct": cycle_cls.distribution_v4.dist_to_support_pct,
                "down_up_vol_ratio": cycle_cls.distribution_v4.down_up_vol_ratio,
                "breakdown_trigger": cycle_cls.distribution_v4.breakdown_trigger,
                "confirm_rule": cycle_cls.distribution_v4.confirm_rule,
                "invalidation_price": cycle_cls.distribution_v4.invalidation_price,
                "next_support": cycle_cls.distribution_v4.next_support_if_broken,
                "est_downside_pct": cycle_cls.distribution_v4.est_downside_pct,
                "rs_status": cycle_cls.distribution_v4.rs_status,
                "false_notes": cycle_cls.distribution_v4.false_signal_notes,
            },
            "markdown": {
                "risk_score": cycle_cls.markdown.risk_score,
                "exhaustion_score": cycle_cls.markdown.exhaustion_score,
                "phase": cycle_cls.markdown.stage_phase,
                "stage_phase_desc": cycle_cls.markdown.stage_phase_desc,
                "markdown_label": cycle_cls.markdown.markdown_label,
                "group_type": cycle_cls.markdown.group_type,
                "action_note": cycle_cls.markdown.action_note,
                "ma20_slope_5d": cycle_cls.markdown.ma20_slope_5d,
                "ma50_slope_10d": cycle_cls.markdown.ma50_slope_10d,
                "heavy_down_days_30": cycle_cls.markdown.heavy_down_days_30,
                "floor_days_20": cycle_cls.markdown.floor_days_20,
                "up_down_vol_ratio": cycle_cls.markdown.up_down_vol_ratio,
                "dist_to_low_pct": cycle_cls.markdown.dist_to_low_pct,
                "invalidation_price": cycle_cls.markdown.invalidation_price,
                "threatened_low": cycle_cls.markdown.threatened_low,
                "bounce_trap_resistance": cycle_cls.markdown.bounce_trap_resistance,
                "missing_phase_a": cycle_cls.markdown.missing_phase_a_signals,
                "false_notes": cycle_cls.markdown.false_signal_notes,
                "highlights": cycle_cls.markdown.highlights,
            },
        } if cycle_cls is not None else None,
        "phase_cards": build_stage_phase_cards(cycle_cls) if cycle_cls is not None else [
            {
                "phase": ph,
                "title": STAGE_PHASE_GUIDE[stage_num][ph][0],
                "summary": STAGE_PHASE_GUIDE[stage_num][ph][1],
                "has_evidence": False,
                "is_current": wyckoff.current_phase.startswith(ph),
                "evidence": STAGE_PHASE_GUIDE[stage_num][ph][1],
                "missing": "",
            }
            for ph in CANONICAL_PHASES
        ],
        "levels": {
            "base_found": lv_found,
            "base_window": lv_window,
            "base_start_date": lv_start,
            "base_end_date": lv_end,
            "base_width_pct": lv_width,
            "base_position_pct": lv_pos_pct,
            "containment_pct": lv_contain,
            "support": lv_sup,
            "support_low": lv_sup_lo,
            "support_high": lv_sup_hi,
            "resistance": lv_res,
            "resistance_low": lv_res_lo,
            "resistance_high": lv_res_hi,
            "dist_to_resistance_pct": score.proximity_to_resistance_pct,
            "trigger_low": risk.breakout_trigger_low,
            "trigger_high": risk.breakout_trigger_high,
            "confirm_rule": risk.breakout_confirm_rule,
            "invalidation": risk.invalidation_price,
            "stop_low": risk.stop_loss_low,
            "stop_high": risk.stop_loss_high,
            "target_low": risk.target_low,
            "target_high": risk.target_high,
            "expected_rr": risk.expected_rr,
            "top_risk_note": risk.top_risk_note,
            "warnings": risk.warnings,
            "disqualified": risk.disqualified,
            "disqualify_reasons": risk.disqualify_reasons,
        },
        "scenarios": scenarios,
        "phase_details": phase_details,
        "phase_segments": phase_segments,
        "markers": markers,
        "series": {
            "candles": candles,
            "volumes": volumes,
            "ma20": ma20_pts,
            "ma50": ma50_pts,
            "ma200": ma200_pts,
            "vol_ma20": vol_ma20_pts,
            "rs_line": rs_pts,
            "flows": flow_pts,
        },
    }
