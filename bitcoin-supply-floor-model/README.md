# Bitcoin Supply Floor Model - Michael Terrazas

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
<!-- Note: data_fetcher.py uses X | None union syntax requiring Python 3.10+.
     Validation scripts (validate_model.py, robustness_tests.py) work on Python 3.9+. -->
![License](https://img.shields.io/badge/license-MIT-green)
![Status](https://img.shields.io/badge/status-research-orange)

A quantitative Bitcoin position-sizing model based on supply economics.
Stays fully invested at all times. Only adds overweight exposure when
on-chain signals indicate price is trading near or below production cost.

> **Thesis:** Bitcoin has no intrinsic value — price is determined by
> supply and demand dynamics. When sellers are exhausted (supply floor),
> forward returns are historically elevated. The model exploits this
> asymmetry without ever reducing below 100% exposure.

---

## Performance Summary

| Period | Buy & Hold | Strategy | Difference |
|--------|-----------|---------|------------|
| **In-sample** (2016–2021) | 11,053% | **11,958%** | +905pp |
| **Out-of-sample** (2022–2026) | 43% | **43%** | ~0pp |
| **Full period** (2016–2026) | 15,895% | **17,193%** | +1,298pp |
| Sharpe (full) | 1.09 | **1.10** | +0.01 |
| Max Drawdown | -83.6% | **-83.6%** | 0pp |
| Calmar Ratio | 190 | **206** | +16 |

*Beats buy-and-hold over the full period and in-sample. OOS alpha is near-zero as of March 2026 — the last signal fired Sep 2023; gains from that signal have been eroded by the 2025–2026 drawdown.*

> **Note (Mar 2026):** Three bugs were fixed during robustness validation (bfill look-ahead,
> tied-value percentile, PU normalization). Numbers reflect post-fix code on current data
> through March 31, 2026. See the Robustness section below for full details.

---

## Quick Start

```bash
# 1. Clone and install
git clone <your-repo-url>
cd bitcoin-supply-floor-model
pip install -r requirements.txt

# 2. Configure credentials
cp .env.example .env
# edit .env and add your bitcoinisdata.com API key

# 3. Run live monitor
python src/live_monitor.py

# 4. Update data and re-run
python src/live_monitor.py --update
```

---

## Current Recommendation  *(as of March 31, 2026)*

```bash
python src/live_monitor.py   # run to see current signal
```

```
BTC Price:      $67,681
PU Ratio:       51,104    84.9th percentile
Price/Cost:       3.09    61.5th percentile
SPI composite:            73.2th percentile
Zone:           NEUTRAL  (no overweight signal)

POSITION:       100%
Next rebalance: June 30, 2026  (91 days away)
```

Price would need to fall to approximately **$43,865** (−35%) for the
110% overweight trigger to fire at the June rebalance.

---

## Model Explanation

### Why supply-only?

The model was originally built with both a buy signal (supply floor) and
a sell/reduce signal (demand ceiling). Validation showed:

- **Supply floor periods**: +159% annualised BTC returns → signals work
- **Demand ceiling periods**: +532% annualised BTC returns → reductions were costly

The demand signals (profit intensity, fear/greed) have near-zero 30-day
information coefficients. They are valid at 730-day horizons but cause
harmful churn at shorter rebalancing frequencies. Removing them improved
total returns from ~10,000% to ~21,000%.

### Validated Signals

| Signal | Horizon | OOS IC (computed) | Source |
|--------|---------|--------|--------|
| `price_cost_ratio` | 730 days | **-0.822** | Hashrate-based mining cost |
| `pu_ratio` | 730 days | **-0.711** | Liu & Zhang (2023) |
| `SPI composite` | 730 days | **-0.792** | Weighted average of above |

*Negative IC = high signal → lower future returns. Low signal → buy.*
*All ICs are statistically significant (p < 0.0001, N = 766 OOS observations).*

### Position Sizing Rules

```
Supply Pressure Index (SPI) Percentile → Position

SPI < 10th pct  →  140%   Extreme supply floor (miner capitulation)
SPI < 20th pct  →  120%   Supply floor (price near production cost)
SPI < 40th pct  →  110%   Mild supply floor (modestly cheap)
else            →  100%   Neutral (stay fully invested, never reduce)
```

### Rebalancing

Position is reviewed **quarterly** — last trading day of March, June,
September, and December. Between rebalances, position is held unchanged.
This matches the ~730-day signal horizon and eliminates daily noise.

Over 9 years: **41 total rebalances**, average transaction cost drag: **0.12%**.

### Signal Construction

**Price/Cost Ratio** — Mining cost is estimated by integrating hashrate
changes from inception:

```
cost[t] = cost[t-1] × (hashrate[t] / hashrate[t-1]) ^ 0.7
price_cost_ratio = price / cost
```

The 0.7 exponent reflects miner efficiency gains (cost doesn't scale 1:1
with hashrate). No look-ahead bias — anchors to the first observed price.

**PU Ratio** — Price-to-Utility ratio (Liu & Zhang 2023):

```
staking_ratio  = LTH_supply (>1yr) / total_supply
velocity_proxy = 30-day rate of change in staking ratio
dilution_rate  = annual block reward inflation
utility        = f(staking_ratio, velocity, dilution)
pu_ratio       = price / utility
```

**SPI** — Equal-weighted composite of expanding percentile ranks:

```
SPI = pu_ratio_percentile × 0.50 + price_cost_percentile × 0.50
```

All percentile ranks are computed using an expanding window (each point
ranked only against its own prior history — no look-ahead bias).

---

## Historical Overweight Periods

The model fired **6 overweight signals** over 9 years:

| Quarter-End | SPI | Position | Next 90d BTC |
|-------------|-----|----------|-------------|
| Mar 2016 | 21st pct | 110% | +53% |
| Sep 2016 | 36th pct | 110% | +47% |
| Dec 2018 | 30th pct | 110% | +10% |
| Mar 2020 | 37th pct | 110% | +41% |
| Dec 2022 | 24th pct | 110% | +58% |
| Sep 2023 | 39th pct | 110% | +47% |

All 6 historical overweight periods had positive 90-day forward returns.

---

## Data Sources

- **On-chain data**: [bitcoinisdata.com](https://bitcoinisdata.com) (paid API)
  - Columns: MVRV, SOPR, LTH supply, hashrate, realized cap, profit metrics
- **PU Ratio**: Computed on-the-fly by `signal_calculator.py` using expanding means (no look-ahead).
  - Pre-computed cache at `data/pu_ratio_model_results.csv` is used by `live_monitor.py` for speed,
    but the cache must be regenerated if the computation logic changes.

---

## Installation

```bash
pip install -r requirements.txt
```

**Requirements:**
- `pandas >= 2.0`
- `numpy >= 1.24`
- `scipy >= 1.10`
- `requests >= 2.31`
- `python-dotenv >= 1.0`
- `matplotlib >= 3.7`
- `seaborn >= 0.12`

---

## Usage

### Live monitor (CLI)

```bash
python src/live_monitor.py             # use cached local data
python src/live_monitor.py --update    # fetch new data first
```

### Python API

```python
from src.signal_calculator import build_signals
from src.live_monitor import get_recommendation
from src.backtest import run_backtest, print_results
from src.data_fetcher import load_data

# Get current recommendation
rec = get_recommendation()
print(f"Position: {rec['position_pct']}")
print(f"SPI:      {rec['spi_pct']:.1f}th percentile")
print(f"Next rebalance: {rec['next_rebalance']}")

# Run full backtest
df  = load_data("data/bitcoin_with_demand_signals.csv")
df  = build_signals(df)
res = run_backtest(df)
print_results(res)
```

### Update data

```python
from src.data_fetcher import update_local_csv
update_local_csv("data/bitcoin_with_demand_signals.csv")
```

---

## Project Structure

```
bitcoin-supply-floor-model/
├── README.md
├── .env                    # credentials (not committed)
├── .env.example            # template
├── .gitignore
├── requirements.txt
├── setup.sh                # one-command install
├── data/
│   ├── bitcoin_with_demand_signals.csv   # main on-chain dataset
│   ├── bitcoin_full_data.csv             # extended historical data
│   ├── pu_ratio_model_results.csv        # pre-computed PU ratio
│   ├── model_results.csv                 # backtest output
│   └── supply_floor_backtest.csv         # performance metrics
├── src/
│   ├── __init__.py
│   ├── data_fetcher.py       # API fetch and CSV update
│   ├── signal_calculator.py  # SPI, PU ratio, price/cost computation
│   ├── backtest.py           # quarterly rebalancing and performance stats
│   ├── live_monitor.py       # current-state dashboard
│   ├── validate_model.py     # Phase 1: look-ahead, unit tests, data quality
│   └── robustness_tests.py   # Phase 2/3: sensitivity, walk-forward, Monte Carlo
├── validation_report.txt     # Phase 1 output
├── robustness_analysis.csv   # Phase 2 sensitivity results
├── enhancements_analysis.csv # Phase 3 enhancement results
├── recommendations.txt       # deployment readiness assessment
├── notebooks/
│   └── analysis.ipynb        # exploratory analysis
└── outputs/
    ├── Bitcoin_Supply_Floor_Model_Paper.md
    └── performance_charts/
```

---

## Robustness Testing (Mar 2026)

Full validation was run before capital deployment. Key findings:

### Code Bugs Fixed

Three bugs were identified and corrected:

| Bug | Severity | Fix |
|-----|----------|-----|
| `expanding_percentile()` returned 0th pct for tied values (strict `<` instead of average rank) | Low | Changed to `(below + 0.5×equal) / n × 100` |
| `position_signal.bfill()` leaked first rebalance signal (1.10) backward to pre-rebalance days | Medium | Removed `bfill()`; initial position now defaults to 1.0 via `fillna()` |
| `compute_pu_ratio()` used full-period mean for normalisation, leaking future halvings into past values | Medium | Changed all three components to `expanding().mean()` |

After fixes: 10/10 freeze tests pass (SPI Δ = 0.0000 for all random dates).

### Parameter Sensitivity

*Sensitivity tests run against data through Feb 4, 2026 (the state at time of robustness testing). Absolute return figures reflect that dataset; relative differences between configs remain valid.*

| Config | Threshold | Position | Full Return | OOS Return | OOS Sharpe |
|--------|-----------|----------|-------------|------------|------------|
| A (current) | <40th | 110% | 21,199% | 69.3% | 0.51 |
| B (stricter) | <30th | 110% | 18,755% | 62.3% | 0.49 |
| C (looser) | <50th | 110% | 22,177% | 65.9% | 0.50 |
| D (smaller pos) | <40th | 105% | 19,080% | 61.9% | 0.49 |
| **E (larger pos)** | **<40th** | **120%** | **26,089%** | **85.1%** | **0.55** |
| F (compromise) | <35th | 115% | 19,727% | 66.2% | 0.50 |

**Quarterly rebalancing** dominates all other frequencies (OOS Sharpe: 0.51 vs monthly 0.49, semi-annual 0.47, annual 0.50). Confirms signal horizon match.

**Equal 50/50 weighting** is near-optimal for OOS Sharpe.

### Walk-Forward Validation (7 Windows)

| Test Year | BH Return | Strategy Return | Alpha | Beat BH? |
|-----------|-----------|-----------------|-------|---------|
| 2019 | 90.1% | 90.9% | +0.8% | ✓ |
| 2020 | 298.3% | 310.7% | +12.4% | ✓ |
| 2021 | 63.6% | 63.6% | 0.0% | — (no signal) |
| 2022 | -64.8% | -64.8% | 0.0% | — (no signal) |
| 2023 | 154.3% | 178.3% | +24.0% | ✓ |
| 2024 | 121.1% | 121.1% | 0.0% | — (no signal) |
| 2025–26 | -21.8% | -21.8% | 0.0% | — (no signal) |

**Key insight:** The strategy only generates alpha when signals fire (3/7 windows). In no-signal years it performs identically to buy-and-hold (before costs). It never underperforms.

### Monte Carlo Bootstrap (1,000 Simulations)

**What this test is asking:** *"Did we get lucky, or does the model actually work?"*

A backtest always looks good in hindsight — you're fitting signals to history that already happened. The question is whether the alpha would survive if Bitcoin's daily returns had been shuffled into a different order. Maybe the model happened to be overweighted during a few lucky weeks and the rest is noise.

**How it works:**
1. Take the actual 10 years of Bitcoin daily returns
2. Randomly scramble their order (sampling with replacement)
3. Reconstruct a fake price series from the shuffled returns
4. Recompute signals on the fake price series
5. Run the full backtest
6. Record whether the strategy beat buy-and-hold
7. Repeat 1,000 times

Each simulation is a "parallel universe" version of Bitcoin — same volatility, same average drift, but different sequence of good and bad days. If the model's edge disappears when you shuffle the returns, it was just luck. If it survives most shuffles, the signal is doing real work.

**Results:**

| Metric | Value |
|--------|-------|
| Simulations where strategy beat buy-and-hold | **709 / 1,000 (70.9%)** |
| Median simulated return | 17,810% |
| Actual return | 17,193% |
| 5th–95th percentile range | 562% to 575,221% |

**What 70.9% means:** In 7 out of 10 parallel universes, the model still beats buy-and-hold. That's not overwhelming — a coin flip would be 50% — but it's meaningfully above chance and suggests the signal is picking up a real pattern, not just fitting to a specific sequence of events.

**Why the range is so wide (562% to 575,221%):** That's Bitcoin being Bitcoin. The shuffled simulations include some where the big bull runs happen early (giving massive compounding) and some where they happen late (smaller final number). The model's edge is relatively consistent across simulations; Bitcoin's own volatility creates most of the spread.

The actual return (17,193%) sits roughly at the median of simulations — the model is performing about as expected, not benefiting from an unusually favorable sequence of returns.

### Worst-Case Entry Timing

| Entry Date | Price | Strategy vs BH |
|-----------|-------|----------------|
| Feb 2016 (data start) | $423 | +4,044% alpha |
| Jan 2018 (post-ATH) | $14,094 | +65.9% alpha |
| Dec 2021 (cycle peak) | $57,011 | +11.9% alpha |
| Jun 2024 (near top) | $67,717 | 0% (no signals since) |

Strategy beats buy-and-hold from every major historical entry point except the very recent high (where no signals have fired since entry).

### Signal IC Over Time (Rolling 365-day Window)

- SPI mean IC: **-0.510** (range: -0.958 to +0.389)
- Some windows show positive IC (signal sign reversal), typically in momentum periods
- Average remains negative and predictive; no sustained degradation detected

### Borrow Cost Sensitivity

The original backtest assumed zero borrow cost on the leveraged portion. This has been corrected — `run_backtest()` now accepts a `borrow_rate` parameter. The strategy is only overweighted **7.4% of the time at 10% above 100%**, so carry cost is minimal:

| Annual Borrow Rate | Full Return | Alpha vs BH |
|-------------------|-------------|-------------|
| 0% (base) | 17,193% | +1,298pp |
| 5% | 17,129% | +1,234pp |
| 8% | 17,091% | +1,196pp |
| 12% | 17,040% | +1,145pp |
| 20% | 16,938% | +1,043pp |

**Break-even borrow rate: ~105% annually.** Signals historically fire in bear/recovery markets when funding rates are lowest. See Section 10 of the paper for full analysis.

### Enhancements Tested and Rejected

Two enhancements were tested against the original model and rejected:

- **Drawdown protection** (never reduce below 100% if already down >30% from ATH): zero difference in return or Sharpe — the model already never reduces, so the rule is redundant.
- **Dual-signal confidence filter** (require both PU *and* Price/Cost < 40th independently): reduced signals from 6 to 2 and cut OOS alpha by −7.0%. The composite SPI already handles signal agreement appropriately; forcing strict dual confirmation over-filters.

---

## Limitations & Risks

1. **Backtest performance does not guarantee future returns.** Bitcoin has undergone two full halving cycles and multiple bear markets in this dataset. Future cycles may differ structurally.
2. **Leverage risk**: positions above 100% require margin; slippage in leveraged instruments is not modeled. Borrow costs are modeled via the `borrow_rate` parameter but a fixed rate is an approximation — crypto funding can spike above 50% annualised during bull markets.
3. **Maximum drawdown is unchanged.** Adding 10% overweight at supply floors does not reduce drawdown. −83% peak-to-trough periods still occur; portfolio-level sizing must address this separately.
4. **Walk-forward win rate is 43% (3/7 windows).** Alpha is real but concentrated in a small number of signal episodes. In no-signal years the strategy is identical to buy-and-hold.
5. **Short OOS period.** ~4 years with only 3 signal triggers. Statistical confidence is limited.
6. **Signal horizon mismatch**: SPI works at 2-year horizons. The model won't react to market dislocations that occur within a quarter.
7. **Data dependency**: requires up-to-date on-chain data from bitcoinisdata.com. API errors or data revisions require recalibration.
8. **Mining cost model**: the hashrate-based estimate is an approximation. The 0.7 efficiency exponent and start-date anchor are assumptions; rank ordering over time is more reliable than absolute levels.

---

## Disclaimer

> This project is for **research and educational purposes only**.
> Nothing in this repository constitutes financial advice.
> Bitcoin is highly volatile. Past performance does not predict future results.
> You may lose some or all of your investment.

---

## Attribution

Model research, validation, and code developed with assistance from
[Claude](https://claude.ai) (Anthropic). Signal validation methodology
draws on Liu & Zhang (2023) *"Price-to-Utility Ratio for Cryptocurrencies"*.

---

## License

MIT License — see `LICENSE` for details.
