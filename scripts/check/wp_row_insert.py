#!/usr/bin/env python3
"""Insert WORKPLAN.md rows without the trailing-newline glue defect.

Memory #12176 / retro 8.15-8.18: hand-splicing a row with s[:i] + row + s[j+1:]
glues the new row to the next line whenever `row` lacks a trailing newline
(six occurrences: F530, F601/F604, F605, F609, F619). This helper does the
insert correctly and audits the result before writing.

Usage:
  wp_row_insert.py --row '| F620 | QUEUED ... |' [--before F530] [--after F619]
  Default anchor: insert before the first row whose ID matches --before,
  or at the end of the main backlog table if neither is given.

Exit 0 = inserted and audit clean; nonzero = nothing written.
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WP = ROOT / "WORKPLAN.md"


def audit(text: str) -> tuple[bool, str]:
    problems = []
    counts = {}
    for n, line in enumerate(text.split("\n"), 1):
        m = re.match(r"^(\| [FP][0-9]+ )\|", line)
        if not m:
            continue
        cols = line.count("|") + 1
        counts[cols] = counts.get(cols, 0) + 1
        if cols not in (5, 6, 7):
            problems.append(f"line {n}: {cols} cols")
    detail = " ".join(f"{k}×{v}" for k, v in sorted(counts.items()))
    return (not problems), (f"rows by cols: {detail}" + ("; " + "; ".join(problems) if problems else ""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--row", required=True, help="full row text, pipes and all")
    ap.add_argument("--before", help="row ID (e.g. F530) to insert before")
    ap.add_argument("--after", help="row ID (e.g. F619) to insert after")
    args = ap.parse_args()

    row = args.row.rstrip()
    if not row.startswith("| ") or not row.endswith(" |"):
        print("refused: row must start with '| ' and end with ' |'", file=sys.stderr)
        return 1

    s = WP.read_text()
    before_count = len(re.findall(r"^(\| [FP][0-9]+ )\|", s, re.M))
    anchor_pat = re.compile(r"^\| " + re.escape(args.before or args.after or "") + r" \|")

    if args.before:
        pos = s.find("| " + args.before + " ")
        if pos < 0:
            print(f"refused: anchor {args.before} not found", file=sys.stderr)
            return 1
        new = s[:pos] + row + "\n" + s[pos:]
    elif args.after:
        m = anchor_pat.search(s, re.M)
        if not m:
            print(f"refused: anchor {args.after} not found", file=sys.stderr)
            return 1
        end = s.find("\n", m.start()) + 1
        new = s[:end] + row + "\n" + s[end:]
    else:
        m = list(anchor_pat.finditer(s))
        pos = m[0].start() if m else s.rfind("\n| F")
        new = s[:pos] + row + "\n" + s[pos:]

    ok, detail = audit(new)
    after_count = len(re.findall(r"^(\| [FP][0-9]+ )\|", new, re.M))
    if after_count != before_count + 1:
        print(f"refused: row count {before_count} -> {after_count}, expected +1", file=sys.stderr)
        return 1
    if not ok:
        print(f"refused: audit failed: {detail}", file=sys.stderr)
        return 1
    WP.write_text(new)
    # Write-verify (2026-11-29: the helper once printed success without persisting
    # during a double-insert sequence — never trust the write, re-read and prove it)
    persisted = WP.read_text()
    if persisted != new:
        print("refused: write-verify FAILED — file on disk differs from the composed row; nothing trusted", file=sys.stderr)
        return 1
    print(detail)
    return 0


if __name__ == "__main__":
    sys.exit(main())
