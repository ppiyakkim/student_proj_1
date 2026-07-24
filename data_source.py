"""Data fetch layer. Swappable: MockDataSource (CSV) today, BloombergDataSource later.

Both implementations must return a single long-format DataFrame with one row
per (ticker, year) and the columns listed in `REQUIRED_COLUMNS`.
"""

from __future__ import annotations

import abc
from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = [
    "ticker", "name", "sector", "currency", "year",
    "ebit", "tax_rate_reported", "rd_expense",
    "capex", "depreciation", "delta_nwc", "acquisitions",
    "rou_assets", "lease_dep", "lease_interest", "lease_expense_reported",
    "total_debt", "ebitda", "interest_expense", "total_assets",
    "market_cap_eur", "adtv_eur", "listing_date",
    "shares_out", "price", "eps", "beta", "weekly_return_years", "regression_r2",
]


class DataSource(abc.ABC):
    @abc.abstractmethod
    def fetch_universe_financials(self) -> pd.DataFrame:
        """Return long-format financials for every candidate ticker/year."""
        raise NotImplementedError


class MockDataSource(DataSource):
    """Reads synthetic demo data from a bundled CSV. Not real market data."""

    def __init__(self, csv_path: str | Path = "data/mock_financials.csv"):
        self.csv_path = Path(csv_path)

    def fetch_universe_financials(self) -> pd.DataFrame:
        df = pd.read_csv(self.csv_path, parse_dates=["listing_date"])
        missing = set(REQUIRED_COLUMNS) - set(df.columns)
        if missing:
            raise ValueError(f"mock data missing required columns: {missing}")
        return df


class BloombergDataSource(DataSource):
    """Placeholder for a real BLPAPI/xbbg-backed implementation.

    Not implemented in this environment (no Bloomberg Terminal/BLPAPI session
    available here). Wire this up against `blpapi` or `xbbg` when running
    where a Terminal session is available; it must return the same long-format
    frame as MockDataSource so `pipeline.py` doesn't change.
    """

    def fetch_universe_financials(self) -> pd.DataFrame:
        raise NotImplementedError(
            "BloombergDataSource requires a live BLPAPI session; use "
            "MockDataSource for local/demo runs."
        )
