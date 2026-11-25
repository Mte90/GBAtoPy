#!/usr/bin/env python3
"""
verify_pass_counts.py — Compare sweep report JSON against documented PASS counts.

Parses the latest sweep report in test-reports/ and compares PASS/FAIL/TIMEOUT counts
against the counts documented in docs/reference/test-roms.md header.

Usage: python3 scripts/verify/verify_pass_counts.py

Exit codes:
  0 — counts match
  1 — counts mismatch
  2 — no sweep report found
"""

import json
import os
import re
import sys
from pathlib import Path
from datetime import datetime


def find_latest_summary(test_reports_dir: Path) -> Path | None:
    """Find the latest summary JSON file in test-reports/."""
    if not test_reports_dir.exists():
        return None

    # Look for *_summary.json or latest_summary.json first
    summary_files = list(test_reports_dir.glob("*_summary.json")) + list(test_reports_dir.glob("latest_summary.json"))

    if summary_files:
        # Return the most recent by modification time
        return max(summary_files, key=lambda p: p.stat().st_mtime)

    # Fall back to any JSON file, sorted by modification time
    json_files = list(test_reports_dir.glob("*.json"))
    if json_files:
        return max(json_files, key=lambda p: p.stat().st_mtime)

    return None


def count_statuses_from_json(json_path: Path) -> dict[str, int]:
    """Parse a sweep report JSON and count PASS/FAIL/TIMEOUT/ERROR statuses."""
    with open(json_path, "r") as f:
        data = json.load(f)

    counts = {"pass": 0, "fail": 0, "timeout": 0, "error": 0, "skipped": 0, "inconclusive": 0}

    # Try different JSON formats

    # Format 1: results array with status field
    if "results" in data and isinstance(data["results"], list):
        for entry in data["results"]:
            status = entry.get("status", "").lower()
            if status in counts:
                counts[status] += 1
            elif "pass" in status:
                counts["pass"] += 1
            elif "fail" in status:
                counts["fail"] += 1
            elif "timeout" in status:
                counts["timeout"] += 1
            elif "error" in status:
                counts["error"] += 1

    # Format 2: roms array with level3_status field (current format)
    elif "roms" in data and isinstance(data["roms"], list):
        for rom in data["roms"]:
            # Check level3_status first (L3 verification)
            status = rom.get("level3_status", "").lower()
            if not status and rom.get("level2_status"):
                status = rom.get("level2_status", "").lower()
            if not status and rom.get("level1_status"):
                status = rom.get("level1_status", "").lower()

            if status in ("pass", True):
                counts["pass"] += 1
            elif status in ("fail", False):
                counts["fail"] += 1
            elif "timeout" in status:
                counts["timeout"] += 1
            elif "error" in status:
                counts["error"] += 1
            elif status in ("skipped", "skip", None):
                counts["skipped"] += 1
            elif "inconclusive" in status:
                counts["inconclusive"] += 1

    # Format 3: summary object with explicit counts
    elif "summary" in data and isinstance(data["summary"], dict):
        summary = data["summary"]
        # Look for level3_pass, level3_fail, etc.
        counts["pass"] = summary.get("level3_pass", summary.get("pass", 0))
        counts["fail"] = summary.get("level3_fail", summary.get("fail", 0))
        counts["inconclusive"] = summary.get("level3_inconclusive", summary.get("inconclusive", 0))
        # Check for timeout/error fields
        if "timeout" in summary:
            counts["timeout"] = summary["timeout"]
        if "error" in summary:
            counts["error"] = summary["error"]

    return counts


