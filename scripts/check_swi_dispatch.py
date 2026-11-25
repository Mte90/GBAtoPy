#!/usr/bin/env python3
"""SWI dispatch consistency checker.

Audits SWI handler numbers across three dispatch tables:
- cpu.py fast-path _swi_handler
- arm7tdmi.py fallback SWI handler
- game_loop.py template SWI handler

Reports inconsistencies per runtime invariant #7 (single-source SWI dispatch).
Exit 0 if consistent, exit 1 if not.
"""
import re
import sys
from pathlib import Path

SWI_NAMES = {
    0x00: "SoftReset", 0x01: "RegisterRamReset", 0x02: "Halt",
    0x03: "Stop", 0x04: "IntrWait", 0x05: "VBlankIntrWait",
    0x06: "Div", 0x07: "DivArm", 0x08: "Sqrt", 0x09: "ArcTan2",
    0x0A: "ArcTan", 0x0B: "CpuSet", 0x0C: "CpuFastSet",
    0x0D: "GetBiosCheckSum", 0x0E: "BgAffineSet", 0x0F: "ObjAffineSet",
    0x10: "BitUnPack", 0x11: "LZ77UnCompW8bit", 0x12: "LZ77UnCompW16bit",
    0x13: "HuffUnComp", 0x14: "UnCompW16bit", 0x15: "RLUnCompW8bit",
    0x16: "RLUnCompW16bit", 0x17: "BitUnPack2", 0x18: "Diff16bitUnFilter",
    0x19: "SoundDriverInit", 0x1A: "SoundDriverMode", 0x1B: "SoundDriverMain",
    0x1C: "SoundDriverVSync", 0x1D: "SoundChannelClear", 0x1E: "MidiKey2Freq",
    0x1F: "SoundVariableSet", 0x28: "SoundDriverVSyncOff",
}


def extract_swi_numbers(filepath: Path) -> dict[int, str]:
    """Extract SWI handler numbers and labels from a Python source file."""
    if not filepath.exists():
        return {}
    content = filepath.read_text()
    pattern = r'(?:elif|if)\s+(?:num|swi_num)\s*==\s*(0x[0-9A-Fa-f]+)\s*:.*?(?:#\s*(\S+))?'
    result = {}
    for match in re.finditer(pattern, content):
        swi_num = int(match.group(1), 16)
        label = match.group(2) if match.group(2) else "UNLABELED"
        result[swi_num] = label
    return result


def main() -> int:
    base = Path(__file__).resolve().parent.parent
    files = {
        "cpu.py (fast-path)": base / "crates/gbatopy-cli/assets/gba_runtime/cpu.py",
        "arm7tdmi.py (fallback)": base / "crates/gbatopy-cli/assets/gba_runtime/arm7tdmi.py",
        "game_loop.py (template)": base / "crates/gbatopy-cli/assets/templates/game_loop.py",
    }

    handlers = {name: extract_swi_numbers(path) for name, path in files.items()}
    all_swis = set()
    for nums in handlers.values():
        all_swis.update(nums.keys())

    print("=" * 70)
    print("SWI Dispatch Consistency Checker (invariant #7)")
    print("=" * 70)

    has_errors = False
    for swi_num in sorted(all_swis):
        canonical = SWI_NAMES.get(swi_num, f"Unknown_0x{swi_num:X}")
        missing = [name for name in files if swi_num not in handlers[name]]
        if missing:
            has_errors = True
            print(f"\n❌ SWI 0x{swi_num:02X} ({canonical})")
            for name in files:
                label = handlers[name].get(swi_num)
                status = f"✅ {label}" if label else "❌ MISSING"
                print(f"   {name}: {status}")

    print("\n" + "=" * 70)
    if has_errors:
        print("❌ Inconsistencies found. Fix missing handlers to satisfy invariant #7.")
        return 1
    print(f"✅ All {len(all_swis)} SWI handlers consistent across all three dispatch tables.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
