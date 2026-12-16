#!/usr/bin/env bash
# docs_anchored.sh - Advisory checker for unanchored capability claims in docs.
# Flags lines asserting a negative/limited capability about the system or its tools
# ("does not", "cannot", "unsupported") with no evidence anchor.
# ADVISORY ONLY - heuristic precision is too low to gate a build; triage by hand.
# Deliberately narrow: generic rule words (never/always/only/must) and past-tense
# status ("no longer") are excluded to keep the signal actionable.
set -euo pipefail

# Usage
usage() {
    echo "Usage: $0 [--strict]"
    echo "  --strict  Exit 1 if any unanchored claim found"
    echo ""
    echo "Scans docs/**/*.md, AGENTS.md, RUNBOOK.md for strong claims without evidence anchors."
    echo "An anchor is: file:line, backticked path, command, Verified:, docs/ reference, or markdown link."
    exit 0
}

# Parse args
strict=0
if [[ "${1:-}" == "--strict" ]]; then
    strict=1
elif [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
    usage
fi

# Files to scan
DOCS_DIR="/home/d.scasciafratte/gbatopy/docs"
ROOT="/home/d.scasciafratte/gbatopy"

# Build file list
mapfile -t files < <(find "$DOCS_DIR" -name "*.md" -type f 2>/dev/null; echo "$ROOT/AGENTS.md"; echo "$ROOT/RUNBOOK.md")

# Capability-claim patterns (case-insensitive) - only falsifiable assertions of fact
claim_regex='(does not|doesn.t|cannot|can.t|unsupported|not supported|does not exist|not implemented|is not supported)'

# Anchor patterns - exempt a line that cites file:line (any extension), a backticked
# token, a repo path, a Verified: marker, or a markdown link.
anchor_regex='(file:[0-9]|Verified:|docs/|crates/|scripts/|mgba/|\[[^]]*\]\([^)]*\)|[A-Za-z0-9_./-]+\.(py|rs|sh|md|lua|toml|json|png):[0-9]+|`[^`]+`)'

total_lines=0
flagged_lines=0
temp_file=$(mktemp)

for file in "${files[@]}"; do
    if [[ ! -f "$file" ]]; then
        continue
    fi
    
    # Count total lines
    file_lines=$(wc -l < "$file")
    total_lines=$((total_lines + file_lines))
    
    # Find lines with strong claims that lack anchors
    # Use grep -n to get line numbers, then filter
    while IFS=: read -r line_num line_text; do
        # Skip if line has an anchor
        if echo "$line_text" | grep -qiE "$anchor_regex" 2>/dev/null; then
            continue
        fi
        
        rel_path="${file#$ROOT/}"
        echo "$rel_path:$line_num: $line_text" >> "$temp_file"
    done < <(grep -niE "$claim_regex" "$file" 2>/dev/null || true)
done

# Output findings
cat "$temp_file"

# Count findings
flagged_lines=$(wc -l < "$temp_file")

# Print summary to stderr
echo "" >&2
echo "=== Summary ===" >&2
echo "Total lines examined: $total_lines" >&2
echo "Flagged lines: $flagged_lines" >&2
if [[ $total_lines -gt 0 ]]; then
    pct=$(awk "BEGIN {printf \"%.1f\", $flagged_lines * 100 / $total_lines}")
    echo "Flagged fraction: ~${pct}%" >&2
fi
echo "" >&2
echo "Top 10 files by findings:" >&2
if [[ $flagged_lines -gt 0 ]]; then
    cut -d: -f1 "$temp_file" | sort | uniq -c | sort -rn | head -10 >&2
fi
echo "" >&2

# Cleanup
rm -f "$temp_file"

# Exit code
if [[ $strict -eq 1 && $flagged_lines -gt 0 ]]; then
    exit 1
fi

exit 0
