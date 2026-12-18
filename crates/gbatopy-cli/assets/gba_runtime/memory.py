import sys
import array as _array
from typing import Callable, Optional


class MemoryMap:
    BIOS_START = 0x00000000
    BIOS_END = 0x00003FFF
    BIOS_SIZE = 0x4000

    EWRAM_START = 0x02000000
    EWRAM_END = 0x0203FFFF
    EWRAM_SIZE = 0x40000

    IWRAM_START = 0x03000000
    IWRAM_END = 0x03007FFF
    IWRAM_SIZE = 0x8000

    IO_START = 0x04000000
    IO_END = 0x040003FF
    IO_SIZE = 0x400

    PALETTE_START = 0x05000000
    PALETTE_END = 0x050003FF
    PALETTE_SIZE = 0x400

    VRAM_START = 0x06000000
    VRAM_END = 0x06017FFF
    VRAM_SIZE = 0x18000

    OAM_START = 0x07000000
    OAM_END = 0x070003FF
    OAM_SIZE = 0x400

    ROM_START = 0x08000000
    ROM_END = 0x09FFFFFF
    ROM_MAX_SIZE = 0x2000000

    SRAM_START = 0x0E000000
    SRAM_END = 0x0E007FFF
    SRAM_SIZE = 0x8000


