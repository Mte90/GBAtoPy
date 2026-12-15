
import os
import time
import array

def calibrate_gba_timing(measure_cycles=100000):
    """Calibrate Python execution speed to match GBA 16.79 MHz."""
    loop_start = time.perf_counter()
    cal_cycles = 0
    cal_x = 0
    while cal_cycles < measure_cycles:
        cal_x = cal_x + 1
        cal_cycles += 1
    loop_end = time.perf_counter()
    elapsed = loop_end - loop_start
    cycles_per_second = cal_cycles / elapsed if elapsed > 0 else measure_cycles
    gba_hz = 16789800  # GBA clock speed (16.79 MHz)
    speed_ratio = cycles_per_second / gba_hz
    target_cycles_per_frame = gba_hz / 60.0
    calibrated_delay = 1.0 / cycles_per_second * target_cycles_per_frame
    return speed_ratio, calibrated_delay, cycles_per_second, gba_hz

def _save_file_path():
    return os.path.splitext(__file__)[0] + '.sav'

def _load_sram():
    try:
        with open(_save_file_path(), 'rb') as f:
            data = f.read()
        if data and len(data) <= len(memory.sram):
            memory.sram[:len(data)] = array.array('B', data)
    except (FileNotFoundError, OSError):
        pass

def _save_sram():
    if not any(memory.sram):
        return
    try:
        with open(_save_file_path(), 'wb') as f:
            f.write(memory.sram.tobytes())
    except OSError as e:
        print(f"Warning: Failed to save SRAM: {e}", file=sys.stderr)

_interp_cpu = None
_halt_reason = None  # None, "any" (Halt), or "vblank" (VBlankIntrWait)
_swi_lr = None  # Save LR_svc when SWI halts CPU
# IRQ entry latency countdown, used when the transpile-time IRQ-latency option is on
_irq_entry_countdown = 0
_swi_caller_pc = None  # Save PC (caller's return address) when SWI halts
_sound_work_area = None  # Sound driver work area pointer (SWI 0x1A)
_sound_mode = 0  # Sound driver mode (SWI 0x1B)
_sound_vsync_enabled = True  # VSync sound processing enabled (SWI 0x28/0x29)
# F608: prefetch-buffer scoping for ROM fetch costs
_last_rom_pc = None  # Last dispatched ROM block start address
_rom_prefetch_hit = False  # True when next ROM fetch is within +32 prefetch window


