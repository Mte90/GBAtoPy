#!/bin/bash
# Full regression suite for GBAtoPy
# Transpiles all 91 test ROMs and runs L3 visual comparison

set -e

cd "$(dirname "$0")/../.."

echo "Running full 91-ROM regression suite..."
python3 scripts/run_tests.py --level 3

echo "Regression complete."