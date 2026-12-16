#!/usr/bin/env python3
"""
output_metrics.py — Report generated-output size and shape metrics.

Transpiles a small representative set of ROMs and reports per-ROM:
- Total lines
- Number of `def`s
- Number of dispatch-table entries
- Largest function (name + lines)
- Count of instructions routed through fallback interpreter path
- Stub count (from stub_metric.py rules)

This is a REPORTING tool, not a gate. It documents the output contract baseline
to compare against later — the numbers are a snapshot, not a target.

Usage:
    python3 scripts/verify/output_metrics.py

Output:
    Per-ROM metrics table printed to stdout.
    Raw data written to /tmp/gbatopy/o23/metrics.txt for later comparison.
"""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

# Representative ROM set — small, varied, covers different codegen paths
ROM_SET = ["stripes", "mode2", "dynamic-isometric"]

# Output directory (per AGENTS.md rule 39: scratch lives in /tmp/gbatopy/)
OUTPUT_DIR = "/tmp/gbatopy/o23"


def transpile_rom(rom_name: str, output_dir: str) -> Tuple[str, bool]:
    """Transpile a ROM to the output directory. Returns (output_path, success)."""
    rom_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
        "test_roms",
        "roms",
        f"{rom_name}.gba",
    )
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
            print(f"  ✗ Transpile failed for {rom_name}: {result.stderr}", file=sys.stderr)
            return output_path, False
        if not os.path.exists(output_path):
            print(f"  ✗ Output file not created for {rom_name}", file=sys.stderr)
            return output_path, False
        return output_path, True
    except subprocess.TimeoutExpired:
        print(f"  ✗ Transpile timeout for {rom_name}", file=sys.stderr)
        return output_path, False
    except Exception as e:
        print(f"  ✗ Error transpiling {rom_name}: {e}", file=sys.stderr)
        return output_path, False


def analyze_python_file(filepath: str) -> Dict[str, any]:
    """
    Analyze a transpiled Python file for output metrics.
    Returns dict with:
    - total_lines
    - def_count
    - dispatch_entries
    - largest_function: (name, line_count)
    - fallback_count
    - stub_count
    """
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            source = f.read()
    except (IOError, OSError) as e:
        print(f"  ✗ Cannot read {filepath}: {e}", file=sys.stderr)
        return None

    lines = source.splitlines()
    total_lines = len(lines)

    # Parse AST for structural analysis
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        print(f"  ✗ Syntax error in {filepath}: {e}", file=sys.stderr)
        return None

    # Count function definitions
    def_count = 0
    largest_function = ("", 0)
    fallback_count = 0

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            def_count += 1

            # Calculate function size
            if hasattr(node, 'end_lineno') and node.end_lineno:
                func_lines = node.end_lineno - node.lineno + 1
                if func_lines > largest_function[1]:
                    largest_function = (node.name, func_lines)

            # Check for fallback interpreter pattern
            # Look for functions that route to fallback interpreter
            func_source = "\n".join(lines[node.lineno-1:node.end_lineno])
            if "fallback" in func_source.lower() or "interpreter" in func_source.lower():
                # Count instructions in fallback path (heuristic: count lines with opcode dispatch)
                fallback_count += func_source.count("opcode")

    # Count dispatch-table entries (look for dictionary definitions in dispatch_table_arm/thumb)
    # Pattern: "    0xNN: func_" inside dispatch_table dictionaries
    dispatch_pattern = re.compile(r"^\s+0x[0-9A-Fa-f]+:\s+func_", re.MULTILINE)
    dispatch_entries = len(dispatch_pattern.findall(source))

    # FALLBACK COUNT HEURISTIC (static proxy)
    # Count _interp_fallback call sites vs dispatch-table entries.
    # The transpiler routes instructions either:
    #   (a) via dispatch_table → generated func_XXXX handlers (fast path)
    #   (b) via _interp_fallback calls (slow/unknown opcode path)
    # Static measurement: count occurrences of "_interp_fallback(" in the source.
    # This is a proxy for the share of instructions that cannot be statically dispatched.
    fallback_calls = source.count("_interp_fallback(")

    # Count stub markers (same logic as stub_metric.py)
    stub_patterns = {
        "standalone_pass": re.compile(r"^\s*pass\s*$"),
        "return_none": re.compile(r"\breturn\s+None\b"),
        "return_zero": re.compile(r"\breturn\s+0\b"),
        "not_implemented": re.compile(r"\bNotImplementedError\b"),
        "todo": re.compile(r"#\s*TODO:"),
        "fixme": re.compile(r"#\s*FIXME:"),
    }

    legitimate_patterns = {
        "except_pass": re.compile(r"^\s*except\s+.*:\s*pass\s*$"),
        "return_zero_arithmetic": re.compile(r"\breturn\s+0\s*[+\-*/&|^]"),
        "return_none_tuple": re.compile(r"\breturn\s+None\s*,"),
    }

    stub_count = 0
    for line_num, line in enumerate(lines, start=1):
        # Skip legitimate patterns
        is_legitimate = any(p.search(line) for p in legitimate_patterns.values())
        if is_legitimate:
            continue

        # Count stub markers
        for pattern in stub_patterns.values():
            if pattern.search(line):
                stub_count += 1
                break

    return {
        "total_lines": total_lines,
        "def_count": def_count,
        "dispatch_entries": dispatch_entries,
        "largest_function": largest_function,
        "fallback_count": fallback_calls,  # Static proxy: _interp_fallback call sites
        "stub_count": stub_count,
    }


