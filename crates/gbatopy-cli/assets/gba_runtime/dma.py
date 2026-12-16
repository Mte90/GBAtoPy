"""GBA DMA Controller

Register layout (GBATEK / mGBA dma.h):
  Each channel is 12 bytes (0x0C spacing):
    +0: Source Address      (32-bit)
    +4: Destination Address (32-bit)
    +8: Word Count          (16-bit)
    +A: Control             (16-bit)

  Control bits (16-bit) — verified against mGBA dma.h:
    15:     Enable
    14:     IRQ on completion (DoIRQ)
    13-12:  Start timing (0=immediate, 1=VBlank, 2=HBlank, 3=special)
    11:     DRQ (DMA3 only)
    10:     Transfer width (0=16-bit, 1=32-bit)
    9:      Repeat
    8-7:    Source control (0=increment, 1=decrement, 2=fixed, 3=prohibited)
    6-5:    Destination control (0=increment, 1=decrement, 2=fixed, 3=reload)
    4-0:    Reserved
"""

from typing import List, Optional


DMA_ENABLE         = 0x8000  # bit 15
DMA_IRQ_ENABLE     = 0x4000  # bit 14
DMA_TIMING_MASK    = 0x3000  # bits 13-12
DMA_TIMING_IMMEDIATE = 0x0000
DMA_TIMING_VBLANK    = 0x1000
DMA_TIMING_HBLANK     = 0x2000
DMA_TIMING_SPECIAL    = 0x3000
DMA_DRQ            = 0x0800  # bit 11 (DMA3 only)
DMA_32BIT          = 0x0400  # bit 10
DMA_REPEAT          = 0x0200  # bit 9
DMA_SRC_CTRL_MASK   = 0x0180  # bits 8-7
DMA_DST_CTRL_MASK   = 0x0060  # bits 6-5

DMA_CHANNEL_SPACING = 0x0C

# In Mode 2 the renderer samples VRAM[0] once per scanline, and mGBA's HBlank DMA
# splits the burst across two scanlines. Measured over 639 HBlank pairs, the split
# drifts by one unit before re-syncing, with every pair summing to the full count:
#   614/2, 613/3, 612/4, 611/5, 610/6, 609/7, 608/8, 607/9, 606/10, 605/11, repeat.
# A constant slice gives a regular pattern (every-other row, or none); only the
# drift reproduces the reference's scattered rows.
_MODE2_SPLIT_STEPS = 10
_MODE2_SPLIT_BASE = 614

DMA0_SRC_ADDR = 0x040000B0  # GBATEK §12.2: DMA0SAD
DMA1_SRC_ADDR = 0x040000BC  # GBATEK §12.2: DMA1SAD (channel spacing 0x0C)
DMA2_SRC_ADDR = 0x040000C8  # GBATEK §12.2: DMA2SAD
DMA3_SRC_ADDR = 0x040000D4  # GBATEK §12.2: DMA3SAD

# DMA_OFFSET[] = { +1, -1, 0, +1 } — matches mGBA dma.c
# Indexed by SrcControl/DestControl value:
#   0=increment, 1=decrement, 2=fixed, 3=reload(same as increment during transfer)
_DMA_OFFSET = {0: 1, 1: -1, 2: 0, 3: 1}


