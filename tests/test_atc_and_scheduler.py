"""Unit tests for 14:30 ATC intraday scan, 15:30 EOD cache/ledger repair, and local scheduler."""

from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd

from config import DEFAULT_CONFIG
from data_cleaning import CleanedMarketData, StockMetadata
from data_provider import HOSEDataProvider, ICT_TZ
from indicator_engine import compute_stock_features
from paper_trader import DEFAULT_PAPER_RULES, _new_empty_ledger, update_live_paper_trading
from web_app import LocalMarketScheduler


def test_merge_ssi_intraday_bars_updates_and_appends():
    prices_df = pd.DataFrame([
        {
            "code": "AAA", "floor": "HOSE", "date": "2026-12-15", "type": "STOCK",
            "basicPrice": 20.0, "ceilingPrice": 21.4, "floorPrice": 18.6,
            "open": 20.1, "high": 20.3, "low": 20.0, "close": 20.2,
            "adOpen": 20.1, "adHigh": 20.3, "adLow": 20.0, "adClose": 20.2,
            "nmVolume": 100_000.0, "nmValue": 2_020_000_000.0,
            "ptVolume": 0.0, "ptValue": 0.0,
        },
    ])
    ssi_df = pd.DataFrame([
        {
            "code": "AAA", "tradingDate": "20261215", "session": "ATC",
            "openPrice": 20100, "highest": 20600, "lowest": 20000,
            "matchedPrice": 20200, "expectedMatchedPrice": 20550,
            "refPrice": 20000, "ceiling": 21400, "floor": 18600,
            "nmTotalTradedQty": 180_000, "nmTotalTradedValue": 3_680_000_000,
        },
        {
            "code": "BBB", "tradingDate": "20261215", "session": "LO",
            "openPrice": 31000, "highest": 31500, "lowest": 30800,
            "matchedPrice": 31400, "expectedMatchedPrice": 0,
            "refPrice": 30900, "ceiling": 33050, "floor": 28750,
            "nmTotalTradedQty": 250_000, "nmTotalTradedValue": 7_800_000_000,
        },
    ])

    merged, cnt = HOSEDataProvider._merge_ssi_intraday_bars(prices_df, ssi_df, "2026-12-15")
    assert cnt == 2
    aaa = merged[merged["code"] == "AAA"].iloc[0]
    bbb = merged[merged["code"] == "BBB"].iloc[0]
    assert aaa["close"] == 20.55  # expectedMatchedPrice in ATC converts to thousand VND
    assert aaa["high"] == 20.6
    assert aaa["nmVolume"] == 180_000.0
    assert bbb["close"] == 31.4
    assert bbb["date"] == "2026-12-15"


def _make_clean_day_universe(n_bars: int, last_price: float) -> tuple[CleanedMarketData, dict]:
    start = dt.date(2025, 6, 1)
    dates = pd.bdate_range(start, periods=n_bars).strftime("%Y-%m-%d").tolist()
    vni_closes = np.linspace(1200.0, 1320.0, n_bars)
    vni_df = pd.DataFrame({
        "date": dates,
        "close": vni_closes,
        "ad_ret": pd.Series(vni_closes).pct_change().fillna(0.0).to_numpy(),
    })

    closes = np.full(n_bars, 20.0)
    closes[-1] = last_price
    opens = np.concatenate([[closes[0]], closes[:-1]])
    highs = np.maximum(opens, closes) * 1.005
    lows = np.minimum(opens, closes) * 0.995
    volumes = np.full(n_bars, 1_000_000.0)
    df = pd.DataFrame({
        "date": dates, "open": opens, "high": highs, "low": lows, "close": closes,
        "adOpen": opens, "adHigh": highs, "adLow": lows, "adClose": closes,
        "ceilingPrice": closes * 1.07, "floorPrice": closes * 0.93,
        "nmVolume": volumes, "nmValue": volumes * closes * 1000.0,
        "ad_ret": pd.Series(closes).pct_change().fillna(0.0).to_numpy(),
        "foreign_net_val": np.zeros(n_bars), "prop_net_val": np.zeros(n_bars),
    })
    meta = StockMetadata("AAA", "Test Stock", "Ngân hàng", "Banks", "Banks", "2020-01-01", True, total_sessions=n_bars)
    cleaned = CleanedMarketData(
        stock_frames={"AAA": df}, stock_meta={"AAA": meta},
        vnindex_df=vni_df, vn30_df=vni_df.copy(), latest_date=dates[-1],
        excluded_insufficient_history={}, cleaning_stats={},
    )
    feat = compute_stock_features("AAA", df, dict(zip(dates, vni_closes)), dict(zip(dates, vni_df["ad_ret"])))
    return cleaned, {"AAA": feat}