class Memory:
    def __init__(self):
        # Use array.array('B') for faster memory access
        self.bios = _array.array('B', [0] * MemoryMap.BIOS_SIZE)
        self.ewram = _array.array('B', [0] * MemoryMap.EWRAM_SIZE)
        self.iwram = _array.array('B', [0] * MemoryMap.IWRAM_SIZE)
        self.io = _array.array('B', [0] * MemoryMap.IO_SIZE)
        self.palette = _array.array('B', [0] * MemoryMap.PALETTE_SIZE)
        # Initialize VRAM with zeros — all memory regions should be zero-initialized
        # The stripes.gba ROM only writes 32 bytes of tile data; the rest should be zero
        # to decode to palette index 0 (the first palette entry, not unwritten/black).
        self.vram = _array.array('B', [0] * MemoryMap.VRAM_SIZE)
        
        self.oam = _array.array('B', [0] * MemoryMap.OAM_SIZE)
        self.sram = _array.array('B', [0] * MemoryMap.SRAM_SIZE)

        # GBA hardware default: identity affine (dx=0x100, dmy=0x100).
        # Matches mGBA's GBAVideoSoftwareRendererInit (bg->dx=256, bg->dmy=256).
        # Without this, bitmap modes (3/4/5) map every pixel to VRAM[0] (black).
        _ap = [0] * 16
        _ap[0] = 0x00; _ap[1] = 0x01  # BG2PA = 0x0100 (dx = 256)
        _ap[6] = 0x00; _ap[7] = 0x01  # BG2PD = 0x0100 (dmy = 256)
        self._affine_params = _array.array('B', _ap)

        # BG3 affine registers live in MMIO (0x04000030-0x0400003F) and are
        # read directly by _read_affine_bg3_params(). mGBA initializes them to
        # identity on reset (io.c:287-290). Without this, BG3 in Mode 2 maps
        # every pixel to texture (0,0) → solid color.
        self.io[0x30] = 0x00; self.io[0x31] = 0x01  # BG3PA = 0x0100
        self.io[0x36] = 0x00; self.io[0x37] = 0x01  # BG3PD = 0x0100

        self._mgba_debug_enabled = False

        self.rom: Optional[bytearray] = None
        self.rom_size: int = 0
        self.rom_mirror_size: int = MemoryMap.ROM_MAX_SIZE
        self.open_bus: int = 0

        self._mmio_write_handlers: dict[int, Callable[[int, int], None]] = {}
        self._mmio_read_handlers: dict[int, Callable[[int], int]] = {}
        # GBA hardware default: DISPCNT = 0x0000 (Mode 0, no forced blank, all BGs off)
        # The ROM writes to DISPCNT will set the correct mode and enable bits
        self.io[0x00] = 0x00  # DISPCNT low byte: Mode 0, no forced blank
        self.io[0x01] = 0x00  # DISPCNT high byte: all BGs off

        self._ppu: Optional[object] = None
        self._dma: Optional[object] = None
        self._apu: Optional[object] = None
        self._timers: Optional[object] = None
        self._serial: Optional[object] = None
        self._input: Optional[object] = None
        self._interrupts: Optional[object] = None
        self._gpio: Optional[object] = None

        self.bios[0x00] = 0xEA
        self.bios[0x01] = 0x00
        self.bios[0x02] = 0x00
        self.bios[0x03] = 0x00
        self._isr_handler = None

    def setup_isr_handler(self, handler):
        self._isr_handler = handler
        isr_addr = id(handler)
        self.iwram[0x7FFC] = isr_addr & 0xFF
        self.iwram[0x7FFD] = (isr_addr >> 8) & 0xFF
        self.iwram[0x7FFE] = (isr_addr >> 16) & 0xFF
        self.iwram[0x7FFF] = (isr_addr >> 24) & 0xFF

    def get_isr_address(self) -> int:
        offset = 0x7FFC - 0x03000000
        return (self.iwram[offset] | 
                (self.iwram[offset + 1] << 8) | 
                (self.iwram[offset + 2] << 16) | 
                (self.iwram[offset + 3] << 24))

    def attach_ppu(self, ppu):        self._ppu = ppu

    def attach_dma(self, dma):
        self._dma = dma

    def attach_apu(self, apu):
        self._apu = apu

    def attach_timers(self, timers):
        self._timers = timers

    def attach_serial(self, serial):
        self._serial = serial

    def attach_input(self, inp):
        self._input = inp

    def attach_interrupts(self, irq):
        self._interrupts = irq

    def attach_gpio(self, gpio):
        self._gpio = gpio

    def attach_hook_manager(self, hook_manager):
        """Attach HookManager for debug hooks."""
        self._hook_manager = hook_manager

    def register_mmio_write(self, offset: int, handler: Callable[[int, int], None]):
        if 0 <= offset < MemoryMap.IO_SIZE:
            self._mmio_write_handlers[offset] = handler

    def register_mmio_read(self, offset: int, handler: Callable[[int], int]):
        if 0 <= offset < MemoryMap.IO_SIZE:
            self._mmio_read_handlers[offset] = handler

    def _dispatch_mmio_write(self, addr: int, value: int):
        offset = addr - MemoryMap.IO_START
        if offset in self._mmio_write_handlers:
            self._mmio_write_handlers[offset](addr, value)
        self._dispatch_hal_write(addr, value)

    def _dispatch_mmio_read(self, addr: int) -> Optional[int]:
        offset = addr - MemoryMap.IO_START
        if offset in self._mmio_read_handlers:
            return self._mmio_read_handlers[offset](addr)
        hal_result = self._dispatch_hal_read(addr)
        if hal_result is not None:
            return hal_result
        return None

    def _dispatch_hal_write(self, addr: int, value: int):
        
        if 0x04000000 <= addr <= 0x0400005F:
            if self._ppu:
                self._ppu.write_register(addr, value)
        if 0x04000048 <= addr <= 0x0400004F:
            self._handle_window_write(addr, value)
        if 0x04000020 <= addr <= 0x0400002E:
            self._handle_affine_bg_write(addr, value)
        if 0x04000060 <= addr <= 0x0400008F:
            self._handle_sound_write(addr, value)
        if 0x04000090 <= addr <= 0x040000A7:
            if self._apu:
                self._apu.write_register(addr, value)
        if 0x040000B0 <= addr <= 0x040000EF:
            if self._dma:
                self._handle_dma_write(addr, value)
        if 0x04000100 <= addr <= 0x0400010F:
            if self._timers:
                self._handle_timer_write(addr, value)
        if addr in (0x04000200, 0x04000201,
                    0x04000202, 0x04000203,
                    0x04000208, 0x04000209):
            if self._interrupts:
                self._handle_interrupt_write(addr, value)
        # SIO registers (0x04000120-0x0400012C)
        if 0x04000120 <= addr <= 0x0400012C:
            if self._serial:
                self._serial.write_register(addr, value)

    def _dispatch_hal_read(self, addr: int) -> Optional[int]:
        # Window registers (0x04000048-0x0400004F) — check before generic PPU range
        if 0x04000048 <= addr <= 0x0400004F:
            return self._handle_window_read(addr)
        # PPU registers (0x04000000-0x0400005F) — return live values from PPU
        if 0x04000000 <= addr <= 0x0400005F and self._ppu is not None:
            val16 = self._ppu.read_register(addr & ~1)
            return (val16 >> (8 * (addr & 1))) & 0xFF
        if 0x04000020 <= addr <= 0x0400002E:
            return self._handle_affine_bg_read(addr)
        # Sound registers (0x04000060-0x0400008F, exclusive of affine range)
        if 0x04000060 <= addr <= 0x0400008F:
            return self._handle_sound_read(addr)
        # Interrupt registers: IE (0x04000200), IF (0x04000202), IME (0x04000208)
        if self._interrupts is not None:
            if addr in (0x04000200, 0x04000201):
                return (self._interrupts.ie_reg >> (8 * (addr & 1))) & 0xFF
            if addr in (0x04000202, 0x04000203):
                return (self._interrupts.if_reg >> (8 * (addr & 1))) & 0xFF
            if addr in (0x04000208, 0x04000209):
                return (self._interrupts.ime_reg >> (8 * (addr & 1))) & 0xFF
        if 0x04000100 <= addr <= 0x0400010F:
            if self._timers:
                return self._handle_timer_read(addr)
        if 0x040000B0 <= addr <= 0x040000EF:
            if self._dma:
                return self._handle_dma_read(addr)
        # KEYINPUT (0x04000130) - current key states, active low
        if addr == 0x04000130:
            if self._input:
                return self._input.get_keys() & 0xFF
        # KEYINPUT high byte (0x04000131)
        if addr == 0x04000131:
            if self._input:
                return (self._input.get_keys() >> 8) & 0xFF
        # KEYCNT (0x04000132) - key interrupt control register
        if addr == 0x04000132:
            offset = addr - MemoryMap.IO_START
            return self.io[offset]
        # KEYCNT high byte (0x04000133)
        if addr == 0x04000133:
            offset = addr - MemoryMap.IO_START
            return self.io[offset]
        # SIO registers (0x04000120-0x0400012C)
        if 0x04000120 <= addr <= 0x0400012C:
            if self._serial is not None:
                # Serial.read_register returns 16-bit value; extract the appropriate byte
                val16 = self._serial.read_register(addr & ~1)  # Align to even address
                return (val16 >> (8 * (addr & 1))) & 0xFF
        return None

    def _handle_dma_read(self, addr: int) -> int:
        channel = (addr - 0x040000B0) // 0x0C
        reg_offset = (addr - 0x040000B0) % 0x0C
        if channel < 0 or channel > 3:
            return 0
        ch = self._dma.channels[channel]
        ch.read_from_memory()
        if reg_offset <= 3:
            return (ch.src_addr >> (8 * reg_offset)) & 0xFF
        if reg_offset <= 7:
            return (ch.dst_addr >> (8 * (reg_offset - 4))) & 0xFF
        if reg_offset == 8:
            return ch.count & 0xFF
        if reg_offset == 9:
            return (ch.count >> 8) & 0xFF
        if reg_offset == 10:
            return ch.control & 0xFF
        if reg_offset == 11:
            return (ch.control >> 8) & 0xFF
        return 0

    def _handle_dma_write(self, addr: int, value: int):
        channel = (addr - 0x040000B0) // 0x0C
        reg_offset = (addr - 0x040000B0) % 0x0C
        if channel < 0 or channel > 3:
            return
        ch = self._dma.channels[channel]
        was_enabled = ch.enabled
        ch.read_from_memory()
        if reg_offset == 0:
            ch.src_addr = value
        elif reg_offset == 4:
            ch.dst_addr = value
        elif reg_offset == 8:
            if value > 0xFFFF:
                ch.count = value & 0xFFFF
                ch.control = (value >> 16) & 0xFFFF
                # Write back to memory.io
                b = 0xB0 + (channel * 0x0C)
                self.io[b+8] = ch.count & 0xFF
                self.io[b+9] = (ch.count >> 8) & 0xFF
                self.io[b+10] = ch.control & 0xFF
                self.io[b+11] = (ch.control >> 8) & 0xFF
            else:
                ch.count = value & 0xFFFF
                # Write back to memory.io
                b = 0xB0 + (channel * 0x0C)
                self.io[b+8] = ch.count & 0xFF
                self.io[b+9] = (ch.count >> 8) & 0xFF
        elif reg_offset == 10:
            ch.control = value & 0xFFFF
            # Write back to memory.io
            b = 0xB0 + (channel * 0x0C)
            self.io[b+10] = ch.control & 0xFF
            self.io[b+11] = (ch.control >> 8) & 0xFF
        ch.read_from_memory()
        if ch.enabled and not was_enabled:
            # F732 (A): deferred arming — NO synchronous fire for timing=3 channels.
            # Instead, set a one-shot pending flag that will be consumed at the
            # next instruction boundary (the game loop's dispatch step) or by the
            # mixer thread's FIFO.step() path. This keeps the burst off the main
            # thread so the render HBlank cadence is undisturbed.
            if ch.is_special():
                # Only arm timing=3 (special) channels (1 and 2 for audio FIFO)
                ch.pending_arming = True
            elif ch.is_immediate():
                self._dma.start_transfer(channel)

    def _handle_timer_write(self, addr: int, value: int):
        base = 0x04000100
        if addr < base or addr > 0x0400010F:
            return
        timer_idx = (addr - base) // 4
        reg_offset = (addr - base) % 4
        if timer_idx < 0 or timer_idx > 3:
            return
        if reg_offset == 0:
            # CNT_L: sets the RELOAD only. GBATEK: the live counter is loaded
            # from the reload at the disable->enable edge, which set_control
            # already implements (timers.py:86-87). Setting the live count here
            # made a read of TMxD between a CNT_L write and the enable return
            # the reload — hardware returns the stale/previous counter.
            self._timers.set_reload(timer_idx, value & 0xFFFF)
        elif reg_offset == 2:
            # CNT_H: 16-bit control register
            self._timers.set_control(timer_idx, value & 0xFFFF)

    def _handle_timer_read(self, addr: int) -> Optional[int]:
        base = 0x04000100
        if addr < base or addr > 0x0400010F:
            return None
        timer_idx = (addr - base) // 4
        reg_offset = (addr - base) % 4
        if timer_idx < 0 or timer_idx > 3:
            return None
        count = self._timers.get_timer(timer_idx)
        # Peek pending DMA stall cycles (do NOT drain — drain happens at batch boundary)
        if self._dma is not None:
            for ch in self._dma.channels:
                count += ch.total_pending_stall()
        if reg_offset == 0:
            return count & 0xFF
        elif reg_offset == 1:
            return (count >> 8) & 0xFF
        elif reg_offset == 2:
            return self._timers.get_control(timer_idx) & 0xFF
        elif reg_offset == 3:
            return (self._timers.get_control(timer_idx) >> 8) & 0xFF
        return None


    def _handle_interrupt_write(self, addr: int, value: int):
        # Update io[] buffer for live reads (fixes stale cache bug)
        offset = addr - 0x04000000
        if 0 <= offset < MemoryMap.IO_SIZE:
            # Write byte(s) to io[] buffer
            if addr & 1:
                # Odd address: write high byte
                self.io[offset] = (value >> 8) & 0xFF
            else:
                # Even address: write low byte
                self.io[offset] = value & 0xFF
                # If 16-bit write, also write high byte
                if offset + 1 < MemoryMap.IO_SIZE:
                    self.io[offset + 1] = (value >> 8) & 0xFF
        
        if addr in (0x04000200, 0x04000201):
            self._interrupts.write_ie(value)
        elif addr in (0x04000202, 0x04000203):
            self._interrupts.write_if(value)
        elif addr in (0x04000208, 0x04000209):
            self._interrupts.write_ime(value)

    def _handle_sound_read(self, addr: int) -> int:
        """Read sound register - route to APU."""
        if self._apu is not None and 0x04000060 <= addr <= 0x040000A5:
            return self._apu.read_register(addr)
        return 0

    def _handle_window_read(self, addr: int) -> int:
        offset = addr - MemoryMap.IO_START
        return self.io[offset]

    def _handle_window_write(self, addr: int, value: int):
        """Write to window registers (WIN0H, WIN1H, WIN0V, WIN1V, WININ, WINOUT).
        
        16-bit writes must be preserved - do NOT truncate to 8-bit.
        WININ/WINOUT are 16-bit registers with separate low/high byte meanings.
        """
        offset = addr - MemoryMap.IO_START
        if 0 <= offset < MemoryMap.IO_SIZE:
            # Store full 16-bit value for window registers
            # This is a codegen/runtime integration point - the transpiler generates
            # 16-bit writes to window registers, and we must preserve them.
            if offset in (0x48, 0x4A):  # WININ (0x48), WINOUT (0x4A)
                # 16-bit window control registers
                current = self.io[offset] | (self.io[offset + 1] << 8)
                # Store low byte at current offset, high byte at offset+1
                self.io[offset] = value & 0xFF
                if offset + 1 < MemoryMap.IO_SIZE:
                    self.io[offset + 1] = (value >> 8) & 0xFF
            else:
                # 8-bit window position registers (WIN0H, WIN1H, WIN0V, WIN1V)
                self.io[offset] = value & 0xFF

    def _handle_affine_bg_read(self, addr: int) -> int:
        """Read affine background parameter (byte read - 8-bit only)."""
        base = MemoryMap.IO_START + 0x20
        byte_offset = addr - base
        if 0 <= byte_offset < 16:
            byte_idx = byte_offset % 2
            param_idx = byte_offset // 2
            return self._affine_params[param_idx * 2 + byte_idx]
        return 0

    def _handle_affine_bg_write(self, addr: int, value: int):
        """Write affine background parameter (16-bit)."""
        base = MemoryMap.IO_START + 0x20
        byte_offset = addr - base
        if 0 <= byte_offset < 16:
            param_idx = byte_offset // 2
            self._affine_params[param_idx * 2] = value & 0xFF
            self._affine_params[param_idx * 2 + 1] = (value >> 8) & 0xFF

    def _handle_sound_write(self, addr: int, value: int):
        """Write sound register - route to APU."""
        if self._apu is not None and 0x04000060 <= addr <= 0x040000A5:
            # F669: SOUNDCNT_H (0x04000082) must be masked with 0x770F before storing
            # to match mGBA io.c:366-368. The APU stores the masked value and returns
            # it on read. We also update io[] to match mGBA's state dumps.
            if addr == 0x04000082:  # SOUNDCNT_H
                masked_value = value & 0x770F
                self._apu.write_register(addr, masked_value)
                # Update io[] with the masked value so state dumps match mGBA
                offset = addr - MemoryMap.IO_START
                self.io[offset] = masked_value & 0xFF
                self.io[offset + 1] = (masked_value >> 8) & 0xFF
            else:
                self._apu.write_register(addr, value)

    def _get_rom_addr(self, addr: int) -> int:
        if addr < MemoryMap.ROM_START or addr > 0x0EFFFFFF:
            return -1

        offset = (addr - MemoryMap.ROM_START) % self.rom_mirror_size
        if offset >= self.rom_mirror_size:
            return -1
        return offset

    def _rom_padded(self, rom_addr: int, n: int) -> int:
        """Read n little-endian bytes at rom_addr, zero past the file (F510).

        mGBA maps the ROM into a power-of-two zero-filled buffer: [0,
        rom_size) is file data, [rom_size, rom_mirror_size) is unprogrammed
        space reading 0x00. Our old bounds fell to the stateful open-bus
        (0x84/0xEA patterns) — measured on 128kb-boundary, whose table rows
        past the 88KB file diverged from the golden.
        """
        val = 0
        for i in range(n):
            b = self.rom[rom_addr + i] if rom_addr + i < self.rom_size else 0
            val |= b << (8 * i)
        return val

    def _vram_offset(self, addr: int) -> int:
        """In-range VRAM offset for an address in 0x06000000-0x06FFFFFF.

        mGBA memory.c LOAD_VRAM/STORE_VRAM mask addresses past the 96 KB of VRAM with
        & 0x17FFC, so 0x06018000 aliases VRAM 0x10000 (the old `offset -= 0x18000`
        aliased it to VRAM 0). The hw-test ROM vram-mirror asserts this directly:
        it writes 0x06018000 and reads the value back at 0x06010000.
        """
        offset = addr & 0x0001FFFF
        if offset < MemoryMap.VRAM_SIZE:
            return offset
        # mGBA also rejects 0x18000-0x1BFFF in the bitmap modes: LOAD_VRAM/STORE_VRAM log
        # "Bad VRAM" and read 0 / discard the write. Return -1 so the caller can do that.
        if (offset & 0x0001C000) == 0x00018000 and (self.io[0x00] & 0x07) >= 3:
            return -1
        # mGBA masks by access width: the 8-bit path uses & 0x17FFF
        # (memory.c:688) and only the 32-bit macros use & 0x17FFC (memory.c:413,783).
        # Masking a *byte* offset with 0x17FFC clears bits 0-1 and aliases each
        # 4-byte group to one byte — that made vram-mirror's CRC wrong. Aligned
        # 16/32-bit accesses already have bits 0-1 clear, so 0x17FFF is right for all.
        return offset & 0x00017FFF

    def _map_address(self, addr: int) -> int:
        # GBA memory map: BIOS (0x0000-0x3FFF) is read-only; writes ignored.
        # Small addresses are NOT remapped to MMIO — that corrupts ROMs (e.g. rates)
        # whose IWRAM code legitimately uses small values as buffer pointers.
        if 0x00000000 <= addr <= 0x01FFFFFF:
            return addr & 0x00003FFF

        if 0x02000000 <= addr <= 0x02FFFFFF:
            return (addr & 0x0003FFFF) | 0x02000000

        if 0x03000000 <= addr <= 0x03FFFFFF:
            return (addr & 0x00007FFF) | 0x03000000

        if 0x04000000 <= addr <= 0x04FFFFFF:
            return (addr & 0x000003FF) | 0x04000000

        if 0x05000000 <= addr <= 0x05FFFFFF:
            return (addr & 0x000003FF) | 0x05000000

        if 0x06000000 <= addr <= 0x06FFFFFF:
            off = self._vram_offset(addr)
            # -1 is a bitmap-mode bad access; leave it un-mapped so the VRAM sites,
            # which know read-vs-write, can return 0 / discard.
            return addr if off < 0 else (off | 0x06000000)

        if 0x07000000 <= addr <= 0x07FFFFFF:
            return (addr & 0x000003FF) | 0x07000000

        return addr

    def read_u8(self, addr: int) -> int:
        addr &= 0xFFFFFFFF
        addr = self._map_address(addr)
        page = addr >> 24

        # Check read hooks BEFORE reading
        if hasattr(self, '_hook_manager') and self._hook_manager:
            _hook_value = self._hook_manager.check_read_hook(addr)
            if _hook_value is not None:
                return _hook_value

        # Page-table dispatch - order by data-read frequency
        if page == 0x04:  # IO (hottest - VBlank/VCOUNT polling loops)
            offset = addr - MemoryMap.IO_START
            result = self._dispatch_mmio_read(addr)
            if result is not None:
                self.open_bus = result & 0xFF
                return result & 0xFF
            value = self.io[offset]
            self.open_bus = value
            return value

        if 0x08 <= page <= 0x0D:  # ROM (lookup tables, tile data)
            rom_addr = self._get_rom_addr(addr)
            if rom_addr >= 0:
                # F510: [rom_size, rom_mirror_size) is unprogrammed flash reading
                # 0x00 (mGBA's zero-filled power-of-two buffer), not open-bus.
                value = self.rom[rom_addr] if rom_addr < self.rom_size else 0
                self.open_bus = value
                return value

        if page == 0x03:  # IWRAM (stack variables)
            offset = addr - MemoryMap.IWRAM_START
            value = self.iwram[offset]
            self.open_bus = value
            return value

        if page == 0x02:  # EWRAM (heap data)
            offset = addr - MemoryMap.EWRAM_START
            value = self.ewram[offset]
            self.open_bus = value
            return value

        if page == 0x06:  # VRAM
            offset = self._vram_offset(addr)
            if offset < 0:  # bitmap-mode bad access
                self.open_bus = 0
                return 0
            value = self.vram[offset]
            self.open_bus = value
            return value

        if page == 0x05:  # Palette
            offset = addr - MemoryMap.PALETTE_START
            value = self.palette[offset]
            self.open_bus = value
            return value

        if page == 0x07:  # OAM
            offset = addr - MemoryMap.OAM_START
            value = self.oam[offset]
            self.open_bus = value
            return value

        if page == 0x00:  # BIOS
            offset = addr - MemoryMap.BIOS_START
            value = self.bios[offset]
            self.open_bus = value
            return value

        if page == 0x0E:  # SRAM or ROM mirror
            if MemoryMap.SRAM_START <= addr <= MemoryMap.SRAM_END:
                offset = addr - MemoryMap.SRAM_START
                if offset < len(self.sram):
                    value = self.sram[offset]
                    self.open_bus = value
                    return value
            # Fall through to ROM mirror
            rom_addr = self._get_rom_addr(addr)
            if rom_addr >= 0 and self.rom:
                # F510: mirror-window padding reads 0x00 (see _rom_padded).
                value = self.rom[rom_addr] if rom_addr < self.rom_size else 0
                self.open_bus = value
                return value

        return self.open_bus & 0xFF

    def _buffer_for_addr(self, addr: int, _mapped: bool = False) -> tuple[bytearray, int]:
        if not _mapped:
            addr = self._map_address(addr)
        page = addr >> 24

        # Page-table dispatch - order by instruction-fetch frequency
        if 0x08 <= page <= 0x0D:  # ROM (hottest - instruction fetches)
            rom_addr = self._get_rom_addr(addr)
            if 0 <= rom_addr < self.rom_size:
                return self.rom, rom_addr
        if page == 0x03:  # IWRAM
            return self.iwram, addr - MemoryMap.IWRAM_START
        if page == 0x02:  # EWRAM
            return self.ewram, addr - MemoryMap.EWRAM_START
        if page == 0x04:  # IO
            return self.io, addr - MemoryMap.IO_START
        if page == 0x05:  # Palette
            return self.palette, addr - MemoryMap.PALETTE_START
        if page == 0x06:  # VRAM
            off = self._vram_offset(addr)
            if off < 0:  # bitmap-mode bad access
                return None, 0
            return self.vram, off
        if page == 0x07:  # OAM
            return self.oam, addr - MemoryMap.OAM_START
        if page == 0x0E:  # SRAM
            if MemoryMap.SRAM_START <= addr <= MemoryMap.SRAM_END:
                return self.sram, addr - MemoryMap.SRAM_START
        return None, 0

    def read_bytes(self, addr: int, length: int) -> bytes:
        """Read a contiguous byte range from memory.

        Used by BIOS decompression SWIs (LZ77/Huffman/RLE) that need bulk access.
        Handles cross-region reads by falling back to per-byte reads when the
        requested range crosses a memory boundary or extends past the buffer end.
        """
        addr &= 0xFFFFFFFF
        buf, start = self._buffer_for_addr(addr)
        if buf is not None:
            end = min(start + length, len(buf))
            if end > start:
                return bytes(buf[start:end])
        out = bytearray()
        for i in range(length):
            out.append(self.read_u8(addr + i))
        return bytes(out)

    def _read_mgba_debug_u16(self, addr):
        """Handle 16-bit reads from mGBA debug register space (0x04FFF000-0x04FFFFFF)."""
        if addr == 0x04FFF780:
            return 0x1DEA if self._mgba_debug_enabled else 0
        return 0

    def _write_mgba_debug_u16(self, addr, value):
        """Handle 16-bit writes to mGBA debug register space (0x04FFF000-0x04FFFFFF)."""
        if addr == 0x04FFF780:
            if value == 0xC0DE:
                self._mgba_debug_enabled = True

    def read_u16(self, addr: int) -> int:
        addr &= 0xFFFFFFFF
        page = addr >> 24

        # mGBA debug registers — must intercept before standard I/O mapping
        if 0x04FFF000 <= addr <= 0x04FFFFFF:
            return self._read_mgba_debug_u16(addr)

        # IO — preserve _dispatch_mmio_read for correctness
        if page == 0x04:
            offset = (addr - MemoryMap.IO_START) & 0x000003FF
            result = self._dispatch_mmio_read(addr)
            if result is not None:
                self.open_bus = result & 0xFF
                lo = result & 0xFF
            else:
                lo = self.io[offset]
                self.open_bus = lo
            result_hi = self._dispatch_mmio_read(addr + 1)
            if result_hi is not None:
                hi = result_hi & 0xFF
            else:
                hi = self.io[offset + 1] if (offset + 1) < len(self.io) else lo
            return lo | (hi << 8)

        # ROM — instruction fetches and lookup tables
        if 0x08 <= page <= 0x0D:
            rom_addr = self._get_rom_addr(addr)
            if 0 <= rom_addr < self.rom_mirror_size and rom_addr + 2 <= self.rom_mirror_size:
                # F510: zero-padding past the file within the mirror region.
                return self._rom_padded(rom_addr, 2)
            # fall through to fallback

        # IWRAM — stack variables
        if page == 0x03:
            offset = addr & 0x00007FFF
            return self.iwram[offset] | (self.iwram[offset + 1] << 8)

        # EWRAM — heap data
        if page == 0x02:
            offset = addr & 0x0003FFFF
            return self.ewram[offset] | (self.ewram[offset + 1] << 8)

        # VRAM — tile/pixel data
        if page == 0x06:
            offset = self._vram_offset(addr)
            if offset < 0:  # bitmap-mode bad access
                return 0
            return self.vram[offset] | (self.vram[offset + 1] << 8)

        # Palette RAM
        if page == 0x05:
            offset = addr & 0x000003FF
            return self.palette[offset] | (self.palette[offset + 1] << 8)

        # OAM
        if page == 0x07:
            offset = addr & 0x000003FF
            return self.oam[offset] | (self.oam[offset + 1] << 8)

        # BIOS
        if page == 0x00:
            offset = addr & 0x00003FFF
            return self.bios[offset] | (self.bios[offset + 1] << 8)

        # Fallback for unmapped addresses — use original path
        mapped = self._map_address(addr)
        if MemoryMap.IO_START <= mapped <= MemoryMap.IO_END:
            lo = self.read_u8(mapped)
            hi = self.read_u8(mapped + 1)
            return lo | (hi << 8)
        buf, start = self._buffer_for_addr(mapped, _mapped=True)
        # F610-2: Check that start+1 is in-bounds before direct access.
        # If the buffer exists but start+1 is past the end, fall through to
        # read_u8() which handles open-bus semantics correctly.
        if buf is not None and start + 1 < len(buf):
            return buf[start] | (buf[start + 1] << 8)
        # F610-2: Use read_u8() for ROM fallback — each byte access handles
        # open-bus semantics (F510: 0x00 in [rom_size, rom_mirror_size)).
        # Direct array access (self.rom[...]) crashes on spanning reads at
        # the ROM's last byte (e.g., u16 at 0x0801FFF where +1 exceeds array).
        lo = self.read_u8(mapped)
        hi = self.read_u8(mapped + 1)
        return lo | (hi << 8)
    
    def read_u32(self, addr: int) -> int:
        """Read 32-bit unsigned value"""
        addr &= 0xFFFFFFFF
        page = addr >> 24

        # mGBA debug registers
        if 0x04FFF000 <= addr <= 0x04FFFFFF:
            lo = self._read_mgba_debug_u16(addr)
            hi = self._read_mgba_debug_u16(addr + 2)
            return lo | (hi << 16)

        # IO — preserve _dispatch_mmio_read for correctness
        if page == 0x04:
            offset = (addr - MemoryMap.IO_START) & 0x000003FF
            b0 = self._dispatch_mmio_read(addr)
            if b0 is not None:
                self.open_bus = b0 & 0xFF
                lo = b0 & 0xFF
            else:
                lo = self.io[offset]
                self.open_bus = lo
            b1 = self._dispatch_mmio_read(addr + 1)
            if b1 is not None:
                hi = b1 & 0xFF
            else:
                hi = self.io[offset + 1] if (offset + 1) < len(self.io) else lo
            b2 = self._dispatch_mmio_read(addr + 2)
            if b2 is not None:
                b2_val = b2 & 0xFF
            else:
                b2_val = self.io[offset + 2] if (offset + 2) < len(self.io) else lo
            b3 = self._dispatch_mmio_read(addr + 3)
            if b3 is not None:
                b3_val = b3 & 0xFF
            else:
                b3_val = self.io[offset + 3] if (offset + 3) < len(self.io) else lo
            return lo | (hi << 8) | (b2_val << 16) | (b3_val << 24)

        # ROM — instruction fetches and lookup tables
        if 0x08 <= page <= 0x0D:
            rom_addr = self._get_rom_addr(addr)
            if 0 <= rom_addr < self.rom_mirror_size and rom_addr + 4 <= self.rom_mirror_size:
                # F510: zero-padding past the file within the mirror region.
                return self._rom_padded(rom_addr, 4)
            # fall through to fallback

        # IWRAM — stack variables
        if page == 0x03:
            offset = addr & 0x00007FFF
            if offset + 4 <= len(self.iwram):
                return (self.iwram[offset] | (self.iwram[offset + 1] << 8) |
                        (self.iwram[offset + 2] << 16) | (self.iwram[offset + 3] << 24))
            # fall through to fallback

        # EWRAM — heap data
        if page == 0x02:
            offset = addr & 0x0003FFFF
            if offset + 4 <= len(self.ewram):
                return (self.ewram[offset] | (self.ewram[offset + 1] << 8) |
                        (self.ewram[offset + 2] << 16) | (self.ewram[offset + 3] << 24))
            # fall through to fallback

        # VRAM — tile/pixel data
        if page == 0x06:
            offset = self._vram_offset(addr)
            if offset < 0:  # bitmap-mode bad access
                return 0
            if offset + 4 <= len(self.vram):
                return (self.vram[offset] | (self.vram[offset + 1] << 8) |
                        (self.vram[offset + 2] << 16) | (self.vram[offset + 3] << 24))
            # fall through to fallback

        # Palette RAM
        if page == 0x05:
            offset = addr & 0x000003FF
            if offset + 4 <= len(self.palette):
                return (self.palette[offset] | (self.palette[offset + 1] << 8) |
                        (self.palette[offset + 2] << 16) | (self.palette[offset + 3] << 24))
            # fall through to fallback

        # OAM
        if page == 0x07:
            offset = addr & 0x000003FF
            if offset + 4 <= len(self.oam):
                return (self.oam[offset] | (self.oam[offset + 1] << 8) |
                        (self.oam[offset + 2] << 16) | (self.oam[offset + 3] << 24))
            # fall through to fallback

        # BIOS
        if page == 0x00:
            offset = addr & 0x00003FFF
            if offset + 4 <= len(self.bios):
                return (self.bios[offset] | (self.bios[offset + 1] << 8) |
                        (self.bios[offset + 2] << 16) | (self.bios[offset + 3] << 24))
            # fall through to fallback

        # Fallback for unmapped addresses — use original path
        mapped = self._map_address(addr)
        if MemoryMap.IO_START <= mapped <= MemoryMap.IO_END:
            b0 = self.read_u8(mapped)
            b1 = self.read_u8(mapped + 1)
            b2 = self.read_u8(mapped + 2)
            b3 = self.read_u8(mapped + 3)
            return b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)
        buf, off = self._buffer_for_addr(mapped, _mapped=True)
        if buf is not None and off + 4 <= len(buf):
            return (buf[off] | (buf[off + 1] << 8) |
                    (buf[off + 2] << 16) | (buf[off + 3] << 24))
        b0 = self.read_u8(mapped)
        b1 = self.read_u8(mapped + 1)
        b2 = self.read_u8(mapped + 2)
        b3 = self.read_u8(mapped + 3)
        return b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)
    def write_u8(self, addr: int, value: int, _from_multibyte: bool = False):
        addr &= 0xFFFFFFFF
        value &= 0xFF
        if not (0x04000000 <= addr <= 0x07FFFFFF):
            addr = self._map_address(addr)

        # Check write hooks BEFORE writing
        if hasattr(self, '_hook_manager') and self._hook_manager:
            self._hook_manager.check_write_hook(addr, value)

        if MemoryMap.BIOS_START <= addr <= MemoryMap.BIOS_END:
            return

        if MemoryMap.EWRAM_START <= addr <= MemoryMap.EWRAM_END:
            offset = addr - MemoryMap.EWRAM_START
            self.ewram[offset] = value
            self.open_bus = value
            return

        if MemoryMap.IWRAM_START <= addr <= MemoryMap.IWRAM_END:
            offset = addr - MemoryMap.IWRAM_START
            self.iwram[offset] = value
            self.open_bus = value
            return

        if MemoryMap.IO_START <= addr <= MemoryMap.IO_END:
            offset = addr - MemoryMap.IO_START
            # F620: Discard writes to undefined IO addresses (open-bus).
            # mGBA's io write switch (io.c:311-477) handles only defined registers.
            # Writes to undefined addresses are discarded (io[] stays 0x00).
            # Defined IO register map (from _dispatch_hal_write/_dispatch_hal_read):
            #   0x00-0x5F: PPU registers
            #   0x20-0x2E: Affine background parameters
            #   0x48-0x4F: Window registers
            #   0x60-0x8F: Sound control registers (APU)
            #   0x90-0x9F: WAVE_RAM (APU) - stored in APU, not io[]
            #   0xA0-0xA7: FIFO registers (APU) - stored in APU, not io[]
            #   0xB0-0xEF: DMA registers
            #   0x100-0x10F: Timer registers
            #   0x120-0x12C: SIO registers
            #   0x130-0x133: KEYINPUT/KEYCNT
            #   0x200-0x203: IE/IF interrupt registers
            #   0x208-0x209: IME register
            # Undefined: 0x56-0x5F, 0x8A-0x8F, 0xA8-0xAF, 0xF0-0xFF, 0x110-0x11F,
            #            0x134-0x1FF, 0x204-0x207, 0x20A-0x2FF, 0x302-0x7FF
            # For WAVE_RAM (0x90-0x9F) and FIFO (0xA0-0xA7): APU handles storage,
            # so we still dispatch but do NOT persist to io[] (mGBA-correct).
            is_defined = (
                0x00 <= offset <= 0x5F or  # PPU
                0x60 <= offset <= 0x8F or  # Sound control
                0x90 <= offset <= 0x9F or  # WAVE_RAM (APU-managed)
                0xA0 <= offset <= 0xA7 or  # FIFO (APU-managed)
                0xB0 <= offset <= 0xEF or  # DMA
                0x100 <= offset <= 0x10F or  # Timers
                0x120 <= offset <= 0x12C or  # SIO
                offset in (0x130, 0x131, 0x132, 0x133) or  # KEYINPUT/KEYCNT
                offset in (0x200, 0x201, 0x202, 0x203) or  # IE/IF
                offset in (0x208, 0x209)  # IME
            )
            if not is_defined:
                # Undefined IO address: discard write (mGBA-correct open-bus behavior)
                self.open_bus = value
                return
            # Defined address: persist to io[] UNLESS APU-managed (WAVE_RAM/FIFO).
            # For WAVE_RAM (0x90-0x9F) and FIFO (0xA0-0xA7), the APU handler stores
            # the data separately. mGBA's io[] stays 0x00 for these addresses.
            if not (0x90 <= offset <= 0xA7):
                self.io[offset] = value
            self.open_bus = value
            if not _from_multibyte:
                reg_base = addr & ~1
                base_offset = reg_base - MemoryMap.IO_START
                merged = self.io[base_offset] | (self.io[base_offset + 1] << 8)
                self._dispatch_hal_write(reg_base, merged)
            return

        if MemoryMap.PALETTE_START <= addr <= MemoryMap.PALETTE_END:
            offset = addr - MemoryMap.PALETTE_START
            self.palette[offset] = value

            self.open_bus = value
            return

        if MemoryMap.VRAM_START <= addr <= 0x06FFFFFF:
            offset = self._vram_offset(addr)
            if offset < 0:  # bitmap-mode bad access: write discarded
                self.open_bus = value
                return
            self.vram[offset] = value
            self.open_bus = value
            return

        if MemoryMap.OAM_START <= addr <= MemoryMap.OAM_END:
            offset = addr - MemoryMap.OAM_START
            self.oam[offset] = value
            self.open_bus = value
            return

        if MemoryMap.SRAM_START <= addr <= MemoryMap.SRAM_END:
            offset = addr - MemoryMap.SRAM_START
            if offset < len(self.sram):
                self.sram[offset] = value
                self.open_bus = value
                return

        if MemoryMap.ROM_START <= addr <= 0x0EFFFFFF:
            return

    def write_u16(self, addr: int, value: int):
        addr &= 0xFFFFFFFF
        value &= 0xFFFF

        # mGBA debug registers
        if 0x04FFF000 <= addr <= 0x04FFFFFF:
            self._write_mgba_debug_u16(addr, value)
            return

        mapped_addr = self._map_address(addr)
        if 0x04000020 <= mapped_addr <= 0x0400002E and mapped_addr % 2 == 0:
            base = MemoryMap.IO_START + 0x20
            byte_offset = mapped_addr - base
            param_idx = byte_offset // 2
            self._affine_params[param_idx * 2] = value & 0xFF
            self._affine_params[param_idx * 2 + 1] = (value >> 8) & 0xFF
            self._dispatch_hal_write(mapped_addr, value)
            return

        self.write_u8(mapped_addr, value & 0xFF, _from_multibyte=True)
        self.write_u8(mapped_addr + 1, (value >> 8) & 0xFF, _from_multibyte=True)

        if MemoryMap.IO_START <= mapped_addr <= MemoryMap.IO_END:
            self._dispatch_hal_write(mapped_addr, value)

    def write_u32(self, addr: int, value: int):
        addr &= 0xFFFFFFFF
        value &= 0xFFFFFFFF

        # mGBA debug registers
        if 0x04FFF000 <= addr <= 0x04FFFFFF:
            self._write_mgba_debug_u16(addr, value & 0xFFFF)
            self._write_mgba_debug_u16(addr + 2, (value >> 16) & 0xFFFF)
            return

        mapped_addr = self._map_address(addr)
        if MemoryMap.IO_START <= mapped_addr <= MemoryMap.IO_END:
            # GBA MMIO registers are 16-bit. A 32-bit write is split into two
            # 16-bit writes: lower 16 bits to the base register, upper 16 bits
            # to base+2. This matches hardware behavior and is required for DMA
            # count+control writes (e.g., STR 0xB6000040 to DMA0CNT sets
            # count=0x0040 and control=0xB600).
            lo = value & 0xFFFF
            hi = (value >> 16) & 0xFFFF
            self.write_u8(mapped_addr, lo & 0xFF, _from_multibyte=True)
            self.write_u8(mapped_addr + 1, (lo >> 8) & 0xFF, _from_multibyte=True)
            self._dispatch_hal_write(mapped_addr, lo)
            self.write_u8(mapped_addr + 2, hi & 0xFF, _from_multibyte=True)
            self.write_u8(mapped_addr + 3, (hi >> 8) & 0xFF, _from_multibyte=True)
            self._dispatch_hal_write(mapped_addr + 2, hi)
            return

        self.write_u8(mapped_addr, value & 0xFF, _from_multibyte=True)
        self.write_u8(mapped_addr + 1, (value >> 8) & 0xFF, _from_multibyte=True)
        self.write_u8(mapped_addr + 2, (value >> 16) & 0xFF, _from_multibyte=True)
        self.write_u8(mapped_addr + 3, (value >> 24) & 0xFF, _from_multibyte=True)

    def load_rom(self, path: str):
        with open(path, "rb") as f:
            rom_data = f.read()

        self.load_rom_data(rom_data)

    def load_rom_data(self, data):
        if isinstance(data, str):
            data = data.encode("latin-1")
        self.rom = _array.array('B', data)
        self.rom_size = len(data)
        _ms = 1
        while _ms < self.rom_size:
            _ms <<= 1
        self.rom_mirror_size = max(_ms, 1)
        self._warn_unsupported_save_chip(data)

    # Cartridge save type, from the header byte at ROM offset 0x1A4 (the same field
    # mGBA reads in interface.h:53-58). We model SRAM only.
    _SAVE_CHIPS = {0: "SRAM", 1: "EEPROM", 2: "Flash 64K", 3: "Flash 128K"}

    def _warn_unsupported_save_chip(self, data):
        """Report a save chip we do not implement instead of silently substituting SRAM.

        0x0E000000-0x0E007FFF is served from `self.sram`, so an EEPROM/Flash ROM's
        reads and writes succeed and look correct while the protocol it actually
        needs (command/ID modes, sector erase, the address-line handshake) is absent.
        A game would corrupt its save. Report the chip once; do not crash a ROM that
        currently renders correctly.
        """
        if len(data) < 0x1A5:
            return
        chip_id = data[0x1A4]
        chip = self._SAVE_CHIPS.get(chip_id)
        if chip is None or chip == "SRAM":
            return
        sys.stderr.write(
            f"WARNING: save chip {chip} is not implemented (header 0x080001A4=0x{chip_id:02X}); "
            f"0x0E000000-0x0E007FFF is served as SRAM, so save-protocol behaviour is wrong\n"
        )
        sys.stderr.flush()

    def get_io_register(self, offset: int) -> int:
        if 0 <= offset < MemoryMap.IO_SIZE:
            return self.io[offset]
        return 0

    def set_io_register(self, offset: int, value: int):
        if 0 <= offset < MemoryMap.IO_SIZE:
            self.io[offset] = value & 0xFF


