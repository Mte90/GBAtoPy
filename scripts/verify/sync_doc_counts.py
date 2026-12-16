#!/usr/bin/env python3
"""
sync_doc_counts.py - Verify and sync test ROM status counts in test-roms.md

This script validates test-roms.md against two sources:
1. Internal consistency: Summary Table counts match header/footer summary statements
2. External consistency: Table status matches the latest sweep report (test-reports/run_*.json)

Usage:
    python3 sync_doc_counts.py              # Check both internal and external consistency
    python3 sync_doc_counts.py --fix        # Fix internal mismatches automatically
    python3 sync_doc_counts.py --strict     # Exit non-zero on any discrepancy (including external)
"""

import re
import sys
import json
import glob
from pathlib import Path


def get_latest_sweep_report(min_roms: int = 90, path: str = '.'):
    """
    Find the latest FULL sweep report.
    
    A full sweep is defined as having len(roms) >= min_roms (default 90).
    Returns the path to the newest qualifying report, or None if none found.
    If no full sweep exists, returns None (caller must handle this case).
    
    Args:
        min_roms: Minimum number of ROMs to qualify as a full sweep
        path: Directory to search for run_*.json files
    """
    reports = glob.glob(f'{path}/test-reports/run_*.json')
    if not reports:
        return None
    
    # Parse each candidate to filter for full sweeps
    full_sweeps = []
    for filepath in reports:
        try:
            with open(filepath, 'r') as f:
                data = json.load(f)
            rom_count = len(data.get('roms', []))
            if rom_count >= min_roms:
                full_sweeps.append((filepath, rom_count))
        except (json.JSONDecodeError, IOError):
            # Skip corrupted/inaccessible reports
            continue
    
    if not full_sweeps:
        # Diagnostic: show what was found instead
        if len(full_sweeps) == 0:
            found_desc = [f"{p} ({c} roms)" for p, c in sorted(full_sweeps, key=lambda x: x[1], reverse=True)]
        else:
            found_desc = "none parsed successfully"
        # Caller will handle the "no full sweep" case
        return None
    
    # Sort by filename (timestamp) - newest first
    full_sweeps.sort(key=lambda x: x[0], reverse=True)
    return full_sweeps[0][0]


def parse_sweep_report(filepath: str) -> dict:
    """Parse sweep report and extract ROM status."""
    with open(filepath, 'r') as f:
        data = json.load(f)
    
    rom_status = {}
    for rom in data.get('roms', []):
        name = rom['name']
        status = rom.get('level3_status', 'unknown')
        rom_status[name] = {
            'status': status,
            'level3_detail': rom.get('level3_detail', None),
        }
    
    return {
        'rom_status': rom_status,
        'summary': data.get('summary', {}),
        'total_roms': data.get('total_roms', len(rom_status)),
    }


