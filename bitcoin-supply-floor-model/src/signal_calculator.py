"""
signal_calculator.py
--------------------
Computes the Supply Pressure Index (SPI) and its components.

Validated signals (730-day OOS Spearman IC):
    price_cost_ratio  IC = -0.946  (hashrate-implied mining cost)
    pu_ratio          IC = -0.864  (Price-to-Utility, Liu & Zhang 2023)
    SPI composite     IC = -0.898

All percentile ranks use an expanding window — strictly no look-ahead bias.
"""

import numpy as np
import pandas as pd
from scipy.stats import spearmanr


# ---------------------------------------------------------------------------
# Core: expanding percentile (no look-ahead)
# ---------------------------------------------------------------------------

def expanding_percentile(series: pd.Series) -> pd.Series:
    """
    Rank each observation only against its own prior history.
    Returns a Series of percentile values (0–100).

    Uses average-rank convention for ties:
        percentile = (below + 0.5 × equal) / n × 100
    This avoids returning 0th percentile for repeated values
    (which would otherwise trigger false buy signals during flat periods).
    """
    arr = series.values.astype(float)
    out = np.full(len(arr), 50.0)
    for i in range(1, len(arr)):
        if np.isnan(arr[i]):
            out[i] = 50.0
            continue
        past = arr[:i]
        past = past[~np.isnan(past)]
        if len(past) > 0:
            n     = len(past)
            below = np.sum(past < arr[i])
            equal = np.sum(past == arr[i])
            out[i] = (below + 0.5 * equal) / n * 100.0
    return pd.Series(out, index=series.index)


# ---------------------------------------------------------------------------
# Price / Cost Ratio  (hashrate-based mining cost)
# ---------------------------------------------------------------------------

def compute_price_cost(df: pd.DataFrame) -> pd.DataFrame:
    """
    Estimate mining production cost from cumulative hashrate changes.

    Cost integrates forward from the first observed price, scaling
    proportionally to hashrate^0.7 (efficiency factor).  No fixed
    future anchor — avoids look-ahead bias.

    Adds columns: mining_cost, price_cost_ratio
    """
    log_hash_chg = np.log(df["hashrate"] / df["hashrate"].shift(1)).fillna(0)
    log_hash_chg = log_hash_chg.clip(-0.3, 0.3)
    log_cost     = np.log(df["price"].iloc[0]) + (log_hash_chg * 0.7).cumsum()

    df = df.copy()
    df["mining_cost"]      = np.exp(log_cost)
    df["price_cost_ratio"] = df["price"] / df["mining_cost"]
    return df


# ---------------------------------------------------------------------------
# PU Ratio  (Liu & Zhang 2023)
# ---------------------------------------------------------------------------

def _halving_inflation(index: pd.DatetimeIndex) -> np.ndarray:
    """Annual inflation rate based on Bitcoin halving schedule."""
    halvings = [
        (pd.Timestamp("2012-11-28"), 50,     10_500_000),
        (pd.Timestamp("2016-07-09"), 25,     15_000_000),
        (pd.Timestamp("2020-05-11"), 12.5,   16_500_000),
        (pd.Timestamp("2024-04-20"), 6.25,   18_500_000),
        (pd.Timestamp("9999-12-31"), 3.125,  19_500_000),
    ]
    rates = np.empty(len(index))
    for i, date in enumerate(index):
        for cutoff, reward, supply in halvings:
            if date < cutoff:
                rates[i] = (365.25 * 144 * reward) / supply
                break
    return rates


