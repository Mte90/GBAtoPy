#!/usr/bin/env python3
"""
Compare two frames structurally, so a diffuse difference can still be localized.

A straight per-pixel diff says *that* frames differ; when the difference is spread across
the frame it says nothing about *how*. This compares the frames' structure instead:

  - the colour classes on each side (a 2-colour frame is a bitmap, so compare bitmaps),
  - the first row where the on-bitmap diverges,
  - for that row, the first differing column,
  - whether one bitmap looks like the other shifted horizontally (a timing/latch offset)
    or an entirely different pattern (different content).

Use it after `classify_goldens.py` labels a ROM `converged` — the review entry F490 notes
that the localized-band method which found F489 will not find these.

Usage:
    python3 scripts/verify/diff_structure.py --rom isr
    python3 scripts/verify/diff_structure.py --rom isr --late-frame 120   # compare ours later
"""

import argparse
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--frame", type=int, default=60, help="our render frame to compare")
    ap.add_argument("--max-instrs", type=int, default=25_000_000)
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()

    import numpy as np
    from PIL import Image

    base = args.rom[:-4] if args.rom.endswith(".gba") else args.rom
    golden = os.path.join(ROOT, "test-reports", "goldens", f"golden_{base}_frame_60.png")
    if not os.path.exists(golden):
        sys.exit(f"diff_structure: missing {golden}")

    with tempfile.TemporaryDirectory() as tmp:
        art = os.path.join(ROOT, "test-reports", "artifacts", base, "gba_output_frame60.png")
        if args.frame != 60 or not os.path.exists(art):
            py = os.path.join(tmp, f"{base}.py")
            shot = os.path.join(tmp, "ours.png")
            subprocess.run([os.path.join(ROOT, "target", "release", "gbatopy-cli"),
                            "pipeline", "--rom", os.path.join(ROOT, "test_roms", "roms", f"{base}.gba"),
                            "--output", py], check=True, capture_output=True)
            subprocess.run([sys.executable, py, "--headless", "--frame", str(args.frame),
                            "--max-instrs", str(args.max_instrs), "--screenshot", shot],
                           check=True, capture_output=True, timeout=args.timeout)
            art = shot
        A = np.asarray(Image.open(art).convert("RGB"), dtype=np.int16)

    G = np.asarray(Image.open(golden).convert("RGB"), dtype=np.int16)
    if G.shape != A.shape:
        print(f"diff_structure: shape {G.shape} vs {A.shape}")
        return 1

    gpct = float((np.abs(G - A).mean(axis=2) > 0).mean() * 100)
    gcols = np.unique(G.reshape(-1, 3), axis=0)
    acols = np.unique(A.reshape(-1, 3), axis=0)
    print(f"{base}: {gpct:.2f}% differ   golden colours {len(gcols)}, ours {len(acols)}")

    # Reduce each frame to an "on" bitmap against its own dominant (background) colour.
    def bitmap(img):
        vals, counts = np.unique(img.reshape(-1, 3), axis=0, return_counts=True)
        bg = vals[counts.argmax()]
        return (np.abs(img - bg).sum(axis=2) > 0), bg

    bm_g, bg_g = bitmap(G)
    bm_a, bg_a = bitmap(A)
    print(f"  background: golden {tuple(int(v) for v in bg_g)}, ours {tuple(int(v) for v in bg_a)}")

    if bm_g.shape == bm_a.shape and np.array_equal(bm_g, bm_a):
        print("  on-bitmaps are IDENTICAL — the difference is colour only, not content")
        return 0

    row_diff = np.where((bm_g != bm_a).any(axis=1))[0]
    print(f"  on-bitmap differs on {len(row_diff)} row(s); first at row {row_diff[0]}")
    y = int(row_diff[0])
    cd = np.where(bm_g[y] != bm_a[y])[0]
    print(f"    row {y}: {len(cd)} px differ, first at x={int(cd[0])}")
    print(f"    golden on-count {int(bm_g[y].sum())}, ours {int(bm_a[y].sum())}")

    # Shift test on the whole bitmap: does ours match the golden shifted by dx?
    best = None
    for dx in range(-8, 9):
        shifted = np.roll(bm_a, dx, axis=1)
        score = float((shifted != bm_g).mean() * 100)
        if best is None or score < best[1]:
            best = (dx, score)
    unshifted = float((bm_a != bm_g).mean() * 100)
    print(f"  on-bitmap mismatch: unshifted {unshifted:.2f}%; best shift dx={best[0]} -> {best[1]:.2f}%")
    if best[1] < unshifted - 1.0:
        print(f"    -> consistent with a HORIZONTAL OFFSET of {best[0]} px (content matches, position does not)")
    else:
        print("    -> no shift explains it; the pattern itself differs")

    # On-pixel counts per row, to see whether rows are consistently over/under drawn.
    d_on = bm_a.sum(axis=1).astype(int) - bm_g.sum(axis=1).astype(int)
    nz = d_on[np.nonzero(d_on)[0]]
    if len(nz):
        print(f"  rows where on-count differs: {len(nz)}  "
              f"(ours draws {int(d_on[d_on > 0].sum())} px too many, {int(-d_on[d_on < 0].sum())} too few)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
