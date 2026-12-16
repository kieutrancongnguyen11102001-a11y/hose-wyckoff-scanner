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

    assert STRATEGY_VERSION == "V4-1"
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


def test_f5_uptrend_below_ma20_downgrades_to_sideways_and_blocks_new_buys():
    from types import SimpleNamespace
    from indicator_engine import MarketContext
    from paper_trader import compute_regime_buy_gates, resolve_effective_market_context, _evaluate_buy_signal

    mkt_false_up = MarketContext(
        date="2025-08-20", vnindex_close=1270.0, vnindex_ma20=1290.0, vnindex_ma50=1240.0,
        vnindex_ma200=1180.0, vnindex_ret_5d=-0.5, vnindex_ret_20d=2.0, vnindex_ret_60d=5.0,
        vnindex_regime="UPTREND", vn30_close=1300.0, vn30_ret_20d=2.0,
        advances=180, declines=160, no_change=40, ceiling_stocks=2, floor_stocks=0,
        pct_above_ma20=48.0, pct_above_ma50=58.0, pct_above_ma200=65.0, sector_stats={},
    )
    eff = resolve_effective_market_context(mkt_false_up, DEFAULT_PAPER_RULES)
    assert eff.vnindex_regime == "SIDEWAYS"

    gates = compute_regime_buy_gates(mkt_false_up, DEFAULT_PAPER_RULES)
    assert gates["raw_regime"] == "UPTREND"
    assert gates["effective_regime"] == "SIDEWAYS"
    assert gates["downgraded_below_ma20"] is True
    assert gates["sideways_buy_paused_ma20"] is True
    assert gates["max_pos_allowed"] == 2
    assert gates["allow_part2_today"] is False

    n = 10
    idx = 5
    feat = SimpleNamespace(
        vol_ratio20=np.full(n, 1.8), close_pos=np.full(n, 0.85),
        raw_close=np.full(n, 25.0), close=np.full(n, 25.0), ma200=np.full(n, 22.0),
        ceiling=np.full(n, 26.75), high=np.full(n, 25.2), low=np.full(n, 24.0), volume=np.full(n, 800_000.0),
    )
    sc = SimpleNamespace(
        score_total=85.0, current_phase="Phase D", sector="Bán lẻ",
        proximity_to_resistance_pct=1.0, foreign_net_20d_bn=20.0, prop_net_20d_bn=5.0,
    )
    risk = SimpleNamespace(disqualified=False, down_market_resilience=1.2, expected_rr=2.5)
    ok_buy, _ = _evaluate_buy_signal(feat, "NONE", True, True, risk, sc, mkt_false_up, idx, DEFAULT_PAPER_RULES)
    assert ok_buy is False


