"""
data_fetcher.py
---------------
Fetches and updates on-chain Bitcoin data from bitcoinisdata.com.
Merges new blocks into the local CSV without duplicating existing rows.
"""

import os
import time
import requests
import pandas as pd
from typing import Optional
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("BITCOINDATA_API_KEY")
API_URL = "https://bitcoinisdata.com/api/get_data"
CHUNK_SIZE = 50_000   # blocks per request (~347 days)

COLUMNS = [
    "date", "price",
    "coins_in_profit_pct", "avg_profit_percentage",
    "STH_nupl<1y", "LTH_nupl>1y", "STH_mvrv<1y", "LTH_mvrv>1y",
    "percentage_hodl_waves_15d", "percentage_hodl_waves_1m", "percentage_hodl_waves_>4y",
    "qtd_new_addr_total", "balance_top_100_addresses",
    "total_mvrv", "total_realized_price",
    "LTH_supply>1y", "hashrate",
    "sopr_approx", "sopr_ma7",
    "realized_cap", "realized_cap_growth_30d",
    "lth_distribution", "profit_intensity",
]


def _fetch_chunk(start_block: int, end_block: int) -> Optional[pd.DataFrame]:
    """Fetch a single block range from the API."""
    params = {
        "api_key":    API_KEY,
        "start_block": start_block,
        "end_block":   end_block,
        "columns":     ",".join(COLUMNS),
    }
    try:
        resp = requests.get(API_URL, params=params, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        if not data:
            return None
        df = pd.DataFrame(data)
        df["date"] = pd.to_datetime(df["date"])
        return df
    except Exception as e:
        print(f"  ✗ Chunk {start_block}-{end_block} failed: {e}")
        return None


def fetch_range(start_block: int, end_block: int, delay: float = 1.0) -> pd.DataFrame:
    """
    Fetch all blocks between start_block and end_block in chunks.
    Returns a combined DataFrame sorted by date.
    """
    frames = []
    current = start_block
    while current < end_block:
        chunk_end = min(current + CHUNK_SIZE, end_block)
        print(f"  Fetching blocks {current:,} → {chunk_end:,}...")
        chunk = _fetch_chunk(current, chunk_end)
        if chunk is not None and len(chunk) > 0:
            frames.append(chunk)
        current = chunk_end
        if current < end_block:
            time.sleep(delay)

    if not frames:
        return pd.DataFrame()
    return (
        pd.concat(frames, ignore_index=True)
        .drop_duplicates(subset=["date"])
        .sort_values("date")
        .reset_index(drop=True)
    )


def update_local_csv(csv_path: str, end_block: int = 900_000) -> pd.DataFrame:
    """
    Extend an existing CSV with any new blocks not yet in it.
    Detects the last block covered and fetches only what's missing.

    Parameters
    ----------
    csv_path   : path to the existing data CSV
    end_block  : latest block to fetch (default 900,000 covers ~early 2026)

    Returns
    -------
    Updated DataFrame (also written back to csv_path).
    """
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"{csv_path} not found. Run a full download first.")

    existing = pd.read_csv(csv_path, parse_dates=["date"])
    existing = existing.set_index("date").sort_index()

    # Approximate the last block covered from the last date
    # Bitcoin mines ~144 blocks/day; genesis block at 2009-01-03
    genesis = pd.Timestamp("2009-01-03")
    last_date = existing.index[-1]
    approx_last_block = int((last_date - genesis).days * 144)
    start_block = approx_last_block + 1

    if start_block >= end_block:
        print(f"  ✓ Data already up to date ({last_date.date()})")
        return existing.reset_index()

    print(f"  Updating from ~block {start_block:,} (last date: {last_date.date()})...")
    new_data = fetch_range(start_block, end_block)

    if new_data.empty:
        print("  No new data returned.")
        return existing.reset_index()

    new_data = new_data.set_index("date")
    combined = (
        pd.concat([existing, new_data])
        .loc[~pd.concat([existing, new_data]).index.duplicated(keep="last")]
        .sort_index()
    )
    combined.reset_index().to_csv(csv_path, index=False)
    print(f"  ✓ Updated: {last_date.date()} → {combined.index[-1].date()} "
          f"({len(combined) - len(existing)} new rows)")
    return combined.reset_index()


def load_data(csv_path: str) -> pd.DataFrame:
    """Load and lightly validate the local CSV."""
    df = pd.read_csv(csv_path, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    required = {"price", "hashrate", "total_realized_price", "LTH_supply>1y"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV missing required columns: {missing}")
    return df
