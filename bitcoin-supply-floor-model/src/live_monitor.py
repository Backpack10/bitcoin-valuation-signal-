"""
live_monitor.py
---------------
Current-state dashboard for the Bitcoin Supply Floor model.

Usage:
    python src/live_monitor.py                    # use local CSV
    python src/live_monitor.py --update           # fetch latest data first

Programmatic:
    from src.live_monitor import get_recommendation
    rec = get_recommendation()
    print(rec["position"], rec["spi_pct"])
"""

import argparse
import os
import sys
from pathlib import Path
from datetime import date

import numpy as np
import pandas as pd

# Allow running as script from project root
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.signal_calculator import build_signals
from src.backtest import supply_position

DATA_DIR    = ROOT / "data"
MAIN_CSV    = DATA_DIR / "bitcoin_with_demand_signals.csv"
PU_CSV      = DATA_DIR / "pu_ratio_model_results.csv"


# ---------------------------------------------------------------------------
# Load and compute signals
# ---------------------------------------------------------------------------

def _load_signals() -> pd.DataFrame:
    """Load data, merge PU ratio, build SPI."""
    df = pd.read_csv(MAIN_CSV, parse_dates=["date"]).set_index("date").sort_index()

    pu_precomputed = None
    if PU_CSV.exists():
        pu_df = pd.read_csv(PU_CSV, parse_dates=["date"]).set_index("date")["pu_ratio"]
        pu_precomputed = pu_df

    df = build_signals(df, pu_precomputed=pu_precomputed)
    return df


# ---------------------------------------------------------------------------
# Next quarter-end date
# ---------------------------------------------------------------------------

def _next_quarter_end(from_date: pd.Timestamp) -> pd.Timestamp:
    quarter_ends = pd.date_range(from_date, periods=2, freq="QE")
    for qe in quarter_ends:
        if qe > from_date:
            return qe
    return quarter_ends[-1]


# ---------------------------------------------------------------------------
# Distance to next trigger
# ---------------------------------------------------------------------------

def _pct_drop_to_trigger(current_price: float,
                          current_spi:   float,
                          df: pd.DataFrame) -> dict:
    """
    Estimate how far price would need to fall to cross each SPI threshold.
    Uses a rough linear approximation: SPI ~ f(price/mining_cost).
    """
    mining_cost = df["mining_cost"].iloc[-1]
    price_cost  = df["price_cost_ratio"].iloc[-1]

    # Rough target price/cost ratios that historically correspond to SPI thresholds
    # These are estimates based on the historical distribution
    targets = {}
    for threshold, label in [(40, "110% trigger"), (20, "120% trigger"), (10, "140% trigger")]:
        # SPI ≈ threshold means price_cost_pct ≈ threshold (simplified)
        # We find the price_cost_ratio at the threshold percentile
        pc_hist = df["price_cost_ratio"].dropna()
        target_ratio = np.percentile(pc_hist, threshold)
        target_price = target_ratio * mining_cost
        pct_chg = (target_price / current_price - 1) * 100
        targets[label] = dict(
            target_price=target_price,
            pct_change=pct_chg,
            current_spi=current_spi,
            threshold_pct=threshold,
        )
    return targets


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_recommendation() -> dict:
    """
    Return the current model recommendation as a dictionary.

    Keys
    ----
    date, price, pu_ratio, pu_ratio_pct, price_cost_ratio,
    price_cost_pct, spi_pct, position, position_pct,
    next_rebalance, days_to_rebalance, triggers
    """
    df  = _load_signals()
    cur = df.iloc[-1]

    today      = df.index[-1]
    next_qe    = _next_quarter_end(today)
    days_to    = (next_qe - today).days
    position   = supply_position(cur["SPI"])
    triggers   = _pct_drop_to_trigger(cur["price"], cur["SPI"], df)

    return dict(
        date             =str(today.date()),
        price            =round(float(cur["price"]), 0),
        pu_ratio         =round(float(cur["pu_ratio"]), 0),
        pu_ratio_pct     =round(float(cur["pu_ratio_pct"]), 1),
        price_cost_ratio =round(float(cur["price_cost_ratio"]), 2),
        price_cost_pct   =round(float(cur["price_cost_pct"]), 1),
        spi_pct          =round(float(cur["SPI"]), 1),
        position         =round(position * 100, 0),
        position_pct     =f"{position*100:.0f}%",
        next_rebalance   =str(next_qe.date()),
        days_to_rebalance=days_to,
        triggers         =triggers,
        df               =df,
    )