def parse_test_roms_md(filepath: str) -> dict:
    """
    Parse test-roms.md and extract:
    - Per-ROM status from Summary Table section
    - Summary count statements with their line numbers
    """
    with open(filepath, 'r') as f:
        lines = f.readlines()

    # Track ROM status from Summary Table
    rom_status = {}  # name -> status (pass/fail/inconclusive/timeout/skip)
    
    # Count per-ROM status rows
    status_counts = {
        'PASS': 0,
        'MARGINAL': 0,
        'FAIL': 0,
        'INCONCLUSIVE': 0,
        'TIMEOUT': 0,
        'SKIP': 0,
    }

    # Only count from the Summary Table section (lines 245-263)
    in_summary_table = False
    summary_table_end = False

    # Pattern for summary counts in header/footer: "88 PASS, 1 FAIL, 1 INCONCLUSIVE"
    summary_pattern = re.compile(
        r'(\d+)\s*(✅\s*)?PASS|(\d+)\s*(◐\s*)?MARGINAL|(\d+)\s*(❌\s*)?FAIL|(\d+)\s*(⏭️\s*)?INCONCLUSIVE|(\d+)\s*(⏰\s*)?TIMEOUT|(\d+)\s*(⏰\s*)?SKIP',
        re.IGNORECASE
    )

    summary_statements = []  # List of (line_num, full_match, count, status_type)

    # First pass: extract ROM status from Summary Table
    duplicates = []  # Track duplicate ROMs
    for line_num, line in enumerate(lines, 1):
        # Detect Summary Table section
        if '## Summary Table' in line:
            in_summary_table = True
            continue
        
        # Exit when we hit Golden Screenshot Status section
        if in_summary_table and '### Golden Screenshot Status' in line:
            summary_table_end = True
            in_summary_table = False
            continue
        
        if not in_summary_table or summary_table_end:
            continue
        
        # Skip header/separator rows
        if line.startswith('|---') or line.startswith('| || Category'):
            continue
        
        # Extract ROM names with status symbols
        # Pattern: "rom.gba ✅" or "rom.gba ❌" or "rom.gba ⏭️" or "rom.gba ◐" (MARGINAL, F457 band)
        for match in re.finditer(r'([a-zA-Z0-9_.-]+\.gba)\s*(✅|❌|⏭|⏭️|⏰|◐)', line):
            rom_name = match.group(1)
            symbol = match.group(2)
            
            # Track ROM status (if duplicate, record it but don't count again)
            if rom_name in rom_status:
                duplicates.append((rom_name, line_num))
                continue  # Skip duplicate - don't count again
            
            rom_status[rom_name] = symbol
            
            if symbol == '✅':
                status = 'pass'
                status_counts['PASS'] += 1
            elif symbol == '◐':  # MARGINAL: above the 5% pass bar, not certified (F457)
                status = 'marginal'
                status_counts['MARGINAL'] += 1
            elif symbol == '❌':
                status = 'fail'
                status_counts['FAIL'] += 1
            elif symbol in ('⏭', '⏭️'):  # INCONCLUSIVE with or without variation selector
                status = 'inconclusive'
                status_counts['INCONCLUSIVE'] += 1
            elif symbol == '⏰':
                status = 'timeout'
                status_counts['TIMEOUT'] += 1
            else:
                status = 'skip'
                status_counts['SKIP'] += 1

    # Second pass: find summary count statements in header/footer
    for line_num, line in enumerate(lines, 1):
        # Skip the Summary Table section rows (they have 'gba' in them)
        if 'gba' in line.lower() and line.strip().startswith('|'):
            continue
        
        # Only process lines that look like current summary statements
        # These contain keywords like "Current status", "Last full L3 sweep", "Total ROMs"
        if not any(kw in line for kw in ['Current status', 'Last full L3 sweep', 'Total ROMs']):
            continue
        
        matches = summary_pattern.findall(line)
        for m in matches:
            # Each match is a tuple: (pass_count, pass_emoji, fail_count, fail_emoji, ...)
            if m[0]:  # PASS count
                summary_statements.append((line_num, line.strip(), int(m[0]), 'PASS'))
            elif m[2]:  # MARGINAL count (F457 band)
                summary_statements.append((line_num, line.strip(), int(m[2]), 'MARGINAL'))
            elif m[4]:  # FAIL count
                summary_statements.append((line_num, line.strip(), int(m[4]), 'FAIL'))
            elif m[6]:  # INCONCLUSIVE count
                summary_statements.append((line_num, line.strip(), int(m[6]), 'INCONCLUSIVE'))
            elif m[8]:  # TIMEOUT count
                summary_statements.append((line_num, line.strip(), int(m[8]), 'TIMEOUT'))
            elif m[10]:  # SKIP count
                summary_statements.append((line_num, line.strip(), int(m[10]), 'SKIP'))

    return {
        'actual_counts': status_counts,
        'summary_statements': summary_statements,
        'rom_status': rom_status,
        'duplicates': duplicates,
        'lines': lines,
    }


def verify_internal_consistency(data: dict) -> list:
    """
    Compare actual counts against summary statements (internal consistency).
    Returns list of mismatches: (line_num, statement, expected, actual, status_type)
    """
    mismatches = []
    actual = data['actual_counts']

    for line_num, statement, count, status_type in data['summary_statements']:
        if count != actual[status_type]:
            mismatches.append((line_num, statement, count, actual[status_type], status_type))

    return mismatches


