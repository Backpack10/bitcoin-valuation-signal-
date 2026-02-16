"""
Bitcoin 2-Signal Valuation Model (MVRV + LTH)
Complete production version with all trading metrics

Author: Student Hedge Fund - TAMU
Data: bitcoinisdata.com ($2/month)
Signals: MVRV (realized price) + LTH Supply (long-term holders)
"""

import pandas as pd
import numpy as np
from scipy.stats import spearmanr
import warnings
warnings.filterwarnings('ignore')

# ==============================================================================
# CONFIGURATION
# ==============================================================================

DATA_FILE = 'bitcoin_data_small.csv'  # Your downloaded data

# Signal parameters
LTH_CHANGE_WINDOW = 90  # Days to measure LTH supply change

# Position sizing by percentile
POSITION_RULES = {
    (0, 20): 1.00,    # Bottom 20%: MAX position
    (20, 40): 0.75,   # Cheap: 75%
    (40, 60): 0.50,   # Neutral: 50%
    (60, 80): 0.25,   # Expensive: 25%
    (80, 100): 0.10,  # Very expensive: 10%
}

# ==============================================================================
# DATA LOADING
# ==============================================================================

def load_data(filepath):
    """Load Bitcoin data from CSV"""
    df = pd.read_csv(filepath, parse_dates=['date'])
    df = df.set_index('date')
    df = df.sort_index()
    return df

# ==============================================================================
# SIGNAL CALCULATIONS
# ==============================================================================

def calculate_mvrv_signal(df):
    """
    Calculate MVRV percentile signal
    
    MVRV = Market Value / Realized Value
    Percentile = Where current MVRV ranks historically
    """
    df = df.copy()
    
    # MVRV ratio (already in data, but verify)
    df['mvrv'] = df['price'] / df['total_realized_price']
    
    # Historical percentile (expanding window - only uses past data)
    df['mvrv_percentile'] = df['mvrv'].expanding().apply(
        lambda x: (x[:-1] < x.iloc[-1]).sum() / max(len(x[:-1]), 1) * 100 if len(x) > 1 else 50
    )
    
    return df

def calculate_lth_signal(df, window=90):
    """
    Calculate LTH supply change signal
    
    LTH Supply % = Long-term holder coins / Total supply
    Change = % change over window period
    Percentile = Where current change ranks historically
    """
    df = df.copy()
    
    # Calculate LTH supply percentage change
    df['lth_change'] = df['lth_supply_pct'].pct_change(periods=window)
    
    # Historical percentile
    df['lth_percentile'] = df['lth_change'].expanding().apply(
        lambda x: (x[:-1] < x.iloc[-1]).sum() / max(len(x[:-1]), 1) * 100 if len(x) > 1 else 50
    )
    
    return df

def calculate_composite_signal(df):
    """Combine MVRV + LTH into composite percentile"""
    df = df.copy()
    
    # Simple average (equal weight)
    df['composite_percentile'] = (df['mvrv_percentile'] + df['lth_percentile']) / 2
    
    return df

# ==============================================================================
# FORWARD RETURNS
# ==============================================================================

def calculate_forward_returns(df, horizons=[30, 90, 180, 365, 730]):
    """Calculate forward returns at multiple horizons"""
    df = df.copy()
    
    for days in horizons:
        df[f'fwd_return_{days}d'] = (df['price'].shift(-days) / df['price'] - 1) * 100
    
    return df

# ==============================================================================
# POSITION SIZING
# ==============================================================================

def get_position_size(percentile, rules=POSITION_RULES):
    """
    Determine position size based on composite percentile
    
    Returns: Position size (0.0 to 1.0)
    """
    for (low, high), size in rules.items():
        if low <= percentile < high:
            return size
    return 0.10  # Default: very expensive

def calculate_positions(df):
    """Calculate position sizes for entire history"""
    df = df.copy()
    df['position'] = df['composite_percentile'].apply(get_position_size)
    return df

# ==============================================================================
# STRATEGY RETURNS
# ==============================================================================

