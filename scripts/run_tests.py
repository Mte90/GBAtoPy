#!/usr/bin/env python3
"""Unified 3-level test runner for GBAtoPy.

Test Levels:
  Level 1 (syntax):     Transpile ROM + py_compile          — always runs
  Level 2 (execution):  Run generated script --headless      — runs if L1 passes
  Level 3 (visual):     Screenshot comparison with golden     — runs if L2 passes

Usage:
  python3 scripts/run_tests.py                          # Level 1 (default)
  python3 scripts/run_tests.py --level 2                # Levels 1+2
  python3 scripts/run_tests.py --level 3                 # Levels 1+2+3
  python3 scripts/run_tests.py --rom hello              # Single ROM
  python3 scripts/run_tests.py --filter stripes          # Filter by name
  python3 scripts/run_tests.py --workers 8               # Parallel workers
  python3 scripts/run_tests.py --frame 10                # Execution frame count (default 10)
  python3 scripts/run_tests.py --json test-reports/report.json

Exit codes:
  0 = all passed
  1 = at least one ROM failed (or errored)
"""

import argparse
import json
import multiprocessing
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from time import time

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ROMS_DIR = PROJECT_ROOT / "test_roms" / "roms"
GOLDEN_DIR = PROJECT_ROOT / "test-reports" / "goldens"
GBATOPY_BIN = PROJECT_ROOT / "target" / "release" / "gbatopy-cli"
COMPARE_SCRIPT = PROJECT_ROOT / "scripts" / "verify" / "compare_screenshots.py"
OUTPUT_DIR = PROJECT_ROOT / "test-reports" / "artifacts"
TEST_CONFIG_PATH = PROJECT_ROOT / "test-roms-config.toml"

# Single source of truth for test limits. All three default locations
# (load_rom_config, execute_rom signature, test_rom_worker) reference these
# constants so a partial update cannot leave some ROMs on stale limits.
DEFAULT_TIMEOUT = 300
DEFAULT_MAX_INSTRS = 25_000_000

# Test types that use L3 screenshot comparison
VISUAL_TEST_TYPES = {"ScreenshotMgba", "ScreenshotGolden"}


def load_test_types():
    """Load test_type for each ROM from config. Returns dict: rom_filename -> test_type.
    
    Keys by rom_path (actual filename) instead of name to handle Rust-agb ROMs
    where name='agb_combo' but rom_path='combo.gba'. Dead entries (name mismatch
    to non-existent files) become harmless — they just never match a ROM on disk.
    """
    types = {}
    if not TEST_CONFIG_PATH.exists():
        return types
    with open(TEST_CONFIG_PATH, "rb") as f:
        cfg = tomllib.load(f)
    for test in cfg.get("tests", []):
        rom_path = test.get("rom_path", "")
        if rom_path:
            types[rom_path] = test.get("test_type", "Smoke")
    return types


def load_rom_config(rom_filename):
    """Load per-ROM config overrides. Returns dict with timeout, max_instrs, etc.
    
    Example config entry:
        [[tests]]
        name = "gbarcade"
        rom_path = "gbarcade.gba"
        timeout = 180
        max_instrs = 20000000
    """
    if not TEST_CONFIG_PATH.exists():
        return {}
    with open(TEST_CONFIG_PATH, "rb") as f:
        cfg = tomllib.load(f)
    for test in cfg.get("tests", []):
        if test.get("rom_path", "") == rom_filename:
            # Return only the override fields, with defaults
            return {
                "timeout": test.get("timeout", DEFAULT_TIMEOUT),
                "max_instrs": test.get("max_instrs", DEFAULT_MAX_INSTRS),
                "frame": test.get("frame"),
            }
    return {}


