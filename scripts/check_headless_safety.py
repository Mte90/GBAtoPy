#!/usr/bin/env python3
"""
Headless Safety Checker for GBAtoPy Runtime

Scans Python files for pygame.event.get() and pygame.display.set_mode() calls
that are not properly guarded against headless mode.

Usage:
    python3 scripts/check_headless_safety.py

Exit codes:
    0 - All pygame calls are properly guarded
    1 - Found unguarded pygame calls
"""

import ast
import sys
from pathlib import Path
from typing import List, Tuple


# Directories to scan
SCAN_DIRS = [
    "crates/gbatopy-cli/assets/gba_runtime/",
    "crates/gbatopy-cli/assets/templates/",
]


class HeadlessSafetyChecker(ast.NodeVisitor):
    """AST visitor that checks for unguarded pygame calls."""

    def __init__(self, source_lines: List[str], filename: str):
        self.source_lines = source_lines
        self.filename = filename
        self.violations: List[Tuple[int, str, str]] = []  # (line, code, context)
        self.guard_depth = 0  # Count of active headless guards
        self.scope_stack: List[bool] = []  # Track if we're in a guarded scope

    def _is_headless_guard(self, node: ast.If) -> bool:
        """Check if an If node is a headless guard."""
        # Simple comparison: if not headless:
        if isinstance(node.test, ast.UnaryOp):
            if isinstance(node.test.op, ast.Not):
                if isinstance(node.test.operand, ast.Name):
                    return node.test.operand.id == "headless"
        # Comparison: if headless == False:
        if isinstance(node.test, ast.Compare):
            if len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.Eq):
                if len(node.test.comparators) == 1:
                    comparator = node.test.comparators[0]
                    if isinstance(comparator, ast.Constant):
                        if comparator.value is False:
                            if isinstance(node.test.left, ast.Name):
                                return node.test.left.id == "headless"
        # Function call: if pygame.display.get_init():
        if isinstance(node.test, ast.Call):
            if isinstance(node.test.func, ast.Attribute):
                if node.test.func.attr == "get_init":
                    return True
        # Environment check
        if isinstance(node.test, ast.Compare):
            if len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.NotEq):
                if isinstance(node.test.left, ast.Call):
                    call = node.test.left
                    if isinstance(call.func, ast.Attribute):
                        if call.func.attr == "get":
                            # Check for SDL_VIDEODRIVER check
                            if call.args:
                                first_arg = call.args[0]
                                if isinstance(first_arg, ast.Constant):
                                    if "SDL_VIDEODRIVER" in str(first_arg.value):
                                        return True
        return False

    def visit_If(self, node: ast.If):
        """Track if we're entering a headless guard block."""
        is_guard = self._is_headless_guard(node)
        if is_guard:
            self.guard_depth += 1
        self.generic_visit(node)
        if is_guard:
            self.guard_depth -= 1

    def visit_For(self, node: ast.For):
        """Track loops - loops don't add guards."""
        self.generic_visit(node)

    def visit_While(self, node: ast.While):
        """Track loops - loops don't add guards."""
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef):
        """Functions don't add guards unless they check headless."""
        self.generic_visit(node)

    def _is_unguarded(self) -> bool:
        """Check if current position is unguarded."""
        return self.guard_depth == 0

    def _get_context(self, lineno: int, context_lines: int = 3) -> str:
        """Get surrounding context lines."""
        start = max(0, lineno - context_lines - 1)
        end = min(len(self.source_lines), lineno + context_lines)
        lines = self.source_lines[start:end]
        return "\n".join(f"{start+i+1}: {line}" for i, line in enumerate(lines))

    def visit_Call(self, node: ast.Call):
        """Check for unguarded pygame calls."""
        # Check for pygame.event.get()
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "get"
            and isinstance(node.func.value, ast.Attribute)
            and node.func.value.attr == "event"
            and isinstance(node.func.value.value, ast.Name)
            and node.func.value.value.id == "pygame"
        ):
            if self._is_unguarded():
                line_content = self.source_lines[node.lineno - 1].strip()
                context = self._get_context(node.lineno)
                self.violations.append((node.lineno, line_content, context))

        # Check for pygame.display.set_mode()
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "set_mode"
            and isinstance(node.func.value, ast.Attribute)
            and node.func.value.attr == "display"
            and isinstance(node.func.value.value, ast.Name)
            and node.func.value.value.id == "pygame"
        ):
            if self._is_unguarded():
                line_content = self.source_lines[node.lineno - 1].strip()
                context = self._get_context(node.lineno)
                self.violations.append((node.lineno, line_content, context))

        self.generic_visit(node)


def check_file(filepath: Path) -> List[Tuple[int, str, str]]:
    """Check a single Python file for unguarded pygame calls."""
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            source = f.read()
            source_lines = source.splitlines()
    except Exception as e:
        print(f"Warning: Could not read {filepath}: {e}", file=sys.stderr)
        return []

    # Skip template fragments (not complete Python files)
    # Template fragments typically start with a docstring AND have no actual code
    stripped = source.strip()
    if (stripped.startswith("'''") or stripped.startswith('"""')) and \
       ('def ' not in source) and ('class ' not in source):
        # Template file with docstring placeholder and no code - skip
        return []

    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        # Template fragments and incomplete Python files will fail - skip silently
        return []

    checker = HeadlessSafetyChecker(source_lines, str(filepath))
    checker.visit(tree)
    return checker.violations


def main():
    """Main entry point."""
    project_root = Path(__file__).parent.parent
    all_violations: List[Tuple[str, int, str, str]] = []  # (file, line, code, context)

    for dir_path in SCAN_DIRS:
        full_path = project_root / dir_path
        if not full_path.exists():
            print(f"Warning: Directory not found: {full_path}", file=sys.stderr)
            continue

        for py_file in full_path.rglob("*.py"):
            # Skip test files
            if "tests" in py_file.parts or "test_" in py_file.name:
                continue

            violations = check_file(py_file)
            for lineno, code, context in violations:
                all_violations.append((str(py_file.relative_to(project_root)), lineno, code, context))

    if all_violations:
        print("❌ Found unguarded pygame calls that may crash in headless mode:")
        print("=" * 80)
        for filepath, lineno, code, context in all_violations:
            print(f"\n{filepath}:{lineno}")
            print(f"  {code}")
            print(f"  Context:")
            for line in context.split("\n"):
                print(f"    {line}")
        print("\n" + "=" * 80)
        print(f"Total: {len(all_violations)} unguarded call(s) found")
        sys.exit(1)
    else:
        print("✅ All pygame calls are properly guarded for headless mode")
        sys.exit(0)


if __name__ == "__main__":
    main()