def test_f5_sideways_four_entry_filters_and_disabled_rotation(monkeypatch):
    from types import SimpleNamespace
    from indicator_engine import MarketContext
    import paper_trader as pt

    assert DEFAULT_PAPER_RULES.max_positions_sideways == 2
    assert DEFAULT_PAPER_RULES.allow_rotation_in_sideways is False

    n = 10
    idx = 5
    mkt_sw_ok = MarketContext(
        date="2026-06-10", vnindex_close=1260.0, vnindex_ma20=1250.0, vnindex_ma50=1255.0,
        vnindex_ma200=1210.0, vnindex_ret_5d=0.6, vnindex_ret_20d=0.8, vnindex_ret_60d=1.5,
        vnindex_regime="SIDEWAYS", vn30_close=1300.0, vn30_ret_20d=0.9,
        advances=190, declines=140, no_change=50, ceiling_stocks=3, floor_stocks=0,
        pct_above_ma20=52.0, pct_above_ma50=50.0, pct_above_ma200=58.0, sector_stats={},
    )
    risk = SimpleNamespace(disqualified=False, down_market_resilience=0.8, expected_rr=2.2)

    def _make_feat(cp=0.70, close_val=20.0, ma200_val=20.0):
        return SimpleNamespace(
            vol_ratio20=np.full(n, 1.5), close_pos=np.full(n, cp),
            raw_close=np.full(n, close_val), close=np.full(n, close_val), ma200=np.full(n, ma200_val),
            ceiling=np.full(n, close_val * 1.07), high=np.full(n, close_val * 1.01),
            low=np.full(n, close_val * 0.98), volume=np.full(n, 600_000.0),
        )

    def _make_sc(fn=10.0, pn=-10.0):
        return SimpleNamespace(
            score_total=78.0, current_phase="Phase D", sector="Ngân hàng",
            proximity_to_resistance_pct=1.5, foreign_net_20d_bn=fn, prop_net_20d_bn=pn,
        )

    # Pass all 4 SIDEWAYS gates
    ok, _ = pt._evaluate_buy_signal(_make_feat(0.65, 19.5, 20.0), "NONE", True, True, risk, _make_sc(-20.0, -25.0), mkt_sw_ok, idx, DEFAULT_PAPER_RULES)
    assert ok is True

    # 1. close_pos < 0.60 fails in SIDEWAYS (even though >= 0.40)
    ok_cp, _ = pt._evaluate_buy_signal(_make_feat(0.55, 20.0, 20.0), "NONE", True, True, risk, _make_sc(10.0, 0.0), mkt_sw_ok, idx, DEFAULT_PAPER_RULES)
    assert ok_cp is False

    # 2. Inst flow (foreign + prop) < -50B fails
    ok_flow, _ = pt._evaluate_buy_signal(_make_feat(0.75, 20.0, 20.0), "NONE", True, True, risk, _make_sc(-40.0, -20.0), mkt_sw_ok, idx, DEFAULT_PAPER_RULES)
    assert ok_flow is False

    # 3. Price < 0.97 * MA200 fails, and NaN MA200 fails
    ok_ma200_low, _ = pt._evaluate_buy_signal(_make_feat(0.75, 19.3, 20.0), "NONE", True, True, risk, _make_sc(0.0, 0.0), mkt_sw_ok, idx, DEFAULT_PAPER_RULES)
    ok_ma200_nan, _ = pt._evaluate_buy_signal(_make_feat(0.75, 20.0, np.nan), "NONE", True, True, risk, _make_sc(0.0, 0.0), mkt_sw_ok, idx, DEFAULT_PAPER_RULES)
    assert ok_ma200_low is False
    assert ok_ma200_nan is False

    # 4. ROTATION_OUT must stay disabled in SIDEWAYS even with a top candidate >= 80
    cleaned, features = _make_synthetic_market(n_bars=270, n_down_days=0)
    dates = cleaned.vnindex_df["date"].tolist()
    today = dates[-1]
    feat_aaa = features["AAA"]
    idx_today = feat_aaa.date_to_idx[today]

    # Add a second ticker BBB as top candidate while AAA is held
    df_bbb = cleaned.stock_frames["AAA"].copy()
    cleaned.stock_frames["BBB"] = df_bbb
    cleaned.stock_meta["BBB"] = StockMetadata("BBB", "Stock B", "Chứng khoán", "Sec", "Sec", "2020-01-01", True, 270)
    features["BBB"] = compute_stock_features("BBB", df_bbb, dict(zip(dates, cleaned.vnindex_df["close"])), dict(zip(dates, cleaned.vnindex_df["ad_ret"])))

    eval_map = {
        "AAA": (
            feat_aaa, idx_today, SimpleNamespace(),
            SimpleNamespace(stage_label="Phase C", current_phase="Phase C", is_pre_breakout=False, phase_e=SimpleNamespace(status="NONE"), phase_c=SimpleNamespace(breakdown_hazard=False), phase_d=SimpleNamespace(sos_detected=False, lps_detected=False), part3_dist=None),
            SimpleNamespace(disqualified=False, down_market_resilience=0.2, expected_rr=1.8, invalidation_price=18.0, target_low=22.0, adtv20_vnd=50e9),
            SimpleNamespace(score_total=68.0, current_phase="Phase C", sector="Ngân hàng", proximity_to_resistance_pct=3.0, foreign_net_20d_bn=0.0, prop_net_20d_bn=0.0),
        ),
        "BBB": (
            features["BBB"], features["BBB"].date_to_idx[today], SimpleNamespace(),
            SimpleNamespace(stage_label="Phase D", current_phase="Phase D", is_pre_breakout=True, phase_e=SimpleNamespace(status="NONE"), phase_c=SimpleNamespace(breakdown_hazard=False, spring_detected=True), phase_d=SimpleNamespace(sos_detected=True, lps_detected=False), part3_dist=None),
            SimpleNamespace(disqualified=False, down_market_resilience=2.0, expected_rr=2.5, invalidation_price=18.5, target_low=23.0, adtv20_vnd=80e9),
            SimpleNamespace(score_total=88.0, current_phase="Phase D", sector="Chứng khoán", proximity_to_resistance_pct=1.0, foreign_net_20d_bn=30.0, prop_net_20d_bn=10.0),
        ),
    }
    features["BBB"].close_pos[features["BBB"].date_to_idx[today]] = 0.85

    monkeypatch.setattr(pt, "_eval_4stage_for_pos", lambda *args, **kwargs: (1, "Phase D", SimpleNamespace(active=False, risk_score=10.0, stage_phase="NONE", is_pre_breakdown=False), SimpleNamespace(risk_score=0.0, stage_phase="NONE")))

    ledger = _new_empty_ledger(start_date=dates[-15], rules=DEFAULT_PAPER_RULES)
    ledger["last_processed_date"] = dates[-2]
    ledger["cash_vnd"] = 600_000_000.0
    ledger["open_positions"] = [
        {
            "code": "AAA", "sector": "Ngân hàng", "entry_date": dates[-8],
            "entry_adj_price": 20.1, "entry_raw_price": 20.1, "shares": 10_000,
            "cost_basis_vnd": 201_300_000.0, "entry_fee_vnd": 300_000.0,
            "entry_score": 76.0, "entry_phase": "GĐ1 • Phase D", "entry_reason": "Phase D",
            "stop_price": 18.0, "target_price": 21.5, "peak_adj_price": 20.1,
            "trailing_active": False, "bars_held": 6, "earliest_sell_bar_left": 0,
            "current_adj_price": 20.0, "current_raw_price": 20.0,
            "current_score": 68.0, "current_phase": "GĐ1 • Phase C",
            "unrealized_pnl_vnd": -2_000_000.0, "unrealized_pnl_pct": -0.99,
            "last_updated": dates[-2], "partial_tp_taken": False, "slot_weight": 2.0,  # Full 2/2 SIDEWAYS slots used
        }
    ]
    out_sw = _step_day_portfolio(
        ledger, today, cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES,
        listed_only=False, precomputed_day=(mkt_sw_ok, eval_map),
    )
    assert all(p["code"] != "BBB" for p in out_sw["open_positions"])
    assert not any("ĐẢO HÀNG" in str(a.get("reason", "")) for a in out_sw["action_log"])


