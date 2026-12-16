#!/usr/bin/env python3
"""
Classify each ROM's frame-60 comparison as a *state* comparison or a *phase* comparison.

`rate_calibration.py` showed the frame-time offset is not one constant: line_timing's image
is still evolving at the golden's frame, while vram-mirror's has converged to a state that
simply differs from the golden. A frame-60 diff means different things in those two cases:

    evolving  — the image changes between the early and late frame, so part of the diff is a
                rate/phase offset; a residual after alignment is a separate question.
    converged — the image is identical at both frames, so the whole diff is a state
                difference; no frame number will ever match.

This renders each ROM at a late frame, diffs it against the frame-60 artifact the sweep
already produced, and labels the ROM. It also records whether the golden is a single colour,
because for those a state comparison cannot be distinguished from a solid fill (F459).

Usage:
    python3 scripts/verify/classify_goldens.py --roms marginal      # the 19 MARGINAL ROMs
    python3 scripts/verify/classify_goldens.py --roms all           # all 91
    python3 scripts/verify/classify_goldens.py --rom line_timing
"""

import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REPORTS = os.path.join(ROOT, "test-reports")


def newest_full_report(reports_dir: str | None = None) -> str:
    cands = [(os.path.getmtime(f), f) for f in glob.glob(os.path.join(reports_dir or REPORTS, "run_*.json"))]
    for _, f in sorted(cands, reverse=True):
        try:
            if json.load(open(f)).get("total_roms", 0) >= 90:
                return f
        except Exception:
            continue
    sys.exit(f"classify_goldens: no sweep report at {reports_dir or REPORTS}/run_*.json")


def statuses(report: str) -> dict:
    return {r["name"]: r.get("level3_status", "?") for r in json.load(open(report))["roms"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--roms", default="marginal", help="marginal | all | comma-separated names")
    ap.add_argument("--late-frame", type=int, default=120)
    ap.add_argument("--max-instrs", type=int, default=25_000_000)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--reports", default=REPORTS, help="path to test-reports directory")
    args = ap.parse_args()

    import numpy as np
    from PIL import Image

    st = statuses(newest_full_report(args.reports))
    if args.roms == "marginal":
        names = sorted(n for n, s in st.items() if s == "marginal")
    elif args.roms == "all":
        names = sorted(st)
    else:
        names = [n.strip() for n in args.roms.split(",") if n.strip()]

    print(f"classify_goldens: {len(names)} ROM(s), late frame {args.late_frame}")
    print(f"{'ROM':34s} {'status':9s} {'early/late':>11s} {'golden':>12s}  class")
    counts = {"evolving": 0, "converged": 0, "no-artifact": 0, "render-failed": 0, "uniform-golden": 0}

    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            # Report ROM names carry the .gba suffix; the artifact directory does not.
            base = name[:-4] if name.endswith(".gba") else name
            art = os.path.join(args.reports, "artifacts", base, "gba_output_frame60.png")
            golden = os.path.join(args.reports, "goldens", f"golden_{base}_frame_60.png")
            if not os.path.exists(art):
                print(f"{name:34s} {st.get(name,'?'):9s} {'':>11s} {'':>12s}  no-artifact")
                counts["no-artifact"] += 1
                continue

            early = np.asarray(Image.open(art).convert("RGB"), dtype=np.int16)
            gold_uniform = ""
            if os.path.exists(golden):
                g = np.asarray(Image.open(golden).convert("RGB"), dtype=np.int16)
                if g.shape == early.shape and len(np.unique(g.reshape(-1, 3), axis=0)) == 1:
                    gold_uniform = "1-colour"
                    counts["uniform-golden"] += 1
                else:
                    gold_uniform = f"{len(np.unique(g.reshape(-1,3), axis=0))}col"

            rom_path = os.path.join(args.reports, "../test_roms", "roms", f"{base}.gba")
            py = os.path.join(tmp, f"{base}.py")
            late_path = os.path.join(tmp, f"{base}_{args.late_frame}.png")
            try:
                subprocess.run([os.path.join(ROOT, "target", "release", "gbatopy-cli"),
                                "pipeline", "--rom", rom_path, "--output", py],
                               check=True, capture_output=True)
                subprocess.run([sys.executable, py, "--headless", "--frame", str(args.late_frame),
                                "--max-instrs", str(args.max_instrs), "--screenshot", late_path],
                               check=True, capture_output=True, timeout=args.timeout)
            except Exception:
                print(f"{name:34s} {st.get(name,'?'):9s} {'':>11s} {'':>12s}  render-failed")
                counts["render-failed"] += 1
                continue

            if not os.path.exists(late_path):
                print(f"{name:34s} {st.get(name,'?'):9s} {'':>11s} {'':>12s}  render-failed")
                counts["render-failed"] += 1
                continue

            late = np.asarray(Image.open(late_path).convert("RGB"), dtype=np.int16)
            if late.shape != early.shape:
                diff_pct = 100.0
            else:
                diff_pct = float((np.abs(late - early).mean(axis=2) > 0).mean() * 100)

            cls = "evolving" if diff_pct > 0.5 else "converged"
            counts[cls] += 1
            print(f"{name:34s} {st.get(name,'?'):9s} {diff_pct:10.2f}% {gold_uniform:>12s}  {cls}")

    print()
    print(f"  evolving  : {counts['evolving']}  (frame-60 diff includes a rate/phase offset)")
    print(f"  converged : {counts['converged']}  (frame-60 diff is a state difference; no frame will match)")
    print(f"  uniform goldens: {counts['uniform-golden']}  (a state comparison is indistinguishable from a solid fill)")
    if counts["no-artifact"] or counts["render-failed"]:
        print(f"  unavailable: {counts['no-artifact']} no-artifact, {counts['render-failed']} render-failed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
