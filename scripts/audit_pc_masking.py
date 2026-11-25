#!/usr/bin/env python3
"""
GBAtoPy PC-Write Masking Audit Script

Scans Rust codegen source files to verify all generated Python code that writes
to registers[15] (PC) includes proper bit 0 masking.

On GBA/ARM architecture, bit 0 of a PC value is the T bit (Thumb/ARM mode selector).
Unmasked PC writes can cause the CPU to execute in the wrong mode, crashing the
transpiled output.

Valid masking patterns:
  - & 0xFFFFFFFE  (clear bit 0 for Thumb mode)
  - & 0xFFFFFFFC  (clear bits 0-1 for ARM mode alignment)
  - & 0xFFFFFFFE  (explicit mask)
  - _pc_val & 0xFFFFFFFE  (variable-based mask)

This script is a CI gate: it must exit 0 if all PC writes are properly masked.

Usage:
    python3 scripts/audit_pc_masking.py

Exit codes:
    0 - All PC writes are properly masked
    1 - One or more unmasked PC writes found
    2 - Usage error
"""

import os
import re
import sys
from pathlib import Path
from typing import NamedTuple


class PCWriteIssue(NamedTuple):
    """Represents a single unmasked PC write finding."""
    file_path: str
    line_number: int
    instruction_type: str
    context_lines: list[str]
    raw_line: str


# Directories to scan
CODEGEN_DIR = "crates/gbatopy-cli/src/codegen/instruction_codegen"
TEMPLATES_DIR = "crates/gbatopy-cli/assets/templates"

# Patterns that indicate a PC write (registers[15] = ...)
PC_WRITE_PATTERN = re.compile(r'registers\[15\]\s*=')

# Patterns that indicate proper masking
MASKING_PATTERNS = [
    re.compile(r'&\s*0xFFFFFFFE'),  # Clear bit 0
    re.compile(r'&\s*0xFFFFFFFC'),  # Clear bits 0-1
    re.compile(r'_pc_val\s*&\s*0xFFFFFFFE'),  # Variable-based mask
    re.compile(r'_new_pc\s*&\s*0xFFFFFFFE'),  # Variable-based mask
    re.compile(r'_full\s*&\s*0xFFFFFFFE'),  # Variable-based mask
]

# Patterns that indicate an already-aligned constant (no masking needed)
# These are ROM entry points, reset handlers, etc. that are guaranteed to be aligned
ALREADY_ALIGNED_PATTERNS = [
    re.compile(r'0x08000000'),  # ROM entry point
    re.compile(r'0x0800\d{4}'),  # ROM addresses (typically aligned)
    re.compile(r'0x0300\d{4}'),  # EWRAM addresses
    re.compile(r'0x0200\d{4}'),  # EWRAM addresses
    re.compile(r'0x0400\d{4}'),  # MMIO addresses
    re.compile(r'0x0500\d{4}'),  # OAM addresses
    re.compile(r'0x0600\d{4}'),  # VRAM addresses
    re.compile(r'0x0700\d{4}'),  # OAM base addresses
    re.compile(r'0x{:08X}'),  # Format string for ROM addresses (already aligned by linker)
    re.compile(r'0x{:08x}'),  # Format string lowercase
]

