#!/usr/bin/env python3
"""Verify subagent claims about file existence and command outputs.

Subagents sometimes fabricate results — claiming a file exists or a command
succeeded when it didn't. This script checks the verifiable parts of a claim.

Usage:
    # Verify a file exists and is non-empty
    python3 scripts/verify/verify_subagent_claim.py --file-exists /tmp/pong.py

    # Verify a file exists AND contains expected content (substring match)
    python3 scripts/verify/verify_subagent_claim.py --file-contains /tmp/pong.py "def main"

    # Verify a file size is in a range
    python3 scripts/verify/verify_subagent_claim.py --file-size /tmp/pong.py --min 1000

    # Verify a command succeeds (exit 0) and optionally produces expected output
    python3 scripts/verify/verify_subagent_claim.py --command "python3 /tmp/pong.py --headless --screenshot /tmp/pong.png"

    # Verify a golden screenshot is valid (>1KB, not a segfault artifact)
    python3 scripts/verify/verify_subagent_claim.py --golden /tmp/pong.png

Exit codes:
    0 — claim VERIFIED (all checks passed)
    1 — claim FABRICATED (a check failed — subagent lied or was wrong)
    2 — usage error
"""

import argparse
import os
import sys
import subprocess
from pathlib import Path

# Fabrication log file
FABRICATION_LOG = Path(__file__).parent.parent.parent / "docs" / "fabrications.md"

# Golden screenshot threshold (same as validate_golden.py)
GOLDEN_SIZE_THRESHOLD = 1024


def log_fabrication(claim: str, failure_reason: str) -> None:
    """Log a fabrication to docs/fabrications.md."""
    from datetime import datetime
    
    # Create the log file with header if it doesn't exist
    if not FABRICATION_LOG.exists():
        FABRICATION_LOG.parent.mkdir(parents=True, exist_ok=True)
        FABRICATION_LOG.write_text(
            "# Subagent Fabrication Log\n\n"
            "Records every subagent claim that failed verification.\n\n"
            "| Date | Claim | Failure |\n"
            "|------|-------|---------|\n"
        )
    
    # Append the fabrication entry
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    # Escape pipes in claim and failure for markdown table
    claim_escaped = claim.replace("|", "\\|")
    failure_escaped = failure_reason.replace("|", "\\|")
    
    with open(FABRICATION_LOG, "a") as f:
        f.write(f"| {timestamp} | {claim_escaped} | {failure_escaped} |\n")


def check_file_exists(path: str) -> tuple[bool, str]:
    """Check if a file exists and is non-empty."""
    filepath = Path(path)
    
    if not filepath.exists():
        return (False, f"FABRICATED: {path} does not exist")
    
    size = filepath.stat().st_size
    
    if size == 0:
        return (False, f"FABRICATED: {path} exists but is empty (0 bytes)")
    
    return (True, f"VERIFIED: {path} exists ({size} bytes)")


def check_file_contains(path: str, substring: str) -> tuple[bool, str]:
    """Check if a file exists and contains the given substring."""
    # First check file exists and is non-empty
    exists_ok, exists_msg = check_file_exists(path)
    if not exists_ok:
        return (False, exists_msg)
    
    # Read file and check for substring
    filepath = Path(path)
    try:
        content = filepath.read_text()
        if substring in content:
            return (True, f"VERIFIED: {path} contains \"{substring}\"")
        else:
            return (False, f"FABRICATED: {path} does not contain \"{substring}\"")
    except Exception as e:
        return (False, f"FABRICATED: {path} cannot be read: {e}")


def check_file_size(path: str, min_size: int = 0, max_size: int = None) -> tuple[bool, str]:
    """Check if a file size is within the specified range."""
    filepath = Path(path)
    
    if not filepath.exists():
        return (False, f"FABRICATED: {path} does not exist")
    
    size = filepath.stat().st_size
    
    if size < min_size:
        return (False, f"FABRICATED: {path} is {size} bytes (below minimum {min_size})")
    
    if max_size is not None and size > max_size:
        return (False, f"FABRICATED: {path} is {size} bytes (above maximum {max_size})")
    
    range_str = f"[{min_size}, {max_size}]" if max_size else f">={min_size}"
    return (True, f"VERIFIED: {path} is {size} bytes (in range {range_str})")


def check_command(cmd: str, timeout: int = 60) -> tuple[bool, str]:
    """Run a command and verify it succeeds (exit 0)."""
    try:
        result = subprocess.run(
            cmd,
            shell=True,
            timeout=timeout,
            capture_output=True,
            text=True
        )
        
        if result.returncode == 0:
            return (True, "VERIFIED: command exited 0")
        else:
            stderr = result.stderr.strip()[:200]  # Truncate long stderr
            return (False, f"FABRICATED: command exited {result.returncode}: {stderr}")
    
    except subprocess.TimeoutExpired:
        return (False, f"FABRICATED: command timed out after {timeout}s")
    except Exception as e:
        return (False, f"FABRICATED: command failed: {e}")


