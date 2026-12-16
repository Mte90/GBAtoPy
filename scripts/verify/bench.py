#!/usr/bin/env python3
"""Benchmark script for GBAtoPy transpiler and runtime performance.

Measures:
  - Transpile wall-clock time (median of N runs)
  - Runtime wall-clock to frame 60 (median of N runs)
  - Generated output line count (size proxy)

Usage:
  python3 scripts/verify/bench.py              # Run all ROMs, print table
  python3 scripts/verify/bench.py --json       # Output machine-readable JSON
  python3 scripts/verify/bench.py --rom stripes # Single ROM
  python3 scripts/verify/bench.py --runs 5     # More runs for variance measurement

Output:
  - Compact table with median times and line counts
  - JSON form for diffing across runs (with --json)
  - Scratch files in /tmp/gbatopy/o25/

Note: This is a REPORTING tool, NOT a gate. It does not block commits.
See scripts/verify/tiers.sh for actual verification tiers.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from statistics import median

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ROMS_DIR = PROJECT_ROOT / "test_roms" / "roms"
GBATOPY_BIN = PROJECT_ROOT / "target" / "release" / "gbatopy-cli"
SCRATCH_DIR = Path("/tmp/gbatopy/o25")

# Default ROMs for benchmarking
DEFAULT_ROMS = ["stripes", "mode2", "dynamic-isometric", "the-purple-night"]

# Number of runs for median calculation
DEFAULT_RUNS = 3


def ensure_scratch_dir():
    """Create scratch directory if it doesn't exist."""
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    return SCRATCH_DIR


def get_machine_info():
    """Collect machine/environment info for baseline recording."""
    import platform
    import multiprocessing
    
    info = {
        "timestamp": datetime.now().isoformat(),
        "hostname": os.uname().nodename,
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "cpu_count": multiprocessing.cpu_count(),
    }
    
    # Try to get more specific CPU info
    try:
        with open("/proc/cpuinfo", "r") as f:
            for line in f:
                if line.startswith("model name"):
                    info["cpu_model"] = line.split(":")[1].strip()
                    break
    except (OSError, IOError):
        pass
    
    # Try to get memory info
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    info["memory_kb"] = int(line.split()[1])
                    break
    except (OSError, IOError):
        pass
    
    return info


