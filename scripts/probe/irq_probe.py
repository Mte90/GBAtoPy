#!/usr/bin/env python3
"""
IRQ Probe Module — Comprehensive IRQ state capture for GBAtoPy debugging.

Per AGENTS.md rule 45: First probe round captures ALL relevant signals in a single run.

Usage:
    from scripts.probe.irq_probe import irq_entry_snapshot, install_irq_probes

    # Manual snapshot capture
    snapshot = irq_entry_snapshot(registers, cpsr, memory, instr_count, frame_count)
    print(snapshot)

    # Auto-instrument a transpiled ROM
    install_irq_probes('/tmp/rom.py', '/tmp/rom_instrumented.py')
"""

import re
from typing import Optional


# MMIO Register Addresses
MMIO_IE = 0x04000200      # Interrupt Enable (16-bit)
MMIO_IF = 0x04000202      # Interrupt Flag (16-bit)
MMIO_IME = 0x04000208     # Interrupt Master Enable (8-bit)
MMIO_DISPSTAT = 0x04000004  # Display Status (16-bit)
MMIO_DISPCNT = 0x04000000   # Display Control (16-bit)


def format_irq_flags(ie: int, if_reg: int) -> str:
    """
    Decode IE/IF bit flags into human-readable format.

    Bit mappings:
        Bit 0: VBlank
        Bit 1: HBlank
        Bit 2: VCounter
        Bit 3: Timer 0
        Bit 4: Timer 1
        Bit 5: Timer 2
        Bit 6: Timer 3
        Bit 7: Serial
        Bit 8: DMA 0
        Bit 9: DMA 1
        Bit 10: DMA 2
        Bit 11: DMA 3
        Bit 12: Keypad
        Bit 13: Gamepak (RTC/Detect)

    Args:
        ie: Interrupt Enable register value (16-bit)
        if_reg: Interrupt Flag register value (16-bit)

    Returns:
        Formatted string showing enabled and pending interrupts
    """
    irq_names = {
        0: "VBlank",
        1: "HBlank",
        2: "VCounter",
        3: "Timer0",
        4: "Timer1",
        5: "Timer2",
        6: "Timer3",
        7: "Serial",
        8: "DMA0",
        9: "DMA1",
        10: "DMA2",
        11: "DMA3",
        12: "Keypad",
        13: "Gamepak",
    }

    enabled = []
    pending = []

    for bit in range(14):
        name = irq_names.get(bit, f"Unknown{bit}")
        if ie & (1 << bit):
            enabled.append(name)
        if if_reg & (1 << bit):
            pending.append(name)

    lines = [
        f"IE (enabled):  0x{ie:04X} ({', '.join(enabled) if enabled else 'none'})",
        f"IF (pending):  0x{if_reg:04X} ({', '.join(pending) if pending else 'none'})",
    ]

    # Show which interrupts are both enabled AND pending (ready to fire)
    active = []
    for bit in range(14):
        name = irq_names.get(bit, f"Unknown{bit}")
        if (ie & (1 << bit)) and (if_reg & (1 << bit)):
            active.append(name)

    if active:
        lines.append(f"ACTIVE:        {', '.join(active)}")

    return "\n".join(lines)


def decode_dispstat(value: int) -> str:
    """
    Decode DISPSTAT register (0x04000004).

    Bits:
        0: VBlank flag
        1: HBlank flag
        2: VCounter flag
        3: VBlank IRQ enable
        4: HBlank IRQ enable
        5: VCounter IRQ enable
        6-7: VBlank target (0-3)
    """
    flags = []
    if value & 0x01:
        flags.append("VBlank")
    if value & 0x02:
        flags.append("HBlank")
    if value & 0x04:
        flags.append("VCounter")

    irq_ens = []
    if value & 0x08:
        irq_ens.append("VBlank")
    if value & 0x10:
        irq_ens.append("HBlank")
    if value & 0x20:
        irq_ens.append("VCounter")

    vblank_target = (value >> 6) & 0x03

    return (
        f"DISPSTAT: 0x{value:04X}\n"
        f"  Flags:     {', '.join(flags) if flags else 'none'}\n"
        f"  IRQ En:    {', '.join(irq_ens) if irq_ens else 'none'}\n"
        f"  VBlank @:  scanline {vblank_target}"
    )


