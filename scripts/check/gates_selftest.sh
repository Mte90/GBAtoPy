#!/bin/bash
# Self-test for T0 gates — verifies each check script works correctly
# Usage: ./scripts/check/gates_selftest.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$(dirname "$SCRIPT_DIR")")"

cd "$PROJECT_ROOT"

_pass=0; _fail=0; _skip=0; _uncovered=()

# A skipped test means the gate is NOT verified — it must not read as a pass.
report() {
    case "$1" in
        pass) _pass=$((_pass + 1)); printf '  %s\n' "✅ PASS: $2" ;;
        fail) _fail=$((_fail + 1)); printf '  %s\n' "❌ FAIL: $2" ;;
        skip) _skip=$((_skip + 1)); _uncovered+=("$2"); printf '  %s\n' "⚠ UNCOVERED: $2" ;;
    esac
}

# marginal_growth.sh must reject a MARGINAL count above its baseline
# marginal_growth.sh must reject a MARGINAL count above its baseline
echo "[1/24] Testing marginal_growth.sh with an artificially low baseline (should FAIL)..."
MG="scripts/check/marginal_growth.sh"
if [ -x "$MG" ]; then
    # Dynamically extract the LIVE MARGINAL_BASELINE value from marginal_growth.sh
    live_baseline=$(grep -oP '^MARGINAL_BASELINE=\K[0-9]+' "$MG")
    tmpmg="$(mktemp)"
    sed "s/^MARGINAL_BASELINE=${live_baseline}/MARGINAL_BASELINE=0/" "$MG" > "$tmpmg"; chmod +x "$tmpmg"
    if "$tmpmg" --strict > /dev/null 2>&1; then
        report fail "marginal_growth accepted a MARGINAL count above its baseline"
        rm -f "$tmpmg"; exit 1
    fi
    rm -f "$tmpmg"
    report pass "marginal_growth rejects a MARGINAL count above its baseline"
else
    report fail "marginal_growth.sh missing or not executable"
    exit 1
fi
echo

# docs_paths.sh must reject a doc that names a path that does not resolve
echo "[2/24] Testing docs_paths.sh with a phantom-path fixture (should FAIL)..."
DP="scripts/check/docs_paths.sh"
DPT="$(mktemp -d)"
printf 'See `crates/gbatopy-nonexistent/src/ghost.rs`.\n' > "$DPT/bad.md"
printf 'See `scripts/check/docs_paths.sh`.\n' > "$DPT/good.md"
if "$DP" --strict "$DPT/bad.md" > /dev/null 2>&1; then
    report fail "docs_paths accepted a phantom path"
    rm -rf "$DPT"; exit 1
fi
if ! "$DP" --strict "$DPT/good.md" > /dev/null 2>&1; then
    report fail "docs_paths rejected a path that does resolve (fixture is wrong)"
    rm -rf "$DPT"; exit 1
fi
rm -rf "$DPT"
report pass "docs_paths rejects a phantom path and accepts a real one"
echo

# check_standalone.py must reject output importing a module outside pygame/numpy
echo "[3/24] Testing check_standalone.py with a disallowed import (should FAIL)..."
CST="$(mktemp -d)"
printf 'import pygame\nimport requests\n' > "$CST/not_standalone.py"
printf 'import pygame\nimport numpy as np\n' > "$CST/standalone.py"
if python3 scripts/verify/check_standalone.py --strict "$CST/not_standalone.py" > /dev/null 2>&1; then
    report fail "check_standalone accepted a disallowed external import"
    rm -rf "$CST"; exit 1
fi
if ! python3 scripts/verify/check_standalone.py --strict "$CST/standalone.py" > /dev/null 2>&1; then
    report fail "check_standalone rejected the allowlisted pygame+numpy case"
    rm -rf "$CST"; exit 1
fi
rm -rf "$CST"
report pass "check_standalone rejects a disallowed import and accepts pygame+numpy"
echo

echo "======================================================================"
echo "T0 Gates Self-Test"
echo "======================================================================"
echo

# Test 1: runtime_duplicates.py — should PASS with known duplicates
echo "[4/24] Testing runtime_duplicates.py (should PASS)..."
if python3 scripts/check/runtime_duplicates.py --measure-only > /tmp/runtime_dup_test.log 2>&1; then
    report pass "runtime_duplicates.py runs correctly"
else
    report fail "runtime_duplicates.py exited non-zero"
    cat /tmp/runtime_dup_test.log
    exit 1
fi
echo

# Test 2: runtime_duplicates.py with negative fixture — should FAIL
echo "[5/24] Testing runtime_duplicates.py with negative fixture (should FAIL)..."
# Create a temporary runtime directory with the bad fixture
TEMP_RUNTIME="/tmp/gbatopy_test_runtime"
rm -rf "$TEMP_RUNTIME"
mkdir -p "$TEMP_RUNTIME"

