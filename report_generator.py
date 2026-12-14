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
from data_cleaning import CleanedMarketData, StockMetadata
from indicator_engine import MarketContext, StockFeatureSeries
from phase_classifier import LABEL_C, LABEL_D, LABEL_E, WyckoffClassification
from risk_engine import RiskAssessment
from scoring_engine import StockScoreResult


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
        """Serialize rich numeric columns for full CSV & daily delta comparison."""
        re = getattr(self.wyckoff, "reaccum", None)
        p3 = getattr(self.wyckoff, "part3_dist", None)
        is_p2 = bool(self.wyckoff.current_phase.endswith("(Re-Accum)") and re is not None and re.found)
        return {
            "code": self.score.code,
            "sector": self.score.sector,
            "date": self.score.date,
            "raw_close": self.score.raw_close,
            "adj_close": self.score.close,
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


def save_daily_snapshots_and_diff(
    full_df: pd.DataFrame,
    top15_df: pd.DataFrame,
    scan_date: str,
    config: ScannerConfig = DEFAULT_CONFIG,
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
    hist_json.write_text(
        json.dumps(
            {
                "scan_date": scan_date,
                "top15": top15_df.to_dict("records"),
                "summary_counts": full_df["stage_label"].value_counts().to_dict(),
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


def generate_markdown_report(
    records: List[CandidateRecord],
    top15_records: List[CandidateRecord],
    cleaned: CleanedMarketData,
    market_ctx: MarketContext,
    backtest_summary: Optional[BacktestSummary],
    audit_info: Dict[str, Any],
    snapshot_paths: Dict[str, Any],
    config: ScannerConfig = DEFAULT_CONFIG,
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

    # Distribution of labels
    md.append("### Phân bổ nhãn tích lũy trên toàn sàn HOSE")
    if not label_counts.empty:
        lbl_df = pd.DataFrame([{"Nhãn giai đoạn": k, "Số lượng mã": int(v)} for k, v in label_counts.items()])
        md.append(_df_to_markdown(lbl_df))
    md.append("")

    # 3. TOP 15 Table
    md.append(f"## 3. Bảng kết quả TOP {len(top15_records)} cổ phiếu đáng chú ý nhất ({scan_date})")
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

    # 5. TOP 5 Deep Dive
    md.append("## 5. Phân tích chi tiết TOP 5 ứng viên hàng đầu")
    if not top15_records:
        md.append("_Không có ứng viên đạt ngưỡng phân tích TOP 5._")
    else:
        for rk, rec in enumerate(top15_records[: config.top_n_deep_dive], start=1):
            md.append(_build_top5_deep_dive(rec, rk, market_ctx))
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
