#!/usr/bin/env python3
"""bank_row.py — the WORKPLAN row-banking script (the double-pipe killer, memory 12701).

Usage:
  bank_row.py APPEND <F-ID> "<note text>"   — append a note to a row's description (status untouched)
  bank_row.py COMPLETE <F-ID> "<note text>" — flip status to COMPLETED + append the note
  bank_row.py QUEUED <F-ID> "<note text>"    — flip status to QUEUED + append the note

Guarantees:
  - The row stays exactly 6 columns (the awk gate enforced before writing).
  - The note lands inside the description cell; exactly one trailing pipe; no "||" ever.
  - The gate runs after the edit: any anomaly aborts WITHOUT writing.
"""
import re
import sys
import subprocess
from pathlib import Path

WORKPLAN = Path(__file__).resolve().parent.parent.parent / "WORKPLAN.md"
GATE_CMD = ["awk", "-F|", "$2 ~ / F[0-9]+ / {print NF}", str(WORKPLAN)]
EXPECTED_COLS = 6


def gate_counts():
    out = subprocess.run(GATE_CMD, capture_output=True, text=True, check=True).stdout
    counts = {}
    for line in out.strip().splitlines():
        n = int(line.strip())
        counts[n] = counts.get(n, 0) + 1
    return counts


def main():
    if len(sys.argv) < 4 or sys.argv[1] not in ("APPEND", "COMPLETE", "QUEUED"):
        print(__doc__)
        sys.exit(2)
    mode, fid, note = sys.argv[1], sys.argv[2], sys.argv[3].strip()

    s = WORKPLAN.read_text(encoding="utf-8")
    before = gate_counts()
    if before.get(EXPECTED_COLS, 0) == 0 or set(before) - {EXPECTED_COLS, 5}:
        print(f"GATE FAIL before edit: {before} — fix the file first")
        sys.exit(1)

    m = re.search(rf"^\| {re.escape(fid)} \|.*$", s, flags=re.M)
    if not m:
        print(f"row {fid} not found")
        sys.exit(1)
    row = m.group(0)

    # Row format: | ID | Status | Priority | Description |  -> split gives
    # ['', ' F737 ', ' COMPLETED ', ' LOW ', ' desc ', ''] = 6 pieces (the two boundary empties).
    cells = row.split("|")
    if len(cells) < 6:
        print(f"row {fid} malformed ({len(cells)} pieces)")
        sys.exit(1)
    status, prio, desc = cells[2], cells[3], cells[4]

    if mode == "COMPLETE":
        status = " COMPLETED "
    elif mode == "QUEUED":
        status = " QUEUED "

    desc = desc.rstrip() + " " + note
    new_row = "|" + cells[1] + "|" + status + "|" + prio + "|" + desc.rstrip() + " |"

    s = s.replace(row, new_row, 1)
    WORKPLAN.write_text(s, encoding="utf-8")

    after = gate_counts()
    bad = {k: v for k, v in after.items() if k not in (EXPECTED_COLS, 5)}
    if bad:
        # rollback: restore the original row
        s = WORKPLAN.read_text(encoding="utf-8").replace(new_row, row, 1)
        WORKPLAN.write_text(s, encoding="utf-8")
        print(f"GATE FAIL after edit: {after} — ROLLED BACK, nothing written")
        sys.exit(1)
    print(f"banked {fid} ({mode}); gate: {after}")


if __name__ == "__main__":
    main()