def test_f5_uptrend_widened_target_and_trailing_vs_sideways(monkeypatch):
    from types import SimpleNamespace
    from indicator_engine import MarketContext
    import paper_trader as pt

    cleaned, features = _make_synthetic_market(n_bars=270, n_down_days=0)
    dates = cleaned.vnindex_df["date"].tolist()
    today = dates[-1]
    feat = features["AAA"]
    idx_today = feat.date_to_idx[today]
    feat.close_pos[idx_today] = 0.80

    monkeypatch.setattr(pt, "_eval_4stage_for_pos", lambda *args, **kwargs: (1, "Phase D", SimpleNamespace(active=False, risk_score=10.0, stage_phase="NONE", is_pre_breakdown=False), SimpleNamespace(risk_score=0.0, stage_phase="NONE")))

    # Test 1: Buy target price is +10% in UPTREND vs +7% in SIDEWAYS (when risk.target_low is lower)
    mkt_up = MarketContext(
        date=today, vnindex_close=1300.0, vnindex_ma20=1280.0, vnindex_ma50=1250.0,
        vnindex_ma200=1200.0, vnindex_ret_5d=1.2, vnindex_ret_20d=3.0, vnindex_ret_60d=6.0,
        vnindex_regime="UPTREND", vn30_close=1350.0, vn30_ret_20d=3.2,
        advances=200, declines=100, no_change=50, ceiling_stocks=5, floor_stocks=0,
        pct_above_ma20=70.0, pct_above_ma50=72.0, pct_above_ma200=78.0, sector_stats={},
    )
    mkt_sw = MarketContext(
        date=today, vnindex_close=1260.0, vnindex_ma20=1250.0, vnindex_ma50=1255.0,
        vnindex_ma200=1200.0, vnindex_ret_5d=0.4, vnindex_ret_20d=0.8, vnindex_ret_60d=1.5,
        vnindex_regime="SIDEWAYS", vn30_close=1300.0, vn30_ret_20d=0.8,
        advances=180, declines=140, no_change=50, ceiling_stocks=3, floor_stocks=0,
        pct_above_ma20=52.0, pct_above_ma50=50.0, pct_above_ma200=55.0, sector_stats={},
    )
    eval_buy = {
        "AAA": (
            feat, idx_today, SimpleNamespace(),
            SimpleNamespace(stage_label="Phase D", current_phase="Phase D", is_pre_breakout=True, phase_e=SimpleNamespace(status="NONE"), phase_c=SimpleNamespace(breakdown_hazard=False, spring_detected=True), phase_d=SimpleNamespace(sos_detected=True, lps_detected=False), part3_dist=None),
            SimpleNamespace(disqualified=False, down_market_resilience=1.5, expected_rr=2.2, invalidation_price=18.5, target_low=20.5, adtv20_vnd=80e9),
            SimpleNamespace(score_total=82.0, current_phase="Phase D", sector="Bán lẻ", proximity_to_resistance_pct=1.0, foreign_net_20d_bn=20.0, prop_net_20d_bn=5.0),
        )
    }

    led_up = _step_day_portfolio(_new_empty_ledger(dates[-10], DEFAULT_PAPER_RULES), today, cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES, listed_only=False, precomputed_day=(mkt_up, eval_buy))
    led_sw = _step_day_portfolio(_new_empty_ledger(dates[-10], DEFAULT_PAPER_RULES), today, cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES, listed_only=False, precomputed_day=(mkt_sw, eval_buy))
    assert led_up["open_positions"][0]["target_price"] == 22.0   # 20.0 * 1.10
    assert led_sw["open_positions"][0]["target_price"] == 21.4   # 20.0 * 1.07

    # Test 2: Peak 22.0 (+10% over 20.0), cur 20.5 (-6.82% from peak 22.0):
    # - UPTREND (7.0% trail -> triggers <= 20.46) HOLDS
    # - SIDEWAYS (6.0% trail -> triggers <= 20.68) EXITS
    feat.close[idx_today] = 20.5
    feat.raw_close[idx_today] = 20.5
    pos_template = {
        "code": "AAA", "sector": "Bán lẻ", "entry_date": dates[-10],
        "entry_adj_price": 20.0, "entry_raw_price": 20.0, "shares": 10_000,
        "cost_basis_vnd": 200_300_000.0, "entry_fee_vnd": 300_000.0,
        "entry_score": 82.0, "entry_phase": "GĐ1 • Phase D", "entry_reason": "Phase D",
        "stop_price": 18.5, "target_price": 22.5, "peak_adj_price": 22.0,
        "trailing_active": True, "bars_held": 5, "earliest_sell_bar_left": 0,
        "current_adj_price": 20.0, "current_raw_price": 20.0,
        "current_score": 78.0, "current_phase": "GĐ1 • Phase E",
        "unrealized_pnl_vnd": 8_000_000.0, "unrealized_pnl_pct": 4.0,
        "last_updated": dates[-2], "partial_tp_taken": False, "slot_weight": 1.0,
    }
    eval_hold = {
        "AAA": (
            feat, idx_today, SimpleNamespace(),
            SimpleNamespace(stage_label="Phase E", current_phase="Phase E", is_pre_breakout=False, phase_e=SimpleNamespace(status="E_NOT_BROKEN"), phase_c=SimpleNamespace(breakdown_hazard=False), phase_d=SimpleNamespace(sos_detected=False, lps_detected=False), part3_dist=None),
            SimpleNamespace(disqualified=False, down_market_resilience=1.5, expected_rr=2.2, invalidation_price=18.5, target_low=22.5, adtv20_vnd=80e9),
            SimpleNamespace(score_total=78.0, current_phase="Phase E", sector="Bán lẻ", proximity_to_resistance_pct=-2.0, foreign_net_20d_bn=10.0, prop_net_20d_bn=0.0),
        )
    }

    base_led_up = _new_empty_ledger(dates[-15], DEFAULT_PAPER_RULES)
    base_led_up["last_processed_date"] = dates[-2]
    base_led_up["open_positions"] = [dict(pos_template)]
    res_up = _step_day_portfolio(base_led_up, today, cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES, listed_only=False, precomputed_day=(mkt_up, eval_hold))
    assert len(res_up["open_positions"]) == 1  # Holds in UPTREND (-6.82% < 7.0% trail)

    base_led_sw = _new_empty_ledger(dates[-15], DEFAULT_PAPER_RULES)
    base_led_sw["last_processed_date"] = dates[-2]
    base_led_sw["open_positions"] = [dict(pos_template)]
    res_sw = _step_day_portfolio(base_led_sw, today, cleaned, features, DEFAULT_CONFIG, DEFAULT_PAPER_RULES, listed_only=False, precomputed_day=(mkt_sw, eval_hold))
    assert len(res_sw["open_positions"]) == 0  # Exits in SIDEWAYS (-6.82% >= 6.0% trail)
    assert "TRAILING STOP" in res_sw["closed_trades"][0]["exit_reason"]


