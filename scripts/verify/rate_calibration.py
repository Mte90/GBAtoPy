#!/usr/bin/env python3
"""
Measure the frame-time rate ratio between the transpiled runtime and mGBA.

No waitstate/prefetch model exists (F454), so memory-heavy code advances the scanline
slightly early and our runtime reaches any given *state* at a lower frame number than the
reference. That is what turned vram-mirror's frame-60 comparison into a false PASS (F467)
and what F485 measured on line_timing: the best match to the frame-60 golden was at
our frame 30, not 60.

This tool quantifies the effect per ROM: render our output at a range of frames, diff each
against the frame-60 golden, and report the frame with the smallest difference plus the
implied ratio. A ratio near 1.0 means frame N is comparable on both sides; a ratio near 2.0
means our runtime is running about twice as many emulated frames per wall frame.

It answers one question: is the mismatch a single constant (worth a waitstate model), or
does the best-match frame differ per ROM (an architecture gap)?

Usage:
    python3 scripts/verify/rate_calibration.py --rom line_timing
    python3 scripts/verify/rate_calibration.py --rom vram-mirror --frames 20,30,40,60,90,120
"""

import argparse
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts", "verify"))


def transpile(rom_path: str, out: str) -> None:
    binary = os.path.join(ROOT, "target", "release", "gbatopy-cli")
    subprocess.run([binary, "pipeline", "--rom", rom_path, "--output", out],
                   check=True, capture_output=True)


def render(py: str, frame: int, out: str, max_instrs: int, timeout: int) -> bool:
    try:
        subprocess.run([sys.executable, py, "--headless", "--frame", str(frame),
                        "--max-instrs", str(max_instrs), "--screenshot", out],
                       check=True, capture_output=True, timeout=timeout)
        return os.path.exists(out)
    except Exception:
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True, help="ROM base name, e.g. line_timing")
    ap.add_argument("--frames", default="20,30,40,60,90,120")
    ap.add_argument("--max-instrs", type=int, default=25_000_000)
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()

    import numpy as np
    from PIL import Image

    rom_path = os.path.join(ROOT, "test_roms", "roms", f"{args.rom}.gba")
    golden = os.path.join(ROOT, "test-reports", "goldens", f"golden_{args.rom}_frame_60.png")
    for p in (rom_path, golden):
        if not os.path.exists(p):
            sys.exit(f"rate_calibration: missing {p}")

    gold = np.asarray(Image.open(golden).convert("RGB"), dtype=np.int16)
    frames = [int(f) for f in args.frames.split(",")]

    with tempfile.TemporaryDirectory() as tmp:
        py = os.path.join(tmp, f"{args.rom}.py")
        transpile(rom_path, py)
        print(f"rate_calibration: {args.rom} — ours vs the frame-60 golden")
        best = (None, 1e9)
        for fr in frames:
            shot = os.path.join(tmp, f"ours_{fr}.png")
            if not render(py, fr, shot, args.max_instrs, args.timeout):
                print(f"  frame {fr:4d}: no output")
                continue
            img = np.asarray(Image.open(shot).convert("RGB"), dtype=np.int16)
            if img.shape != gold.shape:
                print(f"  frame {fr:4d}: shape {img.shape} != {gold.shape}")
                continue
            d = np.abs(img - gold).mean(axis=2)
            pct = float((d > 0).mean() * 100)
            print(f"  frame {fr:4d}: {pct:6.2f}% differ, mean {d.mean():6.2f}")
            if pct < best[1]:
                best = (fr, pct)

    if best[0] is None:
        print("rate_calibration: no comparable frame")
        return 1
    ratio = 60.0 / best[0]
    print(f"  best match: our frame {best[0]} vs the frame-60 golden ({best[1]:.2f}%)")
    print(f"  implied rate ratio: ours runs {ratio:.2f}x the reference's frames per frame")
    if best[1] > 5.0:
        print(f"  NOTE: {best[1]:.2f}% still differs at the best-aligned frame — a residual "
              f"render difference remains after phase alignment")
    return 0


if __name__ == "__main__":
    sys.exit(main())
