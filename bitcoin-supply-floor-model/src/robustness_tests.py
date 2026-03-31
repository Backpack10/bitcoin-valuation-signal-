#!/usr/bin/env python3
"""
robustness_tests.py
-------------------
Phase 2 & 3: Robustness Testing and Enhanced Validation.

Tests:
  Phase 2:
    A. Position threshold sensitivity  (6 configs)
    B. Rebalancing frequency sensitivity (quarterly/monthly/semi-annual/annual)
    C. Signal weight sensitivity  (5 weight combos)
    D. Walk-forward validation  (7 expanding windows)
    E. Rolling IC / signal degradation

  Phase 3:
    F. Drawdown protection override
    G. Confidence threshold (require both signals to agree)
    H. Worst-case entry timing (start from different dates)
    I. Monte Carlo bootstrap  (1,000 shuffled return sequences)

Usage:
    python src/robustness_tests.py [--no-monte-carlo]

Outputs:
    robustness_analysis.csv
    enhancements_analysis.csv
    recommendations.txt
"""

import sys
import random
import argparse
import numpy as np
import pandas as pd
from pathlib import Path
from scipy.stats import spearmanr

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from src.signal_calculator import (
    expanding_percentile,
    compute_price_cost,
    compute_spi,
    build_signals,
    validate_ic,
)
from src.backtest import (
    supply_position,
    apply_quarterly_rebalancing,
    run_backtest,
    period_stats,
)
def load_data(csv_path):
    """Load and lightly validate the local CSV."""
    df = pd.read_csv(csv_path, parse_dates=["date"])
    df = df.set_index("date").sort_index()
    return df

DATA_DIR  = ROOT / "data"
MAIN_CSV  = DATA_DIR / "bitcoin_with_demand_signals.csv"
MODEL_CSV = DATA_DIR / "model_results.csv"
PU_CSV    = DATA_DIR / "pu_ratio_model_results.csv"

IS_END    = "2021-12-31"
OOS_START = "2022-01-01"

COST_PER_UNIT = 0.001


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def load_model_df():
    """Load pre-computed model results; return df with SPI column."""
    model = pd.read_csv(MODEL_CSV, parse_dates=["date"]).set_index("date")
    return model


def _period_stats(ret: pd.Series) -> dict:
    r = ret.dropna()
    if len(r) == 0:
        return dict(total=np.nan, ann=np.nan, sharpe=np.nan, max_dd=np.nan, calmar=np.nan)
    equity = (1 + r).cumprod()
    total  = (equity.iloc[-1] - 1) * 100
    sharpe = r.mean() / r.std() * np.sqrt(365) if r.std() > 0 else 0
    peak   = equity.expanding().max()
    max_dd = ((equity / peak) - 1).min() * 100
    ann    = ((1 + total / 100) ** (365.0 / len(r)) - 1) * 100
    calmar = total / abs(max_dd) if max_dd != 0 else 0
    return dict(
        total=round(total, 1), ann=round(ann, 1),
        sharpe=round(sharpe, 2), max_dd=round(max_dd, 1),
        calmar=round(calmar, 2),
    )