def calculate_strategy_returns(df):
    """
    Calculate strategy returns using position sizing
    
    Strategy return = position_size × forward_return
    """
    df = df.copy()
    
    # Daily returns
    df['daily_return'] = df['price'].pct_change() * 100
    
    # Strategy returns (position-weighted)
    df['strategy_daily_return'] = df['position'].shift(1) * df['daily_return']
    
    # Buy and hold returns (baseline)
    df['bnh_daily_return'] = df['daily_return']
    
    return df

# ==============================================================================
# PERFORMANCE METRICS
# ==============================================================================

def calculate_sharpe_ratio(returns, periods_per_year=365):
    """
    Calculate annualized Sharpe ratio
    
    Sharpe = (Mean return - Risk-free rate) / Std dev of returns
    Assumes risk-free rate = 0 for crypto
    """
    if len(returns) < 2:
        return np.nan
    
    mean_return = returns.mean() * periods_per_year
    std_return = returns.std() * np.sqrt(periods_per_year)
    
    if std_return == 0:
        return np.nan
    
    sharpe = mean_return / std_return
    return sharpe

def calculate_sortino_ratio(returns, periods_per_year=365):
    """
    Calculate Sortino ratio (penalizes downside volatility only)
    
    Sortino = Mean return / Downside deviation
    """
    if len(returns) < 2:
        return np.nan
    
    mean_return = returns.mean() * periods_per_year
    downside_returns = returns[returns < 0]
    
    if len(downside_returns) == 0:
        return np.nan
    
    downside_std = downside_returns.std() * np.sqrt(periods_per_year)
    
    if downside_std == 0:
        return np.nan
    
    sortino = mean_return / downside_std
    return sortino

def calculate_max_drawdown(cumulative_returns):
    """
    Calculate maximum drawdown
    
    Max DD = Largest peak-to-trough decline
    """
    if len(cumulative_returns) < 2:
        return np.nan
    
    cumulative_returns = (1 + cumulative_returns / 100).cumprod()
    running_max = cumulative_returns.expanding().max()
    drawdown = (cumulative_returns - running_max) / running_max * 100
    max_dd = drawdown.min()
    
    return max_dd

def calculate_calmar_ratio(returns, periods_per_year=365):
    """
    Calculate Calmar ratio
    
    Calmar = Annualized return / |Max drawdown|
    """
    annual_return = returns.mean() * periods_per_year
    max_dd = calculate_max_drawdown(returns)
    
    if max_dd == 0 or np.isnan(max_dd):
        return np.nan
    
    calmar = annual_return / abs(max_dd)
    return calmar

def calculate_win_rate(returns):
    """Calculate percentage of positive return periods"""
    if len(returns) == 0:
        return np.nan
    return (returns > 0).sum() / len(returns) * 100

def calculate_information_coefficient(signal, returns):
    """
    Calculate IC (Spearman correlation between signal and returns)
    
    Measures: How well does signal predict returns?
    """
    valid_data = pd.DataFrame({'signal': signal, 'returns': returns}).dropna()
    
    if len(valid_data) < 30:
        return np.nan, np.nan
    
    ic, pval = spearmanr(valid_data['signal'], valid_data['returns'])
    return ic, pval

def calculate_information_ratio(returns, benchmark_returns):
    """
    Calculate Information Ratio
    
    IR = (Strategy return - Benchmark return) / Tracking error
    """
    active_returns = returns - benchmark_returns
    
    if len(active_returns) < 2:
        return np.nan
    
    mean_active = active_returns.mean() * 365
    tracking_error = active_returns.std() * np.sqrt(365)
    
    if tracking_error == 0:
        return np.nan
    
    ir = mean_active / tracking_error
    return ir

# ==============================================================================
# MAIN ANALYSIS
# ==============================================================================

