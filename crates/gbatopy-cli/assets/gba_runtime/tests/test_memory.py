"""Memory subsystem unit tests for GBAtoPy.

Tests cover all memory regions, read/write widths, address mirroring,
MMIO dispatch, and boundary conditions.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from memory import Memory
from ppu import PPU


def test_bios_region_round_trip():
    """BIOS region: write_u8 then read_u8 round-trip."""
    memory = Memory()
    
    # Write to BIOS at base address
    memory.write_u8(0x00000000, 0xAB)
    
    # Read back - BIOS is read-only, write should be ignored
    # But we verify the memory subsystem handles the address correctly
    result = memory.read_u8(0x00000000)
    
    # BIOS[0] is initialized to 0xEA (BARMEM setup)
    # Writes to BIOS are ignored, so we get the initial value
    assert result == 0xEA, f"Expected 0xEA (BIOS read-only), got 0x{result:02X}"
    
    print("✓ test_bios_region_round_trip passed")


def test_ewram_region_round_trip():
    """EWRAM region: write_u8 then read_u8 round-trip."""
    memory = Memory()
    
    # Write to EWRAM at base address
    memory.write_u8(0x02000000, 0xCD)
    
    # Read back
    result = memory.read_u8(0x02000000)
    
    assert result == 0xCD, f"Expected 0xCD, got 0x{result:02X}"
    
    print("✓ test_ewram_region_round_trip passed")


def test_iwram_region_round_trip():
    """IWRAM region: write_u8 then read_u8 round-trip."""
    memory = Memory()
    
    # Write to IWRAM at base address
    memory.write_u8(0x03000000, 0xEF)
    
    # Read back
    result = memory.read_u8(0x03000000)
    
    assert result == 0xEF, f"Expected 0xEF, got 0x{result:02X}"
    
    print("✓ test_iwram_region_round_trip passed")


def test_io_region_round_trip():
    """IO region: write_u8 then read_u8 round-trip."""
    memory = Memory()
    
    # Write to IO at DISPCNT address
    memory.write_u8(0x04000000, 0x12)
    
    # Read back
    result = memory.read_u8(0x04000000)
    
    assert result == 0x12, f"Expected 0x12, got 0x{result:02X}"
    
    print("✓ test_io_region_round_trip passed")


def test_palette_region_round_trip():
    """Palette region: write_u8 then read_u8 round-trip."""
    memory = Memory()
    
    # Write to palette at base address
    memory.write_u8(0x05000000, 0x34)
    
    # Read back
    result = memory.read_u8(0x05000000)
    
    assert result == 0x34, f"Expected 0x34, got 0x{result:02X}"
    
    print("✓ test_palette_region_round_trip passed")


def test_vram_region_round_trip():
    """VRAM region: write_u8 then read_u8 round-trip."""
    memory = Memory()
    
    # Write to VRAM at base address
    memory.write_u8(0x06000000, 0x56)
    
    # Read back
    result = memory.read_u8(0x06000000)
    
    assert result == 0x56, f"Expected 0x56, got 0x{result:02X}"
    
    print("✓ test_vram_region_round_trip passed")


def test_oam_region_round_trip():
    """OAM region: write_u8 then read_u8 round-trip."""
    memory = Memory()
    
    # Write to OAM at base address
    memory.write_u8(0x07000000, 0x78)
    
    # Read back
    result = memory.read_u8(0x07000000)
    
    assert result == 0x78, f"Expected 0x78, got 0x{result:02X}"
    
    print("✓ test_oam_region_round_trip passed")


def test_sram_region_round_trip():
    """SRAM region: write_u8 then read_u8 round-trip."""
    memory = Memory()
    
    # Write to SRAM at base address
    memory.write_u8(0x0E000000, 0x9A)
    
    # Read back
    result = memory.read_u8(0x0E000000)
    
    assert result == 0x9A, f"Expected 0x9A, got 0x{result:02X}"
    
    print("✓ test_sram_region_round_trip passed")


def test_u16_round_trip():
    """16-bit write/read round-trip on EWRAM."""
    memory = Memory()
    
    # Write 16-bit value
    memory.write_u16(0x02000000, 0x1234)
    
    # Read back
    result = memory.read_u16(0x02000000)
    
    assert result == 0x1234, f"Expected 0x1234, got 0x{result:04X}"
    
    print("✓ test_u16_round_trip passed")


def test_u32_round_trip():
    """32-bit write/read round-trip on EWRAM."""
    memory = Memory()
    
    # Write 32-bit value
    memory.write_u32(0x02000000, 0x12345678)
    
    # Read back
    result = memory.read_u32(0x02000000)
    
    assert result == 0x12345678, f"Expected 0x12345678, got 0x{result:08X}"
    
    print("✓ test_u32_round_trip passed")


def test_u32_as_two_u16_little_endian():
    """32-bit write, read as two 16-bit values (little-endian)."""
    memory = Memory()
    
    # Write 32-bit value (little-endian: low word first)
    memory.write_u32(0x02000000, 0x12345678)
    
    # Read as two 16-bit values
    low = memory.read_u16(0x02000000)   # Should be 0x5678
    high = memory.read_u16(0x02000002)  # Should be 0x1234
    
    assert low == 0x5678, f"Expected low word 0x5678, got 0x{low:04X}"
    assert high == 0x1234, f"Expected high word 0x1234, got 0x{high:04X}"
    
    print("✓ test_u32_as_two_u16_little_endian passed")


def test_iwram_mirroring():
    """IWRAM mirror: write at 0x03000000, read at 0x03008000."""
    memory = Memory()
    
    # Write to IWRAM base
    memory.write_u8(0x03000000, 0xAA)
    
    # Read from mirror address (0x03008000)
    result = memory.read_u8(0x03008000)
    
    assert result == 0xAA, f"Expected 0xAA from mirror, got 0x{result:02X}"
    
    print("✓ test_iwram_mirroring passed")


def test_ewram_mirroring():
    """EWRAM mirror: write at 0x02000000, read at 0x02040000."""
    memory = Memory()
    
    # Write to EWRAM base
    memory.write_u8(0x02000000, 0xBB)
    
    # Read from mirror address (0x02040000)
    result = memory.read_u8(0x02040000)
    
    assert result == 0xBB, f"Expected 0xBB from mirror, got 0x{result:02X}"
    
    print("✓ test_ewram_mirroring passed")


def test_vram_mirroring():
    """VRAM mirror: 0x06018000 aliases 0x06010000 (not 0x06000000).

    mGBA memory.c LOAD_VRAM/STORE_VRAM mask past-96KB addresses with & 0x17FFC:
    0x18000 & 0x17FFC == 0x10000. The hw-test ROM vram-mirror asserts exactly this
    (write 0x06018000, read 0x06010000 -> same value).
    """
    memory = Memory()

    # 32-bit path (what the hw-test ROM uses): 0x06018000 -> VRAM 0x10000
    memory.write_u32(0x06018000, 0xABAD1DEA)

    assert memory.read_u32(0x06010000) == 0xABAD1DEA
    assert memory.read_u32(0x06018000) == 0xABAD1DEA
    # and it must NOT have landed at VRAM base
    assert memory.read_u32(0x06000000) != 0xABAD1DEA

    # 0x0601C000 -> VRAM 0x14000 (& 0x17FFC), not 0x4000
    memory.write_u32(0x0601C000, 0x12345678)
    assert memory.read_u32(0x06014000) == 0x12345678
    assert memory.read_u32(0x0601C000) == 0x12345678


def test_vram_bitmap_bad_access():
    """In the bitmap modes, 0x06018000-0x0601BFFF reads 0 and discards writes.

    mGBA memory.c LOAD_VRAM/STORE_VRAM: (address & (VRAM_SIZE | 0x14000)) == VRAM_SIZE
    with mode >= 3 logs "Bad VRAM". The hw-test ROM vram-mirror asserts it: in Mode 3,
    reading 0x06018000 must give 0 even after writing 0xDEADBEEF there, while 0x0601C000
    still mirrors to 0x06014000.
    """
    memory = Memory()

    memory.io[0x00] = 0x03  # DISPCNT mode 3 (bitmap)
    memory.write_u32(0x06018000, 0xDEADBEEF)
    assert memory.read_u32(0x06018000) == 0            # bad access reads 0
    assert memory.read_u32(0x06010000) != 0xDEADBEEF   # write was discarded

    memory.write_u32(0x0601C000, 0x87654321)
    assert memory.read_u32(0x06014000) == 0x87654321
    assert memory.read_u32(0x0601C000) == 0x87654321

    # Mode 0 is not a bad access — the mirror works normally
    memory.io[0x00] = 0x00
    memory.write_u32(0x06018000, 0xABAD1DEA)
    assert memory.read_u32(0x06018000) == 0xABAD1DEA


def test_vram_mirror_preserves_byte_offsets():
    """The mirror must not apply a 32-bit alignment mask to a byte offset.

    mGBA masks by access width: the 8-bit path uses & 0x17FFF (memory.c:688) and only the
    32-bit macros use & 0x17FFC (memory.c:413,783). Masking a byte offset with 0x17FFC
    clears bits 0-1, aliasing each 4-byte group to one byte — that made the hw-test ROM
    vram-mirror's CRC32 wrong.
    """
    memory = Memory()

    memory.write_u8(0x06010000, 0xEA)
    memory.write_u8(0x06010001, 0x1D)
    memory.write_u8(0x06010002, 0xAD)
    memory.write_u8(0x06010003, 0xAB)

    for i, b in enumerate((0xEA, 0x1D, 0xAD, 0xAB)):
        assert memory.read_u8(0x06018000 + i) == b, f"byte {i} of the mirror lost the low bits"
        assert memory.read_u8(0x06010000 + i) == b
    
    print("✓ test_vram_mirroring passed")


def test_mmio_dispatch_dispcnt():
    """MMIO dispatch: write to DISPCNT, verify io[] buffer updated."""
    memory = Memory()
    
    # Write to DISPCNT (0x04000000) with value 0x0403 (Mode 3 + BG2 enable)
    memory.write_u16(0x04000000, 0x0403)
    
    # Verify io[] buffer has correct little-endian bytes
    assert memory.io[0] == 0x03, f"Expected io[0]=0x03, got 0x{memory.io[0]:02X}"
    assert memory.io[1] == 0x04, f"Expected io[1]=0x04, got 0x{memory.io[1]:02X}"
    
    print("✓ test_mmio_dispatch_dispcnt passed")


def test_read_bytes():
    """read_bytes: write 4 bytes, read back as bytes."""
    memory = Memory()
    
    # Write 4 bytes to EWRAM
    memory.write_u8(0x02000000, 0x11)
    memory.write_u8(0x02000001, 0x22)
    memory.write_u8(0x02000002, 0x33)
    memory.write_u8(0x02000003, 0x44)
    
    # Read back as bytes
    result = memory.read_bytes(0x02000000, 4)
    
    assert result == b'\x11\x22\x33\x44', f"Expected b'\\x11\\x22\\x33\\x44', got {result!r}"
    assert len(result) == 4, f"Expected length 4, got {len(result)}"
    
    print("✓ test_read_bytes passed")


def test_ewram_boundary():
    """Boundary test: write at last valid EWRAM address (0x0203FFFF)."""
    memory = Memory()
    
    # Write to last byte of EWRAM
    memory.write_u8(0x0203FFFF, 0xDE)
    
    # Read back
    result = memory.read_u8(0x0203FFFF)
    
    assert result == 0xDE, f"Expected 0xDE, got 0x{result:02X}"
    
    print("✓ test_ewram_boundary passed")


if __name__ == "__main__":
    test_bios_region_round_trip()
    test_ewram_region_round_trip()
    test_iwram_region_round_trip()
    test_io_region_round_trip()
    test_palette_region_round_trip()
    test_vram_region_round_trip()
    test_oam_region_round_trip()
    test_sram_region_round_trip()
    test_u16_round_trip()
    test_u32_round_trip()
    test_u32_as_two_u16_little_endian()
    test_iwram_mirroring()
    test_ewram_mirroring()
    test_vram_mirroring()
    test_mmio_dispatch_dispcnt()
    test_read_bytes()
    test_ewram_boundary()
    
    print("\nAll 17 memory tests passed!")

def test_cnt_l_write_while_disabled_sets_reload_only():
    """F502 regression: a TMxCNT_L write while the channel is disabled must set
    ONLY the reload; reads return the stale counter until the enable edge loads
    the reload (GBATEK; set_control implements the edge load)."""
    memory = Memory()
    timers = __import__('timers').Timers()
    memory.attach_timers(timers)

    # Disabled channel with a live (stale) counter of 0xBEEF from a prior run
    timers.set_timer(0, 0xBEEF)

    # ROM writes CNT_L=0x0064 while disabled
    memory.write_u16(0x04000100, 0x0064)

    # Reload updated, live counter STALE
    assert timers.channels[0].reload == 0x0064, "CNT_L write must set the reload"
    read_back = (memory.read_u16(0x04000100) & 0xFFFF)
    assert read_back == 0xBEEF, (
        f"Read while disabled must return the stale counter; got 0x{read_back:04X}")

    # Enable (bit 7) loads count from reload; reads now follow the counter
    memory.write_u16(0x04000102, 0x0080)
    assert timers.get_timer(0) == 0x0064, "enable edge must load the reload into the count"

    print("✓ test_cnt_l_write_while_disabled_sets_reload_only passed")


def test_recapture_window_snapshot_uses_register_attributes():
    """F488 regression: recapture_window_snapshot must derive window geometry and
    OBJ-mosaic sizes from the live PPU attributes (write_register-maintained), not
    from garbage MMIO bytes (BLDALPHA/BLDY/DISPSTAT/io[0x26])."""
    ppu = PPU(Memory())

    # Set window geometry through the register API (what write_u16 routes to)
    # WIN0H 0x40: high=start/left, low=end/right per write_register convention
    ppu.write_register(0x04000040, 0x1E50)   # left=0x1E, right=0x50
    ppu.write_register(0x04000044, 0x0AA0)   # top=0x0A, bottom=0xA0 (Y1<Y2: partial window)
    ppu.write_register(0x0400004C, 0x0400)   # OBJ mosaic H=4 -> obj_mosaic_h=5

    vc = 0x0B                                # inside [0x0A, 0xA0)
    ppu.vcount = vc
    ppu.recapture_window_snapshot()

    left, right = ppu._win0_snapshots[vc]
    assert (left, right) == (0x1E, 0x50), f"win0 snapshot expected (0x1E,0x50), got ({left:#x},{right:#x})"

    h_size, v_size = ppu._obj_mosaic_snapshots[vc]
    assert h_size == 5, f"OBJ mosaic h snapshot expected 5 (register 4 + 1), got {h_size}"
    assert v_size >= 1, "OBJ mosaic v snapshot must never be below 1"

    print("✓ test_recapture_window_snapshot_uses_register_attributes passed")
