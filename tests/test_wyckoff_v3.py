"""Production unit tests for Wyckoff V3-3 (Part 2 Re-Accum A-E, Part 3 Dist A-E, Chart Payload)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from accumulation_detector import detect_accumulation_base
from chart_engine import build_wyckoff_chart_payload
from config import DEFAULT_CONFIG
from data_cleaning import StockMetadata
from indicator_engine import MarketContext, compute_stock_features
from paper_trader import DEFAULT_PAPER_RULES, _evaluate_buy_signal
from phase_classifier import (
    LABEL_P2_C,
    LABEL_P2_D,
    LABEL_P3_B,
    LABEL_P3_C,
    LABEL_P3_D,
    LABEL_P3_E,
    classify_wyckoff_phase,
)
from risk_engine import evaluate_stock_risk
from scoring_engine import score_stock_candidate
from tests.test_paper_trader import _make_synthetic_market
from wyckoff_v3 import build_market_distribution_map, detect_reaccumulation, detect_stock_distribution


def _make_mkt_up(date_str: str) -> MarketContext:
    return MarketContext(
        date=date_str, vnindex_close=1300.0, vnindex_ma20=1280.0, vnindex_ma50=1250.0,
        vnindex_ma200=1200.0, vnindex_ret_5d=1.2, vnindex_ret_20d=3.0, vnindex_ret_60d=6.0,
        vnindex_regime="UPTREND", vn30_close=1350.0, vn30_ret_20d=3.0,
        advances=220, declines=90, no_change=40, ceiling_stocks=6, floor_stocks=0,
        pct_above_ma20=70.0, pct_above_ma50=75.0, pct_above_ma200=80.0, sector_stats={},
    )


def test_root_part2_phases_and_chart_payload():
    n = 265
    dates = pd.bdate_range("2025-01-01", periods=n).strftime("%Y-%m-%d").tolist()
    closes = np.linspace(10.0, 17.5, n)
    closes[n - 50 : n - 6] = np.linspace(17.5, 30.0, 44)
    volumes = np.full(n, 450_000.0)
    for k in range(n - 6, n - 1):
        closes[k] = 30.0 * (1.0 - 0.014 * (k - (n - 7)))
        volumes[k] = 220_000.0
    highs = closes * 1.012
    lows = closes * 0.988
    closes[n - 1] = closes[n - 2] * 1.032
    lows[n - 1] = closes[n - 2] * 0.995
    highs[n - 1] = closes[n - 1] * 1.003
    volumes[n - 1] = 850_000.0

    df = pd.DataFrame({
        "date": dates, "open": closes * 0.996, "high": highs, "low": lows, "close": closes,
        "adOpen": closes * 0.996, "adHigh": highs, "adLow": lows, "adClose": closes,
        "ceilingPrice": closes * 1.07, "floorPrice": closes * 0.93,
        "nmVolume": volumes, "nmValue": closes * volumes * 1000.0, "ad_ret": pd.Series(closes).pct_change().fillna(0.0),
    })
    feat = compute_stock_features("P2STK", df, {d: 1200.0 for d in dates}, {d: -0.010 for d in dates})
    meta = StockMetadata("P2STK", "Test Part 2", "Bán lẻ", "Retail", "", "2020-01-01", True)
    mkt_up = _make_mkt_up(dates[-1])

    # Phase C (Re-Accum) before bounce
    base_c = detect_accumulation_base(feat, n - 2, DEFAULT_CONFIG)
    wy_c = classify_wyckoff_phase(feat, base_c, n - 2)
    assert wy_c.current_phase == "Phase C (Re-Accum)" and wy_c.stage_label == LABEL_P2_C
    sc_c = score_stock_candidate(feat, meta, base_c, wy_c, evaluate_stock_risk(feat, meta, base_c, wy_c, mkt_up, n - 2, DEFAULT_CONFIG), mkt_up, n - 2, DEFAULT_CONFIG)
    assert sc_c.score_total <= 76.0

    # Phase D (Re-Accum) on bounce bar + valid chart payload
    base_d = detect_accumulation_base(feat, n - 1, DEFAULT_CONFIG)
    wy_d = classify_wyckoff_phase(feat, base_d, n - 1)
    assert wy_d.current_phase == "Phase D (Re-Accum)" and wy_d.stage_label == LABEL_P2_D
    risk_d = evaluate_stock_risk(feat, meta, base_d, wy_d, mkt_up, n - 1, DEFAULT_CONFIG)
    sc_d = score_stock_candidate(feat, meta, base_d, wy_d, risk_d, mkt_up, n - 1, DEFAULT_CONFIG)
    assert sc_d.score_total >= 72.0

    ok_up, _ = _evaluate_buy_signal(feat, wy_d.phase_e.status, wy_d.is_pre_breakout, False, risk_d, sc_d, mkt_up, n - 1, DEFAULT_PAPER_RULES, allow_part2_today=True)
    ok_off, _ = _evaluate_buy_signal(feat, wy_d.phase_e.status, wy_d.is_pre_breakout, False, risk_d, sc_d, mkt_up, n - 1, DEFAULT_PAPER_RULES, allow_part2_today=False)
    assert ok_up is True and ok_off is False

    chart = build_wyckoff_chart_payload(feat, meta, base_d, wy_d, risk_d, sc_d, mkt_up, n - 1)
    assert chart["wyckoff"]["part_mode"] == "PART2"
    assert chart["levels"]["base_found"] is True
    assert len(chart["phase_segments"]) >= 2
    assert chart["phase_details"]["part2"] is not None


def test_root_part3_distribution_phases_and_chart_payload():
    cleaned, _ = _make_synthetic_market(n_bars=270, n_down_days=0)
    dates = cleaned.vnindex_df["date"].tolist()
    base_df = cleaned.stock_frames["AAA"].copy()
    n = len(base_df)
    vni_c = dict(zip(dates, cleaned.vnindex_df["close"]))
    vni_r = dict(zip(dates, cleaned.vnindex_df["ad_ret"]))
    meta = cleaned.stock_meta["AAA"]
    mkt_up = _make_mkt_up(dates[-1])

    rally_df = base_df.copy()
    for k in range(n - 45, n - 12):
        px = 20.0 + 8.0 * ((k - (n - 45)) / 33.0)
        rally_df.loc[k, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = [px - 0.2, px + 0.3, px - 0.3, px] * 2
    for k in range(n - 12, n):
        rally_df.loc[k, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = [27.9, 28.2, 27.6, 28.0] * 2

    def eval_df(df_in):
        f = compute_stock_features("AAA", df_in, vni_c, vni_r)
        b = detect_accumulation_base(f, n - 1, DEFAULT_CONFIG)
        w = classify_wyckoff_phase(f, b, n - 1)
        r = evaluate_stock_risk(f, meta, b, w, mkt_up, n - 1, DEFAULT_CONFIG)
        s = score_stock_candidate(f, meta, b, w, r, mkt_up, n - 1, DEFAULT_CONFIG)
        return f, b, w, r, s

    # Phase B (Dist)
    df_b = rally_df.copy()
    df_b.loc[n - 12, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = [27.5, 29.0, 27.4, 28.2] * 2
    for k in range(n - 10, n):
        df_b.loc[k, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = [28.0, 28.7, 27.6, 27.8] * 2
        df_b.loc[k, "nmVolume"] = 1_850_000.0
    df_b["ad_ret"] = df_b["adClose"].pct_change().fillna(0.0)
    _, _, wb, _, sb = eval_df(df_b)
    assert wb.part3_dist.dist_phase == "Phase B (Dist)" and wb.stage_label == LABEL_P3_B and sb.score_total <= 62.0

    # Phase C (Dist) UTAD
    df_c = df_b.copy()
    df_c.loc[n - 2, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = [28.0, 30.2, 27.6, 27.9] * 2
    df_c.loc[n - 2, "nmVolume"] = 3_200_000.0
    df_c["ad_ret"] = df_c["adClose"].pct_change().fillna(0.0)
    _, _, wc, rc, sc = eval_df(df_c)
    assert wc.part3_dist.dist_phase == "Phase C (Dist)" and wc.stage_label == LABEL_P3_C and rc.disqualified and sc.score_total <= 42.0

    # Phase D & Phase E (Dist) + Chart payload
    df_d = df_b.copy()
    df_d.loc[n - 4, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = [28.0, 28.2, 26.8, 27.0] * 2
    df_d.loc[n - 4, "nmVolume"] = 3_200_000.0
    df_d.loc[n - 1, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = [27.8, 27.9, 26.5, 26.6] * 2
    df_d.loc[n - 1, "nmVolume"] = 3_200_000.0
    df_d["ad_ret"] = df_d["adClose"].pct_change().fillna(0.0)
    _, _, wd, rd, sd = eval_df(df_d)
    assert wd.part3_dist.dist_phase == "Phase D (Dist)" and wd.stage_label == LABEL_P3_D and rd.disqualified and sd.score_total <= 36.0

    df_e = df_d.copy()
    for k in (n - 3, n - 1):
        df_e.loc[k, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = [26.8, 27.0, 22.8, 23.0] * 2
        df_e.loc[k, "nmVolume"] = 3_600_000.0
    df_e["ad_ret"] = df_e["adClose"].pct_change().fillna(0.0)
    fe, be, we, re_, se = eval_df(df_e)
    assert we.part3_dist.dist_phase == "Phase E (Dist)" and we.stage_label == LABEL_P3_E and re_.disqualified and se.score_total <= 30.0

    chart_e = build_wyckoff_chart_payload(fe, meta, be, we, re_, se, mkt_up, n - 1)
    assert chart_e["wyckoff"]["part_mode"] == "PART3"
    assert len(chart_e["phase_segments"]) >= 2
    assert chart_e["phase_details"]["part3"] is not None

    # Market Distribution guard
    vni_df = pd.DataFrame({
        "date": [f"2026-06-{i+1:02d}" for i in range(25)],
        "close": [1300.0 - (i * 6.0 if i >= 12 else -1.0) for i in range(25)],
        "nmVolume": [500e6 + i * 30e6 for i in range(25)],
    })
    md = build_market_distribution_map(vni_df)
    assert md["2026-06-25"]["dist_days_20"] >= 6 and md["2026-06-25"]["market_part3_warning"] is True