def test_dividend_buy_guard_blocks_only_from_start_date_without_blocking_sells():
    from types import SimpleNamespace
    from data_cleaning import _is_price_adjusting_event
    from indicator_engine import MarketContext
    from paper_trader import _evaluate_buy_signal, check_dividend_buy_block

    assert _is_price_adjusting_event({"type": "DIVIDEND", "typeDesc": "Cổ tức bằng tiền", "note": "1000 đ/cp"}) is True
    assert _is_price_adjusting_event({"type": "STOCKDIV", "typeDesc": "Cổ tức bằng cổ phiếu", "note": "100:20"}) is True
    assert _is_price_adjusting_event({"type": "KINDDIV", "typeDesc": "Cổ phiếu thưởng", "note": "100:7"}) is True
    assert _is_price_adjusting_event({"type": "ISSUE", "typeDesc": "Phát hành thêm", "note": "100:10"}) is True
    assert _is_price_adjusting_event({"type": "meetingRight", "typeDesc": "Chốt quyền ĐHCĐ", "note": "Họp 2026"}) is False
    assert _is_price_adjusting_event({"type": "LISTED", "typeDesc": "GD bổ sung", "note": "1,000,000 CP"}) is False

    cleaned, features = _make_synthetic_market(n_bars=270)
    feat = features["AAA"]
    b_dates = pd.bdate_range(dt.date(2025, 12, 3), periods=len(feat.dates)).strftime("%Y-%m-%d").tolist()
    b_dates[-3:] = ["2026-12-14", "2026-12-15", "2026-12-16"]
    feat.dates = np.array(b_dates)
    feat.date_to_idx = {d: i for i, d in enumerate(b_dates)}
    for k in range(len(b_dates)):
        feat.close_pos[k] = 0.85
        feat.vol_ratio20[k] = 1.6
    feat.ex_event_flag = np.zeros(len(b_dates), dtype=bool)

    idx_14 = feat.date_to_idx["2026-12-14"]
    idx_15 = feat.date_to_idx["2026-12-15"]
    idx_16 = feat.date_to_idx["2026-12-16"]

    mkt_up = MarketContext(
        date="2026-12-15", vnindex_close=1350.0, vnindex_ma20=1320.0, vnindex_ma50=1280.0,
        vnindex_ma200=1200.0, vnindex_ret_5d=1.2, vnindex_ret_20d=3.0, vnindex_ret_60d=6.0,
        vnindex_regime="UPTREND", vn30_close=1350.0, vn30_ret_20d=3.2,
        advances=200, declines=100, no_change=50, ceiling_stocks=5, floor_stocks=0,
        pct_above_ma20=70.0, pct_above_ma50=72.0, pct_above_ma200=78.0, sector_stats={},
    )
    score_ok = SimpleNamespace(
        score_total=82.0, current_phase="Phase D", sector="Bán lẻ",
        proximity_to_resistance_pct=1.0, foreign_net_20d_bn=20.0, prop_net_20d_bn=5.0,
    )
    risk_div = SimpleNamespace(
        disqualified=False, down_market_resilience=1.5, expected_rr=2.2,
        invalidation_price=18.5, target_low=22.0, adtv20_vnd=80e9,
        price_adjust_events=["2026-12-20: Cổ tức bằng tiền (1500 đ/cp)"],
    )
    risk_clean = SimpleNamespace(
        disqualified=False, down_market_resilience=1.5, expected_rr=2.2,
        invalidation_price=18.5, target_low=22.0, adtv20_vnd=80e9,
        price_adjust_events=[],
    )

    # 1. Before 2026-12-15: guard does NOT retroactively alter history
    ok_14, _ = _evaluate_buy_signal(feat, "NONE", True, True, risk_div, score_ok, mkt_up, idx_14, DEFAULT_PAPER_RULES)
    assert ok_14 is True

    # 2. On/after 2026-12-15: upcoming dividend within 12 days blocks BUY
    ok_15_div, _ = _evaluate_buy_signal(feat, "NONE", True, True, risk_div, score_ok, mkt_up, idx_15, DEFAULT_PAPER_RULES)
    assert ok_15_div is False
    assert "Chặn MUA" in (check_dividend_buy_block(feat, risk_div, idx_15, DEFAULT_PAPER_RULES) or "")

    # 3. Clean ticker (no price-adjusting event, e.g. AGM meeting only) CAN still buy
    ok_15_clean, _ = _evaluate_buy_signal(feat, "NONE", True, True, risk_clean, score_ok, mkt_up, idx_15, DEFAULT_PAPER_RULES)
    assert ok_15_clean is True

    # 4. Recent detected ex_event_flag within 3 bars also blocks BUY on 2026-12-16
    feat.ex_event_flag[idx_15] = True
    ok_16_ex, _ = _evaluate_buy_signal(feat, "NONE", True, True, risk_clean, score_ok, mkt_up, idx_16, DEFAULT_PAPER_RULES)
    assert ok_16_ex is False



