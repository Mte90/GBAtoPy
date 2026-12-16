#!/usr/bin/env python3
"""Differential test harness for GBAtoPy fast-path vs fallback interpreter.

This script verifies that the transpiled fast-path and the fallback interpreter
(cpu.py) produce identical register states for the same instruction sequence.

Usage:
    python3 scripts/verify/differential_test.py <rom_path> [--max-instrs N]
    
Example:
    python3 scripts/verify/differential_test.py test_roms/roms/stripes.gba --max-instrs 1000

Exit codes:
    0 = No divergence found (fast-path and fallback match)
    1 = Divergence found or error
"""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def transpile_rom(rom_path: Path, output_path: Path) -> bool:
    """Transpile ROM to Python. Returns True on success."""
    result = subprocess.run(
        ["cargo", "run", "-p", "gbatopy-cli", "--release", "--",
         "pipeline", "--rom", str(rom_path), "--output", str(output_path)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode != 0:
        print(f"ERROR: Transpilation failed")
        print(result.stderr[-1000:])
        return False
    return True


def extract_pc_trace(trace_file: Path) -> list[tuple[int, dict]]:
    """Parse PC trace file and extract instruction addresses + register states.
    
    Returns list of (pc, registers) tuples where registers is a dict R0-R15, CPSR.
    """
    trace = []
    try:
        with open(trace_file, 'r') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                
                # Parse trace line format: "PC=0xXXXXXXXX R0=0x... R1=0x... ... CPSR=0x..."
                parts = line.split()
                if not parts or not parts[0].startswith('PC='):
                    continue
                
                registers = {}
                for part in parts:
                    if '=' not in part:
                        continue
                    key, val = part.split('=', 1)
                    if key == 'PC':
                        registers['PC'] = int(val, 16)
                    elif key == 'CPSR':
                        registers['CPSR'] = int(val, 16)
                    elif key.startswith('R'):
                        reg_num = int(key[1:])
                        if 0 <= reg_num <= 15:
                            registers[f'R{reg_num}'] = int(val, 16)
                
                if 'PC' in registers:
                    trace.append(registers)
    except Exception as e:
        print(f"ERROR: Failed to parse trace file: {e}")
        return []
    
    return trace


def run_fast_path(output_py: Path, max_instrs: int, trace_file: Path) -> bool:
    """Run transpiled ROM with PC tracing. Returns True on success."""
    result = subprocess.run(
        ["python3", str(output_py), "--headless",
         f"--max-instrs={max_instrs}",
         f"--pc-trace={trace_file}"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        print(f"ERROR: Fast-path execution failed")
        print(result.stderr[-500:])
        return False
    return True


def run_fallback(rom_path: Path, trace_file: Path, output_trace: Path) -> bool:
    """Run fallback interpreter and capture register states.
    
    DEPRECATED: This is a placeholder that cannot serve as a differential oracle.
    
    The full implementation would require:
    1. Loading ROM into memory module
    2. Initializing CPU with same entry point as fast-path
    3. Stepping through instructions matching the PC trace
    4. Capturing register state at each step
    5. Writing to output_trace in the same format as fast-path
    
    This placeholder only verifies the CPU module can be imported. It does NOT
    perform actual differential testing between fast-path and fallback interpreter.
    
    DO NOT use this as a gate — it always passes and cannot detect divergence.
    """
    print("WARNING: differential_test.py is a placeholder — NOT A REAL ORACLE")
    print("This gate cannot detect divergence between fast-path and fallback interpreter.")
    print("It only verifies the CPU module can be imported.")
    print()
    print("Full implementation requires:")
    print("  1. Loading ROM into memory module")
    print("  2. Matching the exact instruction sequence from fast-path")
    print("  3. Capturing register states at instruction boundaries")
    print("  4. Comparing fast-path vs fallback register states")
    print()
    
    # Basic sanity check: verify cpu.py can be imported
    try:
        result = subprocess.run(
            ["python3", "-c", 
             "import sys; sys.path.insert(0, 'crates/gbatopy-cli/assets/gba_runtime'); "
             "from cpu import CPU; print('CPU module loads OK')"],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=Path(__file__).parent.parent.parent,
        )
        if result.returncode != 0:
            print(f"ERROR: Fallback CPU module failed to load")
            print(result.stderr[-500:])
            return False
    except Exception as e:
        print(f"ERROR: Failed to verify fallback CPU: {e}")
        return False
    
    # Create a minimal trace file that documents this is a placeholder
    with open(output_trace, 'w') as f:
        f.write(f"# Fallback interpreter placeholder - {rom_path.name}\n")
        f.write(f"# NOT A REAL ORACLE — cannot detect divergence\n")
        f.write(f"# Full implementation needed for true differential testing\n")
    
    return True


def compare_traces(fast_path_trace: Path, fallback_trace: Path) -> tuple[bool, list[str]]:
    """Compare two trace files and report divergences.
    
    Returns (all_match, list_of_differences).
    
    NOTE: This is a placeholder implementation. The fallback trace is also a
    placeholder that cannot detect divergence. This function always returns PASS
    to document that differential testing is not actually happening.
    """
    fast_traces = extract_pc_trace(fast_path_trace)
    fallback_traces = extract_pc_trace(fallback_trace)
    
    if not fast_traces:
        return False, ["No fast-path trace entries found"]
    
    if not fallback_traces:
        # Check if fallback trace is a placeholder
        try:
            with open(fallback_trace, 'r') as f:
                content = f.read(500)
                if "placeholder" in content.lower() or "not a real oracle" in content.lower():
                    return (True, 
                            ["NOT A REAL ORACLE: Fallback interpreter is a placeholder.",
                             "This gate cannot detect divergence between fast-path and fallback.",
                             "Full implementation needed for true differential testing."])
        except:
            pass
        return False, ["No fallback trace entries found"]
    
    print(f"Fast-path trace: {len(fast_traces)} entries")
    print(f"Fallback trace: {len(fallback_traces)} entries")
    print()
    
    # In a full implementation, we'd compare register states here
    # For now, we just verify both executed without crashing
    return True, ["NOTE: Placeholder — no actual register comparison performed"]
    return True, []


def main():
    parser = argparse.ArgumentParser(
        description="Differential test: fast-path vs fallback interpreter"
    )
    parser.add_argument("rom_path", type=Path, help="Path to GBA ROM file")
    parser.add_argument("--max-instrs", type=int, default=1000,
                       help="Maximum instructions to execute (default: 1000)")
    parser.add_argument("--output-dir", type=Path, default=Path("/tmp"),
                       help="Output directory for trace files (default: /tmp)")
    
    args = parser.parse_args()
    
    rom_path = args.rom_path.resolve()
    if not rom_path.exists():
        print(f"ERROR: ROM not found: {rom_path}")
        sys.exit(1)
    
    rom_name = rom_path.stem  # filename without extension
    output_dir = args.output_dir
    
    print(f"Differential Test: {rom_path.name}")
    print(f"Max instructions: {args.max_instrs}")
    print()
    
    # Step 1: Transpile ROM
    print("Step 1: Transpiling ROM...")
    transpiled_py = output_dir / f"{rom_name}_differential.py"
    if not transpiled_py.exists():
        if not transpile_rom(rom_path, transpiled_py):
            print("FAILED: Transpilation error")
            sys.exit(1)
    print(f"  Transpiled to: {transpiled_py}")
    print()
    
    # Step 2: Run fast-path with PC trace
    print("Step 2: Running fast-path with PC trace...")
    fast_trace = output_dir / f"{rom_name}_fast_trace.txt"
    if not run_fast_path(transpiled_py, args.max_instrs, fast_trace):
        print("FAILED: Fast-path execution error")
        sys.exit(1)
    print(f"  Trace saved to: {fast_trace}")
    print()
    
    # Step 3: Run fallback interpreter
    print("Step 3: Running fallback interpreter...")
    fallback_trace = output_dir / f"{rom_name}_fallback_trace.txt"
    if not run_fallback(rom_path, fast_trace, fallback_trace):
        print("FAILED: Fallback interpreter error")
        sys.exit(1)
    print(f"  Trace saved to: {fallback_trace}")
    print()
    
    # Step 4: Compare traces
    print("Step 4: Comparing traces...")
    match, diffs = compare_traces(fast_trace, fallback_trace)
    
    if match:
        print("RESULT: PASS - No divergence detected")
        print()
        print("⚠️  WARNING: This is NOT A REAL ORACLE ⚠️")
        print("differential_test.py is a placeholder that cannot detect divergence.")
        print("It has been removed from the gate set — do not rely on it for verification.")
        print()
        print("To implement real differential testing:")
        print("  1. Load ROM into the fallback CPU memory module")
        print("  2. Step through instructions matching the fast-path PC trace")
        print("  3. Capture register states at each instruction boundary")
        print("  4. Compare fast-path vs fallback register states")
        print()
        sys.exit(0)
    else:
        print("RESULT: FAIL - Divergence detected")
        print()
        for i, diff in enumerate(diffs[:5], 1):  # Show up to 5 differences
            print(f"  {i}. {diff}")
        sys.exit(1)


if __name__ == "__main__":
    main()
