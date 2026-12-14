"""Chart data and Wyckoff Part 1, Part 2 (Re-Accum), & Part 3 (Dist) Phase A-E extractor for web visualization."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np

from accumulation_detector import BaseStructure
from cycle_and_phase_classifier import CYCLE_STAGE_4, CycleClassification
from data_cleaning import StockMetadata
from indicator_engine import MarketContext, StockFeatureSeries
from phase_classifier import WyckoffClassification
from risk_engine import RiskAssessment
from scoring_engine import StockScoreResult


PHASE_COLORS = {
    "Pre-Base": {"bg": "rgba(148, 163, 184, 0.06)", "border": "#64748b", "label": "Xu hướng trước nền"},
    # Stage 1 Accumulation
    "Phase A": {"bg": "rgba(244, 63, 94, 0.11)", "border": "#f43f5e", "label": "Phase A: Chặn đà giảm"},
    "Phase B": {"bg": "rgba(59, 130, 246, 0.10)", "border": "#3b82f6", "label": "Phase B: Xây nền tích lũy"},
    "Phase C": {"bg": "rgba(245, 158, 11, 0.13)", "border": "#f59e0b", "label": "Phase C: Kiểm tra cung"},
    "Phase D": {"bg": "rgba(16, 185, 129, 0.14)", "border": "#10b981", "label": "Phase D: Cầu chiếm ưu thế"},
    "Phase E": {"bg": "rgba(6, 182, 212, 0.15)", "border": "#06b6d4", "label": "Phase E: Đã thoát nền"},
    "Phase E (Failed)": {"bg": "rgba(239, 68, 68, 0.16)", "border": "#ef4444", "label": "Breakout thất bại"},
    # Stage 2 Re-accumulation & Markup
    "P2 Phase A": {"bg": "rgba(244, 63, 94, 0.09)", "border": "#fb7185", "label": "P2 Phase A: Chặn nhịp chỉnh"},
    "P2 Phase B": {"bg": "rgba(59, 130, 246, 0.10)", "border": "#60a5fa", "label": "P2 Phase B: Hộp tái tích lũy"},
    "P2 Phase C": {"bg": "rgba(245, 158, 11, 0.12)", "border": "#fbbf24", "label": "P2 Phase C: Test cung / MA20"},
    "P2 Phase D": {"bg": "rgba(20, 184, 166, 0.16)", "border": "#14b8a6", "label": "P2 Phase D: Bật tăng tiếp diễn"},
    "P2 Phase E": {"bg": "rgba(6, 182, 212, 0.14)", "border": "#22d3ee", "label": "P2 Phase E: Thoát hộp tái tích lũy"},
    "S2 BUEC": {"bg": "rgba(16, 185, 129, 0.12)", "border": "#34d399", "label": "GĐ2 Nhịp 1: Backup / BUEC"},
    "S2 Markup": {"bg": "rgba(6, 182, 212, 0.10)", "border": "#06b6d4", "label": "GĐ2 Nhịp 2: Đẩy giá bền vững"},
    "S2 Climax": {"bg": "rgba(245, 158, 11, 0.15)", "border": "#f59e0b", "label": "GĐ2 Nhịp 4: Tăng quá mở rộng"},
    # Stage 3 Distribution (Top)
    "P3 Phase A": {"bg": "rgba(251, 146, 60, 0.10)", "border": "#fb923c", "label": "P3 Phase A: Buying Climax (BC)"},
    "P3 Phase B": {"bg": "rgba(249, 115, 22, 0.12)", "border": "#f97316", "label": "P3 Phase B: Churning vùng đỉnh"},
    "P3 Phase C": {"bg": "rgba(239, 68, 68, 0.14)", "border": "#f87171", "label": "P3 Phase C: Bẫy UTAD"},
    "P3 Phase D": {"bg": "rgba(220, 38, 38, 0.17)", "border": "#ef4444", "label": "P3 Phase D: SOW / LPSY xả mạnh"},
    "P3 Phase E": {"bg": "rgba(190, 18, 60, 0.20)", "border": "#e11d48", "label": "P3 Phase E: Phân phối xong (Markdown)"},
    # Stage 4 Markdown & Exhaustion
    "S4 Early": {"bg": "rgba(239, 68, 68, 0.14)", "border": "#ef4444", "label": "GĐ4 Nhịp 1: Khởi đầu Đè giá"},
    "S4 Downtrend": {"bg": "rgba(190, 18, 60, 0.15)", "border": "#e11d48", "label": "GĐ4 Nhịp 2: Đè giá kéo dài (LH/LL)"},
    "S4 Re-Dist": {"bg": "rgba(249, 115, 22, 0.14)", "border": "#f97316", "label": "GĐ4 Nhịp 3: Bẫy Tái phân phối"},
    "S4 Exhaustion": {"bg": "rgba(168, 85, 247, 0.14)", "border": "#a855f7", "label": "GĐ4 Nhịp 4: Kiệt sức cung (Chờ Phase A)"},
}


def _find_date_idx(feat: StockFeatureSeries, date_str: str) -> Optional[int]:
    if not date_str:
        return None
    return feat.date_to_idx.get(date_str)


def _add_segment(segs: List[Dict[str, Any]], feat: StockFeatureSeries, key: str, s_i: int, e_i: int) -> None:
    if e_i < s_i or s_i < 0 or e_i >= len(feat.dates):
        return
    if segs:
        prev_end = _find_date_idx(feat, segs[-1]["endDate"])
        if prev_end is not None and s_i <= prev_end:
            s_i = prev_end + 1
    if e_i < s_i:
        return
    segs.append({
        "phase": key,
        "title": PHASE_COLORS[key]["label"],
        "startDate": str(feat.dates[s_i]),
        "endDate": str(feat.dates[e_i]),
        **PHASE_COLORS[key],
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
    is_p2_active = bool(wyckoff.current_phase.endswith("(Re-Accum)") and reaccum is not None and reaccum.found)
    is_p3_active = bool(wyckoff.current_phase.endswith("(Dist)") and part3 is not None and part3.dist_phase != "NONE")
    is_s4_active = bool(
        cycle_cls is not None
        and cycle_cls.primary_cycle == CYCLE_STAGE_4
        and cycle_cls.markdown.active
        and not is_p2_active
        and not is_p3_active
    )
    part_mode = "PART3" if is_p3_active else ("PART2" if is_p2_active else ("PART4" if is_s4_active else "PART1"))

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

    # Build Phase Segments & Event Markers according to active Wyckoff mode (Part 1 / Part 2 / Part 3)
    if part_mode == "PART3":
        assert part3 is not None
        p3_start = max(start_view, idx - 32)
        if p3_start > start_view:
            _add_segment(phase_segments, feat, "Pre-Base", start_view, p3_start - 1)

        p3_ph = part3.dist_phase
        if p3_ph == "Phase A (Dist)":
            _add_segment(phase_segments, feat, "P3 Phase A", p3_start, idx)
        elif p3_ph == "Phase B (Dist)":
            b_cut = max(p3_start + 3, idx - 12)
            _add_segment(phase_segments, feat, "P3 Phase A", p3_start, b_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase B", b_cut, idx)
        elif p3_ph == "Phase C (Dist)":
            b_cut = max(p3_start + 3, idx - 16)
            c_cut = max(b_cut + 2, idx - 5)
            _add_segment(phase_segments, feat, "P3 Phase A", p3_start, b_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase B", b_cut, c_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase C", c_cut, idx)
        elif p3_ph == "Phase D (Dist)":
            b_cut = max(p3_start + 3, idx - 18)
            c_cut = max(b_cut + 2, idx - 9)
            d_cut = max(c_cut + 2, idx - 4)
            _add_segment(phase_segments, feat, "P3 Phase A", p3_start, b_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase B", b_cut, c_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase C", c_cut, d_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase D", d_cut, idx)
        else:  # Phase E (Dist)
            b_cut = max(p3_start + 2, idx - 20)
            c_cut = max(b_cut + 2, idx - 12)
            d_cut = max(c_cut + 2, idx - 6)
            e_cut = max(d_cut + 1, idx - 2)
            _add_segment(phase_segments, feat, "P3 Phase A", p3_start, b_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase B", b_cut, c_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase C", c_cut, d_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase D", d_cut, e_cut - 1)
            _add_segment(phase_segments, feat, "P3 Phase E", e_cut, idx)

    elif part_mode == "PART2":
        assert reaccum is not None
        p2_start = max(start_view, reaccum.start_idx)
        if p2_start > start_view:
            _add_segment(phase_segments, feat, "Pre-Base", start_view, p2_start - 1)
        p2_ph = wyckoff.current_phase
        span = max(2, idx - p2_start + 1)
        if p2_ph == "Phase A (Re-Accum)":
            _add_segment(phase_segments, feat, "P2 Phase A", p2_start, idx)
        elif p2_ph == "Phase B (Re-Accum)":
            b_cut = min(idx, p2_start + max(3, span // 4))
            _add_segment(phase_segments, feat, "P2 Phase A", p2_start, b_cut - 1)
            _add_segment(phase_segments, feat, "P2 Phase B", b_cut, idx)
        elif p2_ph == "Phase C (Re-Accum)":
            b_cut = min(idx - 2, p2_start + max(2, span // 4))
            c_cut = max(b_cut + 1, idx - 3)
            _add_segment(phase_segments, feat, "P2 Phase A", p2_start, b_cut - 1)
            _add_segment(phase_segments, feat, "P2 Phase B", b_cut, c_cut - 1)
            _add_segment(phase_segments, feat, "P2 Phase C", c_cut, idx)
        elif p2_ph == "Phase D (Re-Accum)":
            b_cut = min(idx - 3, p2_start + max(2, span // 4))
            c_cut = min(idx - 1, max(b_cut + 1, idx - 4))
            _add_segment(phase_segments, feat, "P2 Phase A", p2_start, b_cut - 1)
            _add_segment(phase_segments, feat, "P2 Phase B", b_cut, c_cut - 1)
            _add_segment(phase_segments, feat, "P2 Phase C", c_cut, idx - 1)
            _add_segment(phase_segments, feat, "P2 Phase D", idx, idx)
        else:  # Phase E (Re-Accum)
            b_cut = min(idx - 4, p2_start + max(2, span // 5))
            c_cut = min(idx - 2, max(b_cut + 1, idx - 5))
            d_cut = max(c_cut + 1, idx - 2)
            _add_segment(phase_segments, feat, "P2 Phase A", p2_start, b_cut - 1)
            _add_segment(phase_segments, feat, "P2 Phase B", b_cut, c_cut - 1)
            _add_segment(phase_segments, feat, "P2 Phase C", c_cut, d_cut - 1)
            _add_segment(phase_segments, feat, "P2 Phase D", d_cut, idx - 1)
            _add_segment(phase_segments, feat, "P2 Phase E", idx, idx)

        low_rel = int(np.argmin(feat.low[max(p2_start, idx - 6) : idx + 1]))
        low_i = max(p2_start, idx - 6) + low_rel
        _put_marker({
            "time": str(feat.dates[low_i]),
            "position": "belowBar",
            "color": "#fbbf24",
            "shape": "arrowUp",
            "text": "P2 TEST" if reaccum.pattern_type == "MA20_PULLBACK" else "P2 SPRING",
            "price": round(float(feat.low[low_i]), 2),
        })
        if p2_ph in ("Phase D (Re-Accum)", "Phase E (Re-Accum)"):
            _put_marker({
                "time": str(feat.dates[idx]),
                "position": "aboveBar",
                "color": "#14b8a6" if p2_ph == "Phase D (Re-Accum)" else "#22d3ee",
                "shape": "arrowUp",
                "text": "P2 DEMAND" if p2_ph == "Phase D (Re-Accum)" else reaccum.reaccum_substatus.replace("E_REACCUM_", "P2 "),
                "price": round(float(feat.high[idx]), 2),
            })

    elif part_mode == "PART4":
        assert cycle_cls is not None
        md4 = cycle_cls.markdown
        s4_start = max(start_view, idx - 35)
        if s4_start > start_view:
            _add_segment(phase_segments, feat, "Pre-Base", start_view, s4_start - 1)
        st_map = {
            "NHIP_1_EARLY": "S4 Early",
            "NHIP_2_SUSTAINED": "S4 Downtrend",
            "NHIP_3_REDIST": "S4 Re-Dist",
            "NHIP_4_EXHAUSTION": "S4 Exhaustion",
        }
        seg_key = st_map.get(md4.markdown_state, "S4 Downtrend")
        _add_segment(phase_segments, feat, seg_key, s4_start, idx)
        _put_marker({
            "time": str(feat.dates[idx]),
            "position": "belowBar" if md4.markdown_state == "NHIP_4_EXHAUSTION" else "aboveBar",
            "color": "#a855f7" if md4.markdown_state == "NHIP_4_EXHAUSTION" else "#ef4444",
            "shape": "arrowUp" if md4.markdown_state == "NHIP_4_EXHAUSTION" else "arrowDown",
            "text": "KIET SUC?" if md4.markdown_state == "NHIP_4_EXHAUSTION" else ("BAY HOI" if md4.markdown_state == "NHIP_3_REDIST" else "MARKDOWN"),
            "price": round(float(feat.low[idx] if md4.markdown_state == "NHIP_4_EXHAUSTION" else feat.high[idx]), 2),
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
    ma200_val = round(float(feat.ma200[idx]), 2) if not np.isnan(feat.ma200[idx]) else None
    rsi_val = round(float(feat.rsi14[idx]), 1)
    atr_val = round(float(feat.atr14[idx]), 2) if not np.isnan(feat.atr14[idx]) else 0.0

    # Structural levels (supports Part 1, Part 2 Re-Accum, and Part 3 Distribution envelopes)
    if is_p2_active and reaccum is not None:
        lv_found = True
        lv_window = reaccum.window_size
        lv_start = str(feat.dates[reaccum.start_idx])
        lv_end = str(feat.dates[idx])
        lv_width = round(reaccum.width_pct, 2)
        lv_sup = round(reaccum.support_level, 2)
        lv_res = round(reaccum.resistance_level, 2)
        lv_sup_lo, lv_sup_hi = round(lv_sup * 0.99, 2), round(lv_sup * 1.01, 2)
        lv_res_lo, lv_res_hi = round(lv_res * 0.99, 2), round(lv_res * 1.01, 2)
        lv_pos_pct = round(((score.close - lv_sup) / max(lv_res - lv_sup, 0.01)) * 100.0, 1)
        lv_contain = 85.0
    elif is_p3_active and part3 is not None and not base.found:
        lv_found = True
        lv_window = 20
        lv_start = str(feat.dates[max(0, idx - 19)])
        lv_end = str(feat.dates[idx])
        lv_sup = round(part3.ar_support, 2)
        lv_res = round(part3.bc_resistance, 2)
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
            "hysteresis_confirmed": cycle_cls.hysteresis_confirmed,
            "transition_note": cycle_cls.transition_note,
            "trailing_stop": risk.recommended_trailing_stop,
            "trailing_chandelier": risk.trailing_stop_chandelier,
            "trailing_ma20": risk.trailing_stop_ma20,
            "hose_stop_distance_pct": risk.hose_stop_distance_pct,
            "hose_limit_trap_risk": risk.hose_limit_trap_risk,
            "t_plus_trap_note": risk.t_plus_trap_note,
            "markup": {
                "score": cycle_cls.markup.score_total,
                "state": cycle_cls.markup.markup_state,
                "label": cycle_cls.markup.markup_label,
                "action_group": cycle_cls.markup.action_group,
                "is_continuation": cycle_cls.markup.is_continuation,
                "ext_ma20_pct": cycle_cls.markup.ext_ma20_pct,
                "ext_ma50_pct": cycle_cls.markup.ext_ma50_pct,
                "climax_risk": cycle_cls.markup.climax_risk,
                "hh_hl_count": cycle_cls.markup.hh_hl_count,
                "trailing_stop": cycle_cls.markup.trailing_stop,
                "trailing_method": cycle_cls.markup.trailing_method,
                "highlights": cycle_cls.markup.highlights,
                "false_flags": cycle_cls.markup.false_signal_flags,
            },
            "distribution_v4": {
                "score": cycle_cls.distribution_v4.risk_score,
                "phase": cycle_cls.distribution_v4.dist_phase,
                "substate": cycle_cls.distribution_v4.phase_e_substate,
                "label": cycle_cls.distribution_v4.dist_label,
                "action_group": cycle_cls.distribution_v4.action_group,
                "is_pre_breakdown": cycle_cls.distribution_v4.is_pre_breakdown,
                "reaccum_overlap_pct": cycle_cls.distribution_v4.reaccum_overlap_pct,
                "breakdown_trigger": cycle_cls.distribution_v4.breakdown_trigger,
                "invalidation_price": cycle_cls.distribution_v4.invalidation_price,
                "next_support": cycle_cls.distribution_v4.next_support_if_broken,
                "est_downside_pct": cycle_cls.distribution_v4.est_downside_pct,
            },
            "markdown": {
                "risk_score": cycle_cls.markdown.risk_score,
                "exhaustion_score": cycle_cls.markdown.exhaustion_score,
                "state": cycle_cls.markdown.markdown_state,
                "label": cycle_cls.markdown.markdown_label,
                "group_type": cycle_cls.markdown.group_type,
                "action_note": cycle_cls.markdown.action_note,
                "invalidation_price": cycle_cls.markdown.invalidation_price,
                "threatened_low": cycle_cls.markdown.threatened_low,
                "bounce_trap_resistance": cycle_cls.markdown.bounce_trap_resistance,
                "missing_phase_a": cycle_cls.markdown.missing_phase_a_signals,
                "highlights": cycle_cls.markdown.highlights,
            },
        } if cycle_cls is not None else None,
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
