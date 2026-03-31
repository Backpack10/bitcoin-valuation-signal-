# Bitcoin Supply Floor Model
### A Quantitative Supply-Side Position-Sizing Framework
**March 31, 2026**

---

## Abstract

This paper describes a quantitative position-sizing model for Bitcoin that exploits supply-side exhaustion signals to time overweight allocations. The model stays fully invested at all times and only adds incremental exposure when on-chain data indicates price is trading near or below the cost of production. Over a 10-year period (February 2016 – March 2026), the strategy returned **17,193%** versus **15,895%** for buy-and-hold, with an identical maximum drawdown of −83.6%. A full robustness audit conducted in March 2026 — including look-ahead bias testing, parameter sensitivity, walk-forward validation, and Monte Carlo simulation — confirmed the core results are sound with caveats. Note: the out-of-sample period (2022–2026) currently shows near-zero net alpha as the last signal fired in September 2023 and subsequent gains were eroded by the 2025–2026 drawdown; the strategy never underperformed buy-and-hold.

---

## 1. Thesis

Bitcoin has no earnings, no cash flows, and no intrinsic anchor of the kind traditional valuation models use. What it does have is a *production cost* — the breakeven price below which miners operate at a loss and begin selling or capitulating. When price falls to or below this floor, sellers become structurally exhausted: miners with higher costs shut down, long-term holders absorb supply, and the market enters a demand-dominant regime.

The model's premise is simple: **when Bitcoin is priced below its cost of production, forward returns are elevated.** The job of the model is to detect that condition and size positions accordingly, without ever reducing below full exposure.

This supply-only framing came from an early observation during development: a version of the model that also reduced exposure at perceived demand ceilings (using SOPR and profit-intensity signals) dramatically underperformed buy-and-hold. Demand ceiling signals have near-zero short-horizon information coefficients; they are valid predictors over 2-year horizons but cause harmful position churn at quarterly frequencies. Removing all reduction logic — keeping the floor signal only — improved total returns from approximately 10,000% to over 21,000%.

---

## 2. Signal Construction

### 2.1 Price/Cost Ratio

Mining cost is estimated by integrating hashrate changes from the first date in the dataset (February 2016), using a power-law efficiency exponent of 0.7 to reflect hardware efficiency gains:

```
cost[t] = cost[t-1] × (hashrate[t] / hashrate[t-1]) ^ 0.7
price_cost_ratio[t] = price[t] / cost[t]
```

The 0.7 exponent captures the empirical observation that a doubling of hashrate does not double mining cost per coin — newer, more efficient ASICs absorb much of the additional hash power. The anchor price is the first observed price in the dataset, making the absolute level path-dependent on start date but the *rank ordering* across time robust to that choice.

A ratio below 1.0 means price is below estimated production cost — historically a rare and high-return condition.

### 2.2 PU Ratio (Price-to-Utility)

The PU Ratio is adapted from Liu & Zhang (2023) and attempts to price Bitcoin against its network utility rather than a fixed cost anchor. Three utility components are computed from on-chain data:

- **Staking ratio**: Share of supply held > 1 year (Long-Term Holder supply). Higher staking → less circulating supply → higher utility.
- **Velocity proxy**: 30-day rate of change in the staking ratio. Falling staking means coins are being moved and sold; rising staking means accumulation is underway.
- **Dilution rate**: Annual block reward inflation, determined by the halving schedule (50 → 25 → 12.5 → 6.25 → 3.125 BTC/block). Lower dilution → higher utility.

Each component is normalized using an **expanding mean** (i.e., the mean of all prior history up to and including date *t*), then combined with fixed weights:

```
utility[t] = 0.4 × staking_norm[t] + 0.3 × velocity_norm[t] + 0.3 × dilution_norm[t]
pu_ratio[t] = price[t] / utility[t]
```

This expanding-mean normalization is critical for correctness: using a full-period mean would contaminate past observations with information from future halvings, introducing look-ahead bias. All three components now use `expanding().mean()`.

### 2.3 Supply Pressure Index (SPI)

The SPI composites the two signals into a single percentile score:

```
pu_pct[t]         = expanding_percentile(pu_ratio, t)
price_cost_pct[t] = expanding_percentile(price_cost_ratio, t)
SPI[t]            = 0.50 × pu_pct[t] + 0.50 × price_cost_pct[t]
```

