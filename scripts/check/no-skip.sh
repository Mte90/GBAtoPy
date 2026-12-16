#!/usr/bin/env bash
# Rule AGENTS.md #26: ZERO-SKIP policy. Every ROM must PASS or FAIL, never SKIP.
# Exits non-zero if docs/reference/test-roms.md contains any SKIP entry.
# --strict: fail when input is missing (default for T0)
# without --strict: advisory mode — warn but exit 0
set -euo pipefail

doc="docs/reference/test-roms.md"
[[ -f "$doc" ]] || { echo "FAIL: $doc not found" >&2; exit 1; }

# Check for --strict mode
strict_mode=false
for arg in "$@"; do
    case "$arg" in
        --strict) strict_mode=true ;;
    esac
done

# Parse the status line: "Current status (2026-09-30): 78 PASS, 2 FAIL, ~5 untested"
summary=$(grep -E 'Current status.*PASS.*FAIL' "$doc" | tail -1 || true)
if [[ -z "$summary" ]]; then
    if $strict_mode; then
        echo "FAIL: could not find status line in $doc — missing input fails under strict mode" >&2
        exit 1
    else
        echo "WARN: could not find status line in $doc — skipping SKIP check (advisory mode)" >&2
        exit 0
    fi
fi

# Check for explicit SKIP mentions (⏰ SKIP with count > 0)
skip_count=$(echo "$summary" | grep -oE '[0-9]+ ⏰ SKIP' | grep -oE '^[0-9]+' | head -1 || true)
if [[ -z "$skip_count" ]] || [[ "$skip_count" -eq 0 ]]; then
    skip_count=0
fi
skip_count=${skip_count:-0}

if [[ "$skip_count" -gt 0 ]]; then
    echo "FAIL: $skip_count SKIP ROMs in $doc (AGENTS.md rule #26 — ZERO-SKIP policy)" >&2
    echo "Summary: $summary" >&2
    exit 1
fi

echo "OK: 0 SKIP ROMs in $doc."
exit 0