# ---------------------------------------------------------------------------------------------------------
# W1c parallel candidate (F5 + flat 25% slots + 1 Leader slot)
# ---------------------------------------------------------------------------------------------------------
def test_w1c_rules_are_isolated_from_f5_defaults():
    from paper_trader import STRATEGY_VERSION, W1C_PAPER_RULES, W1C_STRATEGY_VERSION, _strategy_version

    assert DEFAULT_PAPER_RULES.leader_slots == 0
    assert DEFAULT_PAPER_RULES.flat_slot_sizing is False
    assert DEFAULT_PAPER_RULES.max_weight_normal == 0.20
    assert _strategy_version(DEFAULT_PAPER_RULES) == STRATEGY_VERSION
    assert W1C_PAPER_RULES.leader_slots == 1
    assert W1C_PAPER_RULES.flat_slot_sizing is True
    assert W1C_PAPER_RULES.max_weight_normal == 0.25
    # Market regime definition is unchanged versus F5
    assert W1C_PAPER_RULES.max_positions == DEFAULT_PAPER_RULES.max_positions
    assert W1C_PAPER_RULES.max_positions_sideways == DEFAULT_PAPER_RULES.max_positions_sideways
    assert W1C_PAPER_RULES.downgrade_uptrend_below_ma20 == DEFAULT_PAPER_RULES.downgrade_uptrend_below_ma20
    assert _strategy_version(W1C_PAPER_RULES) == W1C_STRATEGY_VERSION


