#!/usr/bin/env python3
"""Resolve the CURRENT sweep JSON from the doc's evidence citation.

Ground-truth gates must not read the newest JSON on disk: single-ROM canary
artifacts and sweeps of reverted trees both sort newest and silently poison
every mtime-based reader (found via gates_selftest fixture 19, 2026-11-28).
The authoritative sweep is the one docs/reference/test-roms.md cites -
rows and header are stamped to it (rule 25), so the citation IS the source.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "reference" / "test-roms.md"


def current_sweep_json() -> Path | None:
    text = DOC.read_text()
    runs = re.findall(r"test-reports/(run_\d{8}_\d{6}\.json)", text)
    if not runs:
        return None
    # The most-cited run hash is the stamped sweep (87 rows + header all cite it)
    # On ties, resolve newest-first by filename sort (date+time in name)
    counts: dict[str, int] = {}
    for r in runs:
        counts[r] = counts.get(r, 0) + 1
    max_count = max(counts.values())
    tied = [r for r, c in counts.items() if c == max_count]
    best = sorted(tied)[-1]  # newest-first by name sort
    return ROOT / "test-reports" / best


if __name__ == "__main__":
    p = current_sweep_json()
    if not p:
        print("no sweep citation found in doc", file=sys.stderr)
        sys.exit(1)
    if not p.exists():
        print(f"cited sweep missing on disk: {p}", file=sys.stderr)
        sys.exit(1)
    print(p)