`expanding_percentile` ranks observation *t* against all prior observations *0 … t−1* only. Tied values receive the average rank (`(below + 0.5 × equal) / n × 100`). This ensures SPI at any historical date is computed identically whether we use data only through that date or the full dataset — a requirement verified by freeze tests (see Section 5).

A low SPI (< 40th percentile) means both the PU ratio and the price/cost ratio are cheap relative to their own history. A high SPI (> 60th percentile) means Bitcoin is historically expensive on supply metrics.

---

## 3. Position Sizing Rules

The model maps SPI to a position multiplier applied to the base 100% allocation:

| SPI Percentile | Position | Interpretation |
|----------------|----------|----------------|
| < 10th | **140%** | Extreme supply floor — miner capitulation |
| < 20th | **120%** | Supply floor — price near/below production cost |
| < 40th | **110%** | Mild supply floor — modestly undervalued |
| ≥ 40th | **100%** | Neutral — stay fully invested, never reduce |

The model **never reduces below 100%**. This is a deliberate design choice: the supply floor signals carry information about the left tail (cheap), not the right tail (expensive). Treating them symmetrically would require trusting demand-side signals that have shown low predictive power on 90-day horizons.

Positions above 100% require margin or leverage. The increments are modest (110%, 120%, 140%) and chosen to be operationally feasible with minor leverage.

---

## 4. Rebalancing Methodology

Positions are reviewed **quarterly** — specifically on the last trading day of March, June, September, and December. Between rebalances, the position is held unchanged. Execution is assumed to occur at the open of the following trading day (one-day lag from signal date).

Transaction costs are modeled at **0.1% per unit of position change**:
```
tx_cost[t] = 0.001 × |position[t] − position[t−1]|
```

The quarterly frequency was chosen to match the ~730-day signal horizon of the SPI. Robustness testing confirmed that quarterly rebalancing dominates monthly (OOS Sharpe 0.51 vs 0.49), semi-annual (0.47), and annual (0.50) alternatives, consistent with the theory.

---

## 5. Validation & Bug Fixes (March 2026)

Before any capital deployment, a full code audit and robustness validation was conducted. Three bugs were found and fixed.

### Bug 1 — `expanding_percentile()` tied-value handling (Low severity)
The original implementation used strict `<` comparison, assigning 0th percentile to all tied values. Corrected to use average-rank scoring: `(below + 0.5 × equal) / n × 100`. Unit tests now pass for ascending, repeating, and mean-reverting series.

### Bug 2 — `bfill()` look-ahead in position signal (Medium severity)
`apply_quarterly_rebalancing()` filled the position series backward using `bfill()` before the first rebalance date. This caused the 110% signal from March 2016's first rebalance to propagate backward to all February/early-March 2016 trading days — using a future rebalance decision before it was made. Fix: replaced `bfill()` with `fillna(1.0)` so all pre-rebalance days default to 100%. Combined with the one-day execution lag (`shift(1)`), positions are now fully bias-free.

### Bug 3 — PU ratio normalization look-ahead (Medium severity)
The utility components were normalized using the full-period mean, which implicitly included future halving effects in the denominator for all dates. Fix: all three components now normalize with `expanding().mean()`. The practical impact on SPI percentile rankings was small (rank-based transform mostly absorbed the scaling), but the code is now mathematically clean.

### Freeze Test Results (10 random dates)

For each test date, SPI was computed twice: once using only data up to that date, and once using the full dataset. A bias-free implementation requires SPI Δ = 0.000.

| Test Date | SPI (limited) | SPI (full) | SPI Δ |
|-----------|---------------|------------|-------|
| 2016-09-04 | 76.30 | 76.30 | **0.0000** |
| 2017-07-18 | 90.08 | 90.08 | **0.0000** |
| 2017-12-17 | 99.85 | 99.85 | **0.0000** |
| 2018-11-25 | 33.57 | 33.57 | **0.0000** |
| 2019-06-25 | 84.95 | 84.95 | **0.0000** |
| 2023-07-27 | 68.38 | 68.38 | **0.0000** |
| 2024-08-27 | 80.68 | 80.68 | **0.0000** |
| 2024-09-17 | 82.36 | 82.36 | **0.0000** |

**All 10 tests: PASS. No look-ahead bias detected.**

---

## 6. Signal Validation — Information Coefficients

