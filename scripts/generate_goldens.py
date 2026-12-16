#!/usr/bin/env python3
"""Batch golden screenshot generator using mGBA.

Captures golden screenshots for all (or selected) test ROMs at specified frame counts.
Screenshots are saved to test-reports/goldens/ with the naming convention:
  golden_<rom_name>_frame_<N>.png

Usage:
  python3 scripts/generate_goldens.py                    # All ROMs, frame 60
  python3 scripts/generate_goldens.py --rom hello         # Single ROM
  python3 scripts/generate_goldens.py --frames 1,10,30   # Multiple frames
  python3 scripts/generate_goldens.py --frames 1,10,30,60 --workers 4
  python3 scripts/generate_goldens.py --mgba /path/to/mgba  # Custom mGBA path
"""

import argparse
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ROMS_DIR = PROJECT_ROOT / "test_roms" / "roms"
GOLDEN_DIR = PROJECT_ROOT / "test-reports" / "goldens"
LUA_SCRIPT = PROJECT_ROOT / "scripts" / "screenshot" / "screenshot.lua"
MGBA_BIN = PROJECT_ROOT / "mgba" / "build" / "sdl" / "mgba"


def capture_golden(rom_path, frame, mgba_bin, timeout=120):
    """Capture a single golden screenshot. Returns (success, error_msg)."""
    rom_base = rom_path.stem  # e.g. "hello" from "hello.gba"
    # Canonical output: golden_{rom_base}_frame_{N}.png (matches run_tests.py lookup)
    output_path_real = GOLDEN_DIR / f"golden_{rom_base}_frame_{frame}.png"
    
    # Use output path for GBATOPY_SCREENSHOT_PATH (without .png extension)
    output_path = str(output_path_real)[:-4]  # Remove .png extension for env var

    env = os.environ.copy()
    env["GBATOPY_SCREENSHOT_PATH"] = output_path
    env["GBATOPY_TARGET_FRAME"] = str(frame)
    env["SDL_VIDEODRIVER"] = "offscreen"
    env["SDL_AUDIODRIVER"] = "dummy"
    env["LD_LIBRARY_PATH"] = f"{PROJECT_ROOT}/mgba/build:{PROJECT_ROOT}/mgba/build/sdl:{env.get('LD_LIBRARY_PATH', '')}"

    try:
        result = subprocess.run(
            [str(mgba_bin), "-S", str(LUA_SCRIPT), str(rom_path)],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )

        # Check result
        if result.returncode == 0:
            # Verify the output file was created — this mGBA build writes the
            # screenshot path VERBATIM (no .png appended), older builds appended
            # it; reconcile both behaviors into the canonical .png name.
            if output_path_real.exists():
                return True, None
            elif Path(output_path).exists():
                os.rename(output_path, output_path_real)
                return True, None
            else:
                return False, f"Output file not created: {output_path_real}"
        else:
            return False, result.stderr.strip() or "Unknown error"
    except subprocess.TimeoutExpired:
        return False, "Timeout"
    except Exception as e:
        return False, str(e)
def main():
    parser = argparse.ArgumentParser(description="Generate golden screenshots via mGBA")
    parser.add_argument("--rom", type=str, help="Single ROM name (without .gba)")
    parser.add_argument("--filter", type=str, help="Filter ROMs by name substring")
    parser.add_argument(
        "--frames", type=str, default="60",
        help="Comma-separated frame numbers (default: 60)"
    )
    parser.add_argument("--workers", type=int, default=2, help="Parallel mGBA instances")
    parser.add_argument("--mgba", type=Path, default=MGBA_BIN, help="Path to mGBA binary")
    parser.add_argument("--timeout", type=int, default=120, help="Timeout per ROM in seconds")
    args = parser.parse_args()

    if not args.mgba.exists():
        print(f"ERROR: mGBA not found at {args.mgba}")
        print("Build mGBA first or specify --mgba /path/to/mgba")
        sys.exit(1)

    if not LUA_SCRIPT.exists():
        print(f"ERROR: Lua script not found: {LUA_SCRIPT}")
        sys.exit(1)

    frames = [int(f.strip()) for f in args.frames.split(",")]
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)

    # Collect ROMs
    if args.rom:
        rom_base = args.rom.replace('.gba', '')
        rom_path = ROMS_DIR / f"{rom_base}.gba"
        if not rom_path.exists():
            print(f"ERROR: ROM not found: {rom_path}")
            sys.exit(1)
        roms = [rom_path]
    else:
        roms = sorted(ROMS_DIR.glob("*.gba"))
        if args.filter:
            roms = [r for r in roms if args.filter.lower() in r.name.lower()]

    if not roms:
        print("ERROR: No ROMs to process")
        sys.exit(1)

    # Build work items: (rom, frame) pairs
    work_items = []
    for rom in roms:
        for frame in frames:
            work_items.append((rom, frame))

    print(f"Generating {len(work_items)} golden screenshot(s)")
    print(f"  ROMs: {len(roms)}")
    print(f"  Frames: {frames}")
    print(f"  Workers: {args.workers}")
    print(f"  Output: {GOLDEN_DIR}")
    print()

    success_count = 0
    fail_count = 0

    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {}
        for rom, frame in work_items:
            futures[executor.submit(capture_golden, rom, frame, args.mgba, args.timeout)] = (rom, frame)

        for i, future in enumerate(as_completed(futures), 1):
            rom, frame = futures[future]
            success, err = future.result()
            name = rom.stem
            if success:
                success_count += 1
                print(f"[{i:3d}/{len(work_items)}] {name:30s} frame {frame:3d}  OK")
            else:
                fail_count += 1
                print(f"[{i:3d}/{len(work_items)}] {name:30s} frame {frame:3d}  FAIL: {err}")

    print()
    print(f"Done: {success_count} succeeded, {fail_count} failed")
    sys.exit(1 if fail_count > 0 else 0)


if __name__ == "__main__":
    main()
