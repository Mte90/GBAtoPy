#!/usr/bin/env python3
"""Regression baseline cache for GBAtoPy test ROMs.

Stores per-ROM artifacts so that after a shared-code change, we can quickly
detect regressions by comparing current output against the cached baseline.

Cache layout: /tmp/regression-cache/<rom>/
    transpiled.py.sha256  — hash of last-known-good transpiled output
    result.json           — {rom, level, diff_pct, status, timestamp, golden_size}

Usage:
    # Record a baseline for a ROM (after a known-good L3 run)
    python3 scripts/cache/regression_cache.py record --rom pong --transpiled /tmp/pong.py --diff-pct 44.79 --status PASS

    # Verify a ROM against its cached baseline (after a new transpile)
    python3 scripts/cache/regression_cache.py verify --rom pong --transpiled /tmp/pong_new.py

    # List all cached ROMs
    python3 scripts/cache/regression_cache.py list

    # Clear the cache (or a single ROM)
    python3 scripts/cache/regression_cache.py clear --rom pong
    python3 scripts/cache/regression_cache.py clear --all

Exit codes for 'verify':
    0 — MATCH (transpiled output hash matches baseline)
    1 — DIFFERS (transpiled output hash differs — potential regression OR intentional change)
    2 — NO BASELINE (no cached entry for this ROM)
    3 — usage error
"""

import argparse
import hashlib
import json
import os
import sys
import shutil
from datetime import datetime, timezone
from pathlib import Path

CACHE_DIR = Path("/tmp/regression-cache")


def hash_file(path):
    """SHA-256 hash of a file's contents."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def rom_cache_dir(rom):
    """Get the cache directory for a specific ROM."""
    return CACHE_DIR / rom


def cmd_record(args):
    """Record a baseline for a ROM."""
    rom_dir = rom_cache_dir(args.rom)
    rom_dir.mkdir(parents=True, exist_ok=True)

    # Hash the transpiled file
    file_hash = hash_file(args.transpiled)
    (rom_dir / "transpiled.py.sha256").write_text(file_hash + "\n")

    # Record result metadata
    result = {
        "rom": args.rom,
        "diff_pct": args.diff_pct,
        "status": args.status,
        "transpiled_hash": file_hash,
        "transpiled_path": str(args.transpiled),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    (rom_dir / "result.json").write_text(json.dumps(result, indent=2) + "\n")

    print(f"RECORDED: {args.rom} → hash={file_hash[:16]}... status={args.status} diff={args.diff_pct}%")


def cmd_verify(args):
    """Verify a ROM against its cached baseline."""
    rom_dir = rom_cache_dir(args.rom)
    baseline_hash_file = rom_dir / "transpiled.py.sha256"

    if not baseline_hash_file.exists():
        print(f"NO_BASELINE: no cached entry for {args.rom}")
        sys.exit(2)

    baseline_hash = baseline_hash_file.read_text().strip()
    current_hash = hash_file(args.transpiled)

    if baseline_hash == current_hash:
        result = json.loads((rom_dir / "result.json").read_text())
        print(f"MATCH: {args.rom} — transpiled output identical to baseline")
        print(f"  Baseline: status={result['status']} diff={result['diff_pct']}%")
        sys.exit(0)
    else:
        result = json.loads((rom_dir / "result.json").read_text())
        print(f"DIFFERS: {args.rom} — transpiled output changed")
        print(f"  Baseline hash: {baseline_hash[:16]}...")
        print(f"  Current hash:  {current_hash[:16]}...")
        print(f"  Baseline: status={result['status']} diff={result['diff_pct']}%")
        print(f"  Action: run full L3 verify to confirm no regression")
        sys.exit(1)


def cmd_list(args):
    """List all cached ROMs."""
    if not CACHE_DIR.exists():
        print("Cache is empty")
        return
    roms = sorted(d.name for d in CACHE_DIR.iterdir() if d.is_dir())
    if not roms:
        print("Cache is empty")
        return
    print(f"Cached ROMs ({len(roms)}):")
    for rom in roms:
        result_file = rom_cache_dir(rom) / "result.json"
        if result_file.exists():
            r = json.loads(result_file.read_text())
            print(f"  {rom}: status={r['status']} diff={r['diff_pct']}% ({r['timestamp'][:10]})")
        else:
            print(f"  {rom}: (no result.json)")


def cmd_clear(args):
    """Clear cache entries."""
    if args.all:
        if CACHE_DIR.exists():
            shutil.rmtree(CACHE_DIR)
        print("Cleared entire regression cache")
    elif args.rom:
        rom_dir = rom_cache_dir(args.rom)
        if rom_dir.exists():
            shutil.rmtree(rom_dir)
            print(f"Cleared cache for {args.rom}")
        else:
            print(f"No cache entry for {args.rom}")
    else:
        print("Error: specify --rom or --all")
        sys.exit(3)


def main():
    parser = argparse.ArgumentParser(description="Regression baseline cache")
    sub = parser.add_subparsers(dest="command", required=True)

    p_record = sub.add_parser("record", help="Record a baseline")
    p_record.add_argument("--rom", required=True, help="ROM name (e.g., 'pong')")
    p_record.add_argument("--transpiled", required=True, type=Path, help="Path to transpiled Python file")
    p_record.add_argument("--diff-pct", required=True, type=float, help="Screenshot diff percentage")
    p_record.add_argument("--status", required=True, choices=["PASS", "FAIL", "INCONCLUSIVE"], help="Test status")
    p_record.set_defaults(func=cmd_record)

    p_verify = sub.add_parser("verify", help="Verify against baseline")
    p_verify.add_argument("--rom", required=True, help="ROM name (e.g., 'pong')")
    p_verify.add_argument("--transpiled", required=True, type=Path, help="Path to transpiled Python file")
    p_verify.set_defaults(func=cmd_verify)

    p_list = sub.add_parser("list", help="List cached ROMs")
    p_list.set_defaults(func=cmd_list)

    p_clear = sub.add_parser("clear", help="Clear cache")
    p_clear.add_argument("--rom", help="ROM name to clear")
    p_clear.add_argument("--all", action="store_true", help="Clear all cached ROMs")
    p_clear.set_defaults(func=cmd_clear)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
