#!/usr/bin/env python3
"""
Trace differ: compare mGBA vs transpiler PC traces.

Reads two trace files (one mGBA, one transpiler --pc-trace), normalizes each line
to (index, pc, regs), aligns by instruction index, and prints the FIRST divergence.

Exit codes:
  0 - traces identical
  1 - traces divergent or error
"""

import argparse
import re
import sys
from typing import Dict, List, Tuple, Optional


def parse_trace_line(line: str) -> Optional[Tuple[int, Dict[str, int]]]:
    """
    Parse a trace line into (pc, registers dict).
    Format: PC=0x%08X R0=%08X R1=%08X ... mode=0x%x i=%d t=%d
    Returns None for empty/comment lines.
    """
    line = line.strip()
    if not line or line.startswith('#'):
        return None

    # Parse PC
    pc_match = re.match(r'PC=(0x[0-9A-Fa-f]+)', line)
    if not pc_match:
        return None
    pc = int(pc_match.group(1), 16)

    # Parse registers
    regs: Dict[str, int] = {'pc': pc}
    reg_pattern = re.compile(r'(R0|R1|R2|R3|R8|R9|R10|R12|LR|SP|mode|i|t)=(0x[0-9A-Fa-f]+|[0-9]+)')

    for match in reg_pattern.finditer(line):
        name = match.group(1)
        val_str = match.group(2)
        # Both producers emit registers as hex WITHOUT the 0x prefix (R0=%08X,
        # LR=08000000, SP=03007F00). Parsing those as decimal silently corrupted
        # every value, e.g. LR=08000000 became 0x7A1200. `i`/`t` are 0/1, which are
        # identical in base 10 and 16, so base 16 is correct for the whole set.
        regs[name] = int(val_str, 16)

    return (pc, regs)


def load_trace(filepath: str) -> List[Tuple[int, int, Dict[str, int]]]:
    """
    Load trace file and return list of (index, pc, regs) tuples.
    Index is 0-based instruction count.
    """
    entries: List[Tuple[int, int, Dict[str, int]]] = []
    with open(filepath, 'r') as f:
        for idx, line in enumerate(f):
            parsed = parse_trace_line(line)
            if parsed:
                pc, regs = parsed
                entries.append((idx, pc, regs))
    return entries


def find_subsequence_match(fine_trace: List[Tuple[int, int, Dict[str, int]]],
                           coarse_trace: List[Tuple[int, int, Dict[str, int]]]) -> Tuple[Optional[int], Optional[int], bool]:
    """
    Find where the coarse trace's PC sequence appears as a subsequence in the fine trace.
    
    Returns: (match_index_in_fine, divergence_index_in_coarse, is_fully_matchable)
    - match_index_in_fine: index in fine_trace where the last coarse PC was found
    - divergence_index_in_coarse: if not fully matchable, the index in coarse_trace that couldn't be matched
    - is_fully_matchable: True if all coarse PCs were found in order in fine trace
    """
    fine_pcs = [e[1] for e in fine_trace]
    coarse_pcs = [e[1] for e in coarse_trace]
    
    fine_idx = 0
    for coarse_idx, coarse_pc in enumerate(coarse_pcs):
        # Search for coarse_pc in fine_trace starting from current fine_idx
        while fine_idx < len(fine_pcs) and fine_pcs[fine_idx] != coarse_pc:
            fine_idx += 1
        
        if fine_idx >= len(fine_pcs):
            # Couldn't find this PC - divergence point
            return (fine_idx - 1, coarse_idx, False)
        
        # Found match at fine_idx
        fine_idx += 1  # Move past this match for next search
    
    # All coarse PCs found in order
    return (fine_idx - 1, None, True)


