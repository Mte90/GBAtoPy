#!/usr/bin/env bash
# Hash-keyed transpile cache for GBAtoPy
#
# RATIONALE: Caching transpiled output speeds up verification sweeps. The cache key
# includes both ROM hash and binary hash, so a rebuilt binary automatically invalidates it.
#
# Usage:
#   ./scripts/verify/transpile_cache.sh <rom.gba> <output.py>
#
# Behavior:
#   - First run: transpiles ROM, stores in cache, copies to <output>, prints "MISS"
#   - Second run (same ROM + binary): copies from cache to <output>, prints "HIT"
#   - After binary rebuild: cache invalidates, prints "MISS" and retranspiles
#
# Cache location: .transpile-cache/ (gitignored)
# Key format: sha256(rom) + sha256(binary)
#
# Exit codes:
#   0 — Success (HIT or MISS)
#   1 — Error

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

CLI="$ROOT/target/release/gbatopy-cli"
CACHE_DIR="$ROOT/.transpile-cache"

usage() {
  echo "Usage: $0 <rom.gba> <output.py>"
  echo ""
  echo "Arguments:"
  echo "  rom.gba     — Path to GBA ROM file"
  echo "  output.py   — Output path for transpiled Python file"
  echo ""
  echo "Output: Prints 'HIT' (cache hit) or 'MISS' (cache miss + transpiled)"
  exit 1
}

# Build CLI if needed
if [ ! -x "$CLI" ]; then
  echo "Building release CLI..."
  cargo build -p gbatopy-cli --release
fi

# Check arguments
if [ $# -ne 2 ]; then
  usage
fi

ROM="$1"
OUTPUT="$2"

if [ ! -f "$ROM" ]; then
  echo "ERROR: ROM file not found: $ROM"
  exit 1
fi

# Ensure cache directory exists and is gitignored
mkdir -p "$CACHE_DIR"

# Verify git ignores the cache dir
if ! git check-ignore -q "$CACHE_DIR"; then
  echo "WARNING: .transpile-cache/ is not gitignored. Adding to .gitignore..."
  echo "" >> "$ROOT/.gitignore"
  echo "# Transpile cache" >> "$ROOT/.gitignore"
  echo ".transpile-cache/" >> "$ROOT/.gitignore"
fi

# Compute cache key
rom_hash=$(sha256sum "$ROM" | cut -d' ' -f1)
cli_hash=$(sha256sum "$CLI" | cut -d' ' -f1)
cache_key="${rom_hash}_${cli_hash}"
cache_entry="$CACHE_DIR/$cache_key.py"

# Debug: show key components (for verification)
echo "# Cache key components:" >&2
echo "#   ROM hash: $rom_hash" >&2
echo "#   CLI hash: $cli_hash" >&2
echo "#   Full key: $cache_key" >&2

# Check cache
if [ -f "$cache_entry" ]; then
  # Cache HIT
  cp "$cache_entry" "$OUTPUT"
  echo "HIT"
  exit 0
fi

# Cache MISS — transpile and store
echo "MISS"

# Create parent directory for output
mkdir -p "$(dirname "$OUTPUT")"

# Transpile
"$ROOT/target/release/gbatopy-cli" pipeline --rom "$ROM" --output "$OUTPUT" 2>/dev/null

# Store in cache
cp "$OUTPUT" "$cache_entry"

exit 0