def run_full_analysis(data_file=DATA_FILE):
    """
    Run complete model analysis with all metrics
    """
    
    print("="*80)
    print("BITCOIN 2-SIGNAL VALUATION MODEL")
    print("MVRV + LTH Supply")
    print("="*80)
    
    # Load data
    print("\n[1/7] Loading data...")
    df = load_data(data_file)
    print(f"✓ Loaded {len(df)} days from {df.index[0].date()} to {df.index[-1].date()}")
    
    # Calculate signals
    print("\n[2/7] Calculating signals...")
    df = calculate_mvrv_signal(df)
    print(f"✓ MVRV signal calculated")
    
    df = calculate_lth_signal(df, window=LTH_CHANGE_WINDOW)
    print(f"✓ LTH signal calculated ({LTH_CHANGE_WINDOW}-day change)")
    
    df = calculate_composite_signal(df)
    print(f"✓ Composite signal calculated")
    
    # Calculate forward returns
    print("\n[3/7] Calculating forward returns...")
    df = calculate_forward_returns(df)
    print(f"✓ Forward returns calculated (30d, 90d, 180d, 365d, 730d)")
    
    # Calculate positions
    print("\n[4/7] Calculating position sizes...")
    df = calculate_positions(df)
    print(f"✓ Position sizing rules applied")
    
    # Calculate strategy returns
    print("\n[5/7] Calculating strategy returns...")
    df = calculate_strategy_returns(df)
    print(f"✓ Strategy returns calculated")
    
    # Information Coefficients
    print("\n[6/7] Calculating Information Coefficients...")
    print("\n" + "="*80)
    print("INFORMATION COEFFICIENTS")
    print("="*80)
    
    horizons = [30, 90, 180, 365, 730]
    
    for signal_name, signal_col in [('MVRV', 'mvrv_percentile'), 
                                      ('LTH', 'lth_percentile'),
                                      ('Composite', 'composite_percentile')]:
        print(f"\n{signal_name} Signal:")
        for horizon in horizons:
            ic, pval = calculate_information_coefficient(
                df[signal_col], 
                df[f'fwd_return_{horizon}d']
            )
            stars = "⭐⭐⭐⭐⭐" if abs(ic) > 0.40 else "⭐⭐⭐⭐" if abs(ic) > 0.30 else "⭐⭐⭐" if abs(ic) > 0.20 else "⭐⭐" if abs(ic) > 0.10 else "⭐" if abs(ic) > 0.05 else ""
            print(f"  {horizon:3d}d: IC = {ic:+.3f} (p={pval:.4f}) {stars}")
    
    # Performance metrics
    print("\n[7/7] Calculating performance metrics...")
    print("\n" + "="*80)
    print("STRATEGY PERFORMANCE METRICS")
    print("="*80)
    
    # Filter to valid strategy returns
    valid_returns = df[['strategy_daily_return', 'bnh_daily_return']].dropna()
    
    # Sharpe ratios
    strat_sharpe = calculate_sharpe_ratio(valid_returns['strategy_daily_return'])
    bnh_sharpe = calculate_sharpe_ratio(valid_returns['bnh_daily_return'])
    
    # Sortino ratios
    strat_sortino = calculate_sortino_ratio(valid_returns['strategy_daily_return'])
    bnh_sortino = calculate_sortino_ratio(valid_returns['bnh_daily_return'])
    
    # Max drawdowns
    strat_max_dd = calculate_max_drawdown(valid_returns['strategy_daily_return'])
    bnh_max_dd = calculate_max_drawdown(valid_returns['bnh_daily_return'])
    
    # Calmar ratios
    strat_calmar = calculate_calmar_ratio(valid_returns['strategy_daily_return'])
    bnh_calmar = calculate_calmar_ratio(valid_returns['bnh_daily_return'])
    
    # Win rates
    strat_win_rate = calculate_win_rate(valid_returns['strategy_daily_return'])
    bnh_win_rate = calculate_win_rate(valid_returns['bnh_daily_return'])
    
    # Information ratio
    info_ratio = calculate_information_ratio(
        valid_returns['strategy_daily_return'],
        valid_returns['bnh_daily_return']
    )
    
    # Annualized returns
    strat_annual_return = valid_returns['strategy_daily_return'].mean() * 365
    bnh_annual_return = valid_returns['bnh_daily_return'].mean() * 365
    
    # Total returns
    strat_total_return = (1 + valid_returns['strategy_daily_return'] / 100).prod() - 1
    bnh_total_return = (1 + valid_returns['bnh_daily_return'] / 100).prod() - 1
    
    print(f"\n{'Metric':<30} {'Strategy':>15} {'Buy & Hold':>15} {'Difference':>15}")
    print("-"*80)
    print(f"{'Annualized Return':<30} {strat_annual_return:>14.2f}% {bnh_annual_return:>14.2f}% {strat_annual_return - bnh_annual_return:>14.2f}%")
    print(f"{'Total Return':<30} {strat_total_return*100:>14.2f}% {bnh_total_return*100:>14.2f}% {(strat_total_return - bnh_total_return)*100:>14.2f}%")
    print(f"{'Sharpe Ratio':<30} {strat_sharpe:>15.3f} {bnh_sharpe:>15.3f} {strat_sharpe - bnh_sharpe:>15.3f}")
    print(f"{'Sortino Ratio':<30} {strat_sortino:>15.3f} {bnh_sortino:>15.3f} {strat_sortino - bnh_sortino:>15.3f}")
    print(f"{'Max Drawdown':<30} {strat_max_dd:>14.2f}% {bnh_max_dd:>14.2f}% {strat_max_dd - bnh_max_dd:>14.2f}%")
    print(f"{'Calmar Ratio':<30} {strat_calmar:>15.3f} {bnh_calmar:>15.3f} {strat_calmar - bnh_calmar:>15.3f}")
    print(f"{'Win Rate':<30} {strat_win_rate:>14.2f}% {bnh_win_rate:>14.2f}% {strat_win_rate - bnh_win_rate:>14.2f}%")
    print(f"{'Information Ratio':<30} {info_ratio:>15.3f} {'N/A':>15} {'N/A':>15}")
    
    # Signal-to-Noise Ratio (IC / IC_std as proxy)
    ic_values = []
    for horizon in horizons:
        ic, _ = calculate_information_coefficient(df['composite_percentile'], df[f'fwd_return_{horizon}d'])
        if not np.isnan(ic):
            ic_values.append(ic)
    
    if len(ic_values) > 0:
        signal_to_noise = np.mean(np.abs(ic_values)) / np.std(ic_values) if np.std(ic_values) > 0 else np.nan
        print(f"{'Signal-to-Noise Ratio':<30} {signal_to_noise:>15.3f} {'N/A':>15} {'N/A':>15}")
    
    # Current state
    print("\n" + "="*80)
    print("CURRENT STATE")
    print("="*80)
    
    latest = df.iloc[-1]
    print(f"\nDate: {df.index[-1].date()}")
    print(f"Price: ${latest['price']:,.2f}")
    print(f"MVRV: {latest['mvrv']:.2f} ({latest['mvrv_percentile']:.0f}th percentile)")
    print(f"LTH Supply: {latest['lth_supply_pct']*100:.1f}% ({latest['lth_percentile']:.0f}th percentile)")
    print(f"Composite: {latest['composite_percentile']:.0f}th percentile")
    print(f"Position Size: {latest['position']*100:.0f}%")
    
    # Recommendation
    comp_pct = latest['composite_percentile']
    if comp_pct < 20:
        action = "STRONG BUY (MAX POSITION)"
    elif comp_pct < 40:
        action = "BUY (75% POSITION)"
    elif comp_pct < 60:
        action = "HOLD (50% POSITION)"
    elif comp_pct < 80:
        action = "REDUCE (25% POSITION)"
    else:
        action = "SELL (10% POSITION)"
    
    print(f"\n→ SIGNAL: {action}")
    
    print("\n" + "="*80)
    
    return df

# ==============================================================================
# RUN ANALYSIS
# ==============================================================================

if __name__ == "__main__":
    df = run_full_analysis()
    
    # Save results
    output_file = 'model_results_complete.csv'
    df.to_csv(output_file)
    print(f"\n✓ Full results saved to: {output_file}")
    print(f"  Rows: {len(df)}")
    print(f"  Columns: {len(df.columns)}")
