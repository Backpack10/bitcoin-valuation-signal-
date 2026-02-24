"""
Bitcoin Mining Floor Model
Hash Ribbons + Production Cost Floor

Combines:
1. Hash Ribbons (miner capitulation signal)
2. Estimated production cost floor
3. Integration with existing 3-signal model
"""

import pandas as pd
import numpy as np
from scipy.stats import spearmanr
import warnings
warnings.filterwarnings('ignore')

print("="*80)
print("BITCOIN MINING FLOOR MODEL")
print("Hash Ribbons + Production Cost Analysis")
print("="*80)

# ==============================================================================
# LOAD DATA
# ==============================================================================

print("\n[1/6] Loading data...")
df = pd.read_csv('bitcoin_data_small.csv', parse_dates=['date'])
df = df.set_index('date').sort_index()
print(f"✓ Loaded {len(df)} days from {df.index[0].date()} to {df.index[-1].date()}")

# ==============================================================================
# HASH RIBBONS SIGNAL
# ==============================================================================

print("\n[2/6] Calculating Hash Ribbons...")

# 30-day and 60-day moving averages of hashrate
df['hash_ma30'] = df['hashrate'].rolling(30).mean()
df['hash_ma60'] = df['hashrate'].rolling(60).mean()

# Hash Ribbon spread (MA30 - MA60)
df['hash_ribbon_spread'] = df['hash_ma30'] - df['hash_ma60']

# Capitulation signal: When MA30 < MA60 (negative spread)
df['hash_capitulation'] = (df['hash_ribbon_spread'] < 0).astype(int)

# Recovery signal: When MA30 crosses above MA60 (spread goes from negative to positive)
df['hash_recovery'] = (
    (df['hash_ribbon_spread'] > 0) & 
    (df['hash_ribbon_spread'].shift(1) < 0)
).astype(int)

print("✓ Hash Ribbons calculated")
print(f"  Capitulation periods: {df['hash_capitulation'].sum()} days ({df['hash_capitulation'].sum()/len(df)*100:.1f}%)")
print(f"  Recovery signals: {df['hash_recovery'].sum()} times")

# ==============================================================================
# PRODUCTION COST MODEL
# ==============================================================================

print("\n[3/6] Estimating production cost floor...")

# Bitcoin halving schedule (block reward over time)
def get_block_subsidy(date):
    """Returns block subsidy based on halving schedule"""
    # Halvings: Nov 2012 (25), Jul 2016 (12.5), May 2020 (6.25), Apr 2024 (3.125)
    if date < pd.Timestamp('2012-11-28'):
        return 50.0
    elif date < pd.Timestamp('2016-07-09'):
        return 25.0
    elif date < pd.Timestamp('2020-05-11'):
        return 12.5
    elif date < pd.Timestamp('2024-04-20'):
        return 6.25
    else:
        return 3.125

df['block_subsidy'] = df.index.map(get_block_subsidy)

# Production cost estimation — Cambridge CBECI methodology
ELECTRICITY_COST_KWH = 0.05  # $0.05/kWh (Cambridge lower-bound assumption)

# Cambridge-style time-varying efficiency (J/TH)
# Tracks hardware generations per CBECI hardware assumptions
def get_asic_efficiency(date):
    """Network average efficiency in J/TH by hardware generation (CBECI-style)"""
    if date < pd.Timestamp('2013-01-01'):
        return 5000.0   # GPU / early ASIC era
    elif date < pd.Timestamp('2014-01-01'):
        return 1000.0   # Avalon, BFL first-gen ASICs
    elif date < pd.Timestamp('2015-01-01'):
        return 500.0    # AntMiner S1-S3
    elif date < pd.Timestamp('2016-01-01'):
        return 350.0    # AntMiner S5
    elif date < pd.Timestamp('2017-01-01'):
        return 200.0    # AntMiner S7
    elif date < pd.Timestamp('2018-01-01'):
        return 120.0    # AntMiner S9 era
    elif date < pd.Timestamp('2019-01-01'):
        return 80.0     # S9 + newer entrants
    elif date < pd.Timestamp('2020-01-01'):
        return 60.0     # S15 / M20
    elif date < pd.Timestamp('2021-01-01'):
        return 45.0     # S17 / T17
    elif date < pd.Timestamp('2022-01-01'):
        return 38.0     # S19 Pro
    elif date < pd.Timestamp('2023-01-01'):
        return 32.0     # S19 XP / M50
    elif date < pd.Timestamp('2024-01-01'):
        return 28.0     # S19 XP / M50S
    elif date < pd.Timestamp('2025-01-01'):
        return 24.0     # S21 / M60S
    else:
        return 21.0     # S21 Pro / M66S (next-gen)

