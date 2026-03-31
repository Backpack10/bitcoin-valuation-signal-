"""
backtest.py
-----------
Quarterly-rebalancing backtest for the Supply Floor model.

Rules:
    SPI < 10th pct  →  140%
    SPI < 20th pct  →  120%
    SPI < 40th pct  →  110%
    else            →  100%  (never reduce)

Rebalancing: last trading day of each calendar quarter.
Transaction cost: 0.1% per unit of position change (spot BTC).
"""

import numpy as np
import pandas as pd


COST_PER_UNIT = 0.001    # 0.1% per unit of position change
BORROW_RATE   = 0.0      # annual borrow cost on leveraged (>100%) portion; 0 = base case


# ---------------------------------------------------------------------------
# Position sizing
# ---------------------------------------------------------------------------

def supply_position(spi: float) -> float:
    """Return target position multiplier for a given SPI percentile."""
    if spi < 10:
        return 1.40
    if spi < 20:
        return 1.20
    if spi < 40:
        return 1.10
    return 1.00


# ---------------------------------------------------------------------------
# Quarterly rebalancing
# ---------------------------------------------------------------------------

def apply_quarterly_rebalancing(df: pd.DataFrame,
                                 spi_col: str = "SPI") -> pd.DataFrame:
    """
    Set position only on quarter-end dates; forward-fill between rebalances.
    Shifts position by 1 day (execute at next-day open).

    Adds columns: is_rebalance, position_signal, position
    """
    df = df.copy()

    # Last available trading day in each calendar quarter
    quarter_ends = (
        pd.Series(df.index, index=df.index)
        .resample("QE")
        .last()
        .dropna()
        .values
    )
    df["is_rebalance"] = df.index.isin(quarter_ends)

    # Target position only on rebalance dates
    df["position_signal"] = np.where(
        df["is_rebalance"],
        df[spi_col].apply(supply_position),
        np.nan,
    )
    # ffill propagates each quarter-end signal forward until the next rebalance.
    # Do NOT bfill: before the first rebalance there is no valid signal yet.
    # The subsequent fillna(1.0) on position correctly starts at 100%.
    df["position_signal"] = df["position_signal"].ffill()

    # Execute next trading day; default to 1.0 before the first rebalance
    df["position"] = df["position_signal"].shift(1).fillna(1.0)

    # Sanity checks
    assert df["position"].min() >= 1.0,  "Position went below 1.0"
    assert df["position"].max() <= 1.40, "Position exceeded 1.40"

    return df


# ---------------------------------------------------------------------------
# Performance statistics
# ---------------------------------------------------------------------------

def period_stats(ret: pd.Series) -> dict:
    """
    Compute performance metrics from a daily return series.

    Returns
    -------
    dict with keys: total, ann, sharpe, max_dd, calmar
    """
    r      = ret.dropna()
    if len(r) == 0:
        return dict(total=0, ann=0, sharpe=0, max_dd=0, calmar=0)

    equity = (1 + r).cumprod()
    total  = (equity.iloc[-1] - 1) * 100
    sharpe = r.mean() / r.std() * np.sqrt(365) if r.std() > 0 else 0
    peak   = equity.expanding().max()
    max_dd = ((equity / peak) - 1).min() * 100
    ann    = ((1 + total / 100) ** (365.0 / len(r)) - 1) * 100
    calmar = total / abs(max_dd) if max_dd != 0 else 0

    return dict(
        total=round(total, 1),
        ann=round(ann, 1),
        sharpe=round(sharpe, 2),
        max_dd=round(max_dd, 1),
        calmar=round(calmar, 2),
    )


# ---------------------------------------------------------------------------
# Full backtest runner
# ---------------------------------------------------------------------------