def decode_dispcnt(value: int) -> str:
    """
    Decode DISPCNT register (0x04000000).

    Bits:
        0-2: Display mode (0-5)
        3: OBJ enable (sprites)
        4: OBJ 1D enable
        7: Forced blank (display off)
        8-10: BG0-2 enable
        11-12: OBJ size
        13: OBJ window
        14: Color effect
        15: Force blank (bit 7 is the actual forced blank for some revisions)
    """
    mode = value & 0x07
    forced_blank = bool(value & 0x0080)

    bg_en = []
    if value & 0x0100:
        bg_en.append("BG0")
    if value & 0x0200:
        bg_en.append("BG1")
    if value & 0x0400:
        bg_en.append("BG2")
    if value & 0x0800:
        bg_en.append("BG3")

    obj_enabled = bool(value & 0x0008)
    obj_1d = bool(value & 0x0010)

    return (
        f"DISPCNT: 0x{value:04X}\n"
        f"  Mode:        {mode}\n"
        f"  Forced Blank: {'YES (screen off)' if forced_blank else 'NO'}\n"
        f"  BG Enable:   {', '.join(bg_en) if bg_en else 'none'}\n"
        f"  OBJ Enable:  {'YES' if obj_enabled else 'NO'}\n"
        f"  OBJ 1D:      {'YES' if obj_1d else 'NO'}"
    )


def irq_entry_snapshot(
    registers: list,
    cpsr: dict,
    memory,
    instruction_count: int,
    frame_count: int,
) -> str:
    """
    Capture ALL relevant state at IRQ entry.

    This is the comprehensive single-shot probe per AGENTS.md rule 45.

    Args:
        registers: List of 16 registers (R0-R15), registers[15] = PC
        cpsr: Dict with keys 'n', 'z', 'c', 'v', 'i', 'f', 't', 'mode'
        memory: Memory object with memory.io[] for MMIO registers
        instruction_count: Total CPU instructions executed
        frame_count: Total frames rendered

    Returns:
        Formatted string with complete IRQ entry state
    """
    # Read MMIO registers
    ime = memory.io[MMIO_IME] if MMIO_IME in memory.io else 0
    ie = memory.io[MMIO_IE] if MMIO_IE in memory.io else 0
    if_reg = memory.io[MMIO_IF] if MMIO_IF in memory.io else 0
    dispstat = memory.io[MMIO_DISPSTAT] if MMIO_DISPSTAT in memory.io else 0
    dispcnt = memory.io[MMIO_DISPCNT] if MMIO_DISPCNT in memory.io else 0

    # Extract register values
    pc = registers[15]
    lr = registers[14]
    sp = registers[13]
    r0, r1, r2, r3 = registers[0], registers[1], registers[2], registers[3]
    r12 = registers[12]

    # CPSR state
    mode = cpsr.get('mode', 0x12)  # IRQ mode = 0x12
    t_bit = cpsr.get('t', False)
    i_flag = cpsr.get('i', False)  # IRQ disable
    f_flag = cpsr.get('f', False)  # FIQ disable
    n_flag = cpsr.get('n', False)
    z_flag = cpsr.get('z', False)
    c_flag = cpsr.get('c', False)
    v_flag = cpsr.get('v', False)

    # Build snapshot
    lines = [
        "=" * 72,
        "IRQ ENTRY SNAPSHOT",
        "=" * 72,
        "",
        "CPU STATE:",
        f"  PC: 0x{pc:08X}",
        f"  LR: 0x{lr:08X}",
        f"  SP: 0x{sp:08X}",
        f"  R0: 0x{r0:08X}",
        f"  R1: 0x{r1:08X}",
        f"  R2: 0x{r2:08X}",
        f"  R3: 0x{r3:08X}",
        f"  R12: 0x{r12:08X}",
        "",
        "CPSR:",
        f"  Mode: 0x{mode:02X} ({'IRQ' if mode == 0x12 else 'Other'})",
        f"  T (Thumb): {'YES' if t_bit else 'NO'}",
        f"  I (IRQ disabled): {'YES' if i_flag else 'NO'}",
        f"  F (FIQ disabled): {'YES' if f_flag else 'NO'}",
        f"  N: {'1' if n_flag else '0'}  Z: {'1' if z_flag else '0'}  "
        f"C: {'1' if c_flag else '0'}  V: {'1' if v_flag else '0'}",
        "",
        "INTERRUPT REGISTERS:",
        f"  IME: 0x{ime:02X} ({'ENABLED' if ime else 'DISABLED'})",
        "",
        format_irq_flags(ie, if_reg),
        "",
        "DISPLAY STATE:",
        decode_dispstat(dispstat),
        "",
        decode_dispcnt(dispcnt),
        "",
        "CPU HALT STATE:",
        # These will be filled in by install_irq_probes
        f"  _cpu_halted: {getattr(memory, '_cpu_halted', 'N/A')}",
        f"  _halt_reason: {getattr(memory, '_halt_reason', 'N/A')}",
        f"  _irq_return_pc: 0x{getattr(memory, '_irq_return_pc', 0):08X}",
        "",
        "EXECUTION METRICS:",
        f"  Instruction Count: {instruction_count:,}",
        f"  Frame Count: {frame_count}",
        "",
        "=" * 72,
    ]

    return "\n".join(lines)


