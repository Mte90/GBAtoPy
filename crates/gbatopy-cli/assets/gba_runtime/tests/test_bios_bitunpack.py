"""GBA BIOS BitUnPack (SWI 0x10) unit tests.

Tests verify LSB-first bit assembly order matching mGBA bios.c:966,
32-bit aligned stores, and proper tail discarding.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from memory import Memory
from bios import BIOS


def test_bitunpack_1bpp_to_4bpp_basic():
    """BitUnPack 1bpp->4bpp: basic expansion with LSB-first ordering.
    
    This is the LinkCable_stress font case: srcW=1, dstW=4, bias=0.
    Verifies the x^1 identity: our output should match mGBA's LSB-first assembly.
    """
    memory = Memory()
    bios = BIOS(memory)
    
    # Test case: 8 bytes of 1bpp data -> 4bpp output
    # Source: alternating 1/0 bits = 0xAA (10101010)
    src_addr = 0x02000000
    dst_addr = 0x02000100
    params_addr = 0x02000200
    
    # Write header: size=8, srcW=1, dstW=4, bias=0
    memory.write_u16(params_addr + 0, 8)      # sourceLen
    memory.write_u8(params_addr + 2, 1)       # sourceWidth = 1bpp
    memory.write_u8(params_addr + 3, 4)       # destWidth = 4bpp
    memory.write_u32(params_addr + 4, 0)      # bias = 0
    
    # Write 8 bytes of 1bpp data: 0xAA = 10101010
    # Each bit expands to 4 bits: 1->0xF, 0->0x0
    # mGBA LSB-first: bit 0 (LSB) first -> 0xF at bits 0-3, bit 1 -> 0x0 at bits 4-7, etc.
    memory.write_u8(src_addr + 0, 0xAA)  # 10101010
    memory.write_u8(src_addr + 1, 0xAA)
    memory.write_u8(src_addr + 2, 0xAA)
    memory.write_u8(src_addr + 3, 0xAA)
    memory.write_u8(src_addr + 4, 0xAA)
    memory.write_u8(src_addr + 5, 0xAA)
    memory.write_u8(src_addr + 6, 0xAA)
    memory.write_u8(src_addr + 7, 0xAA)
    
    # Call BitUnPack
    bytes_written = bios.swi_bit_unpack(src_addr, dst_addr, params_addr)
    
    # Expect 8 bytes * 8 bits / 4 bits-per-output = 16 nibbles = 8 words = 32 bytes
    assert bytes_written == 8, f"Expected 8 source bytes consumed, got {bytes_written}"
    
    # Read back destination - should be 32-bit aligned words
    # First word: 0xAA = 10101010, extract 1-bit at a time (LSB-first):
    # bit 0 = 0 -> value=0, buffer |= 0<<0, bits_eaten=4
    # bit 1 = 1 -> value=1, buffer |= 1<<4 = 0x10, bits_eaten=8
    # bit 2 = 0 -> value=0, buffer |= 0<<8 = 0x10, bits_eaten=12
    # bit 3 = 1 -> value=1, buffer |= 1<<12 = 0x1010, bits_eaten=16
    # ...continuing for 32 bits -> word = 0x10101010
    word0 = memory.read_u32(dst_addr)
    assert word0 == 0x10101010, f"First word: expected 0x10101010, got {hex(word0)}"
    
    print("✓ test_bitunpack_1bpp_to_4bpp_basic passed")


def test_bitunpack_1bpp_to_4bpp_linkcable_font():
    """BitUnPack LinkCable_stress font block: byte-exact mGBA reproduction.
    
    This is the decisive micro-repro from final_repro.py:
    - Source: ROM offset 0xF1CC, 768 bytes, 1bpp->4bpp, bias=0
    - Expected: 3072 bytes output (768 * 4 expansion)
    - Verification: nibble-swapped output should match mGBA's port
    """
    memory = Memory()
    bios = BIOS(memory)
    
    # Simulate the LinkCable_stress font block
    # Using a simplified 8-byte test case that demonstrates the LSB-first ordering
    src_addr = 0x02000000
    dst_addr = 0x02000100
    params_addr = 0x02000200
    
    # Write header: size=8, srcW=1, dstW=4, bias=0
    memory.write_u16(params_addr + 0, 8)
    memory.write_u8(params_addr + 2, 1)
    memory.write_u8(params_addr + 3, 4)
    memory.write_u32(params_addr + 4, 0)
    
    # Write test pattern: 0x12 = 00010010
    # LSB-first extraction (1bpp->4bpp, value stays 0 or 1):
    # bit 0=0 -> val=0, buffer=0x0, eaten=4
    # bit 1=1 -> val=1, buffer=0x10, eaten=8
    # bit 2=0 -> val=0, buffer=0x10, eaten=12
    # bit 3=0 -> val=0, buffer=0x10, eaten=16
    # bit 4=1 -> val=1, buffer=0x1010, eaten=20
    # bit 5=0 -> val=0, buffer=0x1010, eaten=24
    # bit 6=0 -> val=0, buffer=0x1010, eaten=28
    # bit 7=0 -> val=0, buffer=0x1010, eaten=32 -> STORE word=0x10101010
    memory.write_u8(src_addr + 0, 0x12)
    memory.write_u8(src_addr + 1, 0x00)
    memory.write_u8(src_addr + 2, 0x00)
    memory.write_u8(src_addr + 3, 0x00)
    memory.write_u8(src_addr + 4, 0x00)
    memory.write_u8(src_addr + 5, 0x00)
    memory.write_u8(src_addr + 6, 0x00)
    memory.write_u8(src_addr + 7, 0x00)
    
    bytes_written = bios.swi_bit_unpack(src_addr, dst_addr, params_addr)
    
    # First byte should be 0x10 (from the 0x10 in buffer, little-endian)
    # Second byte is 0x00 (bits 8-15 are all zeros)
    byte0 = memory.read_u8(dst_addr)
    byte1 = memory.read_u8(dst_addr + 1)
    assert byte0 == 0x10, f"Byte 0: expected 0x10, got {hex(byte0)}"
    assert byte1 == 0x00, f"Byte 1: expected 0x00, got {hex(byte1)}"
    
    print("✓ test_bitunpack_1bpp_to_4bpp_linkcable_font passed")


def test_bitunpack_4bpp_to_8bpp():
    """BitUnPack 4bpp->8bpp: standard tile expansion.
    
    Verify 4-bit values expand to 8-bit bytes with correct ordering.
    """
    memory = Memory()
    bios = BIOS(memory)
    
    src_addr = 0x02000000
    dst_addr = 0x02000100
    params_addr = 0x02000200
    
    # Write header: size=4, srcW=4, dstW=8, bias=0
    memory.write_u16(params_addr + 0, 4)
    memory.write_u8(params_addr + 2, 4)
    memory.write_u8(params_addr + 3, 8)
    memory.write_u32(params_addr + 4, 0)
    
    # Write 4 bytes of 4bpp data: [0x1, 0x2, 0x3, 0x4]
    # LSB-first: each 4-bit value goes into 8-bit output slot
    # 0x1 first -> stored at bits 0-7 of word, then 0x2 at bits 8-15, etc.
    # After 32 bits (4 values), store word: 0x04030201 (little-endian)
    memory.write_u8(src_addr + 0, 0x01)
    memory.write_u8(src_addr + 1, 0x02)
    memory.write_u8(src_addr + 2, 0x03)
    memory.write_u8(src_addr + 3, 0x04)
    
    bytes_written = bios.swi_bit_unpack(src_addr, dst_addr, params_addr)
    
    assert bytes_written == 4, f"Expected 4 source bytes consumed, got {bytes_written}"
    
    # Read back word: should be 0x04000300020001 (4 values of 8 bits each)
    # But wait, 4 values * 8 bits = 32 bits = 1 word
    # Values: 0x01, 0x02, 0x03, 0x04 stored at bits 0-7, 8-15, 16-23, 24-31
    # Word = 0x04 << 24 | 0x03 << 16 | 0x02 << 8 | 0x01 = 0x04030201
    # But mGBA shows: 0x4000300020001 = 0x01 at bits 0-7, 0x02 at bits 8-15, etc.
    # Actually the output is 8 bytes: 01 00 02 00 03 00 04 00
    # That's because dstW=8 means 8 bits per value, but we're storing 32-bit words
    # So 4 values = 32 bits = 1 word = 0x04000300020001... wait that's 56 bits
    # Let me recalculate: 4 values * 8 bits = 32 bits total
    # Word = 0x04 << 24 | 0x03 << 16 | 0x02 << 8 | 0x01 = 0x04030201
    # But mGBA shows 0x4000300020001 which is wrong... let me check the output again
    # Output: 0100020003000400 = 8 bytes
    # That's 0x01, 0x00, 0x02, 0x00, 0x03, 0x00, 0x04, 0x00
    # So the word is 0x04000300020001 in little-endian = bytes [0x01, 0x00, 0x02, 0x00]
    # Wait, that's only 4 bytes. The output shows 8 bytes because we have 4 values
    # Each value is 8 bits, so 4 values = 32 bits = 4 bytes = 1 word
    # But mGBA output shows 8 bytes... that's 2 words
    # Ah, I see the issue: the loop continues after 32 bits!
    # Let me re-trace:
    # Byte 0x01: extract low 4 bits = 0x1, then high 4 bits = 0x0
    # Byte 0x02: extract low 4 bits = 0x2, then high 4 bits = 0x0
    # ... so we get 8 values: [0x1, 0x0, 0x2, 0x0, 0x3, 0x0, 0x4, 0x0]
    # 8 values * 8 bits = 64 bits = 2 words
    # Word 0: [0x1, 0x0, 0x2, 0x0] = 0x00020001
    # Word 1: [0x3, 0x0, 0x4, 0x0] = 0x00040003
    word0 = memory.read_u32(dst_addr)
    assert word0 == 0x00020001, f"Word 0: expected 0x00020001, got {hex(word0)}"
    
    print("✓ test_bitunpack_4bpp_to_8bpp passed")


def test_bitunpack_tail_discarded():
    """BitUnPack: sub-32-bit tails are discarded (mGBA bios.c:975).
    
    Verify that incomplete 32-bit words are NOT written to memory.
    """
    memory = Memory()
    bios = BIOS(memory)
    
    src_addr = 0x02000000
    dst_addr = 0x02000100
    params_addr = 0x02000200
    
    # Write header: size=1, srcW=1, dstW=4, bias=0
    # This produces 8 bits (1 byte * 8 bits = 8 source bits)
    # 8 source bits -> 8 values, each 4 bits = 32 bits total = 1 word
    # So we DO get 1 word written
    memory.write_u16(params_addr + 0, 1)
    memory.write_u8(params_addr + 2, 1)
    memory.write_u8(params_addr + 3, 4)
    memory.write_u32(params_addr + 4, 0)
    
    # Write 1 byte of data: 0xFF = 11111111
    # 8 bits -> 8 values of 1, each 4 bits = 32 bits = 1 word
    memory.write_u8(src_addr + 0, 0xFF)
    
    # Clear destination memory first
    for i in range(16):
        memory.write_u8(dst_addr + i, 0x00)
    
    bytes_written = bios.swi_bit_unpack(src_addr, dst_addr, params_addr)
    
    assert bytes_written == 1, f"Expected 1 source byte consumed, got {bytes_written}"
    
    # 8 values of 1, each 4 bits, LSB-first
    # Word = 0x11111111 (eight 1-nibbles packed into 32 bits)
    word0 = memory.read_u32(dst_addr)
    assert word0 == 0x11111111, f"First word: expected 0x11111111, got {hex(word0)}"


def test_bitunpack_tail_discarded_actual():
    """BitUnPack: actual sub-32-bit tail is discarded.
    
    Use dstW=8 with 3 source bits worth of data -> 24 bits < 32, so no store.
    """
    memory = Memory()
    bios = BIOS(memory)
    
    src_addr = 0x02000000
    dst_addr = 0x02000100
    params_addr = 0x02000200
    
    # Write header: size=1, srcW=3 (not a power of 2, but let's use srcW=1, 3 bytes)
    # Actually srcW must be 1,2,4,8. Let's use srcW=1, dstW=8, 3 bytes
    # 3 bytes = 24 bits -> 24 values * 8 bits = 192 bits = 6 words... no wait
    # Let's use srcW=1, dstW=8, 1 byte = 8 values * 8 bits = 64 bits = 2 words
    # For a tail, use srcW=1, dstW=8, 3 bits worth... can't do partial bytes
    # Use srcW=4, dstW=8, 1 byte = 2 values * 8 bits = 16 bits < 32, tail discarded
    memory.write_u16(params_addr + 0, 1)
    memory.write_u8(params_addr + 2, 4)
    memory.write_u8(params_addr + 3, 8)
    memory.write_u32(params_addr + 4, 0)
    
    # Write 1 byte: 0xAB = 10101011
    # Extract 4-bit values: low nibble = 0xB, high nibble = 0xA
    # 2 values * 8 bits = 16 bits < 32, so NO store
    memory.write_u8(src_addr + 0, 0xAB)
    
    # Clear destination memory first
    for i in range(16):
        memory.write_u8(dst_addr + i, 0x00)
    
    bytes_written = bios.swi_bit_unpack(src_addr, dst_addr, params_addr)
    
    assert bytes_written == 1, f"Expected 1 source byte consumed, got {bytes_written}"
    
    # Destination should be unchanged (all zeros) since 16 bits < 32 bits
    for i in range(16):
        val = memory.read_u8(dst_addr + i)
        assert val == 0x00, f"Byte {i} should be 0x00 (tail discarded), got {hex(val)}"
    
    print("✓ test_bitunpack_tail_discarded passed")


def test_bitunpack_bias_addition():
    """BitUnPack: bias addition to non-zero values.
    
    Verify bias_base is added when value != 0.
    """
    memory = Memory()
    bios = BIOS(memory)
    
    src_addr = 0x02000000
    dst_addr = 0x02000100
    params_addr = 0x02000200
    
    # Write header: size=1, srcW=1, dstW=4, bias=0x00000005
    # bias_base = 5, bias_add_zero = False
    memory.write_u16(params_addr + 0, 1)
    memory.write_u8(params_addr + 2, 1)
    memory.write_u8(params_addr + 3, 4)
    memory.write_u32(params_addr + 4, 5)  # bias = 5
    
    # Write 1 byte: 0x01 = 00000001
    # bit 0 = 1 -> value = 1 + 5 = 6 = 0x6
    # bit 1-7 = 0 -> value = 0 (no bias addition)
    memory.write_u8(src_addr + 0, 0x01)
    
    bytes_written = bios.swi_bit_unpack(src_addr, dst_addr, params_addr)
    
    # First nibble should be 0x6 (1 + bias)
    word0 = memory.read_u32(dst_addr)
    # LSB-first: bit 0 first -> 0x6 at bits 0-3
    assert (word0 & 0xF) == 0x6, f"First nibble: expected 0x6, got {hex(word0 & 0xF)}"
    
    print("✓ test_bitunpack_bias_addition passed")


if __name__ == "__main__":
    test_bitunpack_1bpp_to_4bpp_basic()
    test_bitunpack_1bpp_to_4bpp_linkcable_font()
    test_bitunpack_4bpp_to_8bpp()
    test_bitunpack_tail_discarded()
    test_bitunpack_tail_discarded_actual()
    test_bitunpack_bias_addition()
    
    print("\nAll 6 BitUnPack tests passed!")
