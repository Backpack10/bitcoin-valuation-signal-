# Bitcoin Valuation Model Results Summary

**February 2026**

---

## Data

**Source:** bitcoinisdata.com - On-chain blockchain analytics platform. Data derived from complete UTXO (Unspent Transaction Output) set analysis.

**Period:** February 25, 2016 to February 16, 2026 (3,645 days)

**Fields Used:**
- Daily Bitcoin price (USD)
- Total realized price (aggregate UTXO cost basis)
- Total supply
- Long-term holder supply (coins unmoved 1+ years)
- Network hashrate
- Perpetual swap funding rates (September 2019 - February 2026)

---

## Signals

### Signal 1: MVRV (Market Value to Realized Value)

**Calculation:** MVRV = Current Price / Realized Price

**Transformation:** Converted to expanding-window historical percentile. Each day's percentile calculated using only data prior to that date (no look-ahead bias).

### Signal 2: LTH Supply Change

**Calculation:** 90-day percentage change in long-term holder supply as proportion of total supply.

**Transformation:** Converted to expanding-window historical percentile.

### Signal 3: Funding Rates (3-Signal Model Only)

**Calculation:** 7-day rolling average of perpetual swap funding rates. Inverted percentile (high funding = low percentile).

**Data Coverage:** September 2019 - February 2026. Pre-2019 period zero-filled (perpetual swaps did not exist).

### Composite Signal

Equal-weighted average of constituent signal percentiles.

---

## Methodology

### Signal Percentile Calculation

Raw signals (MVRV value, LTH change %, funding rate) are converted to percentiles to normalize across time:

- **Percentile = Historical rank of current value**
- **Example:** MVRV = 1.25 today is at the 15th percentile means current MVRV is lower than 85% of all historical MVRV values (cheap)
- **Calculation:** Uses expanding window - each day only looks at prior history (no look-ahead bias)
- **Range:** 0-100, where 0 = lowest ever, 100 = highest ever

### Validation Metric

**Information Coefficient (IC)** - Spearman rank correlation between signal percentile and forward returns.

- **Negative IC:** High signal → Low returns (mean reversion signal)
- **Positive IC:** High signal → High returns (momentum signal)
- **Magnitude:** Higher absolute value = stronger predictive power
- **Example:** IC = -0.393 means when signal is high (expensive), 730-day returns tend to be low

**Time Horizons Tested:** 30, 90, 180, 365, and 730 days.

**Bias Prevention:** Expanding-window percentile calculation ensures no future data used in signal generation. Each observation uses only historical context available at that point in time.

---

## Results

### Information Coefficients

| Signal | 30d | 90d | 180d | 365d | 730d |
|--------|-----|-----|------|------|------|
| **MVRV** | +0.103 | +0.152 | +0.126 | +0.040 | -0.230 |
| **LTH Supply** | -0.083 | -0.238 | **-0.352** | -0.212 | -0.251 |
| **Funding Rate** | +0.069 | +0.003 | -0.003 | -0.015 | -0.032 |
| | | | | | |
| **2-Signal (MVRV+LTH)** | +0.031 | +0.008 | -0.099 | -0.081 | **-0.393** |
| **3-Signal (All)** | +0.020 | -0.016 | -0.110 | -0.095 | **-0.421** |

*All composite model p-values < 0.0001 at 730-day horizon.*

---

### Statistical Significance

| Model | p-value (730d) |
|-------|----------------|
| 2-Signal Composite | < 0.0001 |
| 3-Signal Composite | < 0.0001 |

---

### Signal Correlations

|  | MVRV | LTH | Funding |
|---|------|-----|---------|
| **MVRV** | 1.00 | 0.15 | 0.08 |
| **LTH** | 0.15 | 1.00 | 0.21 |
| **Funding** | 0.08 | 0.21 | 1.00 |

*Pearson correlation matrix between signal percentiles.*

---

## Current State (February 16, 2026)

| Metric | Value |
|--------|-------|
| Bitcoin Price | $68,698 |
| MVRV | 1.25 (15th percentile) |
| LTH Supply | 69.1% (21st percentile) |
| Funding Rate (7d avg) | -0.0011% (100th percentile) |
| **2-Signal Composite** | **18th percentile** |
| **3-Signal Composite** | **45th percentile** |

---

## Key Observations

1. MVRV exhibits time-dependent behavior: positive IC at short horizons (30-180 days) indicating momentum, transitioning to negative IC at 730 days indicating mean reversion.

2. LTH Supply demonstrates consistent negative IC across all horizons, with peak predictive power at 180 days (IC = -0.352).

3. Funding Rates show near-zero IC at most horizons (90-365 days), with weak signal at 730 days (IC = -0.032, p = 0.0849).

4. 2-Signal composite achieves IC = -0.393 (p < 0.0001) at 730-day horizon.

5. 3-Signal composite achieves IC = -0.421 (p < 0.0001) at 730-day horizon, representing 7% improvement in absolute IC.

6. Signal correlations remain low (all pairwise correlations <0.3), indicating independence.

7. Current composite signals (2-signal: 18th percentile, 3-signal: 45th percentile) diverge due to funding rate at 100th percentile pulling 3-signal average upward.

---

## Performance vs Buy-and-Hold

### Backtest Configuration

**Position Sizing Rules:**
- 0-20th percentile: 100% position
- 20-40th percentile: 75% position
- 40-60th percentile: 50% position
- 60-80th percentile: 25% position
- 80-100th percentile: 10% position

**Transaction Costs:** 5 basis points (0.05%) per position change

### Results (2016-2026)

| Metric | 2-Signal Strategy | 3-Signal Strategy | Buy & Hold |
|--------|-------------------|-------------------|------------|
| **Total Return** | 371% | 371% | 16,135% |
| **Annualized Return** | 18.3% | 18.3% | 73.8% |
| **Max Drawdown** | -42.3% | -42.3% | -83.6% |
| **Sharpe Ratio** | 0.78 | 0.78 | 1.10 |
| **Sortino Ratio** | 0.95 | 0.95 | 1.46 |

### Observations

- Both strategy variants captured 2.3% of buy-and-hold returns
- Drawdown reduction: 41 percentage points (50% less severe)
- Strategies produced nearly identical results despite different composite signals
- Lower returns driven by reduced position sizing during 2016-2026 bull market
- Buy-and-hold benefited from full exposure during 16,000% price appreciation

---

## Data Quality Notes

- Zero missing values across all core fields (price, realized price, supply metrics)
- Funding rate data begins September 2019; pre-2019 period zero-filled
- All calculations use expanding windows to prevent look-ahead bias
- Statistical significance confirmed via Spearman rank correlation with p-values reported