def test_provisional_atc_reconciles_open_and_closed_at_eod(tmp_path):
    n_bars = 270
    cleaned_1430, feat_1430 = _make_clean_day_universe(n_bars, last_price=20.0)
    dates = cleaned_1430.vnindex_df["date"].tolist()
    yesterday = dates[-2]
    today = dates[-1]

    # Scenario 1: Open T+1 position (blocked by T+2.5 sell lock) gets mark-to-market repaired from 20.0 (14:30) to 20.6 (15:30)
    ledger = _new_empty_ledger(start_date=dates[-10], rules=DEFAULT_PAPER_RULES)
    ledger["last_processed_date"] = yesterday
    ledger["cash_vnd"] = 800_000_000.0
    ledger["open_positions"] = [{
        "code": "AAA", "sector": "Ngân hàng", "entry_date": yesterday,
        "entry_adj_price": 19.5, "entry_raw_price": 19.5, "shares": 10_000,
        "cost_basis_vnd": 195_292_500.0, "entry_fee_vnd": 292_500.0,
        "entry_score": 78.0, "entry_phase": "GĐ1 • Phase D", "entry_reason": "Phase D",
        "stop_price": 17.5, "target_price": 22.0, "peak_adj_price": 20.0,
        "trailing_active": False, "bars_held": 0, "earliest_sell_bar_left": 3,
        "current_adj_price": 19.5, "current_raw_price": 19.5,
        "current_score": 76.0, "current_phase": "GĐ1 • Phase D",
        "unrealized_pnl_vnd": 0.0, "unrealized_pnl_pct": 0.0,
        "last_updated": yesterday, "partial_tp_taken": False, "pending_sell": False,
        "pending_sell_reason": "", "slot_weight": 1.0,
    }]
    (tmp_path / "live_ledger.json").write_text(json.dumps(ledger, ensure_ascii=False), encoding="utf-8")

    # 1. Run 14:30 provisional ATC update at price = 20.0
    prov_ledger = update_live_paper_trading(
        cleaned_1430, feat_1430, DEFAULT_CONFIG, DEFAULT_PAPER_RULES,
        ledger_dir=tmp_path, macro_by_date={d: {} for d in dates},
        mkt_dist_by_date={d: {} for d in dates}, session_mode="ATC_PROVISIONAL",
    )
    assert prov_ledger["provisional_date"] == today
    assert prov_ledger["provisional_session"] == "ATC_1430"
    assert isinstance(prov_ledger["pre_provisional_snapshot"], dict)
    assert prov_ledger["open_positions"][0]["current_adj_price"] == 20.0
    assert prov_ledger["open_positions"][0]["bars_held"] == 1
    assert prov_ledger["nav_history"][-1]["time"] == today

    # 2. Run 15:30 settled EOD repair when closing price settled at 20.6 -> bars_held stays 1 & price repairs to 20.6
    cleaned_1530, feat_1530 = _make_clean_day_universe(n_bars, last_price=20.6)
    eod_ledger = update_live_paper_trading(
        cleaned_1530, feat_1530, DEFAULT_CONFIG, DEFAULT_PAPER_RULES,
        ledger_dir=tmp_path, macro_by_date={d: {} for d in dates},
        mkt_dist_by_date={d: {} for d in dates}, session_mode="EOD_FINAL",
    )
    assert eod_ledger["provisional_date"] == ""
    assert eod_ledger["provisional_session"] == "EOD_1530"
    assert eod_ledger["pre_provisional_snapshot"] is None
    assert eod_ledger["last_processed_date"] == today
    assert eod_ledger["open_positions"][0]["current_adj_price"] == 20.6
    assert eod_ledger["open_positions"][0]["bars_held"] == 1
    assert len(eod_ledger["nav_history"]) == 1  # No duplicate NAV entry for today

    # Scenario 2: Mature T+5 position closed provisionally at 14:30 (20.0) gets reconciled to 15:30 closing price (20.6) with 1 trade (no double-sell)
    dir2 = tmp_path / "closed_reconcile"
    dir2.mkdir()
    ledger2 = _new_empty_ledger(start_date=dates[-10], rules=DEFAULT_PAPER_RULES)
    ledger2["last_processed_date"] = yesterday
    ledger2["cash_vnd"] = 800_000_000.0
    pos_t5 = dict(ledger["open_positions"][0])
    pos_t5.update({"entry_date": dates[-8], "bars_held": 5, "earliest_sell_bar_left": 0})
    ledger2["open_positions"] = [pos_t5]
    (dir2 / "live_ledger.json").write_text(json.dumps(ledger2, ensure_ascii=False), encoding="utf-8")

    prov2 = update_live_paper_trading(
        cleaned_1430, feat_1430, DEFAULT_CONFIG, DEFAULT_PAPER_RULES,
        ledger_dir=dir2, macro_by_date={d: {} for d in dates},
        mkt_dist_by_date={d: {} for d in dates}, session_mode="ATC_PROVISIONAL",
    )
    assert len(prov2["closed_trades"]) == 1
    assert prov2["closed_trades"][0]["exit_adj_price"] == 20.0
    assert "[Tạm ATC 14:30]" in prov2["action_log"][0]["reason"]

    eod2 = update_live_paper_trading(
        cleaned_1530, feat_1530, DEFAULT_CONFIG, DEFAULT_PAPER_RULES,
        ledger_dir=dir2, macro_by_date={d: {} for d in dates},
        mkt_dist_by_date={d: {} for d in dates}, session_mode="EOD_FINAL",
    )
    assert len(eod2["closed_trades"]) == 1
    assert eod2["closed_trades"][0]["exit_adj_price"] == 20.6
    assert "[Tạm ATC 14:30]" not in eod2["action_log"][0]["reason"]

    # Scenario 3 verifies 15:30 EOD NEVER opens/cancels trades (updates numbers only)
    dir3 = tmp_path / "no_trade_at_1530"
    dir3.mkdir()
    ledger3 = _new_empty_ledger(start_date=dates[-10], rules=DEFAULT_PAPER_RULES)
    ledger3["last_processed_date"] = yesterday
    ledger3["cash_vnd"] = 800_000_000.0
    ledger3["open_positions"] = [{
        "code": "AAA", "sector": "Ngân hàng", "entry_date": today,
        "entry_adj_price": 20.0, "entry_raw_price": 20.0, "shares": 10_000,
        "cost_basis_vnd": 200_300_000.0, "entry_fee_vnd": 300_000.0,
        "entry_score": 78.0, "entry_phase": "GĐ1 • Phase D",
        "entry_reason": "[Tạm ATC 14:30] [GĐ 1 • Tích lũy] Phase D • Điểm 78.0",
        "stop_price": 18.5, "target_price": 22.0, "peak_adj_price": 20.0,
        "trailing_active": False, "bars_held": 0, "earliest_sell_bar_left": 3,
        "current_adj_price": 20.0, "current_raw_price": 20.0,
        "current_score": 78.0, "current_phase": "GĐ1 • Phase D",
        "unrealized_pnl_vnd": -800_000.0, "unrealized_pnl_pct": -0.4,
        "last_updated": today, "partial_tp_taken": False, "pending_sell": False,
        "pending_sell_reason": "", "slot_weight": 1.0,
    }]
    ledger3["action_log"] = [{
        "date": today, "action": "BUY", "code": "AAA", "price": 20.0, "raw_price": 20.0,
        "shares": 10_000, "value_vnd": 200_000_000.0, "fee_vnd": 300_000.0,
        "score": 78.0, "phase": "GĐ1 • Phase D",
        "reason": "[Tạm ATC 14:30] [GĐ 1 • Tích lũy] Phase D • Điểm 78.0", "pnl_pct": None,
    }]
    ledger3["provisional_date"] = today
    ledger3["provisional_session"] = "ATC_1430"
    pre3 = _new_empty_ledger(start_date=dates[-10], rules=DEFAULT_PAPER_RULES)
    pre3["last_processed_date"] = yesterday
    pre3["cash_vnd"] = 1_000_300_000.0
    ledger3["pre_provisional_snapshot"] = pre3
    (dir3 / "live_ledger.json").write_text(json.dumps(ledger3, ensure_ascii=False), encoding="utf-8")

    eod3 = update_live_paper_trading(
        cleaned_1530, feat_1530, DEFAULT_CONFIG, DEFAULT_PAPER_RULES,
        ledger_dir=dir3, macro_by_date={d: {} for d in dates},
        mkt_dist_by_date={d: {} for d in dates}, session_mode="EOD_FINAL",
    )
    # Kept the exact 14:30 BUY without cancelling or adding new sells, reconciled entry price & cash to 20.6
    assert len(eod3["open_positions"]) == 1
    assert len(eod3["closed_trades"]) == 0
    assert len(eod3["action_log"]) == 1
    assert eod3["open_positions"][0]["entry_adj_price"] == 20.6
    assert eod3["open_positions"][0]["current_adj_price"] == 20.6
    assert "[Tạm ATC 14:30]" not in eod3["open_positions"][0]["entry_reason"]
    assert "[Tạm ATC 14:30]" not in eod3["action_log"][0]["reason"]
    expected_new_cost = 10_000 * 20.6 * 1000.0 * (1.0 + DEFAULT_CONFIG.buy_fee_rate)
    assert round(eod3["cash_vnd"], 0) == round(1_000_300_000.0 - expected_new_cost, 0)

    # Scenario 4: Running EOD_FINAL alone (without prior 14:30 run) updates open metrics only — ZERO buys/sells
    dir4 = tmp_path / "eod_without_atc"
    dir4.mkdir()
    ledger4 = _new_empty_ledger(start_date=dates[-10], rules=DEFAULT_PAPER_RULES)
    ledger4["last_processed_date"] = yesterday
    ledger4["cash_vnd"] = 800_000_000.0
    ledger4["open_positions"] = [pos_t5]  # mature T+5 position that _step_day_portfolio would have exited!
    (dir4 / "live_ledger.json").write_text(json.dumps(ledger4, ensure_ascii=False), encoding="utf-8")

    eod4 = update_live_paper_trading(
        cleaned_1530, feat_1530, DEFAULT_CONFIG, DEFAULT_PAPER_RULES,
        ledger_dir=dir4, macro_by_date={d: {} for d in dates},
        mkt_dist_by_date={d: {} for d in dates}, session_mode="EOD_FINAL",
    )
    assert len(eod4["open_positions"]) == 1
    assert len(eod4["closed_trades"]) == 0
    assert len(eod4["action_log"]) == 0
    assert eod4["open_positions"][0]["current_adj_price"] == 20.6
    assert eod4["open_positions"][0]["bars_held"] == 6
    assert eod4["last_processed_date"] == today

    # Scenario 5: Daytime INTRADAY_WAIT_ATC updates preview price & keeps yesterday snapshot so 14:30 can still trade
    dir5 = tmp_path / "wait_atc_then_1430"
    dir5.mkdir()
    ledger5 = _new_empty_ledger(start_date=dates[-10], rules=DEFAULT_PAPER_RULES)
    ledger5["last_processed_date"] = yesterday
    ledger5["cash_vnd"] = 800_000_000.0
    ledger5["open_positions"] = [pos_t5]
    (dir5 / "live_ledger.json").write_text(json.dumps(ledger5, ensure_ascii=False), encoding="utf-8")

    wait5 = update_live_paper_trading(
        cleaned_1430, feat_1430, DEFAULT_CONFIG, DEFAULT_PAPER_RULES,
        ledger_dir=dir5, macro_by_date={d: {} for d in dates},
        mkt_dist_by_date={d: {} for d in dates}, session_mode="INTRADAY_WAIT_ATC",
    )
    assert wait5["provisional_session"] == "INTRADAY_WAIT_ATC"
    assert isinstance(wait5["pre_provisional_snapshot"], dict)
    assert len(wait5["closed_trades"]) == 0  # did NOT trade during pre-ATC preview
    assert wait5["open_positions"][0]["current_adj_price"] == 20.0
    assert wait5["open_positions"][0]["bars_held"] == 6

    atc5 = update_live_paper_trading(
        cleaned_1430, feat_1430, DEFAULT_CONFIG, DEFAULT_PAPER_RULES,
        ledger_dir=dir5, macro_by_date={d: {} for d in dates},
        mkt_dist_by_date={d: {} for d in dates}, session_mode="ATC_PROVISIONAL",
    )
    assert atc5["provisional_session"] == "ATC_1430"
    assert len(atc5["closed_trades"]) == 1  # rolled back preview and executed 14:30 ATC rule cleanly