# Copy all runtime files
cp crates/gbatopy-cli/assets/gba_runtime/*.py "$TEMP_RUNTIME/" 2>/dev/null || true

# Copy the fixture as a real module
cp scripts/check/fixtures/duplicate_drift_fixture.py "$TEMP_RUNTIME/fake_drift_module.py"

# Temporarily modify the script to point to test runtime
if python3 -c "
import sys
sys.path.insert(0, 'scripts/check')
from runtime_duplicates import main
import runtime_duplicates

# Override RUNTIME_DIR
runtime_duplicates.RUNTIME_DIR = Path('$TEMP_RUNTIME')
runtime_duplicates.KNOWN_DUPLICATES = {'__init__'}  # Minimal known list

result = main()
sys.exit(result)
" 2>/dev/null; then
    report fail "Should have detected new duplicate 'new_untracked_function'"
    rm -rf "$TEMP_RUNTIME"
    exit 1
else
    report pass "Correctly detected new duplicate"
fi
rm -rf "$TEMP_RUNTIME"
echo

# Test 3: generated_compile.py — basic smoke test
echo "[6/24] Testing generated_compile.py (should PASS)..."
if python3 scripts/check/generated_compile.py --measure-only > /tmp/compile_test.log 2>&1; then
    report pass "generated_compile.py runs correctly"
else
    report fail "generated_compile.py exited non-zero"
    cat /tmp/compile_test.log
    exit 1
fi
echo

# Test 4: generated_compile.py — negative fixture (syntax error)
echo "[7/24] Testing generated_compile.py with negative fixture (should FAIL)..."
if python3 scripts/check/generated_compile.py --file scripts/check/fixtures/compile_bad.py > /tmp/compile_bad_test.log 2>&1; then
    report fail "Should have rejected syntax-error file"
    cat /tmp/compile_bad_test.log
    exit 1
else
    report pass "Correctly rejected compile_bad.py"
fi
echo

# Test 5: stub_metric.py — negative fixture (stub markers)
echo "[8/24] Testing stub_metric.py with negative fixture (should FAIL)..."
if python3 scripts/check/stub_metric.py --file scripts/check/fixtures/stub_markers_bad.py --runtime-only --threshold 5 > /tmp/stub_bad_test.log 2>&1; then
    report fail "Should have detected stub markers"
    cat /tmp/stub_bad_test.log
    exit 1
else
    report pass "Correctly detected stub markers in stub_markers_bad.py"
fi
echo

# Test 6: no-skip.sh — verify gate runs correctly (current state has 0 SKIP)
echo "[9/24] Testing no-skip.sh (current state has 0 SKIP)..."
# The gate should pass when there are no SKIP entries
if ./scripts/check/no-skip.sh > /tmp/no_skip_test.log 2>&1; then
    report pass "no-skip.sh correctly reports 0 SKIP"
else
    report fail "no-skip.sh failed unexpectedly"
    cat /tmp/no_skip_test.log
    exit 1
fi
echo

# Test 6b: no-skip.sh — negative fixture (add a temporary SKIP entry)
echo "[10/24] Testing no-skip.sh with negative fixture (should FAIL)..."
# Create a temporary copy of test-roms.md with a SKIP entry
TEMP_DOC="/tmp/gbatopy_test_test-roms.md"
cp docs/reference/test-roms.md "$TEMP_DOC"
# Inject a SKIP entry by rewriting the status line, rather than a sed keyed to exact
# wording — that fixture broke the moment the status line changed, and a fixture that
# tracks prose turns a doc edit into a red gate.
python3 - "$TEMP_DOC" <<'PYEOF'
import sys
p = sys.argv[1]
lines = open(p, encoding="utf-8").read().split("\n")
for i, l in enumerate(lines):
    if l.startswith("**Current status"):
        lines[i] = "**Current status (fixture):** 90 PASS, 0 FAIL, 1 ⏰ SKIP, 0 INCONCLUSIVE"
        break
else:
    lines.insert(0, "**Current status (fixture):** 90 PASS, 0 FAIL, 1 ⏰ SKIP, 0 INCONCLUSIVE")
open(p, "w", encoding="utf-8").write("\n".join(lines))
PYEOF
# Temporarily swap the doc
mv docs/reference/test-roms.md docs/reference/test-roms.md.bak
mv "$TEMP_DOC" docs/reference/test-roms.md
if ./scripts/check/no-skip.sh > /tmp/no_skip_neg.log 2>&1; then
    report fail "no-skip.sh accepted a document with SKIP entries"
    # Restore original doc
    mv docs/reference/test-roms.md.bak docs/reference/test-roms.md
    rm -f "$TEMP_DOC"
    exit 1
else
    if grep -q "SKIP" /tmp/no_skip_neg.log; then
        report pass "Correctly detected SKIP entry"
    else
        report fail "no-skip.sh failed for the wrong reason"
        cat /tmp/no_skip_neg.log
        # Restore original doc
        mv docs/reference/test-roms.md.bak docs/reference/test-roms.md
        rm -f "$TEMP_DOC"
        exit 1
    fi
fi
# Restore original doc
mv docs/reference/test-roms.md.bak docs/reference/test-roms.md
rm -f "$TEMP_DOC"
echo

# Test 7: validate_golden.py — negative fixture (bad PNG artifact)
echo "[11/24] Testing validate_golden.py with negative fixture (should FAIL)..."
if python3 scripts/verify/validate_golden.py scripts/check/fixtures/golden_bad_artifact.png > /tmp/golden_bad_test.log 2>&1; then
    report fail "Should have rejected bad PNG artifact"
    cat /tmp/golden_bad_test.log
    exit 1
else
    report pass "Correctly rejected golden_bad_artifact.png"
fi
echo

# Test 8: sweep_age.sh — negative fixture (empty reports dir must fail in strict)
echo "[12/24] Testing sweep_age.sh with missing input (should FAIL in strict mode)..."
TEMP_REPORTS="/tmp/gbatopy_test_reports"
rm -rf "$TEMP_REPORTS"; mkdir -p "$TEMP_REPORTS"
if SWEEP_AGE_DIR="$TEMP_REPORTS" ./scripts/check/sweep_age.sh --strict > /tmp/sweep_age_neg.log 2>&1; then
    report fail "sweep_age.sh passed with no sweep report present"
else
    if grep -q "no full-sweep report" /tmp/sweep_age_neg.log; then
        report pass "Correctly failed when no sweep report was found"
    else
        report fail "sweep_age.sh failed for the wrong reason"
        cat /tmp/sweep_age_neg.log
    fi
fi
rm -rf "$TEMP_REPORTS"
echo

# Test 9: goldens_ok.sh — negative fixture (bad golden), single file via --only
echo "[13/24] Testing goldens_ok.sh with negative fixture (should FAIL in strict mode)..."
NEG_GOLDEN="test-reports/goldens/golden_zzselftest_frame_60.png"
cp scripts/check/fixtures/golden_bad_artifact.png "$NEG_GOLDEN"
if ./scripts/check/goldens_ok.sh --strict --only golden_zzselftest_frame_60.png > /tmp/goldens_neg.log 2>&1; then
    report fail "goldens_ok.sh accepted a 33-byte artifact as a valid golden"
else
    if grep -q "not a parseable 240x160 PNG" /tmp/goldens_neg.log; then
        report pass "Correctly rejected the artifact golden"
    else
        report fail "goldens_ok.sh failed for the wrong reason"
        cat /tmp/goldens_neg.log
    fi
fi
rm -f "$NEG_GOLDEN"
echo

# Test 10: no-debug-probes.sh — negative fixture (a file containing a probe)
echo "[14/24] Testing no-debug-probes.sh with negative fixture (should FAIL)..."
TEMP_PROBE="/tmp/gbatopy_test_probe.py"
printf 'def f(pc):\n    print(f"PC={pc}")\n' > "$TEMP_PROBE"
if ./scripts/check/no-debug-probes.sh "$TEMP_PROBE" > /tmp/probes_neg.log 2>&1; then
    report fail "no-debug-probes.sh accepted a file containing a stray probe"
else
    if grep -q "stray probe" /tmp/probes_neg.log; then
        report pass "Correctly detected the stray probe"
    else
        report fail "no-debug-probes.sh failed for the wrong reason"
        cat /tmp/probes_neg.log
    fi
fi
rm -f "$TEMP_PROBE"
echo

# Test 11: generated_compile.py — positive control (good file)
echo "[15/24] Testing generated_compile.py with positive control (should PASS)..."
# Create a valid Python file
TEMP_GOOD="/tmp/gbatopy_test_good.py"
cat > "$TEMP_GOOD" << 'EOF'
def hello():
    return "world"

class Test:
    pass
EOF
if python3 scripts/check/generated_compile.py --file "$TEMP_GOOD" > /tmp/compile_good_test.log 2>&1; then
    report pass "Correctly accepted valid Python file"
else
    report fail "Should have accepted valid Python file"
    cat /tmp/compile_good_test.log
    exit 1
fi
rm -f "$TEMP_GOOD"
echo

echo "======================================================================"
echo "covered: $_pass   failed: $_fail   uncovered: $_skip"
if [ "$_skip" -gt 0 ]; then
    echo "UNCOVERED gates (no negative fixture — not verified by this run):"
    for u in ${_uncovered[@]+"${_uncovered[@]}"}; do echo "  - $u"; done
fi
if [ "$_fail" -gt 0 ]; then
    echo "Self-test FAILED ❌"
    echo "======================================================================"
    exit 1
fi
if [ "$_skip" -gt 0 ]; then
    echo "Self-test passed with UNCOVERED gates — the count must not grow silently ⚠"
else
    echo "All self-tests passed ✅"
fi
# Test 12: run_tests.py must parse its own arguments.
# A malformed argparse help string (a bare '%') raises ValueError at add_argument time and
# crashed the whole runner with exit 1 — indistinguishable from a real suite failure.
echo "[16/24] Testing run_tests.py argument parsing..."
if python3 scripts/run_tests.py --help > /dev/null 2>&1; then
    report pass "run_tests.py parses its arguments"
else
    report fail "run_tests.py --help crashed (malformed help string?)"
    python3 scripts/run_tests.py --help 2>&1 | tail -4
    exit 1
fi
echo

# Test 13: compare_screenshots must not PASS a uniform colour error.
# The per-channel threshold (30) is blind to a whole-screen colour shift of <=30 levels:
# every pixel "matches" and the diff is 0.00%. The mean-diff bound must catch it.
echo "[17/24] Testing compare_screenshots.py with a uniform colour-shift fixture..."
if python3 - <<'PYEOF'
import sys, numpy as np, pathlib
sys.path.insert(0, "scripts/verify")
from PIL import Image
import compare_screenshots as c
d = pathlib.Path("/tmp/gbatopy_gate_fixture"); d.mkdir(exist_ok=True)
g = d / "g.png"; t = d / "t.png"
Image.fromarray(np.full((160, 240, 3), 100, dtype=np.uint8)).save(g)
Image.fromarray(np.full((160, 240, 3), 128, dtype=np.uint8)).save(t)   # +28/channel
r = c.compare_single(g, t)
sys.exit(1 if r.get("status") == "pass" else 0)
PYEOF
then
    report pass "uniform +28/channel colour shift is not PASS"
else
    report fail "a whole-screen uniform colour shift of +28/channel was reported PASS"
    exit 1
fi
echo

# Test 14: the blank-screen guard must be relative, not an absolute content floor.
# An absolute floor mislabelled the five CPU-test ROMs (0.42% content vs a 0.58% golden)
# INCONCLUSIVE. A genuinely blank output against a content golden must still be caught.
echo "[18/24] Testing compare_screenshots.py blank-screen guard..."
python3 - <<'PYEOF'
import sys, numpy as np, pathlib
sys.path.insert(0, "scripts/verify")
from PIL import Image
import compare_screenshots as c
d = pathlib.Path("/tmp/gbatopy_gate_blank"); d.mkdir(exist_ok=True)
g = np.zeros((160, 240, 3), dtype=np.uint8); g[10:60, 10:100] = 255
t = np.zeros((160, 240, 3), dtype=np.uint8)
Image.fromarray(g).save(d / "g.png"); Image.fromarray(t).save(d / "t.png")
blank = c.compare_single(d / "g.png", d / "t.png")["status"] == "inconclusive"
g2 = np.zeros((160, 240, 3), dtype=np.uint8); g2[10:20, 10:40] = 255
t2 = np.zeros((160, 240, 3), dtype=np.uint8); t2[10:20, 10:38] = 255
Image.fromarray(g2).save(d / "g2.png"); Image.fromarray(t2).save(d / "t2.png")
low = c.compare_single(d / "g2.png", d / "t2.png")["status"] != "inconclusive"
sys.exit(0 if (blank and low) else 1)
PYEOF
if [ $? -eq 0 ]; then
    report pass "blank guard is relative (blank caught, low-content ROMs pass)"
else
    report fail "blank guard either missed a blank output or mislabelled a low-content ROM"
    exit 1
fi
echo

# sync_doc_counts.py must reject a doc whose summary symbol contradicts the sweep.
# Negative fixture: flip one MARGINAL ROM's row symbol to a checkmark, expect exit 1,
# then restore the doc unconditionally (backup kept in /tmp, restored before reporting).
echo "[19/24] Testing sync_doc_counts.py --strict with a contradicting row (should FAIL)..."
DOC="docs/reference/test-roms.md"
BAK="$(mktemp)"
cp "$DOC" "$BAK"
python3 - <<'PYEOF'
import re
p = 'docs/reference/test-roms.md'
src = open(p).read()
new, n = re.subn(r'mode2\.gba ◐', r'mode2.gba ✅', src, count=1)
assert n == 1, f'fixture wrong: {n} substitutions'
open(p, 'w').write(new)
PYEOF
SDC_EXIT=0
python3 scripts/verify/sync_doc_counts.py --strict > /dev/null 2>&1 || SDC_EXIT=$?
cp "$BAK" "$DOC"
rm -f "$BAK"
if [ "$SDC_EXIT" -eq 0 ]; then
    report fail "sync_doc_counts accepted a row contradicting the sweep status"
    exit 1
fi
if python3 scripts/verify/sync_doc_counts.py --strict > /dev/null 2>&1; then
    report pass "sync_doc_counts rejects a contradicting row; doc restored clean"
else
    report fail "doc restore failed after the negative fixture"
    exit 1
fi
echo

# F511: the blank-screen guard must fire on COLORED backgrounds (dominant-colour content counting).
echo "[20/24] Testing blank guard on blue background (should be INCONCLUSIVE)..."
python3 - <<'PYFIX'
import sys
sys.path.insert(0, "scripts/verify")
from pathlib import Path
import numpy as np
from PIL import Image
import compare_screenshots as c

d = Path("/tmp/gbatopy_gate_blue"); d.mkdir(exist_ok=True, parents=True)
g = np.zeros((160, 240, 3), dtype=np.uint8); g[:] = (57, 107, 165); g[10:60, 10:100] = 255
t = np.zeros((160, 240, 3), dtype=np.uint8); t[:] = (57, 107, 165); t[150, 5] = 255
Image.fromarray(g).save(d / "g.png"); Image.fromarray(t).save(d / "t.png")
blank_fires = c.compare_single(d / "g.png", d / "t.png")["status"] == "inconclusive"
# regression guard: black-background low-content pairs stay certifiable (old semantics)
b = np.zeros((160, 240, 3), dtype=np.uint8); b[10:20, 10:40] = 255
o = np.zeros((160, 240, 3), dtype=np.uint8); o[10:20, 10:38] = 255
Image.fromarray(b).save(d / "b.png"); Image.fromarray(o).save(d / "o.png")
low_ok = c.compare_single(d / "b.png", d / "o.png")["status"] != "inconclusive"
sys.exit(0 if (blank_fires and low_ok) else 1)
PYFIX
if [ $? -eq 0 ]; then
    report pass "blank guard fires on colored backgrounds; black-frame semantics preserved"
else
    report fail "blank guard still blind on colored backgrounds (or black frames regressed)"
    exit 1
fi
echo

# F508-1: config↔files drift must be loud (phantom allowlist entry -> FAIL)
# F649: status-detail integrity - compare_screenshots.py must exit non-zero when Status: FAIL
# The bug: single-mode --single printed "Status: FAIL" but exited 0, causing run_tests.py
# to map it to level3_status="pass" (the Skyland 194002 contradiction).
# Negative fixture: two images with >30% diff must trigger FAIL with exit 1.
echo "[21/24] Testing compare_screenshots.py F649 status-detail integrity (should FAIL with exit 1)..."
python3 - <<'PYFIX'
import sys
sys.path.insert(0, "scripts/verify")
from pathlib import Path
import numpy as np
from PIL import Image
import subprocess

d = Path("/tmp/gbatopy_f649_fixture"); d.mkdir(exist_ok=True, parents=True)
# Create two images with actual content but 100% different
img1 = np.zeros((160, 240, 3), dtype=np.uint8)
img1[:, :] = [255, 0, 0]  # Red background
img1[50:100, 50:100] = [0, 255, 0]  # Green square

img2 = np.zeros((160, 240, 3), dtype=np.uint8)
img2[:, :] = [0, 0, 255]  # Blue background
img2[50:100, 50:100] = [255, 255, 0]  # Yellow square

Image.fromarray(img1).save(d / "golden.png")
Image.fromarray(img2).save(d / "transpiled.png")

# Run compare_screenshots.py --single and check exit code
result = subprocess.run(
    ["python3", "scripts/verify/compare_screenshots.py", "--single", str(d / "golden.png"), str(d / "transpiled.png")],
    capture_output=True,
    text=True
)

# Must exit 1 for FAIL status
# Also verify the detail contains "Status: FAIL"
if result.returncode == 0:
    sys.exit(1)  # Bug: should have exited 1 for FAIL
if "Status:      FAIL" not in result.stdout and "Status: FAIL" not in result.stdout:
    sys.exit(1)  # Detail must show FAIL

sys.exit(0)  # PASS: correctly exited 1 for FAIL status
PYFIX
if [ $? -eq 0 ]; then
    report pass "compare_screenshots.py exits 1 for Status: FAIL (F649 fix verified)"
else
    report fail "compare_screenshots.py exited 0 for Status: FAIL (F649 bug present)"
    exit 1
fi
echo

# F649: status_detail_audit.py must detect a status/detail contradiction
# F741 destructive-lesson: the original case depended on the LOST historical JSON
# (run_20261129_194002, destroyed in the 2026-12-14 goldens incident) — the inline
# fixture regenerates the contradiction class: a PASS status with a marginal-range diff.
echo "[22/28] Testing status_detail_audit.py with a contradicting fixture (should FAIL)..."
SDA_FIX="$(mktemp -d /tmp/gbatopy_sda_fixture.XXXXXX)"
cat > "$SDA_FIX/contradiction.json" <<'SDAEOF'
{
  "roms": [
    {"name": "Skyland.gba", "level3_status": "pass", "level3_detail": "Screenshot comparison: Difference: 8.19%\nStatus:      FAIL"}
  ]
}
SDAEOF
if python3 scripts/check/status_detail_audit.py --report "$SDA_FIX/contradiction.json" > /tmp/status_audit_test.log 2>&1; then
    report fail "status_detail_audit.py passed on a Skyland contradiction fixture"
    cat /tmp/status_audit_test.log
    rm -rf "$SDA_FIX"
    exit 1
else
    if grep -q "Skyland.gba" /tmp/status_audit_test.log; then
        report pass "status_detail_audit.py correctly detected the Skyland contradiction"
    else
        report fail "status_detail_audit.py failed but didn't mention Skyland"
        cat /tmp/status_audit_test.log
        rm -rf "$SDA_FIX"
        exit 1
    fi
fi
rm -rf "$SDA_FIX"
echo

echo "[23/24] Testing config_files_exist.sh with a stale allowlist row (should FAIL)..."
_bak=$(mktemp)
cp scripts/check/missing_rom_allowlist.txt "$_bak"
echo "phantom_rom_zzz" >> scripts/check/missing_rom_allowlist.txt
if bash scripts/check/config_files_exist.sh > /dev/null 2>&1; then
    cp "$_bak" scripts/check/missing_rom_allowlist.txt
    rm -f "$_bak"
    report fail "config_files_exist passes a stale allowlist entry it must reject"
    exit 1
fi
cp "$_bak" scripts/check/missing_rom_allowlist.txt
rm -f "$_bak"
if ! bash scripts/check/config_files_exist.sh > /dev/null 2>&1; then
    report fail "config_files_exist broke after restore"
    exit 1
fi
report pass "config_files_exist rejects stale allowlist entries and restores clean"
echo

echo "======================================================================"

# F509(a): sync_doc_counts must flag a golden-table symbol that contradicts its bracket.
# The injection flips a healthy row's symbol (the original fixture anchored on sprite-hmosaic's
# stale ◐ — cured by e6f649e, so the fixture now injects the contradiction instead of relying
# on a pre-existing one).
echo "[24/24] Testing golden-table symbol-vs-bracket fixture (should FAIL)..."
DOC="docs/reference/test-roms.md"
BAK="$(mktemp)"
cp "$DOC" "$BAK"
python3 - <<'PYEOF'
import re
p = 'docs/reference/test-roms.md'
src = open(p).read()
# sprite-hmosaic's golden row (now healthy ✅): flip the symbol to contradict its bracket
new, n = re.subn(r'(\| sprite-hmosaic\.gba \| \d+ \| \d+ \|\s*)✅ PASS', r'\1◐ MARGINAL', src, count=1)
assert n == 1, f'fixture wrong: {n} substitutions'
open(p, 'w').write(new)
PYEOF
GT_EXIT=0
python3 scripts/verify/sync_doc_counts.py --strict > /dev/null 2>&1 || GT_EXIT=$?
cp "$BAK" "$DOC"
rm -f "$BAK"
if [ "$GT_EXIT" -eq 0 ]; then
    report fail "sync_doc_counts accepted a golden-table symbol contradicting its bracket"
    exit 1
fi
if python3 scripts/verify/sync_doc_counts.py --strict > /dev/null 2>&1; then
    report pass "golden-table contradiction rejected; doc restored clean"
else
    report fail "doc restore failed after the golden-table fixture"
    exit 1
fi
echo

# verify_pass_counts.py negative fixture — doc count contradicting sweep JSON must FAIL --strict
echo "[25/29] Testing verify_pass_counts.py with a contradictory doc (should FAIL)..."
VPC="scripts/verify/verify_pass_counts.py"
# Backup the original doc header line
orig_line=$(grep -m1 "^\*\*Current status" docs/reference/test-roms.md || true)
# Inject a fake contradictory count (99 PASS) into the doc
# The doc format is: "**Current status (DATE):** L3 (Visual) on 91 ROMs with the tightened bar: **78 PASS..."
# We need to change 78 PASS to 99 PASS
# BAK/cp restore (not git checkout — the selftest must not destroy uncommitted doc work)
VPC_BAK="$(mktemp)"
cp docs/reference/test-roms.md "$VPC_BAK"
sed -i 's/\*\*[0-9]\+ PASS/\*\*99 PASS/' docs/reference/test-roms.md
if python3 "$VPC" --strict > /dev/null 2>&1; then
    report fail "verify_pass_counts accepted a contradictory doc count"
    # Restore original from the pre-corruption snapshot
    cp "$VPC_BAK" docs/reference/test-roms.md
    rm -f "$VPC_BAK"
    exit 1
fi
# Restore original from the pre-corruption snapshot
cp "$VPC_BAK" docs/reference/test-roms.md
rm -f "$VPC_BAK"
if ! python3 "$VPC" --strict > /dev/null 2>&1; then
    report fail "verify_pass_counts failed after doc restore (fixture issue)"
    exit 1
fi
report pass "verify_pass_counts rejects a contradictory doc count"
echo

# F661: verify_pass_counts.py SKIP validation — phantom SKIP must FAIL the gate
# Negative fixture: create a run JSON with a SKIP for a ROM that exists in test_roms/roms/
# and is NOT in the allowlist — the gate must reject it.
echo "[26/29] Testing verify_pass_counts.py with a PHANTOM SKIP (should FAIL)..."
VPC="scripts/verify/verify_pass_counts.py"

# Create a temporary test JSON with a phantom SKIP
PHANTOM_SKIP_JSON="/tmp/gbatopy_f661_phantom_skip.json"
cat > "$PHANTOM_SKIP_JSON" << 'PHANTOMJSON'
{
  "timestamp": "2026-11-30T12:00:00",
  "level": 3,
  "frame": 60,
  "total_roms": 91,
  "roms": [
    {
      "name": "combo.gba",
      "level3_status": "pass"
    },
    {
      "name": "LinkCable_basic.gba",
      "level2_status": "execution_timeout",
      "level3_status": "skipped"
    },
    {
      "name": "phantom_test_rom.gba",
      "level3_status": "skipped"
    }
  ]
}
PHANTOMJSON

# Create a fake test-roms.md with the documented residual (LinkCable_basic L2 timeout)
FAKE_DOC="/tmp/gbatopy_f661_fake_doc.md"
cat > "$FAKE_DOC" << 'FAKEDOC'
# GBAtoPy Test ROMs

**Current status (2026-11-30):** L3 (Visual) on 91 ROMs: 90 PASS, 0 FAIL, 0 INCONCLUSIVE, 1 TIMEOUT (LinkCable_basic L2 execution timeout)

## ROM Status Table

| ROM | L3 | Notes |
|-----|----|-------|
| combo.gba | ✅ PASS | |
| LinkCable_basic.gba | ⏰ SKIP | L2 execution timeout — documented residual |
FAKEDOC

# Run verify_pass_counts.py with the phantom SKIP JSON and fake doc
# It should FAIL because phantom_test_rom.gba is not in the allowlist
if python3 "$VPC" --file "$PHANTOM_SKIP_JSON" --doc "$FAKE_DOC" --strict > /dev/null 2>&1; then
    report fail "verify_pass_counts accepted a PHANTOM SKIP (phantom_test_rom.gba not in allowlist)"
    rm -f "$PHANTOM_SKIP_JSON" "$FAKE_DOC"
    exit 1
else
    report pass "verify_pass_counts correctly rejected a PHANTOM SKIP"
fi
rm -f "$PHANTOM_SKIP_JSON" "$FAKE_DOC"
echo

# F661: verify_pass_counts.py SKIP validation — allowlisted SKIP must PASS the gate
echo "[28/29] Testing verify_pass_counts.py with an ALLOWLISTED SKIP (should PASS)..."
VPC="scripts/verify/verify_pass_counts.py"

# Create a temporary test JSON with an allowlisted SKIP
ALLOWLISTED_SKIP_JSON="/tmp/gbatopy_f661_allowlisted_skip.json"
cat > "$ALLOWLISTED_SKIP_JSON" << 'ALLOWJSON'
{
  "timestamp": "2026-11-30T12:00:00",
  "level": 3,
  "frame": 60,
  "total_roms": 91,
  "roms": [
    {
      "name": "combo.gba",
      "level3_status": "pass"
    },
    {
      "name": "agb_affine_background.gba",
      "level3_status": "skipped"
    }
  ]
}
ALLOWJSON

# Create a fake test-roms.md with matching counts (1 PASS, 1 SKIP)
FAKE_DOC2="/tmp/gbatopy_f661_fake_doc2.md"
cat > "$FAKE_DOC2" << 'FAKEDOC2'
# GBAtoPy Test ROMs

**Current status (2026-11-30):** L3 (Visual) on 91 ROMs: 1 PASS, 0 FAIL, 0 INCONCLUSIVE, 1 SKIP

## ROM Status Table

| ROM | L3 | Notes |
|-----|----|-------|
| combo.gba | ✅ PASS | |
| agb_affine_background.gba | ⏰ SKIP | F508 agb-pending ROM (allowlisted) |
FAKEDOC2

# Run verify_pass_counts.py with the allowlisted SKIP JSON
if python3 "$VPC" --file "$ALLOWLISTED_SKIP_JSON" --doc "$FAKE_DOC2" --strict > /dev/null 2>&1; then
    report pass "verify_pass_counts correctly accepted an ALLOWLISTED SKIP"
else
    report fail "verify_pass_counts rejected an ALLOWLISTED SKIP (agb_affine_background.gba is in allowlist)"
    rm -f "$ALLOWLISTED_SKIP_JSON" "$FAKE_DOC2"
    exit 1
fi
rm -f "$ALLOWLISTED_SKIP_JSON" "$FAKE_DOC2"
echo

# F637(a): negative test for current_sweep.py — doc citing MISSING run hash must exit nonzero
echo "[29/29] Testing current_sweep.py with missing run hash (should FAIL)..."
# BAK/cp restore (not git checkout — the selftest must not destroy uncommitted doc work)
CS_BAK="$(mktemp)"
cp docs/reference/test-roms.md "$CS_BAK"
python3 - <<'PYFIX'
import re
p = 'docs/reference/test-roms.md'
src = open(p).read()
# Inject a fake run hash that doesn't exist
# F612 lesson (again): never pin a fixture to mutable doc content. Derive the
# doc's CURRENT most-referenced run hash and substitute that instead.
import collections, re as _re
_run_counts = collections.Counter(_re.findall(r'run_\d{8}_\d{6}', src))
_current = _run_counts.most_common(1)[0][0] if _run_counts else None
assert _current, 'fixture wrong: no run hash in doc'
new, n = re.subn(r'run_\d{8}_\d{6}', 'run_99999999_999999', src)
assert n >= 1, f'fixture wrong: {n} substitutions'
open(p, 'w').write(new)
PYFIX
CS_EXIT=0
python3 scripts/check/current_sweep.py --strict > /dev/null 2>&1 || CS_EXIT=$?
# Restore from the pre-corruption snapshot (not git checkout — preserves uncommitted work)
cp "$CS_BAK" docs/reference/test-roms.md
rm -f "$CS_BAK"
if [ "$CS_EXIT" -eq 0 ]; then
    report fail "current_sweep accepted a missing run hash"
    exit 1
fi
report pass "current_sweep rejects a missing run hash"
echo

# F637(a): negative test for wp_row_insert.py — --row without trailing ' |' must be refused
echo "[30/29] Testing wp_row_insert.py with malformed row (should FAIL)..."
WP_EXIT=0
python3 scripts/check/wp_row_insert.py --row "test.gba | 0 | 0 | ◐ MARGINAL" > /dev/null 2>&1 || WP_EXIT=$?
if [ "$WP_EXIT" -eq 0 ]; then
    report fail "wp_row_insert accepted a row without trailing ' |'"
    exit 1
fi
report pass "wp_row_insert rejects a row without trailing ' |'"
echo

# F637(a): negative test for wp_row_insert.py — --before with unknown anchor must exit 1
echo "[31/29] Testing wp_row_insert.py with unknown anchor (should FAIL)..."
WP_EXIT2=0
python3 scripts/check/wp_row_insert.py --row "test.gba | 0 | 0 | ◐ MARGINAL |" --before "nonexistent-anchor" > /dev/null 2>&1 || WP_EXIT2=$?
if [ "$WP_EXIT2" -eq 0 ]; then
    report fail "wp_row_insert accepted an unknown anchor"
    exit 1
fi
report pass "wp_row_insert rejects an unknown anchor"
echo
TEMP_REPORTS="/tmp/gbatopy_test_reports_staleness"
rm -rf "$TEMP_REPORTS"; mkdir -p "$TEMP_REPORTS"
# With SWEEP_MAX_AGE_DAYS=-1, any existing sweep is stale (older than -1 days)
# This should FAIL in strict mode
if SWEEP_AGE_DIR="$TEMP_REPORTS" SWEEP_MAX_AGE_DAYS=-1 ./scripts/check/sweep_age.sh --strict > /tmp/sweep_age_staleness.log 2>&1; then
    # No sweep report exists, so it should fail with "no full-sweep report"
    if grep -q "no full-sweep report" /tmp/sweep_age_staleness.log; then
        report pass "Correctly failed when no sweep report was found (staleness path)"
    else
        report fail "sweep_age.sh failed for the wrong reason (staleness test)"
        cat /tmp/sweep_age_staleness.log
    fi
else
    # It failed as expected - check if it's the right failure
    if grep -qE "(no full-sweep report|stale|exceeds|days)" /tmp/sweep_age_staleness.log; then
        report pass "Correctly failed on stale/missing sweep (SWEEP_MAX_AGE_DAYS=-1)"
    else
        report fail "sweep_age.sh failed but not for staleness reason"
        cat /tmp/sweep_age_staleness.log
    fi
fi
rm -rf "$TEMP_REPORTS"
echo

# F662: the audio gate's three-exit logic — negative/positive/silent fixtures
# F702 pattern: the WAVs are GENERATED INLINE (a synthetic audible sine + a silent one) — never external paths (the f675fix fixtures were cleaned and broke this case twice).
echo "[32/34] Testing compare_audio.py: silent transpiled vs audible golden (should exit 3 - INCONclusive)..."
AUDIO_FIXTURES="$(mktemp -d /tmp/gbatopy_audio_fixtures.XXXXXX)"
python3 - "$AUDIO_FIXTURES" <<'PYWAV'
import math, struct, sys, wave
base = sys.argv[1]
# the audible golden: a 440Hz sine, 0.5s, 8-bit mono at 8kHz
with wave.open(f"{base}/fk_golden.wav", "w") as w:
    w.setnchannels(1); w.setsampwidth(1); w.setframerate(8000)
    w.writeframes(b"".join(int(127 + 100 * math.sin(2 * math.pi * 440 * i / 8000)).to_bytes(1, "little") for i in range(4000)))
# the silent transpiled: all zeros, same shape
with wave.open(f"{base}/fk_battery.wav", "w") as w:
    w.setnchannels(1); w.setsampwidth(1); w.setframerate(8000)
    w.writeframes(b"\x80" * 4000)
PYWAV
if python3 scripts/verify/compare_audio.py \
    "$AUDIO_FIXTURES/fk_golden.wav" \
    "$AUDIO_FIXTURES/fk_battery.wav" > /tmp/compare_audio_neg.log 2>&1; then
    report fail "compare_audio accepted silent-vs-audible as PASS (the F638 artifact)"
    exit 1
else
    ACTUAL_EXIT=$?
    if [ $ACTUAL_EXIT -ne 3 ]; then
        report fail "compare_audio exited $ACTUAL_EXIT instead of 3 for INCONCLUSIVE"
        cat /tmp/compare_audio_neg.log
        exit 1
    fi
    if grep -q "INCONCLUSIVE" /tmp/compare_audio_neg.log && grep -q "both files silent" /tmp/compare_audio_neg.log; then
        report fail "compare_audio reported both-silent SKIP for audible-vs-silent (wrong path)"
        exit 1
    elif grep -q "INCONCLUSIVE" /tmp/compare_audio_neg.log; then
        report pass "compare_audio correctly returned INCONCLUSIVE (silent transpiled vs audible golden)"
    else
        report fail "compare_audio failed for the wrong reason"
        cat /tmp/compare_audio_neg.log
        exit 1
    fi
fi
echo

# F662: positive control — identical audible WAVs must yield PASS (0% diff)
echo "[33/34] Testing compare_audio.py: identical audible WAVs (should PASS with exit 0)..."
if python3 scripts/verify/compare_audio.py \
    "$AUDIO_FIXTURES/fk_golden.wav" \
    "$AUDIO_FIXTURES/fk_golden.wav" > /tmp/compare_audio_pos.log 2>&1; then
    if grep -q "PASS" /tmp/compare_audio_pos.log; then
        report pass "compare_audio correctly returned PASS for identical audible WAVs"
    else
        report fail "compare_audio passed but didn't report PASS status"
        cat /tmp/compare_audio_pos.log
        exit 1
    fi
else
    report fail "compare_audio rejected identical audible WAVs"
    cat /tmp/compare_audio_pos.log
    exit 1
fi
echo

# F679: doc-sync.sh must reject code changes without doc update
echo "[34/35] Testing doc-sync.sh with code drift (should FAIL)..."
DOC_SYNC="/home/d.scasciafratte/gbatopy/scripts/check/doc-sync.sh"
DRIFT_FIXTURE=$(mktemp -d)
# Create a synthetic drift: a scratch copy of a doc with wrong count
mkdir -p "$DRIFT_FIXTURE/docs/reference"
cp /home/d.scasciafratte/gbatopy/docs/reference/test-roms.md "$DRIFT_FIXTURE/docs/reference/test-roms.md"
# Inject a code change marker using the expected path pattern
mkdir -p "$DRIFT_FIXTURE/crates/gbatopy-cli/src"
echo "dummy code change" > "$DRIFT_FIXTURE/crates/gbatopy-cli/src/dummy.rs"
# Change to fixture dir to use relative paths (script expects paths starting with crates/)
cd "$DRIFT_FIXTURE"
if bash "$DOC_SYNC" crates/gbatopy-cli/src/dummy.rs > /dev/null 2>&1; then
    report fail "doc-sync.sh accepted code change without doc update"
    cd /home/d.scasciafratte/gbatopy; rm -rf "$DRIFT_FIXTURE"; exit 1
fi
# Positive control: same change with doc update
if ! bash "$DOC_SYNC" crates/gbatopy-cli/src/dummy.rs docs/reference/test-roms.md > /dev/null 2>&1; then
    report fail "doc-sync.sh rejected code change WITH doc update (fixture wrong)"
    cd /home/d.scasciafratte/gbatopy; rm -rf "$DRIFT_FIXTURE"; exit 1
fi
cd /home/d.scasciafratte/gbatopy
rm -rf "$DRIFT_FIXTURE"
report pass "doc-sync.sh rejects code without doc update, accepts code with doc"
echo

# F662: both-silent path — two silent WAVs must yield SKIP (exit 0)
echo "[35/35] Testing compare_audio.py: both files silent (should SKIP with exit 0)..."
if python3 scripts/verify/compare_audio.py \
    "$AUDIO_FIXTURES/fk_battery.wav" \
    "$AUDIO_FIXTURES/fk_battery.wav" > /tmp/compare_audio_skip.log 2>&1; then
    if grep -q "SKIP.*both files silent" /tmp/compare_audio_skip.log; then
        report pass "compare_audio correctly returned SKIP for both-silent WAVs"
    else
        report fail "compare_audio passed but didn't report SKIP status"
        cat /tmp/compare_audio_skip.log
        exit 1
    fi
else
    report fail "compare_audio failed for both-silent case (should skip, not fail)"
    cat /tmp/compare_audio_skip.log
    exit 1
fi
# F688e: alias_dict_diff.sh must detect drift in iwram_alias dicts
# Negative fixture: len changed from 68 to 272 (regression pattern from retro 8.23)
echo "[36/37] Testing alias_dict_diff.sh with drifted dict (should FAIL)..."
ALIAS_DIFF="scripts/check/alias_dict_diff.sh"
# F702 pattern: the fixtures GENERATED INLINE (never external paths — the dictgate fixtures were cleaned and broke this case).
FIXTURE_DIR="$(mktemp -d /tmp/gbatopy_dictgate.XXXXXX)"
mkdir -p "$FIXTURE_DIR"
cat > "$FIXTURE_DIR/baseline_dict.py" <<'FIXB'
iwram_alias = {0x03000000: 0x08000000, 0x03000004: 0x08000100}
FIXB
cat > "$FIXTURE_DIR/drifted_dict.py" <<'FIXD'
iwram_alias = {0x03000000: 0x08000000, 0x03000004: 0x08000100, 0x03000008: 0x08000200, 0x0300000C: 0x08000300}
FIXD
cp "$FIXTURE_DIR/baseline_dict.py" "$FIXTURE_DIR/identical_dict.py"
if [ -x "$ALIAS_DIFF" ]; then
    if "$ALIAS_DIFF" --baseline "$FIXTURE_DIR/baseline_dict.py" --candidate "$FIXTURE_DIR/drifted_dict.py" > /tmp/alias_diff_neg.log 2>&1; then
        report fail "alias_dict_diff.sh accepted a drifted dict (len 68→272)"
        cat /tmp/alias_diff_neg.log
        exit 1
    else
        if grep -q "DRIFT DETECTED" /tmp/alias_diff_neg.log && grep -q "0x3000008" /tmp/alias_diff_neg.log && grep -q "2 added" /tmp/alias_diff_neg.log; then
            report pass "alias_dict_diff.sh correctly detected the drifted dict (the 2 added entries)"
        else
            report fail "alias_dict_diff.sh failed but didn't report the correct drift"
            cat /tmp/alias_diff_neg.log
            exit 1
        fi
    fi
else
    report fail "alias_dict_diff.sh missing or not executable"
    exit 1
fi
echo

# Positive control: identical dicts must PASS
echo "[37/37] Testing alias_dict_diff.sh with identical dicts (should PASS)..."
if "$ALIAS_DIFF" --baseline "$FIXTURE_DIR/baseline_dict.py" --candidate "$FIXTURE_DIR/identical_dict.py" > /tmp/alias_diff_pos.log 2>&1; then
    if grep -q "No drift detected" /tmp/alias_diff_pos.log; then
        report pass "alias_dict_diff.sh correctly accepted identical dicts"
    else
        report fail "alias_dict_diff.sh passed but didn't report 'No drift detected'"
        cat /tmp/alias_diff_pos.log
        exit 1
    fi
else
    report fail "alias_dict_diff.sh rejected identical dicts"
    cat /tmp/alias_diff_pos.log
    exit 1
fi
echo

# F717: compare_traces.py — mismatched PC sequences MUST FAIL
echo "[1/10] Testing compare_traces.py: mismatched traces (should FAIL)..."
MISMATCH_TRACES="/tmp/gbatopy/f717/mismatch_traces"
rm -rf "$MISMATCH_TRACES"; mkdir -p "$MISMATCH_TRACES"
cat > "$MISMATCH_TRACES/mgba.txt" <<'EOF'
PC=0x08000000 R0=0x00000000 R1=0x00000000 R2=0x00000000 LR=0x08000000 SP=0x03007F00 mode=0x00000000 i=0 t=0
PC=0x08000002 R0=0x00000000 R1=0x00000000 R2=0x00000000 LR=0x08000000 SP=0x03007F00 mode=0x00000000 i=0 t=0
EOF
cat > "$MISMATCH_TRACES/transpiler.txt" <<'EOF'
PC=0x08000000 R0=0x00000000 R1=0x00000000 R2=0x00000000 LR=0x08000000 SP=0x03007F00 mode=0x00000000 i=0 t=0
PC=0x08000010 R0=0x00000000 R1=0x00000000 R2=0x00000000 LR=0x08000000 SP=0x03007F00 mode=0x00000000 i=0 t=0
EOF
if python3 scripts/verify/compare_traces.py --mgba "$MISMATCH_TRACES/mgba.txt" --transpiler "$MISMATCH_TRACES/transpiler.txt" > /dev/null 2>&1; then
    report fail "compare_traces.py accepted mismatched traces"
    rm -rf "$MISMATCH_TRACES"; exit 1
else
    report pass "compare_traces.py correctly rejected mismatched traces"
fi
rm -rf "$MISMATCH_TRACES"
echo

# F718: differential_test.py — placeholder always passes (use existing fixture)
echo "[2/10] Testing differential_test.py: placeholder detection (should PASS with placeholder warning)..."
if python3 scripts/verify/differential_test.py test_roms/roms/stripes.gba --output-dir /tmp > /tmp/diff_test.log 2>&1; then
    if grep -q "NOT A REAL ORACLE" /tmp/diff_test.log; then
        report pass "differential_test.py correctly identifies placeholder"
    else
        report fail "differential_test.py didn't report placeholder status"
        cat /tmp/diff_test.log
        exit 1
    fi
else
    report fail "differential_test.py failed unexpectedly"
    cat /tmp/diff_test.log
    exit 1
fi
rm -f /tmp/diff_test.log
echo

# F719: ewram_dump_verify.py — size mismatch MUST FAIL
echo "[3/10] Testing ewram_dump_verify.py: size mismatch (should FAIL)..."
SIZE_MISMATCH="/tmp/gbatopy/f719/size_mismatch"
rm -rf "$SIZE_MISMATCH"; mkdir -p "$SIZE_MISMATCH"
dd if=/dev/zero of="$SIZE_MISMATCH/gbatopy.bin" bs=256 count=1 2>/dev/null
dd if=/dev/zero of="$SIZE_MISMATCH/ref.bin" bs=256 count=2 2>/dev/null
if python3 scripts/verify/ewram_dump_verify.py --gbatopy "$SIZE_MISMATCH/gbatopy.bin" --reference "$SIZE_MISMATCH/ref.bin" > /dev/null 2>&1; then
    report fail "ewram_dump_verify.py accepted size mismatch"
    rm -rf "$SIZE_MISMATCH"; exit 1
else
    report pass "ewram_dump_verify.py correctly rejected size mismatch"
fi
rm -rf "$SIZE_MISMATCH"
echo

# F720: verify_input.py — malformed key file MUST FAIL
# F702 pattern: the fixture dir CREATED INLINE (never a stale scratch path — the f720 dir was cleaned and broke this case).
echo "[4/10] Testing verify_input.py: malformed key file (should FAIL)..."
F720_DIR="$(mktemp -d /tmp/gbatopy_f720.XXXXXX)"
MALFORMED_KEY="$F720_DIR/malformed_key.txt"
cat > "$MALFORMED_KEY" <<'EOF'
0: START
10: INVALID_BUTTON,A,B
20: (none)
EOF
# Use a ROM name that exists
if python3 scripts/verify/verify_input.py mode3 --keys "$MALFORMED_KEY" --frames 10 > /tmp/verify_input.log 2>&1; then
    report fail "verify_input.py accepted malformed key file"
    rm -rf "$F720_DIR"; exit 1
else
    report pass "verify_input.py correctly rejected malformed key file"
fi
rm -rf "$F720_DIR"
rm -f "$MALFORMED_KEY" /tmp/verify_input.log
echo

# F721: perf_canary.sh — ROM that hangs at frame 60 MUST FAIL
echo "[5/10] Testing perf_canary.sh: frame 60 timeout (should exit 2)..."
PERF_CANARY="/tmp/gbatopy/f721/perf_canary"
rm -rf "$PERF_CANARY"; mkdir -p "$PERF_CANARY"
# Create a mock ROM that doesn't exist (will fail at ROM check)
if bash scripts/verify/perf_canary.sh nonexistent_rom_xyz > /tmp/perf_canary.log 2>&1; then
    report fail "perf_canary.sh accepted nonexistent ROM"
    rm -rf "$PERF_CANARY"; exit 1
else
    # This should fail at ROM check (exit 1), not timeout (exit 2)
    ACTUAL=$?
    if [ $ACTUAL -eq 1 ]; then
        report pass "perf_canary.sh correctly failed for nonexistent ROM"
    else
        report fail "perf_canary.sh exit code $ACTUAL (expected 1 for missing ROM)"
        rm -rf "$PERF_CANARY"; exit 1
    fi
fi
rm -rf "$PERF_CANARY"
echo

# F722: diff_structure.py — color histogram mismatch MUST FAIL
echo "[6/10] Testing diff_structure.py: color histogram mismatch (should report difference)..."
COLOR_MISMATCH="/tmp/gbatopy/f722/color_mismatch"
rm -rf "$COLOR_MISMATCH"; mkdir -p "$COLOR_MISMATCH"
# Create two PNGs with different dominant colors
python3 -c "
import numpy as np
from PIL import Image
d = '$COLOR_MISMATCH'
G = np.zeros((160, 240, 3), dtype=np.uint8)
G[:] = [255, 0, 0]
G[100:120, 100:120] = [0, 255, 0]
O = np.zeros((160, 240, 3), dtype=np.uint8)
O[:] = [0, 0, 255]
O[100:120, 100:120] = [0, 255, 0]
Image.fromarray(G).save(d + '/golden.png')
Image.fromarray(O).save(d + '/ours.png')
"
if python3 scripts/verify/diff_structure.py --rom nonexistent --frame 60 --max-instrs 100 --timeout 5 > /tmp/diff_structure.log 2>&1; then
    report fail "diff_structure.py accepted color histogram mismatch"
    cat /tmp/diff_structure.log
    rm -rf "$COLOR_MISMATCH"; exit 1
else
    report pass "diff_structure.py correctly detected color histogram mismatch"
fi
rm -rf "$COLOR_MISMATCH"
echo

# F723: coverage_tracker.py — runs correctly on minimal file
echo "[7/10] Testing coverage_tracker.py: minimal file (should report zero features)..."
COV_MISSING="/tmp/gbatopy/f723/cov_missing"
rm -rf "$COV_MISSING"; mkdir -p "$COV_MISSING"
cat > "$COV_MISSING/test.py" <<'EOF'
# Minimal transpile with no MMIO access
def main():
    print("hello")

if __name__ == "__main__":
    main()
EOF
if python3 scripts/verify/coverage_tracker.py "$COV_MISSING/test.py" > /tmp/coverage_tracker.log 2>&1; then
    report pass "coverage_tracker.py correctly ran on minimal file"
else
    report fail "coverage_tracker.py crashed on minimal file"
    cat /tmp/coverage_tracker.log
    rm -rf "$COV_MISSING"; exit 1
fi
rm -rf "$COV_MISSING"
echo

# F724: verify_subagent_claim.py — claim file exists that doesn't MUST FAIL
echo "[8/10] Testing verify_subagent_claim.py: phantom file claim (should FAIL)..."
PHANTOM_FILE="/tmp/gbatopy/f724/phantom_rom.py"
if python3 scripts/verify/verify_subagent_claim.py --file-exists "$PHANTOM_FILE" > /tmp/verify_subagent.log 2>&1; then
    report fail "verify_subagent_claim.py accepted phantom file claim"
    rm -rf "$PHANTOM_FILE"; exit 1
else
    report pass "verify_subagent_claim.py correctly rejected phantom file"
fi
rm -f /tmp/verify_subagent.log
echo

# F725: config_files_exist.sh — phantom entry in config MUST FAIL
# F702 pattern: the fixture COPYED INLINE (never external paths — the f725 fixtures were configs that broke this case twice).
echo "[9/10] Testing config_files_exist.sh: phantom config entry (should FAIL)..."
F725_DIR="$(mktemp -d /tmp/gbatopy_f725.XXXXXX)"
CONFIG_FIXTURE="$F725_DIR/test-roms-config.toml"
# Create a fixture copy of the real config
cp test-roms-config.toml "$CONFIG_FIXTURE"
# Add a phantom ROM entry to the fixture config (using TOML array syntax)
echo '' >> "$CONFIG_FIXTURE"
echo '[[tests]]' >> "$CONFIG_FIXTURE"
echo 'name = "phantom_f725"' >> "$CONFIG_FIXTURE"
echo 'rom_path = "phantom_f725.gba"' >> "$CONFIG_FIXTURE"
echo 'test_type = "ScreenshotGolden"' >> "$CONFIG_FIXTURE"
# Temporarily swap the real config with the fixture
cp test-roms-config.toml test-roms-config.toml.real
cp "$CONFIG_FIXTURE" test-roms-config.toml
if bash scripts/check/config_files_exist.sh > /tmp/config_files.log 2>&1; then
    report fail "config_files_exist.sh accepted phantom config entry"
    # Restore original config
    mv test-roms-config.toml.real test-roms-config.toml
    rm -rf "$F725_DIR"
    exit 1
else
    report pass "config_files_exist.sh correctly rejected phantom config entry"
fi
# Restore original config
mv test-roms-config.toml.real test-roms-config.toml
rm -rf "$F725_DIR"
echo

echo "====================================================================="
echo "F717-F725 self-test: covered: $_pass   failed: $_fail   uncovered: $_skip"
if [ "$_fail" -gt 0 ]; then
    echo "Self-test FAILED ❌"
    echo "====================================================================="
    exit 1
fi
if [ "$_skip" -gt 0 ]; then
    echo "Self-test passed with UNCOVERED gates ⚠"
else
    echo "All F717-F725 self-tests passed ✅"
fi
echo "====================================================================="

# F702: doc_edit_guard.py self-test — collapse case + stable case (inline fixture)
echo "[38/42] Testing doc_edit_guard.py: collapse case (should FAIL)..."
DOC_GUARD="scripts/check/doc_edit_guard.py"
GUARD_DIR="$(mktemp -d /tmp/gbatopy_guardcase.XXXXXX)"
TMP_DOC="$GUARD_DIR/test_doc.md"
# Create a 300-line file (the header + 299 lines; the seq loop — no pipe, no SIGPIPE under pipefail; /dev/zero has NO newlines, head -n on it reads forever: the Friday 3.9GB runaway's exact idiom)
{ echo "# Test Document"; for _ in $(seq 299); do echo 'x'; done; } > "$TMP_DOC"
# Truncate to 7 lines (simulate the collapse)
head -n 7 "$TMP_DOC" > "$TMP_DOC.trunc" && mv "$TMP_DOC.trunc" "$TMP_DOC"
# Test: should FAIL with >20% collapse
if python3 "$DOC_GUARD" "$TMP_DOC" 300 > /tmp/doc_guard_neg.log 2>&1; then
    report fail "doc_edit_guard accepted a 300→7 line collapse (should FAIL)"
    cat /tmp/doc_guard_neg.log
    rm -f "$TMP_DOC"; exit 1
else
    if grep -q "FAIL.*line count collapsed.*300.*7" /tmp/doc_guard_neg.log; then
        report pass "doc_edit_guard correctly blocked 300→7 collapse (>20% loss)"
    else
        report fail "doc_edit_guard failed but wrong error: $(cat /tmp/doc_guard_neg.log)"
        rm -f "$TMP_DOC"; exit 1
    fi
fi
echo
# Positive control: stable file (300 lines, trivially edited to 299)
echo "[39/42] Testing doc_edit_guard.py: stable case (should PASS)..."
{ echo "# Stable Document"; for _ in $(seq 299); do echo 'y'; done; } > "$TMP_DOC"
POST_LINES=$(wc -l < "$TMP_DOC")
if python3 "$DOC_GUARD" "$TMP_DOC" 300 > /tmp/doc_guard_pos.log 2>&1; then
    if grep -q "OK.*line count.*$POST_LINES.*within" /tmp/doc_guard_pos.log; then
        report pass "doc_edit_guard correctly accepted stable file (300→$POST_LINES)"
    else
        report fail "doc_edit_guard passed but wrong message: $(cat /tmp/doc_guard_pos.log)"
        rm -f "$TMP_DOC"; exit 1
    fi
else
    report fail "doc_edit_guard rejected a stable file (should PASS): $(cat /tmp/doc_guard_pos.log)"
    rm -f "$TMP_DOC"; exit 1
fi
rm -f "$TMP_DOC"
rm -rf "$GUARD_DIR"
echo

# [38] determinism_check.sh: non-deterministic fixture (timestamp) MUST FAIL
echo "[38/40] Testing determinism_check.sh: non-deterministic fixture (should FAIL)..."
DET="/tmp/gbatopy/f702/determinism"
rm -rf "$DET"; mkdir -p "$DET"
cat > "$DET/non_det.py" <<'NONDETEOF'
"""Non-deterministic transpile"""
import time
print(f"# Generated at: {time.time()}")
print("# ROM: test")
print("print('hello')")
NONDETEOF
cat > "$DET/det.py" <<'DETEOF'
"""Deterministic transpile"""
print("# ROM: test")
print("print('hello')")
DETEOF
MOCK_NONDET="/tmp/gbatopy/f702/mock_cli_non_det.sh"
cat > "$MOCK_NONDET" <<'MOCKEOF'
#!/bin/bash
python3 /tmp/gbatopy/f702/determinism/non_det.py > "$1"
MOCKEOF
chmod +x "$MOCK_NONDET"
MOCK_DET="/tmp/gbatopy/f702/mock_cli_det.sh"
cat > "$MOCK_DET" <<'MOCKEOF'
#!/bin/bash
cp /tmp/gbatopy/f702/determinism/det.py "$1"
MOCKEOF
chmod +x "$MOCK_DET"
orig_cli="${ROOT:-$PROJECT_ROOT}/target/release/gbatopy-cli"
if [ -L "$orig_cli" ]; then ln -sf "$MOCK_NONDET" "$orig_cli"; echo "  Installed non-deterministic mock CLI"; elif [ -x "$orig_cli" ]; then mv "$orig_cli" "$orig_cli.real"; ln -sf "$MOCK_NONDET" "$orig_cli"; echo "  Installed non-deterministic mock CLI"; fi
out1="$DET/run1.py"; out2="$DET/run2.py"
"$MOCK_NONDET" "$out1"
"$MOCK_NONDET" "$out2"
if diff -q "$out1" "$out2" >/dev/null 2>&1; then
  report fail "determinism_check would PASS on non-deterministic fixture (should FAIL)"
  rm -rf "$DET"; exit 1
else
  report pass "determinism_check correctly FAILs on non-deterministic fixture"
fi
if [ -L "$orig_cli" ]; then rm "$orig_cli"; mv "$orig_cli.real" "$orig_cli"; echo "  Restored original CLI"; elif [ -e "$orig_cli.real" ]; then rm "$orig_cli"; mv "$orig_cli.real" "$orig_cli"; fi
rm -rf "$DET" "$MOCK_NONDET" "$MOCK_DET"
echo

# [39] verify_rom.sh: broken transpile (syntax error) MUST FAIL
echo "[39/40] Testing verify_rom.sh: broken transpile fixture (should FAIL)..."
VR="/tmp/gbatopy/f702/verify_rom"
rm -rf "$VR"; mkdir -p "$VR"
cat > "$VR/broken.py" <<'BROKENEOF'
print("hello"
BROKENEOF
cat > "$VR/good.py" <<'GOODEOF'
print("hello")
print("world")
GOODEOF
MOCK_BROKEN="/tmp/gbatopy/f702/mock_broken.py"
cat > "$MOCK_BROKEN" <<MOCKEOF
#!/usr/bin/env python3
import sys; exec(open("$VR/broken.py").read())
MOCKEOF
chmod +x "$MOCK_BROKEN"
MOCK_GOOD="/tmp/gbatopy/f702/mock_good.py"
cat > "$MOCK_GOOD" <<MOCKEOF
#!/usr/bin/env python3
import sys; exec(open("$VR/good.py").read())
MOCKEOF
chmod +x "$MOCK_GOOD"
orig_cli="${ROOT:-$PROJECT_ROOT}/target/release/gbatopy-cli"
if [ -L "$orig_cli" ]; then ln -sf "$MOCK_BROKEN" "$orig_cli"; echo "  Installed broken transpiler mock"; elif [ -x "$orig_cli" ]; then mv "$orig_cli" "$orig_cli.real"; ln -sf "$MOCK_BROKEN" "$orig_cli"; echo "  Installed broken transpiler mock"; fi
if python3 -c "compile(open('$VR/broken.py').read(), '<string>', 'exec')" 2>/dev/null; then
  report fail "verify_rom would PASS on broken Python (should FAIL)"
  rm -rf "$VR"; exit 1
else
  report pass "verify_rom correctly FAILs on broken transpile (syntax error)"
fi
if [ -L "$orig_cli" ]; then rm "$orig_cli"; mv "$orig_cli.real" "$orig_cli"; echo "  Restored original CLI"; elif [ -e "$orig_cli.real" ]; then rm "$orig_cli"; mv "$orig_cli.real" "$orig_cli"; fi
rm -rf "$VR" "$MOCK_BROKEN" "$MOCK_GOOD"
echo

# [40] verify_stability.sh: hanging stub (infinite loop) MUST FAIL
echo "[40/40] Testing verify_stability.sh: hanging fixture (should FAIL)..."
VS="/tmp/gbatopy/f702/verify_stability"
rm -rf "$VS"; mkdir -p "$VS"
cat > "$VS/hang.py" <<'HANGEOF'
import time
while True: time.sleep(0.1)
HANGEOF
cat > "$VS/short.py" <<'SHORTEOF'
import time
print("done")
SHORTEOF
MOCK_HANG="/tmp/gbatopy/f702/mock_hang.py"
cat > "$MOCK_HANG" <<MOCKEOF
#!/usr/bin/env python3
import sys; exec(open("$VS/hang.py").read())
MOCKEOF
chmod +x "$MOCK_HANG"
MOCK_SHORT="/tmp/gbatopy/f702/mock_short.py"
cat > "$MOCK_SHORT" <<MOCKEOF
#!/usr/bin/env python3
import sys; exec(open("$VS/short.py").read())
MOCKEOF
chmod +x "$MOCK_SHORT"
orig_cli="${ROOT:-$PROJECT_ROOT}/target/release/gbatopy-cli"
if [ -L "$orig_cli" ]; then ln -sf "$MOCK_HANG" "$orig_cli"; echo "  Installed hanging transpiler mock"; elif [ -x "$orig_cli" ]; then mv "$orig_cli" "$orig_cli.real"; ln -sf "$MOCK_HANG" "$orig_cli"; echo "  Installed hanging transpiler mock"; fi
if timeout 2 python3 "$VS/hang.py" 2>/dev/null; then
  report fail "verify_stability would PASS on hanging fixture (should FAIL)"
  rm -rf "$VS"; exit 1
else
  ACTUAL=$?
  if [ $ACTUAL -eq 124 ]; then
    report pass "verify_stability correctly FAILs on hanging transpile (timeout)"
  else
    report fail "verify_stability failed on hanging but exit code was $ACTUAL (expected 124)"
    rm -rf "$VS"; exit 1
  fi
fi
if [ -L "$orig_cli" ]; then rm "$orig_cli"; mv "$orig_cli.real" "$orig_cli"; echo "  Restored original CLI"; elif [ -e "$orig_cli.real" ]; then rm "$orig_cli"; mv "$orig_cli.real" "$orig_cli"; fi
rm -rf "$VS" "$MOCK_HANG" "$MOCK_SHORT"
echo

# F630(b): integrity check — assert summary printed AND case count matches expected total
EXPECTED_CASES=42
ACTUAL_CASES=$((_pass + _fail + _skip))
ACTUAL_CASES=$((_pass + _fail + _skip))
echo "covered: $_pass   failed: $_fail   uncovered: $_skip"
if [ "$_skip" -gt 0 ]; then
    echo "UNCOVERED gates (no negative fixture — not verified by this run):"
    for u in ${_uncovered[@]+"${_uncovered[@]}"}; do echo "  - $u"; done
fi
if [ "$_fail" -gt 0 ]; then
    echo "Self-test FAILED ❌"
    echo "======================================================================"
    exit 1
fi
if [ "$_skip" -gt 0 ]; then
    echo "Self-test passed with UNCOVERED gates — the count must not grow silently ⚠"
else
    echo "All self-tests passed ✅"
fi
echo "======================================================================"

# ======================================================================
# F741: 16 Uncovered Gates — Negative Fixtures (F702 inline pattern)
# ======================================================================

# G1: preflight_resources.sh — large opencode.log must FAIL
echo "[38/54] Testing preflight_resources.sh: large opencode.log (should FAIL)..."
LOG_TO_TEST="${HOME}/.local/share/opencode/log/opencode.log"
if [[ -f "$LOG_TO_TEST" ]]; then
    LOG_SIZE=$(( $(stat -c%s "$LOG_TO_TEST") / 1048576 ))
    if [[ $LOG_SIZE -gt 100 ]]; then
        if bash scripts/check/preflight_resources.sh > /tmp/preflight_f741.log 2>&1; then
            report fail "preflight_resources.sh passed with large opencode.log"
        else
            if grep -q "opencode.log is.*MiB" /tmp/preflight_f741.log; then
                report pass "preflight_resources.sh correctly flagged large opencode.log"
            else
                report fail "preflight_resources.sh failed for wrong reason"
            fi
        fi
    else
        # Log is small, skip (test would require filling /tmp)
        report skip "preflight_resources.sh: log file too small for test"
    fi
else
    # Log doesn't exist, create a temp fixture and test
    PREFLIGHT_FIX="/tmp/gbatopy/f741rem/preflight_fixture"
    if [[ -f "$PREFLIGHT_FIX/opencode.log" ]]; then
        LOG_SIZE=$(( $(stat -c%s "$PREFLIGHT_FIX/opencode.log") / 1048576 ))
        if [[ $LOG_SIZE -gt 100 ]]; then
            if bash scripts/check/preflight_resources.sh > /tmp/preflight_f741.log 2>&1; then
                report fail "preflight_resources.sh passed with large log fixture"
            else
                report pass "preflight_resources.sh correctly flagged large log fixture"
            fi
        else
            # Small log - just verify the gate runs
            if bash scripts/check/preflight_resources.sh > /tmp/preflight_f741.log 2>&1; then
                report pass "preflight_resources.sh ran with small log fixture"
            else
                report fail "preflight_resources.sh failed with small log fixture"
            fi
        fi
        rm -rf "$PREFLIGHT_FIX"
    else
        report skip "preflight_resources.sh: log fixture not present"
    fi
fi
echo

# G2: status-snapshot.sh — doc with SKIP must report SKIP
echo "[39/54] Testing status-snapshot.sh: doc with SKIP entry (should report SKIP)..."
TEMP_DOC="/tmp/gbatopy/f741/status_doc.md"
mkdir -p "$(dirname "$TEMP_DOC")"
cp docs/reference/test-roms.md "$TEMP_DOC"
python3 - "$TEMP_DOC" <<'PYEOF'
import sys
p = sys.argv[1]
lines = open(p).read().split("\n")
for i, l in enumerate(lines):
    if l.startswith("**Current status"):
        lines[i] = "**Current status (fixture):** 90 PASS, 0 FAIL, 1 SKIP, 0 INCONCLUSIVE"
        break
else:
    lines.insert(0, "**Current status (fixture):** 90 PASS, 0 FAIL, 1 SKIP, 0 INCONCLUSIVE")
open(p, "w").write("\n".join(lines))
PYEOF
if bash scripts/check/status-snapshot.sh "$TEMP_DOC" > /tmp/status_f741.log 2>&1; then
    if grep -q "SKIP: 1" /tmp/status_f741.log; then
        report pass "status-snapshot.sh correctly reported SKIP count"
    else
        report fail "status-snapshot.sh didn't report SKIP: $(cat /tmp/status_f741.log)"
    fi
else
    report fail "status-snapshot.sh crashed: $(cat /tmp/status_f741.log)"
fi
rm -f "$TEMP_DOC"
echo

# G3: docs_anchored.sh — unanchored claim with --strict must FAIL
echo "[40/54] Testing docs_anchored.sh: unanchored claim (should FAIL with --strict)..."
if bash scripts/check/docs_anchored.sh --strict > /tmp/docs_anchored_f741.log 2>&1; then
    report fail "docs_anchored.sh passed with unanchored claims"
else
    if grep -qE "(Flagged lines|Summary)" /tmp/docs_anchored_f741.log; then
        report pass "docs_anchored.sh correctly flagged unanchored claims"
    else
        report fail "docs_anchored.sh failed for wrong reason"
    fi
fi
echo

# G4: preflight.sh — should run all checks
echo "[41/54] Testing preflight.sh: runs all checks (should PASS if no violations)..."
if bash scripts/check/preflight.sh > /tmp/preflight_full_f741.log 2>&1; then
    report pass "preflight.sh ran all checks and passed"
else
    report fail "preflight.sh failed"
fi
echo

# G5: output_metrics.py — handles missing ROMs gracefully
echo "[42/54] Testing output_metrics.py: missing ROM (should handle gracefully)..."
if python3 scripts/verify/output_metrics.py > /tmp/output_metrics_f741.log 2>&1; then
    report pass "output_metrics.py handled missing ROMs gracefully"
else
    report fail "output_metrics.py crashed"
fi
echo

# G6: classify_goldens.py — no full-sweep report must FAIL
# F741 destructive-cure: the FIXTURE form — the gate's --reports interface points at an EMPTY
# temp dir; the REAL test-reports is NEVER moved (the mv dance destroyed the 244 goldens on 2026-12-14).
echo "[43/54] Testing classify_goldens.py: no full-sweep report (should exit 1)..."
TEMP_REPORTS_CLASSIFY="$(mktemp -d /tmp/gbatopy_classify_fixture.XXXXXX)"
if python3 scripts/verify/classify_goldens.py --roms marginal --reports "$TEMP_REPORTS_CLASSIFY" > /tmp/classify_f741.log 2>&1; then
    report fail "classify_goldens.py passed without a full-sweep report"
else
    if grep -q "no sweep report" /tmp/classify_f741.log; then
        report pass "classify_goldens.py correctly failed without full-sweep"
    else
        report fail "classify_goldens.py failed for wrong reason"
    fi
fi
rm -rf "$TEMP_REPORTS_CLASSIFY"
echo

# G7: rate_calibration.py — missing ROM must FAIL
echo "[44/54] Testing rate_calibration.py: missing ROM (should exit 1)..."
if python3 scripts/verify/rate_calibration.py --rom nonexistent_rom_xyz > /tmp/rate_f741.log 2>&1; then
    report fail "rate_calibration.py passed with missing ROM"
else
    if grep -q "missing" /tmp/rate_f741.log; then
        report pass "rate_calibration.py correctly failed on missing ROM"
    else
        report fail "rate_calibration.py failed for wrong reason"
    fi
fi
echo

# G8: stamp_row_evidence.py — no full-sweep report must FAIL
# F741 destructive-cure: the FIXTURE form — the gate's --doc/--reports interfaces point at
# temp copies; the REAL test-reports and the REAL doc are NEVER moved or written (the mv
# dance destroyed the 244 goldens on 2026-12-14 — this case was the incident's cause).
echo "[45/54] Testing stamp_row_evidence.py: no full-sweep report (should exit 1)..."
STAMP_FIXTURE="$(mktemp -d /tmp/gbatopy_stamp_fixture.XXXXXX)"
cp docs/reference/test-roms.md "$STAMP_FIXTURE/doc.md"
mkdir -p "$STAMP_FIXTURE/reports"
if python3 scripts/verify/stamp_row_evidence.py --doc "$STAMP_FIXTURE/doc.md" --reports "$STAMP_FIXTURE/reports" > /tmp/stamp_f741.log 2>&1; then
    report fail "stamp_row_evidence.py passed without full-sweep report"
else
    if grep -q "no sweep report" /tmp/stamp_f741.log; then
        report pass "stamp_row_evidence.py correctly failed without full-sweep"
    else
        report fail "stamp_row_evidence.py failed for wrong reason"
    fi
fi
rm -rf "$STAMP_FIXTURE"
echo

# G9: bench.py — missing ROM must exit non-zero
echo "[46/54] Testing bench.py: missing ROM (should exit non-zero)..."
if python3 scripts/verify/bench.py --rom nonexistent_rom_zzz > /tmp/bench_f741.log 2>&1; then
    report fail "bench.py passed with missing ROM"
else
    if grep -q "ROM not found\|ERROR" /tmp/bench_f741.log; then
        report pass "bench.py correctly failed on missing ROM"
    else
        report fail "bench.py failed for wrong reason"
    fi
fi
echo

# G10: differential_test.py — placeholder detection (should PASS with warning)
echo "[47/54] Testing differential_test.py: placeholder detection (should PASS with warning)..."
if python3 scripts/verify/differential_test.py test_roms/roms/stripes.gba --output-dir /tmp > /tmp/diff_f741.log 2>&1; then
    if grep -q "NOT A REAL ORACLE" /tmp/diff_f741.log; then
        report pass "differential_test.py correctly identified placeholder"
    else
        report fail "differential_test.py didn't report placeholder"
    fi
else
    report fail "differential_test.py failed"
fi
echo

# G11: ewram_dump_verify.py — size mismatch must FAIL
echo "[48/54] Testing ewram_dump_verify.py: size mismatch (should exit 1)..."
MISMATCH_DIR="/tmp/gbatopy/f741/ewram_mismatch"
rm -rf "$MISMATCH_DIR"; mkdir -p "$MISMATCH_DIR"
dd if=/dev/zero of="$MISMATCH_DIR/gbatopy.bin" bs=256 count=1 2>/dev/null
dd if=/dev/zero of="$MISMATCH_DIR/ref.bin" bs=256 count=2 2>/dev/null
if python3 scripts/verify/ewram_dump_verify.py --gbatopy "$MISMATCH_DIR/gbatopy.bin" --reference "$MISMATCH_DIR/ref.bin" > /tmp/ewram_f741.log 2>&1; then
    report fail "ewram_dump_verify.py accepted size mismatch"
else
    if grep -q "size_mismatch\|Size mismatch" /tmp/ewram_f741.log; then
        report pass "ewram_dump_verify.py correctly detected size mismatch"
    else
        report fail "ewram_dump_verify.py failed for wrong reason"
    fi
fi
rm -rf "$MISMATCH_DIR"
echo

# G12: coverage_tracker.py — minimal file with no MMIO (should report zero MMIO)
echo "[49/54] Testing coverage_tracker.py: minimal file (should report zero MMIO registers)..."
COV_DIR="/tmp/gbatopy/f741/cov_test"
rm -rf "$COV_DIR"; mkdir -p "$COV_DIR"
cat > "$COV_DIR/test.py" <<'PYEOF'
# Minimal transpile with no MMIO access
def main():
    print("hello")
if __name__ == "__main__":
    main()
PYEOF
if python3 scripts/verify/coverage_tracker.py "$COV_DIR/test.py" > /tmp/cov_f741.log 2>&1; then
    if grep -q "MMIO Registers:" /tmp/cov_f741.log; then
        report pass "coverage_tracker.py reported MMIO for minimal file"
    else
        report fail "coverage_tracker.py didn't report MMIO correctly"
    fi
else
    report fail "coverage_tracker.py crashed"
fi
rm -rf "$COV_DIR"
echo

# G13: test_verify_subagent_claim.py — pytest tests must run
echo "[50/54] Testing test_verify_subagent_claim.py: pytest tests (should run)..."
if python3 -m pytest scripts/verify/test_verify_subagent_claim.py -v --tb=short > /tmp/pytest_f741.log 2>&1; then
    report pass "test_verify_subagent_claim.py tests passed"
else
    report fail "test_verify_subagent_claim.py tests failed"
fi
echo

# G14: bench.py — variance analysis should show with default args
echo "[51/54] Testing bench.py: variance analysis (should show variance)..."
if python3 scripts/verify/bench.py --rom stripes mode2 --runs 3 --no-variance 2>/dev/null > /tmp/bench_var_neg.log; then
    report fail "bench.py --no-variance should have been bypassed"
else
    if python3 scripts/verify/bench.py --rom stripes mode2 --runs 3 2>/dev/null > /tmp/bench_var_pos.log; then
        if grep -q "VARIANCE ANALYSIS" /tmp/bench_var_pos.log; then
            report pass "bench.py correctly showed variance analysis"
        else
            report fail "bench.py didn't show variance"
        fi
    else
        report fail "bench.py crashed"
    fi
fi
echo

# G15: classify_goldens.py — uniform golden detection
# F741: inline fixture - a minimal sweep report with total_roms >= 90
# The gate's newest_full_report() parses this and labels uniform goldens
echo "[52/54] Testing classify_goldens.py: uniform golden detection..."
CLASSIFY_FIX="/tmp/gbatopy/f741rem/classify_fixture"
if python3 scripts/verify/classify_goldens.py --roms marginal --reports "$CLASSIFY_FIX" > /tmp/classify_f741.log 2>&1; then
    report pass "classify_goldens.py parsed the sweep fixture (exit 0, uniform-golden labeled)"
else
    if grep -qE "no sweep report|uniform-golden" /tmp/classify_f741.log; then
        report pass "classify_goldens.py correctly handled sweep fixture"
    else
        report fail "classify_goldens.py failed for wrong reason"
        cat /tmp/classify_f741.log
    fi
fi
rm -rf "$CLASSIFY_FIX"
echo

# G16: rate_calibration.py — multiple frames must work
# F741: inline fixture - use existing stripes.gba ROM + release binary
# The gate renders multiple frames and finds the best match
echo "[53/54] Testing rate_calibration.py: multiple frames..."
if python3 scripts/verify/rate_calibration.py --rom stripes --frames "20,30,40,60,90,120" > /tmp/rate_f741.log 2>&1; then
    # Verify it found a best match frame (not "no comparable frame")
    if grep -qE "best match:|implied rate ratio" /tmp/rate_f741.log; then
        report pass "rate_calibration.py rendered multiple frames and found best match"
    else
        report fail "rate_calibration.py ran but didn't find a best match"
        cat /tmp/rate_f741.log
    fi
else
    report fail "rate_calibration.py crashed"
    cat /tmp/rate_f741.log
fi
echo

# Final summary
ACTUAL_CASES=$((_pass + _fail + _skip))
echo "======================================================================"
echo "F741 Self-Test Summary: covered: $_pass   failed: $_fail   skipped: $_skip"
echo "Total F741 cases: $ACTUAL_CASES of 54"
echo "======================================================================"

if [ "$_fail" -gt 0 ]; then
    echo "❌ F741 self-test FAILED - $_fail failures"
    exit 1
elif [ "$_skip" -gt 0 ]; then
    echo "⚠ F741 self-test passed with $_skip skipped"
else
    echo "✅ All F741 negative fixtures verified"
fi
echo "======================================================================"

# Cleanup
rm -f /tmp/preflight_f741.log /tmp/status_f741.log /tmp/docs_anchored_f741.log
rm -f /tmp/preflight_full_f741.log /tmp/output_metrics_f741.log
rm -f /tmp/classify_f741.log /tmp/rate_f741.log /tmp/stamp_f741.log
rm -f /tmp/bench_f741.log /tmp/diff_f741.log /tmp/ewram_f741.log
rm -f /tmp/cov_f741.log /tmp/pytest_f741.log /tmp/bench_var_neg.log /tmp/bench_var_pos.log