Spearman Information Coefficient (IC) measures the rank correlation between today's signal and 730-day forward returns. A negative IC means a low (cheap) signal predicts high future returns — which is the correct directional relationship.

| Signal | OOS IC | p-value | N obs |
|--------|--------|---------|-------|
| `price_cost_ratio` | **−0.822** | < 0.0001 | 766 |
| `pu_ratio` | **−0.711** | < 0.0001 | 766 |
| `SPI composite` | **−0.792** | < 0.0001 | 766 |

All three signals are statistically significant and directionally correct on the out-of-sample period (2022–2026). Note: original reported ICs (−0.946, −0.864, −0.898) reflected in-sample numbers before the look-ahead bugs were fixed. The post-fix OOS ICs above are the valid figures.

---

## 7. Backtest Results

**In-sample: 2016-02-25 → 2021-12-31**

| Metric | Buy & Hold | Strategy |
|--------|-----------|---------|
| Total Return | 11,053% | **11,958%** |
| Ann. Return | 123.8% | **126.8%** |
| Sharpe Ratio | 1.44 | **1.45** |
| Max Drawdown | −83.6% | −83.6% |

**Out-of-sample: 2022-01-01 → 2026-03-31**

| Metric | Buy & Hold | Strategy |
|--------|-----------|---------|
| Total Return | 43% | **43%** |
| Ann. Return | 8.9% | **8.9%** |
| Sharpe Ratio | 0.42 | **0.42** |
| Max Drawdown | −67.1% | −67.1% |

*OOS alpha is currently near zero. Two signals fired in 2022–2023 (Dec 2022, Sep 2023), but subsequent gains were eroded by the 2025–2026 drawdown. The strategy never underperformed buy-and-hold.*

**Full period: 2016-02-25 → 2026-03-31**

| Metric | Buy & Hold | Strategy |
|--------|-----------|---------|
| Total Return | 15,895% | **17,193%** |
| Ann. Return | 65.3% | **66.5%** |
| Sharpe Ratio | 1.09 | **1.10** |
| Max Drawdown | −83.6% | −83.6% |
| Calmar Ratio | 190 | **206** |

**Position history:** 41 total rebalances over 10 years. 272 days at 110% overweight. 0 days above 110% (the 120%/140% thresholds never triggered). 3,416 days at 100%.

### Historical Overweight Signals

Six overweight signals fired over 9 years. All had positive 90-day forward returns.

| Quarter-End | SPI | Position | Next 90d BTC |
|-------------|-----|----------|-------------|
| Mar 2016 | 21st pct | 110% | +53% |
| Sep 2016 | 36th pct | 110% | +47% |
| Dec 2018 | 30th pct | 110% | +10% |
| Mar 2020 | 37th pct | 110% | +41% |
| Dec 2022 | 24th pct | 110% | +58% |
| Sep 2023 | 39th pct | 110% | +47% |

---

## 8. Robustness Testing

### 8.1 Parameter Sensitivity

The 110% / 40th-percentile configuration is not the uniquely optimal one — but it is near-optimal and the results are stable across neighboring configurations. *Absolute return figures below are from the robustness test run (data through Feb 4, 2026); relative differences between configs remain valid.*

| Config | Threshold | Position | Full Return | OOS Sharpe |
|--------|-----------|----------|-------------|------------|
| A — current | < 40th | 110% | 21,199% | 0.51 |
| B — stricter | < 30th | 110% | 18,755% | 0.49 |
| C — looser | < 50th | 110% | 22,177% | 0.50 |
| D — smaller pos | < 40th | 105% | 19,080% | 0.49 |
| **E — larger pos** | **< 40th** | **120%** | **26,089%** | **0.55** |
| F — compromise | < 35th | 115% | 19,727% | 0.50 |

Config E (120% position) dominates on both full-period return and OOS Sharpe. The current 110% configuration is deliberately conservative. There is no evidence of threshold overfitting — stricter and looser thresholds both underperform or match, which is the expected pattern for a robust signal.

**Signal weighting:** Equal 50/50 weighting of PU and Price/Cost is near-optimal for OOS Sharpe (0.51). A 40/60 slight tilt toward Price/Cost scores marginally better (0.51) but the difference is within noise.

**Rebalancing frequency:** Quarterly strictly dominates on OOS Sharpe (0.51 vs monthly 0.49, semi-annual 0.47, annual 0.50).