class _DummyService:
    def __init__(self, tmp_path):
        self.config = type("Cfg", (), {"cache_dir": tmp_path})()
        self._ready_event = type("Evt", (), {"is_set": staticmethod(lambda: True)})()
        self.cleaned = type("Cln", (), {"latest_date": "2026-12-15"})()
        self.bundle = type("Bnd", (), {"audit_info": {"is_provisional": False, "latest_trading_date": "2026-12-15"}})()
        self.calls = []

    def initialize(self, force_refresh=False, tail_refresh=False, scan_mode="auto"):
        self.calls.append((force_refresh, tail_refresh, scan_mode))
        self.bundle.audit_info["is_provisional"] = scan_mode == "atc"


def test_local_scheduler_triggers_atc_and_eod(tmp_path):
    svc = _DummyService(tmp_path)
    sched = LocalMarketScheduler(svc)

    # Manual daytime scans before 14:30 / 15:30 must NOT lock out automatic 14:30 ATC or 15:30 EOD runs
    sched.mark_run("atc", "2026-12-15", at_dt=dt.datetime(2026, 12, 15, 11, 30, tzinfo=ICT_TZ))
    sched.mark_run("eod", "2026-12-15", at_dt=dt.datetime(2026, 12, 15, 13, 0, tzinfo=ICT_TZ))
    assert sched.last_atc_date == ""
    assert sched.last_eod_date == ""

    # Tuesday morning 10:00 -> do nothing
    assert sched.check_and_run_due(dt.datetime(2026, 12, 15, 10, 0, tzinfo=ICT_TZ)) is None
    # Tuesday 14:30 -> triggers ATC scan even after earlier morning test
    assert sched.check_and_run_due(dt.datetime(2026, 12, 15, 14, 30, tzinfo=ICT_TZ)) == "atc"
    assert svc.calls[-1] == (False, True, "atc")
    # Calling again at 14:35 on same day -> already ran today
    assert sched.check_and_run_due(dt.datetime(2026, 12, 15, 14, 35, tzinfo=ICT_TZ)) is None
    # Tuesday 15:30 -> triggers EOD repair scan & clears provisional
    assert sched.check_and_run_due(dt.datetime(2026, 12, 15, 15, 30, tzinfo=ICT_TZ)) == "eod"
    assert svc.calls[-1] == (False, True, "eod")
    assert svc.bundle.audit_info["is_provisional"] is False
    # If another provisional scan runs manually after 15:30, scheduler auto-repairs it back to EOD
    svc.bundle.audit_info["is_provisional"] = True
    assert sched.check_and_run_due(dt.datetime(2026, 12, 15, 15, 35, tzinfo=ICT_TZ)) == "eod"
    # Calling on Saturday 15:35 -> skipped
    assert sched.check_and_run_due(dt.datetime(2026, 12, 19, 15, 35, tzinfo=ICT_TZ)) is None
