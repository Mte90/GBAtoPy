#!/usr/bin/env python3
"""
state_dump.py - Comprehensive GBA state dump hook for GBAtoPy transpiled games.

Usage:
    Run transpiled game with: --hook-file scripts/debug/state_dump.py

Environment variables:
    STATE_DUMP_ENABLED=0       - Disable dump (silent mode)
    STATE_DUMP_FRAME=N         - Dump at frame N (default: None, dump only at exit)
    STATE_DUMP_EXIT=1          - Dump at exit (default: 1)

IMPORTANT: The transpiled game must be modified to pass globals to setup_hooks.
Modify the hook loading code in the transpiled output:
    OLD: hook_module.setup_hooks(hook_manager)
    NEW: hook_module.setup_hooks(hook_manager, **globals())

Alternatively, use a wrapper script:
    python3 -c "import sys; sys.path.insert(0, 'scripts/debug'); from state_dump import setup_hooks; setup_hooks(hook_manager, **globals())"

Output format:
    Single block containing:
    - CPSR: mode, I, F, T flags and N/Z/C/V condition flags
    - R0-R15: all general-purpose registers
    - DISPCNT, DISPSTAT, VCOUNT: display control registers
    - IE, IF, IME: interrupt enable/pending/mask registers
    - WAITCNT: waitstate control
    - Palette non-zero word count
    - VRAM non-zero word count
    - OAM non-zero word count
    - DMA0-3: SAD (source), DAD (dest), CNT_L (count), CNT_H (control)

Example output:
    === GBA STATE DUMP ===
    CPSR: mode=0x1F (SYS), I=0, F=0, T=0, N=0, Z=0, C=1, V=0
    R0=0x00000000 R1=0x00000000 R2=0x00000000 R3=0x00000000
    R4=0x00000000 R5=0x00000000 R6=0x00000000 R7=0x00000000
    R8=0x00000000 R9=0x00000000 R10=0x00000000 R11=0x00000000
    R12=0x00000000 R13=0x03007F00 R14=0x00000000 R15=0x08000000
    DISPCNT=0x0000 DISPSTAT=0x0000 VCOUNT=0x00
    IE=0x0000 IF=0x0000 IME=0x0000 WAITCNT=0x0000
    Palette non-zero words: 0
    VRAM non-zero words: 0
    OAM non-zero words: 0
    DMA0: SAD=0x00000000 DAD=0x00000000 CNT_L=0x0000 CNT_H=0x0000
    DMA1: SAD=0x00000000 DAD=0x00000000 CNT_L=0x0000 CNT_H=0x0000
    DMA2: SAD=0x00000000 DAD=0x00000000 CNT_L=0x0000 CNT_H=0x0000
    DMA3: SAD=0x00000000 DAD=0x00000000 CNT_L=0x0000 CNT_H=0x0000
    === END DUMP ===
"""

import os
import sys

# Check if enabled via environment
_DUMP_ENABLED = os.environ.get("STATE_DUMP_ENABLED", "1") != "0"

# Frame to dump at (None = only at exit)
_DUMP_FRAME = int(os.environ.get("STATE_DUMP_FRAME", "0")) or None

# Dump at exit (using frame hook instead of atexit due to os._exit)
_DUMP_EXIT = os.environ.get("STATE_DUMP_EXIT", "1") != "0"

# Track if we've dumped
_DUMPED = False

# Game globals (set by setup_hooks)
_GAME_REGISTERS = None
_GAME_CPSR = None
_GAME_MEMORY = None


def _mode_to_str(mode: int) -> str:
    """Convert CPSR mode to human-readable string."""
    modes = {
        0x10: "USR", 0x1F: "SYS", 0x11: "FIQ", 0x12: "IRQ",
        0x13: "SVC", 0x17: "ABT", 0x1B: "UND"
    }
    return modes.get(mode, f"0x{mode:02X}")


def _count_non_zero_words(memory_attr: list, size: int) -> int:
    """Count non-zero 32-bit words in a memory region."""
    count = 0
    for i in range(0, min(size, len(memory_attr)), 4):
        # Check if any byte in the word is non-zero
        if any(memory_attr[i + j] for j in range(4)):
            count += 1
    return count