def run_backtest(df: pd.DataFrame,
                 is_end:      str   = "2021-12-31",
                 oos_start:   str   = "2022-01-01",
                 borrow_rate: float = BORROW_RATE) -> dict:
    """
    Run the Supply Floor backtest and return a results dict.

    Parameters
    ----------
    df           : DataFrame with columns: price, SPI (and pre-built signals)
    is_end       : Last date of in-sample period
    oos_start    : First date of out-of-sample period
    borrow_rate  : Annual borrow cost on leveraged (>100%) portion.
                   Applied daily to (position - 1.0) when position > 1.0.
                   Default 0.0 (no borrow cost). Realistic range: 0.05–0.15.
                   Note: crypto perp funding rates varied from ~0% in bear
                   markets to 50%+ annualised during 2021 bull peak. A fixed
                   rate is an approximation; true costs are regime-dependent.

    Returns
    -------
    dict with keys: df (with added position/return columns),
                    bh_is, str_is, bh_oos, str_oos, bh_full, str_full,
                    n_rebalances, rebalance_dates, borrow_rate
    """
    df = apply_quarterly_rebalancing(df)

    df["daily_return"]    = df["price"].pct_change()
    df["position_change"] = df["position"].diff().abs().fillna(0)
    df["tx_cost"]         = df["position_change"] * COST_PER_UNIT
    # Borrow cost: applied only on the leveraged portion (position - 1.0), daily accrual
    leverage              = (df["position"] - 1.0).clip(lower=0)
    df["borrow_cost"]     = leverage * (borrow_rate / 365)
    df["strategy_return"] = df["daily_return"] * df["position"] - df["tx_cost"] - df["borrow_cost"]

    df["bh_equity"]  = (1 + df["daily_return"]).cumprod()
    df["str_equity"] = (1 + df["strategy_return"]).cumprod()

    is_mask  = df.index <= pd.Timestamp(is_end)
    oos_mask = df.index >= pd.Timestamp(oos_start)

    return dict(
        df=df,
        bh_is   =period_stats(df.loc[is_mask,  "daily_return"]),
        str_is  =period_stats(df.loc[is_mask,  "strategy_return"]),
        bh_oos  =period_stats(df.loc[oos_mask, "daily_return"]),
        str_oos =period_stats(df.loc[oos_mask, "strategy_return"]),
        bh_full =period_stats(df["daily_return"]),
        str_full=period_stats(df["strategy_return"]),
        n_rebalances  =int(df["is_rebalance"].sum()),
        rebalance_dates=df[df["is_rebalance"]].index.tolist(),
        borrow_rate=borrow_rate,
    )


def print_results(results,
                  is_end: str = "2021-12-31",
                  oos_start: str = "2022-01-01") -> None:
    """Pretty-print backtest results."""
    df = results["df"]

    def row(label, bh_v, str_v, fmt="{:.1f}"):
        beat = "✓" if str_v >= bh_v else " "
        diff = str_v - bh_v
        print(f"  {beat} {label:<26} {fmt.format(bh_v):>14}  "
              f"{fmt.format(str_v):>12}  ({diff:>+.1f})")

    hdr = f"    {'':26} {'Buy & Hold':>14}  {'Strategy':>12}  {'Diff':>7}"
    sep = "  " + "-"*68

    print(f"\n{hdr}\n{sep}")

    print(f"\n  IN-SAMPLE  ({df.index[0].date()} → {is_end})")
    row("Total Return (%)", results["bh_is"]["total"],  results["str_is"]["total"],  "{:,.1f}")
    row("Ann. Return (%)",  results["bh_is"]["ann"],    results["str_is"]["ann"])
    row("Sharpe Ratio",     results["bh_is"]["sharpe"], results["str_is"]["sharpe"], "{:.2f}")
    row("Max Drawdown (%)", results["bh_is"]["max_dd"], results["str_is"]["max_dd"])
    row("Calmar Ratio",     results["bh_is"]["calmar"], results["str_is"]["calmar"], "{:.2f}")

    print(f"\n  OUT-OF-SAMPLE ({oos_start} → {df.index[-1].date()})")
    row("Total Return (%)", results["bh_oos"]["total"],  results["str_oos"]["total"],  "{:,.1f}")
    row("Ann. Return (%)",  results["bh_oos"]["ann"],    results["str_oos"]["ann"])
    row("Sharpe Ratio",     results["bh_oos"]["sharpe"], results["str_oos"]["sharpe"], "{:.2f}")
    row("Max Drawdown (%)", results["bh_oos"]["max_dd"], results["str_oos"]["max_dd"])
    row("Calmar Ratio",     results["bh_oos"]["calmar"], results["str_oos"]["calmar"], "{:.2f}")

    print(f"\n  FULL PERIOD ({df.index[0].date()} → {df.index[-1].date()})")
    row("Total Return (%)", results["bh_full"]["total"],  results["str_full"]["total"],  "{:,.1f}")
    row("Ann. Return (%)",  results["bh_full"]["ann"],    results["str_full"]["ann"])
    row("Sharpe Ratio",     results["bh_full"]["sharpe"], results["str_full"]["sharpe"], "{:.2f}")
    row("Max Drawdown (%)", results["bh_full"]["max_dd"], results["str_full"]["max_dd"])
    row("Calmar Ratio",     results["bh_full"]["calmar"], results["str_full"]["calmar"], "{:.2f}")

    print(f"\n  Total rebalances: {results['n_rebalances']}")
    br = results.get('borrow_rate', 0)
    print(f"  Borrow rate assumed: {br*100:.1f}% p.a. (on leveraged portion only)")
