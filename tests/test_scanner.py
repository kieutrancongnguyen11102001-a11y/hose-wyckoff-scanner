"""Unit tests verifying causal indicators, Wyckoff phase rules, false-signal rejection, and HOSE backtest rules."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from accumulation_detector import detect_accumulation_base
from backtesting import _simulate_single_trade
from config import DEFAULT_CONFIG
from data_cleaning import StockMetadata
from indicator_engine import compute_stock_features
from phase_classifier import LABEL_C, LABEL_E, classify_wyckoff_phase
from risk_engine import evaluate_stock_risk
from scoring_engine import score_stock_candidate


def _make_synthetic_df(
    closes: np.ndarray,
    volumes: np.ndarray,
    lows: np.ndarray | None = None,
    highs: np.ndarray | None = None,
    ceilings: np.ndarray | None = None,
    floors: np.ndarray | None = None,
) -> pd.DataFrame:
    n = len(closes)
    start = dt.date(2024, 1, 1)
    dates = [(start + dt.timedelta(days=i)).isoformat() for i in range(n)]
    opens = np.concatenate([[closes[0]], closes[:-1]])
    if highs is None:
        highs = np.maximum(opens, closes) * 1.01
    if lows is None:
        lows = np.minimum(opens, closes) * 0.99
    if ceilings is None:
        ceilings = closes * 1.07
    if floors is None:
        floors = closes * 0.93

    return pd.DataFrame({
        "date": dates,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "adOpen": opens,
        "adHigh": highs,
        "adLow": lows,
        "adClose": closes,
        "ceilingPrice": ceilings,
        "floorPrice": floors,
        "nmVolume": volumes,
        "nmValue": volumes * closes * 1000.0,
        "ad_ret": pd.Series(closes).pct_change().fillna(0.0).to_numpy(),
        "foreign_net_val": np.zeros(n),
        "prop_net_val": np.zeros(n),
    })


def test_no_lookahead_leakage_in_features():
    n = 300
    rng = np.random.default_rng(42)
    c1 = 20.0 + np.cumsum(rng.normal(0.0, 0.25, n))
    c1 = np.maximum(c1, 5.0)
    v1 = rng.uniform(500_000, 1_500_000, n)
    df1 = _make_synthetic_df(c1, v1)

    c2 = c1.copy()
    v2 = v1.copy()
    c2[260:] *= 1.8
    v2[260:] *= 5.0
    df2 = _make_synthetic_df(c2, v2)

    vni_c = {d: 1200.0 for d in df1["date"]}
    vni_r = {d: 0.0 for d in df1["date"]}

    f1 = compute_stock_features("TEST", df1, vni_c, vni_r)
    f2 = compute_stock_features("TEST", df2, vni_c, vni_r)

    check_idx = 250
    assert np.isclose(f1.ma20[check_idx], f2.ma20[check_idx])
    assert np.isclose(f1.ma200[check_idx], f2.ma200[check_idx])
    assert np.isclose(f1.atr14[check_idx], f2.atr14[check_idx])
    assert np.isclose(f1.rsi14[check_idx], f2.rsi14[check_idx])


def test_wyckoff_spring_and_sos_pre_breakout_detection():
    # Build 260 bars: downtrend (140 bars) -> sideways base (80 bars: 18..22) -> spring -> SOS -> tight LPS near 21.6
    n = 260
    closes = np.zeros(n)
    volumes = np.full(n, 400_000.0)
    lows = np.zeros(n)
    highs = np.zeros(n)

    # Prior trend/decline: 30 down to 19
    closes[:140] = np.linspace(30.0, 19.0, 140)
    highs[:140] = closes[:140] * 1.015
    lows[:140] = closes[:140] * 0.985

    # Phase B sideways oscillation between 18.5 and 21.8
    t_b = np.arange(95)
    closes[140:235] = 20.1 + 1.4 * np.sin(t_b * 0.32)
    highs[140:235] = closes[140:235] + 0.35
    lows[140:235] = closes[140:235] - 0.35
    # Shrinking down-bar volume inside base
    volumes[140:235] = np.where(np.sin(t_b * 0.32) < 0, 280_000.0, 420_000.0)

    # Spring at bar 236: intraday dip to 17.9 (< support ~18.7), closes back at 19.3
    closes[235] = 19.2
    highs[235] = 19.5
    lows[235] = 19.0
    closes[236] = 19.4
    highs[236] = 19.5
    lows[236] = 17.8
    volumes[236] = 650_000.0

    # Quiet test at 237-240, then SOS at 245, then tight LPS at 21.3..21.5
    for k in range(237, 244):
        closes[k] = 19.6 + 0.1 * (k - 237)
        highs[k] = closes[k] + 0.2
        lows[k] = closes[k] - 0.2
        volumes[k] = 240_000.0

    # SOS surge
    closes[244] = 20.8
    highs[244] = 21.0
    lows[244] = 20.1
    volumes[244] = 950_000.0
    closes[245] = 21.6
    highs[245] = 21.75
    lows[245] = 20.75
    volumes[245] = 1_100_000.0

    # Tight LPS under resistance (~21.8)
    for k in range(246, 260):
        closes[k] = 21.3 + 0.02 * (k - 246)
        highs[k] = closes[k] + 0.15
        lows[k] = closes[k] - 0.15
        volumes[k] = 260_000.0

    df = _make_synthetic_df(closes, volumes, lows=lows, highs=highs)
    vni_c = {d: 1200.0 for d in df["date"]}
    vni_r = {d: -0.002 for d in df["date"]}
    feat = compute_stock_features("SYNTH", df, vni_c, vni_r)
    meta = StockMetadata("SYNTH", "Synthetic Corp", "Công nghiệp", "Industrials", "", "2020-01-01", True)

    idx = n - 1
    base = detect_accumulation_base(feat, idx)
    wy = classify_wyckoff_phase(feat, base, idx)
    risk = evaluate_stock_risk(feat, meta, base, wy, None, idx)
    sc = score_stock_candidate(feat, meta, base, wy, risk, None, idx)

    assert base.found
    assert wy.phase_c.spring_detected
    assert wy.phase_d.sos_detected
    assert wy.stage_label == LABEL_C
    assert wy.is_pre_breakout
    assert not risk.disqualified
    assert sc.score_total >= 65.0


def test_support_breakdown_is_not_classified_as_spring():
    n = 260
    closes = np.full(n, 20.0)
    volumes = np.full(n, 400_000.0)
    closes[:120] = np.linspace(26.0, 20.0, 120)
    t_b = np.arange(120)
    closes[120:240] = 20.0 + 1.0 * np.sin(t_b * 0.3)
    # Break down well below support (~19.0) for 6 days with rising volume
    closes[240:] = np.linspace(18.2, 16.0, 20)
    volumes[240:] = 900_000.0

    df = _make_synthetic_df(closes, volumes)
    vni_c = {d: 1200.0 for d in df["date"]}
    vni_r = {d: 0.0 for d in df["date"]}
    feat = compute_stock_features("BRK", df, vni_c, vni_r)
    base = detect_accumulation_base(feat, n - 1)
    wy = classify_wyckoff_phase(feat, base, n - 1)

    assert wy.phase_c.breakdown_hazard or wy.stage_label == LABEL_E or not wy.is_pre_breakout


def test_backtest_ceiling_lock_and_t_plus_settlement():
    n = 40
    closes = np.full(n, 20.0)
    ceilings = closes * 1.07
    floors = closes * 0.93
    volumes = np.full(n, 500_000.0)
    highs = closes * 1.01
    lows = closes * 0.99

    # Test 1: entry bar sig_idx + 1 (bar 11) is ceiling locked -> must reject fill
    df1 = _make_synthetic_df(closes, volumes, lows=lows, highs=highs, ceilings=ceilings, floors=floors)
    df1.loc[11, ["open", "low", "high", "close", "adOpen", "adLow", "adHigh", "adClose"]] = ceilings[11]
    feat1 = compute_stock_features("CEIL", df1, {d: 1200.0 for d in df1["date"]}, {d: 0.0 for d in df1["date"]})
    tr1, status1 = _simulate_single_trade(feat1, 10, "HIGH_80+", "UPTREND", "OUT_OF_SAMPLE", 85.0, 0.07, 0.05, 10, DEFAULT_CONFIG)
    assert tr1 is None
    assert status1 == "unfilled_ceiling_or_zero_vol"

    # Test 2: T+2 lock prevents stop-out on entry_idx + 1; exits earliest at entry_idx + 2 (index 13)
    df2 = _make_synthetic_df(closes, volumes, lows=lows, highs=highs, ceilings=ceilings, floors=floors)
    # Bar 12 (entry_idx + 1) gaps down -10% below stop, bar 13 opens at 17.5
    df2.loc[12, ["open", "low", "high", "close", "adOpen", "adLow", "adHigh", "adClose"]] = 17.8
    df2.loc[13, ["open", "low", "high", "close", "adOpen", "adLow", "adHigh", "adClose"]] = 17.5
    feat2 = compute_stock_features("TPLUS", df2, {d: 1200.0 for d in df2["date"]}, {d: 0.0 for d in df2["date"]})
    tr2, status2 = _simulate_single_trade(feat2, 10, "HIGH_80+", "UPTREND", "OUT_OF_SAMPLE", 85.0, 0.07, 0.05, 10, DEFAULT_CONFIG)
    assert status2 == "filled"
    assert tr2 is not None
    assert tr2.holding_bars >= 3
