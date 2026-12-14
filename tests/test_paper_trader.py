"""Unit tests for the automated EOD HOSE paper-trading engine."""

from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd

from config import DEFAULT_CONFIG
from data_cleaning import CleanedMarketData, StockMetadata
from indicator_engine import compute_stock_features
from paper_trader import (
    DEFAULT_PAPER_RULES,
    _new_empty_ledger,
    _step_day_portfolio,
    summarize_paper_ledger,
    update_live_paper_trading,
)


def _make_synthetic_market(n_bars: int = 270, n_down_days: int = 0) -> tuple[CleanedMarketData, dict]:
    start = dt.date(2025, 1, 1)
    dates = [(start + dt.timedelta(days=i)).isoformat() for i in range(n_bars)]

    vni_closes = np.linspace(1200.0, 1300.0, n_bars)
    vni_df = pd.DataFrame({
        "date": dates,
        "close": vni_closes,
        "ad_ret": pd.Series(vni_closes).pct_change().fillna(0.0).to_numpy(),
    })

    # Flat stable stock at 20.0 until bar n_bars - 5, then optional price move on final bars
    closes = np.full(n_bars, 20.0)
    volumes = np.full(n_bars, 1_000_000.0)
    if n_down_days > 0:
        # Sharp drop below stop-loss on trailing bars
        for k in range(1, n_down_days + 1):
            idx = n_bars - n_down_days - 1 + k
            closes[idx] = 17.0

    opens = np.concatenate([[closes[0]], closes[:-1]])
    highs = np.maximum(opens, closes) * 1.005
    lows = np.minimum(opens, closes) * 0.995
    ceilings = closes * 1.07
    floors = np.concatenate([[closes[0] * 0.93], closes[:-1] * 0.93])

    df = pd.DataFrame({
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
        "foreign_net_val": np.zeros(n_bars),
        "prop_net_val": np.zeros(n_bars),
    })

    meta = StockMetadata(
        code="AAA",
        company_name="Synthetic Stock AAA",
        sector="Hóa chất",
        sector_en="Chemicals",
        sector_l3="Chemicals",
        listed_date="2020-01-01",
        is_listed=True,
        total_sessions=n_bars,
    )
    cleaned = CleanedMarketData(
        stock_frames={"AAA": df},
        stock_meta={"AAA": meta},
        vnindex_df=vni_df,
        vn30_df=vni_df.copy(),
        latest_date=dates[-1],
        excluded_insufficient_history={},
        cleaning_stats={},
    )
    vni_c = dict(zip(dates, vni_closes))
    vni_r = dict(zip(dates, vni_df["ad_ret"]))
    features = {"AAA": compute_stock_features("AAA", df, vni_c, vni_r)}
    return cleaned, features