def parse_documented_counts(md_path: Path) -> dict[str, int]:
    """Parse docs/reference/test-roms.md for documented PASS/FAIL/INCONCLUSIVE counts."""
    with open(md_path, "r") as f:
        content = f.read()

    counts = {"pass": 0, "fail": 0, "inconclusive": 0, "skip": 0}

    # Look for pattern like "86 PASS, 4 FAIL, 1 INCONCLUSIVE" or "Total: X PASS"
    # Common patterns in the header:
    # - "L3 (Visual) verification on 91 ROMs: 86 PASS, 4 FAIL, 1 INCONCLUSIVE"
    # - "Current status (2026-11-04): X PASS, Y FAIL, Z INCONCLUSIVE"

    # Pattern 1: "X PASS, Y FAIL, Z INCONCLUSIVE"
    pattern = r"(\d+)\s+PASS.*?(\d+)\s+FAIL.*?(\d+)\s+INCONCLUSIVE"
    match = re.search(pattern, content, re.IGNORECASE)
    if match:
        counts["pass"] = int(match.group(1))
        counts["fail"] = int(match.group(2))
        counts["inconclusive"] = int(match.group(3))
        return counts

    # Pattern 2: "Total: X PASS" or "X PASS" on its own line
    pattern = r"Total.*?(\d+)\s+PASS"
    match = re.search(pattern, content, re.IGNORECASE)
    if match:
        counts["pass"] = int(match.group(1))

    # Look for FAIL count
    pattern = r"(\d+)\s+FAIL"
    matches = re.findall(pattern, content, re.IGNORECASE)
    if matches:
        # Take the most recent/first occurrence in the status line
        counts["fail"] = int(matches[0])

    # Look for INCONCLUSIVE count
    pattern = r"(\d+)\s+INCONCLUSIVE"
    matches = re.findall(pattern, content, re.IGNORECASE)
    if matches:
        counts["inconclusive"] = int(matches[0])

    # Look for SKIP count
    pattern = r"(\d+)\s+SKIP"
    matches = re.findall(pattern, content, re.IGNORECASE)
    if matches:
        counts["skip"] = int(matches[0])

    return counts


def main():
    project_root = Path(__file__).parent.parent.parent
    test_reports_dir = project_root / "test-reports"
    test_roms_md = project_root / "docs" / "reference" / "test-roms.md"

    # Find latest sweep report
    latest_json = find_latest_summary(test_reports_dir)
    if not latest_json:
        print("No sweep report found in test-reports/")
        sys.exit(2)

    # Parse actual counts from JSON
    actual_counts = count_statuses_from_json(latest_json)

    # Parse documented counts from test-roms.md
    if not test_roms_md.exists():
        print(f"Error: {test_roms_md} not found")
        sys.exit(2)

    documented_counts = parse_documented_counts(test_roms_md)

    # Compare PASS counts (most important metric)
    actual_pass = actual_counts["pass"]
    documented_pass = documented_counts["pass"]

    # Build report
    print(f"Latest sweep report: {latest_json.name}")
    print(f"Timestamp: {datetime.fromtimestamp(latest_json.stat().st_mtime).isoformat()}")
    print()
    print("Actual counts (from JSON):")
    print(f"  PASS:     {actual_pass}")
    print(f"  FAIL:     {actual_counts['fail']}")
    print(f"  TIMEOUT:  {actual_counts['timeout']}")
    print(f"  ERROR:    {actual_counts['error']}")
    print(f"  SKIPPED:  {actual_counts['skipped']}")
    print(f"  INCONCLUSIVE: {actual_counts['inconclusive']}")
    print()
    print("Documented counts (from test-roms.md):")
    print(f"  PASS:     {documented_pass}")
    print(f"  FAIL:     {documented_counts['fail']}")
    print(f"  INCONCLUSIVE: {documented_counts['inconclusive']}")
    print(f"  SKIP:     {documented_counts['skip']}")
    print()

    # Check for mismatches
    mismatches = []
    if actual_pass != documented_pass:
        mismatches.append(f"PASS: actual {actual_pass} vs documented {documented_pass}")
    if actual_counts["fail"] != documented_counts["fail"]:
        mismatches.append(f"FAIL: actual {actual_counts['fail']} vs documented {documented_counts['fail']}")
    if actual_counts["inconclusive"] != documented_counts["inconclusive"]:
        mismatches.append(f"INCONCLUSIVE: actual {actual_counts['inconclusive']} vs documented {documented_counts['inconclusive']}")

    if mismatches:
        print("MISMATCH DETECTED:")
        for m in mismatches:
            print(f"  - {m}")
        print()
        print(f"MISMATCH: documented {documented_pass} PASS, actual {actual_pass} PASS — re-verify test-roms.md")
        sys.exit(1)
    else:
        print(f"OK: documented {documented_pass} PASS, actual {actual_pass} PASS")
        sys.exit(0)


if __name__ == "__main__":
    main()
