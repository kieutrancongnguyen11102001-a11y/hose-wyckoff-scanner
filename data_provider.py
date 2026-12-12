"""Data provider module for fetching verifiable HOSE market data from VNDirect FinInfo v4 and SSI iBoard."""

from __future__ import annotations

import calendar
import datetime as dt
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests

from config import DEFAULT_CONFIG, ScannerConfig

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


@dataclass
class MarketDataBundle:
    """Container holding all raw downloaded HOSE market datasets and audit metadata."""

    stocks_meta: pd.DataFrame
    delisted_meta: pd.DataFrame
    prices_df: pd.DataFrame
    indices_df: pd.DataFrame
    foreigns_df: pd.DataFrame
    proprietary_df: pd.DataFrame
    events_df: pd.DataFrame
    ssi_snapshot_df: pd.DataFrame
    audit_info: Dict[str, Any] = field(default_factory=dict)


class HOSEDataProvider:
    """Fetches and incrementally caches HOSE daily prices, indices, sectors, flows, and events."""

    def __init__(self, config: ScannerConfig = DEFAULT_CONFIG):
        self.config = config
        self.config.cache_dir.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)

    def _get_json(self, url: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Execute HTTP GET with exponential backoff retries."""
        last_exc: Optional[Exception] = None
        for attempt in range(self.config.max_retries):
            try:
                resp = self.session.get(
                    url,
                    params=params,
                    timeout=self.config.request_timeout_sec,
                )
                resp.raise_for_status()
                return resp.json()
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                time.sleep(0.8 * (2**attempt))
        raise RuntimeError(f"Failed to fetch {url} after {self.config.max_retries} attempts: {last_exc}")

    def _fetch_paginated_finfo(
        self,
        endpoint: str,
        query: str,
        size: int = 5000,
        sort: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch all pages from a VNDirect FinInfo v4 endpoint."""
        url = f"{self.config.vndirect_base_url}/{endpoint}"
        rows: List[Dict[str, Any]] = []
        page = 1
        while True:
            params: Dict[str, Any] = {"q": query, "size": size, "page": page}
            if sort:
                params["sort"] = sort
            payload = self._get_json(url, params=params)
            batch = payload.get("data") or []
            rows.extend(batch)
            total_pages = int(payload.get("totalPages") or 1)
            if page >= total_pages or not batch:
                break
            page += 1
        return rows

    @staticmethod
    def _month_ranges(start_date_str: str, end_date_str: str) -> List[Tuple[str, str]]:
        """Generate inclusive [YYYY-MM-DD, YYYY-MM-DD] calendar month intervals."""
        start = dt.date.fromisoformat(start_date_str)
        end = dt.date.fromisoformat(end_date_str)
        ranges: List[Tuple[str, str]] = []
        cur_year, cur_month = start.year, start.month
        while (cur_year, cur_month) <= (end.year, end.month):
            last_day = calendar.monthrange(cur_year, cur_month)[1]
            m_start = dt.date(cur_year, cur_month, 1)
            m_end = dt.date(cur_year, cur_month, last_day)
            if m_start < start:
                m_start = start
            if m_end > end:
                m_end = end
            ranges.append((m_start.isoformat(), m_end.isoformat()))
            if cur_month == 12:
                cur_year += 1
                cur_month = 1
            else:
                cur_month += 1
        return ranges

    def fetch_latest_market_date(self) -> str:
        """Query VNINDEX latest trading date from VNDirect."""
        rows = self._fetch_paginated_finfo(
            "vnmarket_prices",
            query="code:VNINDEX",
            size=5,
            sort="date:desc",
        )
        if not rows:
            raise RuntimeError("Cannot determine latest HOSE trading date from VNDirect vnmarket_prices.")
        return str(rows[0]["date"])

    def fetch_stocks_and_sectors(self) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """Fetch listed and delisted HOSE common stocks enriched with ICB sectors."""
        listed = self._fetch_paginated_finfo(
            "stocks",
            query="floor:HOSE~type:STOCK~status:LISTED",
            size=1000,
        )
        delisted = self._fetch_paginated_finfo(
            "stocks",
            query="floor:HOSE~type:STOCK~status:DELISTED",
            size=1000,
        )
        ind2 = self._fetch_paginated_finfo("industry_classification", query="industryLevel:2", size=200)
        ind3 = self._fetch_paginated_finfo("industry_classification", query="industryLevel:3", size=300)

        sector_l2: Dict[str, Tuple[str, str]] = {}
        for item in ind2:
            vn = item.get("vietnameseName") or ""
            en = item.get("englishName") or ""
            for code in (item.get("codeList") or "").split(","):
                c = code.strip().upper()
                if c:
                    sector_l2[c] = (vn, en)

        sector_l3: Dict[str, str] = {}
        for item in ind3:
            vn = item.get("vietnameseName") or ""
            for code in (item.get("codeList") or "").split(","):
                c = code.strip().upper()
                if c:
                    sector_l3[c] = vn

        def _to_df(items: List[Dict[str, Any]]) -> pd.DataFrame:
            if not items:
                return pd.DataFrame(columns=["code", "companyName", "shortName", "listedDate", "sector", "sectorEn", "sectorL3"])
            df = pd.DataFrame(items)
            df["code"] = df["code"].astype(str).str.upper().str.strip()
            df["sector"] = df["code"].map(lambda c: sector_l2.get(c, ("Khác", "Other"))[0])
            df["sectorEn"] = df["code"].map(lambda c: sector_l2.get(c, ("Khác", "Other"))[1])
            df["sectorL3"] = df["code"].map(lambda c: sector_l3.get(c, ""))
            return df

        return _to_df(listed), _to_df(delisted)

    def fetch_ssi_snapshot(self) -> pd.DataFrame:
        """Fetch latest HOSE trading board snapshot from SSI iBoard (adminStatus, BU/SD vol)."""
        try:
            payload = self._get_json(self.config.ssi_iboard_url)
            items = payload.get("data") or []
            if not items:
                return pd.DataFrame()
            df = pd.DataFrame(items)
            df = df[df["stockType"] == "s"].copy()
            keep_cols = [
                "stockSymbol",
                "adminStatus",
                "caStatus",
                "permaHalt",
                "tradingStatus",
                "tradingDate",
                "matchedPrice",
                "nmTotalTradedQty",
                "nmTotalTradedValue",
                "stockBUVol",
                "stockSDVol",
                "buyForeignQtty",
                "sellForeignQtty",
                "remainForeignQtty",
            ]
            available = [c for c in keep_cols if c in df.columns]
            df = df[available].rename(columns={"stockSymbol": "code"})
            df["code"] = df["code"].astype(str).str.upper().str.strip()
            return df
        except Exception as exc:  # noqa: BLE001
            # SSI snapshot is supplementary; allow continuing if unreachable
            return pd.DataFrame({"_ssi_error": [str(exc)]})

    def fetch_indices(self, start_date: str, end_date: str) -> pd.DataFrame:
        """Fetch VNINDEX and VN30 daily series with HOSE market breadth."""
        rows: List[Dict[str, Any]] = []
        for idx_code in ("VNINDEX", "VN30"):
            batch = self._fetch_paginated_finfo(
                "vnmarket_prices",
                query=f"code:{idx_code}~date:gte:{start_date}~date:lte:{end_date}",
                size=2000,
                sort="date:asc",
            )
            rows.extend(batch)
        if not rows:
            raise RuntimeError("No index data returned for VNINDEX / VN30.")
        df = pd.DataFrame(rows)
        df = df.drop_duplicates(subset=["code", "date"]).sort_values(["code", "date"]).reset_index(drop=True)
        return df

    def _fetch_monthly_dataset(
        self,
        endpoint: str,
        date_field: str,
        base_query: str,
        start_date: str,
        end_date: str,
        max_workers: int = 4,
    ) -> pd.DataFrame:
        """Fetch a multi-year HOSE dataset split into monthly chunks concurrently."""
        month_ranges = self._month_ranges(start_date, end_date)
        all_rows: List[Dict[str, Any]] = []

        def _worker(m_start: str, m_end: str) -> List[Dict[str, Any]]:
            # Create a thread-local session for thread safety
            sess = requests.Session()
            sess.headers.update(DEFAULT_HEADERS)
            url = f"{self.config.vndirect_base_url}/{endpoint}"
            q = f"{base_query}~{date_field}:gte:{m_start}~{date_field}:lte:{m_end}"
            rows: List[Dict[str, Any]] = []
            page = 1
            while True:
                last_exc: Optional[Exception] = None
                payload = None
                for attempt in range(self.config.max_retries):
                    try:
                        r = sess.get(
                            url,
                            params={"q": q, "size": 9000, "page": page},
                            timeout=self.config.request_timeout_sec,
                        )
                        r.raise_for_status()
                        payload = r.json()
                        break
                    except Exception as exc:  # noqa: BLE001
                        last_exc = exc
                        time.sleep(0.8 * (2**attempt))
                if payload is None:
                    raise RuntimeError(f"{endpoint} failed for {m_start}..{m_end}: {last_exc}")
                batch = payload.get("data") or []
                rows.extend(batch)
                total_pages = int(payload.get("totalPages") or 1)
                if page >= total_pages or not batch:
                    break
                page += 1
            return rows

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(_worker, ms, me): (ms, me) for ms, me in month_ranges}
            for fut in as_completed(futures):
                all_rows.extend(fut.result())

        if not all_rows:
            return pd.DataFrame()
        return pd.DataFrame(all_rows)

    def fetch_upcoming_events(self, reference_date: str) -> pd.DataFrame:
        """Fetch corporate events near or shortly after reference_date."""
        ref = dt.date.fromisoformat(reference_date)
        start_str = (ref - dt.timedelta(days=5)).isoformat()
        end_str = (ref + dt.timedelta(days=self.config.upcoming_event_lookahead_days + 10)).isoformat()
        rows = self._fetch_paginated_finfo(
            "events",
            query=f"effectiveDate:gte:{start_str}~effectiveDate:lte:{end_str}",
            size=1000,
            sort="effectiveDate:asc",
        )
        if not rows:
            return pd.DataFrame(columns=["code", "type", "typeDesc", "effectiveDate", "note"])
        df = pd.DataFrame(rows)
        if "locale" in df.columns:
            # Prefer Vietnamese descriptions when duplicates exist per event id
            df = df.sort_values("locale", ascending=False)
        df["code"] = df["code"].astype(str).str.upper().str.strip()
        return df

    def _load_or_update_cached_table(
        self,
        cache_path: Path,
        endpoint: str,
        date_field: str,
        base_query: str,
        dedup_cols: List[str],
        start_date: str,
        end_date: str,
        force_refresh: bool = False,
        tail_refresh: bool = False,
    ) -> Tuple[pd.DataFrame, str]:
        """Load parquet cache and fetch only missing date tail (or latest 10d when tail_refresh=True)."""
        if not force_refresh and cache_path.exists():
            cached = pd.read_parquet(cache_path)
            if not cached.empty and date_field in cached.columns:
                max_cached = str(cached[date_field].max())
                min_cached = str(cached[date_field].min())
                if not tail_refresh and max_cached >= end_date and min_cached <= start_date:
                    return cached, "cache_hit"
                if min_cached <= start_date:
                    anchor_date = dt.date.fromisoformat(end_date) if tail_refresh else dt.date.fromisoformat(max_cached)
                    overlap_start = (anchor_date - dt.timedelta(days=10 if tail_refresh else 5)).isoformat()
                    tail = self._fetch_monthly_dataset(endpoint, date_field, base_query, overlap_start, end_date)
                    if not tail.empty:
                        merged = pd.concat([cached, tail], ignore_index=True)
                        merged = merged.drop_duplicates(subset=dedup_cols, keep="last")
                        merged = merged.sort_values(dedup_cols).reset_index(drop=True)
                        merged.to_parquet(cache_path, index=False)
                        return merged, "cache_tail_refresh" if tail_refresh else "cache_incremental_update"
                    return cached, "cache_hit_no_new_rows"

        fresh = self._fetch_monthly_dataset(endpoint, date_field, base_query, start_date, end_date)
        if not fresh.empty:
            fresh = fresh.drop_duplicates(subset=dedup_cols, keep="last")
            fresh = fresh.sort_values(dedup_cols).reset_index(drop=True)
            fresh.to_parquet(cache_path, index=False)
        return fresh, "fresh_download"

    def load_all_data(self, force_refresh: bool = False, tail_refresh: bool = False) -> MarketDataBundle:
        """Fetch/update and return the full HOSE MarketDataBundle."""
        latest_date = self.fetch_latest_market_date()
        start_date = self.config.history_start_date

        stocks_meta, delisted_meta = self.fetch_stocks_and_sectors()
        ssi_df = self.fetch_ssi_snapshot()

        indices_cache = self.config.cache_dir / "indices.parquet"
        if not force_refresh and not tail_refresh and indices_cache.exists():
            idx_cached = pd.read_parquet(indices_cache)
            if not idx_cached.empty and str(idx_cached["date"].max()) >= latest_date:
                indices_df = idx_cached
            else:
                indices_df = self.fetch_indices(start_date, latest_date)
                indices_df.to_parquet(indices_cache, index=False)
        else:
            indices_df = self.fetch_indices(start_date, latest_date)
            indices_df.to_parquet(indices_cache, index=False)

        prices_df, prices_mode = self._load_or_update_cached_table(
            cache_path=self.config.cache_dir / "hose_stock_prices.parquet",
            endpoint="stock_prices",
            date_field="date",
            base_query="floor:HOSE~type:STOCK",
            dedup_cols=["code", "date"],
            start_date=start_date,
            end_date=latest_date,
            force_refresh=force_refresh,
            tail_refresh=tail_refresh,
        )

        foreigns_df, foreigns_mode = self._load_or_update_cached_table(
            cache_path=self.config.cache_dir / "hose_foreigns.parquet",
            endpoint="foreigns",
            date_field="tradingDate",
            base_query="floor:HOSE~type:STOCK",
            dedup_cols=["code", "tradingDate"],
            start_date=start_date,
            end_date=latest_date,
            force_refresh=force_refresh,
            tail_refresh=tail_refresh,
        )

        proprietary_df, prop_mode = self._load_or_update_cached_table(
            cache_path=self.config.cache_dir / "hose_proprietary.parquet",
            endpoint="proprietary_trading",
            date_field="date",
            base_query="floor:HOSE~type:STOCK",
            dedup_cols=["code", "date"],
            start_date=start_date,
            end_date=latest_date,
            force_refresh=force_refresh,
            tail_refresh=tail_refresh,
        )

        events_df = self.fetch_upcoming_events(latest_date)

        # Save metadata summary for reproducibility
        audit_info = {
            "latest_trading_date": latest_date,
            "history_start_date": start_date,
            "fetched_at_utc": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z",
            "primary_source": "VNDirect FinInfo API v4 (api-finfo.vndirect.com.vn/v4)",
            "secondary_source": "SSI iBoard API (iboard-query.ssi.com.vn/stock/exchange/hose)",
            "listed_hose_common_stocks": int(len(stocks_meta)),
            "delisted_hose_common_stocks_cataloged": int(len(delisted_meta)),
            "vnindex_sessions": int((indices_df["code"] == "VNINDEX").sum()),
            "prices_rows": int(len(prices_df)),
            "prices_load_mode": prices_mode,
            "foreigns_rows": int(len(foreigns_df)),
            "foreigns_load_mode": foreigns_mode,
            "proprietary_rows": int(len(proprietary_df)),
            "proprietary_load_mode": prop_mode,
            "ssi_snapshot_available": "_ssi_error" not in ssi_df.columns and not ssi_df.empty,
            "upcoming_events_rows": int(len(events_df)),
            "missing_or_unavailable_fields": [
                "Historical daily active buy/sell (giao dịch chủ động mua/bán) is NOT available across history from free public APIs; only latest-session snapshot (stockBUVol/stockSDVol from SSI iBoard) is available and used strictly as supplementary context.",
                "Bid/ask spread order-book history is unavailable historically; liquidity risk is approximated via matched value (nmValue), matched volume (nmVolume), and zero-volume trading days.",
                "VNDirect historical stock_prices does not preserve full delisted tick histories for every delisted issuer, so survivorship bias may modestly affect multi-year backtests (partially mitigated where delisted HOSE histories exist in stock_prices).",
            ],
        }
        (self.config.cache_dir / "last_audit.json").write_text(
            json.dumps(audit_info, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        return MarketDataBundle(
            stocks_meta=stocks_meta,
            delisted_meta=delisted_meta,
            prices_df=prices_df,
            indices_df=indices_df,
            foreigns_df=foreigns_df,
            proprietary_df=proprietary_df,
            events_df=events_df,
            ssi_snapshot_df=ssi_df,
            audit_info=audit_info,
        )