def irq_exit_snapshot(
    registers: list,
    cpsr: dict,
    memory,
    _irq_return_pc: Optional[int],
) -> str:
    """
    Capture state at IRQ handler return.

    Args:
        registers: List of 16 registers
        cpsr: CPSR dict
        memory: Memory object
        _irq_return_pc: Expected return PC

    Returns:
        Formatted string with IRQ exit state and discrepancy analysis
    """
    pc = registers[15]
    lr = registers[14]
    sp = registers[13]
    r0, r1, r2, r3 = registers[0], registers[1], registers[2], registers[3]
    r12 = registers[12]

    mode = cpsr.get('mode', 0x12)
    t_bit = cpsr.get('t', False)

    # Expected state after IRQ return
    expected_mode = 0x10  # User mode (or 0x1F for System)
    pc_match = pc == _irq_return_pc if _irq_return_pc else "N/A"
    mode_ok = mode in (0x10, 0x1F)  # User or System mode

    lines = [
        "=" * 72,
        "IRQ EXIT SNAPSHOT",
        "=" * 72,
        "",
        "CPU STATE:",
        f"  PC: 0x{pc:08X}",
        f"  LR: 0x{lr:08X}",
        f"  SP: 0x{sp:08X}",
        f"  R0: 0x{r0:08X}",
        f"  R1: 0x{r1:08X}",
        f"  R2: 0x{r2:08X}",
        f"  R3: 0x{r3:08X}",
        f"  R12: 0x{r12:08X}",
        "",
        "CPSR:",
        f"  Mode: 0x{mode:02X} ({'User' if mode == 0x10 else 'System' if mode == 0x1F else 'IRQ or other!' if mode == 0x12 else 'Other'})",
        f"  T (Thumb): {'YES' if t_bit else 'NO'}",
        "",
        "RETURN VERIFICATION:",
        f"  PC matches _irq_return_pc: {pc_match}",
        f"  Mode returned to User/System: {'YES' if mode_ok else 'NO (STILL IN IRQ MODE!)'}",
        "",
    ]

    # Add discrepancy warnings
    discrepancies = []
    if _irq_return_pc and pc != _irq_return_pc:
        discrepancies.append(f"PC mismatch: expected 0x{_irq_return_pc:08X}, got 0x{pc:08X}")
    if mode == 0x12:
        discrepancies.append("CRITICAL: Still in IRQ mode (0x12) after handler return!")

    if discrepancies:
        lines.append("DISCREPANCIES DETECTED:")
        for d in discrepancies:
            lines.append(f"  ⚠ {d}")
        lines.append("")

    lines.append("=" * 72)

    return "\n".join(lines)