def format_table(results: Dict[str, Dict]) -> str:
    """Format results as a compact table."""
    lines = []
    lines.append("=" * 90)
    lines.append("GBAtoPy Output Metrics — Generated Output Size and Shape")
    lines.append("=" * 90)
    lines.append("")
    lines.append(f"ROM Set: {', '.join(ROM_SET)}")
    lines.append(f"Date: {Path('/tmp/gbatopy/o23/metrics.txt').parent.parent.name} (snapshot, not a target)")
    lines.append(f"Command: python3 scripts/verify/output_metrics.py")
    lines.append("")
    lines.append("-" * 90)
    lines.append(f"{'ROM':<20} {'Lines':>8} {'Defs':>8} {'Dispatch':>10} {'Largest Func':>18} {'Fallback':>10} {'Stubs':>8}")
    lines.append("-" * 90)

    for rom_name in ROM_SET:
        if rom_name not in results:
            continue

        m = results[rom_name]
        largest = f"{m['largest_function'][0]} ({m['largest_function'][1]}l)"
        lines.append(
            f"{rom_name:<20} {m['total_lines']:>8} {m['def_count']:>8} {m['dispatch_entries']:>10} "
            f"{largest:<18} {m['fallback_count']:>10} {m['stub_count']:>8}"
        )

    lines.append("-" * 90)
    lines.append("")
    lines.append("Note: This is a baseline snapshot for observability — NOT a gate.")
    lines.append("The numbers document the output contract; they are not targets to hit.")
    lines.append("See docs/report/output-metrics.md for the full table and context.")

    return "\n".join(lines)


def main():
    # Create output directory
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    print("=" * 70)
    print("GBAtoPy Output Metrics — Transpile and Analyze")
    print("=" * 70)

    results = {}

    # Transpile and analyze each ROM
    print(f"\nTranspiling {len(ROM_SET)} ROMs to {OUTPUT_DIR}...")
    for rom_name in ROM_SET:
        print(f"  [{ROM_SET.index(rom_name) + 1}/{len(ROM_SET)}] {rom_name}...", end=" ")
        output_path, success = transpile_rom(rom_name, OUTPUT_DIR)

        if not success:
            print("FAILED")
            continue

        print("OK")

        # Analyze the transpiled output
        metrics = analyze_python_file(output_path)
        if metrics:
            results[rom_name] = metrics
            print(f"    → {metrics['total_lines']} lines, {metrics['def_count']} defs, "
                  f"{metrics['dispatch_entries']} dispatch entries")
        else:
            print("    → Analysis failed")

    # Format and print table
    table = format_table(results)
    print("\n" + table)

    # Write raw data to file
    metrics_file = os.path.join(OUTPUT_DIR, "metrics.txt")
    with open(metrics_file, "w") as f:
        f.write(table)
    print(f"\nRaw data written to: {metrics_file}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