def test_leader_candidates_require_liquidity_rank_trend_and_no_overextension():
    from types import SimpleNamespace
    from paper_trader import W1C_PAPER_RULES, compute_leader_candidates

    n, idx, d = 150, 149, "2026-06-01"

    def mk(c0, c1, val, ma20_ratio=0.95):
        close = np.linspace(c0, c1, n)
        return SimpleNamespace(
            date_to_idx={d: idx}, close=close, val_ma20=np.full(n, val),
            ma20=close * ma20_ratio, ma50=close * 0.90, ma200=close * 0.70,
        )

    features = {
        "LEAD": mk(10.0, 30.0, 80e9),                     # +200%, liquid, clean trend -> leader
        "OVEREXT": mk(10.0, 25.0, 80e9, ma20_ratio=1 / 1.4),  # strong but 40% above MA20 -> rejected
        "ILLQ": mk(10.0, 22.0, 5e9),                      # strong but only 5bn/day -> rejected
    }
    for i in range(7):
        features[f"F{i}"] = mk(20.0, 20.0 + i * 0.3, 60e9)  # weak fillers (rank < 80)
    eval_map = {c: (f, idx, None, None, None, None) for c, f in features.items()}
    out = compute_leader_candidates(features, eval_map, d, W1C_PAPER_RULES)
    assert [x["code"] for x in out] == ["LEAD"]
    assert out[0]["rank120"] >= 80.0 and out[0]["prio"] > 100.0
    # Held / cooldown names are excluded
    assert compute_leader_candidates(features, eval_map, d, W1C_PAPER_RULES, excluded={"LEAD"}) == []