def test_t_plus_two_point_five_blocks_early_stop_loss():
    cleaned, features = _make_synthetic_market(n_bars=270, n_down_days=4)
    dates = cleaned.vnindex_df["date"].tolist()

    # Pretend position was opened on bar -5 (4 sessions remaining after entry)
    entry_date = dates[-5]
    ledger = _new_empty_ledger(start_date=entry_date, rules=DEFAULT_PAPER_RULES)
    ledger["last_processed_date"] = entry_date
    ledger["cash_vnd"] = 900_000_000.0
    ledger["open_positions"] = [{
        "code": "AAA",
        "sector": "Hóa chất",
        "entry_date": entry_date,
        "entry_adj_price": 20.0,
        "entry_raw_price": 20.0,
        "shares": 5000,
        "cost_basis_vnd": 100_150_000.0,
        "entry_fee_vnd": 150_000.0,
        "entry_score": 80.0,
        "entry_phase": "Phase D",
        "entry_reason": "Synthetic test entry",
        "stop_price": 18.5,
        "target_price": 22.0,
        "peak_adj_price": 20.0,
        "trailing_active": False,
        "bars_held": 0,
        "earliest_sell_bar_left": 3,
        "current_adj_price": 20.0,
        "current_raw_price": 20.0,
        "current_score": 80.0,
        "current_phase": "Phase D",
        "unrealized_pnl_vnd": -150_000.0,
        "unrealized_pnl_pct": -0.15,
        "last_updated": entry_date,
    }]

    # T+1 and T+2: price is 17.0 (below 18.5 stop), MUST remain open because T+2.5 not settled
    ledger = _step_day_portfolio(ledger, dates[-4], cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES)
    assert len(ledger["open_positions"]) == 1
    assert ledger["open_positions"][0]["bars_held"] == 1
    assert ledger["open_positions"][0]["earliest_sell_bar_left"] == 2

    ledger = _step_day_portfolio(ledger, dates[-3], cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES)
    assert len(ledger["open_positions"]) == 1
    assert ledger["open_positions"][0]["bars_held"] == 2
    assert ledger["open_positions"][0]["earliest_sell_bar_left"] == 1

    # T+3: T+2.5 settled -> stop-loss triggers exit cleanly
    ledger = _step_day_portfolio(ledger, dates[-2], cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES)
    assert len(ledger["open_positions"]) == 0
    assert len(ledger["closed_trades"]) == 1
    assert ledger["closed_trades"][0]["bars_held"] == 3
    assert ledger["closed_trades"][0]["is_win"] is False
    assert "AAA" in ledger["cooldowns"]


def test_live_ledger_persistence_and_idempotency(tmp_path):
    cleaned, features = _make_synthetic_market(n_bars=265, n_down_days=0)

    ledger1 = update_live_paper_trading(
        cleaned,
        features,
        config=DEFAULT_CONFIG,
        rules=DEFAULT_PAPER_RULES,
        ledger_dir=tmp_path,
    )
    assert (tmp_path / "live_ledger.json").exists()
    assert (tmp_path / "live_trades.csv").exists()
    assert (tmp_path / "live_actions.csv").exists()
    first_snapshot = json.loads((tmp_path / "live_ledger.json").read_text(encoding="utf-8"))

    # Running a second time on the exact same latest_date must be a strict no-op
    ledger2 = update_live_paper_trading(
        cleaned,
        features,
        config=DEFAULT_CONFIG,
        rules=DEFAULT_PAPER_RULES,
        ledger_dir=tmp_path,
    )
    assert ledger2["last_processed_date"] == ledger1["last_processed_date"]
    assert ledger2["nav_history"] == first_snapshot["nav_history"]
    summary = summarize_paper_ledger(ledger2)
    assert summary["initial_capital_vnd"] == DEFAULT_PAPER_RULES.initial_capital_vnd


