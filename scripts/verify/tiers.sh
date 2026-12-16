#!/bin/bash
# Tiered verification runner for GBAtoPy
# Usage: ./scripts/verify/tiers.sh <tier>
#   t0 — fmt + clippy + pytest + docs_paths
#   t1 — canary ROM (stripes)
#   t2 — 8-ROM mini-suite
#   t3 — 91-ROM full sweep
#   all — t0 then t1 then t2 (NOT t3)

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$PROJECT_ROOT"

# Color support (only if stdout is a TTY)
if [[ -t 1 ]]; then
    YELLOW='\033[0;33m'
    GREEN='\033[0;32m'
    RED='\033[0;31m'
    NC='\033[0m' # No Color
else
    YELLOW=''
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

print_warn() {
    echo -e "${YELLOW:-}$1${NC:-}"
}

run_t0() {
    print_header "T0: Fast pre-commit gate (fmt + clippy + pytest + docs + sweep age + gate self-test)"
    
    # T0.0: preflight resource check (host crash prevention — AGENTS.md rules 39-42)
    echo "Running preflight resource check..."
    if ! bash scripts/check/preflight_resources.sh; then
        print_fail "PREFLIGHT RESOURCES FAIL - swap/tmpfs exhausted or too many opencode instances"
        return 1
    fi
    print_pass "preflight_resources"
    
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
    
    # T0.2b: cargo unit tests (ROM canaries never run these — a stale unit
    # test expectation hid at HEAD for days until 2026-11-26's c7686de fix)
    echo "Running cargo test -p gbatopy-cli..."
    if ! cargo test -p gbatopy-cli; then
        print_fail "CARGO TEST FAIL - fix unit test failures before commit"
        return 1
    fi
    print_pass "cargo unit tests"
    # T0.3: pytest runtime tests
    echo "Running pytest on runtime tests..."
    if ! python3 -m pytest crates/gbatopy-cli/assets/gba_runtime/tests/ -q; then
        print_fail "PYTEST FAIL - Fix test failures"
        return 1
    fi
    print_pass "pytest runtime tests"
    
    # T0.4: docs phantom-path check
    echo "Running docs_paths check..."
    if ! bash scripts/check/docs_paths.sh --strict; then
        print_fail "DOCS_PATHS FAIL - stale path reference in docs"
        return 1
    fi
    print_pass "docs_paths"

    # T0.5: sweep freshness (a PASS older than the threshold is not evidence)
    echo "Running sweep_age check..."
    if ! bash scripts/check/sweep_age.sh --strict; then
        print_fail "SWEEP_AGE FAIL - last full L3 sweep is stale; run scripts/run_tests.py --level 3"
        return 1
    fi
    print_pass "sweep_age"

    # T0.5b: MARGINAL/FAIL growth (tiers.sh prints MARGINAL but exits 0, so a drift was invisible)
    echo "Running marginal_growth check..."
    if ! bash scripts/check/marginal_growth.sh --strict; then
        print_fail "MARGINAL_GROWTH FAIL - quality debt grew since the recorded baseline"
        return 1
    fi
    print_pass "marginal_growth"

    # T0.6: gate self-test (every gate must reject a known-bad input)
    echo "Running gate negative-test suite..."
    # T0.5c: status/detail integrity (F649 — a comparator FAIL recorded as pass
    # is the class that poisons every sweep; audit the LATEST report every T0 run)
    LATEST_REPORT=$(ls -t test-reports/run_*.json 2>/dev/null | head -1)
    if [ -n "$LATEST_REPORT" ]; then
        if ! python3 scripts/check/status_detail_audit.py --report "$LATEST_REPORT" > /dev/null 2>&1; then
            print_fail "status_detail_audit: the latest report ($LATEST_REPORT) contains status/detail contradictions (the F649 class — a liar row)"
            exit 1
        fi
        print_pass "status_detail_audit (latest: $(basename "$LATEST_REPORT"))"
    fi
    if ! bash scripts/check/gates_selftest.sh > /dev/null 2>&1; then
        print_fail "GATES_SELFTEST FAIL - a gate passes input it should reject"
        return 1
    fi
    print_pass "gates_selftest"

    # T0.6b: config-file existence (config rows naming missing ROMs must be loud + allowlisted)
    echo "Running config-files check..."
    if ! bash scripts/check/config_files_exist.sh; then
        print_fail "CONFIG_FILES FAIL - test config names missing ROMs outside the allowlist"
        return 1
    fi
    print_pass "config_files"

    # T0.6c: no stray debug probes in source (AGENTS.md rule 14)
    echo "Running no-debug-probes check..."
    if ! bash scripts/check/no-debug-probes.sh; then
        print_fail "NO_DEBUG_PROBES FAIL - stray print(f\"PC=...\") probes in source"
        return 1
    fi
    print_pass "no-debug-probes"

    # T0.6d: binary freshness (prevents stale-binary phantom bugs from include_str! tracking)
    echo "Running ensure-fresh-build check..."
    if ! bash scripts/verify/ensure_fresh_build.sh; then
        print_fail "ENSURE_FRESH_BUILD FAIL - binary stale or build failed"
        return 1
    fi
    print_pass "ensure_fresh_build"

    # T0.7: standalone-ness check on a canary ROM
    echo "Running standalone check on stripes..."
    local tmp_dir=$(mktemp -d)
    local tmp_rom="$tmp_dir/stripes.py"
    local CLI_BIN="$PROJECT_ROOT/target/release/gbatopy-cli"
    
    # Transpile stripes to temp location
    if ! "$CLI_BIN" pipeline \
        --rom test_roms/roms/stripes.gba \
        --output "$tmp_rom" > /dev/null 2>&1; then
        print_fail "STANDALONE_CHECK FAIL - transpile failed"
        rm -rf "$tmp_dir"
        return 1
    fi
    
    # Check for unguarded external imports (hard violations only)
    if ! python3 scripts/verify/check_standalone.py --strict "$tmp_rom" > /dev/null 2>&1; then
        print_fail "STANDALONE_CHECK FAIL - generated output has unguarded external imports"
        rm -rf "$tmp_dir"
        return 1
    fi
    
    rm -rf "$tmp_dir"
    print_pass "standalone check (stripes)"

    # T0.8: stub marker check on transpiled output
    echo "Running stub_metric check on stripes..."
    if ! python3 scripts/check/stub_metric.py --rom stripes --runtime-only > /dev/null 2>&1; then
        print_fail "STUB_METRIC FAIL - stub markers exceed threshold in generated output"
        return 1
    fi
    print_pass "stub_metric (stripes)"

    # T0.9: generated output compile check
    echo "Running generated compile check on stripes..."
    if ! python3 scripts/check/generated_compile.py --rom stripes > /dev/null 2>&1; then
        print_fail "GENERATED_COMPILE FAIL - transpiled output has syntax errors"
        return 1
    fi
    print_pass "generated_compile (stripes)"

    # T0.10: runtime duplicate function check
    echo "Running runtime_duplicates check..."
    if ! python3 scripts/check/runtime_duplicates.py > /dev/null 2>&1; then
        print_fail "RUNTIME_DUPLICATES FAIL - new duplicated function definitions detected"
        return 1
    fi
    print_pass "runtime_duplicates"

    # T0.11: no-SKIP policy check (AGENTS.md rule #26)
    echo "Running no-skip check..."
    if ! bash scripts/check/no-skip.sh --strict > /dev/null 2>&1; then
        print_fail "NO_SKIP FAIL - docs contain SKIP entries (forbidden by AGENTS.md rule #26)"
        return 1
    fi
    print_pass "no-skip"

    # T0.12: golden structural integrity check
    echo "Running goldens_ok check..."
    if ! bash scripts/check/goldens_ok.sh > /dev/null 2>&1; then
        print_fail "GOLDENS_OK FAIL - golden files have structural issues"
        return 1
    fi
    print_pass "goldens_ok"

    # T0.13: doc consistency (rule 25 enforcement — test-roms.md counts, symbols,
    # headings and category trailers vs the latest sweep JSON)
    echo "Running doc-consistency check..."
    if ! python3 scripts/verify/sync_doc_counts.py --strict > /dev/null 2>&1; then
        print_fail "DOC_CONSISTENCY FAIL - test-roms.md disagrees with itself or the latest sweep (run sync_doc_counts.py for the detail)"
        return 1
    fi
    print_pass "doc_consistency"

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
    print_header "T2: 11-ROM mini-suite (pre-commit gate)"
    
    # T2 ROMs: cover modes 0,3,4; windows; sprites; audio; IRQ; affine BGs; per-line draw
    local roms=("stripes" "mode3" "mode4" "window_midframe" "sprite-hmosaic" "song" "cascade7" "hello" "irq-delay" "mode2" "line_timing")
    local pass_count=0
    local fail_count=0
    local marginal_count=0
    local marginal_roms=()
    local failed_roms=()
    
    echo "Running Level 3 tests on ${#roms[@]} gate ROMs..."
    echo ""
    
    # Exit code alone is not enough: run_tests.py exits 0 for a MARGINAL ROM too, so
    # reading only $? would print PASS for a render that is above the pass bar and is
    # not certified (F457/F459). The status word is what distinguishes them.
    for rom in "${roms[@]}"; do
        echo -n "  $rom: "
        if python3 scripts/run_tests.py --level 3 --rom "$rom" > /tmp/gbatopy/tiers_t2_rom.log 2>&1; then
            if grep -q "L3:MARGINAL" /tmp/gbatopy/tiers_t2_rom.log; then
                echo -e "${YELLOW}MARGINAL${NC}"
                marginal_count=$((marginal_count + 1))
                marginal_roms+=("$rom")
            else
                echo -e "${GREEN}PASS${NC}"
                pass_count=$((pass_count + 1))
            fi
        else
            echo -e "${RED}FAIL${NC}"
            fail_count=$((fail_count + 1))
            failed_roms+=("$rom")
        fi
    done
    
    echo ""
    echo "Summary: $pass_count/${#roms[@]} passed"
    if [[ ${marginal_count:-0} -gt 0 ]]; then
        echo -e "${YELLOW}MARGINAL (above the 5% pass bar, not certified): ${marginal_roms[*]}${NC}"
    fi
    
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
    
    # The exit code alone cannot be trusted to mean "certified": run_tests.py returns 0
    # when no ROM hard-FAILs, so a suite with 20 MARGINALs would read as PASS. Read the
    # summary and print the honest word. MARGINAL does not block (exit 0) but must never
    # be labelled PASS; only --strict makes it non-zero.
    local log; log=$(mktemp)
    python3 scripts/run_tests.py --level 3 --parallel 4 --json test-reports/t3.json 2>&1 | tee "$log"
    local rc=${PIPESTATUS[0]}
    local marg fail
    marg=$(grep -oE "[0-9]+ MARGINAL" "$log" | head -1 | grep -oE "[0-9]+" || echo 0)
    fail=$(python3 -c "
import json
try:
    d=json.load(open('test-reports/t3.json'))
    print(sum(1 for r in d['roms'] if r.get('level3_status')=='fail'))
except Exception:
    print(-1)" 2>/dev/null || echo -1)
    rm -f "$log"
    if [ "$rc" -ne 0 ] || [ "$fail" -gt 0 ]; then
        print_fail "T3: FAIL - Check test-reports/ for details"
        return 1
    elif [ "${marg:-0}" -gt 0 ]; then
        print_warn "T3: MARGINAL - ${marg} ROM(s) above the 5% pass bar are not certified"
        return 0
    else
        print_pass "T3: PASS"
        return 0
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
    echo "  t0  — fmt + clippy + pytest + docs_paths"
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
    audio)
        # F638/F640: the audio spectral harness — OPT-IN, deliberately OUTSIDE the
        # integrity tiers: honest baseline (2026-11-29) is 4 PASS / 0 FAIL / 7 SKIP.
        # The earlier '50% fidelity gap' was a harness artifact (capture pipeline +
        # codec rail bug), never real. This tier stays opt-in because it is slow,
        # has a SKIP class (both-silent goldens), and golden-onset questions remain.
        # Run manually when working APU rows:
        #   python3 scripts/run_audio_tests.py [--rom NAME|--list]
        echo "[audio] opt-in spectral tier — see the F638/F640 note in tiers.sh header"
        if [[ -n "${2:-}" ]]; then
            python3 "$PROJECT_ROOT/scripts/run_audio_tests.py" "$2"
        else
            python3 "$PROJECT_ROOT/scripts/run_audio_tests.py"
        fi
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
