"""Central configuration for the HOSE Wyckoff Accumulation & Pre-Breakout Scanner."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import List


@dataclass
class ScannerConfig:
    """Configuration parameters for data fetching, Wyckoff detection, scoring, and backtesting."""

    # Directories
    base_dir: Path = Path(__file__).resolve().parent
    cache_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent / "data" / "cache")
    output_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent / "outputs")
    history_dir: Path = field(default_factory=lambda: Path(__file__).resolve().parent / "outputs" / "history")

    # Data endpoints (VNDirect FinInfo v4 + SSI iBoard)
    vndirect_base_url: str = "https://api-finfo.vndirect.com.vn/v4"
    ssi_iboard_url: str = "https://iboard-query.ssi.com.vn/stock/exchange/hose"
    history_start_date: str = "2023-11-01"  # ~775 sessions up to 2026-12-11
    target_sessions: int = 750
    min_required_sessions: int = 250
    request_timeout_sec: int = 25
    max_retries: int = 3

    # Liquidity & hygiene filters
    min_adtv20_vnd: float = 2_000_000_000.0  # 2 billion VND/day average matched value
    min_avg_vol20: float = 50_000.0          # 50k shares/day
    max_zero_vol_days_20: int = 1
    max_zero_vol_days_60: int = 4
    upcoming_event_lookahead_days: int = 12

    # Base detection windows (sessions)
    candidate_base_windows: List[int] = field(default_factory=lambda: [40, 60, 90, 120])
    min_base_width_pct: float = 0.055        # 5.5% minimum range to avoid flat dead stocks
    max_base_width_pct: float = 0.38         # 38% maximum base width

    # HOSE market microstructure & backtesting realism
    hose_daily_limit: float = 0.07           # +/-7% HOSE daily band
    buy_fee_rate: float = 0.0015             # 0.15% brokerage fee
    sell_fee_rate: float = 0.0015            # 0.15% brokerage fee
    sell_tax_rate: float = 0.0010            # 0.10% securities transfer tax
    slippage_per_side: float = 0.0020        # 0.20% slippage per side
    t_plus_settlement_bars: int = 2          # Cannot sell until t + 3 (T+2.5 Vietnam rule)
    max_adtv_participation: float = 0.05     # Order cannot exceed 5% of daily value

    # Scoring weights (must sum to 100)
    weight_base_structure: float = 20.0
    weight_selling_weakness: float = 20.0
    weight_volume_supply_demand: float = 15.0
    weight_higher_low_proximity: float = 15.0
    weight_relative_strength: float = 10.0
    weight_sos_lps_breakout: float = 10.0
    weight_liquidity_rr: float = 10.0

    # Output limits
    top_n_output: int = 15
    top_n_deep_dive: int = 5
    min_qualifying_score: float = 65.0


DEFAULT_CONFIG = ScannerConfig()
