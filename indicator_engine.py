"""Causal technical indicator engine, market context evaluator, and sector strength scorer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from data_cleaning import CleanedMarketData, StockMetadata


@dataclass
class StockFeatureSeries:
    """Precomputed causal indicator arrays for fast point-in-time evaluation."""

    code: str
    dates: np.ndarray
    date_to_idx: Dict[str, int]
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    raw_open: np.ndarray
    raw_high: np.ndarray
    raw_low: np.ndarray
    raw_close: np.ndarray
    ceiling: np.ndarray
    floor: np.ndarray
    volume: np.ndarray
    value: np.ndarray
    ret: np.ndarray
    ma20: np.ndarray
    ma50: np.ndarray
    ma100: np.ndarray
    ma200: np.ndarray
    vol_ma20: np.ndarray
    vol_ma50: np.ndarray
    val_ma20: np.ndarray
    val_ma50: np.ndarray
    atr14: np.ndarray
    atr_pct: np.ndarray
    rsi14: np.ndarray
    high_20: np.ndarray
    low_20: np.ndarray
    high_50: np.ndarray
    low_50: np.ndarray
    high_100: np.ndarray
    low_100: np.ndarray
    high_200: np.ndarray
    low_200: np.ndarray
    spread_atr: np.ndarray
    close_pos: np.ndarray
    vol_ratio20: np.ndarray
    zero_vol_20: np.ndarray
    obv: np.ndarray
    adl: np.ndarray
    vni_close: np.ndarray
    vni_ret: np.ndarray
    rs_line: np.ndarray
    rs_ma20: np.ndarray
    rs_ret_20: np.ndarray
    rs_ret_60: np.ndarray
    foreign_net_val: np.ndarray
    prop_net_val: np.ndarray
    # Unified 4-Stage derived indicators (strictly causal)
    ma20_slope_5d: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    ma20_slope_10d: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    ma50_slope_10d: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    ma100_slope_10d: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    ext_ma20_pct: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    ext_ma50_pct: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    clv: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    dist_day_flag: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    dist_days_20: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    ceil_days_20: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    floor_days_20: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    rs_slope_10d: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    rs_rank_20d: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    rs_rank_60d: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    ex_event_flag: np.ndarray = field(default_factory=lambda: np.array([], dtype=bool))


@dataclass
class SectorStat:
    """Aggregated sector breadth and momentum snapshot at a specific date."""

    sector: str
    stock_count: int
    avg_ret_20d: float
    avg_ret_60d: float
    pct_above_ma50: float
    rank: int


@dataclass
class MarketContext:
    """Point-in-time HOSE market regime, VN-Index/VN30 state, breadth, and sector ranking."""

    date: str
    vnindex_close: float
    vnindex_ma20: float
    vnindex_ma50: float
    vnindex_ma200: float
    vnindex_ret_5d: float
    vnindex_ret_20d: float
    vnindex_ret_60d: float
    vnindex_regime: str  # UPTREND, SIDEWAYS, DOWNTREND
    vn30_close: float
    vn30_ret_20d: float
    advances: int
    declines: int
    no_change: int
    ceiling_stocks: int
    floor_stocks: int
    pct_above_ma20: float
    pct_above_ma50: float
    pct_above_ma200: float
    sector_stats: Dict[str, SectorStat] = field(default_factory=dict)
    regime_note: str = ""
    cycle_breadth: Dict[str, int] = field(default_factory=dict)
    cycle_pct: Dict[str, float] = field(default_factory=dict)


def _wilder_rma(values: np.ndarray, period: int) -> np.ndarray:
    """Compute Wilder's exponentially weighted moving average strictly causally."""
    out = np.full_like(values, np.nan, dtype=np.float64)
    if len(values) < period:
        return out
    first_val = np.nanmean(values[:period])
    out[period - 1] = first_val
    alpha = 1.0 / period
    prev = first_val
    for i in range(period, len(values)):
        v = values[i]
        if np.isnan(v):
            out[i] = prev
        else:
            prev = prev + alpha * (v - prev)
            out[i] = prev
    return out


