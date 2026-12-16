"""In-process API and chart payload tests for the HOSE Wyckoff web application."""

from __future__ import annotations

from fastapi.testclient import TestClient

from web_app import app


def test_web_api_overview_and_stock_chart():
    with TestClient(app) as client:
        r_home = client.get("/")
        assert r_home.status_code == 200
        assert "HOSE Wyckoff Quant Terminal" in r_home.text

        r_ov = client.get("/api/overview")
        assert r_ov.status_code == 200
        ov = r_ov.json()
        assert ov["stats"]["evaluated_count"] >= 350
        assert len(ov["top15"]) > 0
        first_code = ov["top15"][0]["code"]

        r_det = client.get(f"/api/stock/{first_code}")
        assert r_det.status_code == 200
        det = r_det.json()
        assert det["code"] == first_code
        assert len(det["series"]["candles"]) > 100
        # Verify phase segments are chronologically ordered and non-overlapping
        segs = det["phase_segments"]
        assert len(segs) >= 1
        for i, seg in enumerate(segs):
            assert seg["startDate"] <= seg["endDate"]
            if i > 0:
                assert segs[i - 1]["endDate"] < seg["startDate"]
        # Verify markers are strictly ascending by time
        markers = det["markers"]
        times = [m["time"] for m in markers]
        assert times == sorted(times)

        r_filter = client.get("/api/stocks?min_score=65")
        assert r_filter.status_code == 200
        assert r_filter.json()["count"] >= 1

        r_bt = client.get("/api/backtest")
        assert r_bt.status_code == 200
        assert r_bt.json()["available"] is True

        r_paper = client.get("/api/paper-trading")
        assert r_paper.status_code == 200
        paper = r_paper.json()
        assert "rules" in paper and "live" in paper
        assert paper["rules"]["strategy_version"] == "V4-1"
        assert paper["rules"]["max_positions_sideways"] == 2
        assert paper["rules"]["min_target_pct_uptrend"] == 10.0
        cand = paper.get("candidate") or {}
        assert cand.get("name") == "W1c"
        assert cand["rules"]["strategy_version"] == "W1C-1"
        assert cand["rules"]["max_weight_normal_pct"] == 25.0 and cand["rules"]["leader_slots"] == 1
        assert cand["live"]["summary"]["initial_capital_vnd"] == 1_000_000_000.0
        assert paper["live"]["summary"]["initial_capital_vnd"] == 1_000_000_000.0
        assert len(paper["live"]["summary"]["nav_curve"]) >= 60
        for s_block in (paper["live"]["summary"], cand["live"]["summary"]):
            assert "vnindex_max_drawdown_pct" in s_block
            assert "vnindex_nav_vnd" in s_block
            assert "sharpe_ratio" in s_block and "vnindex_sharpe_ratio" in s_block
            assert "calmar_ratio" in s_block and "beta_vs_vnindex" in s_block
            assert len(s_block["regime_vs_vnindex"]) == 3
            assert len(s_block["monthly_vs_vnindex"]) >= 1
        assert "paper-benchmark-panel" in r_home.text
        assert "paper-regime-vs-vni" in r_home.text
        assert "paper-monthly-vs-vni" in r_home.text
        assert "paper-rules-toggle-header" in r_home.text
        assert 'id="paper-rules-body" style="display:none;' in r_home.text
        assert "paper-dual-open-grid" in r_home.text
        assert "paper-dual-closed-grid" in r_home.text
        assert "paper-dual-log-grid" in r_home.text

        r_csv = client.get("/api/export/top15")
        assert r_csv.status_code == 200
        assert "Mã cổ phiếu" in r_csv.text

        r_pa = client.get("/api/export/paper-actions")
        assert r_pa.status_code == 200
        r_pt = client.get("/api/export/paper-trades")
        assert r_pt.status_code == 200
        r_wa = client.get("/api/export/w1c-actions")
        assert r_wa.status_code == 200
        r_wt = client.get("/api/export/w1c-trades")
        assert r_wt.status_code == 200

        r_atc = client.get("/api/atc-watchlist")
        assert r_atc.status_code == 200
        atc = r_atc.json()
        assert "market_gate" in atc and "buy_ready" in atc and "near_watch" in atc and "sell_alerts" in atc
        for item in (atc["buy_ready"][:2] + atc["near_watch"][:2]):
            item_det = client.get(f"/api/stock/{item['code']}").json()
            assert item["score"] == round(float(item_det["cycle"]["cycle_score"]), 1)

        r_sch = client.get("/api/scheduler/status")
        assert r_sch.status_code == 200
        assert r_sch.json()["scheduler"]["atc_time"] == "14:30"
        assert r_sch.json()["scheduler"]["eod_time"] == "15:30"


def test_static_export_bundle_exists_and_valid(tmp_path):
    import json
    from export_static import export_static_site

    res = export_static_site(out_dir=tmp_path / "site", lookback_bars=260, run_backtest_if_missing=False)
    assert res["exported_stocks"] >= 350
    out_dir = tmp_path / "site"
    html = (out_dir / "index.html").read_text(encoding="utf-8")
    assert "window.WQ_STATIC_MODE = true;" in html
    assert "./static/app.js" in html
    assert (out_dir / ".nojekyll").exists()
    ov = json.loads((out_dir / "data" / "overview.json").read_text(encoding="utf-8"))
    assert len(ov["top15"]) > 0
    first_code = ov["top15"][0]["code"]
    assert (out_dir / "data" / "stocks" / f"{first_code}.json").exists()
    assert (out_dir / "data" / "paper_trading.json").exists()
    paper = json.loads((out_dir / "data" / "paper_trading.json").read_text(encoding="utf-8"))
    assert paper["live"]["summary"]["closed_count"] == len(paper["live"]["closed_trades"])
    assert (out_dir / "data" / "paper_actions.csv").exists()
    assert (out_dir / "data" / "paper_trades.csv").exists()

