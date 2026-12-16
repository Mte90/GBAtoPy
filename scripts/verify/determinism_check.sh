#!/usr/bin/env bash
# Determinism check for GBAtoPy transpiler
#
# RATIONALE: Determinism is a precondition for caching and for proving refactors byte-identical.
# If the transpiler produces different output on repeated runs, a cache silently bakes in wrong artifacts.
# This script verifies that transpiling the same ROM twice yields byte-identical Python output.
#
# Usage:
#   ./scripts/verify/determinism_check.sh [rom1.gba] [rom2.gba] ...
#   ./scripts/verify/determinism_check.sh --all
#
# Exit codes:
#   0 — All ROMs produce deterministic output
#   1 — Any ROM produces nondeterministic output (reports first differing line)
#   2 — Usage error

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

CLI="$ROOT/target/release/gbatopy-cli"
TMPDIR="/tmp/gbatopy-determinism-$$"

usage() {
  echo "Usage: $0 [rom1.gba] [rom2.gba] ..."
  echo "       $0 --all"
  echo ""
  echo "Arguments:"
  echo "  ROM files — transpile each ROM twice and compare outputs"
  echo "  --all     — test all ROMs in test_roms/roms/"
  echo ""
  echo "Exit codes: 0=OK, 1=nondeterminism detected, 2=usage error"
  exit 2
}

# Cleanup on exit
cleanup() {
  rm -rf "$TMPDIR"
}
trap cleanup EXIT

# Build CLI if needed
if [ ! -x "$CLI" ]; then
  echo "Building release CLI..."
  cd "$ROOT" && cargo build -p gbatopy-cli --release
fi

# Parse arguments
ROMS=()
if [ "${1:-}" = "--all" ]; then
  while IFS= read -r rom; do
    ROMS+=("$rom")
  done < <(find test_roms/roms -name "*.gba" -type f | sort)
  if [ ${#ROMS[@]} -eq 0 ]; then
    echo "ERROR: No ROMs found in test_roms/roms/"
    exit 2
  fi
elif [ $# -eq 0 ]; then
  # Default: test two ROMs
  ROMS=(
    "test_roms/roms/stripes.gba"
    "test_roms/roms/hello.gba"
  )
  # Fallback if these don't exist
  for i in "${!ROMS[@]}"; do
    if [ ! -f "${ROMS[$i]}" ]; then
      ROMS[$i]=$(find test_roms/roms -name "*.gba" -type f | head -1)
    fi
  done
else
  ROMS=("$@")
fi

echo "======================================================================"
echo "GBAtoPy Determinism Check"
echo "======================================================================"
echo "Testing ${#ROMS[@]} ROM(s)"
echo ""

mkdir -p "$TMPDIR"
FAILED=0

for rom in "${ROMS[@]}"; do
  if [ ! -f "$rom" ]; then
    echo "SKIP: $rom — file not found"
    continue
  fi

  rom_base=$(basename "$rom" .gba)
  out1="$TMPDIR/${rom_base}_run1.py"
  out2="$TMPDIR/${rom_base}_run2.py"

  echo "----------------------------------------------------------------------"
  echo "ROM: $rom"
  echo "----------------------------------------------------------------------"

  # Transpile twice
  echo "  Transpile run 1..."
  "$CLI" pipeline --rom "$rom" --output "$out1" 2>/dev/null

  echo "  Transpile run 2..."
  "$CLI" pipeline --rom "$rom" --output "$out2" 2>/dev/null

  # Compute SHA256
  sha1=$(sha256sum "$out1" | cut -d' ' -f1)
  sha2=$(sha256sum "$out2" | cut -d' ' -f1)

  echo "  SHA256 run 1: $sha1"
  echo "  SHA256 run 2: $sha2"

  if [ "$sha1" = "$sha2" ]; then
    echo "  → PASS (byte-identical)"
    echo ""
  else
    echo "  → FAIL (nondeterministic!)"
    FAILED=1
    echo ""
    echo "  First differing line:"
    diff "$out1" "$out2" | head -5 | sed 's/^/    /'
    echo ""
  fi
done

echo "======================================================================"
if [ $FAILED -eq 0 ]; then
  echo "RESULT: All ROMs produce deterministic output"
  exit 0
else
  echo "RESULT: Nondeterminism detected — transpiler is NOT deterministic"
  echo ""
  echo "This is critical: a cache on a nondeterministic producer silently"
  echo "bakes in wrong artifacts. The transpiler must be fixed before caching."
  exit 1
fi