def swi_handler(swi_field):
    """Handle BIOS SWI calls using the global registers/memory.
    ARM codegen extracts bits 23:16 of the 24-bit comment field (GBA BIOS
    convention, mGBA: immediate >> 16). Thumb codegen extracts bits 7:0.
    Handler receives the 8-bit SWI number directly."""
    global _cpu_halted, _hold_state, _in_hold_sequence, _halt_reason, _swi_lr, _swi_caller_pc
    swi_num = swi_field & 0xFF
    # Save CPSR to SPSR_svc (ARM SWI exception entry)
    cpsr['spsr_svc'] = _cpsr_to_int(cpsr)
    if swi_num == 0x00:  # SoftReset
        registers[0] = 0
        registers[13] = 0x03007F00
        registers[14] = 0x00000000
        registers[15] = 0x08000000
    elif swi_num == 0x01:  # RegisterRamReset
        flags = registers[0] & 0xFF
        # Per mGBA bios.c:38: DISPCNT = 0x0080 (forced blank) unconditionally
        memory.write_u16(0x04000000, 0x0080)
        if flags & 0x01:
            for addr in range(0x02000000, 0x02040000, 4):
                memory.write_u32(addr, 0)
        if flags & 0x02:
            for addr in range(0x03000000, 0x03008000 - 0x200, 4):
                memory.write_u32(addr, 0)
        if flags & 0x04:
            for addr in range(0x05000000, 0x05000400, 2):
                memory.write_u16(addr, 0)
        if flags & 0x08:
            for addr in range(0x06000000, 0x06018000, 2):
                memory.write_u16(addr, 0)
        if flags & 0x10:
            for addr in range(0x07000000, 0x07000400, 2):
                memory.write_u16(addr, 0)
        if flags & 0x20:
            memory.write_u16(0x04000128, 0)
            memory.write_u16(0x04000134, 0x8000)
            memory.write_u16(0x0400012A, 0)
            memory.write_u16(0x04000140, 0)
            memory.write_u32(0x04000150, 0)
            memory.write_u32(0x04000154, 0)
        if flags & 0x40:
            memory.write_u16(0x04000060, 0)
            memory.write_u16(0x04000062, 0)
            memory.write_u16(0x04000064, 0)
            memory.write_u16(0x04000068, 0)
            memory.write_u16(0x0400006C, 0)
            memory.write_u16(0x04000070, 0)
            memory.write_u16(0x04000072, 0)
            memory.write_u16(0x04000074, 0)
            memory.write_u16(0x04000078, 0)
            memory.write_u16(0x0400007C, 0)
            memory.write_u16(0x04000080, 0)
            memory.write_u16(0x04000082, 0)
            memory.write_u16(0x04000084, 0)
            memory.write_u16(0x04000088, 0x0200)
        if flags & 0x80:
            memory.write_u16(0x04000004, 0)
            memory.write_u16(0x04000006, 0)
            memory.write_u16(0x04000008, 0)
            memory.write_u16(0x0400000A, 0)
            memory.write_u16(0x0400000C, 0)
            memory.write_u16(0x0400000E, 0)
            memory.write_u16(0x04000010, 0)
            memory.write_u16(0x04000012, 0)
            memory.write_u16(0x04000014, 0)
            memory.write_u16(0x04000016, 0)
            memory.write_u16(0x04000018, 0)
            memory.write_u16(0x0400001A, 0)
            memory.write_u16(0x0400001C, 0)
            memory.write_u16(0x0400001E, 0)
            memory.write_u16(0x04000020, 0x0100)
            memory.write_u16(0x04000022, 0)
            memory.write_u16(0x04000024, 0)
            memory.write_u16(0x04000026, 0x0100)
            memory.write_u32(0x04000028, 0)
            memory.write_u32(0x0400002C, 0)
            memory.write_u16(0x04000030, 0x0100)
            memory.write_u16(0x04000032, 0)
            memory.write_u16(0x04000034, 0)
            memory.write_u16(0x04000036, 0x0100)
            memory.write_u32(0x04000038, 0)
            memory.write_u32(0x0400003C, 0)
            memory.write_u16(0x04000040, 0)
            memory.write_u16(0x04000042, 0)
            memory.write_u16(0x04000044, 0)
            memory.write_u16(0x04000046, 0)
            memory.write_u16(0x04000048, 0)
            memory.write_u16(0x0400004A, 0)
            memory.write_u16(0x0400004C, 0)
            memory.write_u16(0x04000050, 0)
            memory.write_u16(0x04000052, 0)
            memory.write_u16(0x04000054, 0)
            for base in [0x040000B0, 0x040000BC, 0x040000C8, 0x040000D4]:
                memory.write_u16(base + 0, 0)
                memory.write_u16(base + 2, 0)
                memory.write_u16(base + 4, 0)
                memory.write_u16(base + 6, 0)
                memory.write_u16(base + 8, 0)
                memory.write_u16(base + 10, 0)
            for base in [0x04000100, 0x04000104, 0x04000108, 0x0400010C]:
                memory.write_u16(base, 0)
                memory.write_u16(base + 2, 0)
            memory.write_u16(0x04000208, 0)
            memory.write_u16(0x04000202, 0xFFFF)
            memory.write_u16(0x04000204, 0)
            memory.write_u16(0x04000200, 0)
    elif swi_num == 0x02:  # Halt — wakes on ANY enabled IRQ
        _swi_lr = registers[14]
        _swi_caller_pc = (registers[15] + (2 if cpsr.get('t', 0) else 4)) & 0xFFFFFFFF
        _cpu_halted = True
        _halt_reason = "any"
        if '_interp_cpu' in globals() and _interp_cpu is not None:
            _interp_cpu._halted = True
            _interp_cpu._halt_reason = "any"
        return
    elif swi_num == 0x03:  # Stop — low-power mode, treat as Halt
        _swi_lr = registers[14]
        _swi_caller_pc = (registers[15] + (2 if cpsr.get('t', 0) else 4)) & 0xFFFFFFFF
        _cpu_halted = True
        _halt_reason = "any"
        return
    elif swi_num == 0x04:  # IntrWait — check IF first, then halt
        _wait_flag = registers[0] & 0xFF
        _irq_obj = getattr(memory, '_interrupts', None)
        if _wait_flag & 0x01 and _irq_obj is not None:
            _flag_mask = registers[1] & 0xFFFF
            _pending = _irq_obj.if_reg & _flag_mask
            if _pending:
                _irq_obj.if_reg &= ~_pending
                registers[0] = 1
                cpsr['z'] = 1
                return
        _swi_lr = registers[14]
        _swi_caller_pc = (registers[15] + (2 if cpsr.get('t', 0) else 4)) & 0xFFFFFFFF
        _cpu_halted = True
        _halt_reason = "any"
        return
    elif swi_num == 0x05:  # VBlankIntrWait — wakes on VBlank IRQ ONLY
        _swi_lr = registers[14]  # Save LR_svc (SWI return address)
        _swi_caller_pc = (registers[15] + (2 if cpsr.get('t', 0) else 4)) & 0xFFFFFFFF
        # Per HLE BIOS: clear IF.0, set IME=1, hold. IE.0/DISPSTAT.3 managed by game ROM.
        _irq_obj = getattr(memory, '_interrupts', None)
        if _irq_obj is not None:
            _irq_obj.if_reg &= ~0x0001
        memory.write_u16(0x04000208, 0x0001)
        _hold_state = 'waiting'  # Orthogonal hold state (CPU keeps running events)
        _in_hold_sequence = True  # We're in a VBlankIntrWait sequence
        return
    elif swi_num == 0x06:  # Div (signed)
        dividend = registers[0]
        divisor = registers[1]
        if divisor != 0:
            # Interpret as signed 32-bit
            sd = dividend - 0x100000000 if dividend & 0x80000000 else dividend
            sv = divisor - 0x100000000 if divisor & 0x80000000 else divisor
            q = int(sd / sv) if sv != 0 else 0
            r = sd - q * sv
            registers[0] = q & 0xFFFFFFFF
            registers[1] = r & 0xFFFFFFFF
            registers[3] = abs(sd) & 0xFFFFFFFF
    elif swi_num == 0x07:  # DivArm (unsigned)
        dividend = registers[0] & 0xFFFFFFFF
        divisor = registers[1] & 0xFFFFFFFF
        if divisor != 0:
            registers[0] = (dividend // divisor) & 0xFFFFFFFF
            registers[1] = (dividend % divisor) & 0xFFFFFFFF
            registers[3] = dividend & 0xFFFFFFFF
    elif swi_num == 0x08:  # Sqrt
        val = registers[0] & 0xFFFFFFFF
        registers[0] = int(val ** 0.5) & 0xFFFFFFFF
    elif swi_num == 0x0B:  # CpuSet
        arm7tdmi_instance.bios.swi_cpuset(registers[0], registers[1], registers[2], registers[2])
        registers[3] = 0x170  # Match official BIOS clobbered r3
        _cs_fill = bool(registers[2] & 0x01000000)
        _cs_32bit = bool(registers[2] & 0x04000000)
        _cs_count = registers[2] & 0x001FFFFF
        if _cs_32bit:
            if _cs_fill:
                registers[0] = (registers[0] + 4) & 0xFFFFFFFF
            else:
                registers[0] = (registers[0] + _cs_count * 4) & 0xFFFFFFFF
            registers[1] = (registers[1] + _cs_count * 4) & 0xFFFFFFFF
    elif swi_num == 0x0C:  # CpuFastSet
        arm7tdmi_instance.bios.swi_cpufastset(registers[0], registers[1], registers[2], registers[2])
        _cfs_fill = bool(registers[2] & 0x01000000)
        _cfs_count = registers[2] & 0x001FFFFF
        if _cfs_fill:
            registers[1] = (registers[1] + _cfs_count * 4) & 0xFFFFFFFF
        else:
            registers[0] = (registers[0] + _cfs_count * 4) & 0xFFFFFFFF
            registers[1] = (registers[1] + _cfs_count * 4) & 0xFFFFFFFF
    elif swi_num == 0x0D:  # GetBiosChecksum - returns 0xBAAE187B in R0
        registers[0] = 0xBAAE187B
    elif swi_num == 0x09:  # ArcTan
        registers[0] = arm7tdmi_instance.bios.swi_arctan(registers[0]) & 0xFFFF
    elif swi_num == 0x0A:  # ArcTan2
        registers[0] = arm7tdmi_instance.bios.swi_arctan2(registers[0], registers[1]) & 0xFFFF
    elif swi_num == 0x0E:  # BgAffineSet
        arm7tdmi_instance.bios.swi_bg_affine_set(registers[0], registers[1], registers[2], registers[3])
    elif swi_num == 0x0F:  # ObjAffineSet
        _data = registers[0]
        _param_table = registers[1]
        _num_objects = registers[2]
        _increment = registers[3]
        for i in range(_num_objects):
            _offset = i * _increment
            arm7tdmi_instance.bios.swi_obj_affine_set(
                _param_table + _offset,
                memory.read_u16(_data + _offset * 2),
                memory.read_u16(_data + _offset * 2 + 2),
                memory.read_u16(_data + _offset * 2 + 4)
            )
    elif swi_num == 0x10:  # BitUnPack
        arm7tdmi_instance.bios.swi_bit_unpack(registers[0], registers[1], registers[2])
    elif swi_num == 0x11:  # LZ77UnCompWram
        arm7tdmi_instance.bios.swi_lz77_uncomp(registers[0], registers[1])
    elif swi_num == 0x12:  # LZ77UnCompVram
        arm7tdmi_instance.bios.swi_lz77_uncomp(registers[0], registers[1])
    elif swi_num == 0x13:  # HuffmanUnComp
        arm7tdmi_instance.bios.swi_huff_uncomp(registers[0], registers[1])
    elif swi_num == 0x14:  # RLUnCompWram
        arm7tdmi_instance.bios.swi_rl_uncomp(registers[0], registers[1])
    elif swi_num == 0x15:  # RLUnCompVram
        arm7tdmi_instance.bios.swi_rl_uncomp(registers[0], registers[1])
    elif swi_num == 0x16:  # Diff8bitUnFilterWram
        arm7tdmi_instance.bios.swi_diff_unfilter(registers[0], registers[1], is_16bit=False)
    elif swi_num == 0x17:  # Diff8bitUnFilterVram
        arm7tdmi_instance.bios.swi_diff_unfilter(registers[0], registers[1], is_16bit=False)
    elif swi_num == 0x18:  # Diff16bitUnFilter
        arm7tdmi_instance.bios.swi_diff_unfilter(registers[0], registers[1], is_16bit=True)
    elif swi_num == 0x19:  # SoundBias
        # SOUNDBIAS write; mGBA's HLE BIOS treats this as a stub
        pass
    elif swi_num == 0x1A:  # SoundDriverInit
        # Store sound driver work area pointer for later use
        global _sound_work_area
        _sound_work_area = registers[0]
    elif swi_num == 0x1B:  # SoundDriverMode
        # Store sound driver mode
        global _sound_mode
        _sound_mode = registers[0]
    elif swi_num == 0x1C:  # SoundDriverMain
        # Main sound driver processing - minimal (pygame handles audio)
        pass
    elif swi_num == 0x1D:  # SoundDriverVSync
        # VBlank sound processing - minimal
        pass
    elif swi_num == 0x1E:  # SoundChannelClear
        # Clear sound channels - no-op (pygame handles channels)
        pass
    elif swi_num == 0x1F:  # MidiKey2Freq
        # Convert MIDI key to frequency
        # r1 = MIDI key number (fixed-point with 8-bit fractional part)
        # Formula: freq = 440 * 2^((key - 69) / 12)
        # The ONLY sound SWI mGBA's HLE BIOS implements; the rest are stubs.
        key_fixed = registers[1]
        key = key_fixed / 256.0
        freq = 440.0 * (2.0 ** ((key - 69.0) / 12.0))
        registers[0] = int(freq * 256) & 0xFFFFFFFF
    elif swi_num == 0x28:  # SoundDriverVSyncOff
        # Disable VSync sound processing
        global _sound_vsync_enabled
        _sound_vsync_enabled = False
def _sync_state_to_cpu(registers, cpsr):
    global _interp_cpu
    if _interp_cpu is None:
        _interp_cpu = ARM7TDMI(memory)
        memory.cpu = _interp_cpu
    for i in range(16):
        _interp_cpu.registers[i] = registers[i]
    _interp_cpu.cpsr = _cpsr_to_int(cpsr)
    _interp_cpu.mode = cpsr.get('mode', 0x1F) & 0x1F
    _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x12, 6)] = cpsr.get('spsr_irq', 0) & 0xFFFFFFFF
    _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x13, 2)] = cpsr.get('spsr_svc', 0) & 0xFFFFFFFF
    _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x17, 3)] = cpsr.get('spsr_abt', 0) & 0xFFFFFFFF
    _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x1B, 4)] = cpsr.get('spsr_und', 0) & 0xFFFFFFFF
    _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x11, 5)] = cpsr.get('spsr_fiq', 0) & 0xFFFFFFFF
    _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x1F, 1)] = cpsr.get('spsr_sys', 0) & 0xFFFFFFFF
    _interp_cpu.thumb_mode = bool(cpsr.get('t', 0))
    for _m, _b in banked_sp_lr.items():
        if _m in _interp_cpu.banked_sp_lr:
            _ib = _interp_cpu.banked_sp_lr[_m]
            _ib['sp'] = _b['sp']; _ib['lr'] = _b['lr']
            if _m in (0x10, 0x1F, 0x11):
                _ib['r8'] = _b.get('r8', 0); _ib['r9'] = _b.get('r9', 0)
                _ib['r10'] = _b.get('r10', 0); _ib['r11'] = _b.get('r11', 0)
                _ib['r12'] = _b.get('r12', 0)