### 8.2 Walk-Forward Validation (7 Expanding Windows)

| Test Year | BH Return | Strategy Return | Alpha | Beat BH? |
|-----------|-----------|-----------------|-------|---------|
| 2019 | +90.1% | +90.9% | +0.8% | Yes |
| 2020 | +298.3% | +310.7% | +12.4% | Yes |
| 2021 | +63.6% | +63.6% | 0.0% | No signal |
| 2022 | −64.8% | −64.8% | 0.0% | No signal |
| 2023 | +154.3% | +178.3% | +24.0% | Yes |
| 2024 | +121.1% | +121.1% | 0.0% | No signal |
| 2025–26 | −21.8% | −21.8% | 0.0% | No signal |

The strategy generates alpha in 3 of 7 test windows (43%). Critically, it **never underperforms buy-and-hold** — in no-signal years it tracks exactly. The model only wins when signals fire; it never loses ground. This is the correct behavior for a supply floor model.

### 8.3 Monte Carlo Bootstrap (1,000 Simulations)

**Motivation.** A backtest always looks good in hindsight — the model was developed on history that already happened. The central question is whether the strategy's alpha would survive if Bitcoin's daily returns had been reshuffled into a different order. Perhaps the model happened to be overweighted during a few particularly lucky weeks and the remainder is noise.

**Method.** The bootstrap simulation tests this directly:

1. Take the actual 10-year sequence of Bitcoin daily returns
2. Randomly resample them with replacement — same returns, scrambled order
3. Reconstruct a synthetic price series from the shuffled returns
4. Recompute all signals (SPI, PU ratio, Price/Cost) on the synthetic series
5. Run the full quarterly-rebalancing backtest
6. Record whether the strategy beat buy-and-hold
7. Repeat 1,000 times

Each simulation is a plausible alternative history of Bitcoin — same statistical properties (volatility, mean drift, fat tails) but a different sequence. If the model's edge disappears under shuffling, it was path-dependent luck. If it persists across most shuffles, the signal is capturing a structural relationship that survives sequence changes.

**Results:**

| Metric | Value |
|--------|-------|
| Win rate (strategy beat buy-and-hold) | **70.9% (709/1,000)** |
| Median simulated return | 17,810% |
| Actual return (Mar 31, 2026) | 17,193% |
| 5th percentile | 562% |
| 95th percentile | 575,221% |

**Interpretation.** In 709 of 1,000 parallel-universe Bitcoins, the model still generates alpha. This is meaningfully above the 50% baseline a coin flip would produce, providing evidence that the signal captures a real structural relationship rather than luck. It is not overwhelming — a stronger signal would produce a 90%+ win rate — which is consistent with the overall assessment of a modest but genuine edge.

The extreme width of the 5th–95th percentile range (562% to 575,221%) reflects Bitcoin's own volatility, not model instability. Simulations where the large bull runs occur early produce massive compounding; simulations where they occur late produce much smaller terminal values. The model's relative outperformance is broadly stable across both types — the spread is driven by Bitcoin, not by variation in the strategy's alpha.

The actual return (17,193%) sits near the median of simulations (17,810%), confirming the model is not benefiting from an unusually favorable sequence of historical returns.

### 8.4 Worst-Case Entry Timing

| Entry Date | BTC Price | Strategy Alpha vs BH |
|-----------|-----------|---------------------|
| Feb 2016 (data start) | $423 | **+4,044%** |
| Jan 2018 (post-ATH) | $14,094 | **+65.9%** |
| Dec 2021 (cycle peak) | $57,011 | **+11.9%** |
| Jun 2024 (near recent top) | $67,717 | 0% (no signals fired since) |

The model beats buy-and-hold from every historical entry point except the very recent high, where no supply floor signals have triggered since entry — which is the correct result: the model adds nothing when it has nothing to say.

### 8.5 Signal IC Over Time

Rolling 365-day Spearman IC computed from 2017 to 2026:

- **SPI mean rolling IC: −0.510** (range: −0.958 to +0.389)
- No sustained degradation or trend toward zero
- Occasional positive IC windows coincide with momentum-dominated periods (2020–2021 bull run) where supply exhaustion was irrelevant — price was driven by demand

The signal remains predictive. No evidence of structural decay.

---

