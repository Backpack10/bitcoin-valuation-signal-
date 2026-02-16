"""
3-Signal Bitcoin Valuation Model (Production)
MVRV + LTH + Funding Rates + MVRV Bands + Transaction Costs

Author: Student Hedge Fund - TAMU
"""

import pandas as pd
import numpy as np
from scipy.stats import spearmanr
import warnings
warnings.filterwarnings('ignore')

# ==============================================================================
# CONFIGURATION
# ==============================================================================

DATA_FILE = 'bitcoin_data_small.csv'
FUNDING_FILE = 'bitcoin_funding_rates_daily.csv'

LTH_CHANGE_WINDOW = 90           # days for LTH change
FUNDING_SMOOTH_WINDOW = 7        # days for funding rolling mean
TRANSACTION_COST_BPS = 5         # 0.05% per 1.0 change in position

POSITION_RULES = {
    (0, 20): 1.00,    # Bottom 20%: MAX position
    (20, 40): 0.75,   # Cheap: 75%
    (40, 60): 0.50,   # Neutral: 50%
    (60, 80): 0.25,   # Expensive: 25%
    (80, 100): 0.10,  # Very expensive: 10%
}

FORWARD_HORIZONS = [30, 90, 180, 365, 730]

# ==============================================================================
# DATA LOADING & MERGE
# ==============================================================================

def load_core_data(filepath):
    df = pd.read_csv(filepath, parse_dates=['date'])
    df = df.set_index('date').sort_index()
    return df

def load_funding_data(filepath):
    df = pd.read_csv(filepath, parse_dates=['date'])
    df = df.set_index('date').sort_index()
    return df

def merge_data(core_df, funding_df):
    df = core_df.join(funding_df, how='left')
    df['funding_rate_mean'] = df['funding_rate_mean'].fillna(0.0)
    return df

# ==============================================================================
# SIGNAL CALCULATIONS
# ==============================================================================

def expanding_percentile(series):
    out = []
    for i in range(len(series)):
        if i == 0:
            out.append(50.0)
        else:
            past = series.iloc[:i]
            pct = (past < series.iloc[i]).sum() / max(len(past), 1) * 100.0
            out.append(pct)
    return pd.Series(out, index=series.index)

def label_mvrv_band(mvrv_value):
    """
    Coarse MVRV cycle bands (tune thresholds with your data):
      < 1.0   : accumulation (deep undervaluation)
      1.0–2.4 : neutral / fair value
      2.4–3.5 : elevated_risk
      > 3.5   : extreme_risk
    """
    if pd.isna(mvrv_value):
        return "unknown"
    if mvrv_value < 1.0:
        return "accumulation"
    elif mvrv_value < 2.4:
        return "neutral"
    elif mvrv_value < 3.5:
        return "elevated_risk"
    else:
        return "extreme_risk"

def calculate_mvrv_signal(df):
    df = df.copy()
    df['mvrv'] = df['price'] / df['total_realized_price']
    df['mvrv_percentile'] = expanding_percentile(df['mvrv'])
    df['mvrv_band'] = df['mvrv'].apply(label_mvrv_band)
    return df

def calculate_lth_signal(df, window=LTH_CHANGE_WINDOW):
    df = df.copy()
    df['lth_change'] = df['lth_supply_pct'].pct_change(periods=window)
    df['lth_percentile'] = expanding_percentile(df['lth_change'])
    return df

def calculate_funding_signal(df, smooth_window=FUNDING_SMOOTH_WINDOW):
    df = df.copy()
    df['funding_rate_smooth'] = df['funding_rate_mean'].rolling(
        smooth_window, min_periods=1
    ).mean()
    df['funding_percentile_raw'] = expanding_percentile(df['funding_rate_smooth'])
    df['funding_percentile'] = 100.0 - df['funding_percentile_raw']
    return df

def calculate_composite_signal(df):
    df = df.copy()
    df['composite_percentile'] = (
        df['mvrv_percentile'] +
        df['lth_percentile'] +
        df['funding_percentile']
    ) / 3.0
    return df

