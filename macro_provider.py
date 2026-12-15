from __future__ import annotations

import datetime
import json
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd


def _fetch_yahoo_close_df(symbol: str, start_ts: int, end_ts: int, timeout: int = 12) -> pd.DataFrame:
    """Fetch daily close prices from Yahoo Finance chart API."""
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}"
        f"?period1={start_ts}&period2={end_ts}&interval=1d"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    result = payload["chart"]["result"][0]
    timestamps = result.get("timestamp", [])
    closes = result.get("indicators", {}).get("quote", [{}])[0].get("close", [])
    rows = []
    for ts, close_val in zip(timestamps, closes):
        if close_val is None:
            continue
        d_str = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d")
        rows.append((d_str, float(close_val)))
    if not rows:
        return pd.DataFrame(columns=["date", "close"])
    return pd.DataFrame(rows, columns=["date", "close"]).drop_duplicates("date").sort_values("date").reset_index(drop=True)


def _fetch_vndirect_foreign_df(size: int = 450, timeout: int = 12) -> pd.DataFrame:
    """Fetch daily HOSE/VNINDEX foreign net trading value (billion VND) from VNDirect API."""
    url = f"https://api-finfo.vndirect.com.vn/v4/foreigns?q=code:VNINDEX&size={size}&sort=tradingDate:desc"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8")).get("data", [])
    rows = []
    for row in data:
        rows.append({
            "date": str(row.get("tradingDate", "")),
            "net_bil": float(row.get("netVal", 0.0)) / 1e9,
        })
    if not rows:
        return pd.DataFrame(columns=["date", "net_bil"])
    return pd.DataFrame(rows).drop_duplicates("date").sort_values("date").reset_index(drop=True)


def _latest_row(df: pd.DataFrame, target_date: str, strict_before: bool) -> Optional[pd.Series]:
    if df.empty:
        return None
    sub = df[df["date"] < target_date] if strict_before else df[df["date"] <= target_date]
    if sub.empty:
        return None
    return sub.iloc[-1]


def _safe_fetch_yahoo(symbol: str, start_ts: int, end_ts: int) -> pd.DataFrame:
    try:
        df = _fetch_yahoo_close_df(symbol, start_ts, end_ts)
        if not df.empty:
            df["ma20"] = df["close"].rolling(20, min_periods=5).mean()
            df["ret_5d"] = (df["close"] / df["close"].shift(5) - 1.0) * 100.0
            df["ret_20d"] = (df["close"] / df["close"].shift(20) - 1.0) * 100.0
        return df
    except Exception:
        return pd.DataFrame(columns=["date", "close"])


def build_macro_m9_map(
    vni_dates: List[str],
    cache_dir: Optional[Path] = None,
    force_refresh_latest: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Build strictly causal daily macro map (M9: USD/VND + DXY + Foreign 5d net flow, plus US10Y, VIX, Brent).

    Falls back to cached macro_daily.json (or empty dict) if network is unavailable.
    """
    cache_path = (cache_dir / "macro_daily.json") if cache_dir is not None else None
    cached_map: Dict[str, Dict[str, Any]] = {}
    if cache_path is not None and cache_path.exists():
        try:
            cached_map = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cached_map = {}

    if not vni_dates:
        return cached_map
    if force_refresh_latest:
        cached_map.pop(str(vni_dates[-1]), None)

    try:
        first_dt = datetime.datetime.strptime(vni_dates[0], "%Y-%m-%d") - datetime.timedelta(days=60)
        last_dt = datetime.datetime.strptime(vni_dates[-1], "%Y-%m-%d") + datetime.timedelta(days=2)
        start_ts = int(first_dt.replace(tzinfo=datetime.timezone.utc).timestamp())
        end_ts = int(last_dt.replace(tzinfo=datetime.timezone.utc).timestamp())

        usdvnd = _safe_fetch_yahoo("VND=X", start_ts, end_ts)
        dxy = _safe_fetch_yahoo("DX-Y.NYB", start_ts, end_ts)
        us10y = _safe_fetch_yahoo("^TNX", start_ts, end_ts)
        vix = _safe_fetch_yahoo("^VIX", start_ts, end_ts)
        brent = _safe_fetch_yahoo("BZ=F", start_ts, end_ts)
        try:
            foreign = _fetch_vndirect_foreign_df(size=max(450, len(vni_dates) + 60))
        except Exception:
            foreign = pd.DataFrame(columns=["date", "net_bil"])

        if not foreign.empty:
            foreign["net_5d_bil"] = foreign["net_bil"].rolling(5, min_periods=1).sum()

        macro_map: Dict[str, Dict[str, Any]] = dict(cached_map)
        for d in vni_dates:
            r_fx = _latest_row(usdvnd, d, strict_before=False)
            r_dxy = _latest_row(dxy, d, strict_before=True)
            r_tnx = _latest_row(us10y, d, strict_before=True)
            r_vix = _latest_row(vix, d, strict_before=True)
            r_brent = _latest_row(brent, d, strict_before=True)
            r_for = _latest_row(foreign, d, strict_before=False)

            fx_val = float(r_fx["close"]) if r_fx is not None else 0.0
            fx_ma20 = float(r_fx["ma20"]) if r_fx is not None and pd.notna(r_fx["ma20"]) else 0.0
            fx_ret20 = float(r_fx["ret_20d"]) if r_fx is not None and pd.notna(r_fx["ret_20d"]) else 0.0

            dxy_val = float(r_dxy["close"]) if r_dxy is not None else 0.0
            dxy_ma20 = float(r_dxy["ma20"]) if r_dxy is not None and pd.notna(r_dxy["ma20"]) else 0.0
            dxy_ret5 = float(r_dxy["ret_5d"]) if r_dxy is not None and pd.notna(r_dxy["ret_5d"]) else 0.0

            us10y_val = float(r_tnx["close"]) if r_tnx is not None else 0.0
            vix_val = float(r_vix["close"]) if r_vix is not None else 0.0
            brent_val = float(r_brent["close"]) if r_brent is not None else 0.0

            for_net1d = float(r_for["net_bil"]) if r_for is not None else 0.0
            for_net5d = float(r_for["net_5d_bil"]) if r_for is not None else 0.0

            fx_hot = bool(fx_ma20 > 0 and fx_val > fx_ma20 and fx_ret20 > 0.3)
            dxy_hot = bool(dxy_ma20 > 0 and dxy_val > dxy_ma20 and dxy_ret5 > 0.3)
            for_hot = bool(r_for is not None and for_net5d <= -1500.0)
            stress_count = int(fx_hot) + int(dxy_hot) + int(for_hot)

            macro_map[d] = {
                "fx": round(fx_val, 2),
                "fx_ma20": round(fx_ma20, 2),
                "fx_ret20d": round(fx_ret20, 2),
                "dxy": round(dxy_val, 2),
                "dxy_ma20": round(dxy_ma20, 2),
                "dxy_ret5d": round(dxy_ret5, 2),
                "us10y": round(us10y_val, 2),
                "vix": round(vix_val, 2),
                "brent": round(brent_val, 2),
                "for_net1d_bil": round(for_net1d, 1),
                "for_net5d_bil": round(for_net5d, 1),
                "fx_hot": fx_hot,
                "dxy_hot": dxy_hot,
                "for_hot": for_hot,
                "m9_stress_count": stress_count,
                "m9_active": bool(stress_count >= 2),
            }

        if cache_path is not None and macro_map:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(macro_map, ensure_ascii=False), encoding="utf-8")
        return macro_map
    except Exception:
        return cached_map
