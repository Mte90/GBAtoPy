#!/bin/bash
# alias_dict_diff.sh - Detect drift in iwram_alias dicts between transpiled ROMs
#
# Rationale (retro 8.23): The iwram_alias dict is an unmonitored surface — codegen
# changes can seed wrong sources or silently revert corrections. Render-based
# sentinels are blind to wrong seeds that still render identically. This gate
# makes dict-level drift VISIBLE and FAILING.
#
# Usage:
#   ./scripts/check/alias_dict_diff.sh --baseline FILE --candidate FILE
#   ./scripts/check/alias_dict_diff.sh --baseline DIR --candidate DIR
#
# Exit codes:
#   0 — dicts are identical
#   1 — drift detected (prints drift table)
#   2 — usage error

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"

cd "$PROJECT_ROOT"

usage() {
    echo "Usage: $0 --baseline FILE/DIR --candidate FILE/DIR"
    echo "  Compares iwram_alias dicts between two transpiled ROMs or directories."
    echo ""
    echo "Options:"
    echo "  --baseline PATH    Baseline transpiled ROM file or directory"
    echo "  --candidate PATH   Candidate transpiled ROM file or directory"
    echo "  --help             Show this help"
    exit 2
}

BASELINE=""
CANDIDATE=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --baseline)
            BASELINE="$2"
            shift 2
            ;;
        --candidate)
            CANDIDATE="$2"
            shift 2
            ;;
        --help)
            usage
            ;;
        *)
            echo "Unknown option: $1"
            usage
            ;;
    esac
done

if [[ -z "$BASELINE" || -z "$CANDIDATE" ]]; then
    echo "ERROR: Both --baseline and --candidate are required"
    usage
fi

if [[ ! -e "$BASELINE" ]]; then
    echo "ERROR: Baseline path does not exist: $BASELINE"
    exit 2
fi

if [[ ! -e "$CANDIDATE" ]]; then
    echo "ERROR: Candidate path does not exist: $CANDIDATE"
    exit 2
fi

# Python script to extract and diff alias dicts
python3 - "$BASELINE" "$CANDIDATE" <<'PYEOF'
import sys
import ast
import os
from pathlib import Path

