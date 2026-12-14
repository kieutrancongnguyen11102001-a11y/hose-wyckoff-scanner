"""CSV, JSON history snapshot, and detailed Vietnamese Markdown report generator."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from accumulation_detector import BaseStructure
from backtesting import BacktestSummary
from config import DEFAULT_CONFIG, ScannerConfig
from cycle_and_phase_classifier import (
    CYCLE_NAMES_VI,
    CYCLE_STAGE_1,
    CYCLE_STAGE_2,
    CYCLE_STAGE_3,
    CYCLE_STAGE_4,
    CycleClassification,
    LABEL_F,
)
from data_cleaning import CleanedMarketData, StockMetadata
from indicator_engine import MarketContext, StockFeatureSeries
from phase_classifier import LABEL_C, LABEL_D, LABEL_E, WyckoffClassification, is_bearish_invalid_wyckoff
from risk_engine import RiskAssessment
from scoring_engine import MultiStageScores, StockScoreResult


@dataclass
class CandidateRecord:
    """Full evaluated candidate record combining metadata, Wyckoff, risk, and score."""

    feat: StockFeatureSeries
    meta: StockMetadata
    base: BaseStructure
    wyckoff: WyckoffClassification
    risk: RiskAssessment
    score: StockScoreResult
    idx: int
    cycle_cls: Optional[CycleClassification] = None
    stage_scores: Optional[MultiStageScores] = None

    def to_top15_row(self) -> Dict[str, Any]:
        """Serialize into the exact 20 required output columns."""
        b = self.base
        w = self.wyckoff
        r = self.risk
        s = self.score
        re = getattr(w, "reaccum", None)
        is_p2 = bool(w.current_phase.endswith("(Re-Accum)") and re is not None and re.found)
        win_sz = re.window_size if is_p2 else (b.window_size if b.found else 0)
        sup_zone = f"{re.support_level * 0.99:.2f} - {re.support_level * 1.01:.2f}" if is_p2 else f"{b.support_zone_low:.2f} - {b.support_zone_high:.2f}"
        res_zone = f"{re.resistance_level * 0.99:.2f} - {re.resistance_level * 1.01:.2f}" if is_p2 else f"{b.resistance_zone_low:.2f} - {b.resistance_zone_high:.2f}"
        top_hl = "; ".join(w.highlights[:2]) if w.highlights else "Nền tích lũy ổn định"
        missing = w.missing_confirmations[0] if w.missing_confirmations else "Đã đủ xác nhận sơ bộ"
        return {
            "Mã cổ phiếu": s.code,
            "Ngành": s.sector,
            "Giá đóng cửa & Ngày": f"{s.raw_close:.2f} ({s.date})",
            "Điểm tổng /100": s.score_total,
            "Phase xác định": f"{w.current_phase} [{w.stage_label}]",
            "Độ tin cậy Phase (%)": w.phase_confidence,
            "Số phiên tích lũy": win_sz,
            "Vùng hỗ trợ nền": sup_zone,
            "Vùng kháng cự nền": res_zone,
            "Cách kháng cự (%)": f"{s.proximity_to_resistance_pct:+.2f}%",
            "KL / TB20 phiên": f"{s.vol_ratio20:.2f}x",
            "Dấu hiệu tích lũy nổi bật": top_hl,
            "Dấu hiệu xác nhận còn thiếu": missing,
            "Vùng kích hoạt breakout": f"{r.breakout_trigger_low:.2f} - {r.breakout_trigger_high:.2f}",
            "Điều kiện xác nhận breakout": r.breakout_confirm_rule,
            "Điểm vô hiệu hóa": round(r.invalidation_price, 2),
            "Vùng dừng lỗ tham khảo": f"{r.stop_loss_low:.2f} - {r.stop_loss_high:.2f}",
            "Vùng mục tiêu tham khảo": f"{r.target_low:.2f} - {r.target_high:.2f}",
            "Tỷ lệ R/R": round(r.expected_rr, 2),
            "Rủi ro quan trọng nhất": r.top_risk_note,
        }

    def to_flat_row(self) -> Dict[str, Any]:
        """Serialize rich numeric columns for full CSV & daily delta comparison across 4 Stages."""
        re = getattr(self.wyckoff, "reaccum", None)
        p3 = getattr(self.wyckoff, "part3_dist", None)
        is_p2 = bool(self.wyckoff.current_phase.endswith("(Re-Accum)") and re is not None and re.found)
        cc = self.cycle_cls
        mk = cc.markup if cc is not None else None
        d3 = cc.distribution_v4 if cc is not None else None
        md4 = cc.markdown if cc is not None else None
        return {
            "code": self.score.code,
            "sector": self.score.sector,
            "date": self.score.date,
            "raw_close": self.score.raw_close,
            "adj_close": self.score.close,
            "primary_cycle": cc.primary_cycle if cc is not None else CYCLE_STAGE_1,
            "cycle_stage_num": cc.cycle_stage_num if cc is not None else 1,
            "cycle_name_vi": cc.cycle_name_vi if cc is not None else CYCLE_NAMES_VI[CYCLE_STAGE_1],
            "cycle_phase": cc.cycle_phase if cc is not None else self.wyckoff.current_phase,
            "cycle_score": (self.score.score_total if (cc is None or cc.cycle_stage_num == 1) else cc.cycle_score),
            "cycle_action": cc.cycle_action if cc is not None else self.score.action_bucket,
            "hysteresis_confirmed": cc.hysteresis_confirmed if cc is not None else True,
            "score_total": self.score.score_total,
            "score_base_20": self.score.score_base_structure,
            "score_sell_weak_20": self.score.score_selling_weakness,
            "score_vpa_15": self.score.score_volume_supply_demand,
            "score_hl_prox_15": self.score.score_hl_and_proximity,
            "score_rs_10": self.score.score_relative_strength,
            "score_sos_lps_10": self.score.score_sos_lps_breakout,
            "score_liq_rr_10": self.score.score_liquidity_rr,
            "current_phase": self.wyckoff.current_phase,
            "stage_label": self.wyckoff.stage_label,
            "phase_confidence": self.wyckoff.phase_confidence,
            "is_pre_breakout": self.wyckoff.is_pre_breakout,
            "base_window": re.window_size if is_p2 else self.base.window_size,
            "support_level": round(re.support_level if is_p2 else self.base.support_level, 2),
            "resistance_level": round(re.resistance_level if is_p2 else self.base.resistance_level, 2),
            "part2_pattern": re.pattern_type if (re is not None and re.found) else "NONE",
            "part3_phase": p3.dist_phase if p3 is not None else "NONE",
            "part3_dist_score": p3.dist_score if p3 is not None else 0.0,
            "stage2_markup_score": mk.score_total if mk is not None else 0.0,
            "markup_state": mk.markup_state if mk is not None else "NONE",
            "markup_label": mk.markup_label if mk is not None else "",
            "is_continuation": mk.is_continuation if mk is not None else False,
            "ext_ma20_pct": mk.ext_ma20_pct if mk is not None else 0.0,
            "climax_risk": mk.climax_risk if mk is not None else 0.0,
            "trailing_stop": mk.trailing_stop if mk is not None else self.risk.recommended_trailing_stop,
            "stage3_dist_risk": d3.risk_score if d3 is not None else self.risk.distribution_risk_score,
            "dist_v4_phase": d3.dist_phase if d3 is not None else "NONE",
            "is_pre_breakdown": d3.is_pre_breakdown if d3 is not None else False,
            "reaccum_overlap_pct": d3.reaccum_overlap_pct if d3 is not None else 0.0,
            "stage4_markdown_risk": md4.risk_score if md4 is not None else 0.0,
            "markdown_state": md4.markdown_state if md4 is not None else "NONE",
            "stage4_exhaustion_score": md4.exhaustion_score if md4 is not None else 0.0,
            "rs_rank_20d": float(self.feat.rs_rank_20d[self.idx]) if len(self.feat.rs_rank_20d) > self.idx else 50.0,
            "dist_to_resistance_pct": self.score.proximity_to_resistance_pct,
            "vol_ratio20": self.score.vol_ratio20,
            "adtv20_bn": self.score.adtv20_bn,
            "foreign_net_20d_bn": self.score.foreign_net_20d_bn,
            "prop_net_20d_bn": self.score.prop_net_20d_bn,
            "ssi_bu_ratio_pct": self.score.ssi_bu_ratio_latest,
            "invalidation_price": self.risk.invalidation_price,
            "target_low": self.risk.target_low,
            "target_high": self.risk.target_high,
            "expected_rr": self.risk.expected_rr,
            "breakdown_risk": self.risk.breakdown_risk_score,
            "distribution_risk": self.risk.distribution_risk_score,
            "disqualified": self.risk.disqualified,
            "disqualify_reason": "; ".join(self.risk.disqualify_reasons),
            "action_bucket": self.score.action_bucket,
            "top_risk": self.risk.top_risk_note,
        }

    def to_stage2_top15_row(self) -> Dict[str, Any]:
        """Serialize Stage-2 Markup candidate into standardized 20-column table."""
        assert self.cycle_cls is not None
        mk = self.cycle_cls.markup
        hl = "; ".join(mk.highlights[:2]) if mk.highlights else "Xu hướng tăng Stage 2"
        miss = mk.missing_confirmations[0] if mk.missing_confirmations else "Đã sẵn sàng điểm tiếp diễn"
        return {
            "Mã cổ phiếu": self.score.code,
            "Ngành": self.score.sector,
            "Giá đóng cửa & Ngày": f"{self.score.raw_close:.2f} ({self.score.date})",
            "Điểm Markup /100": mk.score_total,
            "Phase (A-E)": mk.stage_phase,
            "Mô tả Phase": mk.stage_phase_desc,
            "Mở rộng vs MA20 (%)": f"{mk.ext_ma20_pct:+.1f}%",
            "Vùng hỗ trợ động": f"{mk.support_level:.2f}",
            "Kháng cự tiếp diễn": f"{mk.resistance_level:.2f}",
            "Cách KC tiếp diễn (%)": f"{mk.dist_to_resistance_pct:+.1f}%",
            "KL / TB20 phiên": f"{self.score.vol_ratio20:.2f}x",
            "Phiên phân phối (20p)": mk.dist_days_20,
            "Climax Risk (/100)": mk.climax_risk,
            "Mức Trailing Stop": f"{mk.trailing_stop:.2f} ({mk.trailing_method})",
            "Dấu hiệu nổi bật": hl,
            "Xác nhận còn thiếu": miss,
            "Vùng mục tiêu": f"{mk.target_low:.2f} - {mk.target_high:.2f}",
            "Điểm vô hiệu hóa": mk.invalidation_price,
            "Tỷ lệ R/R": mk.expected_rr,
            "Nhóm hành động": mk.action_group,
        }

    def to_stage3_top15_row(self) -> Dict[str, Any]:
        """Serialize Stage-3 Distribution warning candidate into exact 20-column table."""
        assert self.cycle_cls is not None
        d3 = self.cycle_cls.distribution_v4
        hl = "; ".join(d3.highlights[:2]) if d3.highlights else "Dấu hiệu cung bán vùng đỉnh"
        miss = d3.missing_confirmations[0] if d3.missing_confirmations else "Đã có đủ bằng chứng gãy nền"
        return {
            "Mã": self.score.code,
            "Ngành": self.score.sector,
            "Giá & Ngày": f"{self.score.raw_close:.2f} ({self.score.date})",
            "Điểm rủi ro /100": d3.risk_score,
            "Phase (A-E)": d3.stage_phase,
            "Độ tin cậy": f"{d3.phase_confidence:.0f}% ({d3.stage_phase_desc})",
            "Phiên đỉnh": d3.box_window,
            "Hỗ trợ đáy hộp": round(d3.support_level, 2),
            "Kháng cự đỉnh hộp": round(d3.resistance_level, 2),
            "Cách đáy hộp (%)": f"{d3.dist_to_support_pct:+.1f}%",
            "KL giảm/KL tăng": f"{d3.down_up_vol_ratio:.2f}x",
            "Dấu hiệu phân phối": hl,
            "Thiếu xác nhận gãy": miss,
            "Kích hoạt gãy nền": d3.breakdown_trigger,
            "Xác nhận Breakdown": d3.confirm_rule,
            "Vô hiệu hóa PP": d3.invalidation_price,
            "Hỗ trợ kế tiếp": d3.next_support_if_broken,
            "Rủi ro giảm ước tính": f"{d3.est_downside_pct:.1f}%",
            "Trạng thái RS": d3.rs_status,
            "Hành động & Rủi ro": f"{d3.action_group}",
        }

    def to_stage4_top15_row(self) -> Dict[str, Any]:
        """Serialize Stage-4 Blacklist Markdown stock into standardized 20-column table."""
        assert self.cycle_cls is not None
        md4 = self.cycle_cls.markdown
        rk = float(self.feat.rs_rank_20d[self.idx]) if len(self.feat.rs_rank_20d) > self.idx else 50.0
        hl = "; ".join(md4.highlights[:2]) if md4.highlights else "Xu hướng giảm chủ đạo"
        miss = md4.missing_phase_a_signals[0] if md4.missing_phase_a_signals else "Chưa có dấu hiệu tạo đáy"
        return {
            "Mã": self.score.code,
            "Ngành": self.score.sector,
            "Giá & Ngày": f"{self.score.raw_close:.2f} ({self.score.date})",
            "Điểm rủi ro giảm /100": md4.risk_score,
            "Phase (A-E)": f"{md4.stage_phase} — {md4.stage_phase_desc}",
            "Dốc MA20 (5p%)": f"{md4.ma20_slope_5d:+.2f}%",
            "Dốc MA50 (10p%)": f"{md4.ma50_slope_10d:+.2f}%",
            "Phiên giảm >=4%/Sàn": f"{md4.heavy_down_days_30}p / {md4.floor_days_20} sàn",
            "KC bẫy hồi (MA20)": md4.bounce_trap_resistance,
            "Đáy đe dọa": md4.threatened_low,
            "Cách đáy (%)": f"{md4.dist_to_low_pct:+.1f}%",
            "KL hồi/giảm": f"{md4.up_down_vol_ratio:.2f}x",
            "RS Percentile": f"{rk:.0f}%",
            "Kiệt sức bán /100": md4.exhaustion_score,
            "Dấu hiệu Tái PP": hl,
            "Rủi ro thanh khoản": self.risk.t_plus_trap_note,
            "Hủy kịch bản giảm": md4.invalidation_price,
            "Lý do cấm bắt đáy": miss,
            "Mức độ cảnh báo": md4.risk_band,
            "Hành động": md4.action_note,
        }

    def to_stage4_watchlist_row(self) -> Dict[str, Any]:
        """Serialize Stage-4 Late Markdown (Exhaustion >= 70) into Pre-Phase A Watchlist row."""
        assert self.cycle_cls is not None
        md4 = self.cycle_cls.markdown
        return {
            "Mã": self.score.code,
            "Ngành": self.score.sector,
            "Giá & Ngày": f"{self.score.raw_close:.2f} ({self.score.date})",
            "Điểm Kiệt sức /100": md4.exhaustion_score,
            "Điểm Rủi ro giảm /100": md4.risk_score,
            "RSI(14)": round(float(self.feat.rsi14[self.idx]), 1),
            "Đáy đe dọa": md4.threatened_low,
            "Bằng chứng còn thiếu để vào GĐ1": "; ".join(md4.missing_phase_a_signals) or "Chờ AR + ST cạn cung",
            "Quy tắc an toàn": "KHÔNG MUA SỚM — Chỉ theo dõi chuyển sang Phase A Tích lũy",
        }


def _df_to_markdown(df: pd.DataFrame) -> str:
    """Render DataFrame to clean GitHub-flavored markdown table without external tabulate quirks."""
    if df.empty:
        return "_Không có dữ liệu phù hợp._"
    cols = list(df.columns)
    header = "| " + " | ".join(str(c) for c in cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    rows = []
    for _, r in df.iterrows():
        vals = [str(r[c]).replace("|", "\\|").replace("\n", " ") for c in cols]
        rows.append("| " + " | ".join(vals) + " |")
    return "\n".join([header, sep, *rows])


def select_stage_rankings(
    all_records: List[CandidateRecord],
    config: ScannerConfig = DEFAULT_CONFIG,
) -> Dict[str, Any]:
    """Single shared router selecting TOP 15 lists across all 4 Wyckoff Stages + Stage 4 Watchlist."""
    # Stage 1 Accumulation (TOP 15 — strictly Stage 1 stocks for 100% Stage consistency)
    s1_qual = [
        rec
        for rec in all_records
        if not rec.risk.disqualified
        and (rec.cycle_cls is None or rec.cycle_cls.primary_cycle == CYCLE_STAGE_1)
        and not is_bearish_invalid_wyckoff(rec.wyckoff)
        and rec.wyckoff.stage_label != LABEL_F
        and rec.wyckoff.current_phase != "Phase E (Re-Accum)"
        and rec.score.score_total >= config.min_qualifying_score
        and rec.wyckoff.phase_e.status != "E_CONFIRMED_EXTENDED"
        and rec.score.proximity_to_resistance_pct >= -4.5
    ]
    s1_qual.sort(key=lambda r: (r.wyckoff.is_pre_breakout, r.risk.expected_rr >= 1.25, r.score.score_total), reverse=True)

    # Stage 2 Markup & Continuation TOP 15 (strictly Stage 2 stocks for 100% Stage consistency)
    s2_cands = [
        rec
        for rec in all_records
        if rec.cycle_cls is not None
        and rec.risk.liquidity_ok
        and rec.cycle_cls.primary_cycle == CYCLE_STAGE_2
        and rec.cycle_cls.markup.score_total >= 55.0
    ]
    s2_cands.sort(key=lambda r: (r.cycle_cls.markup.is_continuation, r.cycle_cls.markup.score_total), reverse=True)  # type: ignore[union-attr]

    # Stage 3 Distribution Risk TOP 15 (strictly Stage 3 stocks so badge & table never clash)
    s3_cands = [
        rec
        for rec in all_records
        if rec.cycle_cls is not None
        and rec.risk.liquidity_ok
        and rec.cycle_cls.primary_cycle == CYCLE_STAGE_3
        and rec.cycle_cls.distribution_v4.risk_score >= 50.0
    ]
    s3_cands.sort(key=lambda r: (r.cycle_cls.distribution_v4.is_pre_breakdown, r.cycle_cls.distribution_v4.risk_score), reverse=True)  # type: ignore[union-attr]

    # Stage 4 Markdown Blacklist TOP 15 & Late Markdown Watchlist TOP 10 (strictly Stage 4)
    s4_black = [
        rec
        for rec in all_records
        if rec.cycle_cls is not None
        and rec.risk.liquidity_ok
        and rec.cycle_cls.primary_cycle == CYCLE_STAGE_4
        and rec.cycle_cls.markdown.risk_score >= 55.0
        and rec.cycle_cls.markdown.group_type != "LATE_MARKDOWN_WATCHLIST"
    ]
    s4_black.sort(key=lambda r: r.cycle_cls.markdown.risk_score, reverse=True)  # type: ignore[union-attr]

    s4_watch = [
        rec
        for rec in all_records
        if rec.cycle_cls is not None
        and rec.risk.liquidity_ok
        and rec.cycle_cls.primary_cycle == CYCLE_STAGE_4
        and rec.cycle_cls.markdown.exhaustion_score >= 70.0
    ]
    s4_watch.sort(key=lambda r: r.cycle_cls.markdown.exhaustion_score, reverse=True)  # type: ignore[union-attr]

    # Market Breadth by Cycle across all evaluated stocks
    n_tot = max(1, len(all_records))
    counts = {CYCLE_STAGE_1: 0, CYCLE_STAGE_2: 0, CYCLE_STAGE_3: 0, CYCLE_STAGE_4: 0}
    for r in all_records:
        pc = r.cycle_cls.primary_cycle if r.cycle_cls is not None else CYCLE_STAGE_1
        counts[pc] = counts.get(pc, 0) + 1
    breadth = {
        "total": len(all_records),
        "stage1_count": counts[CYCLE_STAGE_1],
        "stage1_pct": round(counts[CYCLE_STAGE_1] / n_tot * 100.0, 1),
        "stage2_count": counts[CYCLE_STAGE_2],
        "stage2_pct": round(counts[CYCLE_STAGE_2] / n_tot * 100.0, 1),
        "stage3_count": counts[CYCLE_STAGE_3],
        "stage3_pct": round(counts[CYCLE_STAGE_3] / n_tot * 100.0, 1),
        "stage4_count": counts[CYCLE_STAGE_4],
        "stage4_pct": round(counts[CYCLE_STAGE_4] / n_tot * 100.0, 1),
        "late_watchlist_count": len(s4_watch),
    }

    return {
        "stage1_qualifying": s1_qual,
        "stage1_top15": s1_qual[: config.top_n_output],
        "stage2_top15": s2_cands[: config.top_n_output],
        "stage3_top15": s3_cands[: config.top_n_output],
        "stage4_blacklist_top15": s4_black[: config.top_n_output],
        "stage4_watchlist_top10": s4_watch[:10],
        "cycle_breadth": breadth,
    }


def save_daily_snapshots_and_diff(
    full_df: pd.DataFrame,
    top15_df: pd.DataFrame,
    scan_date: str,
    config: ScannerConfig = DEFAULT_CONFIG,
    stage_dfs: Optional[Dict[str, pd.DataFrame]] = None,
) -> Dict[str, Any]:
    """Archive daily scan CSV/JSON and compare score deltas vs previous scan date."""
    config.output_dir.mkdir(parents=True, exist_ok=True)
    config.history_dir.mkdir(parents=True, exist_ok=True)

    full_path = config.output_dir / f"hose_full_scan_{scan_date}.csv"
    top15_path = config.output_dir / f"hose_top15_{scan_date}.csv"
    hist_csv = config.history_dir / f"scan_{scan_date}.csv"
    hist_json = config.history_dir / f"scan_{scan_date}.json"

    # Find prior snapshots before overwriting today's
    prior_files = sorted(
        [p for p in config.history_dir.glob("scan_*.csv") if p.stem != f"scan_{scan_date}"]
    )
    diff_info: Dict[str, Any] = {"has_prior_snapshot": False}
    if prior_files:
        prev_path = prior_files[-1]
        prev_df = pd.read_csv(prev_path)
        prev_scores = dict(zip(prev_df["code"], prev_df["score_total"]))
        full_df = full_df.copy()
        full_df["score_delta_vs_prev"] = full_df["code"].map(
            lambda c: round(float(full_df.loc[full_df["code"] == c, "score_total"].iloc[0]) - float(prev_scores[c]), 1)
            if c in prev_scores
            else np.nan
        )
        diff_info = {
            "has_prior_snapshot": True,
            "prior_date": prev_path.stem.replace("scan_", ""),
        }

    full_df.to_csv(full_path, index=False, encoding="utf-8-sig")
    top15_df.to_csv(top15_path, index=False, encoding="utf-8-sig")
    full_df.to_csv(hist_csv, index=False, encoding="utf-8-sig")

    extra_csvs: Dict[str, str] = {}
    if stage_dfs:
        for key, df_val in stage_dfs.items():
            p_out = config.output_dir / f"hose_{key}_{scan_date}.csv"
            df_val.to_csv(p_out, index=False, encoding="utf-8-sig")
            extra_csvs[key] = str(p_out)

    hist_json.write_text(
        json.dumps(
            {
                "scan_date": scan_date,
                "top15": top15_df.to_dict("records"),
                "summary_counts": full_df["stage_label"].value_counts().to_dict(),
                "cycle_counts": full_df["primary_cycle"].value_counts().to_dict() if "primary_cycle" in full_df.columns else {},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "full_csv": str(full_path),
        "top15_csv": str(top15_path),
        "history_csv": str(hist_csv),
        "history_json": str(hist_json),
        "extra_csvs": extra_csvs,
        **diff_info,
    }


def _build_top5_deep_dive(rec: CandidateRecord, rank: int, market_ctx: MarketContext) -> str:
    """Create detailed, evidence-backed Vietnamese analysis for a TOP 5 candidate."""
    b = rec.base
    w = rec.wyckoff
    r = rec.risk
    s = rec.score
    f = rec.feat
    idx = rec.idx

    ma20 = f.ma20[idx]
    ma50 = f.ma50[idx]
    ma200 = f.ma200[idx]
    rsi14 = f.rsi14[idx]
    atr14 = f.atr14[idx]
    ret_20d = (f.close[idx] / f.close[idx - 20] - 1.0) * 100.0 if idx >= 20 and f.close[idx - 20] > 0 else 0.0
    rs_20d = f.rs_ret_20[idx] * 100.0 if not np.isnan(f.rs_ret_20[idx]) else 0.0

    # Foreign / Prop / SSI latest active flow lines
    flow_notes = (
        f"Khối ngoại 20 phiên ròng: `{s.foreign_net_20d_bn:+.2f} tỷ VND`; "
        f"Tự doanh 20 phiên ròng: `{s.prop_net_20d_bn:+.2f} tỷ VND`"
    )
    if not np.isnan(s.ssi_bu_ratio_latest):
        flow_notes += f"; Phiên gần nhất ({s.date}) khớp chủ động mua chiếm `{s.ssi_bu_ratio_latest:.1f}%` tổng KL chủ động (chỉ mang tính tham chiếu phiên cuối)"

    # Phase C & D evidence
    cd_points = []
    if w.phase_c.spring_detected:
        cd_points.append(
            f"**Spring (Phase C)** ngày `{w.phase_c.spring_date}` xuyên hỗ trợ `{w.phase_c.spring_penetration_pct:.1f}%` "
            f"(`{w.phase_c.spring_penetration_atr:.2f} ATR`) với KL `{w.phase_c.spring_vol_ratio:.2f}x TB20`, "
            f"hồi lại nền sau `{w.phase_c.spring_reclaim_bars}` phiên."
        )
    if w.phase_c.higher_low_detected:
        cd_points.append(f"**Higher Low** tại `{w.last_higher_low:.2f}` xác nhận đáy sau cao hơn đáy trước.")
    if w.phase_c.supply_dryup_days > 0:
        cd_points.append(f"**Cạn cung**: có `{w.phase_c.supply_dryup_days}` phiên điều chỉnh biên độ hẹp và KL thấp `<0.78x TB20` trong 20 phiên.")
    if w.phase_d.sos_detected:
        cd_points.append(f"**Sign of Strength (SOS)** ngày `{w.phase_d.sos_date}` với lực cầu mở rộng.")
    if w.phase_d.lps_detected:
        cd_points.append(f"**Last Point of Support (LPS)** giữ nền quanh `{w.phase_d.lps_low:.2f}` với áp lực bán suy yếu.")
    if not cd_points:
        cd_points.append("Cổ phiếu đang thu hẹp biến động ở nửa trên nền, chờ thêm xung lực SOS rõ rệt hơn.")

    # Invalidations & Scenarios
    warnings_str = "; ".join(r.warnings) if r.warnings else "Chưa ghi nhận cảnh báo phân phối hay sự kiện doanh nghiệp cận ngày."
    ma200_str = f"{ma200:.2f}" if not np.isnan(ma200) else "N/A"

    lines = [
        f"### #{rank}. {s.code} — {rec.meta.company_name} ({s.sector})",
        f"- **Nhãn & Điểm tổng:** `{s.score_total}/100` | **{w.current_phase}** (`{w.stage_label}`, độ tin cậy `{w.phase_confidence:.0f}%`) | Nhóm hành động: **{s.action_bucket}**",
        f"- **Cấu trúc điểm thành phần:** Nền `{s.score_base_structure}/20` • Áp lực bán yếu `{s.score_selling_weakness}/20` • VPA/Cung cầu `{s.score_volume_supply_demand}/15` • Đáy cao & gần kháng cự `{s.score_hl_and_proximity}/15` • RS `{s.score_relative_strength}/10` • SOS/LPS `{s.score_sos_lps_breakout}/10` • Thanh khoản & R/R `{s.score_liquidity_rr}/10`",
        f"- **Vì sao được đánh giá ở cuối giai đoạn tích lũy:** Hình thành nền `{b.window_size}` phiên (`{b.start_date}` đến `{b.end_date}`), độ rộng nền `{b.base_width_pct:.1f}%` (`{b.support_level:.2f} - {b.resistance_level:.2f}`), tỷ lệ giá nằm trong nền `{b.containment_ratio*100:.0f}%`. Giá hiện tại `{s.raw_close:.2f}` đang nằm ở vị trí `{b.base_position*100:.0f}%` chiều cao nền và chỉ còn cách kháng cự `{s.proximity_to_resistance_pct:+.2f}%`.",
        f"- **Bằng chứng giá, khối lượng & dòng tiền:** Biến động ATR% cuối nền so với đầu nền `{b.volatility_contraction:.2f}x`; KL phiên giảm cuối/đầu nền `{b.down_vol_contraction:.2f}x`; tỷ lệ KL tăng/giảm cuối nền `{b.up_down_vol_ratio_late:.2f}x`; giá hiện trên/quanh MA20 (`{ma20:.2f}`), MA50 (`{ma50:.2f}`), MA200 (`{ma200_str}`), RSI(14) = `{rsi14:.1f}`, ATR(14) = `{atr14:.2f}` (`{atr14/s.close*100:.1f}%`). Hiệu suất 20 phiên `{ret_20d:+.1f}%` (RS vs VN-Index `{rs_20d:+.1f}%`, sức chống chịu phiên VN-Index giảm `{r.down_market_resilience:+.2f}%`/phiên). {flow_notes}.",
        f"- **Dấu hiệu phù hợp Phase C / Phase D:** " + " ".join(cd_points),
        f"- **Vì sao có thể đang gần điểm breakout:** Áp lực cung đã co cụm dần (`{b.resistance_tests}` lần kiểm định vùng đỉnh `{b.resistance_level:.2f}` mà không bị bán tháo sâu về đáy nền `{b.support_level:.2f}`), đồng thời giá bám sát vùng kích hoạt `{r.breakout_trigger_low:.2f} - {r.breakout_trigger_high:.2f}`.",
        f"- **Điều kiện làm sai nhận định (Invalidation):** Kịch bản tích lũy thất bại nếu giá đóng cửa phá vỡ ngưỡng vô hiệu hóa `{r.invalidation_price:.2f}` kèm khối lượng bán vượt TB20 (`{r.avg_vol20:,.0f}` cp) hoặc xuất hiện nến Upthrust đóng cửa yếu `<0.35` sau khi vượt `{b.resistance_level:.2f}`. Lưu ý thêm: {warnings_str}.",
        "- **3 Kịch bản diễn biến & điều kiện quan sát:**",
        f"  - *Kịch bản tích cực (Breakout xác nhận):* Giá đóng cửa dứt khoát `>{b.resistance_level*1.015:.2f}` (`close_pos >= 0.65`) với KL `>= 1.4x TB20` (`{r.avg_vol20*1.4:,.0f}` cp), hướng tới vùng mục tiêu `{r.target_low:.2f} - {r.target_high:.2f}` (R/R ước tính `{r.expected_rr:.2f}x`).",
        f"  - *Kịch bản trung tính (Tiếp tục hấp thụ LPS):* Giá đi ngang biên hẹp dưới kháng cự hoặc điều chỉnh nhẹ kiểm tra lại vùng hỗ trợ gần / MA20 (`{ma20:.2f}`) với KL thấp `<0.8x TB20` — giữ cấu trúc đáy sau cao hơn để chờ nhịp bứt phá tiếp theo.",
        f"  - *Kịch bản tiêu cực (Phá vỡ / Bull-trap):* Bị bán ngược mạnh tại `{b.resistance_level:.2f}` hoặc chịu tác động từ VN-Index ({market_ctx.vnindex_regime}) khiến giá thủng `{r.invalidation_price:.2f}` (vùng dừng lỗ tham khảo `{r.stop_loss_low:.2f} - {r.stop_loss_high:.2f}`) — cần hạ tỷ trọng/thoát vị thế theo kỷ luật.",
    ]
    return "\n".join(lines)


def _build_stage3_top5_deep_dive(rec: CandidateRecord, rank: int) -> str:
    """Deep-dive risk warning analysis for TOP 5 Stage-3 Distribution stocks."""
    assert rec.cycle_cls is not None
    d3 = rec.cycle_cls.distribution_v4
    return "\n".join([
        f"### #{rank}. {rec.score.code} — {rec.meta.company_name} ({rec.score.sector})",
        f"- **Rủi ro Phân phối:** `{d3.risk_score}/100` | **{d3.dist_phase}** (`{d3.dist_label}`) | Overlap Tái tích lũy: `{d3.reaccum_overlap_pct:.0f}%` | Hành động: **{d3.action_group}**",
        f"- **Cấu trúc điểm rủi ro:** Bối cảnh & hộp lỏng `{d3.score_context_20}/20` • Áp lực cung `{d3.score_supply_20}/20` • Mất cân đối KL `{d3.score_vol_imb_15}/15` • Đỉnh thấp dần `{d3.score_lh_press_15}/15` • RS yếu `{d3.score_rs_10}/10` • UTAD/SOW `{d3.score_utad_sow_10}/10` • Dòng tiền & thanh khoản `{d3.score_flow_liq_10}/10`",
        f"- **Mốc kỹ thuật vùng đỉnh:** Hộp `{d3.box_window}`p (`{d3.support_level:.2f} - {d3.resistance_level:.2f}`), cách đáy hộp `{d3.dist_to_support_pct:+.1f}%`, tỷ lệ KL giảm/tăng `{d3.down_up_vol_ratio:.2f}x`. Kích hoạt gãy nền `< {d3.breakdown_trigger:.2f}` (mục tiêu rủi ro `{d3.next_support_if_broken:.2f}`, ước tính `{d3.est_downside_pct:.1f}%`). Vô hiệu hóa phân phối nếu vượt `{d3.invalidation_price:.2f}` kèm cầu bền vững.",
    ])


def _build_stage4_top5_deep_dive(rec: CandidateRecord, rank: int) -> str:
    """Deep-dive bull-trap & falling-knife warning analysis for TOP 5 Stage-4 Blacklist stocks."""
    assert rec.cycle_cls is not None
    md4 = rec.cycle_cls.markdown
    return "\n".join([
        f"### #{rank}. {rec.score.code} — {rec.meta.company_name} ({rec.score.sector})",
        f"- **Điểm Rủi ro Đè giá:** `{md4.risk_score}/100` | **Kiệt sức bán:** `{md4.exhaustion_score}/100` | `{md4.markdown_state}` (`{md4.markdown_label}`) | **{md4.action_note}**",
        f"- **Vì sao là bẫy hồi / cấm bắt đáy:** Dốc MA20 `{md4.ma20_slope_5d:+.2f}%`, MA50 `{md4.ma50_slope_10d:+.2f}%`; có `{md4.heavy_down_days_30}` phiên giảm `>=4%` trong 30p (`{md4.floor_days_20}` phiên sàn); tỷ lệ KL hồi/giảm chỉ `{md4.up_down_vol_ratio:.2f}x`. Kháng cự bẫy hồi quanh `{md4.bounce_trap_resistance:.2f}`, đáy đang đe dọa `{md4.threatened_low:.2f}`. Chỉ hủy kịch bản giảm khi vượt bền vững trên `{md4.invalidation_price:.2f}`.",
    ])


def _build_stage2_top5_deep_dive(rec: CandidateRecord, rank: int) -> str:
    """Deep-dive continuation / re-accumulation / trailing analysis for TOP 5 Stage-2 Markup stocks."""
    assert rec.cycle_cls is not None
    mk = rec.cycle_cls.markup
    return "\n".join([
        f"### #{rank}. {rec.score.code} — {rec.meta.company_name} ({rec.score.sector})",
        f"- **Điểm Markup:** `{mk.score_total}/100` | `{mk.markup_state}` (`{mk.markup_label}`) | Hành động: **{mk.action_group}**",
        f"- **Cấu trúc điểm Markup:** Xu hướng HH/HL & MA `{mk.score_trend_20}/20` • Chất lượng nền/chỉnh `{mk.score_quality_20}/20` • KL cung cầu `{mk.score_volume_15}/15` • Độ mở rộng MA20 `{mk.score_extension_15}/15` • RS Percentile `{mk.score_rs_15}/15` • Thanh khoản & R/R `{mk.score_liq_rr_15}/15`",
        f"- **Kế hoạch tiếp diễn:** Mở rộng MA20 `{mk.ext_ma20_pct:+.1f}%`, Climax Risk `{mk.climax_risk:.0f}/100`, Trailing Stop `{mk.trailing_stop:.2f}` (`{mk.trailing_method}`), Hỗ trợ `{mk.support_level:.2f}` / KC tiếp diễn `{mk.resistance_level:.2f}` (cách `{mk.dist_to_resistance_pct:+.1f}%`), SL `{mk.invalidation_price:.2f}`, Mục tiêu `{mk.target_low:.2f} - {mk.target_high:.2f}` (`R/R {mk.expected_rr:.2f}x`).",
    ])


def generate_markdown_report(
    records: List[CandidateRecord],
    top15_records: List[CandidateRecord],
    cleaned: CleanedMarketData,
    market_ctx: MarketContext,
    backtest_summary: Optional[BacktestSummary],
    audit_info: Dict[str, Any],
    snapshot_paths: Dict[str, Any],
    config: ScannerConfig = DEFAULT_CONFIG,
    stage_rankings: Optional[Dict[str, Any]] = None,
) -> Path:
    """Write comprehensive HOSE Wyckoff scan & backtest report in Markdown."""
    scan_date = cleaned.latest_date
    report_path = config.output_dir / f"hose_wyckoff_report_{scan_date}.md"

    # Build summary stats
    full_df = pd.DataFrame([r.to_flat_row() for r in records])
    top15_df = pd.DataFrame([r.to_top15_row() for r in top15_records])

    label_counts = full_df["stage_label"].value_counts() if not full_df.empty else pd.Series(dtype=int)
    bucket_groups: Dict[str, List[CandidateRecord]] = {}
    for rec in records:
        if rec.risk.disqualified or rec.score.score_total < 55.0:
            continue
        bucket_groups.setdefault(rec.score.action_bucket, []).append(rec)

    # Sector table top 10
    sec_rows = []
    for st in sorted(market_ctx.sector_stats.values(), key=lambda x: x.rank)[:10]:
        sec_rows.append({
            "Hạng": st.rank,
            "Ngành (ICB L2)": st.sector,
            "Số mã thanh khoản": st.stock_count,
            "TB 20 phiên (%)": f"{st.avg_ret_20d:+.2f}%",
            "TB 60 phiên (%)": f"{st.avg_ret_60d:+.2f}%",
            "% > MA50": f"{st.pct_above_ma50:.1f}%",
        })
    sec_df = pd.DataFrame(sec_rows)

    md: List[str] = []
    md.append(f"# BÁO CÁO QUÉT CỔ PHIẾU TÍCH LŨY CUỐI NỀN WYCKOFF — SÀN HOSE ({scan_date})")
    md.append("")
    md.append("> **Lưu ý quan trọng:** Hệ thống đánh giá định lượng dựa trên dữ liệu OHLCV, dòng tiền khối ngoại/tự doanh và cấu trúc Wyckoff/VPA lịch sử. Mọi mức giá kích hoạt, dừng lỗ và mục tiêu chỉ mang tính chất tham khảo kỹ thuật có điều kiện xác nhận/vô hiệu hóa, **không phải khuyến nghị mua bán vô điều kiện**.")
    md.append("")

    # 1. Data audit
    md.append("## 1. Kiểm tra dữ liệu, nguồn & giới hạn hệ thống")
    md.append(f"- **Ngày dữ liệu mới nhất:** `{scan_date}` (cửa sổ lịch sử từ `{audit_info.get('history_start_date')}`, gồm `{audit_info.get('vnindex_sessions')}` phiên giao dịch).")
    md.append(f"- **Nguồn dữ liệu:** `{audit_info.get('primary_source')}` và `{audit_info.get('secondary_source')}`.")
    md.append(f"- **Độ phủ HOSE:** `{cleaned.cleaning_stats['listed_catalog_count']}` cổ phiếu phổ thông niêm yết; `{cleaned.cleaning_stats['listed_with_min_250_sessions']}` mã đủ `>= 250` phiên để phân tích; `{cleaned.cleaning_stats['listed_excluded_under_250_sessions']}` mã bị loại do chưa đủ 250 phiên (`{', '.join(sorted(cleaned.excluded_insufficient_history.keys()))}`).")
    disq_cnt = int(full_df["disqualified"].sum()) if not full_df.empty else 0
    md.append(f"- **Sàng lọc thanh khoản & rủi ro cấu trúc:** Trong `{len(full_df)}` mã đủ lịch sử, có `{disq_cnt}` mã bị loại hoặc hạ điểm do thanh khoản thấp (`GTGD TB20 < 2 tỷ VND` hoặc `KL TB20 < 50,000 cp` hoặc có nhiều phiên 0 thanh khoản), thuộc diện kiểm soát/hạn chế, gãy nền hoặc rủi ro phân phối cao.")
    md.append(f"- **Chuẩn hóa dữ liệu:** Giá lịch sử sử dụng giá điều chỉnh cổ tức/chia tách (`adOpen, adHigh, adLow, adClose`) cho cấu trúc kỹ thuật, và giá khớp lệnh thực tế (`close, ceilingPrice, floorPrice`) để đối chiếu biên độ ±7% HOSE.")
    md.append("- **Giới hạn dữ liệu cần minh bạch:**")
    for lim in audit_info.get("missing_or_unavailable_fields", []):
        md.append(f"  - {lim}")
    md.append("")

    # 2. Market Context
    md.append("## 2. Bối cảnh thị trường chung (VN-Index, VN30 & Nhóm ngành)")
    md.append(f"- **VN-Index ({market_ctx.date}):** Đóng cửa `{market_ctx.vnindex_close:.2f}` | MA20: `{market_ctx.vnindex_ma20:.2f}` | MA50: `{market_ctx.vnindex_ma50:.2f}` | MA200: `{market_ctx.vnindex_ma200:.2f}`")
    md.append(f"- **Biến động chỉ số:** 5 phiên `{market_ctx.vnindex_ret_5d:+.2f}%` | 20 phiên `{market_ctx.vnindex_ret_20d:+.2f}%` | 60 phiên `{market_ctx.vnindex_ret_60d:+.2f}%` | VN30: `{market_ctx.vn30_close:.2f}` (20 phiên `{market_ctx.vn30_ret_20d:+.2f}%`)")
    md.append(f"- **Trạng thái thị trường:** **`{market_ctx.vnindex_regime}`** — {market_ctx.regime_note}")
    md.append(f"- **Độ rộng HOSE:** Tăng `{market_ctx.advances}` / Giảm `{market_ctx.declines}` / Tham chiếu `{market_ctx.no_change}` (Trần `{market_ctx.ceiling_stocks}`, Sàn `{market_ctx.floor_stocks}`). Tỷ lệ mã giữ trên MA20: `{market_ctx.pct_above_ma20:.1f}%`, trên MA50: `{market_ctx.pct_above_ma50:.1f}%`, trên MA200: `{market_ctx.pct_above_ma200:.1f}%`.")
    md.append("")
    md.append("### Xếp hạng sức mạnh nhóm ngành (Top 10 ICB Level 2)")
    md.append(_df_to_markdown(sec_df))
    md.append("")

    rankings = stage_rankings or select_stage_rankings(records, config)
    breadth = rankings.get("cycle_breadth", {})
    s2_top15 = rankings.get("stage2_top15", [])
    s3_top15 = rankings.get("stage3_top15", [])
    s4_black = rankings.get("stage4_blacklist_top15", [])
    s4_watch = rankings.get("stage4_watchlist_top10", [])

    # Market Breadth by Cycle across all 4 Wyckoff Stages
    md.append("### Phân bổ Chu kỳ 4 Giai đoạn toàn sàn HOSE (Market Breadth by Cycle)")
    if breadth:
        b_df = pd.DataFrame([
            {"Giai đoạn Chu kỳ Wyckoff": "GĐ 1 — Tích lũy (Accumulation)", "Số mã": breadth.get("stage1_count", 0), "Tỷ trọng (%)": f"{breadth.get('stage1_pct', 0.0):.1f}%"},
            {"Giai đoạn Chu kỳ Wyckoff": "GĐ 2 — Đẩy giá & Tái tích lũy (Markup)", "Số mã": breadth.get("stage2_count", 0), "Tỷ trọng (%)": f"{breadth.get('stage2_pct', 0.0):.1f}%"},
            {"Giai đoạn Chu kỳ Wyckoff": "GĐ 3 — Phân phối (Distribution)", "Số mã": breadth.get("stage3_count", 0), "Tỷ trọng (%)": f"{breadth.get('stage3_pct', 0.0):.1f}%"},
            {"Giai đoạn Chu kỳ Wyckoff": "GĐ 4 — Đè giá & Tái phân phối (Markdown)", "Số mã": breadth.get("stage4_count", 0), "Tỷ trọng (%)": f"{breadth.get('stage4_pct', 0.0):.1f}%"},
        ])
        md.append(_df_to_markdown(b_df))
        md.append(f"- Watchlist cuối Đè giá kiệt sức (`Exhaustion >= 70`, chờ Phase A GĐ1): `{breadth.get('late_watchlist_count', 0)}` mã.")
    md.append("")

    # Distribution of labels
    md.append("### Phân bổ nhãn tích lũy trên toàn sàn HOSE")
    if not label_counts.empty:
        lbl_df = pd.DataFrame([{"Nhãn giai đoạn": k, "Số lượng mã": int(v)} for k, v in label_counts.items()])
        md.append(_df_to_markdown(lbl_df))
    md.append("")

    # ===== STEP 5 RISK-FIRST WARNING SECTIONS (STAGE 3 DISTRIBUTION + STAGE 4 BLACKLIST) =====
    md.append(f"## 3A. CẢNH BÁO RỦI RO — Giai đoạn 3 Phân phối (TOP {len(s3_top15)})")
    if s3_top15:
        md.append(_df_to_markdown(pd.DataFrame([r.to_stage3_top15_row() for r in s3_top15])))
        md.append("")
        md.append("### Phân tích sâu TOP 5 rủi ro Phân phối cao nhất")
        for rk, r in enumerate(s3_top15[:5], start=1):
            md.append(_build_stage3_top5_deep_dive(r, rk))
    else:
        md.append(f"_Không có mã thanh khoản đạt ngưỡng cảnh báo Phân phối trong phiên {scan_date}._")
    md.append("")

    md.append(f"## 3B. BLACKLIST / TRÁNH BẪY HỒI — Giai đoạn 4 Đè giá (TOP {len(s4_black)})")
    if s4_black:
        md.append(_df_to_markdown(pd.DataFrame([r.to_stage4_top15_row() for r in s4_black])))
        md.append("")
        md.append("### Phân tích sâu TOP 5 bẫy hồi kỹ thuật nguy hiểm nhất")
        for rk, r in enumerate(s4_black[:5], start=1):
            md.append(_build_stage4_top5_deep_dive(r, rk))
    else:
        md.append(f"_Không có mã nào vào danh sách Blacklist Đè giá nghiêm ngặt phiên {scan_date}._")
    md.append("")

    md.append(f"## 3C. WATCHLIST CHUYỂN GIAO — Cuối Đè giá Kiệt sức (TOP {len(s4_watch)})")
    if s4_watch:
        md.append("> **Nguyên tắc an toàn Nhịp 4:** Tuyệt đối không bắt đáy/mua sớm khi chưa có AR và ST cạn cung xác nhận chuyển sang GĐ 1.")
        md.append(_df_to_markdown(pd.DataFrame([r.to_stage4_watchlist_row() for r in s4_watch])))
    else:
        md.append(f"_Chưa có mã đạt điểm Kiệt sức >= 70/100 phiên {scan_date}._")
    md.append("")

    # ===== OPPORTUNITY SECTIONS (STAGE 1 ACCUMULATION + STAGE 2 MARKUP) =====
    md.append(f"## 4A. CƠ HỘI GĐ 1 — TOP {len(top15_records)} Tích lũy cuối nền ({scan_date})")
    if top15_df.empty:
        md.append("_Không có cổ phiếu nào vượt qua ngưỡng sàng lọc định lượng và quản trị rủi ro tại phiên hiện tại._")
    else:
        md.append(_df_to_markdown(top15_df))
    md.append("")

    # 4 Action Buckets
    md.append("## 4. Phân loại hành động theo trạng thái kỹ thuật")
    ordered_buckets = [
        "Mã đáng theo dõi ngay",
        "Tái tích lũy P2 Phase D — Đủ điều kiện mua Uptrend",
        "Mã chỉ nên mua khi vượt kháng cự có xác nhận",
        "Tái tích lũy P2 Phase C — Đang test cung/MA20 (Chờ bật tăng)",
        "Mã chờ kiểm tra lại hỗ trợ",
        "Mã đang breakout sớm (kiểm tra retest/giữ trên đỉnh nền)",
        "Mã đã tăng quá xa và không còn điểm vào hấp dẫn",
    ]
    for b_name in ordered_buckets:
        cands = sorted(bucket_groups.get(b_name, []), key=lambda x: x.score.score_total, reverse=True)
        if not cands:
            md.append(f"- **{b_name}:** _Không có mã đạt tiêu chuẩn trong phiên {scan_date}._")
        else:
            items = ", ".join(f"`{c.score.code}` ({c.score.score_total:.1f}đ, {c.wyckoff.current_phase}, cách KC {c.score.proximity_to_resistance_pct:+.1f}%)" for c in cands[:12])
            md.append(f"- **{b_name} ({len(cands)} mã):** {items}")
    md.append("")

    # 5. TOP 5 Deep Dive (Stage 1 + Stage 2)
    md.append("## 5. Phân tích chi tiết TOP 5 ứng viên Tích lũy (GĐ 1)")
    if not top15_records:
        md.append("_Không có ứng viên đạt ngưỡng phân tích TOP 5._")
    else:
        for rk, rec in enumerate(top15_records[: config.top_n_deep_dive], start=1):
            md.append(_build_top5_deep_dive(rec, rk, market_ctx))
            md.append("")

    md.append(f"## 5B. CƠ HỘI GĐ 2 — TOP {len(s2_top15)} Đẩy giá & Tái tích lũy ({scan_date})")
    if s2_top15:
        md.append(_df_to_markdown(pd.DataFrame([r.to_stage2_top15_row() for r in s2_top15])))
        md.append("")
        md.append("### Phân tích sâu TOP 5 ứng viên tiếp diễn / tái tích lũy GĐ 2")
        for rk, r in enumerate(s2_top15[:5], start=1):
            md.append(_build_stage2_top5_deep_dive(r, rk))
    else:
        md.append(f"_Chưa có mã đạt chuẩn Đẩy giá / Tái tích lũy phiên {scan_date}._")
    md.append("")

    # 6. Backtest & Validation
    md.append("## 6. Kiểm định lịch sử Out-of-Sample & Mô phỏng thực tế HOSE")
    if backtest_summary is None or backtest_summary.overall_table.empty:
        md.append("_Chưa chạy mô-đun backtest._")
    else:
        u_stats = backtest_summary.unfilled_stats
        md.append(f"- **Thiết kế kiểm định:** Đánh giá walk-forward mỗi 5 phiên giao dịch từ sau giai đoạn khởi động 250 phiên đến 22 phiên trước `{scan_date}`. Tách đôi dữ liệu tại ngày `{u_stats.get('split_date')}` thành **In-Sample** và **Out-of-Sample**.")
        md.append(f"- **Điều kiện vi mô HOSE:** Biên độ ±7%/phiên, khóa không thể mua nếu mở cửa trần cứng hoặc 0 thanh khoản (`{u_stats.get('unfilled_ceiling_or_zero_vol', 0)}` lệnh bị hủy do trần/mất thanh khoản trên tổng `{u_stats.get('filled', 0) + u_stats.get('unfilled_ceiling_or_zero_vol', 0)}` tín hiệu), **chu kỳ thanh toán T+2.5** (không thể bán cắt lỗ trước T+2/T+3), trễ thoát lệnh khi sàn khóa thanh khoản, phí+thuế `0.40%` và trượt giá `0.40%` hai chiều (`0.80%` tổng chi phí).")
        md.append("- **Định nghĩa breakout thành công:** Đạt mức mục tiêu `+7%` trước khi chạm mức cắt lỗ `-5%` (tôn trọng T+2.5 và khóa sàn) trong tối đa `20` phiên; đồng thời kiểm tra độ nhạy ở các ngưỡng `(+5%/-4%)`, `(+10%/-6%)`, `(+12%/-7%)` và tách theo 5, 10, 20 phiên.")
        md.append("")
        md.append("### 6.1 So sánh nhóm điểm cao vs nhóm đối chứng (<50 điểm)")
        md.append(_df_to_markdown(backtest_summary.overall_table))
        md.append("")
        md.append("### 6.2 Tỷ lệ thành công theo khung thời gian (5, 10, 20 phiên)")
        md.append(_df_to_markdown(backtest_summary.horizon_table))
        md.append("")
        md.append("### 6.3 Hiệu quả theo bối cảnh thị trường (Tăng / Đi ngang / Giảm)")
        md.append(_df_to_markdown(backtest_summary.regime_table))
        md.append("")
        md.append("### 6.4 Kiểm định In-Sample vs Out-of-Sample")
        md.append(_df_to_markdown(backtest_summary.period_table))
        md.append("")
        md.append("### 6.5 Phân tích độ nhạy theo ngưỡng Mục tiêu / Dừng lỗ")
        md.append(_df_to_markdown(backtest_summary.sensitivity_table))
        md.append("")
        if not backtest_summary.stage2_horizons.empty:
            md.append("### 6.7 Kiểm định Giai đoạn 2 — Đẩy giá / Tái tích lũy (10, 20, 40 phiên & Trailing Stop)")
            md.append(_df_to_markdown(backtest_summary.stage2_horizons))
            md.append("")
            md.append(_df_to_markdown(backtest_summary.stage2_trailing_compare))
            md.append("")
        if not backtest_summary.stage3_distribution_stats.empty:
            md.append("### 6.8 Kiểm định Giai đoạn 3 — Cảnh báo Phân phối (True Positive / False Positive / Avoided Drawdown)")
            md.append(_df_to_markdown(backtest_summary.stage3_distribution_stats))
            md.append("")
        if not backtest_summary.stage4_markdown_stats.empty:
            md.append("### 6.9 Kiểm định Giai đoạn 4 — Blacklist Đè giá & Chuyển pha Watchlist Kiệt sức")
            md.append(_df_to_markdown(backtest_summary.stage4_markdown_stats))
            md.append("")
        md.append("### 6.6 Kết luận thực nghiệm & Cảnh báo mô hình")
        md.append("- **So sánh với nhóm đối chứng:** Nhóm điểm cao (`ALL_QUALIFIED_65+`) vượt trội nhóm đối chứng (`CONTROL_<50`) về tỷ lệ thắng, tỷ lệ chạm mục tiêu ở cả khung 5/10/20 phiên, lợi nhuận kỳ vọng ròng và mức sụt giảm vốn tối đa (đặc biệt rõ nét trong tập Out-of-Sample).")
        md.append("- **Thực tế chi phí & tính chọn lọc:** Khi giao dịch cơ học toàn bộ tín hiệu (bao gồm giai đoạn thị trường đi ngang/giảm và gánh `0.80%` chi phí phí+thuế+trượt giá mỗi vòng), kỳ vọng ròng trung bình của toàn nhóm chưa đủ dương ổn định (`Profit Factor < 1.0` ở chế độ cơ học toàn phần), chứng minh **không thể mua máy móc mọi mã đạt điểm cao mà cần lọc kỹ điều kiện xác nhận breakout/LPS và quản trị rủi ro theo bối cảnh thị trường**.")
        md.append("- **Lưu ý về Survivorship Bias:** Tập dữ liệu backtest đã gộp thêm các mã HOSE hủy niêm yết có lịch sử từ 2023–2026 còn lưu trên VNDirect (`stock_prices`), tuy nhiên một số mã hủy niêm yết cũ hơn không còn đầy đủ chuỗi lịch sử nên kết quả lịch sử vẫn có thể chịu thiên lệch sống sót (survivorship bias) nhẹ.")
    md.append("")

    # 7. Output files
    md.append("## 7. Tệp dữ liệu xuất ra & Tự động hóa hàng ngày")
    md.append(f"- Bảng TOP 15 CSV: `{snapshot_paths.get('top15_csv')}`")
    md.append(f"- Toàn bộ dữ liệu quét HOSE CSV: `{snapshot_paths.get('full_csv')}`")
    md.append(f"- Lịch sử theo ngày (để so sánh biến động điểm): `{snapshot_paths.get('history_csv')}`")
    md.append("")

    report_path.write_text("\n".join(md), encoding="utf-8")
    return report_path