def test_pending_sell_persists_when_floor_locked_and_exits_on_recovery():
    cleaned, _ = _make_synthetic_market(n_bars=270, n_down_days=0)
    df = cleaned.stock_frames["AAA"].copy()
    dates = cleaned.vnindex_df["date"].tolist()

    # T+3 (index -2): drops to 17.5 (<= stop 18.5) AND locked at floor (high == low == close == floor)
    idx_t3 = len(df) - 2
    df.loc[idx_t3, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = 17.5
    df.loc[idx_t3, "floorPrice"] = 17.5

    # T+4 (index -1): bounces to 18.65 (> stop 18.5) and is NOT floor-locked -> must still exit via pending_sell!
    idx_t4 = len(df) - 1
    df.loc[idx_t4, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = 18.65
    df.loc[idx_t4, "floorPrice"] = 17.0

    cleaned.stock_frames["AAA"] = df
    vni_c = dict(zip(dates, cleaned.vnindex_df["close"]))
    vni_r = dict(zip(dates, cleaned.vnindex_df["ad_ret"]))
    features = {"AAA": compute_stock_features("AAA", df, vni_c, vni_r)}

    entry_date = dates[-5]
    ledger = _new_empty_ledger(start_date=entry_date, rules=DEFAULT_PAPER_RULES)
    ledger["last_processed_date"] = entry_date
    ledger["cash_vnd"] = 900_000_000.0
    ledger["open_positions"] = [{
        "code": "AAA",
        "sector": "Hóa chất",
        "entry_date": entry_date,
        "entry_adj_price": 20.0,
        "entry_raw_price": 20.0,
        "shares": 2000,
        "cost_basis_vnd": 40_060_000.0,
        "entry_fee_vnd": 60_000.0,
        "entry_score": 82.0,
        "entry_phase": "Phase D",
        "entry_reason": "Synthetic test",
        "stop_price": 18.5,
        "target_price": 22.0,
        "peak_adj_price": 20.0,
        "trailing_active": False,
        "bars_held": 2,
        "earliest_sell_bar_left": 1,
        "current_adj_price": 20.0,
        "current_raw_price": 20.0,
        "current_score": 82.0,
        "current_phase": "Phase D",
        "unrealized_pnl_vnd": -60_000.0,
        "unrealized_pnl_pct": -0.15,
        "last_updated": dates[-3],
        "partial_tp_taken": False,
        "pending_sell": False,
        "pending_sell_reason": "",
    }]

    # T+3: floor-locked -> cannot sell, sets pending_sell=True
    ledger = _step_day_portfolio(ledger, dates[idx_t3], cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES)
    assert len(ledger["open_positions"]) == 1
    assert ledger["open_positions"][0]["pending_sell"] is True

    # T+4: recovered above stop_price, not floor-locked -> pending_sell forces exit!
    ledger = _step_day_portfolio(ledger, dates[idx_t4], cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES)
    assert len(ledger["open_positions"]) == 0
    assert len(ledger["closed_trades"]) == 1
    assert "Khớp sau phiên kẹt sàn" in ledger["closed_trades"][0]["exit_reason"]


def test_partial_take_profit_splits_fifty_percent_and_activates_trailing():
    cleaned, _ = _make_synthetic_market(n_bars=270, n_down_days=0)
    df = cleaned.stock_frames["AAA"].copy()
    dates = cleaned.vnindex_df["date"].tolist()

    # T+3 (index -1): rallies to 22.0 (>= target 21.4)
    idx_t3 = len(df) - 1
    df.loc[idx_t3, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = 22.0
    df.loc[idx_t3, "floorPrice"] = 19.0
    df.loc[idx_t3, "ceilingPrice"] = 23.0

    cleaned.stock_frames["AAA"] = df
    vni_c = dict(zip(dates, cleaned.vnindex_df["close"]))
    vni_r = dict(zip(dates, cleaned.vnindex_df["ad_ret"]))
    features = {"AAA": compute_stock_features("AAA", df, vni_c, vni_r)}

    entry_date = dates[-4]
    ledger = _new_empty_ledger(start_date=entry_date, rules=DEFAULT_PAPER_RULES)
    ledger["last_processed_date"] = dates[-2]
    ledger["cash_vnd"] = 960_000_000.0
    ledger["open_positions"] = [{
        "code": "AAA",
        "sector": "Hóa chất",
        "entry_date": entry_date,
        "entry_adj_price": 20.0,
        "entry_raw_price": 20.0,
        "shares": 2000,
        "cost_basis_vnd": 40_060_000.0,
        "entry_fee_vnd": 60_000.0,
        "entry_score": 82.0,
        "entry_phase": "Phase D",
        "entry_reason": "Synthetic test",
        "stop_price": 18.5,
        "target_price": 21.4,
        "peak_adj_price": 20.0,
        "trailing_active": False,
        "bars_held": 2,
        "earliest_sell_bar_left": 1,
        "current_adj_price": 20.0,
        "current_raw_price": 20.0,
        "current_score": 82.0,
        "current_phase": "Phase D",
        "unrealized_pnl_vnd": -60_000.0,
        "unrealized_pnl_pct": -0.15,
        "last_updated": dates[-2],
        "partial_tp_taken": False,
        "pending_sell": False,
        "pending_sell_reason": "",
    }]

    ledger = _step_day_portfolio(ledger, dates[idx_t3], cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES)
    assert len(ledger["closed_trades"]) == 1
    assert ledger["closed_trades"][0]["shares"] == 1000
    assert ledger["closed_trades"][0]["is_win"] is True
    assert "CHỐT LỜI 50% TARGET" in ledger["closed_trades"][0]["exit_reason"]

    assert len(ledger["open_positions"]) == 1
    rem = ledger["open_positions"][0]
    assert rem["shares"] == 1000
    assert rem["partial_tp_taken"] is True
    assert rem["trailing_active"] is True
    assert rem["stop_price"] >= 20.0


def test_slot_weighting_frees_half_slot_after_partial_tp():
    # Verify partial_tp_taken=True drops slot_weight from 1.0 to 0.5
    cleaned, _ = _make_synthetic_market(n_bars=270, n_down_days=0)
    df = cleaned.stock_frames["AAA"].copy()
    dates = cleaned.vnindex_df["date"].tolist()

    idx_t3 = len(df) - 1
    df.loc[idx_t3, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = 22.0
    df.loc[idx_t3, "floorPrice"] = 19.0
    df.loc[idx_t3, "ceilingPrice"] = 23.0

    cleaned.stock_frames["AAA"] = df
    vni_c = dict(zip(dates, cleaned.vnindex_df["close"]))
    vni_r = dict(zip(dates, cleaned.vnindex_df["ad_ret"]))
    features = {"AAA": compute_stock_features("AAA", df, vni_c, vni_r)}

    entry_date = dates[-4]
    ledger = _new_empty_ledger(start_date=entry_date, rules=DEFAULT_PAPER_RULES)
    ledger["last_processed_date"] = dates[-2]
    ledger["cash_vnd"] = 960_000_000.0
    ledger["open_positions"] = [{
        "code": "AAA",
        "sector": "Hóa chất",
        "entry_date": entry_date,
        "entry_adj_price": 20.0,
        "entry_raw_price": 20.0,
        "shares": 2000,
        "cost_basis_vnd": 40_060_000.0,
        "entry_fee_vnd": 60_000.0,
        "entry_score": 82.0,
        "entry_phase": "Phase D",
        "entry_reason": "Synthetic test",
        "stop_price": 18.5,
        "target_price": 21.4,
        "peak_adj_price": 20.0,
        "trailing_active": False,
        "bars_held": 2,
        "earliest_sell_bar_left": 1,
        "current_adj_price": 20.0,
        "current_raw_price": 20.0,
        "current_score": 82.0,
        "current_phase": "Phase D",
        "unrealized_pnl_vnd": -60_000.0,
        "unrealized_pnl_pct": -0.15,
        "last_updated": dates[-2],
        "partial_tp_taken": False,
        "pending_sell": False,
        "pending_sell_reason": "",
        "slot_weight": 1.0,
    }]

    ledger = _step_day_portfolio(ledger, dates[idx_t3], cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES)
    assert len(ledger["open_positions"]) == 1
    assert ledger["open_positions"][0]["slot_weight"] == 0.5


def test_buy_signal_requires_phase_d_non_negative_kc_and_strong_sector():
    from types import SimpleNamespace
    from indicator_engine import MarketContext, SectorStat
    from paper_trader import PaperTradingRules, _evaluate_buy_signal

    cleaned, features = _make_synthetic_market(n_bars=270, n_down_days=0)
    feat = features["AAA"]
    idx = len(feat.close) - 1
    feat.close_pos[idx] = 0.8

    risk = SimpleNamespace(disqualified=False, down_market_resilience=0.5, expected_rr=2.0)
    mkt_down = MarketContext(
        date="2025-09-27", vnindex_close=1200.0, vnindex_ma20=1220.0, vnindex_ma50=1240.0,
        vnindex_ma200=1210.0, vnindex_ret_5d=-1.0, vnindex_ret_20d=-3.0, vnindex_ret_60d=-2.0,
        vnindex_regime="DOWNTREND", vn30_close=1250.0, vn30_ret_20d=-3.0,
        advances=100, declines=250, no_change=30, ceiling_stocks=1, floor_stocks=5,
        pct_above_ma20=25.0, pct_above_ma50=30.0, pct_above_ma200=40.0,
        sector_stats={
            "Ngân hàng": SectorStat("Ngân hàng", 18, avg_ret_20d=-5.0, avg_ret_60d=-4.0, pct_above_ma50=20.0, rank=10),
            "Hóa chất": SectorStat("Hóa chất", 8, avg_ret_20d=-1.0, avg_ret_60d=2.0, pct_above_ma50=55.0, rank=2),
        },
    )

    sc_ok = SimpleNamespace(score_total=82.0, current_phase="Phase D", sector="Hóa chất", proximity_to_resistance_pct=2.0)
    # 0. V3-3 default rules lock new DOWNTREND positions (max_positions_downtrend=0)
    ok_lock, _ = _evaluate_buy_signal(feat, "E_NOT_BROKEN", True, True, risk, sc_ok, mkt_down, idx, DEFAULT_PAPER_RULES)
    assert ok_lock is False

    rules_down = PaperTradingRules(max_positions_downtrend=3)

    # 1. Phase C must be rejected
    sc_c = SimpleNamespace(score_total=82.0, current_phase="Phase C", sector="Hóa chất", proximity_to_resistance_pct=2.0)
    ok, _ = _evaluate_buy_signal(feat, "E_NOT_BROKEN", True, True, risk, sc_c, mkt_down, idx, rules_down)
    assert ok is False

    # 2. Negative proximity to resistance without volume confirmation must be rejected
    sc_neg_kc = SimpleNamespace(score_total=82.0, current_phase="Phase D", sector="Hóa chất", proximity_to_resistance_pct=-0.2)
    ok, _ = _evaluate_buy_signal(feat, "E_NOT_BROKEN", True, True, risk, sc_neg_kc, mkt_down, idx, rules_down)
    assert ok is False

    # 3. Weak sector in DOWNTREND (avg_ret_20d -5.0 <= vnindex_ret_20d -3.0) must be rejected
    sc_weak_sec = SimpleNamespace(score_total=82.0, current_phase="Phase D", sector="Ngân hàng", proximity_to_resistance_pct=2.0)
    ok, _ = _evaluate_buy_signal(feat, "E_NOT_BROKEN", True, True, risk, sc_weak_sec, mkt_down, idx, rules_down)
    assert ok is False

    # 4. Phase D + KC >= 0% + strong sector in DOWNTREND passes when DOWNTREND slots enabled
    ok, _ = _evaluate_buy_signal(feat, "E_NOT_BROKEN", True, True, risk, sc_ok, mkt_down, idx, rules_down)
    assert ok is True


def test_early_breakout_kc_requires_volume_and_early_time_stop():
    from types import SimpleNamespace
    from indicator_engine import MarketContext
    from paper_trader import PaperTradingRules, _evaluate_buy_signal

    cleaned, features = _make_synthetic_market(n_bars=270, n_down_days=0)
    feat = features["AAA"]
    idx = len(feat.close) - 1
    feat.close_pos[idx] = 0.8

    risk = SimpleNamespace(disqualified=False, down_market_resilience=0.5, expected_rr=2.0)
    mkt_sideways = MarketContext(
        date="2025-09-27", vnindex_close=1200.0, vnindex_ma20=1200.0, vnindex_ma50=1200.0,
        vnindex_ma200=1180.0, vnindex_ret_5d=0.5, vnindex_ret_20d=1.0, vnindex_ret_60d=2.0,
        vnindex_regime="SIDEWAYS", vn30_close=1250.0, vn30_ret_20d=1.0,
        advances=180, declines=150, no_change=50, ceiling_stocks=3, floor_stocks=1,
        pct_above_ma20=50.0, pct_above_ma50=52.0, pct_above_ma200=55.0, sector_stats={},
    )

    sc_early_bo = SimpleNamespace(score_total=82.0, current_phase="Phase E", sector="Hóa chất", proximity_to_resistance_pct=-0.8)
    # V3-3 default rules reject Phase E chasing
    feat.vol_ratio20[idx] = 1.45
    ok_def, _ = _evaluate_buy_signal(feat, "E_EARLY_BREAKOUT", False, True, risk, sc_early_bo, mkt_sideways, idx, DEFAULT_PAPER_RULES)
    assert ok_def is False

    # When allow_early_breakout=True: low volume (< 1.3x) rejected, >= 1.3x accepted
    rules_eb = PaperTradingRules(allow_early_breakout=True)
    feat.vol_ratio20[idx] = 1.05
    ok_low, _ = _evaluate_buy_signal(feat, "E_EARLY_BREAKOUT", False, True, risk, sc_early_bo, mkt_sideways, idx, rules_eb)
    assert ok_low is False

    feat.vol_ratio20[idx] = 1.45
    ok_hi, _ = _evaluate_buy_signal(feat, "E_EARLY_BREAKOUT", False, True, risk, sc_early_bo, mkt_sideways, idx, rules_eb)
    assert ok_hi is True


def test_fail_fast_t5_and_trailing_profit_floor(monkeypatch):
    from types import SimpleNamespace
    import paper_trader as pt

    cleaned, _ = _make_synthetic_market(n_bars=270, n_down_days=0)
    df = cleaned.stock_frames["AAA"].copy()
    dates = cleaned.vnindex_df["date"].tolist()

    # T+5 (index -1): close 19.3 (-3.5%, below MA20 ~ 20.0), never gained >= +1%
    idx_t5 = len(df) - 1
    df.loc[idx_t5, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = 19.3
    df.loc[idx_t5, "floorPrice"] = 18.0
    df.loc[idx_t5, "ceilingPrice"] = 21.0

    cleaned.stock_frames["AAA"] = df
    vni_c = dict(zip(dates, cleaned.vnindex_df["close"]))
    vni_r = dict(zip(dates, cleaned.vnindex_df["ad_ret"]))
    features = {"AAA": compute_stock_features("AAA", df, vni_c, vni_r)}

    # Keep Wyckoff score >= 48 so fail-fast T+5 branch is exercised cleanly
    monkeypatch.setattr(
        pt, "score_stock_candidate",
        lambda *a, **kw: SimpleNamespace(score_total=62.0, current_phase="Phase D", sector="Hóa chất", proximity_to_resistance_pct=3.0),
    )
    orig_classify = pt.classify_wyckoff_phase

    def _safe_classify(*a, **kw):
        res = orig_classify(*a, **kw)
        res.stage_label = "C. Tích lũy cuối nền — đang tiến gần điểm bứt phá"
        res.current_phase = "Phase D"
        res.phase_c.breakdown_hazard = False
        return res

    monkeypatch.setattr(pt, "classify_wyckoff_phase", _safe_classify)

    entry_date = dates[-6]
    ledger = _new_empty_ledger(start_date=entry_date, rules=DEFAULT_PAPER_RULES)
    ledger["last_processed_date"] = dates[-2]
    ledger["cash_vnd"] = 960_000_000.0
    ledger["open_positions"] = [{
        "code": "AAA",
        "sector": "Hóa chất",
        "entry_date": entry_date,
        "entry_adj_price": 20.0,
        "entry_raw_price": 20.0,
        "shares": 2000,
        "cost_basis_vnd": 40_060_000.0,
        "entry_fee_vnd": 60_000.0,
        "entry_score": 82.0,
        "entry_phase": "Phase D",
        "entry_reason": "Synthetic test",
        "stop_price": 18.5,
        "target_price": 21.4,
        "peak_adj_price": 20.1,  # only +0.5% (< +1.0%)
        "trailing_active": False,
        "bars_held": 4,
        "earliest_sell_bar_left": 0,
        "current_adj_price": 19.8,
        "current_raw_price": 19.8,
        "current_score": 82.0,
        "current_phase": "Phase D",
        "unrealized_pnl_vnd": -460_000.0,
        "unrealized_pnl_pct": -1.15,
        "last_updated": dates[-2],
        "partial_tp_taken": False,
        "pending_sell": False,
        "pending_sell_reason": "",
        "slot_weight": 1.0,
    }]

    ledger = _step_day_portfolio(ledger, dates[idx_t5], cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES)
    assert len(ledger["open_positions"]) == 0
    assert len(ledger["closed_trades"]) == 1
    assert "CẮT SỚM T+5" in ledger["closed_trades"][0]["exit_reason"]


def test_rr_175_and_positive_resilience_required_always():
    from types import SimpleNamespace
    from indicator_engine import MarketContext
    from paper_trader import _evaluate_buy_signal

    cleaned, features = _make_synthetic_market(n_bars=270, n_down_days=0)
    feat = features["AAA"]
    idx = len(feat.close) - 1
    feat.close_pos[idx] = 0.8

    mkt_up = MarketContext(
        date="2025-09-27", vnindex_close=1300.0, vnindex_ma20=1280.0, vnindex_ma50=1250.0,
        vnindex_ma200=1200.0, vnindex_ret_5d=1.5, vnindex_ret_20d=3.0, vnindex_ret_60d=6.0,
        vnindex_regime="UPTREND", vn30_close=1350.0, vn30_ret_20d=3.0,
        advances=240, declines=100, no_change=40, ceiling_stocks=6, floor_stocks=0,
        pct_above_ma20=70.0, pct_above_ma50=75.0, pct_above_ma200=80.0, sector_stats={},
    )
    sc = SimpleNamespace(score_total=82.0, current_phase="Phase D", sector="Hóa chất", proximity_to_resistance_pct=2.0)

    # R/R 1.60 < 1.75 must be rejected even in UPTREND
    ok, _ = _evaluate_buy_signal(
        feat, "E_NOT_BROKEN", True, True,
        SimpleNamespace(disqualified=False, down_market_resilience=0.5, expected_rr=1.60),
        sc, mkt_up, idx, DEFAULT_PAPER_RULES,
    )
    assert ok is False

    # Negative RS resilience <= 0 must be rejected even in UPTREND
    ok, _ = _evaluate_buy_signal(
        feat, "E_NOT_BROKEN", True, True,
        SimpleNamespace(disqualified=False, down_market_resilience=-0.1, expected_rr=2.0),
        sc, mkt_up, idx, DEFAULT_PAPER_RULES,
    )
    assert ok is False

    # R/R >= 1.75 and resilience > 0 passes in UPTREND
    ok, _ = _evaluate_buy_signal(
        feat, "E_NOT_BROKEN", True, True,
        SimpleNamespace(disqualified=False, down_market_resilience=0.4, expected_rr=1.80),
        sc, mkt_up, idx, DEFAULT_PAPER_RULES,
    )
    assert ok is True


def test_macro_m9_score_bonus_blocks_borderline_signal():
    from types import SimpleNamespace
    from indicator_engine import MarketContext
    from paper_trader import _evaluate_buy_signal

    idx = 5
    n = 10
    feat = SimpleNamespace(
        vol_ratio20=np.full(n, 1.5),
        close_pos=np.full(n, 0.7),
        raw_close=np.full(n, 20.0),
        ceiling=np.full(n, 21.4),
        high=np.full(n, 20.1),
        low=np.full(n, 19.8),
        volume=np.full(n, 500_000.0),
    )
    mkt_up = MarketContext(
        date="2026-10-15", vnindex_close=1300.0, vnindex_ma20=1280.0, vnindex_ma50=1250.0,
        vnindex_ma200=1200.0, vnindex_ret_5d=1.2, vnindex_ret_20d=3.0, vnindex_ret_60d=6.0,
        vnindex_regime="UPTREND", vn30_close=1350.0, vn30_ret_20d=3.2,
        advances=200, declines=100, no_change=50, ceiling_stocks=6, floor_stocks=0,
        pct_above_ma20=70.0, pct_above_ma50=75.0, pct_above_ma200=80.0, sector_stats={},
    )
    sc_72 = SimpleNamespace(score_total=72.0, current_phase="Phase D", sector="Hóa chất", proximity_to_resistance_pct=2.0)
    sc_75 = SimpleNamespace(score_total=75.0, current_phase="Phase D", sector="Hóa chất", proximity_to_resistance_pct=2.0)
    risk = SimpleNamespace(disqualified=False, down_market_resilience=0.5, expected_rr=2.0)

    # Without M9 bonus: 72 passes (>=70)
    ok_no_m9, _ = _evaluate_buy_signal(feat, "E_NOT_BROKEN", True, True, risk, sc_72, mkt_up, idx, DEFAULT_PAPER_RULES, score_bonus=0.0)
    assert ok_no_m9 is True

    # With M9 +4 bonus: 72 fails (<74), 75 passes (>=74)
    ok_72_m9, _ = _evaluate_buy_signal(feat, "E_NOT_BROKEN", True, True, risk, sc_72, mkt_up, idx, DEFAULT_PAPER_RULES, score_bonus=4.0)
    ok_75_m9, _ = _evaluate_buy_signal(feat, "E_NOT_BROKEN", True, True, risk, sc_75, mkt_up, idx, DEFAULT_PAPER_RULES, score_bonus=4.0)
    assert ok_72_m9 is False
    assert ok_75_m9 is True


def test_v4_blocks_stage3_distribution_and_stage4_markdown():
    from types import SimpleNamespace
    from indicator_engine import MarketContext
    from paper_trader import STRATEGY_VERSION, _evaluate_buy_signal

    assert STRATEGY_VERSION == "V4-0"
    n = 10
    idx = 5
    feat = SimpleNamespace(
        vol_ratio20=np.full(n, 1.5),
        close_pos=np.full(n, 0.7),
        raw_close=np.full(n, 20.0),
        ceiling=np.full(n, 21.4),
        high=np.full(n, 20.1),
        low=np.full(n, 19.8),
        volume=np.full(n, 500_000.0),
    )
    mkt_up = MarketContext(
        date="2026-10-15", vnindex_close=1300.0, vnindex_ma20=1280.0, vnindex_ma50=1250.0,
        vnindex_ma200=1200.0, vnindex_ret_5d=1.2, vnindex_ret_20d=3.0, vnindex_ret_60d=6.0,
        vnindex_regime="UPTREND", vn30_close=1350.0, vn30_ret_20d=3.2,
        advances=200, declines=100, no_change=50, ceiling_stocks=6, floor_stocks=0,
        pct_above_ma20=70.0, pct_above_ma50=75.0, pct_above_ma200=80.0, sector_stats={},
    )
    sc = SimpleNamespace(score_total=82.0, current_phase="Phase D", sector="Hóa chất", proximity_to_resistance_pct=2.0)
    risk = SimpleNamespace(disqualified=False, down_market_resilience=0.5, expected_rr=2.0)

    # Stage 4 Markdown blocked cleanly
    ok_s4, _ = _evaluate_buy_signal(feat, "NONE", True, True, risk, sc, mkt_up, idx, DEFAULT_PAPER_RULES, cycle_stage_num=4)
    assert ok_s4 is False

    # Stage 3 active distribution or risk >= 60 blocked cleanly
    ok_s3_act, _ = _evaluate_buy_signal(feat, "NONE", True, True, risk, sc, mkt_up, idx, DEFAULT_PAPER_RULES, cycle_stage_num=3, dist_v4_risk=52.0, dist_v4_active=True)
    ok_s3_hi, _ = _evaluate_buy_signal(feat, "NONE", True, True, risk, sc, mkt_up, idx, DEFAULT_PAPER_RULES, cycle_stage_num=1, dist_v4_risk=62.0, dist_v4_active=True)
    assert ok_s3_act is False
    assert ok_s3_hi is False

    # Stage 1 healthy low-distribution candidate accepted
    ok_s1, reason = _evaluate_buy_signal(feat, "NONE", True, True, risk, sc, mkt_up, idx, DEFAULT_PAPER_RULES, cycle_stage_num=1, dist_v4_risk=35.0, dist_v4_active=False)
    assert ok_s1 is True and "GĐ 1" in reason

