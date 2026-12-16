#!/usr/bin/env python3
"""
Check that transpiled .py files are standalone — zero external imports except pygame/numpy.

Per AGENTS.md scope: generated .py must be "standalone — zero external imports except
pygame (and numpy if needed)". This script enforces that contract mechanically.

Usage:
    python3 scripts/verify/check_standalone.py /tmp/rom.py
    python3 scripts/verify/check_standalone.py --dir /tmp
    python3 scripts/verify/check_standalone.py --strict /tmp/rom.py
    python3 scripts/verify/check_standalone.py --strict-all /tmp/rom.py
"""

import argparse
import ast
import glob
import os
import sys
from typing import List, Tuple, Set, Dict

# Allowlist of permitted external modules
ALLOWED_EXTERNAL = {"pygame", "numpy"}

# Collect stdlib module names (Python 3.10+)
STDLIB_MODULES = set(sys.stdlib_module_names)


class ImportChecker(ast.NodeVisitor):
    """AST visitor that classifies imports as hard or optional."""
    
    def __init__(self, allowed_external: Set[str], stdlib_modules: Set[str]):
        self.allowed_external = allowed_external
        self.stdlib_modules = stdlib_modules
        self.local_defs: Set[str] = set()
        # Stack of try blocks: each element is (line_start, catches_import_error)
        self.try_stack: List[Tuple[int, bool]] = []
        # Results
        self.hard_violations: List[Tuple[str, int]] = []  # (module, line)
        self.optional_violations: List[Tuple[str, int]] = []  # (module, line)
    
    def collect_local_definitions(self, source: str) -> Set[str]:
        """Collect top-level def/class names defined in the file."""
        local_names = set()
        try:
            tree = ast.parse(source)
            for node in ast.iter_child_nodes(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    local_names.add(node.name)
        except SyntaxError:
            pass
        return local_names
    
    def _is_catching_import_error(self, handler: ast.except_handler) -> bool:
        """Check if an except handler catches ImportError or ModuleNotFoundError."""
        if handler.type is None:
            # Bare except: catches everything
            return True
        if isinstance(handler.type, ast.Name):
            return handler.type.id in ("ImportError", "ModuleNotFoundError")
        return False
    
    def visit_Try(self, node: ast.Try):
        """Track try blocks that catch ImportError/ModuleNotFoundError."""
        catches = any(self._is_catching_import_error(h) for h in node.handlers)
        self.try_stack.append((node.lineno, catches))
        self.generic_visit(node)
        self.try_stack.pop()
    
    def _check_import(self, module: str, lineno: int):
        """Check if an import is a violation and classify it."""
        if module in self.local_defs:
            return  # Local definition, not an external import
        if module in self.allowed_external or module in self.stdlib_modules:
            return  # Allowed module
        
        # This is a violation - check if it's in a try block catching ImportError
        is_optional = any(catches for _, catches in self.try_stack)
        if is_optional:
            self.optional_violations.append((module, lineno))
        else:
            self.hard_violations.append((module, lineno))
    
    def visit_Import(self, node: ast.Import):
        """Visit import statements."""
        for alias in node.names:
            module = alias.name.split(".")[0]
            self._check_import(module, node.lineno)
    
    def visit_ImportFrom(self, node: ast.ImportFrom):
        """Visit from-import statements."""
        if node.module and node.level == 0:  # Skip relative imports
            module = node.module.split(".")[0]
            self._check_import(module, node.lineno)


def check_file(path: str) -> Dict[str, List[Tuple[str, int]]]:
    """
    Check a single .py file for non-standalone imports.
    Returns dict with 'hard' and 'optional' violation lists.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            source = f.read()
    except (IOError, OSError) as e:
        print(f"ERROR: Cannot read {path}: {e}", file=sys.stderr)
        return {"hard": [("IO_ERROR", 0)], "optional": []}

    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        print(f"WARNING: Syntax error in {path}: {e}", file=sys.stderr)
        return {"hard": [("SYNTAX_ERROR", e.lineno or 0)], "optional": []}

    # Collect local definitions and check imports
    checker = ImportChecker(ALLOWED_EXTERNAL, STDLIB_MODULES)
    checker.local_defs = checker.collect_local_definitions(source)
    
    # Walk the AST and classify imports
    checker.visit(tree)
    
    return {"hard": checker.hard_violations, "optional": checker.optional_violations}


def find_python_files(path: str) -> List[str]:
    """Find all .py files in the given path (file or directory)."""
    if os.path.isfile(path):
        return [path]
    elif os.path.isdir(path):
        return sorted(glob.glob(os.path.join(path, "**/*.py"), recursive=True))
    else:
        print(f"ERROR: Path does not exist: {path}", file=sys.stderr)
        return []


def main():
    parser = argparse.ArgumentParser(
        description="Check that transpiled .py files are standalone (no external imports except pygame/numpy)."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="One or more .py files or directories to check",
    )
    parser.add_argument(
        "--dir",
        metavar="PATH",
        help="Directory to scan for .py files (default: /tmp if no paths given)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 on hard violations only (default: report only, exit 0)",
    )
    parser.add_argument(
        "--strict-all",
        action="store_true",
        help="Exit 1 on hard AND optional violations (stricter than --strict)",
    )

    args = parser.parse_args()

    # Collect files to check
    files = []
    if args.paths:
        for path in args.paths:
            files.extend(find_python_files(path))
    elif args.dir:
        files = find_python_files(args.dir)
    else:
        # Default: check /tmp for .py files
        files = find_python_files("/tmp")

    if not files:
        print("No .py files found to check.")
        sys.exit(0)

    # Check each file
    total_hard = 0
    total_optional = 0
    files_with_hard = 0
    files_with_optional = 0

    for filepath in sorted(files):
        violations = check_file(filepath)
        hard = violations["hard"]
        optional = violations["optional"]
        
        if hard or optional:
            print(f"\n{filepath}:")
            if hard:
                files_with_hard += 1
                total_hard += len(hard)
                print("  [HARD] Unguarded external imports:")
                for module, lineno in hard:
                    print(f"    Line {lineno}: import '{module}'")
            if optional:
                files_with_optional += 1
                total_optional += len(optional)
                print("  [OPTIONAL] Guarded imports (try/except ImportError):")
                for module, lineno in optional:
                    print(f"    Line {lineno}: import '{module}'")

    # Summary
    print(f"\n{'=' * 60}")
    print(f"Checked {len(files)} file(s)")
    print(f"  Hard violations:     {total_hard} in {files_with_hard} file(s)")
    print(f"  Optional violations: {total_optional} in {files_with_optional} file(s)")

    # Exit code
    if args.strict and total_hard > 0:
        sys.exit(1)
    if args.strict_all and (total_hard > 0 or total_optional > 0):
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