def transpile_rom(rom_path, output_path, timeout=600):
    """Transpile a single ROM. Returns (success, transpile_time, error_msg)."""
    start = time.time()
    result = subprocess.run(
        [str(GBATOPY_BIN), "pipeline", "--rom", str(rom_path), "--output", str(output_path)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    elapsed = time.time() - start
    
    if result.returncode != 0:
        stderr_tail = result.stderr[-500:] if result.stderr else ""
        return False, elapsed, f"transpile_failed: {stderr_tail}"
    return True, elapsed, None


def count_lines(file_path):
    """Count lines in a file (cheap size proxy)."""
    try:
        with open(file_path, "r") as f:
            return sum(1 for _ in f)
    except (OSError, IOError):
        return 0


def run_runtime(output_path, frame=60, timeout=300, max_instrs=25_000_000):
    """Run generated script headless to frame N. Returns (success, runtime_time, error_msg)."""
    screenshot_path = str(output_path).replace('.py', f'_frame{frame}.png')
    start = time.time()
    
    result = subprocess.run(
        ["python3", str(output_path), "--headless", f"--frame={frame}",
         "--screenshot", str(screenshot_path), "--max-instrs", str(max_instrs)],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    elapsed = time.time() - start
    
    if result.returncode != 0:
        stderr_tail = result.stderr[-300:] if result.stderr else ""
        return False, elapsed, f"execution_failed: {stderr_tail}"
    
    if not os.path.exists(screenshot_path):
        return False, elapsed, "no_screenshot_produced"
    
    return True, elapsed, None


def benchmark_rom(rom_name, runs=DEFAULT_RUNS, frame=60):
    """Benchmark a single ROM. Returns dict with all metrics."""
    rom_path = ROMS_DIR / f"{rom_name}.gba"
    if not rom_path.exists():
        return {
            "name": rom_name,
            "error": "ROM not found",
            "transpile_times": [],
            "runtime_times": [],
            "line_count": 0,
        }
    
    scratch = ensure_scratch_dir()
    output_py = scratch / f"{rom_name}_bench.py"
    
    # Transpile runs
    transpile_times = []
    for i in range(runs):
        success, elapsed, err = transpile_rom(rom_path, output_py)
        if not success:
            return {
                "name": rom_name,
                "error": err,
                "transpile_times": transpile_times,
                "runtime_times": [],
                "line_count": 0,
            }
        transpile_times.append(round(elapsed, 3))
    
    # Runtime runs
    runtime_times = []
    for i in range(runs):
        # Re-transpile for each runtime run to avoid caching artifacts
        success, _, err = transpile_rom(rom_path, output_py)
        if not success:
            return {
                "name": rom_name,
                "error": err,
                "transpile_times": transpile_times,
                "runtime_times": runtime_times,
                "line_count": 0,
            }
        
        success, elapsed, err = run_runtime(output_py, frame=frame)
        if not success:
            return {
                "name": rom_name,
                "error": err,
                "transpile_times": transpile_times,
                "runtime_times": runtime_times,
                "line_count": 0,
            }
        runtime_times.append(round(elapsed, 3))
    
    # Line count (from last transpilation)
    line_count = count_lines(output_py)
    
    return {
        "name": rom_name,
        "error": None,
        "transpile_times": transpile_times,
        "runtime_times": runtime_times,
        "line_count": line_count,
    }


def print_table(results, machine_info):
    """Print compact table of benchmark results."""
    print("=" * 80)
    print("GBAtoPy Benchmark Results")
    print("=" * 80)
    print(f"Timestamp:     {machine_info['timestamp']}")
    print(f"Hostname:      {machine_info['hostname']}")
    print(f"Platform:      {machine_info['platform']}")
    print(f"CPU:           {machine_info.get('cpu_model', 'N/A')}")
    print(f"Memory:        {machine_info.get('memory_kb', 0) / 1024:.0f} MB")
    print(f"Python:        {machine_info['python_version']}")
    print()
    
    # Table header
    print(f"{'ROM':<25} {'Transpile (s)':<15} {'Runtime (s)':<12} {'Lines':<10}")
    print("-" * 80)
    
    for r in results:
        if r.get("error"):
            print(f"{r['name']:<25} ERROR: {r['error'][:40]}")
            continue
        
        transpile_med = median(r["transpile_times"]) if r["transpile_times"] else 0
        runtime_med = median(r["runtime_times"]) if r["runtime_times"] else 0
        
        print(f"{r['name']:<25} {transpile_med:<15.3f} {runtime_med:<12.3f} {r['line_count']:<10}")
    
    print("=" * 80)


def print_variance(results):
    """Print variance analysis for the first ROM (demonstrates noise floor)."""
    if not results or results[0].get("error"):
        return
    
    r = results[0]
    if len(r["transpile_times"]) < 2:
        return
    
    print()
    print("VARIANCE ANALYSIS (first ROM, {} runs):".format(len(r["transpile_times"])))
    print("-" * 60)
    
    # Transpile variance
    t_times = r["transpile_times"]
    t_min, t_max = min(t_times), max(t_times)
    t_med = median(t_times)
    t_range = t_max - t_min
    t_var_pct = (t_range / t_med * 100) if t_med > 0 else 0
    
    print(f"Transpile times: min={t_min:.3f}s, max={t_max:.3f}s, median={t_med:.3f}s")
    print(f"  Range: {t_range:.3f}s ({t_var_pct:.1f}% of median)")
    
    # Runtime variance
    rt_times = r["runtime_times"]
    rt_min, rt_max = min(rt_times), max(rt_times)
    rt_med = median(rt_times)
    rt_range = rt_max - rt_min
    rt_var_pct = (rt_range / rt_med * 100) if rt_med > 0 else 0
    
    print(f"Runtime times:   min={rt_min:.3f}s, max={rt_max:.3f}s, median={rt_med:.3f}s")
    print(f"  Range: {rt_range:.3f}s ({rt_var_pct:.1f}% of median)")
    print()
    print("NOTE: A delta smaller than the observed variance is likely noise.")
    print("      Use the median as the baseline, not min or max.")
    print("-" * 60)


def output_json(results, machine_info, runs):
    """Output machine-readable JSON."""
    output = {
        "metadata": {
            "timestamp": machine_info["timestamp"],
            "hostname": machine_info["hostname"],
            "platform": machine_info["platform"],
            "cpu_model": machine_info.get("cpu_model", "N/A"),
            "memory_mb": round(machine_info.get("memory_kb", 0) / 1024, 0),
            "python_version": machine_info["python_version"],
            "runs_per_rom": runs,
        },
        "roms": []
    }
    
    for r in results:
        rom_data = {
            "name": r["name"],
        }
        
        if r.get("error"):
            rom_data["error"] = r["error"]
        else:
            rom_data["transpile"] = {
                "times": r["transpile_times"],
                "median": round(median(r["transpile_times"]), 3) if r["transpile_times"] else 0,
                "min": round(min(r["transpile_times"]), 3) if r["transpile_times"] else 0,
                "max": round(max(r["transpile_times"]), 3) if r["transpile_times"] else 0,
            }
            rom_data["runtime"] = {
                "times": r["runtime_times"],
                "median": round(median(r["runtime_times"]), 3) if r["runtime_times"] else 0,
                "min": round(min(r["runtime_times"]), 3) if r["runtime_times"] else 0,
                "max": round(max(r["runtime_times"]), 3) if r["runtime_times"] else 0,
            }
            rom_data["line_count"] = r["line_count"]
        
        output["roms"].append(rom_data)
    
    print(json.dumps(output, indent=2))


def main():
    parser = argparse.ArgumentParser(
        description="Benchmark GBAtoPy transpiler and runtime performance"
    )
    parser.add_argument(
        "--rom", type=str, nargs="+",
        help="ROM names to benchmark (default: stripes mode2 dynamic-isometric the-purple-night)"
    )
    parser.add_argument(
        "--runs", type=int, default=DEFAULT_RUNS,
        help=f"Number of runs per ROM for median calculation (default: {DEFAULT_RUNS})"
    )
    parser.add_argument(
        "--frame", type=int, default=60,
        help="Frame count for runtime measurement (default: 60)"
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Output machine-readable JSON instead of table"
    )
    parser.add_argument(
        "--no-variance", action="store_true",
        help="Skip variance analysis output"
    )
    args = parser.parse_args()
    
    # Determine ROMs to benchmark
    if args.rom:
        roms = args.rom
    else:
        roms = DEFAULT_ROMS
    
    # Send progress to stderr so --json output is clean
    if not args.json:
        print(f"Benchmarking {len(roms)} ROM(s) with {args.runs} runs each...")
        print(f"Scratch directory: {SCRATCH_DIR}")
        print()
    else:
        print(f"Benchmarking {len(roms)} ROM(s) with {args.runs} runs each...", file=sys.stderr)
        print(f"Scratch directory: {SCRATCH_DIR}", file=sys.stderr)
        print(file=sys.stderr)
    
    # Collect machine info
    machine_info = get_machine_info()
    
    # Run benchmarks
    start = time.time()
    results = []
    for rom in roms:
        if args.json:
            print(f"  {rom}...", end=" ", flush=True, file=sys.stderr)
        else:
            print(f"  {rom}...", end=" ", flush=True)
        result = benchmark_rom(rom, runs=args.runs, frame=args.frame)
        results.append(result)
        if result.get("error"):
            if args.json:
                print(f"ERROR: {result['error'][:40]}", file=sys.stderr)
            else:
                print(f"ERROR: {result['error'][:40]}")
        else:
            if args.json:
                print("OK", file=sys.stderr)
            else:
                print("OK")
    total_elapsed = time.time() - start
    
    print()
    
    # Output
    if args.json:
        output_json(results, machine_info, args.runs)
    else:
        print_table(results, machine_info)
        if not args.no_variance and results:
            print_variance(results)
        elif args.no_variance:
            # When --no-variance is used, explicitly report the bypass and exit non-zero
            print("  --no-variance: variance analysis bypassed")
            sys.exit(1)
        
        print()
        print(f"Total benchmark time: {total_elapsed:.1f}s")
        print()
        print("NOTE: This is a REPORTING tool, NOT a gate.")
        print("      It does not block commits or CI.")
        print("      See scripts/verify/tiers.sh for verification tiers.")
    
    # Return exit code based on errors or --no-variance bypass
    errors = [r for r in results if r.get("error")]
    if args.no_variance:
        sys.exit(1)  # Bypass reported, exit non-zero as per gate contract
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
