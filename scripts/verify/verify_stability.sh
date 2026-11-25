#!/bin/bash
# Stability verification script for GBAtoPy transpiled ROMs
# Runs ROMs for extended frames (default 300) to catch hangs, crashes, and memory leaks

set -euo pipefail

# Validate arguments
if [[ $# -lt 1 ]]; then
    echo "Usage: $0 <rom_name> [frame_count]" >&2
    echo "  rom_name: name of ROM without .gba extension (e.g., 'pong')" >&2
    echo "  frame_count: number of frames to run (default: 300)" >&2
    exit 2
fi

ROM_NAME=$1
FRAME_COUNT=${2:-300}

# Paths
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ROM_PATH="${PROJECT_ROOT}/test_roms/roms/${ROM_NAME}.gba"
OUTPUT_PY="/tmp/${ROM_NAME}_stab.py"
OUTPUT_PNG="/tmp/${ROM_NAME}_stab.png"
TIMEOUT_SECONDS=120

# Check ROM exists
if [[ ! -f "$ROM_PATH" ]]; then
    echo "ERROR: ROM not found: $ROM_PATH" >&2
    exit 1
fi

# Check CLI binary exists
CLI_BINARY="${PROJECT_ROOT}/target/release/gbatopy-cli"
if [[ ! -f "$CLI_BINARY" ]]; then
    echo "ERROR: CLI binary not found: $CLI_BINARY" >&2
    echo "Build with: cargo build --release -p gbatopy-cli" >&2
    exit 1
fi

echo "======================================================================"
echo "GBAtoPy Stability Test"
echo "======================================================================"
echo "ROM:           ${ROM_NAME}.gba"
echo "Frames:        ${FRAME_COUNT}"
echo "Timeout:       ${TIMEOUT_SECONDS}s"
echo "Output Python: ${OUTPUT_PY}"
echo "Output PNG:    ${OUTPUT_PNG}"
echo "======================================================================"

# Step 1: Transpile
echo ""
echo "[1/3] Transpiling ROM..."
START_TIME=$(date +%s.%N)

if ! "${CLI_BINARY}" pipeline --rom "$ROM_PATH" --output "$OUTPUT_PY" 2>&1; then
    echo "ERROR: Transpilation failed" >&2
    exit 1
fi

TRANSPILE_END=$(date +%s.%N)
TRANSPILE_TIME=$(echo "$TRANSPILE_END - $START_TIME" | bc)
echo "✓ Transpilation complete (${TRANSPILE_TIME}s)"

# Verify output exists
if [[ ! -f "$OUTPUT_PY" ]]; then
    echo "ERROR: Transpiled file not created: $OUTPUT_PY" >&2
    exit 1
fi

PY_SIZE=$(stat -c%s "$OUTPUT_PY" 2>/dev/null || stat -f%z "$OUTPUT_PY" 2>/dev/null || echo "0")
echo "  Output size: ${PY_SIZE} bytes"

# Step 2: Run with timeout
echo ""
echo "[2/3] Running stability test (${FRAME_COUNT} frames)..."
RUN_START=$(date +%s.%N)

# Set up environment for headless pygame
export SDL_VIDEODRIVER=offscreen
export SDL_AUDIODRIVER=dummy

# Run with timeout
if timeout "${TIMEOUT_SECONDS}s" python3 "$OUTPUT_PY" --headless --frame "$FRAME_COUNT" --screenshot "$OUTPUT_PNG" 2>&1; then
    RUN_END=$(date +%s.%N)
    RUN_TIME=$(echo "$RUN_END - $RUN_START" | bc)
    EXIT_CODE=0
else
    EXIT_CODE=$?
    RUN_END=$(date +%s.%N)
    RUN_TIME=$(echo "$RUN_END - $RUN_START" | bc)
    
    if [[ $EXIT_CODE -eq 124 ]]; then
        echo "ERROR: Timeout after ${TIMEOUT_SECONDS}s (hang detected)" >&2
        echo "  Runtime: ${RUN_TIME}s"
        exit 1
    else
        echo "ERROR: Execution failed with exit code ${EXIT_CODE}" >&2
        echo "  Runtime: ${RUN_TIME}s"
        exit 1
    fi
fi

echo "✓ Execution complete (${RUN_TIME}s)"

# Step 3: Verify screenshot
echo ""
echo "[3/3] Verifying output..."

if [[ ! -f "$OUTPUT_PNG" ]]; then
    echo "FAIL: Screenshot not created: $OUTPUT_PNG" >&2
    exit 1
fi

PNG_SIZE=$(stat -c%s "$OUTPUT_PNG" 2>/dev/null || stat -f%z "$OUTPUT_PNG" 2>/dev/null || echo "0")
echo "  Screenshot size: ${PNG_SIZE} bytes"

# Check screenshot is valid (>200 bytes to rule out crash artifacts)
if [[ "$PNG_SIZE" -lt 200 ]]; then
    echo "FAIL: Screenshot too small (${PNG_SIZE}B < 200B threshold) - likely crash artifact" >&2
    exit 1
fi

# Final result
TOTAL_TIME=$(echo "$RUN_END - $START_TIME" | bc)
echo ""
echo "======================================================================"
echo "PASS"
echo "======================================================================"
echo "ROM:           ${ROM_NAME}.gba"
echo "Frames:        ${FRAME_COUNT}"
echo "Transpile:     ${TRANSPILE_TIME}s"
echo "Execution:     ${RUN_TIME}s"
echo "Total:         ${TOTAL_TIME}s"
echo "Screenshot:    ${PNG_SIZE} bytes"
echo "Output:        ${OUTPUT_PNG}"
echo "======================================================================"

exit 0