# ==============================================================================
# FORWARD RETURNS
# ==============================================================================

def calculate_forward_returns(df, horizons=FORWARD_HORIZONS):
    df = df.copy()
    for days in horizons:
        df[f'fwd_return_{days}d'] = (df['price'].shift(-days) / df['price'] - 1) * 100
    return df

# ==============================================================================
# POSITION SIZING & STRATEGY RETURNS (WITH COSTS)
# ==============================================================================

def get_position_size(percentile, rules=POSITION_RULES):
    for (low, high), size in rules.items():
        if low <= percentile < high:
            return size
    return 0.10

def calculate_positions(df):
    df = df.copy()
    df['position'] = df['composite_percentile'].apply(get_position_size)
    return df

def calculate_strategy_returns(df, cost_bps=TRANSACTION_COST_BPS):
    """
    Strategy returns including simple transaction costs:
      - Cost applied whenever position changes (absolute change).
    """
    df = df.copy()

    # Daily price return (%)
    df['daily_return'] = df['price'].pct_change() * 100

    # Yesterday's position applies to today's return
    df['position_lag'] = df['position'].shift(1)

    # Gross strategy return
    df['strategy_daily_return_gross'] = df['position_lag'] * df['daily_return']

    # Position change -> turnover proxy
    df['position_change'] = df['position_lag'].fillna(0).diff().abs()

    # Transaction cost in % return terms
    cost_per_unit = cost_bps / 10000.0  # bps to fraction
    df['transaction_cost'] = df['position_change'] * cost_per_unit * 100  # in %

    # Net strategy return after costs
    df['strategy_daily_return'] = df['strategy_daily_return_gross'] - df['transaction_cost']

    # Buy & hold (no scaling, no costs)
    df['bnh_daily_return'] = df['daily_return']

    return df

# ==============================================================================
# PERFORMANCE & DIAGNOSTICS
# ==============================================================================

def calculate_sharpe_ratio(returns, periods_per_year=365):
    if len(returns) < 2:
        return np.nan
    mean_return = returns.mean() * periods_per_year
    std_return = returns.std() * np.sqrt(periods_per_year)
    if std_return == 0:
        return np.nan
    return mean_return / std_return

def calculate_sortino_ratio(returns, periods_per_year=365):
    if len(returns) < 2:
        return np.nan
    mean_return = returns.mean() * periods_per_year
    downside = returns[returns < 0]
    if len(downside) == 0:
        return np.nan
    downside_std = downside.std() * np.sqrt(periods_per_year)
    if downside_std == 0:
        return np.nan
    return mean_return / downside_std

def calculate_max_drawdown(returns):
    if len(returns) < 2:
        return np.nan
    equity = (1 + returns / 100).cumprod()
    running_max = equity.expanding().max()
    dd = (equity - running_max) / running_max * 100
    return dd.min()

def calculate_calmar_ratio(returns, periods_per_year=365):
    annual_return = returns.mean() * periods_per_year
    max_dd = calculate_max_drawdown(returns)
    if max_dd == 0 or np.isnan(max_dd):
        return np.nan
    return annual_return / abs(max_dd)

def calculate_win_rate(returns):
    if len(returns) == 0:
        return np.nan
    return (returns > 0).sum() / len(returns) * 100

def calculate_information_coefficient(signal, returns):
    valid = pd.DataFrame({'signal': signal, 'returns': returns}).dropna()
    if len(valid) < 30:
        return np.nan, np.nan
    ic, pval = spearmanr(valid['signal'], valid['returns'])
    return ic, pval

def calculate_information_ratio(returns, benchmark_returns):
    active = returns - benchmark_returns
    if len(active) < 2:
        return np.nan
    mean_active = active.mean() * 365
    tracking_error = active.std() * np.sqrt(365)
    if tracking_error == 0:
        return np.nan
    return mean_active / tracking_error