def extract_iwram_alias(py_file: str) -> dict:
    """Extract iwram_alias dict from a transpiled Python file using ast.literal_eval."""
    with open(py_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Find the iwram_alias = { ... } block
    # The dict is a literal Python dict assignment
    start_marker = "iwram_alias = {"
    start_idx = content.find(start_marker)
    if start_idx == -1:
        return {}
    
    # Find the opening brace
    brace_start = content.find('{', start_idx)
    if brace_start == -1:
        return {}
    
    # Find matching closing brace (handle nested structures if any)
    depth = 0
    end_idx = brace_start
    for i, ch in enumerate(content[brace_start:], brace_start):
        if ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                end_idx = i + 1
                break
    
    if depth != 0:
        print(f"WARNING: Unmatched braces in {py_file}", file=sys.stderr)
        return {}
    
    dict_str = content[brace_start:end_idx]
    
    try:
        result = ast.literal_eval(dict_str)
        if isinstance(result, dict):
            return result
        else:
            print(f"WARNING: iwram_alias is not a dict in {py_file}", file=sys.stderr)
            return {}
    except (ValueError, SyntaxError) as e:
        print(f"WARNING: Failed to parse iwram_alias in {py_file}: {e}", file=sys.stderr)
        return {}

def format_entry(key, value):
    """Format a dict entry for display."""
    if isinstance(value, tuple) and len(value) == 2:
        return f"{hex(key)}: (src={hex(value[0])}, len={value[1]})"
    return f"{hex(key)}: {value}"

def diff_dicts(baseline: dict, candidate: dict):
    """Compare two alias dicts and return added/removed/changed entries."""
    baseline_keys = set(baseline.keys())
    candidate_keys = set(candidate.keys())
    
    added = candidate_keys - baseline_keys
    removed = baseline_keys - candidate_keys
    common = baseline_keys & candidate_keys
    
    changed = []
    for key in common:
        if baseline[key] != candidate[key]:
            changed.append((key, baseline[key], candidate[key]))
    
    return added, removed, changed

def process_file(path: str):
    """Process a single transpiled ROM file."""
    return extract_iwram_alias(path)

def process_directory(dir_path: str):
    """Process all .py files in a directory and aggregate alias dicts."""
    aggregated = {}
    for py_file in Path(dir_path).glob("*.py"):
        alias_dict = extract_iwram_alias(str(py_file))
        if alias_dict:
            # Merge with filename prefix to avoid collisions
            rom_name = py_file.stem
            for key, value in alias_dict.items():
                aggregated[f"{rom_name}:{key}"] = value
    return aggregated

def main():
    baseline_path = sys.argv[1]
    candidate_path = sys.argv[2]
    
    # Determine if we're processing files or directories
    baseline_is_dir = os.path.isdir(baseline_path)
    candidate_is_dir = os.path.isdir(candidate_path)
    
    if baseline_is_dir != candidate_is_dir:
        print("ERROR: Both paths must be either files or directories", file=sys.stderr)
        sys.exit(2)
    
    # Extract alias dicts
    if baseline_is_dir:
        baseline_dict = process_directory(baseline_path)
        candidate_dict = process_directory(candidate_path)
        print(f"Comparing directories:")
        print(f"  Baseline: {baseline_path}")
        print(f"  Candidate: {candidate_path}")
    else:
        baseline_dict = process_file(baseline_path)
        candidate_dict = process_file(candidate_path)
        print(f"Comparing files:")
        print(f"  Baseline: {baseline_path}")
        print(f"  Candidate: {candidate_path}")
    
    print()
    
    # Compute diff
    added, removed, changed = diff_dicts(baseline_dict, candidate_dict)
    
    has_drift = bool(added or removed or changed)
    
    if not has_drift:
        print("✅ No drift detected — alias dicts are identical")
        sys.exit(0)
    
    # Print drift table
    print("❌ DRIFT DETECTED:")
    print()
    
    if removed:
        print("REMOVED entries (in baseline, not in candidate):")
        for key in sorted(removed):
            if baseline_is_dir:
                # Extract rom name from key
                rom_name, actual_key = key.split(':', 1)
                actual_key = int(actual_key, 16) if actual_key.startswith('0x') else int(actual_key)
                print(f"  - {rom_name}: {format_entry(actual_key, baseline_dict[key])}")
            else:
                print(f"  - {format_entry(key, baseline_dict[key])}")
        print()
    
    if added:
        print("ADDED entries (in candidate, not in baseline):")
        for key in sorted(added):
            if baseline_is_dir:
                rom_name, actual_key = key.split(':', 1)
                actual_key = int(actual_key, 16) if actual_key.startswith('0x') else int(actual_key)
                print(f"  + {rom_name}: {format_entry(actual_key, candidate_dict[key])}")
            else:
                print(f"  + {format_entry(key, candidate_dict[key])}")
        print()
    
    if changed:
        print("CHANGED entries:")
        for key, old_val, new_val in sorted(changed):
            if baseline_is_dir:
                rom_name, actual_key = key.split(':', 1)
                actual_key = int(actual_key, 16) if actual_key.startswith('0x') else int(actual_key)
                print(f"  ~ {rom_name}: {hex(actual_key)}")
                print(f"      OLD: src={hex(old_val[0])}, len={old_val[1]}")
                print(f"      NEW: src={hex(new_val[0])}, len={new_val[1]}")
            else:
                print(f"  ~ {hex(key)}")
                print(f"      OLD: src={hex(old_val[0])}, len={old_val[1]}")
                print(f"      NEW: src={hex(new_val[0])}, len={new_val[1]}")
        print()
    
    # Summary
    total_drift = len(added) + len(removed) + len(changed)
    print(f"Summary: {len(removed)} removed, {len(added)} added, {len(changed)} changed ({total_drift} total)")
    
    sys.exit(1)

if __name__ == "__main__":
    main()
PYEOF
