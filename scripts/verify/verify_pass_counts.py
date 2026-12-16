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
import argparse
from pathlib import Path
from datetime import datetime


# F661: the legitimate SKIP classes (single source of truth from config_files_exist.sh allowlist)
# These 31 agb-pending ROMs are documented in missing_rom_allowlist.txt
_SKIP_ALLOWLIST_FILE = Path(__file__).parent.parent / "check" / "missing_rom_allowlist.txt"

def load_skip_allowlist() -> set[str]:
    """Load the allowlist of legitimate SKIP-class ROMs from config_files_exist.sh's source."""
    if not _SKIP_ALLOWLIST_FILE.exists():
        return set()
    with open(_SKIP_ALLOWLIST_FILE, "r") as f:
        return {line.strip() for line in f if line.strip()}



def find_latest_summary(test_reports_dir: Path) -> Path | None:
    """Find the latest summary JSON file in test-reports/."""
    if not test_reports_dir.exists():
        return None

    # F625: the doc-cited sweep is the authoritative ground truth. Newest-on-disk
    # is WRONG whenever single-ROM canary artifacts or reverted-tree sweeps
    # exist (gates_selftest fixture 19 caught this). Prefer the citation.
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "check"))
        from current_sweep import current_sweep_json
        cited = current_sweep_json()
        if cited is not None:
            return cited
    except Exception:
        pass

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
    """Parse a sweep report JSON and count PASS/FAIL/TIMEOUT/ERROR statuses.
    
    Returns counts and a list of skipped ROM names for F661 SKIP validation.
    """
    with open(json_path, "r") as f:
        data = json.load(f)

    counts = {"pass": 0, "fail": 0, "timeout": 0, "error": 0, "skipped": 0, "inconclusive": 0}
    skipped_roms = []  # F661: track which ROMs were skipped

    # Try different JSON formats

    # Format 1: results array with status field
    if "results" in data and isinstance(data["results"], list):
        for entry in data["results"]:
            status = entry.get("status", "").lower()
            rom_name = entry.get("name", "")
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
            elif status in ("skipped", "skip", None):
                counts["skipped"] += 1
                if rom_name:
                    skipped_roms.append(rom_name)

    # Format 2: roms array with level3_status field (current format)
    elif "roms" in data and isinstance(data["roms"], list):
        for rom in data["roms"]:
            rom_name = rom.get("name", "")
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
                if rom_name:
                    skipped_roms.append(rom_name)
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

    return counts, skipped_roms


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
    # Parse arguments for test fixture support
    parser = argparse.ArgumentParser(description="Verify pass counts against documented counts")
    parser.add_argument("--file", type=Path, help="Override JSON file path (for testing)")
    parser.add_argument("--doc", type=Path, help="Override doc path (for testing)")
    parser.add_argument("--strict", action="store_true", help="Strict mode (exit 1 on any mismatch)")
    args = parser.parse_args()

    project_root = Path(__file__).parent.parent.parent
    test_reports_dir = project_root / "test-reports"
    test_roms_md = project_root / "docs" / "reference" / "test-roms.md"

    # Use override paths if provided (for testing)
    if args.file:
        latest_json = args.file
    else:
        latest_json = find_latest_summary(test_reports_dir)
    
    if not latest_json:
        print("No sweep report found in test-reports/")
        sys.exit(2)

    # Use override doc path if provided (for testing)
    if args.doc:
        test_roms_md = args.doc

    # Parse actual counts from JSON (F661: also get skipped ROM names)
    actual_counts, skipped_roms = count_statuses_from_json(latest_json)

    # Parse documented counts from test-roms.md
    if not test_roms_md.exists():
        print(f"Error: {test_roms_md} not found")
        sys.exit(2)

    documented_counts = parse_documented_counts(test_roms_md)

    # Load the SKIP allowlist (F661: single source of truth)
    skip_allowlist = load_skip_allowlist()

    # F661: Validate each SKIP against allowlist + documented residuals
    # Read the test-roms.md header to find documented residuals (TIMEOUT rows with ⏰)
    with open(test_roms_md, "r") as f:
        md_content = f.read()
    
    # Extract documented residual SKIPs from the doc header (pattern: "ROM_NAME ⏰" or "ROM_NAME TIMEOUT")
    documented_residuals = set()
    # Look for patterns like "LinkCable_basic L2" or "⏰ LinkCable_basic"
    residual_pattern = r"(LinkCable_basic)\s+(?:L\d+|execution timeout|TIMEOUT|⏰)"
    for match in re.finditer(residual_pattern, md_content, re.IGNORECASE):
        documented_residuals.add(match.group(1) + ".gba")
    
    # Also check for explicit TIMEOUT rows in the doc
    timeout_pattern = r"TIMEOUT.*?(?:LinkCable_basic|\w+\.gba)"
    for match in re.finditer(timeout_pattern, md_content, re.IGNORECASE):
        text = match.group(0)
        # Extract ROM name from the match
        rom_match = re.search(r"(\w+\.gba)", text)
        if rom_match:
            documented_residuals.add(rom_match.group(1))
    
    # F661: Check each skipped ROM
    phantom_skips = []  # ROMs that are skipped but not in allowlist or documented residuals
    for rom_name in skipped_roms:
        # Check if it's in the allowlist (legitimate F508 agb-pending ROM)
        # The allowlist may have entries with or without .gba extension
        rom_base = rom_name.replace(".gba", "")
        if rom_name in skip_allowlist or rom_base in skip_allowlist:
            continue
        # Check if it's a documented residual (like LinkCable_basic L2 timeout)
        if rom_name in documented_residuals or rom_base in documented_residuals:
            continue
        # Also check documented residuals with extension
        if rom_base + ".gba" in documented_residuals:
            continue
        phantom_skips.append(rom_name)
        # This is a PHANTOM SKIP — not allowed
        phantom_skips.append(rom_name)

    # Build report
    print(f"Latest sweep report: {latest_json.name}")
    print(f"Timestamp: {datetime.fromtimestamp(latest_json.stat().st_mtime).isoformat()}")
    print()
    print("Actual counts (from JSON):")
    print(f"  PASS:     {actual_counts['pass']}")
    print(f"  FAIL:     {actual_counts['fail']}")
    print(f"  TIMEOUT:  {actual_counts['timeout']}")
    print(f"  ERROR:    {actual_counts['error']}")
    print(f"  SKIPPED:  {actual_counts['skipped']}")
    print(f"  INCONCLUSIVE: {actual_counts['inconclusive']}")
    print()
    print("Documented counts (from test-roms.md):")
    print(f"  PASS:     {documented_counts['pass']}")
    print(f"  FAIL:     {documented_counts['fail']}")
    print(f"  INCONCLUSIVE: {documented_counts['inconclusive']}")
    print(f"  SKIP:     {documented_counts['skip']}")
    print()
    
    # F661: Report SKIP validation
    print("SKIP validation (F661):")
    print(f"  Allowlist size: {len(skip_allowlist)} ROMs")
    print(f"  Documented residuals: {documented_residuals}")
    print(f"  Skipped ROMs found: {skipped_roms}")
    if phantom_skips:
        print(f"  ⚠️  PHANTOM SKIPs DETECTED: {phantom_skips}")
        print()
        print(f"FAIL: {len(phantom_skips)} SKIP(s) not in allowlist or documented residuals")
        for ps in phantom_skips:
            print(f"  - {ps}")
        sys.exit(1)
    else:
        print(f"  ✓ All SKIPs are legitimate (allowlist or documented residual)")
    print()

    # Compare PASS counts (most important metric)
    actual_pass = actual_counts["pass"]
    documented_pass = documented_counts["pass"]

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
        print(f"FAIL: documented {documented_pass} PASS, actual {actual_pass} PASS — re-verify test-roms.md")
        sys.exit(1)
    else:
        print(f"OK: documented {documented_pass} PASS, actual {actual_pass} PASS")
        sys.exit(0)


if __name__ == "__main__":
    main()
