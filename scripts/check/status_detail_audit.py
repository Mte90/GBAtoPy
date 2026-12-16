#!/usr/bin/env python3
"""
Status-detail integrity audit for GBAtoPy test reports.

Scans all run_*.json reports to find rows where level3_detail's 'Status:' line
contradicts level3_status (the F649 bug class: detail says FAIL but status='pass').

Exits 1 if ANY mismatches found, 0 otherwise.
"""

import json
import sys
from pathlib import Path


def extract_status_from_detail(detail: str) -> str | None:
    """Extract 'Status: XXX' line from level3_detail text."""
    if not detail:
        return None
    for line in detail.split('\n'):
        if line.strip().startswith('Status:'):
            # Parse 'Status:      FAIL' or 'Status: FAIL' etc.
            parts = line.split(':')
            if len(parts) >= 2:
                status = parts[1].strip().upper()
                return status
    return None


def audit_report(report_path: Path) -> list[dict]:
    """Audit a single run_*.json report for status/detail mismatches."""
    mismatches = []
    
    try:
        with open(report_path, 'r') as f:
            data = json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        print(f"ERROR: Cannot read {report_path}: {e}", file=sys.stderr)
        return mismatches
    
    for rom_result in data.get('roms', []):
        level3_status = rom_result.get('level3_status', '')
        level3_detail = rom_result.get('level3_detail', '')
        
        # Only check L3 rows that actually ran
        if level3_status in ('skipped', 'no_golden', ''):
            continue
        
        detail_status = extract_status_from_detail(level3_detail)
        
        if detail_status is None:
            # No Status line in detail - might be OK for some cases
            continue
        
        # Check for contradiction
        # level3_status can be: 'pass', 'fail', 'marginal', 'inconclusive'
        # detail_status can be: 'PASS', 'FAIL', 'MARGINAL', 'INCONCLUSIVE'
        
        if level3_status.upper() != detail_status:
            mismatches.append({
                'rom': rom_result.get('name', 'unknown'),
                'level3_status': level3_status,
                'detail_status': detail_status,
                'detail_preview': level3_detail[:200] if level3_detail else None,
                'report': str(report_path),
            })
    
    return mismatches


def main():
    import argparse
    
    parser = argparse.ArgumentParser(
        description='Audit test reports for status/detail contradictions (F649 bug class)'
    )
    parser.add_argument(
        '--report-dir',
        type=Path,
        default=Path('test-reports'),
        help='Directory containing run_*.json reports'
    )
    parser.add_argument(
        '--report',
        type=Path,
        help='Audit a single report file instead of all run_*.json'
    )
    
    args = parser.parse_args()
    
    # Collect reports to audit
    if args.report:
        reports = [args.report]
    else:
        report_dir = args.report_dir
        if not report_dir.exists():
            print(f"ERROR: Report directory not found: {report_dir}", file=sys.stderr)
            sys.exit(2)
        reports = sorted(report_dir.glob('run_*.json'))
    
    if not reports:
        print("No run_*.json reports found")
        sys.exit(0)
    
    print(f"Auditing {len(reports)} report(s)...")
    print()
    
    all_mismatches = []
    for report_path in reports:
        mismatches = audit_report(report_path)
        all_mismatches.extend(mismatches)
    
    if all_mismatches:
        print(f"FOUND {len(all_mismatches)} STATUS/DETAIL CONTRADICTION(S):")
        print("=" * 80)
        for m in all_mismatches:
            print(f"ROM:        {m['rom']}")
            print(f"Report:     {m['report']}")
            print(f"level3_status:    {m['level3_status']}")
            print(f"detail Status:    {m['detail_status']}")
            print(f"Detail preview:")
            for line in (m['detail_preview'] or '').split('\n')[:5]:
                print(f"  {line}")
            print("-" * 80)
        
        print()
        print(f"TOTAL MISMATCHES: {len(all_mismatches)}")
        sys.exit(1)
    else:
        print("OK: No status/detail contradictions found")
        sys.exit(0)


if __name__ == "__main__":
    main()
