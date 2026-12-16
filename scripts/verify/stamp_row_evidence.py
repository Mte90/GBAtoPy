#!/usr/bin/env python3
"""
Stamp each test-roms.md row with the sweep that verified it.

A PASS row with no evidence is INCONCLUSIVE, but the doc's per-ROM rows carried free-form
prose: 25 cited dates older than the current suite and 53 cited no date at all, so a reader
could not tell a verified row from a stale one. This writes one canonical marker into every
row whose ROM appears in the newest full sweep:

    [sweep <YYYYMMDD_HHMMSS> <status>]

Run it after every full sweep; `scripts/check/sweep_age.sh --strict` then fails when any
PASS/MARGINAL row cites a sweep other than the newest one.

Usage:
    python3 scripts/verify/stamp_row_evidence.py                 # stamp from newest full report
    python3 scripts/verify/stamp_row_evidence.py --report FILE   # explicit report
    python3 scripts/verify/stamp_row_evidence.py --check         # report stale rows, exit 1
"""

import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOC = os.path.join(ROOT, "docs", "reference", "test-roms.md")
REPORTS = os.path.join(ROOT, "test-reports")

MARKER_RE = re.compile(r"\s*\[sweep \d{8}_\d{6} \w+\]\s*$")


def newest_full_report(reports_dir: str | None = None) -> str:
    cands = [(os.path.getmtime(f), f) for f in glob.glob(os.path.join(reports_dir or REPORTS, "run_*.json"))]
    for _, f in sorted(cands, reverse=True):
        try:
            if json.load(open(f)).get("total_roms", 0) >= 90:
                return f
        except Exception:
            continue
    sys.exit(f"stamp_row_evidence: no sweep report at {reports_dir or REPORTS}/run_*.json")


def load_status(report: str) -> tuple[str, dict]:
    sweep_id = os.path.basename(report).removeprefix("run_").removesuffix(".json")
    data = json.load(open(report))
    return sweep_id, {r["name"]: r.get("level3_status", "?") for r in data["roms"]}


def row_rom(name_cell: str) -> str | None:
    m = re.search(r"([A-Za-z0-9_.\-]+\.gba)", name_cell)
    return m.group(1) if m else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report")
    ap.add_argument("--doc", default=DOC, help="path to test-roms.md")
    ap.add_argument("--reports", default=REPORTS, help="path to test-reports directory")
    ap.add_argument("--check", action="store_true", help="report stale rows and exit 1")
    args = ap.parse_args()

    report = args.report or newest_full_report(args.reports)
    doc_path = args.doc
    sweep_id, status = load_status(report)
    if not os.path.isfile(doc_path):
        sys.exit(f"stamp_row_evidence: missing {doc_path}")

    text = open(doc_path).read()
    out_lines = []
    stamped = stale = 0
    stale_examples = []

    for line in text.split("\n"):
        if not line.startswith("|") or ".gba" not in line:
            out_lines.append(line)
            continue
        cells = line.split("|")
        if len(cells) < 3:
            out_lines.append(line)
            continue
        rom = row_rom(cells[1])
        if rom is None or rom not in status:
            out_lines.append(line)
            continue

        want = f"[sweep {sweep_id} {status[rom]}]"
        last = len(cells) - 2  # cells[0] is '', cells[-1] is '' after the trailing |
        body = MARKER_RE.sub("", cells[last]).rstrip()

        if args.check:
            have = cells[last].strip()
            m = re.search(r"\[sweep (\d{8}_\d{6}) (\w+)\]", have)
            if status[rom] in ("pass", "marginal"):
                if not m or m.group(1) != sweep_id or m.group(2) != status[rom]:
                    stale += 1
                    if len(stale_examples) < 5:
                        stale_examples.append(f"  {rom}: has {m.group(0) if m else 'no marker'}")
            out_lines.append(line)
            continue

        cells[last] = f" {body} {want} "
        out_lines.append("|".join(cells))
        stamped += 1

    if args.check:
        if stale:
            print(f"stamp_row_evidence: {stale} PASS/MARGINAL row(s) not stamped with {sweep_id}:")
            print("\n".join(stale_examples))
            return 1
        print(f"stamp_row_evidence: all PASS/MARGINAL rows cite {sweep_id}")
        return 0

    open(doc_path, "w").write("\n".join(out_lines))
    print(f"stamp_row_evidence: stamped {stamped} rows with [sweep {sweep_id} ...]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