def _leader_position(entry_date, last_date, peak=20.0, below_cnt=0):
    return {
        "code": "AAA", "sector": "Hóa chất", "entry_date": entry_date,
        "entry_adj_price": 20.0, "entry_raw_price": 20.0, "shares": 10_000,
        "cost_basis_vnd": 200_300_000.0, "entry_fee_vnd": 300_000.0,
        "entry_score": 60.0, "entry_phase": "Leader dẫn dắt", "entry_reason": "[LEADER] test",
        "stop_price": 18.0, "target_price": 0.0, "peak_adj_price": peak,
        "trailing_active": False, "bars_held": 5, "earliest_sell_bar_left": 0,
        "current_adj_price": 20.0, "current_raw_price": 20.0, "current_score": 60.0,
        "current_phase": "Leader dẫn dắt", "unrealized_pnl_vnd": 0.0, "unrealized_pnl_pct": 0.0,
        "last_updated": last_date, "slot_weight": 1.0, "entry_type": "leader", "below_ma_count": below_cnt,
    }


def test_leader_exits_on_two_closes_below_ma50_and_ignores_f5_target():
    from paper_trader import W1C_PAPER_RULES

    cleaned, _ = _make_synthetic_market(n_bars=270, n_down_days=0)
    df = cleaned.stock_frames["AAA"].copy()
    dates = cleaned.vnindex_df["date"].tolist()
    for k in (len(df) - 2, len(df) - 1):  # last two sessions close at 19.0 (below MA50 ~ 20, above -10% stop)
        df.loc[k, ["open", "high", "low", "close", "adOpen", "adHigh", "adLow", "adClose"]] = 19.0
        df.loc[k, "floorPrice"] = 17.0
        df.loc[k, "ceilingPrice"] = 21.0
    cleaned.stock_frames["AAA"] = df
    features = {"AAA": compute_stock_features("AAA", df, dict(zip(dates, cleaned.vnindex_df["close"])), dict(zip(dates, cleaned.vnindex_df["ad_ret"])))}

    ledger = _new_empty_ledger(dates[-10], W1C_PAPER_RULES)
    ledger["last_processed_date"] = dates[-3]
    ledger["cash_vnd"] = 800_000_000.0
    ledger["open_positions"] = [_leader_position(dates[-8], dates[-3])]

    ledger = _step_day_portfolio(ledger, dates[-2], cleaned, features, DEFAULT_CONFIG, W1C_PAPER_RULES)
    assert len(ledger["open_positions"]) == 1  # 1st close below MA50: hold (target_price=0 never triggers TP)
    assert ledger["open_positions"][0]["below_ma_count"] == 1
    assert not ledger["closed_trades"]

    ledger = _step_day_portfolio(ledger, dates[-1], cleaned, features, DEFAULT_CONFIG, W1C_PAPER_RULES)
    assert len(ledger["open_positions"]) == 0
    assert "THOÁT LEADER" in ledger["closed_trades"][-1]["exit_reason"]


