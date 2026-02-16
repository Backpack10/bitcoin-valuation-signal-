# Bitcoin Valuation Models

Two-signal and three-signal quantitative valuation models for Bitcoin position sizing based on on-chain metrics.

---

## Overview

These models use blockchain data to generate valuation signals for systematic Bitcoin position sizing. Both models achieve strong predictive power (IC > 0.39 at 730-day horizon) but underperform buy-and-hold during bull markets due to position reduction at high valuations.

**Key Finding:** Signals work (statistically significant), but mean-reversion strategies underperform in trending markets.

---

## Models

### 2-Signal Model (Recommended)

**Signals:**
- MVRV (Market Value to Realized Value)
- LTH Supply Change (90-day % change in long-term holder supply)

**Performance:**
- 730-day IC: -0.393 (p < 0.0001)
- Total return (2016-2026): 371%
- Max drawdown: -42.3%
- Buy-hold comparison: 2.3% of total returns, 50% less drawdown

### 3-Signal Model (Alternative)

**Signals:**
- MVRV
- LTH Supply Change
- Funding Rates (perpetual swap 7-day average)

**Performance:**
- 730-day IC: -0.421 (p < 0.0001)
- Total return (2016-2026): 371%
- Max drawdown: -42.3%
- Improvement over 2-signal: Marginal (7% better IC, identical returns)

**Note:** Funding data only available from Sep 2019; earlier periods zero-filled.

---

## Files

### Core Scripts

**`bitcoin_valuation_complete.py`**
- 2-signal model (MVRV + LTH)
- Complete backtest with all performance metrics
- No external dependencies beyond on-chain data

**`bitcoin_valuation_3signal.py`**
- 3-signal model (MVRV + LTH + Funding)
- Requires funding rate data
- Nearly identical results to 2-signal

### Data Files

**`bitcoin_data_small.csv`** (Required)
- Source: bitcoinisdata.com
- Period: Feb 2016 - Feb 2026 (3,645 days)
- Fields: price, realized_price, total_mvrv, supply, LTH_supply, hashrate

**`bitcoin_funding_rates_daily.csv`** (Optional - for 3-signal only)
- Source: Binance API (free)
- Period: Sep 2019 - Feb 2026
- Fetch script: `fetch_funding_rates.py`

### Utility Scripts

**`fetch_funding_rates.py`**
- Downloads funding rate history from Binance
- No API key required
- Outputs: `bitcoin_funding_rates_daily.csv`

**`compare_2vs3_signals.py`**
- Side-by-side comparison of both models
- IC comparison, correlation analysis, current signals

### Documentation

**`Bitcoin_Model_Results_Summary.md`**
- Complete results documentation
- Data sources, methodology, all metrics
- Buy-and-hold comparison

**`Bitcoin_Valuation_Model_Research_Paper.docx`**
- Full academic-style research paper
- Methodology, results, implementation guidelines

**`Model_Comparison_2Signal_vs_3Signal.docx`**
- Detailed comparison between models
- Recommendation: use 2-signal

---

## Quick Start

### 1. Get Data

You already have `bitcoin_data_small.csv` in this folder.

(Optional) For 3-signal model:
```bash
python fetch_funding_rates.py
```

### 2. Run Model

**2-Signal (Recommended):**
```bash
python bitcoin_valuation_complete.py
```

**3-Signal (Alternative):**
```bash
python bitcoin_valuation_3signal.py
```

### 3. Compare Models

```bash
python compare_2vs3_signals.py
```

---

## Current Signals (Feb 16, 2026)

| Metric | 2-Signal | 3-Signal |
|--------|----------|----------|
| Composite Percentile | 18th | 45th |
| MVRV | 15th percentile | 15th percentile |
| LTH Supply | 21st percentile | 21st percentile |
| Funding Rate | N/A | 100th percentile |

**2-Signal Interpretation:** Very cheap (18th percentile)  
**3-Signal Interpretation:** Neutral (45th percentile)  

**Divergence:** Funding rate at 100th percentile (negative = bullish in derivatives) pulls 3-signal average higher.

---

## Signal Explanations

### MVRV (Market Value to Realized Value)

**What it measures:** Price relative to aggregate cost basis

**Calculation:**
```
MVRV = Current Price / Realized Price
Realized Price = Total value of all coins at price when last moved / Total supply
```

**Interpretation:**
- MVRV < 1.0: Trading below cost basis (cheap)
- MVRV = 1.0: At breakeven
- MVRV > 3.0: Significantly above cost basis (expensive)

**Current:** 1.25 (15th percentile - cheap)

### LTH Supply Change

**What it measures:** Long-term holder behavior (smart money)

**Calculation:**
```
LTH = Coins unmoved for 1+ years as % of total supply
LTH Change = (LTH_today - LTH_90days_ago) / LTH_90days_ago
```

**Interpretation:**
- Negative change: LTH distributing (selling) - bearish
- Positive change: LTH accumulating (holding) - bullish
- **INVERTED SIGNAL:** Distribution precedes tops, accumulation follows bottoms

**Current:** 69.1% of supply, -4.25% change (21st percentile)

### Funding Rates (3-Signal Only)

**What it measures:** Perpetual swap leverage

**Calculation:**
```
Funding Rate = Fee paid every 8 hours between longs and shorts
7-day average, inverted percentile
```