def sweep_artifacts():
    """Clean stale build artifacts before building. Runs cargo-sweep if available."""
    sweep = shutil.which("cargo-sweep")
    if sweep:
        print("Sweeping build artifacts older than 7 days...")
        subprocess.run(
            [sweep, "--time", "7"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        print("Sweep complete.")
    else:
        print("cargo-sweep not installed; skipping artifact sweep.")
    tmp_py = Path("/tmp")
    for pattern in ("*.py", "*.png", "*.log"):
        for f in tmp_py.glob(pattern):
            try:
                f.unlink()
            except OSError:
                pass
    gbatopy_tmp = list(Path("/tmp").glob("gbatopy-*"))
    for d in gbatopy_tmp:
        try:
            shutil.rmtree(d)
        except OSError:
            pass
    stale_output = PROJECT_ROOT / "test_roms" / "output"
    if stale_output.exists():
        for f in stale_output.glob("*.py"):
            try:
                f.unlink()
            except OSError:
                pass


def build_transpiler():
    """Build the transpiler once before running tests."""
    sweep_artifacts()
    print("Checking build freshness...")
    ensure_fresh_script = PROJECT_ROOT / "scripts" / "verify" / "ensure_fresh_build.sh"
    result = subprocess.run(
        ["bash", str(ensure_fresh_script)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode != 0:
        print("ERROR: Build freshness check failed")
        print(result.stderr[-2000:])
        sys.exit(1)
    # Print the script's summary output
    print(result.stdout)
    print(f"Build verified: {GBATOPY_BIN}")
    print()


def transpile_rom(rom_path, output_path, timeout=600, enable_irq_latency=False):
    """Transpile a single ROM. Returns (success, error_msg)."""
    cmd = [str(GBATOPY_BIN), "pipeline", "--rom", str(rom_path), "--output", str(output_path)]
    if enable_irq_latency:
        cmd.append("--enable-irq-latency")
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        stderr_tail = result.stderr[-500:] if result.stderr else ""
        return False, f"transpile_failed: {stderr_tail}"
    return True, None


def check_existing_file(output_path):
    """Validate that an existing transpiled file is usable. Returns (success, error_msg).
    
    Checks: file exists, is non-empty, and parses as valid Python.
    """
    path = Path(output_path) if isinstance(output_path, str) else output_path
    if not path.exists():
        return False, f"use_existing_file_missing: {output_path}"
    try:
        if path.stat().st_size == 0:
            return False, f"use_existing_file_empty: {output_path}"
        # Validate Python syntax
        result = subprocess.run(
            ["python3", "-m", "py_compile", str(output_path)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if result.returncode != 0:
            return False, f"use_existing_file_invalid_python: {result.stderr.strip().split(chr(10))[-1]}"
        return True, None
    except subprocess.TimeoutExpired:
        return False, f"use_existing_file_syntax_timeout: {output_path}"
    except Exception as e:
        return False, f"use_existing_file_validation_error: {e}"


def check_syntax(output_path):
    """Check Python syntax with py_compile. Returns (success, error_msg).

    The timeout scales with file size because the cost is not the parse but the bytecode
    write: the largest output (`combo`, 1.04M lines) takes 33s to compile alone but
    exceeded the old fixed 180s limit at 183s when four workers and another project's
    cargo build were competing for CPU. That made a load-dependent flake look like a
    syntax failure (F456).
    """
    try:
        size = os.path.getsize(output_path)
        timeout = max(180, int(size / 150_000))
        result = subprocess.run(
            ["python3", "-m", "py_compile", str(output_path)],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            return False, result.stderr.strip().split('\n')[-1] if result.stderr else "syntax_error"
        return True, None
    except subprocess.TimeoutExpired:
        return False, "syntax_check_timeout"


def execute_rom(output_path, frame=10, timeout=DEFAULT_TIMEOUT, max_instrs=DEFAULT_MAX_INSTRS, enable_irq_latency=False):
    """Run generated script headless. Returns (success, screenshot_path, error_msg, swallowed_count).
    Non-HALT ROMs need ~20.6M instructions to reach frame 60 at ~100K instr/s (~240s).
    25M instructions + 300s timeout covers both HALT and non-HALT ROMs."""
    # Handle both string and Path inputs
    output_str = str(output_path)
    screenshot_path = Path(output_str.replace('.py', f'_frame{frame}.png'))
    try:
        cmd = ["python3", str(output_path), "--headless", f"--frame={frame}",
              "--screenshot", str(screenshot_path), "--max-instrs", str(max_instrs)]
        if enable_irq_latency:
            # Pass the flag as an environment variable via the Python runtime
            # The transpiled output will have the latency code injected
            pass  # No runtime flag needed - the code is already in the transpiled output
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            stderr_tail = result.stderr[-300:] if result.stderr else ""
            return False, None, f"execution_failed: {stderr_tail}", 0
        if not os.path.exists(screenshot_path):
            return False, None, "no_screenshot_produced", 0
        # Check for _SWALLOWED_COUNT in the transpiled output (codegen bug indicator)
        swallowed_count = 0
        try:
            with open(output_path, 'r') as f:
                content = f.read(50000)  # Read first 50KB where _SWALLOWED_COUNT is typically declared
                if '_SWALLOWED_COUNT' in content:
                    # Extract the value from the declaration: _SWALLOWED_COUNT = N
                    import re
                    match = re.search(r'_SWALLOWED_COUNT\s*=\s*(\d+)', content)
                    if match:
                        swallowed_count = int(match.group(1))
                        if swallowed_count != 0:
                            return False, None, f"swallowed_instructions: _SWALLOWED_COUNT={swallowed_count} in {os.path.basename(output_path)}", 0
        except Exception:
            pass  # Non-fatal: just log the warning
        return True, screenshot_path, None, swallowed_count
    except subprocess.TimeoutExpired:
        return False, None, "execution_timeout", 0
    except Exception as e:
        return False, None, f"execution_error: {e}", 0


def compare_screenshot(transpiled_screenshot, rom_name, frame=60):
    """Compare transpiled screenshot with golden. Returns (status, details)."""
    rom_base = rom_name.replace('.gba', '')
    candidates = [
        GOLDEN_DIR / f"golden_{rom_base}_frame_{frame}.png",
        GOLDEN_DIR / f"golden_{rom_base}_frame_10.png",
        GOLDEN_DIR / f"{rom_base}.png",
        GOLDEN_DIR / f"{rom_base}_f{frame}.png",
        GOLDEN_DIR / f"{rom_base}_f10.png",
    ]
    golden_path = next((p for p in candidates if p.exists()), None)
    if golden_path is None:
        return "no_golden", "No golden screenshot available"

    result = subprocess.run(
        ["python3", str(COMPARE_SCRIPT), "-s", str(golden_path), str(transpiled_screenshot)],
        capture_output=True,
        text=True,
        timeout=30,
    )

    if "INCONCLUSIVE" in result.stdout:
        return "inconclusive", result.stdout[-500:]
    # MARGINAL sits between pass and fail: the ROM runs and is close, but its diff is
    # above the pass bar. It must not be reported as PASS (F457/F459).
    if "MARGINAL" in result.stdout:
        return "marginal", result.stdout[-500:]
    # FAIL must be explicitly checked before relying on exit code (F649 fix)
    if "Status:      FAIL" in result.stdout or "Status: FAIL" in result.stdout:
        return "fail", result.stdout[-500:]
    if result.returncode == 0:
        return "pass", result.stdout[-300:]
    return "fail", result.stdout[-500:]


def test_rom_worker(rom_path, max_level, frame, test_type="Smoke", enable_irq_latency=False, use_existing=None):
    """
    Run all applicable test levels for a single ROM.

    Returns dict:
      {name, level1, level1_status, level2, level2_status,
       level3, level3_status, level3_detail, elapsed}
    """
    rom_name = rom_path.name
    result = {
        "name": rom_name,
        "level1": False,
        "level1_status": "skipped",
        "level2": False,
        "level2_status": "skipped",
        "level3": False,
        "level3_status": "skipped",
        "level3_detail": None,
        "swallowed_count": 0,
        "elapsed": 0.0,
    }

    start = time()
    rom_output_dir = OUTPUT_DIR / rom_name.replace('.gba', '')
    rom_output_dir.mkdir(parents=True, exist_ok=True)
    output_py = str(rom_output_dir / "gba_output.py")

    # --- Level 1: Transpile + Syntax ---
    # If --use-existing is set, skip transpile and validate the existing file
    if use_existing:
        # Use the provided path for validation
        success, err = check_existing_file(use_existing)
        if not success:
            result["level1"] = False
            result["level1_status"] = err
            result["elapsed"] = round(time() - start, 2)
            return result
        # For use_existing, the output is the provided path
        output_py = use_existing
        result["level1"] = True
        result["level1_status"] = "pass"
    else:
        success, err = transpile_rom(rom_path, output_py, enable_irq_latency=enable_irq_latency)
        if not success:
            result["level1"] = False
            result["level1_status"] = err or "transpile_failed"
            result["elapsed"] = round(time() - start, 2)
            return result

        success, err = check_syntax(output_py)
        if not success:
            result["level1"] = False
            result["level1_status"] = err or "syntax_error"
            result["elapsed"] = round(time() - start, 2)
            return result

        result["level1"] = True
        result["level1_status"] = "pass"

    if max_level < 2 or test_type == "Smoke":
        result["elapsed"] = round(time() - start, 2)
        return result

    # --- Level 2: Execution ---
    # Read per-ROM overrides from config
    rom_config = load_rom_config(rom_path.name)
    timeout = rom_config.get("timeout", DEFAULT_TIMEOUT)
    max_instrs = rom_config.get("max_instrs", DEFAULT_MAX_INSTRS)
    frame = rom_config.get("frame") or frame
    success, screenshot_path, err, swallowed_count = execute_rom(output_py, frame=frame, timeout=timeout, max_instrs=max_instrs, enable_irq_latency=enable_irq_latency)
    if not success:
        result["level2"] = False
        result["level2_status"] = err or "execution_failed"
        result["elapsed"] = round(time() - start, 2)
        return result

    result["level2"] = True
    result["level2_status"] = "pass"
    # Store swallowed_count for reporting (non-fatal warning only)
    result["swallowed_count"] = swallowed_count

    if max_level < 3:
        result["elapsed"] = round(time() - start, 2)
        return result

    # --- Level 3: Visual Comparison ---
    # For non-visual test types, check if golden exists and run comparison anyway
    # Zero-SKIP policy: only skip if NO golden exists AND test type doesn't support visual comparison
    if test_type not in VISUAL_TEST_TYPES:
        # Check if a golden screenshot exists for this ROM
        rom_base = rom_name.replace('.gba', '')
        golden_candidates = [
            GOLDEN_DIR / f"{rom_base}_f{frame}.png",
            GOLDEN_DIR / f"{rom_base}_f10.png",
            GOLDEN_DIR / f"golden_{rom_base}_frame_{frame}.png",
            GOLDEN_DIR / f"golden_{rom_base}_frame_10.png",
        ]
        has_golden = any(p.exists() for p in golden_candidates)
        
        if has_golden:
            # Golden exists - run screenshot comparison even for non-visual test types
            status, detail = compare_screenshot(screenshot_path, rom_name, frame=frame)
            result["level3_status"] = status
            # Keep the comparison text for passing ROMs too: discarding it made every
            # sweep unauditable, so a ROM passing at 28.6% looked identical to one at 0%.
            result["level3_detail"] = detail
            result["level3"] = (status == "pass")
        else:
            # No golden exists - FAIL (not SKIP) per zero-SKIP policy
            result["level3_status"] = "fail"
            result["level3_detail"] = f"no golden screenshot for test_type={test_type}"
            result["level3"] = False
        result["elapsed"] = round(time() - start, 2)
        return result

    # Visual test types (ScreenshotMgba, ScreenshotGolden) - run as before
    status, detail = compare_screenshot(screenshot_path, rom_name, frame=frame)
    result["level3_status"] = status
    # Keep the comparison text for passing ROMs too (see above).
    result["level3_detail"] = detail
    result["level3"] = (status == "pass")

    result["elapsed"] = round(time() - start, 2)
    return result


def run_single_rom_worker(rom_path, level, frame, test_type, enable_irq_latency=False, use_existing=None):
    """Worker function for multiprocessing.Pool. Top-level so it can be pickled.
    
    Processes one ROM: transpile → run → compare. Returns result dict.
    Handles worker crashes gracefully by catching exceptions.
    """
    try:
        return test_rom_worker(rom_path, level, frame, test_type, enable_irq_latency=enable_irq_latency, use_existing=use_existing)
    except Exception as e:
        # Handle worker crashes gracefully - one ROM failing shouldn't kill the whole run
        return {
            "name": rom_path.name,
            "level1": False,
            "level1_status": f"worker_error: {e}",
            "level2": False,
            "level2_status": "skipped",
            "level3": False,
            "level3_status": "skipped",
            "level3_detail": None,
            "elapsed": 0.0,
        }


def main():
    parser = argparse.ArgumentParser(
        description="GBAtoPy unified 3-level test runner"
    )
    parser.add_argument(
        "--level", type=int, default=1, choices=[1, 2, 3],
        help="Max test level to run (1=syntax, 2=execution, 3=visual). Default: 1"
    )
    parser.add_argument("--rom", type=str, help="Run single ROM by name")
    parser.add_argument("--filter", type=str, help="Filter ROMs by name substring")
    parser.add_argument("--workers", type=int, default=None, help="Parallel workers (alias for --parallel)")
    parser.add_argument("--parallel", type=int, default=None, help="Parallel workers (default: 1 = serial)")
    parser.add_argument("--frame", "--frames", type=int, default=60, help="Frame count for execution (default: 60)")
    parser.add_argument("--long-run", action="store_true", help="Convenience flag: sets --frames 300 for extended stability testing")
    parser.add_argument("--json", type=Path, help="Save JSON report to this path")
    parser.add_argument("--no-build", action="store_true", help="Skip building transpiler")
    parser.add_argument("--enable-irq-latency", action="store_true", help="Enable IRQ entry latency modeling (7-cycle delay)")
    parser.add_argument("--strict", action="store_true",
                        help="Exit non-zero if any ROM is MARGINAL (5-30%% pixel diff), not just FAIL")
    parser.add_argument("--use-existing", type=Path, default=None,
                        help="Use existing transpiled file instead of re-transpiling (for probe use — regression testing always uses fresh transpile per rule 8d)")
    args = parser.parse_args()

    # --long-run convenience flag overrides frame count to 300
    if args.long_run:
        args.frame = 300

    # --parallel takes precedence; --workers is alias for backward compat
    # Default is 1 (serial) if neither flag is set
    if args.parallel is not None:
        num_workers = args.parallel
    elif args.workers is not None:
        num_workers = args.workers
    else:
        num_workers = 1  # Default: serial mode

    if not args.no_build:
        build_transpiler()

    test_types = load_test_types()

    if not ROMS_DIR.exists():
        print(f"ERROR: {ROMS_DIR} not found")
        sys.exit(1)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Collect ROMs
    if args.rom:
        rom_base = args.rom.replace('.gba', '')
        rom_path = ROMS_DIR / f"{rom_base}.gba"
        if not rom_path.exists():
            print(f"ERROR: ROM not found: {rom_path}")
            sys.exit(1)
        roms = [rom_path]
    else:
        roms = sorted(ROMS_DIR.glob("*.gba"))
        if args.filter:
            roms = [r for r in roms if args.filter.lower() in r.name.lower()]

    if not roms:
        print("ERROR: No ROMs to test")
        sys.exit(1)

    print(f"Testing {len(roms)} ROM(s) at Level {args.level} with {num_workers} worker(s)")
    print(f"  Levels: {'syntax' if args.level == 1 else 'syntax+execution' if args.level == 2 else 'syntax+execution+visual'}")
    print()

    start = time()
    results = []

    if num_workers > 1:
        # Parallel execution with multiprocessing.Pool
        # Pack args into tuples for map() since we need to pass multiple params
        # F689: plain starmap blocks FOREVER if a worker dies hard (the os._exit
        # class inside transpiled code) — the pool never notices the lost result.
        # Collect with a timeout instead; on expiry, fall back to a serial pass
        # over whichever ROMs never returned, so a worker crash degrades to a
        # slower sweep instead of a wedged one.
        rom_args = [(rom, args.level, args.frame, test_types.get(rom.name, "Smoke"),
                     args.enable_irq_latency, args.use_existing) for rom in roms]
        try:
            with multiprocessing.Pool(processes=num_workers) as pool:
                # ~91 ROMs * worst-legal 95s / workers, plus slack: a generous ceil
                collect_deadline = (len(roms) * 100.0) / max(1, num_workers) + 300.0
                results = pool.starmap_async(run_single_rom_worker, rom_args).get(timeout=collect_deadline)
        except multiprocessing.TimeoutError:
            print(f"[WEDGE] parallel collection timed out after {collect_deadline:.0f}s — "
                  f"falling back to serial completion for the lost remainder", flush=True)
            results = []
            have = set()
            # first recover whatever did finish is impossible post-terminate;
            # rerun everything serially is too slow — rerun in FRESH parallel
            # with 1 worker fewer (one is presumed dead), still bounded:
            try:
                with multiprocessing.Pool(processes=max(1, num_workers - 1)) as pool2:
                    results = pool2.starmap_async(run_single_rom_worker, rom_args).get(
                        timeout=(len(roms) * 100.0) + 300.0)
            except multiprocessing.TimeoutError:
                print("[WEDGE] fallback pool also timed out — running the tail serially", flush=True)
                results = []
                for rom, lvl, frame, ttype, irq_lat, use_exc in rom_args:
                    results.append(test_rom_worker(rom, lvl, frame, ttype,
                                 enable_irq_latency=irq_lat, use_existing=use_exc))
    else:
        # Serial execution (backward compatible)
        for i, rom in enumerate(roms, 1):
            result = test_rom_worker(
                rom, args.level, args.frame,
                test_types.get(rom.name, "Smoke"),
                enable_irq_latency=args.enable_irq_latency,
                use_existing=args.use_existing
            )
            results.append(result)

            # Print per-ROM status
            name = result["name"]
            l1 = "PASS" if result["level1"] else "FAIL"
            l2 = "PASS" if result["level2"] else ("SKIP" if result["level2_status"] == "skipped" else "FAIL")
            l3 = ("PASS" if result["level3"] else
                  "SKIP" if result["level3_status"] == "skipped" else
                  result["level3_status"].upper())

            l1_icon = "L1:PASS" if result["level1"] else f"L1:FAIL"
            l2_icon = f"L2:{l2}" if args.level >= 2 else ""
            l3_icon = f"L3:{l3}" if args.level >= 3 else ""

            print(f"[{i:3d}/{len(roms)}] {name:30s} {l1_icon:10s} {l2_icon:10s} {l3_icon:12s} ({result['elapsed']:.1f}s)")

    results.sort(key=lambda r: r["name"])
    elapsed = time() - start

    # --- Summary ---
    print()
    print("=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    print(f"Level:      {args.level}")
    print(f"Total ROMs: {len(results)}")
    print(f"Time:       {elapsed:.1f}s ({elapsed/len(results):.1f}s/ROM)")
    print()

    # Level 1
    l1_pass = sum(1 for r in results if r["level1"])
    l1_fail = len(results) - l1_pass
    print(f"Level 1 (syntax):     {l1_pass}/{len(results)} passed, {l1_fail} failed")

    if args.level >= 2:
        l2_run = [r for r in results if r["level2_status"] != "skipped"]
        l2_pass = sum(1 for r in l2_run if r["level2"])
        l2_fail = len(l2_run) - l2_pass
        print(f"Level 2 (execution):  {l2_pass}/{len(l2_run)} passed, {l2_fail} failed")

    if args.level >= 3:
        l3_run = [r for r in results if r["level3_status"] not in ("skipped", "no_golden")]
        l3_pass = sum(1 for r in l3_run if r["level3"])
        l3_fail = sum(1 for r in l3_run if r["level3_status"] == "fail")
        l3_inc = sum(1 for r in l3_run if r["level3_status"] == "inconclusive")
        l3_marg = sum(1 for r in l3_run if r["level3_status"] == "marginal")
        l3_nog = sum(1 for r in results if r["level3_status"] == "no_golden")
        l3_skip = sum(1 for r in results if r["level3_status"] == "skipped")
        print(f"Level 3 (visual):     {l3_pass}/{len(l3_run)} passed, {l3_fail} failed, {l3_inc} inconclusive")
        if l3_marg:
            print(f"                      {l3_marg} MARGINAL — runs and is close, but above the 5% pass bar")
            print(f"                      (these are not certified; see the F457/F459 entry in WORKPLAN.md)")
        if l3_skip:
            print(f"                      ({l3_skip} ROMs skipped — non-visual test type)")
        if l3_nog:
            print(f"                      ({l3_nog} ROMs without golden screenshots)")

    # Failed ROMs detail
    failed = [r for r in results if not r["level1"] or
              (args.level >= 2 and r["level2_status"] not in ("skipped", "pass") and r["level1"]) or
              (args.level >= 3 and r["level3_status"] == "fail")]
    if failed:
        print()
        print("-" * 60)
        print("FAILED ROMs:")
        for r in failed:
            reasons = []
            if not r["level1"]:
                reasons.append(f"L1:{r['level1_status']}")
            elif args.level >= 2 and r["level2_status"] not in ("skipped", "pass"):
                reasons.append(f"L2:{r['level2_status']}")
            elif args.level >= 3 and r["level3_status"] == "fail":
                reasons.append(f"L3:{r['level3_detail'][:80] if r['level3_detail'] else 'fail'}")
            print(f"  {r['name']:30s} {' | '.join(reasons)}")
        print("-" * 60)

    # JSON report
    report = {
        "timestamp": datetime.now().isoformat(),
        "level": args.level,
        "frame": args.frame,
        "total_roms": len(results),
        "elapsed_seconds": round(elapsed, 2),
        "summary": {
            "level1_pass": l1_pass,
            "level1_fail": l1_fail,
        },
        "roms": results,
    }
    if args.level >= 2:
        report["summary"]["level2_pass"] = l2_pass
        report["summary"]["level2_fail"] = l2_fail
    if args.level >= 3:
        report["summary"]["level3_pass"] = l3_pass
        report["summary"]["level3_marginal"] = l3_marg
        report["summary"]["level3_fail"] = l3_fail
        report["summary"]["level3_inconclusive"] = l3_inc
        report["summary"]["level3_no_golden"] = l3_nog
        # Accounting check: every ROM must land in exactly one bucket. A missing key
        # once hid 19 MARGINAL rows (72 + 0 + 0 != 91) from anything reading the JSON.
        accounted = l3_pass + l3_marg + l3_fail + l3_inc + l3_nog + l3_skip
        if accounted != len(results):
            print(f"WARNING: L3 buckets account for {accounted} of {len(results)} ROMs",
                  file=sys.stderr)

    if args.json:
        with open(args.json, "w") as f:
            json.dump(report, f, indent=2)
        print(f"\nJSON report: {args.json}")
    else:
        default_report = PROJECT_ROOT / "test-reports" / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        default_report.parent.mkdir(parents=True, exist_ok=True)
        with open(default_report, "w") as f:
            json.dump(report, f, indent=2)
        print(f"\nJSON report: {default_report}")

    # Exit code: fail if any L1 failed, or any L2/L3 failed at the requested level.
    # INCONCLUSIVE and no_golden also fail: a ROM the harness could not verify is not
    # a passing ROM, and the gating tiers consume this exit code.
    has_failures = l1_fail > 0
    if args.level >= 2:
        has_failures = has_failures or l2_fail > 0
    if args.level >= 3:
        has_failures = has_failures or l3_fail > 0 or l3_inc > 0 or l3_nog > 0
    # MARGINAL ROMs (5-30% pixel diff) are not verified work. In strict mode they make
    # the run non-zero so a caller cannot read "exit 0" as "the suite is certified".
    if args.level >= 3 and getattr(args, "strict", False) and l3_marg > 0:
        has_failures = True
    sys.exit(1 if has_failures else 0)


if __name__ == "__main__":
    main()
