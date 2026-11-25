"""Tests for regression_cache.py"""

import subprocess
import os
import tempfile
from pathlib import Path

CACHE_SCRIPT = Path("scripts/cache/regression_cache.py")


def run(cmd):
    """Run a command and return result."""
    return subprocess.run(cmd, capture_output=True, text=True)


def test_record_and_verify_match(tmp_path):
    """Recording then verifying the same file should MATCH."""
    f = tmp_path / "rom.py"
    f.write_text("print('hello')")

    # Record
    r = run(["python3", str(CACHE_SCRIPT), "record",
             "--rom", "test_match", "--transpiled", str(f),
             "--diff-pct", "10.0", "--status", "PASS"])
    assert r.returncode == 0, f"Record failed: {r.stderr}"

    # Verify same file
    r = run(["python3", str(CACHE_SCRIPT), "verify",
             "--rom", "test_match", "--transpiled", str(f)])
    assert r.returncode == 0, f"Verify failed: {r.stderr}"
    assert "MATCH" in r.stdout


def test_verify_differs(tmp_path):
    """Recording one file then verifying a different file should DIFFER."""
    f1 = tmp_path / "rom_v1.py"
    f1.write_text("print('v1')")
    f2 = tmp_path / "rom_v2.py"
    f2.write_text("print('v2')")

    run(["python3", str(CACHE_SCRIPT), "record",
         "--rom", "test_differ", "--transpiled", str(f1),
         "--diff-pct", "5.0", "--status", "PASS"])

    r = run(["python3", str(CACHE_SCRIPT), "verify",
             "--rom", "test_differ", "--transpiled", str(f2)])
    assert r.returncode == 1, f"Expected exit code 1, got {r.returncode}"
    assert "DIFFERS" in r.stdout


def test_verify_no_baseline(tmp_path):
    """Verifying a ROM with no cached entry should return NO_BASELINE."""
    f = tmp_path / "rom.py"
    f.write_text("print('hello')")

    r = run(["python3", str(CACHE_SCRIPT), "verify",
             "--rom", "never_recorded_rom", "--transpiled", str(f)])
    assert r.returncode == 2, f"Expected exit code 2, got {r.returncode}"
    assert "NO_BASELINE" in r.stdout


def test_list_empty():
    """List on empty/partial cache should not crash."""
    # Clear first to ensure clean state
    run(["python3", str(CACHE_SCRIPT), "clear", "--all"])
    r = run(["python3", str(CACHE_SCRIPT), "list"])
    assert r.returncode == 0, f"List failed: {r.stderr}"


def test_clear_single(tmp_path):
    """Clearing a single ROM should remove only that entry."""
    f = tmp_path / "rom.py"
    f.write_text("print('hello')")

    run(["python3", str(CACHE_SCRIPT), "record",
         "--rom", "to_clear", "--transpiled", str(f),
         "--diff-pct", "0.0", "--status", "PASS"])
    run(["python3", str(CACHE_SCRIPT), "record",
         "--rom", "keep", "--transpiled", str(f),
         "--diff-pct", "0.0", "--status", "PASS"])

    r = run(["python3", str(CACHE_SCRIPT), "clear", "--rom", "to_clear"])
    assert r.returncode == 0, f"Clear failed: {r.stderr}"

    # 'keep' should still exist
    r = run(["python3", str(CACHE_SCRIPT), "verify",
             "--rom", "keep", "--transpiled", str(f)])
    assert r.returncode == 0, f"Expected MATCH for 'keep', got {r.returncode}"  # MATCH


def test_clear_all(tmp_path):
    """Clearing all should remove all entries."""
    f = tmp_path / "rom.py"
    f.write_text("print('hello')")

    run(["python3", str(CACHE_SCRIPT), "record",
         "--rom", "rom1", "--transpiled", str(f),
         "--diff-pct", "0.0", "--status", "PASS"])
    run(["python3", str(CACHE_SCRIPT), "record",
         "--rom", "rom2", "--transpiled", str(f),
         "--diff-pct", "0.0", "--status", "PASS"])

    r = run(["python3", str(CACHE_SCRIPT), "clear", "--all"])
    assert r.returncode == 0, f"Clear all failed: {r.stderr}"

    # Both should be gone
    r = run(["python3", str(CACHE_SCRIPT), "verify",
             "--rom", "rom1", "--transpiled", str(f)])
    assert r.returncode == 2, f"Expected NO_BASELINE for rom1, got {r.returncode}"

    r = run(["python3", str(CACHE_SCRIPT), "verify",
             "--rom", "rom2", "--transpiled", str(f)])
    assert r.returncode == 2, f"Expected NO_BASELINE for rom2, got {r.returncode}"


def test_record_invalid_status():
    """Recording with invalid status should fail."""
    r = run(["python3", str(CACHE_SCRIPT), "record",
             "--rom", "test", "--transpiled", "/tmp/test.py",
             "--diff-pct", "0.0", "--status", "INVALID"])
    assert r.returncode != 0


def test_clear_without_args():
    """Clear without --rom or --all should fail with exit 3."""
    r = run(["python3", str(CACHE_SCRIPT), "clear"])
    assert r.returncode == 3
    assert "Error: specify --rom or --all" in r.stdout
