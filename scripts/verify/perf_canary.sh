#!/bin/bash
# perf_canary.sh — Detect performance issues by testing ROM execution at frame 10 and frame 60.
#
# Usage: ./scripts/verify/perf_canary.sh [rom_name]
#   rom_name: ROM base name without .gba extension (default: mode3)
#
# Exit codes:
#   0 — OK: performance is adequate (both frames complete)
#   1 — ERROR: ROM doesn't run at all (frame 10 fails)
#   2 — PERFORMANCE ISSUE: non-HALT ROM can't reach frame 60 in 10M instructions
#
# This script detects performance regressions where non-HALT ROMs can't complete
# frame 60 within the 10M instruction budget.

set -euo pipefail

# Configuration
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../" && pwd)"
ROMS_DIR="${PROJECT_ROOT}/test_roms/roms"
OUTPUT_DIR="/tmp"
MAX_INSTRS=10000000
FRAME10_TIMEOUT=60
FRAME60_TIMEOUT=100

# Default ROM
ROM_NAME="${1:-mode3}"
ROM_PATH="${ROMS_DIR}/${ROM_NAME}.gba"

# Output files
TRANSPILED_PY="${OUTPUT_DIR}/${ROM_NAME}_perf.py"
SCREENSHOT_F10="${OUTPUT_DIR}/perf_f10.png"
SCREENSHOT_F60="${OUTPUT_DIR}/perf_f60.png"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "======================================================================"
echo "GBAtoPy Performance Canary Test"
echo "======================================================================"
echo "ROM: ${ROM_NAME}"
echo "ROM path: ${ROM_PATH}"
echo "Max instructions: ${MAX_INSTRS}"
echo "======================================================================"
echo ""

# Check if ROM exists
if [[ ! -f "${ROM_PATH}" ]]; then
    echo -e "${RED}ERROR: ROM not found: ${ROM_PATH}${NC}"
    exit 1
fi

# Check if CLI binary exists
CLI_BINARY="${PROJECT_ROOT}/target/release/gbatopy-cli"
if [[ ! -f "${CLI_BINARY}" ]]; then
    echo -e "${RED}ERROR: CLI binary not found: ${CLI_BINARY}${NC}"
    echo "Build with: cargo build --release -p gbatopy-cli"
    exit 1
fi

# Step 1: Transpile the ROM
echo "Step 1: Transpiling ${ROM_NAME}.gba..."
"${CLI_BINARY}" pipeline --rom "${ROM_PATH}" --output "${TRANSPILED_PY}" 2>&1 | head -20 || true

if [[ ! -f "${TRANSPILED_PY}" ]]; then
    echo -e "${RED}ERROR: Transpile failed, output not found: ${TRANSPILED_PY}${NC}"
    exit 1
fi

TRANSPILE_SIZE=$(stat -c%s "${TRANSPILED_PY}" 2>/dev/null || stat -f%z "${TRANSPILED_PY}" 2>/dev/null || echo "unknown")
echo "✓ Transpiled: ${TRANSPILED_PY} (${TRANSPILE_SIZE} bytes)"
echo ""

# Step 2: Run with --frame 10
echo "Step 2: Running with --frame 10..."
FRAME10_START=$(date +%s.%N)
FRAME10_EXIT_CODE=0
timeout "${FRAME10_TIMEOUT}" python3 "${TRANSPILED_PY}" --headless --frame 10 --screenshot "${SCREENSHOT_F10}" --max-instrs "${MAX_INSTRS}" 2>&1 || FRAME10_EXIT_CODE=$?
FRAME10_END=$(date +%s.%N)
FRAME10_TIME=$(echo "${FRAME10_END} - ${FRAME10_START}" | bc)

if [[ ${FRAME10_EXIT_CODE} -eq 0 ]]; then
    FRAME10_STATUS="PASS"
    FRAME10_COLOR="${GREEN}"
    if [[ -f "${SCREENSHOT_F10}" ]]; then
        SCREENSHOT_F10_SIZE=$(stat -c%s "${SCREENSHOT_F10}" 2>/dev/null || stat -f%z "${SCREENSHOT_F10}" 2>/dev/null || echo "unknown")
    else
        SCREENSHOT_F10_SIZE="0"
    fi
