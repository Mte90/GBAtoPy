#!/usr/bin/env python3
"""
Doc-edit guard: line-count sanity check for doc-edit lanes.

Any lane editing a doc file over ~200 lines must verify:
- post-write line count vs pre-write line count
- a >20% collapse is the signature of read-partial-write-full

Exit codes:
  0 — OK (line count stable within tolerance)
  1 — FAIL (line count collapsed >20%)
  2 — Usage error
"""

import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: doc_edit_guard.py <path/to/file> <pre_line_count>", file=sys.stderr)
        return 2

    file_path = Path(sys.argv[1])
    pre_line_count = int(sys.argv[2])

    if not file_path.exists():
        print(f"Error: file not found: {file_path}", file=sys.stderr)
        return 2

    # Count lines in the file
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            post_line_count = sum(1 for _ in f)
    except Exception as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        return 2

    # Compute collapse percentage
    if pre_line_count == 0:
        print("Error: pre_line_count cannot be 0", file=sys.stderr)
        return 2

    collapse_pct = (pre_line_count - post_line_count) / pre_line_count * 100

    # Threshold: >20% collapse is a FAIL
    if collapse_pct > 20.0:
        print(
            f"FAIL: line count collapsed from {pre_line_count} to {post_line_count} "
            f"({collapse_pct:.1f}% loss, threshold is 20%)",
            file=sys.stderr,
        )
        return 1

    # OK: line count is stable
    print(
        f"OK: line count {post_line_count} is within {20.0 - collapse_pct:.1f}% of {pre_line_count}",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
