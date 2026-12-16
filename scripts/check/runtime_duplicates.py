#!/usr/bin/env python3
"""
Detect duplicated function definitions across GBA runtime modules.

This check identifies functions defined in more than one module within
crates/gbatopy-cli/assets/gba_runtime/, which is a drift risk since the
runtime has duplicated execution paths (fast-path codegen vs fallback
interpreters in cpu.py/arm7tdmi.py).

Usage:
    python3 scripts/check/runtime_duplicates.py [--measure-only]

Exit codes:
    0 - No new duplicates outside the known list
    1 - New duplicates detected (outside known list)
    2 - Usage error
"""

import ast
import sys
from pathlib import Path
from collections import defaultdict

# Runtime modules directory (relative to project root)
RUNTIME_DIR = Path("crates/gbatopy-cli/assets/gba_runtime")

# Known duplicate function names — legitimate duplicates that document
# two execution paths and must be kept in sync. This list is recorded
# from the initial measurement (2026-11-20) and should only grow when
# a new legitimate duplicate pair is intentionally added.
KNOWN_DUPLICATES = {
    # __init__ is ubiquitous — skip it
    "__init__",
    # These are legitimate: same interface, different implementations
    "read_register",      # arm7tdmi.py (CPU reg) vs ppu.py (MMIO)
    "write_register",     # ppu.py vs timers.py vs serial.py (MMIO handlers)
    "step",               # apu.py channels vs timers.py
    "attach_interrupts",  # cpu.py vs ppu.py (different targets)
    "attach_dma",         # cpu.py vs ppu.py (different targets)
    "attach_apu",         # cpu.py vs ppu.py (different targets)
    "check_condition",    # Multiple ARM condition checkers
    "register_handler",   # Interrupt handlers
    "trigger",            # Timer triggers
    "_switch_mode",       # CPU mode switching
    "set_dump_directory", # Debug hooks
    # Methods with same name in different classes
    "load",               # rom.py (ROM loading) vs save_state.py (state loading)
    "read_bytes",         # memory.py (memory access) vs rom.py (ROM data access)
    "save_diff_report",   # cpu.py (CPU state diff) vs memory.py (memory state diff)
}

# Functions that are expected to appear in multiple modules with
# similar signatures but different implementations
LEGITIMATE_INTERFACES = {
    "read_register",
    "write_register",
    "step",
    "trigger",
    "register_handler",
}


def get_function_body_size(node: ast.FunctionDef) -> int:
    """Return approximate body size in lines."""
    return node.end_lineno - node.lineno + 1 if node.end_lineno else 1


def extract_functions(filepath: Path) -> dict[str, list[tuple[int, int, ast.FunctionDef]]]:
    """Extract all function definitions from a Python file.

    Returns: dict mapping function name -> list of (line, size, node)
    """
    try:
        source = filepath.read_text()
        tree = ast.parse(source)
    except (SyntaxError, UnicodeDecodeError) as e:
        print(f"⚠ Skipping {filepath}: {e}", file=sys.stderr)
        return {}

    functions = defaultdict(list)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            # Skip private helpers starting with _
            if node.name.startswith("_") and node.name != "__init__":
                continue
            size = get_function_body_size(node)
            functions[node.name].append((node.lineno, size, node))

    return dict(functions)


def compare_bodies(name: str, defs: list[tuple[str, int, int, ast.FunctionDef]]) -> str:
    """Compare function bodies and return drift description if found."""
    if len(defs) < 2:
        return ""

    issues = []
    for i in range(len(defs) - 1):
        file1, line1, size1, node1 = defs[i]
        file2, line2, size2, node2 = defs[i + 1]

        # Compare line counts
        if abs(size1 - size2) > 20:  # More than 20 lines difference
            issues.append(
                f"Body size mismatch: {file1}:{line1} has {size1} lines, {file2}:{line2} has {size2} lines"
            )

        # Compare number of arguments
        args1 = len(node1.args.args)
        args2 = len(node2.args.args)
        if args1 != args2:
            issues.append(
                f"Argument count mismatch: {file1}:{line1} has {args1} args, {file2}:{line2} has {args2} args"
            )

    return "; ".join(issues) if issues else ""


def main():
    measure_only = "--measure-only" in sys.argv
    runtime_path = Path(__file__).parent.parent.parent / RUNTIME_DIR

    if not runtime_path.exists():
        print(f"❌ Runtime directory not found: {runtime_path}", file=sys.stderr)
        return 2

    # Collect all functions across all runtime modules
    all_functions: dict[str, list[tuple[str, int, int, ast.FunctionDef]]] = defaultdict(list)

    for py_file in sorted(runtime_path.glob("*.py")):
        # Skip test files and __init__.py
        if py_file.name.startswith("test_") or py_file.name == "__init__.py":
            continue

        functions = extract_functions(py_file)
        for name, defs in functions.items():
            for line, size, node in defs:
                all_functions[name].append((str(py_file.relative_to(Path(__file__).parent.parent.parent)), line, size, node))

    # Find duplicates (functions defined in more than one file)
    duplicates = {
        name: defs for name, defs in all_functions.items()
        if len(defs) > 1
    }

    # Separate known vs unknown duplicates
    known_found = {}
    unknown_found = {}

    for name, defs in sorted(duplicates.items()):
        # Skip __init__ — it's ubiquitous and not a drift risk
        if name == "__init__":
            continue

        files = set(d[0] for d in defs)
        if len(files) == 1:
            # Same file — not a cross-module duplicate
            continue

        # Check if this is a known duplicate
        if name in KNOWN_DUPLICATES or name in LEGITIMATE_INTERFACES:
            known_found[name] = defs
        else:
            unknown_found[name] = defs

    # Report results
    print("=" * 70)
    print("Runtime Duplicate Function Check")
    print("=" * 70)
    print(f"Scanned: {RUNTIME_DIR}/*.py")
    print(f"Known duplicates allowed: {len(KNOWN_DUPLICATES) + len(LEGITIMATE_INTERFACES)}")
    print()

    # Report known duplicates (informational)
    if known_found:
        print("KNOWN DUPLICATES (legitimate, must be kept in sync):")
        print("-" * 70)
        for name, defs in sorted(known_found.items()):
            print(f"  {name}:")
            for file, line, size, _ in defs:
                print(f"    - {file}:{line} ({size} lines)")
            # Check for body drift
            drift = compare_bodies(name, defs)
            if drift:
                print(f"    ⚠ DRIFT: {drift}")
        print()

    # Report unknown duplicates (potential issues)
    if unknown_found:
        print("UNKNOWN DUPLICATES (potential drift risk):")
        print("-" * 70)
        for name, defs in sorted(unknown_found.items()):
            print(f"  ❌ {name}:")
            for file, line, size, _ in defs:
                print(f"    - {file}:{line} ({size} lines)")
            # Check for body drift
            drift = compare_bodies(name, defs)
            if drift:
                print(f"    ⚠ DRIFT: {drift}")
        print()

    # Summary
    print("=" * 70)
    print(f"Summary: {len(known_found)} known, {len(unknown_found)} unknown duplicates")
    print("=" * 70)

    # Exit code
    if unknown_found and not measure_only:
        print("\n❌ FAIL: New duplicates detected outside known list")
        print("Add to KNOWN_DUPLICATES if legitimate, or fix the drift")
        return 1
    elif unknown_found:
        print("\n⚠ MEASURE-ONLY: New duplicates detected (not gating)")
        return 0
    else:
        print("\n✅ PASS: No new duplicates outside known list")
        return 0


if __name__ == "__main__":
    sys.exit(main())