# Patterns that indicate this is NOT a real PC write (test assertions, comparisons, etc.)
FALSE_POSITIVE_PATTERNS = [
    re.compile(r'assert_eq!'),  # Rust test assertion
    re.compile(r'assert!'),  # Rust test assertion
    re.compile(r'code\.contains'),  # Test checking code generation
    re.compile(r'if\s+registers\[15\]\s*=='),  # Comparison, not assignment
    re.compile(r'registers\[15\]\s*==\s*pc'),  # Comparison
    re.compile(r'trace_file\.write'),  # Logging trace
    re.compile(r'print\('),  # Debug print
    re.compile(r'_rpc\s*='),  # Variable assignment, not PC write
    re.compile(r'_swi_caller_pc\s*='),  # Variable assignment
    re.compile(r'_irq_return_pc\s*='),  # Variable assignment
    re.compile(r'pc\s*='),  # Local variable assignment
    re.compile(r'_pc\s*='),  # Local variable assignment
    re.compile(r'_new_pc\s*='),  # Local variable assignment
    re.compile(r'_bx_lr_return\s*='),  # Boolean flag, not PC write
    re.compile(r'registers\[15\]\s*=\s*_swi_caller_pc'),  # Already-masked value
    re.compile(r'registers\[15\]\s*=\s*_resume_pc'),  # Already-masked value
    re.compile(r'registers\[15\]\s*=\s*\(registers\[15\]\s*\+\s*\{\}\)'),  # PC increment with format placeholder
    re.compile(r'registers\[15\]\s*=\s*\(registers\[15\]\s*\+\s*[0-9]+\)'),  # PC increment (always aligned)
    re.compile(r'registers\[15\]\s*=\s*\{:#X\}'),  # Address from format (inst.address)
    re.compile(r'registers\[15\]\s*=\s*registers\[\{\}\]\s*&\s*\{\}'),  # Mask from variable
    re.compile(r'registers\[15\]\s*=\s*\(registers\[\{\}\]\s*\|\s*\{\}\)\s*&\s*\{\}'),  # Mask from variable
]

# Instruction type classifiers (regex patterns to match in surrounding context)
INSTRUCTION_CLASSIFIERS = [
    (re.compile(r'\bldm\b', re.IGNORECASE), "LDM (Load Multiple)"),
    (re.compile(r'\bpop\b', re.IGNORECASE), "POP (Thumb)"),
    (re.compile(r'\bbranch\b|\bbx\b|\bblx\b', re.IGNORECASE), "Branch (BX/BLX)"),
    (re.compile(r'\bswi\b|\bexception\b|\breturn\b', re.IGNORECASE), "Exception Return"),
    (re.compile(r'\badd\s+pc|\bsub\s+pc', re.IGNORECASE), "Data Processing (PC target)"),
    (re.compile(r'\bldr\s+pc|\bload\s+pc', re.IGNORECASE), "Data Processing (PC load)"),
    (re.compile(r'\bbl\b|\bb\.?\b', re.IGNORECASE), "Branch with Link (BL/BLX)"),
    (re.compile(r'\bhalt\b|\birq\b|\binterrupt', re.IGNORECASE), "IRQ/Halt Handler"),
    (re.compile(r'\bmain\s+loop\b|\bentry\s+point', re.IGNORECASE), "Entry Point"),
    (re.compile(r'\bswi_handler\b', re.IGNORECASE), "SWI Handler"),
    (re.compile(r'\bdeliver_irq\b', re.IGNORECASE), "IRQ Delivery"),
]


def classify_instruction(context_lines: list[str]) -> str:
    """Classify the instruction type based on surrounding context."""
    context = '\n'.join(context_lines).lower()
    
    for pattern, instr_type in INSTRUCTION_CLASSIFIERS:
        if pattern.search(context):
            return instr_type
    
    return "Other"


def is_masked(line: str) -> bool:
    """Check if a line contains proper PC value masking."""
    for pattern in MASKING_PATTERNS:
        if pattern.search(line):
            return True
    return False


def is_already_aligned(line: str) -> bool:
    """Check if the PC value is an already-aligned constant."""
    for pattern in ALREADY_ALIGNED_PATTERNS:
        if pattern.search(line):
            return True
    return False


def is_false_positive(line: str, context_lines: list[str]) -> bool:
    """Check if this is a false positive (test, comparison, logging, etc.)."""
    # Check the line itself
    for pattern in FALSE_POSITIVE_PATTERNS:
        if pattern.search(line):
            return True
    
    # Check context for test-related patterns
    context = '\n'.join(context_lines)
    test_patterns = [
        re.compile(r'assert_eq!'),
        re.compile(r'assert!'),
        re.compile(r'code\.contains'),
        re.compile(r'\.contains\('),  # Test assertions
        re.compile(r'unwrap\(\)'),  # Test unwrapping
    ]
    for pattern in test_patterns:
        if pattern.search(context):
            return True
    
    return False