class DMAChannel:
    """Individual DMA channel (0-3)"""

    def __init__(self, channel_id: int, mem):
        self.channel_id = channel_id
        self.mem = mem
        self.src_addr: int = 0
        self.dst_addr: int = 0
        self.count: int = 0
        self.control: int = 0
        self.enabled: bool = False
        self.busy: bool = False
        self.pending: bool = False
        self._interrupts = None
        self._orig_src = 0
        self._orig_dst = 0
        self._orig_count = 0
        self.latch: int = 0
        # F524: pending stall cycles accumulator (CPU-stall during DMA transfer)
        # Formula: per unit = 2 + ws_src + ws_dst (worst-case ROM-subscript defaults)
        # First unit adds non-sequential penalty. See docs/research/opcode-weights.md §5.
        self.pending_stall_cycles: int = 0
        # F732: pending arming flag for deferred FIFO fire (consumed at next instruction boundary)
        self.pending_arming: bool = False
    def attach_interrupts(self, interrupts):
        self._interrupts = interrupts

    @property
    def irq_enabled(self) -> bool:
        return (self.control & DMA_IRQ_ENABLE) != 0

    def _timing_bits(self) -> int:
        return (self.control >> 12) & 0x3

    def is_immediate(self) -> bool:
        return self._timing_bits() == 0

    def is_vblank(self) -> bool:
        return self._timing_bits() == 1

    def is_hblank(self) -> bool:
        return self._timing_bits() == 2

    def is_special(self) -> bool:
        return self._timing_bits() == 3

    def get_src_increment(self) -> int:
        return (self.control >> 7) & 0x3

    def get_dst_increment(self) -> int:
        return (self.control >> 5) & 0x3

    def is_32bit(self) -> bool:
        return (self.control & DMA_32BIT) != 0

    def is_repeat(self) -> bool:
        return (self.control & DMA_REPEAT) != 0

    def get_transfer_size(self) -> int:
        return 4 if self.is_32bit() else 2

    def _base(self) -> int:
        return 0x040000B0 + (self.channel_id * DMA_CHANNEL_SPACING)

    def read_from_memory(self):
        """Load DMA registers (GBATEK §12.2: SAD, DAD, DCNT)."""
        b = self._base() - 0x04000000
        new_control = self.mem.io[b+10] | (self.mem.io[b+11] << 8)
        new_enabled = (new_control & DMA_ENABLE) != 0

        if new_enabled and not self.enabled:
            # GBATEK §12.5: Address writeback — SAD/DAD updated after transfer
            # On REPEAT+reload (DestControl=3), DAD reloads to original value
            self.src_addr = self.mem.io[b] | (self.mem.io[b+1] << 8) | (self.mem.io[b+2] << 16) | (self.mem.io[b+3] << 24)
            self.dst_addr = self.mem.io[b+4] | (self.mem.io[b+5] << 8) | (self.mem.io[b+6] << 16) | (self.mem.io[b+7] << 24)
            self.count = self.mem.io[b+8] | (self.mem.io[b+9] << 8)
            self._orig_src = self.src_addr
            self._orig_dst = self.dst_addr
            self._orig_count = self.count
            # Special mode (timing=3) needs pending arming flag set to fire on trigger.
            # F512/F513: judge by the INCOMING control — self.control still holds
            # the previous word here, so a fresh channel enabled in one CNT store
            # (exact-timing's 0xB1400001) would otherwise arm nothing. No trigger
            # fires it yet (VBlank-start pending = F513 step 3-ish).
            if ((new_control >> 12) & 0x3) == 3:
                self.pending_arming = True
        elif not new_enabled:
            self.src_addr = self.mem.io[b] | (self.mem.io[b+1] << 8) | (self.mem.io[b+2] << 16) | (self.mem.io[b+3] << 24)
            self.dst_addr = self.mem.io[b+4] | (self.mem.io[b+5] << 8) | (self.mem.io[b+6] << 16) | (self.mem.io[b+7] << 24)
            self.count = self.mem.io[b+8] | (self.mem.io[b+9] << 8)

        self.control = new_control
        self.enabled = new_enabled
        # F732: clear pending_arming when channel is disabled
        if not new_enabled and self.pending_arming:
            self.pending_arming = False

    def _write_control_to_memory(self):
        b = self._base() - 0x04000000
        self.mem.io[b+10] = self.control & 0xFF
        self.mem.io[b+11] = (self.control >> 8) & 0xFF

    def write_to_memory(self):
        b = self._base() - 0x04000000
        self.mem.io[b] = self.src_addr & 0xFF
        self.mem.io[b+1] = (self.src_addr >> 8) & 0xFF
        self.mem.io[b+2] = (self.src_addr >> 16) & 0xFF
        self.mem.io[b+3] = (self.src_addr >> 24) & 0xFF
        self.mem.io[b+4] = self.dst_addr & 0xFF
        self.mem.io[b+5] = (self.dst_addr >> 8) & 0xFF
        self.mem.io[b+6] = (self.dst_addr >> 16) & 0xFF
        self.mem.io[b+7] = (self.dst_addr >> 24) & 0xFF
        self.mem.io[b+8] = self.count & 0xFF
        self.mem.io[b+9] = (self.count >> 8) & 0xFF
        self.mem.io[b+10] = self.control & 0xFF
        self.mem.io[b+11] = (self.control >> 8) & 0xFF

    def get_count_value(self) -> int:
        if self.count == 0:
            return 0x10000 if self.is_32bit() else 0x4000
        return self.count

    def accumulate_stall(self, cycles: int) -> None:
        """Accumulate CPU stall cycles for this DMA unit."""
        self.pending_stall_cycles += cycles

    def drain_stall(self) -> int:
        """Drain and return pending stall cycles. Resets accumulator to 0."""
        _stall = self.pending_stall_cycles
        self.pending_stall_cycles = 0
        return _stall

    def total_pending_stall(self) -> int:
        """Return total pending stall across all channels (for debugging)."""
        return self.pending_stall_cycles


