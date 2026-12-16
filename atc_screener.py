"""Pre-ATC (14:30 ICT) buy/sell screener reusing exact Wyckoff V4-1 F5 rules for local web execution."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np

from config import DEFAULT_CONFIG, ScannerConfig
from data_cleaning import CleanedMarketData
from indicator_engine import MarketContext
from paper_trader import (
    DEFAULT_PAPER_RULES,
    PaperTradingRules,
    _estimate_alloc_slot,
    _evaluate_buy_signal,
    _is_eod_ceiling_locked,
    _is_eod_floor_locked,
    _safe_float,
    check_dividend_buy_block,
    compute_regime_buy_gates,
    resolve_effective_market_context,
)
from report_generator import CandidateRecord


def _check_stock_buy_gaps(
    rec: CandidateRecord,
    market_ctx: MarketContext,
    rules: PaperTradingRules,
    score_bonus: float,
    allow_part2_today: bool,
) -> List[str]:
    """Identify which V4-1 F5 buy conditions are still missing for near-buy ATC watchlists."""
    gaps: List[str] = []
    wy = rec.wyckoff
    sc = rec.score
    rk = rec.risk
    feat = rec.feat
    idx = rec.idx
    cc = rec.cycle_cls
    st_num = cc.cycle_stage_num if cc is not None else 1
    eff_ctx = resolve_effective_market_context(market_ctx, rules)
    is_sideways = eff_ctx.vnindex_regime == "SIDEWAYS"

    if st_num == 4:
        gaps.append("Đang ở GĐ 4 Đè giá")
        return gaps
    div_block = check_dividend_buy_block(feat, rk, idx, rules)
    if div_block:
        gaps.append(div_block)
    if cc is not None and (cc.distribution_v4.risk_score >= rules.block_stage3_max_risk or (st_num == 3 and cc.distribution_v4.active)):
        gaps.append(f"Cảnh báo Phân phối GĐ 3 ({cc.distribution_v4.risk_score:.0f}đ)")

    is_p2 = sc.current_phase == "Phase D (Re-Accum)" and wy.is_pre_breakout
    is_p1 = sc.current_phase == "Phase D" and wy.is_pre_breakout
    if not (is_p1 or is_p2):
        gaps.append(f"Phase hiện tại: {cc.cycle_phase if cc else wy.current_phase} (ưu tiên Phase D)")
    if is_p2 and not allow_part2_today:
        gaps.append("GĐ 2 Tái tích lũy tạm khóa khi VN-Index chưa UPTREND sạch")

    req_sc = (rules.part2_min_score if is_p2 else rules.min_score_normal) + score_bonus
    if sc.score_total < req_sc:
        gaps.append(f"Điểm nền {sc.score_total:.1f} < chuẩn {req_sc:.0f}")
    if rk.down_market_resilience <= 0.0:
        gaps.append(f"RS chịu VNI {rk.down_market_resilience:+.2f}% <= 0")
    rr_val = float(getattr(rk, "bot_capped_rr", rk.expected_rr))
    if rr_val < rules.min_expected_rr:
        gaps.append(f"R/R {rr_val:.2f}x < {rules.min_expected_rr:.2f}x")
    dist_r = sc.proximity_to_resistance_pct
    if not (rules.min_dist_to_res_pct <= dist_r <= rules.max_dist_to_res_pct):
        gaps.append(f"Cách KC {dist_r:+.1f}% ngoài vùng {rules.min_dist_to_res_pct:+.1f}..+{rules.max_dist_to_res_pct:.1f}%")
    base_min_cp = rules.sideways_min_close_pos if is_sideways else rules.min_close_pos
    min_cp = max(base_min_cp, 0.45) if is_p2 else base_min_cp
    if float(feat.close_pos[idx]) < min_cp:
        gaps.append(f"Vị trí giá trong phiên {float(feat.close_pos[idx])*100:.0f}% < {min_cp*100:.0f}%")
    if is_sideways:
        inst_net_20d_bn = (
            _safe_float(getattr(sc, "foreign_net_20d_bn", 0.0))
            + _safe_float(getattr(sc, "prop_net_20d_bn", 0.0))
        )
        if inst_net_20d_bn < rules.sideways_min_inst_net_20d_bn:
            gaps.append(f"Khối ngoại+TD 20p {inst_net_20d_bn:+.1f}t < {rules.sideways_min_inst_net_20d_bn:+.0f}t")
        ma200_arr = getattr(feat, "ma200", None)
        if ma200_arr is not None:
            ma200_val = float(ma200_arr[idx])
            if np.isnan(ma200_val) or float(feat.close[idx]) < ma200_val * rules.sideways_min_ma200_ratio:
                gaps.append(f"Giá < {rules.sideways_min_ma200_ratio*100:.0f}% MA200")
    if float(feat.vol_ratio20[idx]) < 1.0 and dist_r < 0.0:
        gaps.append(f"KL {float(feat.vol_ratio20[idx]):.2f}x < 1.3x khi chớm vượt KC")
    if _is_eod_ceiling_locked(feat, idx):
        gaps.append("Đang dư mua trần — khó khớp ATC")
    return gaps


def build_atc_buy_watchlist(
    cleaned: CleanedMarketData,
    records: List[CandidateRecord],
    market_ctx: MarketContext,
    audit_info: Dict[str, Any],
    macro_latest: Optional[Dict[str, Any]] = None,
    mkt_dist_latest: Optional[Dict[str, Any]] = None,
    paper_live: Optional[Dict[str, Any]] = None,
    config: ScannerConfig = DEFAULT_CONFIG,
    rules: PaperTradingRules = DEFAULT_PAPER_RULES,
) -> Dict[str, Any]:
    """Screen full HOSE universe for pre-ATC (14:30 ICT) buy opportunities & held-position sell alerts."""
    eff_ctx = resolve_effective_market_context(market_ctx, rules)
    gates = compute_regime_buy_gates(eff_ctx, rules, macro_info=macro_latest, mkt_dist_info=mkt_dist_latest)
    # Preserve raw-vs-effective flags on gates relative to raw market_ctx
    downgraded_ma20 = eff_ctx.vnindex_regime != market_ctx.vnindex_regime
    eff_min_target = rules.min_target_pct_uptrend if gates["is_up_regime"] else rules.min_target_pct
    live_info = paper_live or {}
    summary = live_info.get("summary") or {}
    open_positions = live_info.get("open_positions") or []
    held_codes = {str(p.get("code") or "") for p in open_positions}
    used_slots = sum(float(p.get("slot_weight", 0.5 if p.get("partial_tp_taken") else 1.0)) for p in open_positions)
    max_slots = int(gates["max_pos_allowed"])
    slots_free = round(max(0.0, float(max_slots) - used_slots), 2)
    nav_now = float(summary.get("nav_vnd") or rules.initial_capital_vnd)
    cash_now = float(summary.get("cash_vnd") or rules.initial_capital_vnd)

    # Stock-level permissive market context check so traders see clean Phase-D setups even when VNI pauses/downtrends
    permissive_ctx = MarketContext(
        date=market_ctx.date,
        vnindex_close=max(market_ctx.vnindex_close, market_ctx.vnindex_ma20),
        vnindex_ma20=market_ctx.vnindex_ma20,
        vnindex_ma50=market_ctx.vnindex_ma50,
        vnindex_ma200=market_ctx.vnindex_ma200,
        vnindex_ret_5d=market_ctx.vnindex_ret_5d,
        vnindex_ret_20d=market_ctx.vnindex_ret_20d,
        vnindex_ret_60d=market_ctx.vnindex_ret_60d,
        vnindex_regime="UPTREND",
        vn30_close=market_ctx.vn30_close,
        vn30_ret_20d=market_ctx.vn30_ret_20d,
        advances=market_ctx.advances,
        declines=market_ctx.declines,
        no_change=market_ctx.no_change,
        ceiling_stocks=market_ctx.ceiling_stocks,
        floor_stocks=market_ctx.floor_stocks,
        pct_above_ma20=market_ctx.pct_above_ma20,
        pct_above_ma50=market_ctx.pct_above_ma50,
        pct_above_ma200=market_ctx.pct_above_ma200,
        sector_stats=market_ctx.sector_stats,
    )

    rec_by_code = {r.score.code: r for r in records}
    buy_ready: List[Dict[str, Any]] = []
    near_watch: List[Dict[str, Any]] = []

    for r in records:
        if r.risk.disqualified or r.score.code in held_codes:
            continue
        cc = r.cycle_cls
        st_num = cc.cycle_stage_num if cc is not None else 1
        d3_risk = cc.distribution_v4.risk_score if cc is not None else 0.0
        d3_active = cc.distribution_v4.active if cc is not None else False
        has_fp = bool(r.wyckoff.phase_d.sos_detected or r.wyckoff.phase_d.lps_detected or r.wyckoff.phase_c.spring_detected)

        ok_bot_live, reason_live = _evaluate_buy_signal(
            r.feat,
            r.wyckoff.phase_e.status,
            r.wyckoff.is_pre_breakout,
            has_fp,
            r.risk,
            r.score,
            eff_ctx,
            r.idx,
            rules,
            score_bonus=gates["macro_score_bonus"],
            allow_part2_today=gates["allow_part2_today"],
            cycle_stage_num=st_num,
            dist_v4_risk=d3_risk,
            dist_v4_active=d3_active,
        )

        ok_setup, reason_setup = _evaluate_buy_signal(
            r.feat,
            r.wyckoff.phase_e.status,
            r.wyckoff.is_pre_breakout,
            has_fp,
            r.risk,
            r.score,
            permissive_ctx,
            r.idx,
            rules,
            score_bonus=gates["macro_score_bonus"],
            allow_part2_today=(st_num == 2 and r.score.current_phase == "Phase D (Re-Accum)"),
            cycle_stage_num=st_num,
            dist_v4_risk=d3_risk,
            dist_v4_active=d3_active,
        )

        px_adj = float(r.feat.close[r.idx])
        px_raw = float(r.feat.raw_close[r.idx])
        rr_val = round(float(getattr(r.risk, "bot_capped_rr", r.risk.expected_rr)), 2)
        eff_score = round(float(r.score.score_total if (cc is None or st_num == 1) else cc.cycle_score), 1)
        is_p2 = r.score.current_phase.endswith("(Re-Accum)") or st_num == 2

        if ok_bot_live or ok_setup:
            alloc_slot = _estimate_alloc_slot(
                gates["is_up_regime"],
                r.score.score_total,
                max(slots_free, 1.0),
                is_part2=is_p2,
            )
            alloc_vnd = min(
                nav_now * gates["pos_weight"] * alloc_slot,
                cash_now / (1.0 + config.buy_fee_rate),
                r.risk.adtv20_vnd * config.max_adtv_participation,
            )
            est_shares = int(max(0, (int(alloc_vnd / max(px_adj * 1000.0, 1.0)) // rules.lot_size) * rules.lot_size))
            gate_note = (
                "Đạt chuẩn Bot F5 MUA ngay phiên ATC"
                if (ok_bot_live and max_slots > 0 and slots_free >= 0.5)
                else (
                    "Đạt chuẩn kỹ thuật CP — Bot khóa mua do VNI DOWNTREND (chỉ tham khảo)"
                    if gates["is_fast_bear"]
                    else (
                        "Đạt chuẩn kỹ thuật CP — Bot F5 tạm khóa mua SIDEWAYS do VNI < MA20"
                        if gates["sideways_buy_paused_ma20"]
                        else (
                            "Đạt chuẩn kỹ thuật UPTREND — chưa qua lọc siết F5 SIDEWAYS (nến ≥60%, dòng tiền ≥-50t, ≥97% MA200)"
                            if eff_ctx.vnindex_regime == "SIDEWAYS" and not ok_bot_live
                            else "Đạt chuẩn kỹ thuật — chờ trống slot hoặc ngành mạnh hơn VNI"
                        )
                    )
                )
            )
            buy_ready.append({
                "code": r.score.code,
                "sector": r.score.sector,
                "stage_num": st_num,
                "phase": cc.cycle_phase if cc else r.wyckoff.current_phase,
                "raw_close": round(px_raw, 2),
                "pct_1d": round(float(r.feat.ret[r.idx] * 100.0), 2),
                "score": eff_score,
                "score_p1": round(r.score.score_total, 1),
                "dist_kc_pct": round(r.score.proximity_to_resistance_pct, 2),
                "vol_ratio20": round(r.score.vol_ratio20, 2),
                "rr": rr_val,
                "resilience": round(r.risk.down_market_resilience, 2),
                "adtv20_bn": round(r.score.adtv20_bn, 1),
                "stop_loss": round(max(r.risk.invalidation_price, px_adj * (1.0 - rules.max_stop_loss_pct)), 2),
                "target": round(max(r.risk.target_low, px_adj * (1.0 + eff_min_target)), 2),
                "bot_executable": bool(ok_bot_live and max_slots > 0 and slots_free >= 0.5),
                "est_shares": est_shares if ok_bot_live and max_slots > 0 else 0,
                "alloc_slot": alloc_slot,
                "reason": reason_live or reason_setup,
                "gate_note": gate_note,
            })
        elif st_num in (1, 2) and (cc.cycle_phase if cc else "") in ("Phase C", "Phase D") and eff_score >= 65.0:
            gap_ctx = eff_ctx if not gates["is_down_regime"] else permissive_ctx
            gaps = _check_stock_buy_gaps(r, gap_ctx, rules, gates["macro_score_bonus"], True)
            if 1 <= len(gaps) <= 3:
                near_watch.append({
                    "code": r.score.code,
                    "sector": r.score.sector,
                    "stage_num": st_num,
                    "phase": cc.cycle_phase if cc else r.wyckoff.current_phase,
                    "raw_close": round(px_raw, 2),
                    "pct_1d": round(float(r.feat.ret[r.idx] * 100.0), 2),
                    "score": eff_score,
                    "dist_kc_pct": round(r.score.proximity_to_resistance_pct, 2),
                    "vol_ratio20": round(r.score.vol_ratio20, 2),
                    "rr": rr_val,
                    "resilience": round(r.risk.down_market_resilience, 2),
                    "missing_text": "; ".join(gaps[:2]),
                    "gap_count": len(gaps),
                })

    buy_ready.sort(
        key=lambda x: (
            1 if x["bot_executable"] else 0,
            x["score_p1"],
            x["resilience"],
            x["rr"],
            x["adtv20_bn"],
        ),
        reverse=True,
    )
    near_watch.sort(key=lambda x: (x["gap_count"], -x["score"], -x["resilience"]))

    # Held-position ATC sell / cut-loss alerts (only for positions already settled >= T+3)
    sell_alerts: List[Dict[str, Any]] = []
    for pos in open_positions:
        p_code = str(pos.get("code") or "")
        rec = rec_by_code.get(p_code)
        if rec is None:
            continue
        cur_adj = float(rec.feat.close[rec.idx])
        cur_raw = float(rec.feat.raw_close[rec.idx])
        bars_held = int(pos.get("bars_held") or 0)
        if pos.get("entry_date") == cleaned.latest_date:
            continue
        bars_effective = bars_held if str(pos.get("last_updated") or "") == cleaned.latest_date else bars_held + 1
        if bars_effective < rules.min_hold_bars_t_plus:
            continue
        if _is_eod_floor_locked(rec.feat, rec.idx):
            sell_alerts.append({
                "code": p_code,
                "alert_type": "KẸT SÀN (PENDING SELL)",
                "raw_close": round(cur_raw, 2),
                "pnl_pct": round((cur_adj / max(float(pos["entry_adj_price"]), 1e-9) - 1.0) * 100.0, 2),
                "detail": "Đang bị sàn — gắn cờ chờ bán ngay khi hồi thanh khoản",
            })
            continue
        stop_px = float(pos.get("stop_price") or 0.0)
        tgt_px = float(pos.get("target_price") or 0.0)
        cc_pos = rec.cycle_cls
        reason = ""
        if cur_adj <= stop_px:
            reason = f"CẮT LỖ ATC: Giá {cur_adj:.2f} <= SL {stop_px:.2f}"
        elif cur_adj >= tgt_px and not pos.get("partial_tp_taken", False):
            reason = f"CHỐT LỜI 50% TARGET ATC: Đạt {cur_adj:.2f} >= {tgt_px:.2f}"
        elif cc_pos is not None and cc_pos.distribution_v4.active and cc_pos.distribution_v4.risk_score >= rules.stage3_exit_min_risk:
            reason = f"CẢNH BÁO PHÂN PHỐI GĐ 3 ({cc_pos.distribution_v4.risk_score:.0f}đ) — cân nhắc chốt bảo toàn"
        elif cc_pos is not None and cc_pos.cycle_stage_num == 4 and cc_pos.markdown.risk_score >= rules.stage4_invalid_min_risk:
            reason = f"VÔ HIỆU HÓA GĐ 4 ({cc_pos.markdown.risk_score:.0f}đ) — cắt thoát vị thế ở ATC"
        if reason:
            sell_alerts.append({
                "code": p_code,
                "alert_type": "BÁN / HÀNH ĐỘNG ATC",
                "raw_close": round(cur_raw, 2),
                "pnl_pct": round((cur_adj / max(float(pos["entry_adj_price"]), 1e-9) - 1.0) * 100.0, 2),
                "detail": reason,
            })

    if gates["is_fast_bear"] or max_slots <= 0:
        gate_summary = f"KHÓA MUA BOT ({market_ctx.vnindex_regime} • FastBear khóa 0 slot)"
    elif gates["sideways_buy_paused_ma20"]:
        dg_note = "Hạ từ UPTREND do VNI < MA20" if downgraded_ma20 else "SIDEWAYS dưới MA20"
        gate_summary = f"TẠM KHÓA MUA F5 ({dg_note} • giữ {used_slots:g}/{max_slots} slot)"
    elif gates["m9_triggered"]:
        gate_summary = f"SIẾT VĨ MÔ M9 (Tối đa {max_slots} slot • Trống {slots_free:g})"
    elif gates["mkt_part3_warning"]:
        gate_summary = f"CẢNH BÁO PP THỊ TRƯỜNG (Tối đa {max_slots} slot • Trống {slots_free:g})"
    else:
        gate_summary = f"MỞ MUA ATC {eff_ctx.vnindex_regime} (Tối đa {max_slots} slot • Trống {slots_free:g})"

    return {
        "scan_date": cleaned.latest_date,
        "scan_mode": str(audit_info.get("scan_mode") or "EOD_FINAL"),
        "is_provisional": bool(audit_info.get("is_provisional", False)),
        "scan_timestamp_ict": str(audit_info.get("scan_timestamp_ict") or ""),
        "session_note_vi": str(audit_info.get("session_note_vi") or ""),
        "market_gate": {
            "vnindex_regime": market_ctx.vnindex_regime,
            "effective_regime": eff_ctx.vnindex_regime,
            "downgraded_below_ma20": downgraded_ma20,
            "sideways_buy_paused_ma20": bool(gates["sideways_buy_paused_ma20"]),
            "vnindex_close": round(market_ctx.vnindex_close, 2),
            "vnindex_ma20": round(market_ctx.vnindex_ma20, 2),
            "fast_bear_active": bool(gates["is_fast_bear"]),
            "m9_active": bool(gates["m9_triggered"]),
            "mkt_part3_warning": bool(gates["mkt_part3_warning"]),
            "max_pos_allowed": max_slots,
            "used_slots": round(used_slots, 2),
            "slots_free": slots_free,
            "allow_part2_today": bool(gates["allow_part2_today"]),
            "gate_summary_vi": gate_summary,
        },
        "buy_ready_count": len(buy_ready),
        "near_watch_count": len(near_watch),
        "sell_alerts_count": len(sell_alerts),
        "buy_ready": buy_ready[:15],
        "near_watch": near_watch[:20],
        "sell_alerts": sell_alerts,
    }
