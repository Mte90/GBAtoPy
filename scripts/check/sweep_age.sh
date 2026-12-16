#!/usr/bin/env bash
# Sweep age check: report staleness of the last full L3 sweep.
# Finds newest full-sweep report (total_roms > 2) in test-reports/run_*.json.
# Default: report only, exit 0.  --strict: exit 1 if age > N days (default 7, override with SWEEP_MAX_AGE_DAYS).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

REPORTS_DIR="${SWEEP_AGE_DIR:-$ROOT/test-reports}"

# Parse args
strict=0
if [ "${1:-}" = "--strict" ]; then strict=1; fi

# Find newest full-sweep report (total_roms > 2).
# Filenames embed a timestamp (run_YYYYMMDD_HHMMSS.json), so a reverse sort is
# newest-first; the previous version broke on the first glob match (oldest) instead.
newest_sweep=""
while IFS= read -r f; do
    [ -f "$f" ] || continue
    total_roms=$(python3 -c "import json; print(json.load(open('$f'))['total_roms'])" 2>/dev/null || echo "0")
    if [ "$total_roms" -gt 2 ]; then
        newest_sweep="$f"
        break
    fi
done < <(printf '%s\n' "$REPORTS_DIR"/run_*.json | sort -r)

if [ -z "$newest_sweep" ]; then
    if [ "$strict" -eq 1 ]; then
        echo "sweep_age: FAIL — no full-sweep report found (total_roms > 2) — missing input fails under strict mode"
        exit 1
    else
        echo "sweep_age: WARNING — no full-sweep report found (total_roms > 2) — advisory mode"
        exit 0
    fi
fi

sweep_id="$(basename "$newest_sweep" | sed 's/^run_//; s/\.json$//')"

# Read timestamp and counts
timestamp=$(python3 -c "import json; print(json.load(open('$newest_sweep'))['timestamp'])")
summary=$(python3 -c "import json; d=json.load(open('$newest_sweep')); s=d['summary']; print(f\"{s.get('level3_pass', '?')} {s.get('level3_fail', '?')} {s.get('level3_inconclusive', '?')}\")")
read -r pass_count fail_count inconclusive_count <<< "$summary"

# Calculate age in days
now_epoch=$(date +%s)
# Parse timestamp (format: 2026-11-17T09:27:49.946138)
sweep_epoch=$(date -d "${timestamp%%.*}" +%s 2>/dev/null || echo "0")
if [ "$sweep_epoch" -eq 0 ]; then
    echo "sweep_age: ERROR — could not parse timestamp: $timestamp"
    exit 1
fi

age_seconds=$((now_epoch - sweep_epoch))
age_days=$((age_seconds / 86400))

# Report
echo "sweep_age: last full sweep is $age_days day(s) old"
echo "  Report: $(basename "$newest_sweep")"
echo "  Timestamp: $timestamp"
echo "  L3 counts: PASS=$pass_count, FAIL=$fail_count, INCONCLUSIVE=$inconclusive_count"

# Strict mode: exit 1 if age > threshold
if [ "$strict" -eq 1 ]; then
    max_age="${SWEEP_MAX_AGE_DAYS:-7}"
    if [ "$age_days" -gt "$max_age" ]; then
        echo "sweep_age: FAIL — sweep is $age_days days old (threshold: $max_age days)"
        exit 1
    fi
    # Per-row freshness: a PASS row must cite the newest sweep, not an arbitrary past
    # date. 25 rows cited dates older than the current suite and 53 cited none; the
    # header alone could not tell a verified row from a stale one.
    if ! python3 "$ROOT/scripts/verify/stamp_row_evidence.py" --check > /dev/null 2>&1; then
        echo "sweep_age: FAIL — test-roms.md has PASS/MARGINAL rows not stamped with $sweep_id"
        python3 "$ROOT/scripts/verify/stamp_row_evidence.py" --check | head -8
        exit 1
    fi
    echo "sweep_age: OK — sweep age ($age_days days) within threshold ($max_age days)"
    echo "sweep_age: OK — every PASS/MARGINAL row cites $sweep_id"
fi

exit 0