def test_leader_trailing_stop_twenty_percent_from_peak():
    from paper_trader import W1C_PAPER_RULES

    cleaned, features = _make_synthetic_market(n_bars=270, n_down_days=0)
    dates = cleaned.vnindex_df["date"].tolist()
    ledger = _new_empty_ledger(dates[-10], W1C_PAPER_RULES)
    ledger["last_processed_date"] = dates[-2]
    ledger["cash_vnd"] = 800_000_000.0
    ledger["open_positions"] = [_leader_position(dates[-8], dates[-2], peak=25.5)]  # 20.0 <= 25.5 * 0.80
    ledger = _step_day_portfolio(ledger, dates[-1], cleaned, features, DEFAULT_CONFIG, W1C_PAPER_RULES)
    assert len(ledger["open_positions"]) == 0
    assert "CHỐT LEADER TRAILING" in ledger["closed_trades"][-1]["exit_reason"]


def test_w1c_ledger_uses_separate_files_and_version(tmp_path):
    from paper_trader import W1C_PAPER_RULES, W1C_STRATEGY_VERSION

    cleaned, features = _make_synthetic_market(n_bars=265, n_down_days=0)
    update_live_paper_trading(cleaned, features, config=DEFAULT_CONFIG, rules=DEFAULT_PAPER_RULES, ledger_dir=tmp_path, macro_by_date={})
    led = update_live_paper_trading(
        cleaned, features, config=DEFAULT_CONFIG, rules=W1C_PAPER_RULES, ledger_dir=tmp_path,
        macro_by_date={}, ledger_name="w1c",
    )
    assert led["strategy_version"] == W1C_STRATEGY_VERSION
    for f in ("w1c_ledger.json", "w1c_trades.csv", "w1c_actions.csv", "live_ledger.json"):
        assert (tmp_path / f).exists()
    f5_saved = json.loads((tmp_path / "live_ledger.json").read_text(encoding="utf-8"))
    assert f5_saved["strategy_version"] != W1C_STRATEGY_VERSION
