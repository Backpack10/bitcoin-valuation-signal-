#!/usr/bin/env bash
# setup.sh — One-command project setup
set -e

echo "==================================================="
echo "  Bitcoin Supply Floor Model — Setup"
echo "==================================================="

# 1. Python version check
python3 -c "import sys; assert sys.version_info >= (3,9), 'Python 3.9+ required'" \
  && echo "✓ Python version OK" \
  || { echo "✗ Python 3.9+ required"; exit 1; }

# 2. Install dependencies
echo "Installing dependencies..."
python3 -m pip install -r requirements.txt -q
echo "✓ Dependencies installed"

# 3. Create .env if not present
if [ ! -f .env ]; then
  cp .env.example .env
  echo "✓ Created .env from template — add your API key before running"
else
  echo "✓ .env already exists"
fi

# 4. Verify data files
echo "Checking data files..."
for f in data/bitcoin_with_demand_signals.csv data/pu_ratio_model_results.csv; do
  [ -f "$f" ] && echo "  ✓ $f" || echo "  ✗ $f — MISSING (update with data_fetcher.py)"
done

# 5. Quick smoke test
echo "Running smoke test..."
python3 -c "
from src.signal_calculator import expanding_percentile, build_signals
from src.backtest import supply_position, period_stats
from src.live_monitor import get_recommendation
import pandas as pd, numpy as np
# test supply_position
assert supply_position(5)  == 1.40
assert supply_position(15) == 1.20
assert supply_position(35) == 1.10
assert supply_position(60) == 1.00
print('  ✓ Signal rules validated')
# test expanding_percentile
s = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
p = expanding_percentile(s)
assert p.iloc[0] == 50.0
assert p.iloc[-1] == 100.0
print('  ✓ Expanding percentile validated')
"
echo "✓ Smoke test passed"

echo ""
echo "==================================================="
echo "  Setup complete. Run the live monitor with:"
echo "    python src/live_monitor.py"
echo ""
echo "  To update data before running:"
echo "    python src/live_monitor.py --update"
echo "==================================================="
