#!/usr/bin/env bash
# Fail when the newest full L3 sweep reports more MARGINAL or FAIL ROMs than the recorded
# baseline. tiers.sh prints the MARGINAL count but exits 0 (only --strict is non-zero), so a
# 19 -> 30 MARGINAL drift reads green to any caller that checks the exit code. This gate
# makes the drift visible and exits non-zero.
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
REPORT="${1:-}"
STRICT=0
[[ "${2:-}" == "--strict" || "${1:-}" == "--strict" ]] && STRICT=1

# Recorded from the 2026-11-28 full sweep (test-reports/run_20261128_111534.json).
# Baseline re-recorded: MARGINAL 15→14, FAIL 0. The band shrank because F620's
# open-bus IO discard flipped pcmxx MARGINAL→PASS 1.35 (sweep run_20261128_172405,
# zero other movers): correctness-driven shrink, documented in F620/F622 rows.
MARGINAL_BASELINE=14
FAIL_BASELINE=0
if [[ -z "$REPORT" || "$REPORT" == "--strict" ]]; then
  # F625: prefer the doc-cited sweep (the stamped evidence anchor). Newest-on-disk is
  # wrong when reverted-tree sweeps exist on disk; the citation cannot be fooled.
  REPORT="$(python3 "$PROJECT_ROOT/scripts/check/current_sweep.py" 2>/dev/null || true)"
fi
if [[ -z "$REPORT" || "$REPORT" == "--strict" ]]; then
  # Fallback: pick the newest report that is a FULL sweep (pre-doc-citation compat).
  REPORT="$(python3 - "$PROJECT_ROOT/test-reports" <<'PY'
import glob, json, os, sys
cands = [(os.path.getmtime(f), f) for f in glob.glob(os.path.join(sys.argv[1], "run_*.json"))]
for _, f in sorted(cands, reverse=True):
    try:
        if json.load(open(f)).get("total_roms", 0) >= 90:
            print(f)
            break
    except Exception:
        continue
PY
)"
fi

if [[ -z "$REPORT" || ! -f "$REPORT" ]]; then
  echo "WARN: no full L3 report found; cannot check MARGINAL growth" >&2
  [[ $STRICT -eq 1 ]] && exit 1
  exit 0
fi

read -r MARG FAIL < <(python3 - "$REPORT" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]))
rows=r['roms']
marg=sum(1 for x in rows if x.get('level3_status')=='marginal')
fail=sum(1 for x in rows if x.get('level3_status')=='fail')
print(marg, fail)
PY
)

echo "MARGINAL/FAIL in $(basename "$REPORT"): ${MARG}/${FAIL} (baseline ${MARGINAL_BASELINE}/${FAIL_BASELINE})"

if (( FAIL > FAIL_BASELINE )); then
  echo "FAIL: ${FAIL} FAIL ROMs exceeds baseline ${FAIL_BASELINE}" >&2
  exit 1
fi
if (( MARG > MARGINAL_BASELINE )); then
  echo "FAIL: ${MARG} MARGINAL ROMs exceeds baseline ${MARGINAL_BASELINE} — quality debt grew" >&2
  exit 1
fi
echo "PASS: no growth in MARGINAL or FAIL"