# ---------------------------------------------------------------------------
# Dashboard display
# ---------------------------------------------------------------------------

def print_dashboard(rec: dict) -> None:
    df  = rec["df"]
    cur = df.iloc[-1]

    # Position history — last 8 rebalances
    reb = df[df.index.isin(
        pd.Series(df.index, index=df.index).resample("QE").last().dropna().values
    )].tail(8)

    zone = (
        "SUPPLY FLOOR — EXTREME (<10th)"  if rec["spi_pct"] < 10 else
        "SUPPLY FLOOR — STRONG  (<20th)"  if rec["spi_pct"] < 20 else
        "MILD SUPPLY FLOOR      (<40th)"  if rec["spi_pct"] < 40 else
        "NEUTRAL  (no overweight signal)"
    )

    print("=" * 65)
    print("  BITCOIN SUPPLY FLOOR MODEL — LIVE DASHBOARD")
    print("=" * 65)
    print(f"""
  Date:         {rec['date']}
  BTC Price:    ${rec['price']:>10,.0f}

  ┌─────────────────────────────────────────────────┐
  │  SUPPLY PRESSURE INDEX (SPI)                    │
  │  Low = sellers exhausted = BUY/OVERWEIGHT       │
  ├─────────────────────────────────────────────────┤
  │  PU Ratio        {rec['pu_ratio']:>12,.0f}   {rec['pu_ratio_pct']:>5.1f}th pct  │
  │  Price/Cost      {rec['price_cost_ratio']:>12.2f}   {rec['price_cost_pct']:>5.1f}th pct  │
  │  SPI composite   {'':>12}   {rec['spi_pct']:>5.1f}th pct  │
  │  Zone:  {zone:<38} │
  └─────────────────────────────────────────────────┘

  RECOMMENDED POSITION:  {rec['position_pct']}
  Next rebalance:        {rec['next_rebalance']}  ({rec['days_to_rebalance']} days away)""")

    print("\n  DISTANCE TO NEXT TRIGGERS:")
    print("  " + "-"*48)
    for label, t in sorted(rec["triggers"].items(),
                            key=lambda x: x[1]["threshold_pct"], reverse=True):
        direction = "drop" if t["pct_change"] < 0 else "rise"
        print(f"  {label:<18}  ${t['target_price']:>10,.0f}  "
              f"({t['pct_change']:>+.1f}%  {direction})")

    print("\n  RECENT REBALANCE HISTORY (last 8 quarters):")
    print(f"  {'Date':<14} {'SPI':>6}  {'Position':>10}")
    print("  " + "-"*34)
    for dt, rrow in reb.iterrows():
        ps = supply_position(rrow["SPI"])
        flag = "  ← overweight" if ps > 1.0 else ""
        print(f"  {str(dt.date()):<14} {rrow['SPI']:>6.1f}  {ps*100:>8.0f}%{flag}")

    print("\n  POSITION RULES:")
    print("  SPI < 10th pct → 140%  (extreme supply floor)")
    print("  SPI < 20th pct → 120%  (supply floor)")
    print("  SPI < 40th pct → 110%  (mild supply floor)")
    print("  else           → 100%  (stay fully invested, never reduce)")
    print()
    print("=" * 65)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Bitcoin Supply Floor Model — Live Monitor")
    parser.add_argument("--update", action="store_true",
                        help="Fetch latest data before computing signals")
    args = parser.parse_args()

    if args.update:
        from src.data_fetcher import update_local_csv
        print("Updating data...")
        update_local_csv(str(MAIN_CSV))
        print()

    rec = get_recommendation()
    print_dashboard(rec)
    return rec


if __name__ == "__main__":
    main()