def verify_external_consistency(table_data: dict, sweep_data: dict) -> dict:
    """
    Compare table ROM status against sweep report (external consistency).
    Returns dict with:
    - missing_from_table: ROMs in sweep but not in table
    - extra_in_table: ROMs in table but not in sweep
    - status_mismatches: ROMs with different status
    """
    table_roms = set(table_data['rom_status'].keys())
    sweep_roms = set(sweep_data['rom_status'].keys())
    
    missing_from_table = sweep_roms - table_roms
    extra_in_table = table_roms - sweep_roms
    
    status_mismatches = []
    for rom_name in table_roms & sweep_roms:
        table_symbol = table_data['rom_status'][rom_name]
        sweep_status = sweep_data['rom_status'][rom_name]['status']
        
        # Normalize table symbol to status
        if table_symbol == '✅':
            table_status = 'pass'
        elif table_symbol == '◐':
            table_status = 'marginal'
        elif table_symbol == '❌':
            table_status = 'fail'
        elif table_symbol in ('⏭', '⏭️', '⏰'):
            table_status = 'inconclusive'
        else:
            table_status = 'unknown'
        
        if table_status != sweep_status:
            status_mismatches.append({
                'name': rom_name,
                'table_status': table_status,
                'sweep_status': sweep_status,
            })
    
    return {
        'missing_from_table': missing_from_table,
        'extra_in_table': extra_in_table,
        'status_mismatches': status_mismatches,
    }


def fix_counts(filepath: str, data: dict) -> int:
    """
    Update summary count statements to match actual counts.
    Returns number of fixes applied.
    """
    actual = data['actual_counts']
    lines = data['lines'].copy()
    fixes_applied = 0

    # Pattern to replace count numbers for each status type
    patterns = {
        'PASS': re.compile(r'(\d+)\s*(✅\s*)?PASS', re.IGNORECASE),
        'MARGINAL': re.compile(r'(\d+)\s*(◐\s*)?MARGINAL', re.IGNORECASE),
        'FAIL': re.compile(r'(\d+)\s*(❌\s*)?FAIL', re.IGNORECASE),
        'INCONCLUSIVE': re.compile(r'(\d+)\s*(⏭️\s*)?INCONCLUSIVE', re.IGNORECASE),
        'TIMEOUT': re.compile(r'(\d+)\s*(⏰\s*)?TIMEOUT', re.IGNORECASE),
        'SKIP': re.compile(r'(\d+)\s*(⏰\s*)?SKIP', re.IGNORECASE),
    }

    # Find all summary statement locations and fix them
    for line_num, statement, old_count, status_type in data['summary_statements']:
        actual_count = actual[status_type]
        if old_count != actual_count:
            # Fix this line
            line_idx = line_num - 1
            pattern = patterns[status_type]
            # Preserve the emoji if present
            new_line = pattern.sub(f'{actual_count} \\2{status_type}'.strip(), lines[line_idx])
            lines[line_idx] = new_line
            fixes_applied += 1
            print(f"  Line {line_num}: {status_type} {old_count} → {actual_count}")

    # Write back
    with open(filepath, 'w') as f:
        f.writelines(lines)

    return fixes_applied


def check_heading_consistency(lines):
    """F500: detailed-section headings '### <rom> <symbol> <word>' must not
    contradict themselves. Prose synonyms (VERIFIED/FIXED after a checkmark)
    are allowed; a word that names a DIFFERENT status than the symbol is drift.
    """
    word_class = {
        'PASS': 'pass', 'PASSING': 'pass', 'VERIFIED': 'pass', 'FIXED': 'pass',
        'MARGINAL': 'marginal',
        'FAIL': 'fail', 'FAILED': 'fail',
        'INCONCLUSIVE': 'inconclusive',
        'TIMEOUT': 'timeout', 'SKIP': 'timeout',
    }
    sym_class = {'✅': 'pass', '◐': 'marginal', '❌': 'fail', '⏭️': 'inconclusive', '⏭': 'inconclusive', '⏰': 'timeout'}
    mismatches = []
    for line_num, line in enumerate(lines, 1):
        m = re.match(r'^### ([A-Za-z0-9_.-]+\.gba)\s*(✅|◐|❌|⏭️|⏭|⏰)\s*(\S+)', line.strip())
        if not m:
            continue
        rom, sym, word = m.groups()
        w = word_class.get(word.upper().strip('():,'), None)
        if w is None:
            continue  # free prose (e.g. 'PASS (F420-GapC(b))' heads word=PASS handled above; unknown words don't contradict)
        if w != sym_class[sym]:
            mismatches.append((line_num, rom, sym, word, sym_class[sym]))
    return mismatches


