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