df['asic_efficiency_j_th'] = df.index.map(get_asic_efficiency)

# Cambridge CBECI formula (electricity cost only — the true production floor):
# Power (W)             = hashrate_EH × 1e18 H/s × efficiency_J_per_TH / 1e12 J/H
#                       = hashrate_EH × efficiency_J_per_TH × 1e6
# Energy per block (kWh)= Power × 600 s / 3,600,000 J/kWh
#                       = hashrate_EH × efficiency_J_per_TH × 1e6 × 600 / 3.6e6
#                       = hashrate_EH × efficiency_J_per_TH × 166.67
# Cost per BTC ($)      = energy_per_block × electricity_price / block_subsidy

df['production_cost_estimate'] = (
    df['hashrate'] * df['asic_efficiency_j_th'] * 166.67 *
    ELECTRICITY_COST_KWH / df['block_subsidy']
)

# Clean up early period (production cost can't be negative or absurdly low)
df['production_cost_estimate'] = df['production_cost_estimate'].clip(lower=100)

print("✓ Production cost estimated")
print(f"  Current estimated cost: ${df['production_cost_estimate'].iloc[-1]:,.0f}")
print(f"  Current price: ${df['price'].iloc[-1]:,.0f}")
print(f"  Price/Cost ratio: {df['price'].iloc[-1] / df['production_cost_estimate'].iloc[-1]:.2f}x")

# ==============================================================================
# PRICE TO PRODUCTION COST RATIO
# ==============================================================================

print("\n[4/6] Calculating price-to-cost metrics...")

# Price to production cost ratio
df['price_to_cost'] = df['price'] / df['production_cost_estimate']

# Historical percentile of price/cost ratio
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

df['price_to_cost_percentile'] = expanding_percentile(df['price_to_cost'])

print("✓ Price-to-cost metrics calculated")

# ==============================================================================
# FORWARD RETURNS FOR IC TESTING
# ==============================================================================

print("\n[5/6] Calculating forward returns...")
horizons = [30, 90, 180, 365, 730]

for days in horizons:
    df[f'return_{days}d'] = (df['price'].shift(-days) / df['price'] - 1) * 100

print("✓ Forward returns calculated")

# ==============================================================================
# INFORMATION COEFFICIENT ANALYSIS
# ==============================================================================

print("\n[6/6] Testing predictive power...")

def calc_ic(signal, returns):
    valid = pd.DataFrame({'signal': signal, 'returns': returns}).dropna()
    if len(valid) < 30:
        return np.nan, np.nan
    ic, pval = spearmanr(valid['signal'], valid['returns'])
    return ic, pval

print("\n" + "="*80)
print("INFORMATION COEFFICIENTS - MINING SIGNALS")
print("="*80)

signals = {
    'Hash Ribbon Spread': 'hash_ribbon_spread',
    'Price/Cost Ratio': 'price_to_cost_percentile',
}

print(f"\n{'Signal':<25} {'30d':>8} {'90d':>8} {'180d':>8} {'365d':>8} {'730d':>8}")
print("-"*80)

for name, col in signals.items():
    ics = []
    for h in horizons:
        ic, pval = calc_ic(df[col], df[f'return_{h}d'])
        ics.append(ic)
    
    print(f"{name:<25} {ics[0]:>+7.3f} {ics[1]:>+7.3f} {ics[2]:>+7.3f} {ics[3]:>+7.3f} {ics[4]:>+7.3f}")