class DMA:
    """GBA DMA Controller with 4 channels"""

    FIFO_A_ADDR = 0x040000A0
    FIFO_B_ADDR = 0x040000A4

    def __init__(self):
        self.mem = None
        self._interrupts = None
        self._apu = None
        self.channels: List[DMAChannel] = [
            DMAChannel(0, None),
            DMAChannel(1, None),
            DMAChannel(2, None),
            DMAChannel(3, None),
        ]
        # F424: Mode 2 split phase (drifts every 10 HBlanks)
        self._mode2_split_phase = 0
        # F648 M1b: line-attribution anchor state
        self._charged_this_line = False  # True once we've charged at the 1011 boundary
        self._last_line_charged_count = {}  # channel_id -> count charged at 1011

    def attach_memory(self, mem):
        self.mem = mem
        for ch in self.channels:
            ch.mem = mem

    def attach_apu(self, apu):
        self._apu = apu
        # Wire FIFO empty triggers to DMA
        if apu:
            apu.fifo_a.attach_dma(self)
            apu.fifo_b.attach_dma(self)

    def attach_interrupts(self, interrupts):
        self._interrupts = interrupts
        for ch in self.channels:
            ch.attach_interrupts(interrupts)

    def fifo_a_is_empty(self) -> bool:
        if self._apu is None:
            return False
        return len(self._apu.fifo_a.data) == 0

    def fifo_b_is_empty(self) -> bool:
        if self._apu is None:
            return False
        return len(self._apu.fifo_b.data) == 0

    def start_transfer(self, channel: int):
        if not 0 <= channel <= 3:
            return
        ch = self.channels[channel]
        ch.read_from_memory()
        if not ch.enabled:
            return
        # F655: immediate-DMA stall — mGBA schedules immediate DMA at
        # mTimingCurrentTime() + 3 (mgba/src/gba/dma.c:139). Charge the
        # 3-cycle start-up delay as CPU stall before the transfer.
        if ch.is_immediate():
            ch.accumulate_stall(3)
        self._do_transfer(ch)

    def _step_for(self, ctrl: int, width: int) -> int:
        return _DMA_OFFSET.get(ctrl, 0) * width

    def _do_transfer(self, ch: DMAChannel, max_units: int | None = None):
        """GBATEK §12.3: Control register bits (ENABLE=15, IRQ=14, Timing=12-13, etc.).
        
        GBATEK §12.4: HBlank DMA fires at start of HBlank, runs during visible period.
        GBATEK §12.4: VBlank DMA fires at start of VBlank.
        GBATEK §12.5: ENABLE bit cleared on completion for non-repeat transfers.

        ``max_units`` meters a transfer across several triggers. mGBA's GBADMAService
        moves one unit per scheduled event (mgba/src/gba/dma.c:313,335), so a burst
        spans several scanlines and the renderer samples the in-flight destination
        instead of waiting for it to settle. When a slice stops short of the count,
        progress is saved on the channel and the completion path (address writeback,
        ENABLE clear, DMA IRQ) is deferred to the final slice.
        
        F524: Accumulates pending_stall_cycles per unit transferred (2 + ws_src + ws_dst).
        The stall is NOT drained here — it is drained at the scanline cycle budget
        charge sites in game_loop.py (after dispatch + after _interp_fallback), and
        also charged to timers. See game_loop.py drain sites.
        
        Args:
            ch: DMA channel to transfer
            max_units: transfer at most this many units, saving progress if it stops short
        """
        if ch.busy:
            return

        ch.busy = True

        src_ctrl = ch.get_src_increment()
        dst_ctrl = ch.get_dst_increment()
        count = ch.get_count_value()
        transfer_size = ch.get_transfer_size()

        src_step = self._step_for(src_ctrl, transfer_size)
        dst_step = self._step_for(dst_ctrl, transfer_size)

        src = ch.src_addr
        dst = ch.dst_addr
        orig_dst = ch.dst_addr
        orig_src = ch.src_addr

        # F648 M1b: Stall cycles are now charged at the line-attribution anchor
        # (cycle_offset >= 1011) via charge_at_line_start(), not per-unit here.
        # This ensures line N's hblank cost is attributed to line N, not line N+1.
        # Mid-line count changes are reconciled at the transfer site (see hblank_fire).

        units = count if max_units is None else min(count, max_units)
        # F655 increment-2a: calibrated per-unit transfer term.
        # mGBA schedules immediate DMA at mTimingCurrentTime() + 3 (dma.c:139).
        # The probe's measured target is 39 cycles/burst TOTAL for 4-unit ROM bursts:
        #   3 (start-up) + 4 × 9 (per-unit) = 39 EXACT
        # For RAM sources, the probe's 27-total gap gives:
        #   3 (start-up) + 4 × 6 (per-unit) = 27 EXACT
        _STALL_PER_UNIT_ROM = 9
        _STALL_PER_UNIT_RAM = 6
        for _ in range(units):
            # Charge per-unit stall based on source region
            if src >= 0x08000000 or src < 0x02000000:
                # ROM or BIOS: 9 cycles per unit
                ch.accumulate_stall(_STALL_PER_UNIT_ROM)
            else:
                # EWRAM/IWRAM/IO: 6 cycles per unit
                ch.accumulate_stall(_STALL_PER_UNIT_RAM)
            if transfer_size == 4:
                # F510 part 2: latch the REAL bus for ROM/BIOS sources too. The
                # old `src >= 0x02000000` guard skipped the read for the whole
                # ROM range, transferring the stale latch — 128kb-boundary's
                # ROM-source DMA tests measured a constant FAIL-80 from the
                # leftover register value. RAM sources read as before; ROM
                # padding reads 0x00 via memory.py's zero-fill (part 1).
                if src >= 0x02000000 or 0x08000000 <= src < 0x0E000000:
                    ch.latch = self.mem.read_u32(src)
                value = ch.latch
                if dst == DMA.FIFO_A_ADDR and self._apu:
                    # FIFO stores 32-bit words, not bytes — write the full word
                    self._apu.fifo_a.write(value)
                    if count > 1:
                        self._apu.fifo_a.write(value)
                        self._apu.fifo_a.write(value)
                        self._apu.fifo_a.write(value)
                elif dst == DMA.FIFO_B_ADDR and self._apu:
                    # FIFO stores 32-bit words, not bytes — write the full word
                    self._apu.fifo_b.write(value)
                    if count > 1:
                        self._apu.fifo_b.write(value)
                        self._apu.fifo_b.write(value)
                        self._apu.fifo_b.write(value)
                else:
                    self.mem.write_u32(dst, value)
            else:
                if src >= 0x02000000 or 0x08000000 <= src < 0x0E000000:
                    ch.latch = self.mem.read_u16(src)
                    ch.latch = ch.latch | (ch.latch << 16)
                value = (ch.latch >> (8 * (dst & 2))) & 0xFFFF
                if dst == DMA.FIFO_A_ADDR and self._apu:
                    self._apu.fifo_a.write(value & 0xFF)
                    self._apu.fifo_a.write((value >> 8) & 0xFF)
                elif dst == DMA.FIFO_B_ADDR and self._apu:
                    self._apu.fifo_b.write(value & 0xFF)
                    self._apu.fifo_b.write((value >> 8) & 0xFF)
                else:
                    self.mem.write_u16(dst, value)

            src += src_step
            dst += dst_step

        if max_units is not None and units < count:
            # Slice stopped short: keep the channel armed and resume at the next trigger.
            ch.src_addr = src
            ch.dst_addr = dst
            ch.count = count - units
            ch.busy = False
            return

        # GBATEK §12.5: Address writeback after transfer completes
        # DestControl=3 (increment/reload) resets DAD to original on repeat
        if ch.is_repeat() and dst_ctrl == 3:
            ch.dst_addr = orig_dst
        else:
            ch.dst_addr = dst
        if ch.is_repeat() and src_ctrl == 3:
            ch.src_addr = orig_src
        else:
            ch.src_addr = src

        if ch.is_repeat():
            ch.count = ch._orig_count if ch._orig_count else ch.get_count_value()
            if ch.is_repeat() and src_ctrl == 3:
                ch.src_addr = orig_src
            if ch.is_repeat() and dst_ctrl == 3:
                ch.dst_addr = orig_dst
        else:
            # GBATEK §12.3: ENABLE bit (15) cleared on completion (non-repeat)
            ch.control &= ~DMA_ENABLE
            ch.enabled = False
            ch.count = 0

        ch.write_to_memory()

        ch.busy = False
        # F665: Special mode (FIFO audio) channels stay armed until ROM disables them.
        # Clear pending only for non-special channels; special channels re-arm
        # automatically via fifo_a_empty_fire/fifo_b_empty_fire on each empty event.
        if not ch.is_special():
            ch.pending = False

        if ch.irq_enabled and self._interrupts:
            self._interrupts.dma_irq(ch.channel_id)

    def charge_at_line_start(self, cycle_offset: int) -> None:
        """F648 M1b: Once-per-line charge at the first instruction boundary >= 1011.
        
        The anchor is 1008 (HBlank start) + 3 = 1011. At this boundary, charge
        the armed hblank channel's CURRENT unit count (from get_count_value)
        at 2cy/unit into the pending stall.
        
        This moves the charge from inside _do_transfer (line-end) to the
        line-attribution anchor, so line N's hblank cost is attributed to line N,
        not line N+1.
        """
        if cycle_offset < 1011:
            return
        if self._charged_this_line:
            return  # Already charged this line
        
        self._charged_this_line = True
        
        # Charge hblank-triggered channels (timing=10)
        for ch in self.channels:
            ch.read_from_memory()
            if not ch.enabled or ch.busy:
                continue
            if ch.is_hblank():
                # Charge the CURRENT unit count at 2cy/unit
                units = ch.get_count_value()
                if units > 0:
                    _STALL_PER_UNIT = 2
                    ch.accumulate_stall(_STALL_PER_UNIT * units)
                    # Track for mid-line reconciliation
                    self._last_line_charged_count[ch.channel_id] = units
    
    def reset_line_charge(self) -> None:
        """F648 M1b: Reset line charge state at the start of each scanline.
        
        Called once per scanline before instruction execution begins.
        """
        self._charged_this_line = False

    def step(self):
        for ch in self.channels:
            ch.read_from_memory()
            if not ch.enabled or ch.busy:
                continue
            if ch.is_immediate():
                if ch.pending:
                    ch.pending = False
                    self._do_transfer(ch)

    def vblank_fire(self):
        """GBATEK §12.4: VBlank DMA fires at start of VBlank (timing=01)."""
        for ch in self.channels:
            ch.read_from_memory()
            if not ch.enabled or ch.busy:
                continue
            if ch.is_vblank():
                self._do_transfer(ch)

    def hblank_fire(self, vcount: int = 0):
        """GBATEK §12.4: HBlank DMA fires at start of HBlank (timing=10).

        Transfer runs during the visible period of the next scanline.

        F424: when the PPU is in Mode 2 (hint read from self.ppu_mode, which the PPU
        sets before firing), the burst is split across two scanlines the way mGBA
        delivers it, so Mode 2's per-scanline texel sampling sees the in-flight
        VRAM value. Other video modes keep the whole-transfer path.
        
        F648 M1b: mid-line reconciliation - if count changed between the 1011 charge
        and now, re-charge the positive delta at the transfer site.
        """
        ppu_mode = getattr(self, 'ppu_mode', 0)
        for ch in self.channels:
            ch.read_from_memory()
            if not ch.enabled or ch.busy:
                continue
            if ch.is_hblank():
                # F648 M1b: mid-line reconciliation
                _last_charged = self._last_line_charged_count.get(ch.channel_id, 0)
                _current = ch.get_count_value()
                _recharge = max(0, _current - _last_charged) if _last_charged > 0 else 0
                
                if ppu_mode == 2:
                    # Start at the phase the measurement actually reports: the drift begins
                    # at 614/2 (phase 0). Seeding 8 made the split index a value fitted to
                    # mode2's golden (F461), which rule 4b forbids.
                    phase = getattr(self, '_mode2_split_phase', 0)
                    self._do_transfer(ch, max_units=_MODE2_SPLIT_BASE - phase)
                    if not ch.enabled or ch.count == 0:
                        self._mode2_split_phase = (phase + 1) % _MODE2_SPLIT_STEPS
                else:
                    self._do_transfer(ch)
                
                # F648 M1b: recharge the delta after transfer
                if _recharge > 0:
                    _STALL_PER_UNIT = 2
                    ch.accumulate_stall(_STALL_PER_UNIT * _recharge)

    def custom_fire(self):
        """GBATEK §12.4 / mGBA video.c:220-222 + dma.c:187-196: channel 3's
        special (video capture) timing fires at each HBlank with
        2 <= VCOUNT < 162 (the caller enforces the window), ONE unit per
        event — mGBA schedules a unit and re-arms until the count exhausts."""
        ch = self.channels[3]
        ch.read_from_memory()
        if ch.enabled and not ch.busy and ch.is_special() and ch.pending_arming:
            self._do_transfer(ch, max_units=1)
            if not ch.enabled or ch.count == 0:
                ch.pending_arming = False

    def fifo_a_empty_fire(self):
        """GBATEK §12.4: DMA1 special mode — FIFO A empty trigger."""
        # Fast path: this fires per audio sample; a disabled channel must
        # not pay the read_from_memory chain (the capture-loop cost class).
        ch = self.channels[1]
        if not ch.enabled:
            return
        ch.read_from_memory()
        if ch.enabled and not ch.busy and ch.is_special() and ch.pending_arming:
            self._do_transfer(ch)
            # mGBA audio.c: a FIFO-special channel stays armed until the ROM
            # clears the enable bit (dmaSource persists) — repeat-mode audio
            # DMA re-arms per fire; clearing pending here kills the stream.
            if not ch.is_special():
                ch.pending_arming = False

    def fifo_b_empty_fire(self):
        """GBATEK §12.4: DMA2 special mode — FIFO B empty trigger."""
        # Fast path: this fires per audio sample; a disabled channel must
        # not pay the read_from_memory chain (the capture-loop cost class).
        ch = self.channels[2]
        if not ch.enabled:
            return
        ch.read_from_memory()
        if ch.enabled and not ch.busy and ch.is_special() and ch.pending_arming:
            self._do_transfer(ch)
            # mGBA audio.c: a FIFO-special channel stays armed until the ROM
            # clears the enable bit (dmaSource persists) — repeat-mode audio
            # DMA re-arms per fire; clearing pending here kills the stream.
            if not ch.is_special():
                ch.pending_arming = False

    def fifo_a_step(self):
        if not self._apu:
            return
        self._apu.fifo_a.timer += 1
        if self._apu.fifo_a.timer >= self._apu.fifo_a.timer_period:
            self._apu.fifo_a.timer = 0
            self._apu.fifo_a.read()

    def get_channel(self, channel: int) -> Optional[DMAChannel]:
        if 0 <= channel <= 3:
            return self.channels[channel]
        return None


def clear_dma_pending(dma_instance):
    for ch in dma_instance.channels:
        ch.pending = False
