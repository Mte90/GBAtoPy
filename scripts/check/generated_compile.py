#!/usr/bin/env python3
"""
generated_compile.py — Verify generated Python output compiles without syntax errors.

Gates the "output style contract": generated .py files must be syntactically valid
Python. This is a minimal but necessary check — a syntax error in rarely-taken
code would ship silently without this gate.

Usage:
    python3 scripts/check/generated_compile.py [--rom ROM1 [ROM2 ...]]

Exits non-zero when any transpiled ROM fails to compile.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Tuple

# Baseline: measured 2026-11-20 on stripes.gba and mode2.gba
# Both transpile to syntactically valid Python with 0 compilation errors.
# Any new compilation error indicates a codegen regression.
COMPILE_ERROR_BASELINE = 0


def transpile_rom(rom_path: str, output_dir: str) -> Tuple[str, bool]:
    """Transpile a ROM to the output directory. Returns (output_path, success)."""
    rom_name = Path(rom_path).stem
    output_path = os.path.join(output_dir, f"{rom_name}.py")

    cli_bin = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
        "target",
        "release",
        "gbatopy-cli",
    )

    try:
        result = subprocess.run(
            [cli_bin, "pipeline", "--rom", rom_path, "--output", output_path],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0:
            return output_path, False
        if not os.path.exists(output_path):
            return output_path, False
        return output_path, True
    except subprocess.TimeoutExpired:
        return output_path, False
    except Exception as e:
        print(f"  Error transpiling {rom_path}: {e}", file=sys.stderr)
        return output_path, False


def check_compile(filepath: str) -> Tuple[bool, str]:
    """Check if a Python file compiles without syntax errors.
    
    Returns (success, error_message).
    """
    try:
        result = subprocess.run(
            [sys.executable, "-m", "py_compile", filepath],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            error_msg = result.stderr.strip() or result.stdout.strip() or "Unknown syntax error"
            return False, error_msg
        return True, ""
    except subprocess.TimeoutExpired:
        return False, "py_compile timeout"
    except Exception as e:
        return False, str(e)


def main():
    parser = argparse.ArgumentParser(
        description="Verify generated Python output compiles without syntax errors."
    )
    parser.add_argument(
        "--rom",
        nargs="+",
        default=["stripes", "mode2"],
        help="ROM names to transpile (default: stripes mode2)",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=None,
        help="Max allowed compile errors (default: measured baseline = 0)",
    )
    parser.add_argument(
        "--measure-only",
        action="store_true",
        help="Only measure, don't check threshold",
    )
    parser.add_argument(
        "--file",
        nargs="+",
        default=[],
        help="Additional Python files to check (e.g., fixtures)",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Show detailed output"
    )

    args = parser.parse_args()

    project_root = Path(__file__).parent.parent.parent
    roms_dir = project_root / "test_roms" / "roms"
    temp_dir = Path("/tmp/gbatopy/o21")
    temp_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("GBAtoPy Generated Output Compile Check")
    print("=" * 70)

    total_errors = 0
    passed_roms = []
    failed_roms = []

    # Transpile and check ROMs
    if not args.file:  # Only transpile if no --file provided
        print(f"\nTranspiling ROMs to {temp_dir}...")
        for rom_name in args.rom:
            rom_path = roms_dir / f"{rom_name}.gba"
            if not rom_path.exists():
                print(f"  ⚠ ROM not found: {rom_path}", file=sys.stderr)
                continue

            print(f"  Transpiling {rom_name}...")
            output_path, success = transpile_rom(str(rom_path), str(temp_dir))

            if not success:
                print(f"  ✗ Transpile failed for {rom_name}", file=sys.stderr)
                failed_roms.append((rom_name, "transpile failed"))
                total_errors += 1
                continue

            # Check compilation
            compile_ok, error_msg = check_compile(output_path)

            if not compile_ok:
                print(f"  ✗ Compile failed: {error_msg}", file=sys.stderr)
                failed_roms.append((rom_name, error_msg))
                total_errors += 1
            else:
                print(f"  ✓ {rom_name}.py compiles cleanly")
                passed_roms.append(rom_name)

    # Check provided files (--file mode for negative testing)
    for filepath in args.file:
        if not os.path.exists(filepath):
            print(f"  ⚠ File not found: {filepath}", file=sys.stderr)
            continue

        print(f"  Checking {filepath}...")
        compile_ok, error_msg = check_compile(filepath)

        if not compile_ok:
            print(f"  ✗ Compile failed: {error_msg}", file=sys.stderr)
            failed_roms.append((os.path.basename(filepath), error_msg))
            total_errors += 1
        else:
            print(f"  ✓ {os.path.basename(filepath)} compiles cleanly")
            passed_roms.append(os.path.basename(filepath))

    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Passed: {len(passed_roms)}")
    for item in passed_roms:
        print(f"  ✓ {item}")
    
    if failed_roms:
        print(f"\nFailed: {len(failed_roms)}")
        for item, error in failed_roms:
            print(f"  ✗ {item}: {error}")

    print(f"\nTotal compile errors: {total_errors}")

    # Threshold check
    if args.measure_only:
        print("\n[measure-only mode, no threshold check]")
        return 0

    # Default threshold: measured baseline (0)
    if args.threshold is None:
        threshold = COMPILE_ERROR_BASELINE
        print(f"\nThreshold: {threshold} (recorded baseline, strict)")
    else:
        threshold = args.threshold
        print(f"\nThreshold: {threshold} (user-specified)")

    if total_errors > threshold:
        print(f"\n✗ FAIL: {total_errors} compile errors exceed threshold {threshold}")
        return 1
    else:
        print(f"\n✓ PASS: {total_errors} compile errors within threshold {threshold}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