def check_golden(path: str) -> tuple[bool, str]:
    """Validate that a golden screenshot is not a segfault artifact."""
    filepath = Path(path)
    
    if not filepath.exists():
        return (False, f"FABRICATED: golden {path} does not exist")
    
    size = filepath.stat().st_size
    
    if size < GOLDEN_SIZE_THRESHOLD:
        return (False, f"FABRICATED: golden {path} is {size} bytes (segfault artifact)")
    
    return (True, f"VERIFIED: golden {path} is {size} bytes")


def main():
    parser = argparse.ArgumentParser(
        description="Verify subagent claims about file existence and command outputs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Verify a file exists and is non-empty
  python3 scripts/verify/verify_subagent_claim.py --file-exists /tmp/pong.py

  # Verify a file contains expected content
  python3 scripts/verify/verify_subagent_claim.py --file-contains /tmp/pong.py "def main"

  # Verify a file size is in a range
  python3 scripts/verify/verify_subagent_claim.py --file-size /tmp/pong.py --min 1000 --max 100000

  # Verify a command succeeds
  python3 scripts/verify/verify_subagent_claim.py --command "echo hello"

  # Verify a golden screenshot is valid
  python3 scripts/verify/verify_subagent_claim.py --golden /tmp/pong.png

Exit codes:
  0 — claim VERIFIED (all checks passed)
  1 — claim FABRICATED (a check failed)
  2 — usage error
"""
    )
    
    parser.add_argument(
        "--file-exists",
        metavar="PATH",
        help="Verify file exists and is non-empty"
    )
    
    parser.add_argument(
        "--file-contains",
        metavar="PATH",
        help="Verify file exists and contains SUBSTRING (requires --substring)"
    )
    
    parser.add_argument(
        "--substring",
        metavar="SUBSTRING",
        help="Substring to search for (used with --file-contains)"
    )
    
    parser.add_argument(
        "--file-size",
        metavar="PATH",
        help="Verify file size is within range (requires --min)"
    )
    
    parser.add_argument(
        "--min",
        type=int,
        default=0,
        metavar="N",
        help="Minimum file size (default: 0)"
    )
    
    parser.add_argument(
        "--max",
        type=int,
        default=None,
        metavar="M",
        help="Maximum file size"
    )
    
    parser.add_argument(
        "--command",
        metavar="CMD",
        help="Run command and verify it exits 0"
    )
    
    parser.add_argument(
        "--golden",
        metavar="PATH",
        help="Verify golden screenshot is valid (>1KB)"
    )
    
    args = parser.parse_args()
    
    # Determine which check to run
    checks_run = []
    
    if args.file_exists:
        checks_run.append(("file-exists", args.file_exists))
        success, msg = check_file_exists(args.file_exists)
        print(msg)
        if not success:
            log_fabrication(f"--file-exists {args.file_exists}", msg)
            sys.exit(1)
    
    if args.file_contains:
        if not args.substring:
            parser.error("--file-contains requires --substring")
        checks_run.append(("file-contains", f"{args.file_contains} '{args.substring}'"))
        success, msg = check_file_contains(args.file_contains, args.substring)
        print(msg)
        if not success:
            log_fabrication(f"--file-contains {args.file_contains} '{args.substring}'", msg)
            sys.exit(1)
    
    if args.file_size:
        checks_run.append(("file-size", f"{args.file_size} min={args.min} max={args.max}"))
        success, msg = check_file_size(args.file_size, args.min, args.max)
        print(msg)
        if not success:
            log_fabrication(f"--file-size {args.file_size} --min {args.min} --max {args.max}", msg)
            sys.exit(1)
    
    if args.command:
        checks_run.append(("command", args.command))
        success, msg = check_command(args.command)
        print(msg)
        if not success:
            log_fabrication(f"--command \"{args.command}\"", msg)
            sys.exit(1)
    
    if args.golden:
        checks_run.append(("golden", args.golden))
        success, msg = check_golden(args.golden)
        print(msg)
        if not success:
            log_fabrication(f"--golden {args.golden}", msg)
            sys.exit(1)
    
    # If no checks were specified
    if not checks_run:
        parser.error("Expected one of: --file-exists, --file-contains, --file-size, --command, --golden")
    
    # All checks passed
    sys.exit(0)


if __name__ == "__main__":
    main()