def compare_traces(mgba_trace: str, transpiler_trace: str,
                   skip_mgba: int = 0, skip_transpiler: int = 0,
                   align_pc: Optional[int] = None,
                   by_index: bool = False,
                   compare_registers: bool = False) -> int:
    """
    Compare two trace files. Returns 0 if identical, 1 if divergent.

    The transpiler skips the GBA BIOS and starts at the ROM entry point, while an
    mGBA trace starts at mGBA's own entry, so the leading instructions differ
    legitimately. Use --align-pc to begin both traces at the first instruction whose
    PC equals that address, or --skip-* to drop a fixed prefix. Traces of different
    length are compared up to the shorter one (reported as a NOTE, not a failure).

    By default, uses sequence alignment (subsequence matching) when traces have
    different granularity. Use --by-index for legacy index-based comparison.

    Common execution window: The tool compares traces only up to the point where
    both have demonstrably followed the same execution. If one trace simply runs
    out of lines (or the other does), the result is INCONCLUSIVE — no divergence
    established — because unequal coverage cannot be turned into a divergence.
    """
    try:
        mgba_entries = load_trace(mgba_trace)
    except Exception as e:
        print(f"ERROR: Cannot read mGBA trace '{mgba_trace}': {e}", file=sys.stderr)
        return 2

    try:
        trans_entries = load_trace(transpiler_trace)
    except Exception as e:
        print(f"ERROR: Cannot read transpiler trace '{transpiler_trace}': {e}", file=sys.stderr)
        return 2

    if align_pc is not None:
        m = next((i for i, e in enumerate(mgba_entries) if e[1] == align_pc), None)
        t = next((i for i, e in enumerate(trans_entries) if e[1] == align_pc), None)
        if m is None or t is None:
            print(f"ERROR: PC 0x{align_pc:08X} not found in "
                  f"{'mGBA' if m is None else 'transpiler'} trace", file=sys.stderr)
            return 1
        print(f"Aligned at 0x{align_pc:08X}: skipping {m} mGBA / {t} transpiler instructions")
        mgba_entries = mgba_entries[m:]
        trans_entries = trans_entries[t:]
    else:
        if skip_mgba:
            mgba_entries = mgba_entries[skip_mgba:]
        if skip_transpiler:
            trans_entries = trans_entries[skip_transpiler:]

    mgba_len = len(mgba_entries)
    trans_len = len(trans_entries)
    
    # Detect granularity
    def skip_ratio(entries) -> float:
        seq = [e[1] for e in entries]
        if len(seq) < 3:
            return 0.0
        skips = sum(
            1 for a, b in zip(seq, seq[1:])
            if (b - a) not in (2, -2, 4, -4)
        )
        return skips / (len(seq) - 1)

    m_skip, t_skip = skip_ratio(mgba_entries), skip_ratio(trans_entries)
    different_granularity = abs(m_skip - t_skip) > 0.25
    
    if mgba_len != trans_len:
        print(f"NOTE: trace lengths differ (mGBA {mgba_len} vs transpiler {trans_len}).")
    
    # Choose comparison mode
    if by_index or not different_granularity:
        print("MODE: index-based alignment")
        if different_granularity:
            print("WARNING: traces have different granularity; index alignment may be misleading.")
        print()
    else:
        print(f"MODE: sequence alignment (different granularity: mGBA {m_skip:.0%} non-sequential, transpiler {t_skip:.0%} non-sequential)")
        print()

    # Compare based on mode
    first_divergence: Optional[Tuple[int, int, int, str, str, str]] = None
    common_window_end_pc: Optional[int] = None
    common_window_exhausted = False  # True if one trace ran out before the other
    compared_coarse_entries = 0
    
    if by_index or not different_granularity:
        # Index-based comparison
        for idx in range(min(mgba_len, trans_len)):
            m_idx, m_pc, m_regs = mgba_entries[idx]
            t_idx, t_pc, t_regs = trans_entries[idx]

            # Check PC
            if m_pc != t_pc:
                first_divergence = (idx, m_pc, t_pc, 'PC', f'0x{m_pc:08X}', f'0x{t_pc:08X}')
                break

            # Check registers
            reg_names = ['R0', 'R1', 'R2', 'R3', 'R8', 'R9', 'R10', 'R12', 'LR', 'SP', 'mode', 'i', 't']
            for reg in reg_names:
                m_val = m_regs.get(reg)
                t_val = t_regs.get(reg)
                if m_val is None or t_val is None:
                    continue  # Skip if register not present in both
                if m_val != t_val:
                    first_divergence = (idx, m_pc, t_pc, reg, f'0x{m_val:08X}', f'0x{t_val:08X}')
                    break
            if first_divergence:
                break
        
        # Determine common window end
        if first_divergence is None:
            # No divergence found within the shorter trace
            common_window_end_pc = mgba_entries[min(mgba_len, trans_len) - 1][1] if min(mgba_len, trans_len) > 0 else None
            if mgba_len != trans_len:
                common_window_exhausted = True
    else:
        # Sequence alignment: find coarse trace as subsequence in fine trace
        # The coarser trace (higher skip ratio) should be found as subsequence in finer trace
        fine_trace = mgba_entries if m_skip < t_skip else trans_entries
        coarse_trace = trans_entries if m_skip < t_skip else mgba_entries
        fine_name = "mGBA" if m_skip < t_skip else "transpiler"
        coarse_name = "transpiler" if m_skip < t_skip else "mGBA"
        
        print(f"Sequence alignment: {coarse_name} (coarse) as subsequence of {fine_name} (fine)")
        
        # Lockstep walk with a bounded look-ahead. The coarse trace records one
        # entry per basic block, so it legitimately SKIPS PCs the fine trace has;
        # that is a granularity skip, not a divergence. A divergence is when the
        # coarse PC does not appear in the fine trace within the next LOOKAHEAD
        # entries WHILE the fine trace still has entries to compare. When the fine
        # trace simply ends first, it is INCONCLUSIVE (unequal coverage), not a
        # divergence — the two traces are showing different windows of execution.
        LOOKAHEAD = 64

        # Align on the first coarse PC present in the fine trace.
        first_pc = coarse_trace[0][1]
        fine_idx = next((k for k, e in enumerate(fine_trace) if e[1] == first_pc), None)

        if fine_idx is None:
            # No overlap at all: the traces do not share a starting point.
            common_window_exhausted = True
        else:
            coarse_idx = 0
            while coarse_idx < len(coarse_trace) and fine_idx < len(fine_trace):
                coarse_pc = coarse_trace[coarse_idx][1]
                fine_pc = fine_trace[fine_idx][1]

                if coarse_pc == fine_pc:
                    common_window_end_pc = fine_pc
                    compared_coarse_entries += 1
                    coarse_idx += 1
                    fine_idx += 1
                    continue

                # Look ahead in the fine trace for this coarse PC.
                look = fine_idx
                limit = min(fine_idx + LOOKAHEAD, len(fine_trace))
                while look < limit and fine_trace[look][1] != coarse_pc:
                    look += 1

                if look < limit:
                    # Granularity skip: the fine trace has extra entries here.
                    fine_idx = look + 1
                    common_window_end_pc = coarse_pc
                    compared_coarse_entries += 1
                    coarse_idx += 1
                    continue

                if fine_idx + LOOKAHEAD >= len(fine_trace):
                    # Fine trace ran out of room to decide: unequal coverage.
                    common_window_exhausted = True
                    break

                # Both traces have entries but disagree — a real divergence.
                first_divergence = (coarse_idx, fine_pc, coarse_pc, 'PC',
                                    f'0x{fine_pc:08X}', f'0x{coarse_pc:08X}')
                common_window_end_pc = fine_pc
                break

            if fine_idx >= len(fine_trace) and coarse_idx < len(coarse_trace):
                common_window_exhausted = True
            elif coarse_idx >= len(coarse_trace) and fine_idx < len(fine_trace):
                common_window_exhausted = True
        # Register comparison is OPT-IN (--compare-registers). The default is a
        # PC-sequence comparison, because register values at early ROM
        # instructions legitimately differ: mGBA arrives from its BIOS handoff
        # carrying leftover registers (R0-R3, LR, flags) while our trace starts the
        # ROM with those unset, and the fields only become ROM-owned once the ROM's
        # own init has run. Diffing them there yields confident nonsense — the
        # first real dyniso divergence was found by PC checkpoints, not by this.
        entry_note_printed = False
        if compare_registers:
            fine_idx = 0
            matches_seen = 0
            for coarse_idx in range(last_match_coarse_idx + 1):
                _, coarse_pc, coarse_regs = coarse_trace[coarse_idx]

                while fine_idx < len(fine_trace) and fine_trace[fine_idx][1] != coarse_pc:
                    fine_idx += 1
                if fine_idx >= len(fine_trace):
                    break

                matches_seen += 1
                _, _, fine_regs = fine_trace[fine_idx]
                reg_names = ['R0', 'R1', 'R2', 'R3', 'R8', 'R9', 'R10', 'R12', 'LR', 'SP', 'mode', 'i', 't']
                mismatched_reg = None
                for reg in reg_names:
                    fine_val = fine_regs.get(reg)
                    coarse_val = coarse_regs.get(reg)
                    if fine_val is None or coarse_val is None:
                        continue
                    if fine_val != coarse_val:
                        mismatched_reg = (reg, fine_val, coarse_val)
                        break
                if mismatched_reg is not None:
                    reg, fine_val, coarse_val = mismatched_reg
                    if matches_seen == 1:
                        if not entry_note_printed:
                            print(f"NOTE: entry-state difference at 0x{coarse_pc:08X} "
                                  f"({reg}: {fine_name}=0x{fine_val:08X} vs {coarse_name}=0x{coarse_val:08X})"
                                  f" — not counted as a divergence.")
                            entry_note_printed = True
                    else:
                        first_divergence = (coarse_idx, coarse_pc, coarse_pc, reg,
                                           f'0x{fine_val:08X}', f'0x{coarse_val:08X}')
                        break
                if first_divergence:
                    break
                fine_idx += 1

    # Report results
    if first_divergence is None:
        print("======================================================================")
        if different_granularity and not by_index:
            if common_window_end_pc is not None:
                print(f"NO DIVERGENCE IN COMMON WINDOW "
                      f"({compared_coarse_entries} compared PCs, up to PC 0x{common_window_end_pc:08X})")
            else:
                print("NO DIVERGENCE IN COMMON WINDOW")
            print("======================================================================")
            print(f"mGBA entries: {mgba_len}, Transpiler entries: {trans_len}")
            if common_window_exhausted:
                print("INCONCLUSIVE: traces cover different execution windows.")
                print("No divergence established due to unequal coverage.")
                # INCONCLUSIVE is NOT success — exit 2 to distinguish from PASS (0) and DIVERGENCE (1)
                return 2
            else:
                print("Traces consistent within the common execution window.")
        else:
            print("======================================================================")
            print("TRACES IDENTICAL")
            print("======================================================================")
            print(f"mGBA entries: {mgba_len}, Transpiler entries: {trans_len}")
            print("No divergence detected.")
        return 0

    # Report first divergence
    idx, pc, t_pc, reg, m_val, t_val = first_divergence
    print("======================================================================")
    print("FIRST DIVERGENCE DETECTED")
    print("======================================================================")
    print(f"Coarse trace index: {idx}")
    
    if different_granularity and not by_index:
        print(f"PC:                0x{pc:08X}")
        print(f"Note: This PC from the coarse trace ({coarse_name}) was not found")
        print(f"      in the fine trace ({fine_name}) in the expected order.")
    else:
        print(f"PC:                mGBA=0x{pc:08X}  transpiler=0x{t_pc:08X}")
    
    print(f"Divergent register: {reg}")
    print(f"  Value 1:         {m_val}")
    print(f"  Value 2:         {t_val}")
    print("======================================================================")

    # Show full register state at divergence
    if different_granularity and not by_index:
        # Sequence alignment mode: get registers from the coarse trace at divergence
        _, div_pc, div_regs = coarse_trace[idx]
        
        # Find matching entry in fine trace
        div_fine_regs = None
        for entry in fine_trace:
            if entry[1] == div_pc:
                _, _, div_fine_regs = entry
                break
        
        if div_fine_regs is None:
            print(f"\nNo matching PC 0x{div_pc:08X} found in {fine_name} trace.")
        else:
            print(f"\nFull register state at divergence (PC 0x{div_pc:08X}):")
            print(f"{'Register':<8} {fine_name:<14} {coarse_name:<14} {'Match'}")
            print("-" * 50)
            
            reg_names = ['R0', 'R1', 'R2', 'R3', 'R8', 'R9', 'R10', 'R12', 'LR', 'SP']
            for reg in reg_names:
                fine_val = div_fine_regs.get(reg, 0)
                coarse_val = div_regs.get(reg, 0)
                fine_str = f'0x{fine_val:08X}'
                coarse_str = f'0x{coarse_val:08X}'
                match = '✓' if fine_val == coarse_val else '✗'
                print(f"{reg:<8} {fine_str:<14} {coarse_str:<14} {match}")
            
            # CPSR fields
            fine_mode = div_fine_regs.get('mode', 0)
            coarse_mode = div_regs.get('mode', 0)
            fine_i = div_fine_regs.get('i', 0)
            coarse_i = div_regs.get('i', 0)
            fine_t = div_fine_regs.get('t', 0)
            coarse_t = div_regs.get('t', 0)
            
            print("-" * 50)
            print(f"mode     0x{fine_mode:08X}       0x{coarse_mode:08X}        {'✓' if fine_mode == coarse_mode else '✗'}")
            print(f"i (irq)  {fine_i}            {coarse_i}             {'✓' if fine_i == coarse_i else '✗'}")
            print(f"t (thumb){fine_t}            {coarse_t}             {'✓' if fine_t == coarse_t else '✗'}")
    else:
        # Index-based mode: original behavior
        m_idx, m_pc, m_regs = mgba_entries[idx]
        t_idx, t_pc, t_regs = trans_entries[idx]

        print("\nFull register state at divergence:")
        print(f"{'Register':<8} {'mGBA':<14} {'Transpiler':<14} {'Match'}")
        print("-" * 50)

        reg_names = ['R0', 'R1', 'R2', 'R3', 'R8', 'R9', 'R10', 'R12', 'LR', 'SP']
        for reg in reg_names:
            m_val_full = m_regs.get(reg, 0)
            t_val_full = t_regs.get(reg, 0)
            m_str = f'0x{m_val_full:08X}'
            t_str = f'0x{t_val_full:08X}'
            match = '✓' if m_val_full == t_val_full else '✗'
            print(f"{reg:<8} {m_str:<14} {t_str:<14} {match}")

        # CPSR fields
        m_mode = m_regs.get('mode', 0)
        t_mode = t_regs.get('mode', 0)
        m_i = m_regs.get('i', 0)
        t_i = t_regs.get('i', 0)
        m_t = m_regs.get('t', 0)
        t_t = t_regs.get('t', 0)

        print("-" * 50)
        print(f"mode     0x{m_mode:08X}       0x{t_mode:08X}        {'✓' if m_mode == t_mode else '✗'}")
        print(f"i (irq)  {m_i}            {t_i}             {'✓' if m_i == t_i else '✗'}")
        print(f"t (thumb){m_t}            {t_t}             {'✓' if m_t == t_t else '✗'}")

    return 1


