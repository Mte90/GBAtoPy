#!/usr/bin/env bash
# Rule AGENTS.md #23: a codegen/runtime fix that changes a ROM's pass/fail
# status MUST update docs/reference/test-roms.md in the same change.
#
# Usage: scripts/check/doc-sync.sh [<changed-file>...]
# Reads a list of changed files from argv or stdin (one per line).
# Exits non-zero if crates/ or gba_runtime/ changed but test-roms.md did not.
# F741: Also runs doc_edit_guard for staged .md files over 200 lines.
set -euo pipefail

changed=("$@")
if [[ $# -eq 0 ]]; then
    mapfile -t changed
fi

code_touched=0
docs_touched=0
for f in "${changed[@]}"; do
    case "$f" in
        crates/gbatopy-cli/assets/gba_runtime/*|crates/gbatopy-cli/src/*|crates/gbatopy-disasm/src/*)
            code_touched=1 ;;
        docs/reference/test-roms.md)
            docs_touched=1 ;;
    esac
done

if [[ $code_touched -eq 1 && $docs_touched -eq 0 ]]; then
    echo "FAIL: code under crates/ changed but docs/reference/test-roms.md was not updated (AGENTS.md rule #23)" >&2
    echo "Update the status table, summary counts, and the affected ROM row." >&2
    exit 1
fi

# F741: Run doc_edit_guard for staged .md files over 200 lines
# Check each .md file for line count collapse >20%
# Robustness: every command is failure-tolerant (|| true / 2>/dev/null) — a non-repo
# path (a fixture's absolute path, an untracked file) SKIPS the check, never kills the
# gate (the set -e must not fire inside the guard loop).
for f in "${changed[@]}"; do
    # Normalize path: remove leading ./ or /, handle relative paths
    norm_f=$(echo "$f" | sed 's|^\./||; s|^/||')
    if [[ "$norm_f" == *.md ]]; then
        # Only files that exist in the working tree at the repo-relative path (fixtures
        # with absolute paths resolve differently and skip)
        [[ -f "$norm_f" ]] || continue
        # Get pre-commit line count from git (HEAD version); untracked files skip
        pre_count=$(git show "HEAD:$norm_f" 2>/dev/null | awk 'END{print NR}' || true)
        pre_count=${pre_count:-0}
        if [[ "$pre_count" -gt 200 ]]; then
            cur_count=$(awk 'END{print NR}' "$norm_f" 2>/dev/null || echo 0)
            cur_count=${cur_count:-0}
            if [[ "$cur_count" -gt 0 ]]; then
                collapse_pct=$(awk -v p="$pre_count" -v c="$cur_count" 'BEGIN{d=(p-c)/p*100; print (d>20) ? "1" : "0"}')
                if [[ "$collapse_pct" == "1" ]]; then
                    echo "FAIL: doc file '$norm_f' collapsed from $pre_count to $cur_count lines (over 20% loss, threshold is 20%)" >&2
                    echo "This indicates a partial write or accidental truncation." >&2
                    exit 1
                fi
            fi
        fi
    fi
done

# The WORKPLAN header's drift guard (2026-12-16): whenever WORKPLAN.md is staged,
# the record line and the marginal list must match the latest full sweep report.
for f in "${changed[@]}"; do
    norm_f=$(echo "$f" | sed 's|^\./||')
    if [[ "$norm_f" == "WORKPLAN.md" ]]; then
        if ! python3 "$(dirname "${BASH_SOURCE[0]}")/verify_workplan_header.py" --verify; then
            echo "Commit blocked: the WORKPLAN header drifts from the latest full sweep." >&2
            exit 1
        fi
    fi
done

echo "OK: doc-sync rule satisfied (or no code changed). F741 guard passed."
exit 0
