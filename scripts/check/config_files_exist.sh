#!/usr/bin/env bash
# Gate: every [[tests]] rom_path in test-roms-config.toml must name an existing ROM
# file, unless listed in the documented allowlist (ROMs that need devkitARM to
# build and are tracked as future work). Silent config drift becomes loud.
set -euo pipefail
PROJECT_ROOT="$(cd "$(dirname "${0}")/../.." && pwd)"
cd "$PROJECT_ROOT"

ALLOWLIST="scripts/check/missing_rom_allowlist.txt"

tmp_missing="$(mktemp)"
python3 - "$tmp_missing" <<'PY'
import tomllib, os, sys
cfg = tomllib.load(open('test-roms-config.toml','rb'))
missing = []
for t in cfg.get('tests', []):
    p = t.get('rom_path','')
    if p and not os.path.exists(os.path.join('test_roms/roms', p)):
        missing.append(t.get('name') or p)
with open(sys.argv[1], 'w') as f:
    for m in sorted(missing):
        f.write(m + '\n')
PY

if [ ! -f "$ALLOWLIST" ]; then
  echo "ERROR: allowlist $ALLOWLIST missing" >&2
  rm -f "$tmp_missing"
  exit 2
fi

tmp_diff="$(mktemp)"
if ! diff -u "$ALLOWLIST" "$tmp_missing" > "$tmp_diff" 2>&1; then
  echo "FAIL: config-files drift (config rows naming missing ROMs differ from the allowlist):"
  cat "$tmp_diff"
  rm -f "$tmp_missing" "$tmp_diff"
  exit 1
fi

N=$(wc -l < "$tmp_missing")
echo "OK: all config rows match existing ROMs (allowlist: $N pending-build agb entries)"
rm -f "$tmp_missing" "$tmp_diff"
