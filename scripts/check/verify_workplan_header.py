#!/usr/bin/env python3
"""verify_workplan_header.py — the WORKPLAN header's drift guard.

The header went stale twice (84/7 in the header while the record was 85/6 —
the 2026-12-15 and 2026-12-16 instances). The counts and the marginal list
are DERIVED data: they must match the latest full sweep report, and a gate —
not the orchestrator's memory — must catch the drift.

Usage:
    python3 scripts/check/verify_workplan_header.py --verify
        Reads the latest full sweep report (>= 90 ROMs, the same filter as
        sync_doc_counts), extracts the counts and the non-PASS list, and
        compares them against the WORKPLAN.md header's claims.

    Exit 0: the header matches. Exit 1: the drift is named on stderr.
"""
import json
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
WORKPLAN = PROJECT_ROOT / "WORKPLAN.md"
REPORTS = PROJECT_ROOT / "test-reports"
FULL_SWEEP_MIN_ROMS = 90  # the sync_doc_counts filter (memory 12883)


def latest_full_sweep():
    runs = []
    for p in REPORTS.glob("run_*.json"):
        try:
            data = json.loads(p.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        roms = data.get("roms") or data.get("results") or {}
        if len(roms) >= FULL_SWEEP_MIN_ROMS:
            runs.append((p, data))
    if not runs:
        return None, None
    runs.sort(key=lambda x: x[0].name)  # the run_YYYYMMDD_HHMMSS name sorts by time
    return runs[-1]


def sweep_counts(data, level=3):
    counts = {}
    marginals = []
    roms = data.get("roms") or []
    status_key = f"level{level}_status"
    detail_key = f"level{level}_detail"
    for entry in roms:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name", "?").replace(".gba", "")
        status = (entry.get(status_key) or "").upper()
        counts[status] = counts.get(status, 0) + 1
        detail = entry.get(detail_key) or ""
        dm = re.search(r"diff ([0-9.]+)%", str(detail))
        diff = float(dm.group(1)) if dm else None
        if status not in ("PASS",) and diff is not None:
            marginals.append((name, diff))
    return counts, sorted(marginals, key=lambda m: -(m[1] or 0))


def main():
    args = sys.argv[1:]
    workplan_path = WORKPLAN
    if "--workplan" in args:
        workplan_path = Path(args[args.index("--workplan") + 1])
    path, data = latest_full_sweep()
    if path is None:
        print("FAIL: no full sweep report found (threshold: >= 90 ROMs)", file=sys.stderr)
        return 1
    counts, marginals = sweep_counts(data)

    header = workplan_path.read_text()[:8000]  # the record line + the marginal list live in the header block (grown with the 164-ROM suite)
    m = re.search(
        r"\*\*Record:\*\* \*\*(\d+) PASS / (\d+) MARGINAL / (\d+) FAIL / (\d+) (?:FAIL / )?INCONCLUSIVE\*\* — `([a-z0-9_]+)`",
        header,
    )
    errors = []
    if not m:
        errors.append("the Record line not found in the WORKPLAN header")
    else:
        claimed = [int(m.group(i)) for i in range(1, 5)]
        actual = [
            counts.get("PASS", 0),
            counts.get("MARGINAL", 0),
            counts.get("FAIL", 0),
            counts.get("INCONCLUSIVE", 0),
        ]
        if claimed != actual:
            errors.append(
                f"the record drifts: the header claims {claimed} "
                f"(PASS/MARGINAL/FAIL/INC) but {path.name} says {actual}"
            )
        run_id = m.group(5)
        if run_id not in path.name:
            errors.append(
                f"the run ID drifts: the header cites {run_id} but the latest full sweep is {path.name}"
            )

    marginal_names = {name for name, _ in marginals}
    listed = set(re.findall(r"^- ([\w-]+): [\d.]+%", header, re.MULTILINE))
    if listed and listed != marginal_names:
        missing = marginal_names - listed
        extra = listed - marginal_names
        if missing:
            errors.append(f"the marginal list misses: {sorted(missing)}")
        if extra:
            errors.append(f"the marginal list carries stale entries: {sorted(extra)}")

    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print(f"OK: the WORKPLAN header matches {path.name} "
          f"({counts.get('PASS', 0)}/{counts.get('MARGINAL', 0)}, "
          f"{len(marginals)} marginals listed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