def check_golden_table_consistency(lines):
    """F509(a): Golden-Screenshot Status rows — the leading symbol must not
    contradict the '[sweep ... <status>]' bracket on the same line. Found live:
    pcmxx and sprite-hmosaic carried checkmark symbols with [marginal] brackets.
    """
    sym_class = {'✅': 'pass', '◐': 'marginal', '❌': 'fail', '⏭️': 'inconclusive', '⏰': 'timeout'}
    mismatches = []
    for line_num, line in enumerate(lines, 1):
        m = re.match(r'^\| ([A-Za-z0-9_.-]+\.gba) \| \d+ \| \d+ \|\s*(✅|◐|❌|⏭️|⏰)', line)
        if not m:
            continue
        b = re.search(r'\[sweep [^\]]*? (pass|marginal|fail|inconclusive|timeout)\]', line)
        if b and b.group(1) != sym_class[m.group(2)]:
            mismatches.append((line_num, m.group(1), m.group(2), b.group(1)))
    return mismatches


def check_category_compact_consistency(lines):
    """F500: category-compact rows '| <Category> | N | ... rom.gba SYM (note) ... | trailer |'
    must have a trailer count matching the symbols actually present in the cell.
    """
    mismatches = []
    for line_num, line in enumerate(lines, 1):
        if not line.startswith('|') or 'Category' in line or line.startswith('|---'):
            continue
        cells = line.split('|')
        if len(cells) < 6:
            continue
        # Row shape: | Category | count | rom list | trailer |
        desc = cells[3]
        trailer = cells[4].strip()
        if 'gba' not in desc or not re.search(r'\d+[✅◐❌⏭️⏰]', trailer):
            continue
        def _norm(s):
            return s.rstrip('\ufe0f')
        counts = {'✅': 0, '◐': 0, '❌': 0, '⏭': 0, '⏰': 0}
        for sym in re.findall(r'(✅|◐|❌|⏭|⏰)', desc):
            counts[_norm(sym)] += 1
        trailer_syms = {_norm(sym): int(n) for n, sym in re.findall(r'(\d+)([✅◐❌⏭|⏰])', trailer)}
        actual = {s: c for s, c in counts.items() if c}
        if trailer_syms != actual:
            mismatches.append((line_num, cells[1].strip()[:20], trailer, actual))
    return mismatches


