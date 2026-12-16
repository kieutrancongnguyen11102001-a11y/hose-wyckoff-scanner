"""Data normalization, alignment, corporate-action verification, and stock hygiene filtering."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from config import DEFAULT_CONFIG, ScannerConfig
from data_provider import MarketDataBundle


PRICE_ADJUSTING_EVENT_TYPES = {
    "DIVIDEND",
    "STOCKDIV",
    "KINDDIV",
    "ISSUE",
    "SPLIT",
    "REVSPLIT",
    "BONUS",
}


def _is_price_adjusting_event(row: Dict[str, Any]) -> bool:
    """Return True if a corporate event adjusts HOSE reference price (dividend/split/bonus/rights)."""
    etype_code = str(row.get("type") or "").upper().strip()
    if etype_code in PRICE_ADJUSTING_EVENT_TYPES:
        return True
    text = f"{row.get('typeDesc') or ''} {row.get('note') or ''}".lower()
    if any(k in text for k in ("cổ tức", "cổ phiếu thưởng", "chia tách", "gộp cổ phiếu", "phát hành thêm", "quyền mua", "dividend", "stock dividend", "bonus share", "split")):
        return True
    return False


@dataclass
class StockMetadata:
    """Normalized metadata and latest status flags for a HOSE common stock."""

    code: str
    company_name: str
    sector: str
    sector_en: str
    sector_l3: str
    listed_date: str
    is_listed: bool
    admin_status: str = "NRM"
    perma_halt: bool = False
    trading_status: str = ""
    ssi_bu_vol: float = np.nan
    ssi_sd_vol: float = np.nan
    ssi_nm_vol: float = np.nan
    upcoming_events: List[str] = field(default_factory=list)
    total_sessions: int = 0
    price_adjust_events: List[str] = field(default_factory=list)


@dataclass
class CleanedMarketData:
    """Cleaned, aligned point-in-time-ready HOSE market datasets."""

    stock_frames: Dict[str, pd.DataFrame]
    stock_meta: Dict[str, StockMetadata]
    vnindex_df: pd.DataFrame
    vn30_df: pd.DataFrame
    latest_date: str
    excluded_insufficient_history: Dict[str, int]
    cleaning_stats: Dict[str, Any]


def _clean_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize numeric columns and enforce OHLC bar consistency."""
    df = df.copy()
    num_cols = [
        "open",
        "high",
        "low",
        "close",
        "basicPrice",
        "ceilingPrice",
        "floorPrice",
        "adOpen",
        "adHigh",
        "adLow",
        "adClose",
        "nmVolume",
        "nmValue",
        "ptVolume",
        "ptValue",
        "pctChange",
    ]
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    # Fallback to raw OHLC only where adjusted OHLC is missing
    for adj, raw in [("adOpen", "open"), ("adHigh", "high"), ("adLow", "low"), ("adClose", "close")]:
        df[adj] = df[adj].where(df[adj].notna() & (df[adj] > 0), df[raw])

    df = df.dropna(subset=["date", "adClose", "close"])
    df = df[(df["adClose"] > 0) & (df["close"] > 0)]
    df = df.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)

    if df.empty:
        return df

    for c in ["adOpen", "adHigh", "adLow"]:
        df[c] = df[c].fillna(df["adClose"])
    for c in ["open", "high", "low"]:
        df[c] = df[c].fillna(df["close"])

    # Enforce OHLC envelope without distorting valid data
    df["adHigh"] = np.maximum.reduce([df["adOpen"], df["adClose"], df["adHigh"]])
    df["adLow"] = np.minimum.reduce([df["adOpen"], df["adClose"], df["adLow"]])
    df["high"] = np.maximum.reduce([df["open"], df["close"], df["high"]])
    df["low"] = np.minimum.reduce([df["open"], df["close"], df["low"]])

    for vcol in ["nmVolume", "nmValue", "ptVolume", "ptValue"]:
        df[vcol] = df[vcol].fillna(0.0).clip(lower=0.0)

    # Recompute exact adjusted daily return strictly from adClose and flag ex-dividend/split jumps
    df["ad_ret"] = df["adClose"].pct_change().fillna(0.0)
    raw_ret = df["close"].pct_change().fillna(0.0)
    adj_ratio = (df["adClose"] / df["close"].replace(0.0, np.nan)).ffill().fillna(1.0)
    adj_ratio_shift = adj_ratio.pct_change().fillna(0.0).abs()
    df["is_ex_div_or_split"] = ((raw_ret <= -0.072) & (df["ad_ret"] >= -0.03)) | (adj_ratio_shift >= 0.045)
    return df