def _sync_state_from_cpu(registers, cpsr):
    for i in range(16):
        registers[i] = _interp_cpu.registers[i]
    _cpsr_from_int(cpsr, _interp_cpu.cpsr)
    cpsr['mode'] = _interp_cpu.mode & 0x1F
    cpsr['spsr_irq'] = _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x12, 6)] & 0xFFFFFFFF
    cpsr['spsr_svc'] = _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x13, 2)] & 0xFFFFFFFF
    cpsr['spsr_abt'] = _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x17, 3)] & 0xFFFFFFFF
    cpsr['spsr_und'] = _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x1B, 4)] & 0xFFFFFFFF
    cpsr['spsr_fiq'] = _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x11, 5)] & 0xFFFFFFFF
    cpsr['spsr_sys'] = _interp_cpu.spsr[_MODE_TO_SPSR_IDX.get(0x1F, 1)] & 0xFFFFFFFF
    for _m, _ib in _interp_cpu.banked_sp_lr.items():
        if _m in banked_sp_lr:
            _b = banked_sp_lr[_m]
            _b['sp'] = _ib['sp']; _b['lr'] = _ib['lr']
            if _m in (0x10, 0x1F, 0x11):
                _b['r8'] = _ib.get('r8', 0); _b['r9'] = _ib.get('r9', 0)
                _b['r10'] = _ib.get('r10', 0); _b['r11'] = _ib.get('r11', 0)
                _b['r12'] = _ib.get('r12', 0)

def _interp_fallback(registers, cpsr, max_steps=2000, irq_return_pc=None, _irq_check=None):
    global _interp_cpu
    global _cpu_halted, _hold_state, _in_hold_sequence, _halt_reason, _swi_lr, _swi_caller_pc
    _sync_state_to_cpu(registers, cpsr)
    _step_count = 0
    _cycle_count = 0
    # Yield every 10 steps to allow IRQ delivery (AGENTS.md §1 invariant #1)
    _YIELD_INTERVAL = 10
    while _step_count < max_steps:
        _pc = _interp_cpu.registers[15]
        # F707: Add BIOS region (0x00000000-0x00004000) to allowed regions.
        # BIOS vectors and routines are legitimate hardware addresses that the
        # interpreter must execute. Without this, escapes to BIOS code are
        # classified as 'unmapped_pc' and the CPU halts.
        if not (0x00000000 <= _pc < 0x00004000  # BIOS region
                or 0x02000000 <= _pc < 0x02040000
                or 0x03000000 <= _pc < 0x03008000
                or 0x04000000 <= _pc < 0x04000400
                or 0x05000000 <= _pc < 0x05000400
                or 0x06000000 <= _pc < 0x06020000
                or 0x07000000 <= _pc < 0x07000400
                or 0x08000000 <= _pc < 0x0A000000):
            _cpu_halted = True
            _halt_reason = 'unmapped_pc'
            break
        if irq_return_pc is not None and (_pc == irq_return_pc or _pc == ((irq_return_pc + 4) & 0xFFFFFFFF) or _pc == ((irq_return_pc + 4) & 0xFFFFFFFC) or _pc == ((irq_return_pc + 2) & 0xFFFFFFFF)):
            break
        # Check for ROM dispatch table lookup
        if 0x08000000 <= _pc < 0x0A000000:
            _idx = (_pc - 0x08000000) >> (1 if _interp_cpu.thumb_mode else 2)
            if _interp_cpu.thumb_mode:
                if dispatch_table_thumb.get(_idx) is not None:
                    break
            else:
                if dispatch_table_arm.get(_idx) is not None:
                    break
        # If PC is NOT in ROM range (e.g., IWRAM, EWRAM, BIOS), execute one step and return
        # This allows the main loop to advance the PPU
        # NOTE: This break was removed to allow batch execution of non-ROM code
        # if not (0x08000000 <= _pc < 0x0A000000):
        #     break
        _old_pc = _pc
        _c = _interp_cpu.step()
        _step_count += 1
        _cycle_count += _c
        # F603: charge timers per-step in fallback path to avoid batch-lump
        # overcharging when the last instruction of a batch is a timer-enable store
        if 'timers_instance' in globals() and timers_instance is not None:
            timers_instance.step(_c)
        # Halt-flag sync (must run before yield check so every batch-exit syncs)
        if getattr(_interp_cpu, '_halted', False):
            _interp_cpu._halted = False
            _cpu_halted = True
            _halt_reason = getattr(_interp_cpu, '_halt_reason', 'any')
            _swi_lr = getattr(_interp_cpu, '_swi_lr', None)
            _swi_caller_pc = getattr(_interp_cpu, '_swi_caller_pc', None)
            break
        # Yield periodically to allow IRQ delivery
        if _step_count > 0 and _step_count % _YIELD_INTERVAL == 0:
            break
        # Dynamic dispatch table expansion for indirect calls
        # When BX Rm or BLX Rm executes, the new PC may not be in the dispatch table
        _new_pc = _interp_cpu.registers[15]
        if 0x08000000 <= _new_pc < 0x0A000000 and _new_pc != _old_pc:
            # PC changed to a new ROM address - add to dispatch table
            _new_idx = (_new_pc - 0x08000000) >> (1 if _interp_cpu.thumb_mode else 2)
            if _interp_cpu.thumb_mode:
                if _new_idx not in dispatch_table_thumb:
                    dispatch_table_thumb[_new_idx] = None  # Add entry only if not already present
            else:
                if _new_idx not in dispatch_table_arm:
                    dispatch_table_arm[_new_idx] = None  # Add entry only if not already present
        # Per-step IRQ delivery (F498): an IRQ armed by an interpreter-resident
        # instruction (e.g. an IE write making an already-pending VBlank deliverable)
        # must fire at the NEXT instruction, not after the batch returns — mGBA
        # checks per-instruction. Deferred delivery measured on irq_delay: ours
        # delivered after the 9-instruction IWRAM snippet (TM0D=52) where mGBA
        # fires mid-snippet at 0x03000458 (TM0D=150). Gate order mirrors hardware:
        # pending IF&IE, then CPSR.I mask, then IME. After a delivery cpsr.I is
        # set, so this gate blocks re-delivery until the handler resumes — no
        # extra guard needed. Sync is paid only when the cheap gate passes.
        if _irq_check is not None:
            _irqa = getattr(memory, '_interrupts', None)
            if _irqa is not None and (_irqa.if_reg & _irqa.ie_reg):
                if not ((_interp_cpu.cpsr >> 7) & 1):
                    _ime_live = (memory.io[0x208] | (memory.io[0x209] << 8)) & 0x0001
                    if _ime_live:
                        _sync_state_from_cpu(registers, cpsr)
                        _irq_check()
                        _sync_state_to_cpu(registers, cpsr)
                        continue  # re-evaluate bounds/dispatch table at the new PC
    _sync_state_from_cpu(registers, cpsr)
    return _step_count, _cycle_count