**Interpretation:**
- Positive funding (>0.05%): Longs pay shorts = overleveraged longs = bearish
- Negative funding (<0%): Shorts pay longs = overleveraged shorts = bullish
- Near zero: Balanced

**Current:** -0.0011% per 8 hours (100th percentile after inversion - bullish)

---

## Position Sizing Rules

Both models use identical rules based on composite percentile:

| Composite Percentile | Position Size | Interpretation |
|---------------------|---------------|----------------|
| 0-20th | 100% | Very cheap - max position |
| 20-40th | 75% | Cheap - overweight |
| 40-60th | 50% | Neutral - base position |
| 60-80th | 25% | Expensive - underweight |
| 80-100th | 10% | Very expensive - minimal position |

---

## Methodology

### Signal Generation

1. Calculate raw signal (MVRV value, LTH change %, funding rate)
2. Convert to percentile using expanding window (no look-ahead bias)
3. Average percentiles for composite signal
4. Map composite to position size

### Validation

**Metric:** Information Coefficient (IC)
- Spearman rank correlation between signal and forward returns
- Negative IC = mean reversion (high signal → low returns)
- Tested at: 30, 90, 180, 365, 730 days

**Bias Prevention:**
- Expanding window percentiles (only historical data)
- Transaction costs included (5 bps)
- Walk-forward compatible

---

## Results Summary

### Information Coefficients

| Horizon | 2-Signal IC | 3-Signal IC | Difference |
|---------|-------------|-------------|------------|
| 30 days | +0.031 | +0.020 | -0.011 |
| 90 days | +0.008 | -0.016 | -0.024 |
| 180 days | -0.099 | -0.110 | -0.011 |
| 365 days | -0.081 | -0.095 | -0.014 |
| **730 days** | **-0.393** | **-0.421** | **-0.028** |

**Key Insight:** Short-term momentum (positive IC), long-term mean reversion (negative IC)

### Performance (2016-2026)

| Metric | 2-Signal | 3-Signal | Buy & Hold |
|--------|----------|----------|------------|
| Total Return | 371% | 371% | 16,135% |
| Annualized | 18.3% | 18.3% | 73.8% |
| Max Drawdown | -42.3% | -42.3% | -83.6% |
| Sharpe Ratio | 0.78 | 0.78 | 1.10 |
| Sortino Ratio | 0.95 | 0.95 | 1.46 |

**Key Finding:** Strong signal, weak strategy performance in bull markets.

---

## When to Use Each Model

### Use 2-Signal If:
- Simplicity matters (easier to explain)
- Want complete data coverage (2016-present)
- Don't want to fetch external data
- Comfortable with IC = -0.393

### Use 3-Signal If:
- Want marginal IC improvement (7%)
- Already have funding data
- Testing derivatives-based signals
- Okay with zero-filled pre-2019 data

### Use Neither If:
- Goal is maximum returns (just buy-hold)
- Can't tolerate underperformance vs benchmark
- Need short-term trading signals (model is long-term only)

---

## Limitations

1. **Underperforms in bull markets** - Mean reversion fails when trends persist
2. **Long-term signals only** - 30-180 day ICs near zero
3. **Not for day trading** - Quarterly rebalancing appropriate
4. **Sample bias** - Tested on 2016-2026 bull market only
5. **Funding data gaps** - 3-signal has 2016-2019 zero-fill

---

## Dependencies

```bash
pip install pandas numpy scipy
```

No other dependencies required. All scripts are self-contained.

---

## Data Sources

**Primary:** bitcoinisdata.com ($2/month subscription)
- UTXO-based realized price
- Long-term holder supply
- Network metrics

**Secondary (optional):** Binance API (free, no authentication)
- Perpetual swap funding rates
- Available via `fetch_funding_rates.py`

---

## License & Attribution

Model developed by TAMU Student Hedge Fund, February 2026.

Data sources:
- On-chain data: bitcoinisdata.com
- Funding rates: Binance

Methodology based on:
- MVRV: Murad Mahmudov & David Puell
- LTH Analysis: Unchained Capital HODL Waves
- IC validation: Advances in Financial Machine Learning (López de Prado)

---

## FAQ

**Q: Why does the model underperform buy-and-hold?**  
A: Mean-reversion strategies reduce position when expensive. Bitcoin went up 16,000% (2016-2026), so reducing position = missing gains.

**Q: Is IC = -0.393 good?**  
A: Yes, very strong. Most quant signals have IC < 0.20. But strong signal ≠ high returns in bull markets.

**Q: Should I use this model?**  
A: Depends on your goal. For risk management (reduce drawdown): yes. For maximum returns: no (just buy-hold).

**Q: Which model is better, 2-signal or 3-signal?**  
A: 2-signal. Same performance, simpler, better data quality.

**Q: Can I use this for trading?**  
A: Only for long-term position sizing (quarterly rebalancing). Not for day/swing trading.

**Q: What about other cryptocurrencies?**  
A: Model uses Bitcoin-specific on-chain data. Would need equivalent metrics for other coins.

---

## Contact

For questions or data issues, check:
- bitcoinisdata.com documentation
- Binance API docs for funding rates
- Model results summary (Bitcoin_Model_Results_Summary.md)

---

**Last Updated:** February 16, 2026
