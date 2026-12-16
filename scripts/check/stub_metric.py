#!/usr/bin/env python3
"""
stub_metric.py — Count stub markers in generated Python output and runtime templates.

Measures "Zero Tolerance for Stubs" rule (AGENTS.md §Zero Tolerance for Stubs):
- pass bodies
- return None/return 0 placeholders
- NotImplementedError
- TODO:/FIXME: comments
- empty function bodies
- print()-only functions

Usage:
    python3 scripts/check/stub_metric.py [--threshold N] [--rom ROM1 [ROM2 ...]]

Exits non-zero when stub count exceeds threshold.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

# Stub marker patterns
STUB_PATTERNS = {
    "standalone_pass": re.compile(r"^\s*pass\s*$"),
    "return_none": re.compile(r"\breturn\s+None\b"),
    "return_zero": re.compile(r"\breturn\s+0\b"),
    "not_implemented": re.compile(r"\bNotImplementedError\b"),
    "todo": re.compile(r"#\s*TODO:"),
    "fixme": re.compile(r"#\s*FIXME:"),
}

# Legitimate patterns (excluded from stub count)
LEGITIMATE_PATTERNS = {
    # `except ...: pass` is a deliberate no-op for error handling
    "except_pass": re.compile(r"^\s*except\s+.*:\s*pass\s*$"),
    # `return 0` in arithmetic/bitwise contexts (e.g., shift by 0, size calculations)
    # We'll exclude lines with arithmetic operators nearby
    "return_zero_arithmetic": re.compile(r"\breturn\s+0\s*[+\-*/&|^]"),
    # `return None, 0` tuple returns
    "return_none_tuple": re.compile(r"\breturn\s+None\s*,"),
}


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


# Placeholder functions present when the baseline was recorded. Measured 2026-11-20:
# 4 (bios.py swi_sound_channel_clear + rtc.py _read_si/_read_sck/_read_cs). The gate
# fails on any increase, so the baseline tracks the measurement rather than sitting 14
# stubs above it — that slack would have hidden a whole new stub from the gate.
STUB_BASELINE = 4


def _stub_function_lines(tree, skip_names=None) -> List[Tuple[int, str]]:
    """Find functions whose whole body is a placeholder.

    A text match on `return 0` counts guards and fallbacks; a stub is structural,
    so only a body that is a single `pass`, or a single `return` of a constant,
    qualifies. Anything with real statements is ordinary code.

    skip_names: function names already counted in runtime templates — transpiled
    output copies them verbatim, so they are not new stubs.
    """
    import ast as _ast

    skip_names = skip_names or set()
    hits = []
    for node in _ast.walk(tree):
        if not isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef)):
            continue
        if node.name in skip_names:
            continue
        body = [s for s in node.body if not isinstance(s, _ast.Expr) or not isinstance(s.value, _ast.Constant)]
        if len(body) != 1:
            continue
        only = body[0]
        if isinstance(only, _ast.Pass):
            hits.append((node.lineno, f"{node.name}: body is only `pass`"))
        elif isinstance(only, _ast.Return) and isinstance(only.value, _ast.Constant):
            hits.append((node.lineno, f"{node.name}: body is only `return {only.value.value!r}`"))
    return hits


def scan_file_for_stubs(filepath: str, skip_names=None) -> Dict[str, List[Tuple[int, str]]]:
    """
    Scan a Python file for stub markers.
    Returns a dict mapping marker_type -> list of (line_number, line_content).

    skip_names: function names to skip (already counted in runtime templates).
    """
    results = {pattern: [] for pattern in STUB_PATTERNS}

    try:
        import ast as _ast

        source = open(filepath, "r", encoding="utf-8").read()
        try:
            tree = _ast.parse(source)
        except SyntaxError:
            tree = None

        if tree is not None:
            # Structural answer supersedes the text heuristics: only placeholder bodies
            # are stubs, so a guard like `if channel < 0: return 0` is not counted.
            results["standalone_pass"] = []
            results["return_zero"] = []
            results["return_none"] = []
            for line_num, desc in _stub_function_lines(tree, skip_names):
                results["standalone_pass"].append((line_num, desc))

        for line_num, line in enumerate(source.splitlines(), start=1):
            # Skip legitimate patterns first
            is_legitimate = False
            for legit_name, legit_pattern in LEGITIMATE_PATTERNS.items():
                if legit_pattern.search(line):
                    is_legitimate = True
                    break

            if is_legitimate:
                continue

            # Only the markers that are unambiguous as text
            for marker_type in ("not_implemented", "todo", "fixme"):
                if marker_type in results and STUB_PATTERNS[marker_type].search(line):
                    results[marker_type].append((line_num, line.rstrip()))
    except Exception as e:
        print(f"  Error reading {filepath}: {e}", file=sys.stderr)

    return results


def _collect_stub_names(results: Dict[str, List[Tuple[int, str]]]) -> set:
    """Extract function names from stub results for deduplication."""
    names = set()
    for matches in results.values():
        for _line_num, desc in matches:
            if ":" in desc:
                names.add(desc.split(":")[0])
    return names


def format_results(
    filename: str, results: Dict[str, List[Tuple[int, str]]]
) -> str:
    """Format stub results for a single file."""
    lines = [f"\n{filename}:"]

    total = 0
    for marker_type, matches in results.items():
        if matches:
            count = len(matches)
            total += count
            lines.append(f"  {marker_type}: {count}")
            # Show first 3 matches as examples
            for line_num, content in matches[:3]:
                lines.append(f"    L{line_num}: {content[:60]}...")
            if len(matches) > 3:
                lines.append(f"    ... and {len(matches) - 3} more")

    if total == 0:
        lines.append("  (no stub markers found)")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Count stub markers in generated Python output and runtime templates."
    )
    parser.add_argument(
        "--rom",
        nargs="+",
        default=["stripes", "mode2"],
        help="ROM names to transpile (default: stripes mode2)",
    )
    parser.add_argument(
        "--file",
        nargs="+",
        default=[],
        help="Additional Python files to scan (e.g., fixtures)",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=None,
        help="Max allowed stub count (default: measured baseline + 10%%)",
    )
    parser.add_argument(
        "--measure-only",
        action="store_true",
        help="Only measure, don't check threshold",
    )
    parser.add_argument(
        "--runtime-only",
        action="store_true",
        help="Only scan runtime templates, don't transpile ROMs",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Show detailed output"
    )

    args = parser.parse_args()

    project_root = Path(__file__).parent.parent.parent
    roms_dir = project_root / "test_roms" / "roms"
    runtime_dir = (
        project_root / "crates" / "gbatopy-cli" / "assets" / "gba_runtime"
    )
    temp_dir = project_root / "/tmp/gbatopy/r15"
    temp_dir.mkdir(parents=True, exist_ok=True)

    all_results: Dict[str, Dict[str, List[Tuple[int, str]]]] = {}
    total_stubs = 0

    print("=" * 70)
    print("GBAtoPy Stub Marker Metric")
    print("=" * 70)

    # Scan runtime templates
    if not args.runtime_only or args.threshold is None:
        print("\nScanning runtime templates...")

        # Scan each runtime file individually
        runtime_total = 0
        for py_file in sorted(runtime_dir.glob("*.py")):
            results = scan_file_for_stubs(str(py_file))
            all_results[f"runtime/{py_file.name}"] = results
            runtime_total += sum(len(m) for m in results.values())
            if args.verbose:
                print(format_results(f"runtime/{py_file.name}", results))

        print(f"  Runtime total: {runtime_total} markers")

    # Collect runtime stub function names so transpiled output copies are not
    # double-counted — the codegen copies runtime templates verbatim, so a stub
    # in the runtime that appears in transpiled output is the same stub, not a
    # new one.
    runtime_stub_names: set = set()
    for filename, results in all_results.items():
        if filename.startswith("runtime/"):
            runtime_stub_names.update(_collect_stub_names(results))

    # Transpile and scan ROMs
    if not args.runtime_only:
        print(f"\nTranspiling ROMs to {temp_dir}...")
        for rom_name in args.rom:
            rom_path = roms_dir / f"{rom_name}.gba"
            if not rom_path.exists():
                print(f"  ⚠ ROM not found: {rom_path}", file=sys.stderr)
                continue

            print(f"  Transpiling {rom_name}...")
            output_path, success = transpile_rom(str(rom_path), str(temp_dir))

            if not success:
                print(
                    f"  ✗ Transpile failed for {rom_name}",
                    file=sys.stderr,
                )
                continue

            results = scan_file_for_stubs(output_path, skip_names=runtime_stub_names)
            filename = f"transpiled/{rom_name}.py"
            all_results[filename] = results

            # Count stubs (excluding legitimate patterns)
            file_total = sum(len(matches) for matches in results.values())
            total_stubs += file_total

            if args.verbose:
                print(format_results(filename, results))

    # Scan additional files
    for filepath in args.file:
        if not os.path.exists(filepath):
            print(f"  ⚠ File not found: {filepath}", file=sys.stderr)
            continue

        results = scan_file_for_stubs(filepath)
        all_results[filepath] = results
        file_total = sum(len(matches) for matches in results.values())
        total_stubs += file_total

        if args.verbose:
            print(format_results(filepath, results))

    # Summary
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)

    # Aggregate by category
    runtime_total = 0
    transpiled_total = 0

    for filename, results in all_results.items():
        file_total = sum(len(matches) for matches in results.values())
        if filename.startswith("runtime/"):
            runtime_total += file_total
        else:
            transpiled_total += file_total

    print(f"Runtime templates: {runtime_total} markers")
    print(f"Transpiled output: {transpiled_total} markers")
    print(f"TOTAL: {runtime_total + transpiled_total} markers")

    # Breakdown by marker type
    print("\nBreakdown by marker type:")
    type_totals: Dict[str, int] = {}
    for results in all_results.values():
        for marker_type, matches in results.items():
            type_totals[marker_type] = (
                type_totals.get(marker_type, 0) + len(matches)
            )

    for marker_type, count in sorted(type_totals.items(), key=lambda x: -x[1]):
        print(f"  {marker_type}: {count}")

    # Threshold check
    if args.measure_only:
        print("\n[measure-only mode, no threshold check]")
        return 0

    # Default threshold: measured baseline + 10%
    if args.threshold is None:
        # Strict: any new placeholder fails the build. The count comes from a recorded
        # baseline, not from this run, and is lowered as placeholders are removed.
        threshold = STUB_BASELINE
        print(f"\nThreshold: {threshold} (recorded baseline, strict)")
    else:
        threshold = args.threshold
        print(f"\nThreshold: {threshold} (user-specified)")

    total = runtime_total + transpiled_total
    if total > threshold:
        print(f"\n✗ FAIL: {total} stub markers exceed threshold {threshold}")
        return 1
    else:
        print(f"\n✓ PASS: {total} stub markers within threshold {threshold}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