class MemoryDump:
    """Utility for dumping and comparing memory state."""

    def __init__(self, memory: "Memory"):
        self.memory = memory
        self.dump_dir = None

    def set_dump_directory(self, directory: str):
        """Set the output directory for dump files."""
        self.dump_dir = directory

    def dump_all_memory(self, frame: int = None) -> dict:
        """
        Dump all memory regions to a dictionary.

        Returns:
            dict containing all memory regions
        """
        dump = {
            "timestamp": frame if frame is not None else "unknown",
            "bios": list(self.memory.bios),
            "ewram": list(self.memory.ewram),
            "iwram": list(self.memory.iwram),
            "palette": list(self.memory.palette),
            "vram": list(self.memory.vram),
            "oam": list(self.memory.oam),
            "sram": list(self.memory.sram),
            "affine_params": list(self.memory._affine_params),
            "open_bus": self.memory.open_bus,
        }

        # Add ROM if loaded
        if self.memory.rom:
            dump["rom"] = list(self.memory.rom)

        return dump

    def dump_memory_regions(self, regions: list[str], frame: int = None) -> dict:
        """
        Dump specific memory regions.

        Args:
            regions: List of region names to dump (bios, ewram, iwram, palette, vram, oam, sram)
            frame: Optional frame number for timestamp
        """
        dump = {"timestamp": frame if frame is not None else "unknown"}

        for region in regions:
            if region == "bios":
                dump["bios"] = list(self.memory.bios)
            elif region == "ewram":
                dump["ewram"] = list(self.memory.ewram)
            elif region == "iwram":
                dump["iwram"] = list(self.memory.iwram)
            elif region == "palette":
                dump["palette"] = list(self.memory.palette)
            elif region == "vram":
                dump["vram"] = list(self.memory.vram)
            elif region == "oam":
                dump["oam"] = list(self.memory.oam)
            elif region == "sram":
                dump["sram"] = list(self.memory.sram)

        return dump

    def save_memory_dump(self, dump: dict, filename: str = None) -> str:
        """
        Save memory dump to JSON file.

        Args:
            dump: Memory dump dictionary
            filename: Optional filename (without extension)

        Returns:
            Path to saved file
        """
        import json

        if self.dump_dir is None:
            raise ValueError("No dump directory set. Call set_dump_directory() first.")

        if filename is None:
            filename = f"memory_dump_{dump.get('timestamp', 'unknown')}"

        # Ensure directory exists
        import os
        os.makedirs(self.dump_dir, exist_ok=True)

        filepath = os.path.join(self.dump_dir, f"{filename}.json")
        with open(filepath, "w") as f:
            json.dump(dump, f, indent=2)

        return filepath

    def diff_memory(self, dump1: dict, dump2: dict, threshold: float = 0.0) -> dict:
        """
        Compare two memory dumps and find differences.

        Args:
            dump1: First memory dump
            dump2: Second memory dump
            threshold: Byte value threshold for comparison (0 = exact match)

        Returns:
            dict with difference summary
        """
        differences = []

        # Regions to compare (exclude ROM which may be large)
        regions = ["bios", "ewram", "iwram", "palette", "vram", "oam", "sram", "affine_params"]

        for region in regions:
            if region not in dump1 or region not in dump2:
                continue

            data1 = dump1[region]
            data2 = dump2[region]

            if len(data1) != len(data2):
                differences.append({
                    "region": region,
                    "type": "size_mismatch",
                    "data1_size": len(data1),
                    "data2_size": len(data2),
                })
                continue

            diff_count = 0
            for i, (b1, b2) in enumerate(zip(data1, data2)):
                if b1 != b2:
                    diff_count += 1

            if diff_count > 0:
                diff_pct = (diff_count / len(data1)) * 100
                differences.append({
                    "region": region,
                    "diff_count": diff_count,
                    "total_bytes": len(data1),
                    "diff_percentage": round(diff_pct, 2),
                })

        return {
            "total_regions_compared": len(regions),
            "differences_found": len(differences),
            "differences": differences,
        }

    def save_diff_report(self, diff_result: dict, filename: str = None) -> str:
        """
        Save memory diff report to text file.

        Args:
            diff_result: Result of diff_memory()
            filename: Optional filename (without extension)
        """
        import os
        if self.dump_dir is None:
            raise ValueError("No dump directory set.")

        if filename is None:
            filename = "memory_diff_report"

        filepath = os.path.join(self.dump_dir, f"{filename}.txt")
        with open(filepath, "w") as f:
            f.write("Memory Comparison Report\n")
            f.write("=" * 60 + "\n\n")
            f.write(f"Total regions compared: {diff_result['total_regions_compared']}\n")
            f.write(f"Differences found: {diff_result['differences_found']}\n\n")

            if diff_result["differences"]:
                f.write("Differences:\n")
                f.write("-" * 60 + "\n")
                for diff in diff_result["differences"]:
                    f.write(f"\nRegion: {diff['region']}\n")
                    if diff.get("type") == "size_mismatch":
                        f.write(f"  - Size mismatch: {diff['data1_size']} vs {diff['data2_size']}\n")
                    else:
                        f.write(f"  - Different bytes: {diff['diff_count']}/{diff['total_bytes']}\n")
                        f.write(f"  - Difference: {diff['diff_percentage']}%\n")
            else:
                f.write("\nNo differences found.\n")

        return filepath