# ==============================================================================
# HISTORICAL CAPITULATION EVENTS
# ==============================================================================

print("\n" + "="*80)
print("HASH RIBBON CAPITULATION EVENTS")
print("="*80)

# Find hash ribbon recovery signals (buy signals)
recoveries = df[df['hash_recovery'] == 1].copy()

if len(recoveries) > 0:
    print(f"\nFound {len(recoveries)} miner capitulation recovery signals:")
    print(f"\n{'Date':<12} {'Price':<12} {'30d Return':>12} {'180d Return':>12} {'365d Return':>12}")
    print("-"*80)
    
    for idx in recoveries.index:
        date_str = idx.strftime('%Y-%m-%d')
        price = df.loc[idx, 'price']
        ret_30 = df.loc[idx, 'return_30d'] if pd.notna(df.loc[idx, 'return_30d']) else np.nan
        ret_180 = df.loc[idx, 'return_180d'] if pd.notna(df.loc[idx, 'return_180d']) else np.nan
        ret_365 = df.loc[idx, 'return_365d'] if pd.notna(df.loc[idx, 'return_365d']) else np.nan
        
        print(f"{date_str:<12} ${price:>10,.0f} {ret_30:>11.1f}% {ret_180:>11.1f}% {ret_365:>11.1f}%")
    
    # Calculate average returns after recovery signals
    avg_returns = []
    for h in [30, 90, 180, 365]:
        avg_ret = recoveries[f'return_{h}d'].mean()
        avg_returns.append(avg_ret)
    
    print("\n" + "-"*80)
    print(f"Average returns after capitulation recovery:")
    print(f"  30d: {avg_returns[0]:+.1f}%")
    print(f"  90d: {avg_returns[1]:+.1f}%")
    print(f"  180d: {avg_returns[2]:+.1f}%")
    print(f"  365d: {avg_returns[3]:+.1f}%")
else:
    print("\nNo clear capitulation recovery signals in dataset")

# ==============================================================================
# CURRENT STATE
# ==============================================================================

print("\n" + "="*80)
print("CURRENT MINING STATE (Feb 16, 2026)")
print("="*80)

latest = df.iloc[-1]

print(f"\nHashrate:")
print(f"  Current: {latest['hashrate']:.2f} EH/s")
print(f"  MA30: {latest['hash_ma30']:.2f} EH/s")
print(f"  MA60: {latest['hash_ma60']:.2f} EH/s")
print(f"  Ribbon spread: {latest['hash_ribbon_spread']:+.2f} EH/s")

if latest['hash_capitulation'] == 1:
    print(f"  → Status: CAPITULATION (miners shutting down)")
elif latest['hash_recovery'] == 1:
    print(f"  → Status: RECOVERY (buy signal!)")
else:
    if latest['hash_ribbon_spread'] > 0:
        print(f"  → Status: HEALTHY (hashrate growing)")
    else:
        print(f"  → Status: STRESS (hashrate declining)")

print(f"\nProduction Cost:")
print(f"  Estimated cost: ${latest['production_cost_estimate']:,.0f}")
print(f"  Current price: ${latest['price']:,.0f}")
print(f"  Price/Cost: {latest['price_to_cost']:.2f}x")
print(f"  Price/Cost percentile: {latest['price_to_cost_percentile']:.0f}th")

if latest['price_to_cost'] < 1.2:
    print(f"  → Trading near production cost (capitulation zone)")
elif latest['price_to_cost'] < 2.0:
    print(f"  → Trading at reasonable premium to cost")
elif latest['price_to_cost'] < 3.0:
    print(f"  → Trading at high premium (expensive for miners)")
else:
    print(f"  → Trading at extreme premium (mania zone)")

# ==============================================================================
# SAVE RESULTS
# ==============================================================================

output_file = 'mining_floor_model_results.csv'
df.to_csv(output_file)
print(f"\n✓ Results saved to: {output_file}")

print("\n" + "="*80)
print("ANALYSIS COMPLETE")
print("="*80)