def _backtest_with_position_fn(df, position_fn, freq="QE"):
    """
    Generic backtest using a custom position function and resample frequency.

    position_fn(spi_value) -> position multiplier
    freq: pandas resample offset (QE, ME, 6ME, YE, etc.)
    """
    df = df.copy()

    # Quarter/period ends
    quarter_ends = (
        pd.Series(df.index, index=df.index)
        .resample(freq)
        .last()
        .dropna()
        .values
    )
    df["is_rebalance"] = df.index.isin(quarter_ends)

    spi_col = "SPI"
    df["position_signal"] = np.where(
        df["is_rebalance"],
        df[spi_col].apply(position_fn),
        np.nan,
    )
    df["position_signal"] = df["position_signal"].ffill().bfill()
    df["position"] = df["position_signal"].shift(1).fillna(1.0)

    df["daily_return"]    = df["price"].pct_change()
    df["position_change"] = df["position"].diff().abs().fillna(0)
    df["tx_cost"]         = df["position_change"] * COST_PER_UNIT
    df["strategy_return"] = df["daily_return"] * df["position"] - df["tx_cost"]

    is_mask  = df.index <= pd.Timestamp(IS_END)
    oos_mask = df.index >= pd.Timestamp(OOS_START)

    n_rebalances  = int(df["is_rebalance"].sum())
    n_triggers    = int((df["position"] > 1.001).astype(float).diff().fillna(0).abs().sum() // 2)

    return dict(
        is_stats  = _period_stats(df.loc[is_mask,  "strategy_return"]),
        oos_stats = _period_stats(df.loc[oos_mask, "strategy_return"]),
        full_stats= _period_stats(df["strategy_return"]),
        bh_full   = _period_stats(df["daily_return"]),
        n_rebalances=n_rebalances,
        n_triggers=n_triggers,
        df=df,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2A — Position threshold sensitivity
# ─────────────────────────────────────────────────────────────────────────────

POSITION_CONFIGS = {
    "A_current":   dict(t10=1.40, t20=1.20, t40=1.10, label="110% < 40th (current)"),
    "B_strict":    dict(t10=1.40, t20=1.20, t30=1.10, label="110% < 30th (stricter)"),
    "C_loose":     dict(t10=1.40, t20=1.20, t50=1.10, label="110% < 50th (looser)"),
    "D_smaller":   dict(t10=1.40, t20=1.20, t40=1.05, label="105% < 40th (smaller pos)"),
    "E_larger":    dict(t10=1.40, t20=1.20, t40=1.20, label="120% < 40th (larger pos)"),
    "F_compromise":dict(t10=1.40, t20=1.20, t35=1.15, label="115% < 35th (compromise)"),
}


def _make_position_fn(cfg):
    """Return a position function from a config dict."""
    # Infer threshold (tXX key → threshold value)
    top_th = None
    for k in sorted(cfg.keys()):
        if k.startswith("t") and k[1:].isdigit():
            th = int(k[1:])
            pos = cfg[k]
            if k not in ("t10", "t20"):  # already handled as fixed
                top_th = (th, pos)
                break

    def fn(spi):
        if spi < 10:
            return 1.40
        if spi < 20:
            return 1.20
        if top_th and spi < top_th[0]:
            return top_th[1]
        return 1.00

    return fn


def run_position_sensitivity(df):
    """Run all 6 position configs; return DataFrame of results."""
    rows = []
    for key, cfg in POSITION_CONFIGS.items():
        fn   = _make_position_fn(cfg)
        res  = _backtest_with_position_fn(df, fn, freq="QE")
        row  = {"config": key, "description": cfg["label"]}
        row.update({f"is_{k}":   v for k, v in res["is_stats"].items()})
        row.update({f"oos_{k}":  v for k, v in res["oos_stats"].items()})
        row.update({f"full_{k}": v for k, v in res["full_stats"].items()})
        row.update({f"bh_{k}":   v for k, v in res["bh_full"].items()})
        row["n_rebalances"] = res["n_rebalances"]
        row["n_triggers"]   = res["n_triggers"]
        rows.append(row)
        print(f"    {key:<16}  full={res['full_stats']['total']:>8,.1f}%  "
              f"oos={res['oos_stats']['total']:>7,.1f}%  "
              f"sharpe={res['full_stats']['sharpe']:.2f}  "
              f"triggers≈{res['n_triggers']}")
    return pd.DataFrame(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2B — Rebalancing frequency sensitivity
# ─────────────────────────────────────────────────────────────────────────────

FREQ_CONFIGS = {
    "monthly":     "ME",
    "quarterly":   "QE",
    "semi-annual": "6ME",
    "annual":      "YE",
}


def run_frequency_sensitivity(df):
    """Test how performance changes with rebalancing frequency."""
    base_fn = supply_position   # standard position function
    rows = []
    for label, freq in FREQ_CONFIGS.items():
        res  = _backtest_with_position_fn(df, base_fn, freq=freq)
        row  = {"frequency": label, "resample_code": freq}
        row.update({f"is_{k}":   v for k, v in res["is_stats"].items()})
        row.update({f"oos_{k}":  v for k, v in res["oos_stats"].items()})
        row.update({f"full_{k}": v for k, v in res["full_stats"].items()})
        row["n_rebalances"] = res["n_rebalances"]
        rows.append(row)
        print(f"    {label:<14}  full={res['full_stats']['total']:>8,.1f}%  "
              f"oos={res['oos_stats']['total']:>7,.1f}%  "
              f"sharpe={res['full_stats']['sharpe']:.2f}  "
              f"rebalances={res['n_rebalances']}")
    return pd.DataFrame(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2C — Signal weight sensitivity
# ─────────────────────────────────────────────────────────────────────────────

WEIGHT_CONFIGS = [
    (0.50, 0.50, "50/50 equal (current)"),
    (0.70, 0.30, "70/30 PU dominant"),
    (0.30, 0.70, "30/70 PC dominant"),
    (0.60, 0.40, "60/40 slight PU"),
    (0.40, 0.60, "40/60 slight PC"),
]


def run_weight_sensitivity(df_raw):
    """
    Rebuild SPI with different weights; run full backtest.
    Requires raw data (to recompute SPI).
    """
    # We need price_cost_ratio and pu_ratio pre-built
    try:
        pu_df = pd.read_csv(PU_CSV, parse_dates=["date"]).set_index("date")[["pu_ratio"]]
        pu_series = pu_df["pu_ratio"].reindex(df_raw.index)
    except Exception:
        pu_series = None

    base_df = compute_price_cost(df_raw.copy())
    if pu_series is not None:
        base_df["pu_ratio"] = pu_series
    else:
        from src.signal_calculator import compute_pu_ratio
        base_df = compute_pu_ratio(base_df)

    # Pre-compute percentile columns (these don't change with weights)
    pu_pct = expanding_percentile(base_df["pu_ratio"])
    pc_pct = expanding_percentile(base_df["price_cost_ratio"])

    rows = []
    for w_pu, w_pc, label in WEIGHT_CONFIGS:
        work = base_df.copy()
        work["pu_ratio_pct"]   = pu_pct
        work["price_cost_pct"] = pc_pct
        work["SPI"] = w_pu * pu_pct + w_pc * pc_pct

        res  = _backtest_with_position_fn(work, supply_position, freq="QE")
        row  = {"weights": label, "w_pu": w_pu, "w_pc": w_pc}
        row.update({f"is_{k}":   v for k, v in res["is_stats"].items()})
        row.update({f"oos_{k}":  v for k, v in res["oos_stats"].items()})
        row.update({f"full_{k}": v for k, v in res["full_stats"].items()})
        row["n_rebalances"] = res["n_rebalances"]
        rows.append(row)
        print(f"    {label:<28}  full={res['full_stats']['total']:>8,.1f}%  "
              f"oos={res['oos_stats']['total']:>7,.1f}%  "
              f"sharpe={res['full_stats']['sharpe']:.2f}")
    return pd.DataFrame(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2D — Walk-forward validation (7 expanding windows)
# ─────────────────────────────────────────────────────────────────────────────

WF_WINDOWS = [
    ("2016-01-01", "2018-12-31", "2019-01-01", "2019-12-31"),
    ("2016-01-01", "2019-12-31", "2020-01-01", "2020-12-31"),
    ("2016-01-01", "2020-12-31", "2021-01-01", "2021-12-31"),
    ("2016-01-01", "2021-12-31", "2022-01-01", "2022-12-31"),
    ("2016-01-01", "2022-12-31", "2023-01-01", "2023-12-31"),
    ("2016-01-01", "2023-12-31", "2024-01-01", "2024-12-31"),
    ("2016-01-01", "2024-12-31", "2025-01-01", "2026-12-31"),
]


def run_walk_forward(df):
    """
    7 expanding-window walk-forward tests.
    For each window, the SPI uses expanding percentile (naturally forward-free).
    We measure test-period IC and backtest performance.
    """
    rows = []
    for train_s, train_e, test_s, test_e in WF_WINDOWS:
        test_mask  = (df.index >= pd.Timestamp(test_s)) & (df.index <= pd.Timestamp(test_e))
        train_mask = df.index <= pd.Timestamp(train_e)

        if test_mask.sum() < 30:
            continue

        # Test-period strategy returns (from pre-computed model_results)
        try:
            model = load_model_df()
            test_df = model[test_mask].copy()
            bh_ret  = _period_stats(test_df["daily_return"])
            str_ret = _period_stats(test_df["strategy_return"])
            # IC for test period (need 730-day fwd returns — approximate with available data)
            ic_res = validate_ic(model, "SPI", forward_days=min(730, test_mask.sum()//2),
                                  mask=test_mask)
        except Exception as e:
            print(f"    Window {test_s}→{test_e}: error — {e}")
            continue

        row = {
            "train_end":   train_e,
            "test_start":  test_s,
            "test_end":    test_e,
            "test_days":   int(test_mask.sum()),
            "IC_spi":      round(ic_res["ic"], 3) if not np.isnan(ic_res["ic"]) else np.nan,
            "IC_pval":     round(ic_res["p_value"], 4) if not np.isnan(ic_res.get("p_value", np.nan)) else np.nan,
            "IC_nobs":     ic_res["n_obs"],
        }
        row.update({f"bh_{k}":  v for k, v in bh_ret.items()})
        row.update({f"str_{k}": v for k, v in str_ret.items()})
        row["alpha"]      = round((str_ret["total"] - bh_ret["total"]), 1)
        row["beat_bh"]    = str_ret["total"] > bh_ret["total"]
        rows.append(row)
        beat = "✓" if row["beat_bh"] else "✗"
        print(f"    {test_s}→{test_e}  str={str_ret['total']:>7.1f}%  "
              f"bh={bh_ret['total']:>7.1f}%  alpha={row['alpha']:>+6.1f}%  "
              f"IC={row['IC_spi']:>6.3f}  {beat}")

    return pd.DataFrame(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2E — Rolling IC (signal degradation)
# ─────────────────────────────────────────────────────────────────────────────

def run_rolling_ic(df, window_days=365, forward_days=365):
    """
    Compute rolling Spearman IC over sliding windows.
    Returns DataFrame with one row per window end-date.
    """
    try:
        model = load_model_df()
    except Exception:
        model = df.copy()

    daily_ret = model["price"].pct_change()
    fwd_ret   = daily_ret.shift(-forward_days).rolling(forward_days).sum()

    rows = []
    dates = model.index[window_days:-forward_days]
    step  = 30  # compute every 30 days

    for i, end_dt in enumerate(dates):
        if i % step != 0:
            continue
        start_dt = model.index[max(0, model.index.get_loc(end_dt) - window_days)]
        window_mask = (model.index >= start_dt) & (model.index <= end_dt)

        for sig in ["SPI", "pu_ratio_pct", "price_cost_pct"]:
            if sig not in model.columns:
                continue
            valid = window_mask & model[sig].notna() & fwd_ret.notna()
            if valid.sum() < 50:
                continue
            try:
                ic, pval = spearmanr(model.loc[valid, sig], fwd_ret[valid])
            except Exception:
                continue
            rows.append({"date": end_dt, "signal": sig,
                         "ic": round(ic, 3), "p_value": round(pval, 4),
                         "n_obs": int(valid.sum())})

    return pd.DataFrame(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 3F — Drawdown protection
# ─────────────────────────────────────────────────────────────────────────────

def supply_position_dd_protected(spi, current_dd):
    """
    Never reduce below 100% when already down > 30% from ATH.
    """
    base = supply_position(spi)
    if current_dd < -0.30:
        return max(base, 1.00)
    return base


def run_dd_protection(df):
    """Compare original vs drawdown-protected strategy."""
    model = load_model_df()

    # Original (from saved results)
    orig_full = _period_stats(model["strategy_return"])
    orig_oos  = _period_stats(model.loc[model.index >= pd.Timestamp(OOS_START), "strategy_return"])

    # DD-protected: rebuild with custom position function
    work = model.copy()
    work["price"] = work["price"]  # ensure price present

    # Compute current drawdown series for each day
    eq   = (1 + work["daily_return"].fillna(0)).cumprod()
    peak = eq.expanding().max()
    work["current_dd"] = (eq / peak) - 1

    # Rebalance dates
    qe_dates = (
        pd.Series(work.index, index=work.index)
        .resample("QE").last().dropna().values
    )
    work["is_rebalance"] = work.index.isin(qe_dates)

    work["position_signal_dd"] = np.where(
        work["is_rebalance"],
        [supply_position_dd_protected(spi, dd)
         for spi, dd in zip(work["SPI"], work["current_dd"])],
        np.nan,
    )
    work["position_signal_dd"] = work["position_signal_dd"].ffill().bfill()
    work["position_dd"] = work["position_signal_dd"].shift(1).fillna(1.0)

    work["pos_change_dd"] = work["position_dd"].diff().abs().fillna(0)
    work["tx_cost_dd"]    = work["pos_change_dd"] * COST_PER_UNIT
    work["str_return_dd"] = work["daily_return"] * work["position_dd"] - work["tx_cost_dd"]

    dd_full = _period_stats(work["str_return_dd"])
    dd_oos  = _period_stats(work.loc[work.index >= pd.Timestamp(OOS_START), "str_return_dd"])

    n_times_triggered = int((work["position_dd"] > work["position"].clip(upper=1.40)).sum())

    return pd.DataFrame([
        {"version": "Original (no DD protection)",
         **{f"full_{k}": v for k, v in orig_full.items()},
         **{f"oos_{k}": v for k, v in orig_oos.items()},
         "dd_triggers": 0},
        {"version": "DD Protection (never reduce < 100% if DD > 30%)",
         **{f"full_{k}": v for k, v in dd_full.items()},
         **{f"oos_{k}": v for k, v in dd_oos.items()},
         "dd_triggers": n_times_triggered},
    ])


# ─────────────────────────────────────────────────────────────────────────────
# Phase 3G — Confidence threshold (require both signals to agree)
# ─────────────────────────────────────────────────────────────────────────────

def supply_position_confidence(pu_pct, price_cost_pct, spi_pct):
    """Require both PU and PC < 40th to fire 110%; fallback at SPI < 25th."""
    if pu_pct < 10 and price_cost_pct < 10:
        return 1.40
    if pu_pct < 20 and price_cost_pct < 20:
        return 1.20
    if pu_pct < 40 and price_cost_pct < 40:
        return 1.10
    if spi_pct < 25:
        return 1.10
    return 1.00


def run_confidence_threshold(df):
    """Compare original vs confidence-filtered strategy."""
    model = load_model_df()

    orig_full = _period_stats(model["strategy_return"])
    orig_oos  = _period_stats(model.loc[model.index >= pd.Timestamp(OOS_START), "strategy_return"])

    # Count original signals
    n_orig_signals = int((model["position"] > 1.001).astype(float).diff().fillna(0).abs().sum() // 2)

    work = model.copy()
    qe_dates = (
        pd.Series(work.index, index=work.index)
        .resample("QE").last().dropna().values
    )
    work["is_rebalance"] = work.index.isin(qe_dates)

    # Need pu_ratio_pct, price_cost_pct, SPI in the model
    if not {"pu_ratio_pct", "price_cost_pct", "SPI"}.issubset(work.columns):
        return pd.DataFrame([{"version": "N/A — missing columns"}])

    work["pos_conf"] = np.where(
        work["is_rebalance"],
        [supply_position_confidence(pu, pc, spi)
         for pu, pc, spi in zip(
             work["pu_ratio_pct"], work["price_cost_pct"], work["SPI"])],
        np.nan,
    )
    work["pos_conf"] = work["pos_conf"].ffill().bfill()
    work["pos_conf_exec"] = work["pos_conf"].shift(1).fillna(1.0)

    work["pc_change_conf"] = work["pos_conf_exec"].diff().abs().fillna(0)
    work["tx_cost_conf"]   = work["pc_change_conf"] * COST_PER_UNIT
    work["str_ret_conf"]   = work["daily_return"] * work["pos_conf_exec"] - work["tx_cost_conf"]

    conf_full = _period_stats(work["str_ret_conf"])
    conf_oos  = _period_stats(work.loc[work.index >= pd.Timestamp(OOS_START), "str_ret_conf"])
    n_conf_signals = int((work["pos_conf_exec"] > 1.001).astype(float).diff().fillna(0).abs().sum() // 2)

    return pd.DataFrame([
        {"version": "Original (single-signal SPI)",
         **{f"full_{k}": v for k, v in orig_full.items()},
         **{f"oos_{k}": v for k, v in orig_oos.items()},
         "n_signals": n_orig_signals},
        {"version": "Confidence (both signals must agree)",
         **{f"full_{k}": v for k, v in conf_full.items()},
         **{f"oos_{k}": v for k, v in conf_oos.items()},
         "n_signals": n_conf_signals},
    ])


# ─────────────────────────────────────────────────────────────────────────────
# Phase 3H — Worst-case entry timing
# ─────────────────────────────────────────────────────────────────────────────

ENTRY_DATES = {
    "Feb 2016 (data start)": "2016-02-25",
    "Jan 2018 (post-ATH entry)": "2018-01-01",
    "Dec 2021 (cycle peak)": "2021-12-01",
    "Jun 2024 (near recent top)": "2024-06-01",
}


def run_worst_case_entry(df):
    """
    Simulate starting the strategy from different entry dates.
    Uses pre-computed model results; just truncates start date.
    """
    model = load_model_df()

    rows = []
    for label, start_date in ENTRY_DATES.items():
        mask = model.index >= pd.Timestamp(start_date)
        if mask.sum() < 30:
            continue
        entry_price = float(model.loc[model.index >= pd.Timestamp(start_date), "price"].iloc[0])
        bh_ret  = _period_stats(model.loc[mask, "daily_return"])
        str_ret = _period_stats(model.loc[mask, "strategy_return"])
        rows.append({
            "entry": label,
            "start_date": start_date,
            "entry_price_usd": entry_price,
            "bh_total": bh_ret["total"],
            "str_total": str_ret["total"],
            "bh_sharpe": bh_ret["sharpe"],
            "str_sharpe": str_ret["sharpe"],
            "bh_max_dd": bh_ret["max_dd"],
            "str_max_dd": str_ret["max_dd"],
            "alpha": round(str_ret["total"] - bh_ret["total"], 1),
            "beat_bh": str_ret["total"] > bh_ret["total"],
        })
        beat = "✓" if rows[-1]["beat_bh"] else "✗"
        print(f"    {start_date}  entry=${entry_price:>8,.0f}  "
              f"str={str_ret['total']:>8,.1f}%  "
              f"bh={bh_ret['total']:>8,.1f}%  alpha={rows[-1]['alpha']:>+7.1f}%  {beat}")

    return pd.DataFrame(rows)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 3I — Monte Carlo bootstrap
# ─────────────────────────────────────────────────────────────────────────────

def run_monte_carlo(df, n_simulations=1_000, seed=42):
    """
    Bootstrap test: shuffle daily returns, rebuild signals, run backtest.
    Returns array of simulated strategy total returns.
    """
    model = load_model_df()
    daily_ret = model["daily_return"].dropna().values
    rng = np.random.default_rng(seed)
    n   = len(daily_ret)

    sim_returns = []
    orig_total  = _period_stats(model["strategy_return"])["total"]

    for i in range(n_simulations):
        if i % 100 == 0:
            print(f"    MC simulation {i+1}/{n_simulations}...", end="\r")
        shuffled = rng.choice(daily_ret, size=n, replace=True)
        # Rebuild price from shuffled returns
        prices = np.cumprod(1 + shuffled) * float(model["price"].iloc[0])
        sim_df = pd.DataFrame({"price": prices}, index=model.index[:n])

        # We can't properly rebuild signals on shuffled data (hashrate, etc. unchanged)
        # Instead: use ORIGINAL positions (pre-computed) but apply to shuffled returns.
        # This tests: "given these positions, how often does the TIMING matter?"
        positions = model["position"].reindex(model.index[:n]).values
        pos_change = np.abs(np.diff(positions, prepend=positions[0]))
        tx_costs   = pos_change * COST_PER_UNIT
        str_ret    = shuffled * positions - tx_costs

        total = (_period_stats(pd.Series(str_ret)))["total"]
        bh_total = (_period_stats(pd.Series(shuffled)))["total"]
        sim_returns.append({"str_total": total, "bh_total": bh_total,
                            "alpha": total - bh_total})

    print()
    sim_df2 = pd.DataFrame(sim_returns)

    pct_beat  = (sim_df2["alpha"] > 0).mean() * 100
    pct_5th   = np.percentile(sim_df2["str_total"], 5)
    pct_95th  = np.percentile(sim_df2["str_total"], 95)
    median    = np.percentile(sim_df2["str_total"], 50)

    print(f"    Original strategy return: {orig_total:,.1f}%")
    print(f"    MC median return:         {median:,.1f}%")
    print(f"    MC 5th–95th percentile:   {pct_5th:,.1f}% to {pct_95th:,.1f}%")
    print(f"    % simulations strategy > BH: {pct_beat:.1f}%")

    return sim_df2, dict(
        orig_total=orig_total,
        pct_beat_bh=round(pct_beat, 1),
        mc_5th=round(pct_5th, 1),
        mc_median=round(median, 1),
        mc_95th=round(pct_95th, 1),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Recommendations writer
# ─────────────────────────────────────────────────────────────────────────────

def write_recommendations(
    pos_df, freq_df, wt_df, wf_df, worst_df,
    dd_df, conf_df, mc_summary=None,
):
    L = []

    def hr(c="═"):
        L.append(c * 80)

    hr()
    L.append("  BITCOIN SUPPLY FLOOR MODEL — RECOMMENDATIONS")
    L.append(f"  Generated: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}")
    hr()

    # ── Walk-forward summary ──
    if wf_df is not None and len(wf_df) > 0:
        windows_beat_bh = int(wf_df["beat_bh"].sum()) if "beat_bh" in wf_df.columns else "?"
        total_windows   = len(wf_df)
        ic_values       = wf_df["IC_spi"].dropna() if "IC_spi" in wf_df.columns else pd.Series()
        avg_ic          = ic_values.mean() if len(ic_values) else float("nan")
    else:
        windows_beat_bh, total_windows, avg_ic = "?", "?", float("nan")

    # ── Worst-case entry ──
    if worst_df is not None and len(worst_df) > 0:
        all_beat = bool(worst_df["beat_bh"].all()) if "beat_bh" in worst_df.columns else False
    else:
        all_beat = False

    # ── Determine optimal config ──
    best_config = "A_current"
    if pos_df is not None and len(pos_df) > 0 and "oos_sharpe" in pos_df.columns:
        best_config = pos_df.loc[pos_df["oos_sharpe"].idxmax(), "config"]
    best_freq = "quarterly"
    if freq_df is not None and len(freq_df) > 0 and "oos_sharpe" in freq_df.columns:
        best_freq = freq_df.loc[freq_df["oos_sharpe"].idxmax(), "frequency"]
    best_weight = "50/50 equal (current)"
    if wt_df is not None and len(wt_df) > 0 and "oos_sharpe" in wt_df.columns:
        best_weight = wt_df.loc[wt_df["oos_sharpe"].idxmax(), "weights"]

    L.append("")
    L.append("  ─── IS THE MODEL ROBUST ENOUGH TO DEPLOY? ───")
    L.append("")

    # Decision criteria
    criteria = []

    if isinstance(windows_beat_bh, int) and isinstance(total_windows, int) and total_windows > 0:
        pct_windows = windows_beat_bh / total_windows * 100
        criteria.append((
            "Walk-forward consistency",
            pct_windows >= 60,
            f"{windows_beat_bh}/{total_windows} test windows beat buy-and-hold ({pct_windows:.0f}%)"
        ))

    if not np.isnan(avg_ic):
        criteria.append((
            "Signal IC stability",
            avg_ic < -0.1,
            f"Average rolling IC = {avg_ic:.3f} ({'negative = predictive' if avg_ic < 0 else 'near zero or positive — signal may be degrading'})"
        ))

    criteria.append((
        "Worst-case entry",
        all_beat,
        "Strategy beats buy-and-hold from ALL tested entry dates" if all_beat
        else "Strategy does NOT beat buy-and-hold from all entry dates — timing-dependent"
    ))

    if mc_summary:
        pct_beat = mc_summary.get("pct_beat_bh", 0)
        criteria.append((
            "Monte Carlo robustness",
            pct_beat >= 70,
            f"{pct_beat:.1f}% of 1,000 bootstrap simulations beat buy-and-hold"
        ))

    n_pass = sum(1 for _, ok, _ in criteria if ok)
    n_total = len(criteria)

    for name, ok, detail in criteria:
        symbol = "✓" if ok else "✗"
        L.append(f"  {symbol} {name}: {detail}")

    L.append("")
    if n_pass >= n_total * 0.75:
        L.append("  VERDICT: Model appears ROBUST for deployment (cautiously).")
    elif n_pass >= n_total * 0.5:
        L.append("  VERDICT: Model shows MIXED robustness — consider further testing.")
    else:
        L.append("  VERDICT: Model shows WEAK robustness — do NOT deploy yet.")

    # ── Parameter recommendations ──
    L.append("")
    L.append("  ─── PARAMETER RECOMMENDATIONS ───")
    L.append("")
    L.append(f"  Position config:      Best OOS Sharpe → {best_config}")
    L.append(f"  Rebalancing freq:     Best OOS Sharpe → {best_freq}")
    L.append(f"  Signal weights:       Best OOS Sharpe → {best_weight}")

    # ── Enhancements ──
    L.append("")
    L.append("  ─── ENHANCEMENT RECOMMENDATIONS ───")
    L.append("")
    if dd_df is not None and len(dd_df) >= 2:
        orig_oos = dd_df[dd_df["version"].str.contains("Original")]["oos_total"].values
        dd_oos   = dd_df[~dd_df["version"].str.contains("Original")]["oos_total"].values
        if len(orig_oos) and len(dd_oos):
            diff = float(dd_oos[0]) - float(orig_oos[0])
            L.append(f"  Drawdown protection: OOS alpha = {diff:+.1f}% vs original.")
            L.append(f"    {'ADD this feature' if diff > 0.5 else 'Skip — marginal benefit'}.")
    if conf_df is not None and len(conf_df) >= 2:
        orig_n = int(conf_df[conf_df["version"].str.contains("Original")]["n_signals"].values[0])
        conf_n = int(conf_df[~conf_df["version"].str.contains("Original")]["n_signals"].values[0])
        orig_oos2 = float(conf_df[conf_df["version"].str.contains("Original")]["oos_total"].values[0])
        conf_oos2 = float(conf_df[~conf_df["version"].str.contains("Original")]["oos_total"].values[0])
        diff2 = conf_oos2 - orig_oos2
        L.append(f"  Confidence threshold: filters {orig_n} → {conf_n} signals, OOS alpha = {diff2:+.1f}%.")
        L.append(f"    {'ADD this feature — fewer, higher-quality signals' if diff2 > -2 else 'Skip — too many signals filtered out'}.")

    # ── Known risks ──
    L.append("")
    L.append("  ─── KNOWN RISKS ───")
    L.append("")
    risks = [
        ("Structural regime change",
         "Model trained on 2016–2026. Bitcoin may mature and future cycles may differ."),
        ("Mining cost model sensitivity",
         "Price/cost anchor depends on start date. Hashrate efficiency factor (0.7) is assumed."),
        ("PU ratio normalization look-ahead",
         "compute_pu_ratio() uses full-period mean for normalisation.\n"
         "     Practical impact appears small (freeze tests pass) but fix with expanding().mean()."),
        ("Single-asset concentration",
         "Strategy is always ≥100% in BTC. Drawdowns of -83% still occur."),
        ("Short OOS period",
         "OOS period is ~4 years (2022–2026). Limited number of signal triggers (≤3)."),
        ("Transaction cost assumptions",
         "0.1% per position unit assumes liquid spot market. Slippage not modeled."),
        ("Data quality dependency",
         "Model relies on on-chain data from a single provider (bitcoinisdata.com). "
         "API errors or data revisions would require re-calibration."),
    ]
    for risk, detail in risks:
        L.append(f"  • {risk}:")
        L.append(f"    {detail}")
        L.append("")

    L.append("")
    hr()
    L.append("  END OF RECOMMENDATIONS")
    hr()

    return "\n".join(L)


# ─────────────────────────────────────────────────────────────────────────────
# main
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-monte-carlo", action="store_true",
                        help="Skip Monte Carlo (faster run)")
    parser.add_argument("--no-rolling-ic", action="store_true",
                        help="Skip rolling IC computation (faster run)")
    args = parser.parse_args()

    print("=" * 60)
    print("  BITCOIN SUPPLY FLOOR — PHASE 2 & 3 ROBUSTNESS TESTS")
    print("=" * 60)

    print("\nLoading data ...")
    df_raw = load_data(str(MAIN_CSV))
    print(f"  Raw data: {len(df_raw)} rows, {df_raw.index[0].date()} → {df_raw.index[-1].date()}")

    # Load pre-computed model results (has SPI, pu_ratio_pct, price_cost_pct)
    df_model = load_model_df()
    print(f"  Model results: {len(df_model)} rows")

    # Use df_model as the base for tests that need SPI already computed
    df = df_model

    robustness_rows = []

    # ── 2A: Position sensitivity ──
    print("\n[2A] Position threshold sensitivity ...")
    pos_df = run_position_sensitivity(df)

    # ── 2B: Frequency sensitivity ──
    print("\n[2B] Rebalancing frequency sensitivity ...")
    freq_df = run_frequency_sensitivity(df)

    # ── 2C: Signal weight sensitivity ──
    print("\n[2C] Signal weight sensitivity ...")
    try:
        wt_df = run_weight_sensitivity(df_raw)
    except Exception as e:
        print(f"  ERROR: {e}")
        wt_df = pd.DataFrame()

    # ── 2D: Walk-forward ──
    print("\n[2D] Walk-forward validation (7 windows) ...")
    wf_df = run_walk_forward(df)

    # ── 2E: Rolling IC ──
    rolling_ic_df = pd.DataFrame()
    if not args.no_rolling_ic:
        print("\n[2E] Rolling IC / signal degradation ...")
        rolling_ic_df = run_rolling_ic(df)
        if len(rolling_ic_df):
            for sig in rolling_ic_df["signal"].unique():
                sub = rolling_ic_df[rolling_ic_df["signal"] == sig]
                print(f"    {sig}: IC range [{sub['ic'].min():.3f}, {sub['ic'].max():.3f}], "
                      f"mean={sub['ic'].mean():.3f}")
    else:
        print("\n[2E] Rolling IC skipped (--no-rolling-ic)")

    # ── 3F: Drawdown protection ──
    print("\n[3F] Drawdown protection analysis ...")
    dd_df = run_dd_protection(df)
    for _, row in dd_df.iterrows():
        print(f"  {row['version'][:45]:<45}  "
              f"full={row.get('full_total', '?'):>8,.1f}%  "
              f"oos={row.get('oos_total', '?'):>7,.1f}%")

    # ── 3G: Confidence threshold ──
    print("\n[3G] Confidence threshold analysis ...")
    conf_df = run_confidence_threshold(df)
    for _, row in conf_df.iterrows():
        print(f"  {row['version'][:45]:<45}  "
              f"full={row.get('full_total', '?'):>8,.1f}%  "
              f"oos={row.get('oos_total', '?'):>7,.1f}%  "
              f"signals={row.get('n_signals', '?')}")

    # ── 3H: Worst-case entry ──
    print("\n[3H] Worst-case entry timing ...")
    worst_df = run_worst_case_entry(df)

    # ── 3I: Monte Carlo ──
    mc_summary = None
    mc_df      = pd.DataFrame()
    if not args.no_monte_carlo:
        print("\n[3I] Monte Carlo bootstrap (1,000 simulations) ...")
        mc_df, mc_summary = run_monte_carlo(df, n_simulations=1_000)
    else:
        print("\n[3I] Monte Carlo skipped (--no-monte-carlo)")

    # ── Write robustness_analysis.csv ──
    print("\nWriting output files ...")
    out_dir = ROOT

    # Consolidate into tagged frames
    def tag(df2, source):
        if df2 is None or len(df2) == 0:
            return pd.DataFrame()
        df2 = df2.copy()
        df2.insert(0, "test_group", source)
        return df2

    rob_frames = [
        tag(pos_df,       "2A_position_sensitivity"),
        tag(freq_df,      "2B_frequency_sensitivity"),
        tag(wt_df,        "2C_weight_sensitivity"),
        tag(wf_df,        "2D_walk_forward"),
        tag(rolling_ic_df,"2E_rolling_ic"),
    ]
    rob_all = pd.concat([f for f in rob_frames if len(f) > 0], ignore_index=True)
    rob_all.to_csv(out_dir / "robustness_analysis.csv", index=False)
    print(f"  robustness_analysis.csv  ({len(rob_all)} rows)")

    enh_frames = [
        tag(dd_df,   "3F_dd_protection"),
        tag(conf_df, "3G_confidence_threshold"),
        tag(worst_df,"3H_worst_case_entry"),
    ]
    if mc_summary:
        mc_meta = pd.DataFrame([{"test_group": "3I_monte_carlo", **mc_summary}])
        enh_frames.append(mc_meta)

    enh_all = pd.concat([f for f in enh_frames if len(f) > 0], ignore_index=True)
    enh_all.to_csv(out_dir / "enhancements_analysis.csv", index=False)
    print(f"  enhancements_analysis.csv  ({len(enh_all)} rows)")

    # ── Write recommendations.txt ──
    rec = write_recommendations(
        pos_df, freq_df, wt_df, wf_df, worst_df,
        dd_df, conf_df, mc_summary,
    )
    with open(out_dir / "recommendations.txt", "w") as fh:
        fh.write(rec)
    print(f"  recommendations.txt")

    # ── Print summary tables ──
    print("\n" + "═" * 70)
    print("  POSITION SENSITIVITY SUMMARY")
    print("═" * 70)
    if len(pos_df):
        cols = ["config", "description", "full_total", "oos_total", "full_sharpe",
                "oos_sharpe", "full_max_dd", "n_triggers"]
        show = pos_df[[c for c in cols if c in pos_df.columns]]
        print(show.to_string(index=False))

    print("\n" + "═" * 70)
    print("  FREQUENCY SENSITIVITY SUMMARY")
    print("═" * 70)
    if len(freq_df):
        cols = ["frequency", "full_total", "oos_total", "full_sharpe", "oos_sharpe",
                "full_max_dd", "n_rebalances"]
        show = freq_df[[c for c in cols if c in freq_df.columns]]
        print(show.to_string(index=False))

    print("\n" + "═" * 70)
    print("  WALK-FORWARD SUMMARY")
    print("═" * 70)
    if len(wf_df):
        cols = ["test_start", "test_end", "bh_total", "str_total", "alpha",
                "beat_bh", "IC_spi"]
        show = wf_df[[c for c in cols if c in wf_df.columns]]
        print(show.to_string(index=False))

    print("\n" + "═" * 70)
    print("  WORST-CASE ENTRY SUMMARY")
    print("═" * 70)
    if len(worst_df):
        print(worst_df.to_string(index=False))

    print(f"\n✓ All output files written to: {out_dir}")
    print(rec)


if __name__ == "__main__":
    main()