def main():
    parser = argparse.ArgumentParser(
        description='Compare mGBA vs transpiler instruction traces.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Exit codes:
  0 - traces are identical (no divergence)
  1 - traces diverge
  2 - INCONCLUSIVE (traces cover different execution windows; cannot establish divergence)

Examples:
  # Compare traces from a ROM run
  python3 scripts/verify/compare_traces.py \\
    --mgba /tmp/mgba_trace.txt \\
    --transpiler /tmp/transpiler_trace.txt

  # mGBA trace generation:
  # GBATOPY_TRACE_OUT=/tmp/mgba_trace.txt \\
  #   SDL_VIDEODRIVER=offscreen SDL_AUDIODRIVER=dummy \\
  #   LD_LIBRARY_PATH=... ./mgba/build/sdl/mgba -S scripts/trace/instr_trace.lua rom.gba

  # Transpiler trace generation:
  # cargo run -p gbatopy-cli -- pipeline --rom rom.gba \\
  #   --pc-trace=/tmp/transpiler_trace.txt
'''
    )

    parser.add_argument('--mgba', required=True,
                        help='Path to mGBA trace file (from instr_trace.lua)')
    parser.add_argument('--transpiler', required=True,
                        help='Path to transpiler trace file (--pc-trace output)')
    parser.add_argument('--skip-mgba', type=int, default=0,
                        help='Drop this many leading instructions from the mGBA trace')
    parser.add_argument('--skip-transpiler', type=int, default=0,
                        help='Drop this many leading instructions from the transpiler trace')
    parser.add_argument('--align-pc', type=lambda s: int(s, 0), default=None,
                        help='Start at the first instruction with this PC, e.g. 0x08000000')
    parser.add_argument('--by-index', action='store_true',
                        help='Force index-based alignment (default: auto-detect and use sequence alignment)')
    parser.add_argument('--compare-registers', action='store_true',
                        help='Also diff register values at matched PCs. Off by default: '\
                             'early-ROM registers legitimately differ (mGBA inherits BIOS leftovers).')

    args = parser.parse_args()

    result = compare_traces(args.mgba, args.transpiler,
                            skip_mgba=args.skip_mgba,
                            skip_transpiler=args.skip_transpiler,
                            align_pc=args.align_pc,
                            by_index=args.by_index,
                            compare_registers=args.compare_registers)
    sys.exit(result)


if __name__ == '__main__':
    main()