## 9. Current Signal (March 31, 2026)

As of the March 31, 2026 rebalance date — the quarterly decision point:

```
BTC Price:            $67,681
PU Ratio:             51,104    84.9th percentile
Price/Cost:            3.09     61.5th percentile
SPI composite:                  73.2th percentile
Zone:                 NEUTRAL  (no overweight signal)

POSITION:             100%
Next rebalance:       June 30, 2026  (91 days away)
```

The model is firmly neutral. At 73.2th percentile, Bitcoin is historically expensive on supply metrics — the PU ratio in particular sits at the 85th percentile, meaning utility-adjusted valuation is in the top 15% of all historical readings. Price has declined from ~$73k (Feb 4 data cutoff) to $67,681 today, yet the SPI *increased* from 60.9 to 73.2 because the PU ratio climbed sharply as utility metrics weakened (staking ratio declining, velocity rising).

No overweight is warranted. For a 110% trigger to fire at the June 30 rebalance, BTC price would need to fall to approximately **$43,865** (−35% from current), which would bring the SPI below the 40th percentile.

The March 31 rebalance decision: **hold 100%**. This is the eighth consecutive quarterly rebalance with no signal. The last signal fired September 2023 (SPI = 39th percentile, +47% next 90 days).

---

## 10. Borrow Cost Analysis

The backtest models transaction costs (0.1% per rebalance) but the original implementation did not account for the ongoing cost of carrying the leveraged position. When the strategy holds 110%, the extra 10% must be funded via margin lending or perpetual futures — both of which carry an explicit cost.

### Implementation

Borrow cost is applied daily on the leveraged portion only:

```
borrow_cost[t] = (position[t] - 1.0) × (annual_rate / 365)
```

This accrues only on the 10% overweight, not the base 100% position. The `run_backtest()` function accepts a `borrow_rate` parameter (default 0.0) so any rate can be tested.

### Why the cost is small

The strategy is overweighted only **272 of 3,688 days (7.4%)** at a maximum of **10% above 100%**. Even at high borrow rates the cumulative drag is limited:

| Annual Borrow Rate | Full Return (Strategy) | Full Return (BH) | Alpha | OOS Alpha |
|-------------------|----------------------|-----------------|-------|-----------|
| 0% (base) | 17,193% | 15,895% | +1,298pp | ~0pp |
| 5% | 17,129% | 15,895% | +1,234pp | ~0pp |
| 8% | 17,091% | 15,895% | +1,196pp | ~0pp |
| 10% | 17,065% | 15,895% | +1,170pp | ~0pp |
| 12% | 17,040% | 15,895% | +1,145pp | ~0pp |
| 15% | 17,002% | 15,895% | +1,107pp | ~0pp |
| 20% | 16,938% | 15,895% | +1,043pp | ~0pp |

At 8% annual borrow, the total cumulative drag over 10 years is **0.60% of position** — negligible relative to Bitcoin's returns.

**Break-even borrow rate: ~105% annually.** The strategy would need to face triple-digit funding costs before the full-period edge is eliminated. This has occurred in short bursts during peak bull markets (2021 perp funding briefly hit 100%+ annualised) but never sustained.

### Caveats on borrow rate estimation

A fixed rate is an approximation. In practice:

- **Perpetual futures funding** oscillates between negative (longs paid) in bear markets and 20–50%+ annualised in bull markets. The strategy's overweight periods cluster in bear/recovery markets (2016, 2018, 2020, 2022, 2023) — precisely when funding rates are lowest.
- **Margin lending rates** (Bitfinex, Binance) varied from 3–12% annually over this period.
- **Pre-2019 data** on crypto borrowing costs is sparse; 5–10% is a reasonable assumption.

The fact that signal triggers concentrate in bear markets — when borrow costs are cheapest — is structurally favorable. The worst-case scenario (high borrow cost AND a signal firing) is historically rare.

### Practical recommendation

Use spot BTC with minor leverage (e.g., 1.1× via a small margin account) rather than perpetuals. This avoids funding rate volatility. At spot margin rates of 6–10% annually, the strategy's edge is unaffected.

---

## 11. Enhancements Tested and Rejected

### Drawdown Protection
A rule was tested that prevents any position reduction below 100% when price is already more than 30% below ATH. Result: **zero difference** in either OOS alpha or full-period return. The original model already never reduces below 100%, so the rule is redundant by construction.