# ==============================================================================
# MAIN ANALYSIS
# ==============================================================================

def run_full_analysis():
    print("="*80)
    print("3-SIGNAL BITCOIN VALUATION MODEL")
    print("MVRV + LTH + Funding + MVRV Bands + Costs")
    print("="*80)

    # Load and merge
    print("\n[1/7] Loading core Bitcoin data...")
    core = load_core_data(DATA_FILE)
    print(f"✓ Loaded {len(core)} days from {core.index[0].date()} to {core.index[-1].date()}")

    print("\n[2/7] Loading funding data...")
    try:
        funding = load_funding_data(FUNDING_FILE)
        print(f"✓ Loaded {len(funding)} days of funding data "
              f"({funding.index[0].date()} to {funding.index[-1].date()})")
    except FileNotFoundError:
        print("✗ ERROR: funding file not found:", FUNDING_FILE)
        return

    print("\n[3/7] Merging datasets...")
    df = merge_data(core, funding)
    missing = df['funding_rate_mean'].isna().sum()
    print(f"✓ Merged; missing funding after fill (should be 0): {missing}")

    # Signals
    print("\n[4/7] Calculating signals (MVRV, LTH, Funding, Composite)...")
    df = calculate_mvrv_signal(df)
    df = calculate_lth_signal(df)
    df = calculate_funding_signal(df)
    df = calculate_composite_signal(df)
    print("✓ Signals calculated")

    # Forward returns
    print("\n[5/7] Calculating forward returns...")
    df = calculate_forward_returns(df)
    print("✓ Forward returns calculated")

    # Positions & strategy returns (with costs)
    print("\n[6/7] Calculating positions and strategy returns (with costs)...")
    df = calculate_positions(df)
    df = calculate_strategy_returns(df)
    print("✓ Strategy returns calculated")

    # ICs & performance
    print("\n[7/7] Calculating ICs and performance metrics...")

    print("\n" + "="*80)
    print("INFORMATION COEFFICIENTS")
    print("="*80)

    signal_cols = {
        'MVRV': 'mvrv_percentile',
        'LTH': 'lth_percentile',
        'Funding': 'funding_percentile',
        'Composite': 'composite_percentile'
    }

    for name, col in signal_cols.items():
        print(f"\n{name} Signal:")
        for h in FORWARD_HORIZONS:
            ic, pval = calculate_information_coefficient(df[col], df[f'fwd_return_{h}d'])
            if np.isnan(ic):
                continue
            stars = "⭐⭐⭐⭐⭐" if abs(ic) > 0.40 else \
                    "⭐⭐⭐⭐"  if abs(ic) > 0.30 else \
                    "⭐⭐⭐"   if abs(ic) > 0.20 else \
                    "⭐⭐"    if abs(ic) > 0.10 else \
                    "⭐"     if abs(ic) > 0.05 else ""
            print(f"  {h:3d}d: IC = {ic:+.3f} (p={pval:.4f}) {stars}")

    print("\n" + "="*80)
    print("STRATEGY PERFORMANCE METRICS (NET OF COSTS)")
    print("="*80)

    valid = df[['strategy_daily_return', 'bnh_daily_return']].dropna()
    strat_ret = valid['strategy_daily_return']
    bnh_ret = valid['bnh_daily_return']

    strat_sharpe = calculate_sharpe_ratio(strat_ret)
    bnh_sharpe = calculate_sharpe_ratio(bnh_ret)

    strat_sortino = calculate_sortino_ratio(strat_ret)
    bnh_sortino = calculate_sortino_ratio(bnh_ret)

    strat_max_dd = calculate_max_drawdown(strat_ret)
    bnh_max_dd = calculate_max_drawdown(bnh_ret)

    strat_calmar = calculate_calmar_ratio(strat_ret)
    bnh_calmar = calculate_calmar_ratio(bnh_ret)

    strat_win = calculate_win_rate(strat_ret)
    bnh_win = calculate_win_rate(bnh_ret)

    ir = calculate_information_ratio(strat_ret, bnh_ret)

    strat_ann = strat_ret.mean() * 365
    bnh_ann = bnh_ret.mean() * 365

    strat_total = (1 + strat_ret / 100).prod() - 1
    bnh_total = (1 + bnh_ret / 100).prod() - 1

    print(f"\n{'Metric':<30} {'Strategy':>15} {'Buy & Hold':>15} {'Difference':>15}")
    print("-"*80)
    print(f"{'Annualized Return':<30} {strat_ann:>14.2f}% {bnh_ann:>14.2f}% {strat_ann - bnh_ann:>14.2f}%")
    print(f"{'Total Return':<30} {strat_total*100:>14.2f}% {bnh_total*100:>14.2f}% {(strat_total - bnh_total)*100:>14.2f}%")
    print(f"{'Sharpe Ratio':<30} {strat_sharpe:>15.3f} {bnh_sharpe:>15.3f} {strat_sharpe - bnh_sharpe:>15.3f}")
    print(f"{'Sortino Ratio':<30} {strat_sortino:>15.3f} {bnh_sortino:>15.3f} {strat_sortino - bnh_sortino:>15.3f}")
    print(f"{'Max Drawdown':<30} {strat_max_dd:>14.2f}% {bnh_max_dd:>14.2f}% {strat_max_dd - bnh_max_dd:>14.2f}%")
    print(f"{'Calmar Ratio':<30} {strat_calmar:>15.3f} {bnh_calmar:>15.3f} {strat_calmar - bnh_calmar:>15.3f}")
    print(f"{'Win Rate':<30} {strat_win:>14.2f}% {bnh_win:>14.2f}% {strat_win - bnh_win:>14.2f}%")
    print(f"{'Information Ratio':<30} {ir:>15.3f} {'N/A':>15} {'N/A':>15}")

    # Signal-to-noise for composite
    ic_vals = []
    for h in FORWARD_HORIZONS:
        ic, _ = calculate_information_coefficient(df['composite_percentile'], df[f'fwd_return_{h}d'])
        if not np.isnan(ic):
            ic_vals.append(ic)
    if ic_vals:
        s2n = np.mean(np.abs(ic_vals)) / np.std(ic_vals) if np.std(ic_vals) > 0 else np.nan
        print(f"{'Signal-to-Noise Ratio':<30} {s2n:>15.3f} {'N/A':>15} {'N/A':>15}")

    # Current state
    print("\n" + "="*80)
    print("CURRENT STATE")
    print("="*80)

    latest = df.iloc[-1]
    idx = df.index[-1]

    print(f"\nDate: {idx.date()}")
    print(f"Price: ${latest['price']:,.2f}")
    print(f"MVRV: {latest['mvrv']:.2f} ({latest['mvrv_percentile']:.0f}th pct, band={latest['mvrv_band']})")
    print(f"LTH Supply: {latest['lth_supply_pct']*100:.1f}% ({latest['lth_percentile']:.0f}th pct)")
    print(f"Funding (7d mean): {latest['funding_rate_smooth']*100:.4f}% per 8h "
          f"({latest['funding_percentile']:.0f}th pct)")
    print(f"Composite: {latest['composite_percentile']:.0f}th percentile")

    comp = latest['composite_percentile']
    if comp < 20:
        action = "STRONG BUY (100% position)"
    elif comp < 40:
        action = "BUY (75% position)"
    elif comp < 60:
        action = "HOLD (50% position)"
    elif comp < 80:
        action = "REDUCE (25% position)"
    else:
        action = "SELL (10% position)"

    print(f"→ SIGNAL: {action}")
    print("\n" + "="*80)

    # Save
    output_file = 'model_results_3signal_complete.csv'
    df.to_csv(output_file)
    print(f"\n✓ Full results saved to: {output_file}")
    print(f"  Rows: {len(df)}")
    print(f"  Columns: {len(df.columns)}")

    return df

if __name__ == "__main__":
    df = run_full_analysis()