def clean_market_data(
    bundle: MarketDataBundle,
    config: ScannerConfig = DEFAULT_CONFIG,
) -> CleanedMarketData:
    """Clean, validate, and align all HOSE stocks, indices, flows, and events."""
    latest_date = str(bundle.audit_info["latest_trading_date"])
    ref_dt = dt.date.fromisoformat(latest_date)

    # 1. Clean index series
    idx_df = bundle.indices_df.copy()
    for col in [
        "open", "high", "low", "close", "pctChange",
        "nmVolume", "nmValue", "ptVolume", "ptValue",
        "advances", "declines", "noChange", "noTrade", "ceilingStocks", "floorStocks",
    ]:
        if col in idx_df.columns:
            idx_df[col] = pd.to_numeric(idx_df[col], errors="coerce").fillna(0.0)

    vnindex_df = (
        idx_df[idx_df["code"] == "VNINDEX"]
        .drop_duplicates(subset=["date"], keep="last")
        .sort_values("date")
        .reset_index(drop=True)
    )
    vn30_df = (
        idx_df[idx_df["code"] == "VN30"]
        .drop_duplicates(subset=["date"], keep="last")
        .sort_values("date")
        .reset_index(drop=True)
    )

    # 2. Index SSI snapshot & upcoming corporate events by ticker
    ssi_map: Dict[str, Dict[str, Any]] = {}
    if not bundle.ssi_snapshot_df.empty and "code" in bundle.ssi_snapshot_df.columns:
        for row in bundle.ssi_snapshot_df.to_dict("records"):
            ssi_map[str(row["code"])] = row

    events_map: Dict[str, List[str]] = {}
    price_adj_events_map: Dict[str, List[str]] = {}
    seen_price_ev_keys: set[tuple[str, str, str]] = set()
    historical_event_dates: Dict[str, set[str]] = {}
    if not bundle.events_df.empty and "code" in bundle.events_df.columns:
        for row in bundle.events_df.to_dict("records"):
            eff = str(row.get("effectiveDate") or "")
            if not eff:
                continue
            try:
                eff_dt = dt.date.fromisoformat(eff[:10])
            except ValueError:
                continue
            code = str(row["code"]).upper()
            eff_iso = eff[:10]
            is_px_ev = _is_price_adjusting_event(row)
            if is_px_ev:
                historical_event_dates.setdefault(code, set()).add(eff_iso)
            delta_days = (eff_dt - ref_dt).days
            if -2 <= delta_days <= config.upcoming_event_lookahead_days:
                etype = str(row.get("typeDesc") or row.get("type") or "Sự kiện")
                etype_code = str(row.get("type") or "").upper().strip()
                note = str(row.get("note") or "").strip()
                label = f"{eff_iso}: {etype}" + (f" ({note[:60]})" if note else "")
                if label not in events_map.setdefault(code, []):
                    events_map[code].append(label)
                ev_key = (code, eff_iso, etype_code or etype)
                if is_px_ev and ev_key not in seen_price_ev_keys:
                    seen_price_ev_keys.add(ev_key)
                    price_adj_events_map.setdefault(code, []).append(label)

    # 3. Prepare metadata lookup for listed & delisted HOSE common stocks
    listed_set = set(bundle.stocks_meta["code"].astype(str).str.upper())
    meta_rows: Dict[str, StockMetadata] = {}
    for df_meta, is_listed in [(bundle.stocks_meta, True), (bundle.delisted_meta, False)]:
        if df_meta.empty:
            continue
        for row in df_meta.to_dict("records"):
            code = str(row["code"]).upper()
            if code in meta_rows and meta_rows[code].is_listed:
                continue
            ssi_row = ssi_map.get(code, {})
            meta_rows[code] = StockMetadata(
                code=code,
                company_name=str(row.get("companyName") or row.get("shortName") or code),
                sector=str(row.get("sector") or "Khác"),
                sector_en=str(row.get("sectorEn") or "Other"),
                sector_l3=str(row.get("sectorL3") or ""),
                listed_date=str(row.get("listedDate") or ""),
                is_listed=is_listed,
                admin_status=str(ssi_row.get("adminStatus") or "NRM"),
                perma_halt=bool(ssi_row.get("permaHalt") or False),
                trading_status=str(ssi_row.get("tradingStatus") or ""),
                ssi_bu_vol=float(ssi_row.get("stockBUVol")) if pd.notna(ssi_row.get("stockBUVol")) else np.nan,
                ssi_sd_vol=float(ssi_row.get("stockSDVol")) if pd.notna(ssi_row.get("stockSDVol")) else np.nan,
                ssi_nm_vol=float(ssi_row.get("nmTotalTradedQty")) if pd.notna(ssi_row.get("nmTotalTradedQty")) else np.nan,
                upcoming_events=events_map.get(code, []),
                price_adjust_events=sorted(price_adj_events_map.get(code, [])),
            )

    # 4. Prepare foreign & proprietary maps indexed by code
    foreign_groups: Dict[str, pd.DataFrame] = {}
    if not bundle.foreigns_df.empty:
        fdf = bundle.foreigns_df.copy()
        fdf["code"] = fdf["code"].astype(str).str.upper().str.strip()
        fdf = fdf.rename(
            columns={
                "tradingDate": "date",
                "buyVal": "foreign_buy_val",
                "sellVal": "foreign_sell_val",
                "netVal": "foreign_net_val",
                "buyVol": "foreign_buy_vol",
                "sellVol": "foreign_sell_vol",
                "netVol": "foreign_net_vol",
                "currentRoom": "foreign_current_room",
                "totalRoom": "foreign_total_room",
            }
        )
        keep_f = [
            "date", "foreign_buy_val", "foreign_sell_val", "foreign_net_val",
            "foreign_buy_vol", "foreign_sell_vol", "foreign_net_vol",
            "foreign_current_room", "foreign_total_room",
        ]
        for c in keep_f:
            if c != "date":
                fdf[c] = pd.to_numeric(fdf[c], errors="coerce").fillna(0.0) if c in fdf.columns else 0.0
        for code, grp in fdf.groupby("code"):
            foreign_groups[str(code)] = grp[keep_f].drop_duplicates(subset=["date"], keep="last")

    prop_groups: Dict[str, pd.DataFrame] = {}
    if not bundle.proprietary_df.empty:
        pdf = bundle.proprietary_df.copy()
        pdf["code"] = pdf["code"].astype(str).str.upper().str.strip()
        pdf = pdf.rename(
            columns={
                "buyingVal": "prop_buy_val",
                "sellingVal": "prop_sell_val",
                "netVal": "prop_net_val",
                "buyingVol": "prop_buy_vol",
                "sellingVol": "prop_sell_vol",
                "netVol": "prop_net_vol",
            }
        )
        keep_p = ["date", "prop_buy_val", "prop_sell_val", "prop_net_val", "prop_buy_vol", "prop_sell_vol", "prop_net_vol"]
        for c in keep_p:
            if c != "date":
                pdf[c] = pd.to_numeric(pdf[c], errors="coerce").fillna(0.0) if c in pdf.columns else 0.0
        for code, grp in pdf.groupby("code"):
            prop_groups[str(code)] = grp[keep_p].drop_duplicates(subset=["date"], keep="last")

    # 5. Clean price frames per stock
    prices_df = bundle.prices_df.copy()
    prices_df["code"] = prices_df["code"].astype(str).str.upper().str.strip()

    stock_frames: Dict[str, pd.DataFrame] = {}
    excluded_insufficient: Dict[str, int] = {}
    total_codes_in_prices = 0

    for code, grp in prices_df.groupby("code"):
        code_str = str(code)
        total_codes_in_prices += 1
        cleaned = _clean_ohlcv_df(grp)
        n_rows = len(cleaned)
        if code_str in meta_rows:
            meta_rows[code_str].total_sessions = n_rows

        if n_rows < config.min_required_sessions:
            if code_str in listed_set:
                excluded_insufficient[code_str] = n_rows
            continue

        # Left-join foreign and proprietary flows
        if code_str in foreign_groups:
            cleaned = cleaned.merge(foreign_groups[code_str], on="date", how="left")
        else:
            for col in ["foreign_buy_val", "foreign_sell_val", "foreign_net_val",
                        "foreign_buy_vol", "foreign_sell_vol", "foreign_net_vol",
                        "foreign_current_room", "foreign_total_room"]:
                cleaned[col] = 0.0

        if code_str in prop_groups:
            cleaned = cleaned.merge(prop_groups[code_str], on="date", how="left")
        else:
            for col in ["prop_buy_val", "prop_sell_val", "prop_net_val",
                        "prop_buy_vol", "prop_sell_vol", "prop_net_vol"]:
                cleaned[col] = 0.0

        flow_cols = [c for c in cleaned.columns if c.startswith(("foreign_", "prop_"))]
        cleaned[flow_cols] = cleaned[flow_cols].fillna(0.0)
        ex_dates = historical_event_dates.get(code_str)
        if ex_dates:
            cleaned["is_ex_div_or_split"] = cleaned["is_ex_div_or_split"] | cleaned["date"].astype(str).str[:10].isin(ex_dates)
        stock_frames[code_str] = cleaned

        if code_str not in meta_rows:
            # Stock appeared in historical HOSE prices but not listed/delisted catalog
            meta_rows[code_str] = StockMetadata(
                code=code_str,
                company_name=code_str,
                sector="Khác",
                sector_en="Other",
                sector_l3="",
                listed_date="",
                is_listed=False,
                total_sessions=n_rows,
            )

    listed_with_enough = sum(1 for c in listed_set if c in stock_frames)
    cleaning_stats = {
        "latest_date": latest_date,
        "listed_catalog_count": len(listed_set),
        "listed_with_min_250_sessions": listed_with_enough,
        "listed_excluded_under_250_sessions": len(excluded_insufficient),
        "delisted_or_historical_extra_with_250_sessions": len(stock_frames) - listed_with_enough,
        "total_codes_seen_in_prices": total_codes_in_prices,
    }

    return CleanedMarketData(
        stock_frames=stock_frames,
        stock_meta=meta_rows,
        vnindex_df=vnindex_df,
        vn30_df=vn30_df,
        latest_date=latest_date,
        excluded_insufficient_history=excluded_insufficient,
        cleaning_stats=cleaning_stats,
    )