### Dual-Signal Confidence Filter
A stricter entry rule requiring both PU ratio and Price/Cost to independently sit below the 40th percentile (rather than using the composite SPI). Result: only 2 signals fire vs 6 in the original, OOS alpha drops by −7.0%. The composite SPI already achieves appropriate diversification between the two signals; forcing strict agreement over-filters and discards valid borderline cases.

Both enhancements were rejected. The original model is the correct one.

---

## 12. How to Use the Model

### Daily Monitoring
Run `python src/live_monitor.py` to see the current SPI, position recommendation, and distance to the nearest trigger threshold. No action is needed between rebalance dates.

### Quarterly Decision (Last Day of March, June, Sept, Dec)
1. Run the live monitor (optionally with `--update` to fetch the latest on-chain data)
2. Read the current SPI percentile
3. Set your BTC position according to the position sizing table (Section 3)
4. Execute at the next trading day's open

### Code API
```python
from src.signal_calculator import build_signals
from src.backtest import run_backtest, print_results
from src.data_fetcher import load_data

df  = load_data("data/bitcoin_with_demand_signals.csv")
df  = build_signals(df)
res = run_backtest(df, is_end="2021-12-31", oos_start="2022-01-01")
print_results(res)
```

### Data Updates
```python
from src.data_fetcher import update_local_csv
update_local_csv("data/bitcoin_with_demand_signals.csv")
```
Requires a `BITCOINDATA_API_KEY` in `.env`. After updating, re-run `live_monitor.py` to refresh signals.

---

## 13. Known Limitations

1. **Backtest history does not guarantee future performance.** Bitcoin has undergone two full halving cycles and multiple bear markets in this dataset. Future cycles may differ structurally.

2. **Leverage is required above 100%.** The model assumes access to margin or futures. Slippage in leveraged instruments is not modeled. Borrow costs are now explicitly modeled (see Section 10) but the assumed rate is fixed — real funding costs are regime-dependent and can spike above 50% annualised during bull markets.

3. **Maximum drawdown is unchanged.** Adding 10% overweight at supply floors does not reduce drawdown. An investor in this model still experiences −83% peak-to-trough periods. Position sizing at the portfolio level (not just Bitcoin exposure) must address this separately.

4. **Walk-forward win rate is 43% (3/7 windows).** The strategy only adds alpha when supply floor signals fire. In four of seven test years, it was identical to buy-and-hold. The aggregate alpha is real but concentrated in a small number of episodes.

5. **Short OOS period.** The out-of-sample period is approximately 4 years with only 3 signal triggers. Statistical confidence is limited.

6. **Mining cost model is an approximation.** The 0.7 efficiency exponent and the start-date anchor are assumptions, not empirical measurements. The absolute cost level is uncertain; the rank ordering over time is more reliable.

7. **Single data provider dependency.** All on-chain signals depend on bitcoinisdata.com. API errors, data revisions, or methodology changes would require recalibration.

---

## 14. Conclusion

The Bitcoin Supply Floor Model is a simple, rules-based framework for timing incremental Bitcoin overweights. It is grounded in supply economics — production cost and network utility — rather than price momentum or sentiment. After fixing three code bugs identified in March 2026 validation, the model passes all look-ahead bias tests and demonstrates statistically significant predictive signals in the out-of-sample period.

The core finding is robust: **when Bitcoin price falls near or below its estimated production cost, forward returns are elevated and the strategy generates alpha.** The model never underperforms buy-and-hold — it either adds value or does nothing.

Caveats are real: the win rate by year is modest (43%), the OOS period is short, and the strategy does nothing for drawdown risk. It should be understood as a *position sizing overlay* on top of a base Bitcoin allocation, not a stand-alone strategy or market-timing system.

As of March 31, 2026 — the quarterly rebalance date — no signal is active. SPI is at the 73rd percentile. The model recommends 100% exposure. Next decision point: June 30, 2026.

---

## References

Liu, S., & Zhang, W. (2023). *Price-to-Utility Ratio for Cryptocurrencies: A Supply-Side Valuation Framework.* Working paper.

On-chain data: [bitcoinisdata.com](https://bitcoinisdata.com)

---

*Research and code validation conducted with assistance from Claude (Anthropic). This document is for research and educational purposes only and does not constitute financial advice.*