def main():
    filepath = Path(__file__).parent.parent.parent / 'docs' / 'reference' / 'test-roms.md'
    fix_mode = '--fix' in sys.argv
    strict_mode = '--strict' in sys.argv

    print(f"Parsing {filepath}...")
    table_data = parse_test_roms_md(str(filepath))

    print(f"\n=== Internal Consistency Check ===")
    print(f"Actual per-ROM row counts (from Summary Table, unique ROMs):")
    for status, count in table_data['actual_counts'].items():
        emoji = {'PASS': '✅', 'MARGINAL': '◐', 'FAIL': '❌', 'INCONCLUSIVE': '⏭️', 'TIMEOUT': '⏰', 'SKIP': '⏰'}[status]
        print(f"  {emoji} {status}: {count}")
    
    # Report duplicates
    if table_data.get('duplicates'):
        print(f"\n⚠️  Duplicate ROMs in Summary Table (counted once):")
        for rom_name, line_num in table_data['duplicates']:
            print(f"     - {rom_name} (line {line_num})")

    internal_mismatches = verify_internal_consistency(table_data)

    if not internal_mismatches:
        print(f"\n✅ Internal consistency: All summary counts match actual per-ROM row counts.")
    else:
        print(f"\n❌ Internal inconsistency: Found {len(internal_mismatches)} mismatched summary count(s):")
        for line_num, statement, expected, actual, status_type in internal_mismatches:
            print(f"  Line {line_num}: {status_type} count")
            print(f"    Statement: {statement[:80]}...")
            print(f"    Expected: {expected}, Actual from rows: {actual}")

    # F500: detailed-heading and category-compact surface checks
    print(f"\n=== Heading & Category-Compact Consistency (F500) ===")
    heading_issues = check_heading_consistency(table_data['lines'])
    cat_issues = check_category_compact_consistency(table_data['lines'])
    # F509(a): golden-table symbol-vs-bracket consistency
    gold_issues = check_golden_table_consistency(table_data['lines'])
    if gold_issues:
        print(f"❌ {len(gold_issues)} golden-table symbol/bracket contradiction(s):")
        for line_num, rom, sym, bracket in gold_issues:
            print(f"  Line {line_num}: {rom} leading {sym} carries [{bracket}]")
    else:
        print(f"✅ Golden table: symbols agree with their sweep brackets.")
    if heading_issues:
        print(f"❌ {len(heading_issues)} contradictory heading(s):")
        for line_num, rom, sym, word, expected in heading_issues:
            print(f"  Line {line_num}: {rom} {sym} {word} (symbol says {expected})")
    else:
        print(f"✅ Headings: no symbol/word contradictions.")
    if cat_issues:
        print(f"❌ {len(cat_issues)} category-compact trailer mismatch(es):")
        for line_num, cat, trailer, actual in cat_issues:
            print(f"  Line {line_num}: {cat} trailer '{trailer}' vs actual {actual}")
    else:
        print(f"✅ Category compacts: trailers match listed symbols.")

    # External consistency check against sweep report
    print(f"\n=== External Consistency Check (vs Sweep Report) ===")
    sweep_file = get_latest_sweep_report()
    if not sweep_file:
        # Get candidates for diagnostic
        candidates = []
        for filepath in glob.glob('test-reports/run_*.json'):
            try:
                with open(filepath, 'r') as f:
                    data = json.load(f)
                candidates.append((filepath, len(data.get('roms', []))))
            except:
                continue
        candidates = sorted(candidates, key=lambda x: x[1], reverse=True)
        print(f"⚠️  No full sweep report found (threshold: >= 90 ROMs).")
        if candidates:
            print(f"   Found: {candidates[:5]}{'...' if len(candidates) > 5 else ''}")
        print(f"   Skipping external check.")
        external_results = None
    else:
        print(f"Comparing against: {sweep_file}")
        sweep_data = parse_sweep_report(sweep_file)
        
        print(f"Sweep report summary:")
        print(f"  Total ROMs: {sweep_data['total_roms']}")
        print(f"  PASS: {sweep_data['summary'].get('level3_pass', 'N/A')}")
        print(f"  FAIL: {sweep_data['summary'].get('level3_fail', 'N/A')}")
        print(f"  INCONCLUSIVE: {sweep_data['summary'].get('level3_inconclusive', 'N/A')}")
        
        external_results = verify_external_consistency(table_data, sweep_data)
        
        issues = []
        
        # Check for missing ROMs
        if external_results['missing_from_table']:
            issues.append(f"❌ {len(external_results['missing_from_table'])} ROM(s) in sweep but MISSING from table:")
            for rom in sorted(external_results['missing_from_table']):
                status = sweep_data['rom_status'][rom]['status'].upper()
                print(f"     - {rom} ({status})")
        
        # Check for extra ROMs
        if external_results['extra_in_table']:
            issues.append(f"⚠️  {len(external_results['extra_in_table'])} ROM(s) in table but NOT in sweep:")
            for rom in sorted(external_results['extra_in_table']):
                print(f"     - {rom}")
        
        # Check for status mismatches
        if external_results['status_mismatches']:
            issues.append(f"❌ {len(external_results['status_mismatches'])} ROM(s) with STATUS MISMATCH:")
            for m in external_results['status_mismatches']:
                print(f"     - {m['name']}: table={m['table_status'].upper()}, sweep={m['sweep_status'].upper()}")
        
        if issues:
            print("\n".join(issues))
            print()
        else:
            print("✅ External consistency: Table matches sweep report.")
            print()

    # Determine exit code
    exit_code = 0
    
    if internal_mismatches:
        exit_code = 1
        if fix_mode:
            print(f"\nFixing {len(internal_mismatches)} internal mismatch(es)...")
            fixes = fix_counts(str(filepath), table_data)
            print(f"Applied {fixes} fix(es). Re-run without --fix to verify.")
            exit_code = 0  # Fixed successfully

    if heading_issues or cat_issues or gold_issues:
        # F500/F509: contradictory surfaces fail the checker (no auto-fix: the word
        # must be re-derived from the sweep, not rewritten blindly).
        exit_code = 1
        print(f"\n❌ Surface contradictions present (headings: {len(heading_issues)}, category compacts: {len(cat_issues)}, golden table: {len(gold_issues)}).")
    
    if strict_mode and external_results:
        # In strict mode, external issues also cause failure
        if external_results['missing_from_table'] or external_results['status_mismatches']:
            exit_code = 1
            print(f"\n❌ Strict mode: External consistency check failed.")

    if exit_code == 0:
        print(f"\n✅ All checks passed.")
    
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
