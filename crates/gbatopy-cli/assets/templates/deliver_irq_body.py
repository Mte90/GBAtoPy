
    # SCENARIO DETECTION (F707 v2): the _irq_origin flag distinguishes halt-wake from SWI-return
    # Set to 'halt_wake' when the wake-poll dispatches the handler; keep None for SWI-return
    global _irq_origin
    _irq_origin = None
    
    def _deliver_irq(origin=None):
        global _irq_origin
        nonlocal _irq_return_pc, _pending_irq_bits, _irq_saved_r0, _irq_saved_r1, _irq_saved_r2, _irq_saved_r3, _irq_saved_r12
        global _cpu_halted, _hold_state, _halt_reason, _swi_lr, _swi_caller_pc
        # SCENARIO DETECTION (F707 v2): the origin flag distinguishes halt-wake from SWI-return
        if origin is not None:
            _irq_origin = origin
        else:
            _irq_origin = None
        _irq = getattr(memory, '_interrupts', None)
        if _irq is None:
            return
        # Use cached IF/IE registers (avoids misinterpreting raw STRH writes to IF)
        if_live = _irq.if_reg
        ie_live = _irq.ie_reg
        if _cpu_halted:
            if _halt_reason == "vblank":
                ime_live = (memory.io[0x208] | (memory.io[0x209] << 8)) & 0x0001
                if (_irq.if_reg & (1 << 0)) and (_irq.ie_reg & (1 << 0)) and ime_live:
                    _cpu_halted = False
                    _halt_reason = None
                    if '_interp_cpu' in globals() and _interp_cpu is not None:
                        _interp_cpu._halted = False
                        _interp_cpu._halt_reason = None
            elif _halt_reason == "hblank":
                ime_live = (memory.io[0x208] | (memory.io[0x209] << 8)) & 0x0001
                if (_irq.if_reg & (1 << 1)) and (_irq.ie_reg & (1 << 1)) and ime_live:
                    _cpu_halted = False
                    _halt_reason = None
                    if '_interp_cpu' in globals() and _interp_cpu is not None:
                        _interp_cpu._halted = False
                        _interp_cpu._halt_reason = None
            elif _halt_reason == "any":
                _any_pending = _irq.if_reg & _irq.ie_reg
                if _any_pending:
                    _cpu_halted = False
                    _halt_reason = None
                    if '_interp_cpu' in globals() and _interp_cpu is not None:
                        _interp_cpu._halted = False
                        _interp_cpu._halt_reason = None
                    _ime_live = (memory.io[0x208] | (memory.io[0x209] << 8)) & 0x0001
                    if not _ime_live and _swi_caller_pc is not None:
                        registers[15] = _swi_caller_pc
                        _swi_caller_pc = None
        # Shape-B hold-host: _hold_state is orthogonal to _cpu_halted
        # When _hold_state == 'waiting' (SWI-0x05), wake on ANY delivered IRQ (mGBA gba.c:1033-1046)
        _just_woke_from_hold = False
        if _hold_state == 'waiting':
            _delivered = _irq.if_reg & _irq.ie_reg
            if _delivered:  # Wake on ANY delivered bit (mirrors _halt_reason == "any" branch)
                _pending_irq_bits = _delivered  # Remember what woke us up (for resume point re-hold decision)
                _hold_state = None  # Clear hold (ROM return) — re-hold logic in epilogue below
                if _delivered & (1 << 0):
                    _in_hold_sequence = False  # VBlank delivered, end VBlankIntrWait sequence
                # THE GATE-WAKE BOOKKEEPING (F654 fix): at the gate wake, perform delivery-section
                # bookkeeping BEFORE the chain executes. This is the coupled pair with the resume
                # path — without this, the IRQ-mode bank leaks into user-mode every frame
                # (the 99.3% blank class at fantasy-knight).
                # ANCHOR GUARD (F654): only set the resume anchor when the current PC matches
                # the SWI-5 stub's wait address. Without this guard, a wake-any on HBlank can
                # corrupt the anchor onto a DATA address (e.g., 0x08000420), causing cpsr.i
                # restore to fail and blocking all later IRQs at the CPSR.I gate.
                # When the wake arrives at a non-stub PC, use _swi_caller_pc as the anchor
                # (the correct resume point after the handler completes).
                if _swi_caller_pc is not None:
                    _irq_return_pc = _swi_caller_pc  # Use the SWI-5 return PC as the anchor
                else:
                    _irq_return_pc = registers[15]  # Fallback: use current PC
                _cpsr_int = _cpsr_to_int(cpsr)
                cpsr['spsr_irq'] = _cpsr_int
                _irq_saved_r0 = registers[0]
                _irq_saved_r1 = registers[1]
                _irq_saved_r2 = registers[2]
                _irq_saved_r3 = registers[3]
                _irq_saved_r12 = registers[12]
                _just_woke_from_hold = True  # Signal: skip resume path, go to delivery
            # else: keep waiting (events continue, no instructions run)
        # Do NOT return early if CPU was just woken up - continue to deliver the IRQ
        # THE RESUME PATH fires at the stub re-hold drain (PC == _irq_return_pc), NOT at gate wake.
        # _just_woke_from_hold signals that we're at gate wake and should skip the resume path.
        # SCENARIO DETECTION (F707 v2): halt-wake-origin resumes validate against the HALT-SITE
        # PC ONLY (the halt-wake resumes where it stopped, by construction);
        # SWI-return keeps its existing convention (PC at SWI+4).
        if _irq_return_pc is not None and not _just_woke_from_hold:
            if _irq_origin != 'halt_wake':
                _bx_lr_return = (registers[15] == ((_irq_return_pc + 4) & 0xFFFFFFFF) or registers[15] == ((_irq_return_pc + 4) & 0xFFFFFFFC) or registers[15] == ((_irq_return_pc + 2) & 0xFFFFFFFF))
                if registers[15] != _irq_return_pc and not _bx_lr_return:
                    return
            # the restore proceeds for ALL origins (the halt-wake's I-restore was the missing piece)
            _resume_pc = _irq_return_pc
            _irq_return_pc = None
            # BIOS trampoline epilogue: pop the IRQ frame by restoring sp_irq BEFORE
            # the mode switch banks it away. Push and pop are a coupled pair — without
            # this the decremented SP leaks into banked_sp_lr on every IRQ.
            registers[13] = (registers[13] + 0x18) & 0xFFFFFFFF
            _saved = cpsr.get('spsr_irq', 0)
            _saved_mode = _saved & 0x1F
            if _saved_mode != cpsr.get('mode', 0x1F):
                _switch_mode(_saved_mode)
            cpsr['mode'] = _saved_mode
            cpsr['i'] = (_saved >> 7) & 1
            cpsr['f'] = (_saved >> 6) & 1
            cpsr['t'] = (_saved >> 5) & 1
            cpsr['n'] = (_saved >> 31) & 1
            cpsr['z'] = (_saved >> 30) & 1
            cpsr['c'] = (_saved >> 29) & 1
            cpsr['v'] = (_saved >> 28) & 1
            registers[0] = _irq_saved_r0
            registers[1] = _irq_saved_r1
            registers[2] = _irq_saved_r2
            registers[3] = _irq_saved_r3
            registers[12] = _irq_saved_r12
            if _swi_lr is not None:
                registers[14] = _swi_lr
                _swi_lr = None
            if _swi_caller_pc is not None:
                # F654: When the anchor guard prevented corruption, use _swi_caller_pc
                # as the resume point. This is the correct behavior for wake-any that
                # arrives at a non-stub PC (e.g., mid-wait HBlank delivery).
                registers[15] = _swi_caller_pc
                _swi_caller_pc = None
                # F652: Re-hold decision moves to AFTER handler completes (resume path).
                # If a non-VBlank IRQ woke us up, re-hold until VBlank arrives.
                if _pending_irq_bits is not None and not (_pending_irq_bits & (1 << 0)):
                    # Non-VBlank IRQ delivered (e.g., HBlank). Re-hold.
                    _hold_state = 'waiting'
                    _in_hold_sequence = True  # Still in VBlankIntrWait sequence
                    # F707: Update _halt_reason to the re-hold IRQ (not the original halt reason)
                    # so the release condition checks the CORRECT pending IRQ.
                    _pending_hblank = _pending_irq_bits & (1 << 1)
                    _pending_vblank = _pending_irq_bits & (1 << 0)
                    if _pending_hblank and not _pending_vblank:
                        _halt_reason = "hblank"
                # else: VBlank delivered, end VBlankIntrWait sequence (already set at line 41)
            # halt-wake returns: PC is already correct (saved at entry), no restoration needed
            # non-halt-wake returns: restore via BX LR convention if applicable
            if _irq_origin != 'halt_wake' and _bx_lr_return:
                registers[15] = _resume_pc
            return
        _pending = _irq.if_reg & _irq.ie_reg
        if not _pending:
            return
        # Check CPSR.I flag (bit 7) - IRQs are masked when I=1
        if cpsr.get('i', 0):
            return
        ime_live = (memory.io[0x208] | (memory.io[0x209] << 8)) & 0x0001
        if not ime_live:
            return
        _handler = memory.read_u32(0x03007FFC)
        if not ((0x02000000 <= _handler < 0x04000000) or (0x08000000 <= _handler < 0x0A000000)):
            return
        __IRQ_ENTRY_DELAY__
        # F659b: take-path timer charge — the raise-to-entry stretch is a ZERO-CYCLE
        # stretch (no timers_instance.step() between raise and handler's 1st instr).
        # The missing 28 cycles = mGBA's entry pipeline (BIOS-push class + mode switch).
        # Charge the TIMER's counter (not _cycles_this_scanline) BEFORE the handler
        # executes. Probe: /tmp/gbatopy/f659b/ (tm0_read at t0=64, 58 cycles after
        # handler's first instr at PC 0x0300001C; calibrated delta 28: 64+28=92).
        timers_instance.step(28)
        _irq_return_pc = registers[15]
        _pending_irq_bits = _pending
        _cpsr_int = _cpsr_to_int(cpsr)
        cpsr['spsr_irq'] = _cpsr_int
        _irq_saved_r0 = registers[0]
        _irq_saved_r1 = registers[1]
        _irq_saved_r2 = registers[2]
        _irq_saved_r3 = registers[3]
        _irq_saved_r12 = registers[12]
        _switch_mode(0x12)
        cpsr['i'] = 1
        registers[14] = ((registers[15] + 4) & 0xFFFFFFFF) | (1 if cpsr['t'] else 0)
        # BIOS IRQ-entry trampoline: the GBA BIOS pushes {r0,r1,r2,r3,r12,lr} at
        # sp_irq-0x18 before dispatching to the handler in [0x03007FFC] (BIOS 0x188,
        # watch-verified in mGBA). ROM handlers that reload via `ldm sp` (irq_delay's
        # capture-lib) read this frame; without it they read zeros. _switch_mode(0x12)
        # has already loaded registers[13] from the banked sp_irq.
        _frame_base = (registers[13] - 0x18) & 0xFFFFFFFF
        memory.write_u32(_frame_base + 0, registers[0])
        memory.write_u32(_frame_base + 4, registers[1])
        memory.write_u32(_frame_base + 8, registers[2])
        memory.write_u32(_frame_base + 12, registers[3])
        memory.write_u32(_frame_base + 16, registers[12])
        memory.write_u32(_frame_base + 20, registers[14])
        registers[13] = _frame_base
        registers[15] = _handler & 0xFFFFFFFE
        cpsr['t'] = 1 if (_handler & 1) else 0
        if _interp_cpu is not None:
            _interp_cpu.thumb_mode = bool(cpsr['t'])
        # SCENARIO DETECTION (F707 v2): reset the origin flag after dispatch
        _irq_origin = None