def compute_pu_ratio(df: pd.DataFrame) -> pd.DataFrame:
    """
    Price-to-Utility ratio following Liu & Zhang (2023).

    Utility = staking_ratio × (1/velocity) / dilution_rate (normalised)
    PU      = price / utility

    Requires columns: price, realized_cap, total_realized_price,
                      LTH_supply>1y, (optional) STH_supply<1y
    Adds columns: pu_ratio
    """
    df = df.copy()

    # Total supply approximation
    total_supply = df["realized_cap"] / df["total_realized_price"]
    total_supply = total_supply.replace(0, np.nan)

    staking_ratio = (df["LTH_supply>1y"] / total_supply).clip(0.01, 0.99)

    # Velocity proxy: 30-day rate of change in staking ratio
    velocity_proxy = staking_ratio.pct_change(30).abs().clip(0, 1).fillna(0)

    # Dilution rate (annual)
    dilution_rate = _halving_inflation(df.index)

    # Normalise each component relative to its expanding mean (no look-ahead bias).
    # Full-period .mean() leaks future halvings/staking into past utility values.
    # Even though the halving schedule is deterministic, dil_inv.mean() changes
    # dramatically when later halvings (2020, 2024) are included in the sample.
    stk_norm = staking_ratio / staking_ratio.expanding().mean()
    vel_inv   = 1 / (velocity_proxy + 0.01)
    vel_norm  = vel_inv / vel_inv.expanding().mean()
    dil_inv   = 1 / (dilution_rate + 0.001)
    dil_norm  = dil_inv / pd.Series(dil_inv, index=df.index).expanding().mean()

    utility = 0.4 * stk_norm + 0.3 * vel_norm + 0.3 * dil_norm
    utility = utility.replace(0, np.nan)

    df["pu_ratio"] = (df["price"] / utility).replace([np.inf, -np.inf], np.nan)
    return df


# ---------------------------------------------------------------------------
# Supply Pressure Index (SPI)
# ---------------------------------------------------------------------------

def compute_spi(df: pd.DataFrame,
                pu_ratio_col: str = "pu_ratio",
                price_cost_col: str = "price_cost_ratio") -> pd.DataFrame:
    """
    Build the Supply Pressure Index from expanding percentile ranks.

    SPI = pu_ratio_pct × 0.50 + price_cost_pct × 0.50

    Low SPI → price near/below production cost → supply floor → buy signal.

    Adds columns: pu_ratio_pct, price_cost_pct, SPI
    """
    df = df.copy()
    df["pu_ratio_pct"]   = expanding_percentile(df[pu_ratio_col])
    df["price_cost_pct"] = expanding_percentile(df[price_cost_col])
    df["SPI"] = df["pu_ratio_pct"] * 0.50 + df["price_cost_pct"] * 0.50
    return df


# ---------------------------------------------------------------------------
# IC validation helper
# ---------------------------------------------------------------------------

def validate_ic(df: pd.DataFrame,
                signal_col: str,
                forward_days: int = 730,
                mask=None) -> dict:
    """
    Compute Spearman IC of signal_col against forward returns.

    Returns dict with keys: ic, p_value, n_obs
    """
    daily_ret = df["price"].pct_change()
    fwd_ret   = daily_ret.shift(-forward_days).rolling(forward_days).sum()

    sub = df if mask is None else df[mask]
    fwd = fwd_ret if mask is None else fwd_ret[mask]

    valid = sub[signal_col].notna() & fwd.notna()
    if valid.sum() < 50:
        return dict(ic=np.nan, p_value=np.nan, n_obs=0)

    ic, pval = spearmanr(sub.loc[valid, signal_col], fwd[valid])
    return dict(ic=round(ic, 3), p_value=round(pval, 4), n_obs=int(valid.sum()))


# ---------------------------------------------------------------------------
# Convenience: run full signal pipeline on a DataFrame
# ---------------------------------------------------------------------------

def build_signals(df: pd.DataFrame,
                  pu_precomputed=None) -> pd.DataFrame:
    """
    Full pipeline: price_cost → pu_ratio → SPI percentile ranks.

    Parameters
    ----------
    df             : DataFrame with required on-chain columns
    pu_precomputed : Optional pre-computed pu_ratio Series (index = date).
                     Use this if you already have pu_ratio_model_results.csv
                     to avoid recomputing the heavy utility calculation.

    Returns
    -------
    DataFrame with added columns: mining_cost, price_cost_ratio,
    pu_ratio, pu_ratio_pct, price_cost_pct, SPI
    """
    df = compute_price_cost(df)

    if pu_precomputed is not None:
        df = df.copy()
        df["pu_ratio"] = pu_precomputed.reindex(df.index)
    else:
        df = compute_pu_ratio(df)

    df = compute_spi(df)
    return df