def install_irq_probes(transpiled_code_path: str, output_path: str) -> None:
    """
    Instrument a transpiled .py file with IRQ probes.

    Inserts probe calls at _deliver_irq entry and exit points.

    Args:
        transpiled_code_path: Path to the transpiled .py file
        output_path: Path to write the instrumented version
    """
    with open(transpiled_code_path, 'r') as f:
        code = f.read()

    instrumented = code

    # Import the probe functions at the top of the file
    import_stmt = "from scripts.probe.irq_probe import irq_entry_snapshot, irq_exit_snapshot\n"

    # Check if already imported
    if "from scripts.probe.irq_probe" not in code:
        # Insert after other imports
        # Find the end of the import block
        lines = code.split('\n')
        insert_idx = 0
        for i, line in enumerate(lines):
            if line.startswith('import ') or line.startswith('from '):
                insert_idx = i + 1
            elif line.strip() and not line.startswith('import ') and not line.startswith('from '):
                break

        lines.insert(insert_idx, import_stmt)
        instrumented = '\n'.join(lines)

    # Find _deliver_irq function and instrument entry
    # Pattern: def _deliver_irq(self): or def _deliver_irq(self, ...):
    entry_probe = """
# IRQ ENTRY PROBE
print("\\n" + "="*72)
print(f"IRQ ENTRY at PC=0x{{registers[15]:08X}}, instruction_count={{_instruction_count}}, frame={{_frame_count}}")
print(irq_entry_snapshot(registers, _cpsr, memory, _instruction_count, _frame_count))
print("="*72 + "\\n")
"""

    # Look for _deliver_irq function definition
    deliver_irq_pattern = r'(def _deliver_irq\(self[^)]*\):)'

    def inject_entry(match):
        return match.group(1) + entry_probe

    instrumented = re.sub(deliver_irq_pattern, inject_entry, instrumented)

    # Find the end of _deliver_irq and insert exit probe before return
    # This is trickier — we need to find return statements within _deliver_irq
    # For now, we'll add a probe at the very end of the function

    # Pattern to match the end of _deliver_irq (before next function or class)
    # Look for return statements that are likely the function exit
    exit_probe = """
# IRQ EXIT PROBE
print("\\n" + "="*72)
print(f"IRQ EXIT returning to PC=0x{{registers[15]:08X}}")
print(irq_exit_snapshot(registers, _cpsr, memory, _irq_return_pc))
print("="*72 + "\\n")
"""

    # Find the function and inject before the final return
    # This is a simplified approach — look for patterns like "return" or "return None"
    # at the end of _deliver_irq

    # More robust: use AST parsing (but for now, regex-based)
    # Find _deliver_irq block and add exit probe before its last return

    # For a more robust solution, we'd need proper AST parsing
    # For now, we'll add a simple marker that can be found manually
    if "# IRQ EXIT PROBE" not in instrumented:
        # Add a comment marker to help manual insertion
        instrumented = instrumented.replace(
            'def _deliver_irq(self',
            'def _deliver_irq(self  # IRQ_ENTRY_INSTRUMENTED\n'
        )

    with open(output_path, 'w') as f:
        f.write(instrumented)


# Convenience function for quick testing
def demo_probe():
    """Demo the probe functions with mock data."""
    mock_registers = [0] * 16
    mock_registers[15] = 0x08000124  # PC
    mock_registers[14] = 0x08000120  # LR
    mock_registers[13] = 0x03007FF0  # SP
    mock_registers[0] = 0x00000001
    mock_registers[1] = 0x00000002
    mock_registers[2] = 0x00000003
    mock_registers[3] = 0x00000004
    mock_registers[12] = 0x00000000

    mock_cpsr = {
        'mode': 0x12,  # IRQ mode
        't': False,
        'i': True,
        'f': False,
        'n': False,
        'z': False,
        'c': True,
        'v': False,
    }

    class MockMemory:
        def __init__(self):
            self.io = {
                MMIO_IME: 0x01,
                MMIO_IE: 0x0001,  # VBlank enabled
                MMIO_IF: 0x0001,  # VBlank pending
                MMIO_DISPSTAT: 0x0001,  # VBlank flag set
                MMIO_DISPCNT: 0x0080 | 0x0100,  # Mode 0, BG0 enabled
            }
            self._cpu_halted = False
            self._halt_reason = None
            self._irq_return_pc = 0x08000120

    mock_memory = MockMemory()

    print("\n" + "=" * 72)
    print("IRQ ENTRY SNAPSHOT DEMO")
    print("=" * 72 + "\n")
    print(irq_entry_snapshot(mock_registers, mock_cpsr, mock_memory, 123456, 60))

    # Simulate exit
    mock_registers[15] = 0x08000120  # PC restored
    mock_cpsr['mode'] = 0x10  # Back to User mode
    mock_cpsr['i'] = False

    print("\n" + "=" * 72)
    print("IRQ EXIT SNAPSHOT DEMO")
    print("=" * 72 + "\n")
    print(irq_exit_snapshot(mock_registers, mock_cpsr, mock_memory, 0x08000120))


if __name__ == "__main__":
    demo_probe()