def _run_game_loop(headless=False, frame_limit=None, screenshot_path=None, scale=1,
                   max_instrs=10000000, pc_trace=None, trace_n=0, audio_capture=None,
                   watch_reg=None, dump_at=None, hook_file=None,
                   poll_events=None,      # Callable returning True to stop (interactive QUIT/F5/F8)
                   on_frame_end=None,     # Callable for per-frame work (interactive: apu.update, blit, flip, clock.tick)
                   on_instruction=None,   # Callable(PC) returning True to break (interactive breakpoint hook)
                   post_loop=None):       # Callable for post-loop cleanup (interactive: save_state, pygame.quit, dump_memory)
    """Unified main game loop — core engine from run_transpiled (copy A) verbatim.
    
    Mode-specific work is parameterized via callbacks:
    - poll_events: interactive event handling (returns True to stop)
    - on_frame_end: interactive frame pacing (apu.update, blit, flip, clock.tick)
    - on_instruction: interactive breakpoint checking (returns True to break inner loop)
    - post_loop: interactive cleanup (save_state, pygame.quit, dump_memory)
    
    Headless defaults: all callbacks None; audio sample capture if audio_capture set.
    """
    global _cpu_halted, _hold_state, _in_hold_sequence, _last_rom_pc, _rom_prefetch_hit
    speed_ratio, calibrated_delay, cycles_per_second, gba_hz = calibrate_gba_timing()
    fc = 0; mi = max_instrs; ic = 0
    _irq_return_pc = None
    _pending_irq_bits = None  # Set by _deliver_irq when an IRQ is delivered
    _in_hold_sequence = False  # True if we're in a VBlankIntrWait sequence
    _irq_saved_r0 = 0
    _irq_saved_r1 = 0
    _irq_saved_r2 = 0
    _irq_saved_r3 = 0
    _irq_saved_r12 = 0
    _trace_file = open(pc_trace, "w") if pc_trace else None
    _trace_count = 0
    _watch_reg_idx = None
    _watch_reg_prev = None
    if watch_reg:
        _reg_map = {'r0': 0, 'r1': 1, 'r2': 2, 'r3': 3, 'r4': 4, 'r5': 5, 'r6': 6, 'r7': 7, 'r8': 8, 'r9': 9, 'r10': 10, 'r11': 11, 'r12': 12, 'sp': 13, 'lr': 14, 'pc': 15}
        _watch_reg_idx = _reg_map.get(watch_reg.lower())
        if _watch_reg_idx is None:
            print(f"Unknown register: {watch_reg}", file=sys.stderr)
    _dump_target_pc = None
    _dump_region_name = None
    _dump_done = False
    if dump_at:
        _parts = dump_at.split(':')
        _dump_target_pc = int(_parts[0], 0)
        _dump_region_name = _parts[1] if len(_parts) > 1 else 'iwram'
    _audio_buf = bytearray() if audio_capture else None
    _audio_synth_per_frame = 735
    _cycles_per_scanline = int(gba_hz / 60.0) // 228
    _max_inner_stalls = max(50, _cycles_per_scanline // 4)
    # F609: cycle-accurate scanline phase
    # HBlank period starts at cycle 1008 of the 1232-cycle scanline (mGBA VIDEO_HDRAW_LENGTH).
    # HBlank lasts until the END of the scanline (cycle 1231).
    _hblank_start_offset = 1008
    _hblank_end_offset = 1232
    _WAKE_POLL_CYCLES = 4  # THE WAKE-POLL PSEUDO-STATE's cycle charge (a HALT's typical cost)
    __DELIVER_IRQ_BODY__
    # Use module-level hook_manager (created by codegen and attached to memory)
    hook_manager = globals().get('hook_manager')
    if hook_file and not hook_manager:
        print("Warning: hook_file provided but hook_manager not initialized", file=sys.stderr)
    if hook_file and hook_manager:
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("hook_script", hook_file)
            hook_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(hook_module)
            if hasattr(hook_module, 'setup_hooks'):
                # Remove hook_manager from globals to avoid duplicate argument
                _hook_globals = {k: v for k, v in globals().items() if k != 'hook_manager'}
                hook_module.setup_hooks(hook_manager, **_hook_globals)
                print(f"Hooks loaded from: {hook_file}")
        except Exception as e:
            print(f"Warning: Failed to load hooks from {hook_file}: {e}", file=sys.stderr)
    _load_sram()
    _dt_arm = dispatch_table_arm
    _dt_thumb = dispatch_table_thumb
    _has_timers = timers_instance is not None
    _irq_obj = getattr(memory, '_interrupts', None)
    while ic < mi:
        if frame_limit and fc >= frame_limit: break
        for _scanline in range(228):
            if ic >= mi:
                break
            _inner_stalls = 0
            _cycles_this_scanline = 0
            # F609: reset cycle offset at the START of each scanline
            ppu_instance._cycle_offset_this_scanline = 0
            # F648 M1b: reset line charge state at scanline start
            if memory._dma is not None:
                memory._dma.reset_line_charge()
            # F648 M2a: event-queue scaffold — one event per line (line-end@1232)
            # The event body contains the per-line flush (ppu step_scanline, timer top-up, IRQ delivery)
            # The 5 drain sites remain at their instruction-boundary positions (M2b will move them)
            # DEBUG invariant: queue must be empty after line-end fires
            # F648 M2b: four events in cycle order (minimal form - all no-ops except line-end)
            _events_this_line = [
                (0, 'vcount-tick'),
                (1008, 'hblank'),
                (1011, 'dma-stall'),
                (1232, 'line-end'),
            ]
            _event_idx = 0
            _next_event_cycle = _events_this_line[_event_idx][0] if _event_idx < len(_events_this_line) else None
            while _cycles_this_scanline < _cycles_per_scanline:
                # F648 M2 Activation: mid-line event check (hblank ONLY)
                if _next_event_cycle is not None and _next_event_cycle <= _cycles_this_scanline:
                    # Look at the due event
                    _due_ev_type = _events_this_line[_event_idx][1]
                    if _due_ev_type == 'hblank':
                        # Fire hblank IRQ mid-line at cycle 1008 (first instruction boundary past it)
                        ppu_instance.fire_hblank_irq()
                        # Advance _event_idx past hblank (de-dup: line-end consumer starts from _event_idx)
                        _event_idx += 1
                        _next_event_cycle = _events_this_line[_event_idx][0] if _event_idx < len(_events_this_line) else None
                    else:
                        # ALL OTHER EVENT TYPES (vcount-tick, dma-stall, line-end): 
                        # leave them entirely to the line-end consumer exactly as today
                        # Advance past this event so it doesn't fire again mid-line
                        _event_idx += 1
                        _next_event_cycle = _events_this_line[_event_idx][0] if _event_idx < len(_events_this_line) else None
                if ic >= mi:
                    break
                if _cpu_halted or _hold_state == 'waiting' or getattr(_interp_cpu, '_halted', False):
                    # THE WAKE-POLL PSEUDO-STATE (executable, not a control-flow bypass)
                    # The halted CPU executes a wake-poll step each iteration:
                    #   1. Poll the WAKE condition: (IF & IE) != 0 — NO IME (wake regardless of IME)
                    #   2. IF wake: check IME to decide DISPATCH (handler runs only if IME=1)
                    #      - If IME=1: call _deliver_irq() with origin='halt_wake' (the handler runs)
                    #      - If IME=0: CPU resumes WITHOUT handler (halt ends, main thread continues)
                    #   3. Advance the cycle accounting (the PPU steps around it)
                    #   4. Loop (no ic advance — no ROM instructions execute)
                    # THE WAKE/DISPATCH SPLIT (hardware truth, GBATEK):
                    #   - WAKE: ends when IE & IF != 0 — REGARDLESS of IME
                    #   - DISPATCH: handler enters only if IME is set (IME gates the vector)
                    # SCENARIO DETECTION (F707 v2): the halt-wake path sets _irq_origin='halt_wake'
                    # to distinguish from SWI-return (origin='swi_return'). The flag resets after
                    # dispatch, and the SWI-return path keeps its existing convention (PC at SWI+4).
                    pending = _irq_obj is not None and (_irq_obj.if_reg & _irq_obj.ie_reg)
                    if pending:
                        # Wake condition met (IF & IE pending). Now check IME for dispatch.
                        ime_live = (memory.io[0x208] | (memory.io[0x209] << 8)) & 0x0001
                        if ime_live:
                            # IME=1: DISPATCH the handler (_deliver_irq) with halt-wake origin
                            _deliver_irq(origin='halt_wake')
                        # else: IME=0: CPU resumes WITHOUT handler (halt ends, main thread continues)
                    _cycles_this_scanline += _WAKE_POLL_CYCLES
                    ppu_instance._cycle_offset_this_scanline = _cycles_this_scanline
                    continue
                pc = registers[15]
                if _trace_file:
                    _cur_w = registers[_watch_reg_idx] if _watch_reg_idx is not None else None
                    if (trace_n == 0 or _trace_count < trace_n) and (_watch_reg_idx is None or _cur_w != _watch_reg_prev):
                        _trace_file.write(f"PC=0x{pc:08X} R0={registers[0]:08X} R1={registers[1]:08X} R2={registers[2]:08X} R3={registers[3]:08X} R4={registers[4]:08X} R5={registers[5]:08X} R6={registers[6]:08X} R7={registers[7]:08X} R8={registers[8]:08X} R9={registers[9]:08X} R10={registers[10]:08X} R12={registers[12]:08X} LR={registers[14]:08X} SP={registers[13]:08X} mode={cpsr.get('mode', 0):#x} i={cpsr.get('i', 0)} t={cpsr.get('t', 0)}\n")
                        _trace_count += 1
                        _watch_reg_prev = _cur_w
                if dump_at and not _dump_done and pc == _dump_target_pc:
                    _regions = {'ewram': memory.ewram, 'iwram': memory.iwram, 'vram': memory.vram, 'palette': memory.palette, 'oam': memory.oam}
                    _rd = _regions.get(_dump_region_name, memory.iwram)
                    with open(f'/tmp/dump_{_dump_region_name}_at_{pc:08X}.bin', 'wb') as _df:
                        _df.write(bytes(_rd))
                    print(f"Dumped {_dump_region_name} ({len(_rd)} bytes) at PC=0x{pc:08X}", flush=True)
                    _dump_done = True
                _t = cpsr.get('t', 0)
                idx = (pc - 0x08000000) >> (1 if _t else 2)
                _dt = _dt_thumb if _t else _dt_arm
                func = _dt.get(idx)
                if func is None:
                    # PC not in dispatch table - could be IWRAM/EWRAM code or unknown ROM address
                    # If PC is NOT in ROM range, check if it's a redirectable IWRAM/EWRAM alias
                    if not (0x08000000 <= pc < 0x0A000000):
                        # Check if PC is in IWRAM/EWRAM range and has a redirectable alias
                        _redirect_target = None
                        if 0x03000000 <= pc < 0x03008000:  # IWRAM
                            _alias = iwram_alias_redirect.get(pc)
                            if _alias is not None:
                                _redirect_target = _alias[0]  # ROM source address
                        elif 0x02000000 <= pc < 0x02040000:  # EWRAM
                            _alias = iwram_alias_redirect.get(pc)
                            if _alias is not None:
                                _redirect_target = _alias[0]  # ROM source address
                        
                        if _redirect_target is not None:
                            # Redirect to ROM source and call generated function
                            _rom_idx = (_redirect_target - 0x08000000) >> (1 if _t else 2)
                            _rom_func = _dt.get(_rom_idx)
                            if _rom_func is not None:
                                _c = _rom_func(registers, cpsr)
                                ic += 1
                                _cycles_this_scanline += _c
                                # F609: update cycle offset AFTER instruction execution
                                ppu_instance._cycle_offset_this_scanline = _cycles_this_scanline
                                # F524: drain DMA stall after dispatch charge
                                if memory._dma is not None:
                                    for _ch in memory._dma.channels:
                                        _stall = _ch.drain_stall()
                                        if _stall > 0:
                                            _cycles_this_scanline += _stall
                                            if _has_timers:
                                                timers_instance.step(_stall)
                                if _has_timers:
                                    timers_instance.step(_c)
                                # The redirect path must run the same per-instruction IRQ
                                # detection as the ROM path below: a ROM that raises IE from
                                # IWRAM (isr.gba writes IE there) would otherwise not have its
                                # IRQ delivered until the next scanline boundary — one
                                # instruction late for the flag read that follows it.
                                if _irq_obj is not None and _irq_obj.ime_reg and (_irq_obj.if_reg & _irq_obj.ie_reg):
                                    _deliver_irq()
                                if _irq_return_pc is not None:
                                    _rpc = registers[15]
                                    if _rpc == _irq_return_pc or _rpc == ((_irq_return_pc + 4) & 0xFFFFFFFF) or _rpc == ((_irq_return_pc + 4) & 0xFFFFFFFC) or _rpc == ((_irq_return_pc + 2) & 0xFFFFFFFF):
                                        _deliver_irq()
                            else:
                                # Generated function not found: fall back to interpreter
                                _budget = max(1, _cycles_per_scanline - _cycles_this_scanline)
                                _steps, _step_cycles = _interp_fallback(registers, cpsr, max_steps=_budget, irq_return_pc=_irq_return_pc, _irq_check=_deliver_irq)
                                _steps = max(1, _steps)
                                ic += _steps
                                _cycles_this_scanline += _step_cycles
                                # F609: update cycle offset AFTER instruction execution
                                ppu_instance._cycle_offset_this_scanline = _cycles_this_scanline
                                # F524: drain DMA stall after _interp_fallback charge
                                if memory._dma is not None:
                                    for _ch in memory._dma.channels:
                                        _stall = _ch.drain_stall()
                                        if _stall > 0:
                                            _cycles_this_scanline += _stall
                                            if _has_timers:
                                                timers_instance.step(_stall)
                                # F603: removed lump timer charge (now per-step in _interp_fallback)
                                if _irq_obj is not None and _irq_obj.ime_reg and (_irq_obj.if_reg & _irq_obj.ie_reg):
                                    _deliver_irq()
                                if _irq_return_pc is not None:
                                    _rpc = registers[15]
                                    if _rpc == _irq_return_pc or _rpc == ((_irq_return_pc + 4) & 0xFFFFFFFF) or _rpc == ((_irq_return_pc + 4) & 0xFFFFFFFC) or _rpc == ((_irq_return_pc + 2) & 0xFFFFFFFF):
                                        _deliver_irq()
                        else:
                            # No redirectable alias: batch execute via fallback interpreter
                            _budget = max(1, _cycles_per_scanline - _cycles_this_scanline)
                            _steps, _step_cycles = _interp_fallback(registers, cpsr, max_steps=_budget, irq_return_pc=_irq_return_pc, _irq_check=_deliver_irq)
                            _steps = max(1, _steps)
                            ic += _steps
                            _cycles_this_scanline += _step_cycles
                            # F609: update cycle offset AFTER instruction execution
                            ppu_instance._cycle_offset_this_scanline = _cycles_this_scanline
                            # F524: drain DMA stall after _interp_fallback charge
                            if memory._dma is not None:
                                for _ch in memory._dma.channels:
                                    _stall = _ch.drain_stall()
                                    if _stall > 0:
                                        _cycles_this_scanline += _stall
                                        if _has_timers:
                                            timers_instance.step(_stall)
                            # F603: removed lump timer charge (now per-step in _interp_fallback)
                            if _irq_obj is not None and _irq_obj.ime_reg and (_irq_obj.if_reg & _irq_obj.ie_reg):
                                _deliver_irq()
                            if _irq_return_pc is not None:
                                _rpc = registers[15]
                                if _rpc == _irq_return_pc or _rpc == ((_irq_return_pc + 4) & 0xFFFFFFFF) or _rpc == ((_irq_return_pc + 4) & 0xFFFFFFFC) or _rpc == ((_irq_return_pc + 2) & 0xFFFFFFFF):
                                    _deliver_irq()
                    else:
                        # ROM address not in dispatch table - use fallback interpreter
                        _budget = max(1, _cycles_per_scanline - _cycles_this_scanline)
                        _steps, _step_cycles = _interp_fallback(registers, cpsr, max_steps=_budget, irq_return_pc=_irq_return_pc, _irq_check=_deliver_irq)
                        _steps = max(1, _steps)
                        ic += _steps
                        _cycles_this_scanline += _step_cycles
                        # F609: update cycle offset AFTER instruction execution
                        ppu_instance._cycle_offset_this_scanline = _cycles_this_scanline
                        # F524: drain DMA stall after _interp_fallback charge
                        if memory._dma is not None:
                            for _ch in memory._dma.channels:
                                _stall = _ch.drain_stall()
                                if _stall > 0:
                                    _cycles_this_scanline += _stall
                                    if _has_timers:
                                        timers_instance.step(_stall)
                        # F603: removed lump timer charge (now per-step in _interp_fallback)
                        if _irq_return_pc is not None and (registers[15] == _irq_return_pc or registers[15] == ((_irq_return_pc + 4) & 0xFFFFFFFF) or registers[15] == ((_irq_return_pc + 4) & 0xFFFFFFFC)):
                            break
                else:
                    _c = func(registers, cpsr); ic += 1
                    # F501-v3: ROM0 instruction-fetch waitstates, once per dispatched
                    # block. mGBA: fetch = 2 + nonseq + seq of the code's region
                    # (isa-inlines.h:73-91; tables memory.c:35-40,1686-1725; reset
                    # WAITCNT, prefetch OFF). LANDED constant 12 ARM /
                    # 6 Thumb: measured twice (5.59% vs 24.27% baseline); mGBA additive spec
                    # 14/8 measured WORSE (14.41%) — the pipeline-overlap gap. Constant
                    # decided by orchestrator-run canaries (see F501-v3 commit message).
                    # F608: scope ARM 12→2 when pc falls within +32 prefetch window of last block
                    # mGBA cache.h: prefetch buffer ~32B, sequential fetch ~2-cycle S waitstate
                    _rom_prefetch_hit = False
                    if 0x08000000 <= pc < 0x0A000000:
                        if _last_rom_pc is not None and _t == 0 and _last_rom_pc <= pc < _last_rom_pc + 32:
                            # Prefetch hit: sequential continuation ONLY when the new pc
                            # sits inside the ~32B buffer carried from the last block;
                            # distant back-edges evict it (no lower bound = every return path scoped)
                            _c += 2  # S-term for sequential ROM fetch
                            _rom_prefetch_hit = True
                        else:
                            _c += 12 if not _t else 6
                        _last_rom_pc = pc
                    _cycles_this_scanline += _c
                    # F609: update cycle offset AFTER instruction execution
                    ppu_instance._cycle_offset_this_scanline = _cycles_this_scanline
                    # F524: drain DMA stall after dispatch charge
                    if memory._dma is not None:
                        for _ch in memory._dma.channels:
                            _stall = _ch.drain_stall()
                            if _stall > 0:
                                _cycles_this_scanline += _stall
                                if _has_timers:
                                    timers_instance.step(_stall)
                    if _irq_obj is not None and _irq_obj.ime_reg and (_irq_obj.if_reg & _irq_obj.ie_reg):
                        _deliver_irq()
                    if _has_timers:
                        timers_instance.step(_c)
                    if registers[15] == pc:
                        _inner_stalls += 1
                        if _inner_stalls > _max_inner_stalls:
                            break
                    else:
                        _inner_stalls = 0
                    if _irq_return_pc is not None:
                        _rpc = registers[15]
                        if _rpc == _irq_return_pc or _rpc == ((_irq_return_pc + 4) & 0xFFFFFFFF) or _rpc == ((_irq_return_pc + 4) & 0xFFFFFFFC) or _rpc == ((_irq_return_pc + 2) & 0xFFFFFFFF):
                            _deliver_irq()
                    # Interactive breakpoint hook (on_instruction callback)
                    if on_instruction is not None:
                        if on_instruction(pc):
                            break
            
            # F648 M2b: consume-until-next-event loop shape (minimal form)
            # All events fire at the END of each scanline (matching original M2a behavior)
            # The queue structure is in place for M2c to move drain sites into it
            # Fire events in cycle order at scanline boundary
            while _event_idx < len(_events_this_line):
                _ev_cycle, _ev_type = _events_this_line[_event_idx]
                if _ev_type == 'vcount-tick':
                    # F648 M2b: vcount-tick event - deliver VCount IRQ at line-start
                    # The shadow counter (_scanline) equals the line ABOUT TO RUN
                    # Fire when _scanline == LYC + 1 (to match mGBA's vcount becoming LYC)
                    _lyc = memory.io[5] >> 8  # LYC is bits 8-15 of DISPSTAT
                    if _lyc + 1 == _scanline:
                        # Set LYC match bit in DISPSTAT
                        _dispstat = memory.io[4] | (memory.io[5] << 8)
                        _dispstat |= 0x0004  # LYC match bit
                        memory.io[4] = _dispstat & 0xFF
                        memory.io[5] = (_dispstat >> 8) & 0xFF
                        # Fire VCount IRQ if enabled
                        if _irq_obj is not None and _irq_obj.ime_reg and (_irq_obj.ie_reg & (1 << _irq_obj.IRQ_VCOUNTER)):
                            _irq_obj.if_reg |= 1 << _irq_obj.IRQ_VCOUNTER
                            _deliver_irq()
                    _event_idx += 1
                    _next_event_cycle = _events_this_line[_event_idx][0] if _event_idx < len(_events_this_line) else None
                elif _ev_type == 'hblank':
                    # F648 M2c: hblank@1008 event - fire the HBlank IRQ at the HBlank boundary.
                    # The flag window update (_cycle_offset-driven) is already cycle-correct.
                    # fire_hblank_irq checks the HBlank IRQ enable bit and fires the IRQ.
                    # Note: This is called at cycle 1008 (start of HBlank), before step_scanline
                    # at line-end (cycle 1232). The DRAW-BEFORE-DMA ordering is preserved because
                    # step_scanline/recapture still happens at line-end, before the DMA writes
                    # for N+1 land.
                    ppu_instance.fire_hblank_irq()
                    _event_idx += 1
                    _next_event_cycle = _events_this_line[_event_idx][0] if _event_idx < len(_events_this_line) else None
                elif _ev_type == 'dma-stall':
                    # F648 M2c: dma-stall@1011 event - the M1b charge becomes the event's body.
                    # The purest relocation: same cycle (1011), same amount (2cy/unit), through the queue's dispatch.
                    # This moves the charge from the instruction-boundary hooks to the event flow.
                    if memory._dma is not None:
                        memory._dma.charge_at_line_start(_cycles_this_scanline)
                    _event_idx += 1
                    _next_event_cycle = _events_this_line[_event_idx][0] if _event_idx < len(_events_this_line) else None
                elif _ev_type == 'line-end':
                    # M2 STAGE-2 STRIKE-2: the mediated sequence (zero inter-half ticks by construction)
                    # Pre-half: capture/render (snapshots, state latching, Mode 2 render)
                    _deliver_irq()
                    ppu_instance.step_scanline_pre()
                    # Drain line-end events INLINE within the SAME iteration (no while re-entry)
                    # Post-half: fire/increment (DMA fire, vcount increment)
                    ppu_instance.step_scanline_post()
                    # THE UNIFIED RENDER CONTRACT (F621): the per-line draw at
                    # the mediated seam (the M2 line-end).
                    if _scanline < 160:
                        ppu_instance.render_scanline_separated(_scanline)
                    _deliver_irq()
                    ppu_instance.recapture_window_snapshot()
                    if _has_timers:
                        timers_instance.step(max(0, _cycles_per_scanline - _cycles_this_scanline))
                    if serial_instance is not None:
                        serial_instance.step()
                    # F648 M2c: fire_hblank_irq moved to hblank@1008 event
                    _deliver_irq()
                    # F652: Re-hold decision moved to resume path in deliver_irq_body.py
                    # (after handler completes, not at line-end before handler runs).
                    _event_idx += 1
                    _next_event_cycle = _events_this_line[_event_idx][0] if _event_idx < len(_events_this_line) else None
        pass  # render_frame retired: the per-line path replaced the batch (the F621 contract)
        if _audio_buf is not None:
            _audio_buf.extend(apu_instance._generate_samples(_audio_synth_per_frame))
        # Frame-end callback (on_frame_end) or headless audio capture
        if on_frame_end is not None:
            on_frame_end()
        else:
            # Headless: no audio generation here (only if audio_capture is set, handled above)
            pass
        fc += 1
        if hook_manager and hook_manager.has_hooks():
            hook_manager.notify_frame(fc)
    if ic >= mi and (frame_limit is None or fc < frame_limit):
        # The instruction cap ended the run before the requested frame. The screenshot is
        # a partial state, not a full frame -- a per-ROM max_instrs once made vram-mirror
        # PASS by stopping inside the window where the image happened to match.
        print(f"WARNING: instruction cap reached after {fc} frame(s) "
              f"(max_instrs={mi}); capture may be a partial frame", file=sys.stderr)
    # Epilogue: screenshot (PPU surface, always)
    if screenshot_path:
        import pygame
        surf = ppu_instance.get_surface()
        pygame.image.save(surf, screenshot_path)
    # Audio capture (headless only)
    if _audio_buf is not None:
        import wave, array
        # Convention (see apu.py): byte 128 = silence, 128-centered 8-bit unsigned
        # Convert to 16-bit signed: (b - 128) << 8 maps 128->0, 0->-32768, 255->32512
        _s16 = array.array('h', [((b - 128) << 8) for b in _audio_buf])
        with wave.open(audio_capture, 'wb') as _wav:
            _wav.setnchannels(2)
            _wav.setsampwidth(2)
            _wav.setframerate(44100)
            _wav.writeframes(_s16.tobytes())
    # Post-loop callback (post_loop) or headless cleanup
    if post_loop is not None:
        post_loop()
    _save_sram()
    if _trace_file:
        _trace_file.close()
    return fc

def run_transpiled(headless=False, frame_limit=None, screenshot_path=None, scale=1, max_instrs=10000000, pc_trace=None, trace_n=0, audio_capture=None, watch_reg=None, dump_at=None, hook_file=None):
    """Headless execution wrapper — preserves exact original signature."""
    return _run_game_loop(
        headless=headless,
        frame_limit=frame_limit,
        screenshot_path=screenshot_path,
        scale=scale,
        max_instrs=max_instrs,
        pc_trace=pc_trace,
        trace_n=trace_n,
        audio_capture=audio_capture,
        watch_reg=watch_reg,
        dump_at=dump_at,
        hook_file=hook_file,
        poll_events=None,
        on_frame_end=None,
        on_instruction=None,
        post_loop=None,
    )

def run_with_pygame(headless=False, frame_limit=None, screenshot_path=None, scale=1, dump_memory=None, dump_region=None, load_state=None, save_state=None, hook_file=None, pc_trace=None, trace_n=0, max_instrs=10000000, watch_reg=None, dump_at=None):
    """Interactive pygame wrapper — preserves original signature, fixes broken globals (D4)."""
    import pygame
    # Initialize pygame (fixes broken interactive path — D4)
    pygame.init()
    # Guard mixer init for headless/dummy audio environments (C2 D4)
    try:
        pygame.mixer.init()
    except pygame.error as e:
        print(f"Warning: Audio unavailable ({e}), running without sound", file=sys.stderr)
    # Set up display surface and clock (fixes D4 undefined globals)
    screen = pygame.display.set_mode((240 * scale, 160 * scale))
    clock = pygame.time.Clock()
    # Module-level save_state_mgr (from codegen)
    save_state_mgr = globals().get('save_state_mgr')
    
    # Define interactive callbacks
    def _poll_events():
        """Handle pygame events — returns True to stop."""
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                return True
            # Handle save state hotkeys: F5=save, F8=load
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_F5 and save_state_mgr:
                    save_path = save_state if save_state else "save_state.json"
                    print(f"Saving state to: {save_path}")
                    if save_state_mgr.save(save_path):
                        print(f"State saved successfully")
                    else:
                        print(f"Warning: Failed to save state to {save_path}", file=sys.stderr)
                elif e.key == pygame.K_F8 and save_state_mgr:
                    load_path = load_state if load_state else "save_state.json"
                    print(f"Loading state from: {load_path}")
                    if save_state_mgr.load(load_path):
                        print(f"State loaded successfully")
                    else:
                        print(f"Warning: Failed to load state from {load_path}", file=sys.stderr)
        return False
    
    def _on_frame_end():
        """Interactive frame pacing — APU update, blit, flip, clock.tick."""
        if apu_instance:
            apu_instance.update()
        surf = ppu_instance.get_surface()
        screen.blit(pygame.transform.scale(surf, (240 * scale, 160 * scale)), (0, 0))
        pygame.display.flip()
        clock.tick(60)
    
    def _on_instruction(pc):
        """Interactive breakpoint check — returns True to break inner loop."""
        hook_manager = globals().get('hook_manager')
        if hook_manager and hook_manager.has_hooks():
            if hook_manager.check_hooks(pc, 'instruction'):
                print("Execution paused at breakpoint")
                return True
        return False
    
    def _post_loop():
        """Interactive cleanup — save_state, pygame.quit, dump_memory."""
        if save_state and save_state_mgr:
            print(f"Saving state to: {save_state}")
            if save_state_mgr.save(save_state):
                print(f"State saved successfully")
            else:
                print(f"Warning: Failed to save state to {save_state}", file=sys.stderr)
        try:
            pygame.mixer.quit()
        except pygame.error:
            pass  # Mixer may not have been initialized
        pygame.quit()
        if dump_memory:
            with open(dump_memory, 'wb') as f:
                if dump_region:
                    regions = {
                        'ewram': memory.ewram,
                        'iwram': memory.iwram,
                        'vram': memory.vram,
                        'palette': memory.palette,
                        'oam': memory.oam
                    }
                    region_data = regions.get(dump_region, memory.ewram)
                    f.write(bytes(region_data))
                else:
                    f.write(bytes(memory.ewram))
            print(f"Memory dump written to: {dump_memory}")
    
    return _run_game_loop(
        headless=headless,
        frame_limit=frame_limit,
        screenshot_path=screenshot_path,
        scale=scale,
        max_instrs=max_instrs,
        pc_trace=pc_trace,
        trace_n=trace_n,
        audio_capture=None,  # Interactive mode doesn't capture audio
        watch_reg=watch_reg,
        dump_at=dump_at,
        hook_file=hook_file,
        poll_events=_poll_events,
        on_frame_end=_on_frame_end,
        on_instruction=_on_instruction,
        post_loop=_post_loop,
    )

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--frame", type=int)
    parser.add_argument("--screenshot", type=str)
    parser.add_argument("--scale", type=int, default=1)
    parser.add_argument("--dump-memory", type=str, help="Dump memory to binary file")
    parser.add_argument("--dump-region", type=str, help="Specific region to dump (ewram/iwram/vram/palette/oam)")
    parser.add_argument("--save-state", type=str, help="Save state to JSON file after execution")
    parser.add_argument("--load-state", type=str, help="Load state from JSON file before execution")
    parser.add_argument("--hook-file", type=str, help="Python script with debugging hooks (breakpoints, tracing, etc.)")
    parser.add_argument("--pc-trace", type=str, help="Log PC + registers each step to a file")
    parser.add_argument("--trace-n", type=int, default=0, help="Print first N PCs to stdout then stop tracing")
    parser.add_argument("--max-instrs", type=int, default=10000000, help="Maximum instructions before aborting (default 10M)")
    parser.add_argument("--watch-reg", type=str, help="Filter PC trace to only lines where this register changes (e.g. SP, R0, LR)")
    parser.add_argument("--dump-at", type=str, help="Dump memory region when PC first hits target. Format: 0xPC[:region] (e.g. 0x080182CC:iwram)")
    parser.add_argument("--audio-capture", type=str, help="Capture audio to WAV file (stereo, 16-bit signed, 44100 Hz)")
    parser.add_argument("--profile", type=str, help="Dump cProfile stats to file")
    parser.add_argument("--debug-ppu", action="store_true", help="Re-raise PPU rendering exceptions with context for debugging")
    args = parser.parse_args()
    if args.debug_ppu:
        os.environ['GBATOPY_DEBUG_PPU'] = '1'
    if args.profile:
        import cProfile
        pr = cProfile.Profile()
        pr.enable()
    if args.headless:
        _unsupported = []
        if args.dump_memory:
            _unsupported.append("--dump-memory")
        if args.dump_region:
            _unsupported.append("--dump-region")
        if args.load_state:
            _unsupported.append("--load-state")
        if args.save_state:
            _unsupported.append("--save-state")
        if _unsupported:
            print(f"Error: --headless does not support: {', '.join(_unsupported)}", file=sys.stderr)
            sys.exit(1)
        frames = run_transpiled(
            headless=True,
            frame_limit=args.frame,
            screenshot_path=args.screenshot,
            scale=args.scale,
            max_instrs=args.max_instrs,
            pc_trace=args.pc_trace,
            trace_n=args.trace_n,
            audio_capture=args.audio_capture,
            watch_reg=args.watch_reg,
            dump_at=args.dump_at,
            hook_file=args.hook_file,
        )
    else:
        frames = run_with_pygame(
            headless=args.headless, 
            frame_limit=args.frame, 
            screenshot_path=args.screenshot, 
            scale=args.scale,
            dump_memory=args.dump_memory,
            dump_region=args.dump_region,
            load_state=args.load_state,
            save_state=args.save_state,
            hook_file=args.hook_file,
            pc_trace=args.pc_trace,
            trace_n=args.trace_n,
            max_instrs=args.max_instrs,
            watch_reg=args.watch_reg,
            dump_at=args.dump_at,
        )
    if args.profile:
        pr.disable()
        pr.dump_stats(args.profile)
        print(f"Profile stats written to: {args.profile}", flush=True)
    print(f"{frames} frames")
    # Report swallowed PPU exceptions if any
    # _SWALLOWED_COUNT is a module-level variable in the embedded ppu.py
    if '_SWALLOWED_COUNT' in globals() and _SWALLOWED_COUNT > 0:
        print(f"PPU: {_SWALLOWED_COUNT} exceptions swallowed during rendering", flush=True)
    import os; os._exit(0)