def _dump_state(hook_manager, frame_num: int = None):
    """Dump complete GBA state to stdout."""
    if not _DUMP_ENABLED:
        return

    print("DEBUG: _dump_state called", flush=True)
    # Use game globals set by setup_hooks
    cpsr = _GAME_CPSR
    registers = _GAME_REGISTERS
    memory = _GAME_MEMORY
    
    if cpsr is None or registers is None or memory is None:
        print("ERROR: Game globals not initialized", flush=True)
        return
    
    print("\n=== GBA STATE DUMP ===", flush=True)

    # CPSR
    mode = cpsr.get('mode', 0x1F)
    i_flag = cpsr.get('i', 0)
    f_flag = cpsr.get('f', 0)
    t_flag = cpsr.get('t', 0)
    n_flag = cpsr.get('n', 0)
    z_flag = cpsr.get('z', 0)
    c_flag = cpsr.get('c', 0)
    v_flag = cpsr.get('v', 0)

    print(f"CPSR: mode={_mode_to_str(mode)} ({_mode_to_str(mode)}), I={i_flag}, F={f_flag}, T={t_flag}, N={n_flag}, Z={z_flag}, C={c_flag}, V={v_flag}", flush=True)

    # Registers R0-R15
    print(f"R0=0x{registers[0]:08X} R1=0x{registers[1]:08X} R2=0x{registers[2]:08X} R3=0x{registers[3]:08X}", flush=True)
    print(f"R4=0x{registers[4]:08X} R5=0x{registers[5]:08X} R6=0x{registers[6]:08X} R7=0x{registers[7]:08X}", flush=True)
    print(f"R8=0x{registers[8]:08X} R9=0x{registers[9]:08X} R10=0x{registers[10]:08X} R11=0x{registers[11]:08X}", flush=True)
    print(f"R12=0x{registers[12]:08X} R13=0x{registers[13]:08X} R14=0x{registers[14]:08X} R15=0x{registers[15]:08X}", flush=True)

    # Display registers (from memory.io)
    # DISPCNT: 0x04000000 (offset 0x00)
    # DISPSTAT: 0x04000004 (offset 0x04)
    # VCOUNT: 0x04000006 (offset 0x06)
    dispcnt = memory.io[0x00] | (memory.io[0x01] << 8)
    dispstat = memory.io[0x04] | (memory.io[0x05] << 8)
    vcount = memory.io[0x06]

    print(f"DISPCNT=0x{dispcnt:04X} DISPSTAT=0x{dispstat:04X} VCOUNT=0x{vcount:02X}", flush=True)

    # Interrupt registers
    # IE: 0x04000200 (offset 0x200)
    # IF: 0x04000202 (offset 0x202)
    # IME: 0x04000208 (offset 0x208)
    ie_reg = memory.io[0x200] | (memory.io[0x201] << 8)
    if_reg = memory.io[0x202] | (memory.io[0x203] << 8)
    ime_reg = memory.io[0x208] | (memory.io[0x209] << 8)

    print(f"IE=0x{ie_reg:04X} IF=0x{if_reg:04X} IME=0x{ime_reg:04X}", flush=True)

    # WAITCNT: 0x04000004 (offset 0x04) - wait for cart waitstate
    waitcnt = memory.io[0x08] | (memory.io[0x09] << 8)
    print(f"WAITCNT=0x{waitcnt:04X}", flush=True)

    # Memory non-zero counts
    palette_nonzero = _count_non_zero_words(memory.palette, len(memory.palette))
    vram_nonzero = _count_non_zero_words(memory.vram, len(memory.vram))
    oam_nonzero = _count_non_zero_words(memory.oam, len(memory.oam))

    print(f"Palette non-zero words: {palette_nonzero}", flush=True)
    print(f"VRAM non-zero words: {vram_nonzero}", flush=True)
    print(f"OAM non-zero words: {oam_nonzero}", flush=True)

    # DMA registers
    # DMA0: 0x040000B0-0x040000BF
    # DMA1: 0x040000C0-0x040000CF
    # DMA2: 0x040000D0-0x040000DF
    # DMA3: 0x040000E0-0x040000EF
    for dma_idx in range(4):
        base = 0xB0 + (dma_idx * 0x10)
        sad = (memory.io[base] | (memory.io[base+1] << 8) |
               (memory.io[base+2] << 16) | (memory.io[base+3] << 24))
        dad = (memory.io[base+4] | (memory.io[base+5] << 8) |
               (memory.io[base+6] << 16) | (memory.io[base+7] << 24))
        cnt_l = memory.io[base+8] | (memory.io[base+9] << 8)
        cnt_h = memory.io[base+10] | (memory.io[base+11] << 8)
        print(f"DMA{dma_idx}: SAD=0x{sad:08X} DAD=0x{dad:08X} CNT_L=0x{cnt_l:04X} CNT_H=0x{cnt_h:04X}", flush=True)

    print("=== END DUMP ===\n", flush=True)


def setup_hooks(hook_manager, **game_globals):
    """Register state dump hooks with the HookManager.
    
    This function is called by the transpiled game after loading the hook script.
    
    Args:
        hook_manager: The HookManager instance
        **game_globals: Global variables from the transpiled game (registers, cpsr, memory, etc.)
    """
    print(f"DEBUG: state_dump.py setup_hooks called, _DUMP_ENABLED={_DUMP_ENABLED}", flush=True)
    if not _DUMP_ENABLED:
        print("DEBUG: state_dump disabled by STATE_DUMP_ENABLED=0", flush=True)
        return

    # Store game globals for use in callbacks
    global _GAME_REGISTERS, _GAME_CPSR, _GAME_MEMORY
    _GAME_REGISTERS = game_globals.get('registers')
    _GAME_CPSR = game_globals.get('cpsr')
    _GAME_MEMORY = game_globals.get('memory')
    
    if _GAME_CPSR is None or _GAME_REGISTERS is None or _GAME_MEMORY is None:
        print("ERROR: setup_hooks called without game globals.", flush=True)
        print("HINT: The transpiled game needs to pass globals to setup_hooks.", flush=True)
        print("HINT: Modify the hook loading code to pass globals() to setup_hooks.", flush=True)
        return
    
    print("DEBUG: Game globals received successfully", flush=True)

    # Register frame hook if specific frame requested
    if _DUMP_FRAME is not None:
        print(f"DEBUG: Registering frame hook for frame {_DUMP_FRAME}", flush=True)
        def frame_callback(frame_num):
            if frame_num == _DUMP_FRAME:
                _dump_state(hook_manager, frame_num)
        hook_manager.on_frame(frame_callback)

    # Register exit hook via frame hook (atexit doesn't work with os._exit)
    if _DUMP_EXIT:
        print("DEBUG: Registering final frame hook for exit dump", flush=True)
        def exit_frame_callback(frame_num):
            global _DUMPED
            if not _DUMPED:
                print(f"DEBUG: Final frame {frame_num}, dumping state", flush=True)
                _dump_state(hook_manager, frame_num)
                _DUMPED = True
        # Register on every frame - will dump on the last one
        hook_manager.on_frame(exit_frame_callback)
