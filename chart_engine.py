"""Chart data and Wyckoff Phase A-E timeline/event extractor for interactive web visualization."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np

from accumulation_detector import BaseStructure
from data_cleaning import StockMetadata
from indicator_engine import MarketContext, StockFeatureSeries
from phase_classifier import WyckoffClassification
from risk_engine import RiskAssessment
from scoring_engine import StockScoreResult


PHASE_COLORS = {
    "Pre-Base": {"bg": "rgba(148, 163, 184, 0.06)", "border": "#64748b", "label": "Xu hướng trước nền"},
    "Phase A": {"bg": "rgba(244, 63, 94, 0.11)", "border": "#f43f5e", "label": "Phase A: Chặn đà giảm"},
    "Phase B": {"bg": "rgba(59, 130, 246, 0.10)", "border": "#3b82f6", "label": "Phase B: Xây nền tích lũy"},
    "Phase C": {"bg": "rgba(245, 158, 11, 0.13)", "border": "#f59e0b", "label": "Phase C: Kiểm tra cung"},
    "Phase D": {"bg": "rgba(16, 185, 129, 0.14)", "border": "#10b981", "label": "Phase D: Cầu chiếm ưu thế"},
    "Phase E": {"bg": "rgba(6, 182, 212, 0.15)", "border": "#06b6d4", "label": "Phase E: Đã thoát nền"},
    "Phase E (Failed)": {"bg": "rgba(239, 68, 68, 0.16)", "border": "#ef4444", "label": "Breakout thất bại"},
}


def _find_date_idx(feat: StockFeatureSeries, date_str: str) -> Optional[int]:
    if not date_str:
        return None
    return feat.date_to_idx.get(date_str)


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
) -> Dict[str, Any]:
    """Build OHLCV, MA, RS, flows, phase segments, and Wyckoff event markers for frontend charting."""
    start_view = max(0, idx - lookback_bars + 1)
    if base.found:
        start_view = min(start_view, max(0, base.start_idx - 45))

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

    # Reconstruct exact bar-level Wyckoff Event Markers & Chronological Phase Segments
    markers: List[Dict[str, Any]] = []
    phase_segments: List[Dict[str, Any]] = []

    if base.found:
        b_start = max(start_view, base.start_idx)
        if b_start > start_view:
            phase_segments.append({
                "phase": "Pre-Base",
                "title": "Bối cảnh trước nền",
                "startDate": str(feat.dates[start_view]),
                "endDate": str(feat.dates[b_start - 1]),
                **PHASE_COLORS["Pre-Base"],
            })

        # Locate SC/PS, AR, ST inside early part of base
        search_a_start = max(start_view, b_start - 10)
        search_a_end = min(idx + 1, b_start + max(18, int(base.window_size * 0.42)))
        l_sl = feat.low[search_a_start:search_a_end]
        h_sl = feat.high[search_a_start:search_a_end]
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
        sc_label = "SC" if wyckoff.phase_a.has_ps_or_sc else "PS/Low"
        markers.append({
            "time": str(feat.dates[sc_idx]),
            "position": "belowBar",
            "color": "#f43f5e",
            "shape": "arrowUp",
            "text": sc_label,
            "price": round(float(feat.low[sc_idx]), 2),
        })

        # AR peak after SC
        ar_search_end = min(search_a_end, sc_idx + 16)
        ar_idx = sc_idx + 1 if sc_idx + 1 < ar_search_end else sc_idx
        if ar_search_end > sc_idx + 1:
            ar_idx = sc_idx + int(np.argmax(feat.high[sc_idx:ar_search_end]))
        if wyckoff.phase_a.has_ar and ar_idx > sc_idx:
            markers.append({
                "time": str(feat.dates[ar_idx]),
                "position": "aboveBar",
                "color": "#fb7185",
                "shape": "circle",
                "text": "AR",
                "price": round(float(feat.high[ar_idx]), 2),
            })

        # ST retest
        st_idx: Optional[int] = None
        if wyckoff.phase_a.has_st:
            for j in range(ar_idx + 2, search_a_end):
                if feat.low[j] <= wyckoff.phase_a.prelim_support * 1.038:
                    st_idx = j
                    break
        if st_idx is not None:
            markers.append({
                "time": str(feat.dates[st_idx]),
                "position": "belowBar",
                "color": "#f43f5e",
                "shape": "circle",
                "text": "ST",
                "price": round(float(feat.low[st_idx]), 2),
            })

        # Phase A end boundary
        pa_end = max(b_start + 5, st_idx if st_idx is not None else max(ar_idx, b_start + min(15, base.window_size // 4)))
        pa_end = min(pa_end, b_start + int(base.window_size * 0.40), idx)

        # Locate Spring, SOS, BO indices
        spr_idx = _find_date_idx(feat, wyckoff.phase_c.spring_date) if wyckoff.phase_c.spring_detected else None
        sos_idx = _find_date_idx(feat, wyckoff.phase_d.sos_date) if wyckoff.phase_d.sos_detected else None
        bo_idx = _find_date_idx(feat, wyckoff.phase_e.breakout_date) if wyckoff.phase_e.status != "NONE" else None

        if spr_idx is not None and spr_idx >= start_view:
            markers.append({
                "time": str(feat.dates[spr_idx]),
                "position": "belowBar",
                "color": "#f59e0b",
                "shape": "arrowUp",
                "text": "SPRING",
                "price": round(float(feat.low[spr_idx]), 2),
            })

        if sos_idx is not None and sos_idx >= start_view:
            markers.append({
                "time": str(feat.dates[sos_idx]),
                "position": "aboveBar",
                "color": "#10b981",
                "shape": "arrowUp",
                "text": "SOS",
                "price": round(float(feat.high[sos_idx]), 2),
            })

        # LPS marker: min low after SOS or last 10 bars
        if wyckoff.phase_d.lps_detected:
            lps_search_start = (sos_idx + 1) if (sos_idx is not None and sos_idx + 1 < idx) else max(b_start, idx - 10)
            lps_rel = int(np.argmin(feat.low[lps_search_start : idx + 1]))
            lps_idx = lps_search_start + lps_rel
            markers.append({
                "time": str(feat.dates[lps_idx]),
                "position": "belowBar",
                "color": "#34d399",
                "shape": "arrowUp",
                "text": "LPS",
                "price": round(float(feat.low[lps_idx]), 2),
            })

        if bo_idx is not None and bo_idx >= start_view:
            is_fail = wyckoff.phase_e.status == "E_FAILED_BREAKOUT"
            markers.append({
                "time": str(feat.dates[bo_idx]),
                "position": "aboveBar",
                "color": "#ef4444" if is_fail else "#06b6d4",
                "shape": "arrowDown" if is_fail else "arrowUp",
                "text": "FAIL BO" if is_fail else "BREAKOUT",
                "price": round(float(feat.high[bo_idx]), 2),
            })

        # Deduplicate/sort markers chronologically (Lightweight Charts requires ascending time!)
        markers.sort(key=lambda m: m["time"])

        # Construct non-overlapping Phase A -> B -> C -> D -> E timeline segments
        phase_a_start = max(start_view, min(b_start, sc_idx))
        # Clamp phase_a_start after Pre-Base if adjusted
        if phase_segments and phase_a_start <= start_view:
            phase_segments.clear()

        # Determine Phase C, D, E start boundaries cleanly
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

        # Fix Pre-Base end if phase_a_start moved left
        if phase_segments and phase_a_start > start_view:
            phase_segments[0]["endDate"] = str(feat.dates[phase_a_start - 1])

        phase_segments.append({
            "phase": "Phase A",
            "title": PHASE_COLORS["Phase A"]["label"],
            "startDate": str(feat.dates[phase_a_start]),
            "endDate": str(feat.dates[pa_end]),
            **PHASE_COLORS["Phase A"],
        })
        if b_start_seg is not None and b_end >= b_start_seg:
            phase_segments.append({
                "phase": "Phase B",
                "title": PHASE_COLORS["Phase B"]["label"],
                "startDate": str(feat.dates[b_start_seg]),
                "endDate": str(feat.dates[b_end]),
                **PHASE_COLORS["Phase B"],
            })
        if c_start is not None and c_end >= c_start:
            phase_segments.append({
                "phase": "Phase C",
                "title": PHASE_COLORS["Phase C"]["label"],
                "startDate": str(feat.dates[c_start]),
                "endDate": str(feat.dates[c_end]),
                **PHASE_COLORS["Phase C"],
            })
        if d_start is not None and d_end >= d_start:
            phase_segments.append({
                "phase": "Phase D",
                "title": PHASE_COLORS["Phase D"]["label"],
                "startDate": str(feat.dates[d_start]),
                "endDate": str(feat.dates[d_end]),
                **PHASE_COLORS["Phase D"],
            })
        if e_start is not None and idx >= e_start:
            p_key = "Phase E (Failed)" if wyckoff.phase_e.status == "E_FAILED_BREAKOUT" else "Phase E"
            phase_segments.append({
                "phase": p_key,
                "title": PHASE_COLORS[p_key]["label"],
                "startDate": str(feat.dates[e_start]),
                "endDate": str(feat.dates[idx]),
                **PHASE_COLORS[p_key],
            })

    # Structured Phase Evidence Breakdown for UI cards
    phase_details = {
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
    }

    # Scenarios matching the report
    ma20_val = round(float(feat.ma20[idx]), 2) if not np.isnan(feat.ma20[idx]) else score.close
    ma50_val = round(float(feat.ma50[idx]), 2) if not np.isnan(feat.ma50[idx]) else score.close
    ma200_val = round(float(feat.ma200[idx]), 2) if not np.isnan(feat.ma200[idx]) else None
    rsi_val = round(float(feat.rsi14[idx]), 1)
    atr_val = round(float(feat.atr14[idx]), 2) if not np.isnan(feat.atr14[idx]) else 0.0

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
            "down_mkt_resilience": risk.down_market_resilience,
            "ma20": ma20_val,
            "ma50": ma50_val,
            "ma200": ma200_val,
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
            "current_phase": wyckoff.current_phase,
            "stage_label": wyckoff.stage_label,
            "phase_confidence": wyckoff.phase_confidence,
            "is_pre_breakout": wyckoff.is_pre_breakout,
            "action_bucket": score.action_bucket,
            "highlights": wyckoff.highlights,
            "missing_confirmations": wyckoff.missing_confirmations,
        },
        "levels": {
            "base_found": base.found,
            "base_window": base.window_size,
            "base_start_date": base.start_date,
            "base_end_date": base.end_date,
            "base_width_pct": round(base.base_width_pct, 2),
            "base_position_pct": round(base.base_position * 100.0, 1),
            "containment_pct": round(base.containment_ratio * 100.0, 1),
            "support": round(base.support_level, 2),
            "support_low": round(base.support_zone_low, 2),
            "support_high": round(base.support_zone_high, 2),
            "resistance": round(base.resistance_level, 2),
            "resistance_low": round(base.resistance_zone_low, 2),
            "resistance_high": round(base.resistance_zone_high, 2),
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