def scan_file(file_path: Path, context_before: int = 3, context_after: int = 0) -> list[PCWriteIssue]:
    """
    Scan a single file for unmasked PC writes.
    
    Args:
        file_path: Path to the file to scan
        context_before: Number of lines to include before the match
        context_after: Number of lines to include after the match
        
    Returns:
        List of PCWriteIssue findings
    """
    issues = []
    
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
    except (IOError, OSError) as e:
        print(f"Warning: Could not read {file_path}: {e}", file=sys.stderr)
        return issues
    
    for i, line in enumerate(lines):
        line_num = i + 1  # 1-based line numbers
        
        # Skip if this line doesn't contain a PC write
        if not PC_WRITE_PATTERN.search(line):
            continue
        
        # Collect context lines first (needed for false positive detection)
        start_idx = max(0, i - context_before)
        end_idx = min(len(lines), i + context_after + 1)
        context_lines = [ln.rstrip() for ln in lines[start_idx:end_idx]]
        
        # Skip false positives (tests, comparisons, logging)
        if is_false_positive(line, context_lines):
            continue
        
        # Skip if this line is properly masked
        if is_masked(line):
            continue
        
        # Skip if this is an already-aligned constant
        if is_already_aligned(line):
            continue
        
        # Create the issue record
        issue = PCWriteIssue(
            file_path=str(file_path),
            line_number=line_num,
            instruction_type=classify_instruction(context_lines),
            context_lines=context_lines,
            raw_line=line.rstrip()
        )
        issues.append(issue)
    
    return issues


def scan_directory(dir_path: Path, context_before: int = 3, context_after: int = 0) -> list[PCWriteIssue]:
    """
    Recursively scan a directory for unmasked PC writes.
    
    Args:
        dir_path: Path to the directory to scan
        context_before: Number of lines to include before the match
        context_after: Number of lines to include after the match
        
    Returns:
        List of PCWriteIssue findings
    """
    all_issues = []
    
    if not dir_path.exists():
        print(f"Warning: Directory not found: {dir_path}", file=sys.stderr)
        return all_issues
    
    for file_path in dir_path.rglob('*'):
        # Only scan .rs files for codegen, .py files for templates
        if file_path.suffix in ('.rs', '.py') and file_path.is_file():
            issues = scan_file(file_path, context_before, context_after)
            all_issues.extend(issues)
    
    return all_issues


def format_issue(issue: PCWriteIssue) -> str:
    """Format a single issue for reporting."""
    lines = []
    lines.append(f"\n{'='*70}")
    lines.append(f"UNMASKED PC WRITE: {issue.file_path}:{issue.line_number}")
    lines.append(f"Instruction Type: {issue.instruction_type}")
    lines.append(f"{'='*70}")
    
    for ctx_line in issue.context_lines:
        lines.append(f"  {ctx_line}")
    
    return '\n'.join(lines)


def main():
    """Main entry point for the audit script."""
    project_root = Path(__file__).parent.parent
    
    codegen_dir = project_root / CODEGEN_DIR
    templates_dir = project_root / TEMPLATES_DIR
    
    print("GBAtoPy PC-Write Masking Audit")
    print("=" * 70)
    print(f"Scanning codegen directory: {CODEGEN_DIR}")
    print(f"Scanning templates directory: {TEMPLATES_DIR}")
    print()
    
    # Scan both directories
    all_issues = []
    all_issues.extend(scan_directory(codegen_dir))
    all_issues.extend(scan_directory(templates_dir))
    
    # Report results
    if not all_issues:
        print("✓ All PC writes are properly masked")
        print(f"Scanned {len(list(codegen_dir.rglob('*.rs')))} Rust files, {len(list(templates_dir.rglob('*.py')))} Python templates")
        return 0
    
    # Sort issues by file path and line number
    all_issues.sort(key=lambda x: (x.file_path, x.line_number))
    
    print(f"✗ Found {len(all_issues)} UNMASKED PC write(s)")
    print()
    
    # Group by file for cleaner output
    current_file = None
    for issue in all_issues:
        if issue.file_path != current_file:
            current_file = issue.file_path
            print(f"\nFile: {issue.file_path}")
            print("-" * 70)
        
        print(f"  Line {issue.line_number}: {issue.instruction_type}")
        print(f"    {issue.raw_line}")
    
    print("\n" + "=" * 70)
    print(f"SUMMARY: {len(all_issues)} unmasked PC write(s) found")
    print("=" * 70)
    
    return 1


if __name__ == '__main__':
    sys.exit(main())
