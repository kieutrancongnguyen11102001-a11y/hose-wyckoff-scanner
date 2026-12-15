"""Unit tests for the Unified 4-Stage Wyckoff Cycle System (Structures, Cycle Router, 4 Scorers, Exhaustion, Charts)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from chart_engine import build_wyckoff_chart_payload
from config import DEFAULT_CONFIG
from cycle_and_phase_classifier import (
    CYCLE_STAGE_1,
    CYCLE_STAGE_2,
    CYCLE_STAGE_3,
    CYCLE_STAGE_4,
    build_stage_phase_cards,
    classify_cycle_and_phase,
)
from data_cleaning import StockMetadata, _clean_ohlcv_df
from indicator_engine import MarketContext, compute_stock_features
from report_generator import CandidateRecord, select_stage_rankings
from risk_engine import evaluate_stock_risk
from scoring_engine import score_all_stages, score_stock_candidate
from structure_detector import detect_all_structures, detect_reaccumulation_box


def _make_df(closes: np.ndarray, volumes: np.ndarray, opens=None, highs=None, lows=None, raw_closes=None) -> pd.DataFrame:
    n = len(closes)
    dates = pd.bdate_range("2025-01-01", periods=n).strftime("%Y-%m-%d").tolist()
    o = opens if opens is not None else closes * 0.996
    h = highs if highs is not None else np.maximum(o, closes) * 1.01
    l = lows if lows is not None else np.minimum(o, closes) * 0.99
    rc = raw_closes if raw_closes is not None else closes
    return _clean_ohlcv_df(pd.DataFrame({
        "date": dates,
        "open": rc * 0.996,
        "high": rc * 1.01,
        "low": rc * 0.99,
        "close": rc,
        "adOpen": o,
        "adHigh": h,
        "adLow": l,
        "adClose": closes,
        "ceilingPrice": rc * 1.07,
        "floorPrice": rc * 0.93,
        "nmVolume": volumes,
        "nmValue": rc * volumes * 1000.0,
    }))


def _mkt_up(date_str: str) -> MarketContext:
    return MarketContext(
        date=date_str, vnindex_close=1300.0, vnindex_ma20=1280.0, vnindex_ma50=1250.0,
        vnindex_ma200=1200.0, vnindex_ret_5d=1.0, vnindex_ret_20d=2.5, vnindex_ret_60d=5.0,
        vnindex_regime="UPTREND", vn30_close=1350.0, vn30_ret_20d=2.8,
        advances=210, declines=100, no_change=40, ceiling_stocks=5, floor_stocks=0,
        pct_above_ma20=68.0, pct_above_ma50=72.0, pct_above_ma200=78.0, sector_stats={},
    )


def test_ex_dividend_cleaning_and_derived_indicators():
    n = 260
    closes = np.linspace(20.0, 30.0, n)
    raw_closes = closes.copy()
    # Inject a 15% cash dividend / split drop in raw close on bar -2 while adjusted close stays flat
    raw_closes[-2:] = raw_closes[-2:] * 0.84
    volumes = np.full(n, 400_000.0)
    df = _make_df(closes, volumes, raw_closes=raw_closes)
    assert bool(df.iloc[-2]["is_ex_div_or_split"]) is True

    dates = df["date"].tolist()
    feat = compute_stock_features("EXDIV", df, {d: 1200.0 for d in dates}, {d: 0.0 for d in dates})
    assert len(feat.ma20_slope_5d) == n
    assert len(feat.ext_ma20_pct) == n
    assert len(feat.clv) == n
    assert bool(feat.ex_event_flag[-2]) is True
    # Since ex_event_flag is True, distribution day flag must stay 0 even if raw dropped
    assert feat.dist_day_flag[-2] == 0.0


def test_stage2_markup_reaccum_box_and_overextended():
    n = 270
    closes = np.linspace(12.0, 18.0, n)
    # 20% advance then 25-bar narrow tight re-accumulation box
    closes[n - 60 : n - 25] = np.linspace(18.0, 24.0, 35)
    for k in range(n - 25, n - 1):
        closes[k] = 24.0 + 0.35 * np.sin((k - (n - 25)) * 0.5)
    volumes = np.full(n, 500_000.0)
    volumes[n - 25 : n - 1] = 260_000.0  # Dry volume inside box
    closes[n - 1] = 24.4
    volumes[n - 1] = 750_000.0
    highs = closes * 1.008
    lows = closes * 0.992

    df = _make_df(closes, volumes, highs=highs, lows=lows)
    dates = df["date"].tolist()
    feat = compute_stock_features("MKP", df, {d: 1200.0 for d in dates}, {d: -0.002 for d in dates})
    box = detect_reaccumulation_box(feat, n - 1)
    assert box.found is True
    assert box.window_size in (15, 25, 40, 60)
    assert box.width_pct <= 15.0

    structures = detect_all_structures(feat, n - 1, DEFAULT_CONFIG)
    cycle = classify_cycle_and_phase(feat, n - 1, structures=structures)
    assert cycle.primary_cycle == CYCLE_STAGE_2
    assert cycle.markup.active is True
    assert cycle.markup.score_total >= 55.0
    assert cycle.markup.trailing_stop > 0.0

    # Check Stage 2 Overextended Climax state on sudden parabolic spike (+28% above MA20)
    closes_hot = closes.copy()
    closes_hot[n - 5 :] = np.array([25.5, 27.2, 29.0, 31.0, 32.8])
    highs_hot = closes_hot * 1.02
    lows_hot = closes_hot * 0.985
    df_hot = _make_df(closes_hot, volumes, highs=highs_hot, lows=lows_hot)
    feat_hot = compute_stock_features("HOT", df_hot, {d: 1200.0 for d in dates}, {d: 0.0 for d in dates})
    cyc_hot = classify_cycle_and_phase(feat_hot, n - 1)
    assert cyc_hot.markup.markup_state == "NHIP_4_OVEREXTENDED"
    assert cyc_hot.markup.action_group == "Cảnh báo quá mở rộng"


def test_stage4_markdown_blacklist_exhaustion_and_chart_payload():
    n = 270
    closes = np.linspace(35.0, 30.0, n)
    # Sustained multi-month downtrend with heavy -4.8% sell days ending in deep capitulation hammer
    closes[n - 110 : n - 1] = np.linspace(34.0, 18.0, 109)
    closes[n - 12 : n - 1] = np.array([18.0, 17.1, 16.9, 16.0, 15.8, 15.9, 15.0, 14.8, 14.2, 13.5, 13.2])
    opens = closes * 1.01
    highs = np.maximum(opens, closes) * 1.015
    lows = np.minimum(opens, closes) * 0.992
    volumes = np.full(n, 400_000.0)
    volumes[n - 12 : n - 1] = 650_000.0
    # Capitulation lower-wick hammer on last bar with >2.5x climax volume
    opens[n - 1] = 13.0
    lows[n - 1] = 12.2
    closes[n - 1] = 13.25
    highs[n - 1] = 13.35
    volumes[n - 1] = 1_500_000.0

    df = _make_df(closes, volumes, opens=opens, highs=highs, lows=lows)
    dates = df["date"].tolist()
    feat = compute_stock_features("MDW", df, {d: 1200.0 for d in dates}, {d: 0.002 for d in dates})
    meta = StockMetadata("MDW", "Test Markdown", "Bất động sản", "Real Estate", "", "2020-01-01", True)
    mkt = _mkt_up(dates[-1])

    st = detect_all_structures(feat, n - 1, DEFAULT_CONFIG)
    cyc = classify_cycle_and_phase(feat, n - 1, structures=st)
    assert cyc.primary_cycle == CYCLE_STAGE_4
    assert cyc.markdown.active is True
    assert cyc.markdown.risk_score >= 55.0
    assert cyc.markdown.exhaustion_score >= 60.0

    risk = evaluate_stock_risk(feat, meta, st.accum_base, cyc.wyckoff, mkt, n - 1, DEFAULT_CONFIG)
    sc = score_stock_candidate(feat, meta, st.accum_base, cyc.wyckoff, risk, mkt, n - 1, DEFAULT_CONFIG)
    ms = score_all_stages(cyc, sc)
    assert ms.stage4_markdown_risk_score == cyc.markdown.risk_score
    assert ms.stage4_exhaustion_score == cyc.markdown.exhaustion_score

    rec = CandidateRecord(feat, meta, st.accum_base, cyc.wyckoff, risk, sc, n - 1, cycle_cls=cyc, stage_scores=ms)
    ranks = select_stage_rankings([rec], DEFAULT_CONFIG)
    assert ranks["cycle_breadth"]["stage4_count"] == 1

    payload = build_wyckoff_chart_payload(feat, meta, st.accum_base, cyc.wyckoff, risk, sc, mkt, n - 1, lookback_bars=260, cycle_cls=cyc)
    assert payload["wyckoff"]["part_mode"] == "PART4"
    assert payload["cycle"]["primary_cycle"] == CYCLE_STAGE_4
    assert payload["cycle"]["cycle_phase"] in ("Phase A", "Phase B", "Phase C", "Phase D", "Phase E")
    assert len(payload["phase_cards"]) == 5
    assert [c["phase"] for c in payload["phase_cards"]] == ["Phase A", "Phase B", "Phase C", "Phase D", "Phase E"]
    assert sum(1 for c in payload["phase_cards"] if c["is_current"]) == 1
    for card in payload["phase_cards"]:
        assert len(card["items"]) >= 3
        assert card["total_checks"] == len(card["items"])
        assert 0 <= card["passed_count"] <= card["total_checks"]
        for it in card["items"]:
            assert isinstance(it["ok"], bool)
            assert it["label"] and it["detail"]
    rubric = payload["cycle"]["stage_rubric"]
    assert rubric["stage_num"] == 4
    assert rubric["is_risk_rubric"] is True
    assert sum(b["max"] for b in rubric["bars"]) == 100
    assert rubric["exhaustion_score"] == cyc.markdown.exhaustion_score
    assert "clv_latest" in payload["summary"]
    assert "ma20_slope_5d" in payload["summary"]
    segs = payload["phase_segments"]
    assert len(segs) >= 1
    for i, sg in enumerate(segs):
        assert sg["phase"] in ("Pre-Base", "Phase A", "Phase B", "Phase C", "Phase D", "Phase E", "Phase E (Failed)")
        assert sg["startDate"] <= sg["endDate"]
        if i > 0:
            assert segs[i - 1]["endDate"] < sg["startDate"]
    times = [m["time"] for m in payload["markers"]]
    assert times == sorted(times)


def test_stage1_4_phase_checklists_rubrics_and_stage3_utad_sow():
    n = 280
    # Construct a Stage-3 top distribution box after +45% rally with BC, UTAD, and SOW
    closes = np.linspace(15.0, 20.0, n)
    closes[n - 100 : n - 45] = np.linspace(20.0, 30.0, 55)
    for k in range(n - 45, n):
        closes[k] = 28.8 + 1.4 * np.sin((k - (n - 45)) * 0.45)
    opens = closes * 0.998
    highs = np.maximum(opens, closes) * 1.015
    lows = np.minimum(opens, closes) * 0.985
    volumes = np.full(n, 450_000.0)
    volumes[n - 45 :] = 620_000.0
    # Inject Buying Climax at n-40
    highs[n - 40] = 31.4
    closes[n - 40] = 29.6
    volumes[n - 40] = 1_250_000.0
    # Inject UTAD false breakout above box top (~30.8) at n-8 followed by pullback & SOW
    opens[n - 8] = 30.4
    highs[n - 8] = 31.8
    lows[n - 8] = 29.4
    closes[n - 8] = 29.55
    volumes[n - 8] = 1_100_000.0
    # Inject SOW heavy down bar at n-3
    opens[n - 3] = 29.1
    highs[n - 3] = 29.2
    lows[n - 3] = 27.5
    closes[n - 3] = 27.6
    volumes[n - 3] = 1_050_000.0
    # Weak LPSY bounce at n-2..n-1
    closes[n - 2] = 27.85
    volumes[n - 2] = 310_000.0
    closes[n - 1] = 27.70
    volumes[n - 1] = 340_000.0
    highs[n - 2 : n] = closes[n - 2 : n] * 1.006
    lows[n - 2 : n] = closes[n - 2 : n] * 0.994

    df = _make_df(closes, volumes, opens=opens, highs=highs, lows=lows)
    dates = df["date"].tolist()
    feat = compute_stock_features("DST", df, {d: 1200.0 for d in dates}, {d: 0.001 for d in dates})
    meta = StockMetadata("DST", "Test Dist", "Chứng khoán", "Brokerage", "", "2020-01-01", True)
    mkt = _mkt_up(dates[-1])

    st = detect_all_structures(feat, n - 1, DEFAULT_CONFIG)
    cyc = classify_cycle_and_phase(feat, n - 1, structures=st)
    assert cyc.distribution_v4.utad_detected is True
    assert cyc.distribution_v4.utad_vol_ratio >= 1.2
    assert cyc.distribution_v4.sow_detected is True
    assert cyc.distribution_v4.risk_score >= 50.0

    # Verify build_stage_phase_cards produces >=3 items on all 5 phases across Stages 1, 2, 3, and 4
    for forced_num, forced_cycle in [
        (1, CYCLE_STAGE_1),
        (2, CYCLE_STAGE_2),
        (3, CYCLE_STAGE_3),
        (4, CYCLE_STAGE_4),
    ]:
        cyc.primary_cycle = forced_cycle
        cyc.cycle_stage_num = forced_num
        cards = build_stage_phase_cards(cyc)
        assert len(cards) == 5
        for c in cards:
            assert len(c["items"]) >= 3
            assert c["status_badge"] in ("PHA HIỆN TẠI", "ĐÃ XÁC NHẬN", "CÓ DẤU HIỆU", "CHƯA XẢY RA")
        risk = evaluate_stock_risk(feat, meta, st.accum_base, cyc.wyckoff, mkt, n - 1, DEFAULT_CONFIG)
        sc = score_stock_candidate(feat, meta, st.accum_base, cyc.wyckoff, risk, mkt, n - 1, DEFAULT_CONFIG)
        payload = build_wyckoff_chart_payload(feat, meta, st.accum_base, cyc.wyckoff, risk, sc, mkt, n - 1, lookback_bars=200, cycle_cls=cyc)
        rb = payload["cycle"]["stage_rubric"]
        assert rb["stage_num"] == forced_num
        assert sum(b["max"] for b in rb["bars"]) == 100