elif [[ ${FRAME10_EXIT_CODE} -eq 124 ]]; then
    FRAME10_STATUS="TIMEOUT"
    FRAME10_COLOR="${YELLOW}"
    SCREENSHOT_F10_SIZE="0"
else
    FRAME10_STATUS="FAIL"
    FRAME10_COLOR="${RED}"
    SCREENSHOT_F10_SIZE="0"
fi

echo -e "${FRAME10_COLOR}Frame 10: ${FRAME10_STATUS}${NC} (${FRAME10_TIME}s, screenshot: ${SCREENSHOT_F10_SIZE} bytes)"
echo ""

# If frame 10 fails, we can't proceed
if [[ "${FRAME10_STATUS}" != "PASS" ]]; then
    echo -e "${RED}ERROR: ROM doesn't run at all (frame 10 ${FRAME10_STATUS})${NC}"
    echo "This indicates a fundamental execution problem, not just a performance issue."
    exit 1
fi

# Step 3: Run with --frame 60
echo "Step 3: Running with --frame 60..."
FRAME60_START=$(date +%s.%N)
FRAME60_EXIT_CODE=0
timeout "${FRAME60_TIMEOUT}" python3 "${TRANSPILED_PY}" --headless --frame 60 --screenshot "${SCREENSHOT_F60}" --max-instrs "${MAX_INSTRS}" 2>&1 || FRAME60_EXIT_CODE=$?
FRAME60_END=$(date +%s.%N)
FRAME60_TIME=$(echo "${FRAME60_END} - ${FRAME60_START}" | bc)

if [[ ${FRAME60_EXIT_CODE} -eq 0 ]]; then
    FRAME60_STATUS="PASS"
    FRAME60_COLOR="${GREEN}"
    if [[ -f "${SCREENSHOT_F60}" ]]; then
        SCREENSHOT_F60_SIZE=$(stat -c%s "${SCREENSHOT_F60}" 2>/dev/null || stat -f%z "${SCREENSHOT_F60}" 2>/dev/null || echo "unknown")
    else
        SCREENSHOT_F60_SIZE="0"
    fi
elif [[ ${FRAME60_EXIT_CODE} -eq 124 ]]; then
    FRAME60_STATUS="TIMEOUT"
    FRAME60_COLOR="${YELLOW}"
    SCREENSHOT_F60_SIZE="0"
else
    FRAME60_STATUS="FAIL"
    FRAME60_COLOR="${RED}"
    SCREENSHOT_F60_SIZE="0"
fi

echo -e "${FRAME60_COLOR}Frame 60: ${FRAME60_STATUS}${NC} (${FRAME60_TIME}s, screenshot: ${SCREENSHOT_F60_SIZE} bytes)"
echo ""

# Step 4: Report results
echo "======================================================================"
echo "RESULTS"
echo "======================================================================"
echo "Frame 10: ${FRAME10_STATUS} (${FRAME10_TIME}s, ${SCREENSHOT_F10_SIZE} bytes)"
echo "Frame 60: ${FRAME60_STATUS} (${FRAME60_TIME}s, ${SCREENSHOT_F60_SIZE} bytes)"
echo "======================================================================"

if [[ "${FRAME60_STATUS}" == "PASS" ]]; then
    echo -e "${GREEN}OK: performance is adequate${NC}"
    echo "Both frame 10 and frame 60 completed successfully."
    exit 0
elif [[ "${FRAME60_STATUS}" == "TIMEOUT" ]] || [[ "${FRAME60_STATUS}" == "FAIL" ]]; then
    echo -e "${YELLOW}PERFORMANCE ISSUE: non-HALT ROM can't reach frame 60 in 10M instructions${NC}"
    echo ""
    echo "This indicates a performance regression. Common causes:"
    echo "  - Missing HALT implementation (ROM spins in a busy-wait loop)"
    echo "  - Incorrect instruction counting (PPU advancing too slowly)"
    echo "  - Infinite loop in game logic"
    echo ""
    echo "Investigate with:"
    echo "  python3 ${TRANSPILED_PY} --headless --frame 60 --pc-trace=/tmp/pc_trace.txt --max-instrs 1000000"
    exit 2
fi