def compute_atr14(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    """Compute causal Wilder ATR(14)."""
    n = len(close)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    if n > 1:
        prev_c = close[:-1]
        tr[1:] = np.maximum.reduce([
            high[1:] - low[1:],
            np.abs(high[1:] - prev_c),
            np.abs(low[1:] - prev_c),
        ])
    return _wilder_rma(tr, period)


def compute_rsi14(close: np.ndarray, period: int = 14) -> np.ndarray:
    """Compute causal Wilder RSI(14)."""
    n = len(close)
    rsi = np.full(n, 50.0, dtype=np.float64)
    if n <= period:
        return rsi
    diff = np.diff(close, prepend=close[0])
    gains = np.where(diff > 0, diff, 0.0)
    losses = np.where(diff < 0, -diff, 0.0)
    avg_gain = _wilder_rma(gains[1:], period)
    avg_loss = _wilder_rma(losses[1:], period)
    rs = np.where(avg_loss > 1e-12, avg_gain / np.maximum(avg_loss, 1e-12), 100.0)
    rsi_vals = np.where(avg_loss <= 1e-12, np.where(avg_gain > 0, 100.0, 50.0), 100.0 - 100.0 / (1.0 + rs))
    rsi[1:] = np.where(np.isnan(rsi_vals), 50.0, rsi_vals)
    return rsi


def compute_stock_features(
    code: str,
    df: pd.DataFrame,
    vni_map_close: Dict[str, float],
    vni_map_ret: Dict[str, float],
) -> StockFeatureSeries:
    """Precompute all causal technical indicators and RS series for one HOSE stock."""
    dates = df["date"].astype(str).to_numpy()
    date_to_idx = {d: i for i, d in enumerate(dates)}

    o = df["adOpen"].to_numpy(dtype=np.float64)
    h = df["adHigh"].to_numpy(dtype=np.float64)
    l = df["adLow"].to_numpy(dtype=np.float64)
    c = df["adClose"].to_numpy(dtype=np.float64)

    ro = df["open"].to_numpy(dtype=np.float64)
    rh = df["high"].to_numpy(dtype=np.float64)
    rl = df["low"].to_numpy(dtype=np.float64)
    rc = df["close"].to_numpy(dtype=np.float64)
    ceil_p = df["ceilingPrice"].to_numpy(dtype=np.float64)
    floor_p = df["floorPrice"].to_numpy(dtype=np.float64)

    vol = df["nmVolume"].to_numpy(dtype=np.float64)
    val = df["nmValue"].to_numpy(dtype=np.float64)
    ret = df["ad_ret"].to_numpy(dtype=np.float64)

    s_c = pd.Series(c)
    s_h = pd.Series(h)
    s_l = pd.Series(l)
    s_vol = pd.Series(vol)
    s_val = pd.Series(val)

    ma20 = s_c.rolling(20, min_periods=20).mean().to_numpy(dtype=np.float64)
    ma50 = s_c.rolling(50, min_periods=50).mean().to_numpy(dtype=np.float64)
    ma100 = s_c.rolling(100, min_periods=100).mean().to_numpy(dtype=np.float64)
    ma200 = s_c.rolling(200, min_periods=200).mean().to_numpy(dtype=np.float64)

    vol_ma20 = s_vol.rolling(20, min_periods=10).mean().to_numpy(dtype=np.float64)
    vol_ma50 = s_vol.rolling(50, min_periods=20).mean().to_numpy(dtype=np.float64)
    val_ma20 = s_val.rolling(20, min_periods=10).mean().to_numpy(dtype=np.float64)
    val_ma50 = s_val.rolling(50, min_periods=20).mean().to_numpy(dtype=np.float64)

    atr14 = compute_atr14(h, l, c, 14)
    atr_pct = np.where(c > 0, atr14 / c, np.nan)
    rsi14 = compute_rsi14(c, 14)

    high_20 = s_h.rolling(20, min_periods=20).max().to_numpy(dtype=np.float64)
    low_20 = s_l.rolling(20, min_periods=20).min().to_numpy(dtype=np.float64)
    high_50 = s_h.rolling(50, min_periods=50).max().to_numpy(dtype=np.float64)
    low_50 = s_l.rolling(50, min_periods=50).min().to_numpy(dtype=np.float64)
    high_100 = s_h.rolling(100, min_periods=100).max().to_numpy(dtype=np.float64)
    low_100 = s_l.rolling(100, min_periods=100).min().to_numpy(dtype=np.float64)
    high_200 = s_h.rolling(200, min_periods=200).max().to_numpy(dtype=np.float64)
    low_200 = s_l.rolling(200, min_periods=200).min().to_numpy(dtype=np.float64)

    hl_range = h - l
    spread_atr = np.zeros_like(hl_range, dtype=np.float64)
    np.divide(hl_range, atr14, out=spread_atr, where=(~np.isnan(atr14)) & (atr14 > 1e-9))

    close_pos = np.full_like(hl_range, 0.5, dtype=np.float64)
    np.divide(c - l, hl_range, out=close_pos, where=(hl_range > 1e-9))

    vol_ratio20 = np.zeros_like(vol, dtype=np.float64)
    np.divide(vol, vol_ma20, out=vol_ratio20, where=(~np.isnan(vol_ma20)) & (vol_ma20 > 1e-9))

    zero_vol_20 = (s_vol <= 0).astype(float).rolling(20, min_periods=1).sum().to_numpy(dtype=np.float64)

    # OBV & ADL
    sign = np.where(np.diff(c, prepend=c[0]) > 0, 1.0, np.where(np.diff(c, prepend=c[0]) < 0, -1.0, 0.0))
    obv = np.cumsum(sign * vol)
    mfm = np.zeros_like(hl_range, dtype=np.float64)
    np.divide((c - l) - (h - c), hl_range, out=mfm, where=(hl_range > 1e-9))
    adl = np.cumsum(mfm * vol)

    # Align VN-Index
    vni_c = np.array([vni_map_close.get(d, np.nan) for d in dates], dtype=np.float64)
    vni_r = np.array([vni_map_ret.get(d, 0.0) for d in dates], dtype=np.float64)
    vni_c_series = pd.Series(vni_c).ffill().bfill()
    vni_c = vni_c_series.to_numpy(dtype=np.float64)

    rs_line = np.where(vni_c > 0, c / vni_c, np.nan)
    rs_ma20 = pd.Series(rs_line).rolling(20, min_periods=20).mean().to_numpy(dtype=np.float64)

    s_rs = pd.Series(rs_line)
    rs_ret_20 = (s_rs / s_rs.shift(20) - 1.0).to_numpy(dtype=np.float64)
    rs_ret_60 = (s_rs / s_rs.shift(60) - 1.0).to_numpy(dtype=np.float64)

    foreign_net = df["foreign_net_val"].to_numpy(dtype=np.float64) if "foreign_net_val" in df.columns else np.zeros_like(c)
    prop_net = df["prop_net_val"].to_numpy(dtype=np.float64) if "prop_net_val" in df.columns else np.zeros_like(c)
    ex_event = df["is_ex_div_or_split"].to_numpy(dtype=bool) if "is_ex_div_or_split" in df.columns else np.zeros(len(c), dtype=bool)

    # Derived 4-stage metrics (causal MA slopes, extension %, CLV, HOSE events, RS slope)
    s_ma20 = pd.Series(ma20)
    s_ma50 = pd.Series(ma50)
    s_ma100 = pd.Series(ma100)
    ma20_slope_5d = ((s_ma20 / s_ma20.shift(5) - 1.0) * 100.0).fillna(0.0).to_numpy(dtype=np.float64)
    ma20_slope_10d = ((s_ma20 / s_ma20.shift(10) - 1.0) * 100.0).fillna(0.0).to_numpy(dtype=np.float64)
    ma50_slope_10d = ((s_ma50 / s_ma50.shift(10) - 1.0) * 100.0).fillna(0.0).to_numpy(dtype=np.float64)
    ma100_slope_10d = ((s_ma100 / s_ma100.shift(10) - 1.0) * 100.0).fillna(0.0).to_numpy(dtype=np.float64)

    ext_ma20_pct = np.where((~np.isnan(ma20)) & (ma20 > 1e-9), (c / ma20 - 1.0) * 100.0, 0.0)
    ext_ma50_pct = np.where((~np.isnan(ma50)) & (ma50 > 1e-9), (c / ma50 - 1.0) * 100.0, 0.0)

    prev_vol = s_vol.shift(1).fillna(0.0).to_numpy(dtype=np.float64)
    dist_day_flag = np.where(
        (ret <= -0.015) & (vol > prev_vol) & (~np.isnan(vol_ma20)) & (vol > vol_ma20) & (~ex_event),
        1.0,
        0.0,
    )
    dist_days_20 = pd.Series(dist_day_flag).rolling(20, min_periods=1).sum().to_numpy(dtype=np.float64)

    is_ceil_hit = ((ret >= 0.064) | ((~np.isnan(ceil_p)) & (ceil_p > 0) & (rc >= ceil_p * 0.995))) & (vol > 0)
    is_floor_hit = ((ret <= -0.064) | ((~np.isnan(floor_p)) & (floor_p > 0) & (rc <= floor_p * 1.005))) & (~ex_event)
    ceil_days_20 = pd.Series(is_ceil_hit.astype(np.float64)).rolling(20, min_periods=1).sum().to_numpy(dtype=np.float64)
    floor_days_20 = pd.Series(is_floor_hit.astype(np.float64)).rolling(20, min_periods=1).sum().to_numpy(dtype=np.float64)

    rs_slope_10d = ((s_rs / s_rs.shift(10) - 1.0) * 100.0).fillna(0.0).to_numpy(dtype=np.float64)
    rs_rank_20d = np.clip(50.0 + np.nan_to_num(rs_ret_20, nan=0.0) * 250.0, 1.0, 99.0)
    rs_rank_60d = np.clip(50.0 + np.nan_to_num(rs_ret_60, nan=0.0) * 150.0, 1.0, 99.0)

    return StockFeatureSeries(
        code=code,
        dates=dates,
        date_to_idx=date_to_idx,
        open=o,
        high=h,
        low=l,
        close=c,
        raw_open=ro,
        raw_high=rh,
        raw_low=rl,
        raw_close=rc,
        ceiling=ceil_p,
        floor=floor_p,
        volume=vol,
        value=val,
        ret=ret,
        ma20=ma20,
        ma50=ma50,
        ma100=ma100,
        ma200=ma200,
        vol_ma20=vol_ma20,
        vol_ma50=vol_ma50,
        val_ma20=val_ma20,
        val_ma50=val_ma50,
        atr14=atr14,
        atr_pct=atr_pct,
        rsi14=rsi14,
        high_20=high_20,
        low_20=low_20,
        high_50=high_50,
        low_50=low_50,
        high_100=high_100,
        low_100=low_100,
        high_200=high_200,
        low_200=low_200,
        spread_atr=spread_atr,
        close_pos=close_pos,
        vol_ratio20=vol_ratio20,
        zero_vol_20=zero_vol_20,
        obv=obv,
        adl=adl,
        vni_close=vni_c,
        vni_ret=vni_r,
        rs_line=rs_line,
        rs_ma20=rs_ma20,
        rs_ret_20=rs_ret_20,
        rs_ret_60=rs_ret_60,
        foreign_net_val=foreign_net,
        prop_net_val=prop_net,
        ma20_slope_5d=ma20_slope_5d,
        ma20_slope_10d=ma20_slope_10d,
        ma50_slope_10d=ma50_slope_10d,
        ma100_slope_10d=ma100_slope_10d,
        ext_ma20_pct=ext_ma20_pct,
        ext_ma50_pct=ext_ma50_pct,
        clv=close_pos,
        dist_day_flag=dist_day_flag,
        dist_days_20=dist_days_20,
        ceil_days_20=ceil_days_20,
        floor_days_20=floor_days_20,
        rs_slope_10d=rs_slope_10d,
        rs_rank_20d=rs_rank_20d,
        rs_rank_60d=rs_rank_60d,
        ex_event_flag=ex_event,
    )


def build_feature_universe(
    cleaned: CleanedMarketData,
) -> Dict[str, StockFeatureSeries]:
    """Build causal feature series for all cleaned HOSE tickers including daily RS percentile ranks."""
    vni = cleaned.vnindex_df.copy()
    vni["ret"] = vni["close"].pct_change().fillna(0.0)
    vni_map_close = dict(zip(vni["date"].astype(str), vni["close"].astype(float)))
    vni_map_ret = dict(zip(vni["date"].astype(str), vni["ret"].astype(float)))

    features: Dict[str, StockFeatureSeries] = {}
    for code, df in cleaned.stock_frames.items():
        features[code] = compute_stock_features(code, df, vni_map_close, vni_map_ret)

    # Compute causal cross-sectional RS Rank percentiles (0-100) per trading date (zero look-ahead)
    if len(features) >= 5:
        r20_cols: Dict[str, pd.Series] = {}
        r60_cols: Dict[str, pd.Series] = {}
        for code, feat in features.items():
            meta = cleaned.stock_meta.get(code)
            if meta is not None and not meta.is_listed:
                continue
            r20_cols[code] = pd.Series(feat.rs_ret_20, index=feat.dates)
            r60_cols[code] = pd.Series(feat.rs_ret_60, index=feat.dates)
        if len(r20_cols) >= 5:
            df_r20 = pd.DataFrame(r20_cols).rank(axis=1, pct=True) * 100.0
            df_r60 = pd.DataFrame(r60_cols).rank(axis=1, pct=True) * 100.0
            for code in r20_cols:
                feat = features[code]
                s20 = df_r20[code].reindex(feat.dates).to_numpy(dtype=np.float64)
                s60 = df_r60[code].reindex(feat.dates).to_numpy(dtype=np.float64)
                feat.rs_rank_20d = np.where(np.isnan(s20), feat.rs_rank_20d, np.round(s20, 1))
                feat.rs_rank_60d = np.where(np.isnan(s60), feat.rs_rank_60d, np.round(s60, 1))
    return features


def compute_market_context(
    target_date: str,
    cleaned: CleanedMarketData,
    features: Dict[str, StockFeatureSeries],
    listed_only: bool = True,
) -> MarketContext:
    """Evaluate VN-Index regime, VN30, HOSE breadth, and sector ranking strictly at target_date."""
    vni = cleaned.vnindex_df[cleaned.vnindex_df["date"] <= target_date].copy()
    vn30 = cleaned.vn30_df[cleaned.vn30_df["date"] <= target_date].copy()

    if vni.empty:
        raise ValueError(f"No VNINDEX data available up to {target_date}")

    vni["ma20"] = vni["close"].rolling(20, min_periods=1).mean()
    vni["ma50"] = vni["close"].rolling(50, min_periods=1).mean()
    vni["ma200"] = vni["close"].rolling(200, min_periods=1).mean()

    last_vni = vni.iloc[-1]
    v_close = float(last_vni["close"])
    v_ma20 = float(last_vni["ma20"])
    v_ma50 = float(last_vni["ma50"])
    v_ma200 = float(last_vni["ma200"])

    def _pct_n(series: pd.Series, n: int) -> float:
        if len(series) <= n:
            return 0.0
        prev = float(series.iloc[-1 - n])
        return (float(series.iloc[-1]) / prev - 1.0) * 100.0 if prev > 0 else 0.0

    v_ret_5 = _pct_n(vni["close"], 5)
    v_ret_20 = _pct_n(vni["close"], 20)
    v_ret_60 = _pct_n(vni["close"], 60)

    # Slope of MA50 over last 10 sessions
    ma50_prev10 = float(vni["ma50"].iloc[-11]) if len(vni) > 11 else v_ma50
    ma50_slope = (v_ma50 / ma50_prev10 - 1.0) * 100.0 if ma50_prev10 > 0 else 0.0

    # Market regime classification
    if v_close > v_ma50 and v_ma50 > v_ma200 and (v_close > v_ma20 or ma50_slope > 0.2):
        regime = "UPTREND"
        note = "VN-Index giữ xu hướng tăng trung/dài hạn (trên MA50 và MA200); thuận lợi cho breakout."
    elif v_close < v_ma50 and (v_close < v_ma200 or (v_ret_20 < -3.0 and ma50_slope < -0.3)):
        regime = "DOWNTREND"
        note = "VN-Index suy yếu dưới MA50 (rủi ro thị trường chung cao, dễ xuất hiện breakout thất bại)."
    else:
        regime = "SIDEWAYS"
        note = "VN-Index đang đi ngang / tích lũy quanh MA20-MA50; cần chọn lọc kỹ cổ phiếu có sức mạnh tương đối vượt trội."

    vn30_close = float(vn30["close"].iloc[-1]) if not vn30.empty else np.nan
    vn30_ret_20 = _pct_n(vn30["close"], 20) if not vn30.empty else 0.0

    # Breadth & Sector aggregation at target_date
    above_20, above_50, above_200, valid_cnt = 0, 0, 0, 0
    sector_buckets: Dict[str, List[Dict[str, float]]] = {}

    for code, feat in features.items():
        meta: Optional[StockMetadata] = cleaned.stock_meta.get(code)
        if listed_only and (meta is None or not meta.is_listed):
            continue
        idx = feat.date_to_idx.get(target_date)
        if idx is None or idx < 50:
            continue

        c = feat.close[idx]
        m20 = feat.ma20[idx]
        m50 = feat.ma50[idx]
        m200 = feat.ma200[idx]
        if np.isnan(c):
            continue
        valid_cnt += 1
        if not np.isnan(m20) and c > m20:
            above_20 += 1
        if not np.isnan(m50) and c > m50:
            above_50 += 1
        if not np.isnan(m200) and c > m200:
            above_200 += 1

        # Sector stats only on liquid enough stocks to avoid stale flat noise
        if feat.val_ma20[idx] >= 500_000_000.0 and idx >= 60:
            r20 = (c / feat.close[idx - 20] - 1.0) * 100.0 if feat.close[idx - 20] > 0 else 0.0
            r60 = (c / feat.close[idx - 60] - 1.0) * 100.0 if feat.close[idx - 60] > 0 else 0.0
            sec_name = meta.sector if meta else "Khác"
            sector_buckets.setdefault(sec_name, []).append({
                "r20": r20,
                "r60": r60,
                "above50": 1.0 if (not np.isnan(m50) and c > m50) else 0.0,
            })

    pct_20 = (above_20 / valid_cnt * 100.0) if valid_cnt else 0.0
    pct_50 = (above_50 / valid_cnt * 100.0) if valid_cnt else 0.0
    pct_200 = (above_200 / valid_cnt * 100.0) if valid_cnt else 0.0

    # Rank sectors by composite of 20d return, 60d return, and % above MA50
    sec_list: List[SectorStat] = []
    for sec, rows in sector_buckets.items():
        if not rows:
            continue
        avg20 = float(np.mean([r["r20"] for r in rows]))
        avg60 = float(np.mean([r["r60"] for r in rows]))
        p50 = float(np.mean([r["above50"] for r in rows])) * 100.0
        sec_list.append(SectorStat(
            sector=sec,
            stock_count=len(rows),
            avg_ret_20d=avg20,
            avg_ret_60d=avg60,
            pct_above_ma50=p50,
            rank=0,
        ))
    sec_list.sort(key=lambda s: (0.5 * s.avg_ret_20d + 0.3 * s.avg_ret_60d + 0.2 * (s.pct_above_ma50 - 50.0)), reverse=True)
    sector_stats: Dict[str, SectorStat] = {}
    for rank_idx, st in enumerate(sec_list, start=1):
        st.rank = rank_idx
        sector_stats[st.sector] = st

    return MarketContext(
        date=str(last_vni["date"]),
        vnindex_close=v_close,
        vnindex_ma20=v_ma20,
        vnindex_ma50=v_ma50,
        vnindex_ma200=v_ma200,
        vnindex_ret_5d=v_ret_5,
        vnindex_ret_20d=v_ret_20,
        vnindex_ret_60d=v_ret_60,
        vnindex_regime=regime,
        vn30_close=vn30_close,
        vn30_ret_20d=vn30_ret_20,
        advances=int(last_vni.get("advances", 0) or 0),
        declines=int(last_vni.get("declines", 0) or 0),
        no_change=int(last_vni.get("noChange", 0) or 0),
        ceiling_stocks=int(last_vni.get("ceilingStocks", 0) or 0),
        floor_stocks=int(last_vni.get("floorStocks", 0) or 0),
        pct_above_ma20=pct_20,
        pct_above_ma50=pct_50,
        pct_above_ma200=pct_200,
        sector_stats=sector_stats,
        regime_note=note,
    )
