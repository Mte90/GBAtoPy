#!/bin/bash
# Tiered verification runner for GBAtoPy
# Usage: ./scripts/verify/tiers.sh <tier>
#   t0 — fmt + clippy + pytest
#   t1 — canary ROM (stripes)
#   t2 — 8-ROM mini-suite
#   t3 — 91-ROM full sweep
#   all — t0 then t1 then t2 (NOT t3)

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

# Color support (only if stdout is a TTY)
if [[ -t 1 ]]; then
    GREEN='\033[0;32m'
    RED='\033[0;31m'
    NC='\033[0m' # No Color
else
    GREEN=''
    RED=''
    NC=''
fi

print_header() {
    echo "======================================================================"
    echo "$1"
    echo "======================================================================"
}

print_pass() {
    echo -e "${GREEN}PASS${NC}: $1"
}

print_fail() {
    echo -e "${RED}FAIL${NC}: $1"
}

run_t0() {
    print_header "T0: Fast pre-commit gate (fmt + clippy + pytest)"
    
    # T0.1: cargo fmt --check
    echo "Running cargo fmt --check..."
    if ! cargo fmt --all --check; then
        print_fail "FMT FAIL - Run 'cargo fmt' to fix formatting"
        return 1
    fi
    print_pass "cargo fmt --check"
    
    # T0.2: cargo clippy
    echo "Running cargo clippy --all-targets -- -D warnings..."
    if ! cargo clippy --all-targets -- -D warnings; then
        print_fail "CLIPPY FAIL - Fix warnings and re-run"
        return 1
    fi
    print_pass "cargo clippy"
    
    # T0.3: pytest runtime tests
    echo "Running pytest on runtime tests..."
    if ! python3 -m pytest crates/gbatopy-cli/assets/gba_runtime/tests/ -q; then
        print_fail "PYTEST FAIL - Fix test failures"
        return 1
    fi
    print_pass "pytest runtime tests"
    
    print_pass "T0: PASS"
    return 0
}

run_t1() {
    local rom="${1:-stripes}"
    print_header "T1: Canary ROM test ($rom)"
    
    echo "Running Level 3 test on $rom..."
    local output
    if ! output=$(python3 scripts/run_tests.py --level 3 --rom "$rom" 2>&1); then
        echo "$output"
        print_fail "T1: FAIL ($rom did not pass)"
        return 1
    fi
    
    # Parse output for PASS/FAIL
    if echo "$output" | grep -q "PASS.*$rom"; then
        print_pass "$rom"
        print_pass "T1: PASS"
        return 0
    else
        echo "$output"
        print_fail "T1: FAIL ($rom did not pass)"
        return 1
    fi
}

run_t2() {
    print_header "T2: 8-ROM mini-suite (pre-commit gate)"
    
    local roms=("stripes" "mode3" "mode4" "window_midframe" "sprite-hmosaic" "song" "cascade7" "hello")
    local pass_count=0
    local fail_count=0
    local failed_roms=()
    
    echo "Running Level 3 tests on ${#roms[@]} gate ROMs..."
    echo ""
    
    for rom in "${roms[@]}"; do
        echo -n "  $rom: "
        if python3 scripts/run_tests.py --level 3 --rom "$rom" > /dev/null 2>&1; then
            echo -e "${GREEN}PASS${NC}"
            ((pass_count++))
        else
            echo -e "${RED}FAIL${NC}"
            ((fail_count++))
            failed_roms+=("$rom")
        fi
    done
    
    echo ""
    echo "Summary: $pass_count/${#roms[@]} passed"
    
    if [[ $fail_count -gt 0 ]]; then
        print_fail "Failed ROMs: ${failed_roms[*]}"
        print_fail "T2: FAIL ($pass_count/${#roms[@]} passed)"
        return 1
    fi
    
    print_pass "T2: PASS ($pass_count/${#roms[@]} passed)"
    return 0
}

run_t3() {
    print_header "T3: Full 91-ROM sweep"
    
    echo "Running Level 3 tests on all 91 ROMs (parallel 4)..."
    echo "This may take 15-20 minutes."
    echo ""
    
    if python3 scripts/run_tests.py --level 3 --parallel 4; then
        print_pass "T3: PASS"
        return 0
    else
        print_fail "T3: FAIL - Check test-reports/ for details"
        return 1
    fi
}

run_all() {
    print_header "Running T0 → T1 → T2 (excluding T3)"
    
    local overall_status=0
    
    if ! run_t0; then
        overall_status=1
        print_fail "Stopping: T0 failed"
    elif ! run_t1 stripes; then
        overall_status=1
        print_fail "Stopping: T1 failed"
    elif ! run_t2; then
        overall_status=1
        print_fail "Stopping: T2 failed"
    else
        print_pass "All tiers passed (T0, T1, T2)"
    fi
    
    return $overall_status
}

# Main
if [[ $# -ne 1 ]]; then
    echo "Usage: $0 <tier>"
    echo "  t0  — fmt + clippy + pytest"
    echo "  t1  — canary ROM (stripes)"
    echo "  t2  — 8-ROM mini-suite"
    echo "  t3  — 91-ROM full sweep"
    echo "  all — t0 then t1 then t2 (NOT t3)"
    exit 2
fi

tier="$1"

case "$tier" in
    t0)
        run_t0
        ;;
    t1)
        run_t1 "${2:-stripes}"
        ;;
    t2)
        run_t2
        ;;
    t3)
        run_t3
        ;;
    all)
        run_all
        ;;
    *)
        echo "Unknown tier: $tier"
        echo "Valid tiers: t0, t1, t2, t3, all"
        exit 2
        ;;
esac
