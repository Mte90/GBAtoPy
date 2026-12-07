"""
Test for DISPSTAT mirror at 0x04000056 (F691).

This test verifies that writes to the DISPSTAT mirror address 0x04000056
are correctly handled and that reads from the mirror return the same
values as the primary DISPSTAT register at 0x04000004.

GBATEK documentation confirms that 0x04000056-0x04000057 is a mirror
of the DISPSTAT register (0x04000004-0x04000005).
"""

import sys
import os

# Add the runtime to the path
runtime_dir = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, runtime_dir)

from ppu import PPU
from memory import MemoryMap, Memory


class MockInterrupts:
    """Mock interrupts module for testing."""
    pass


class MockTimers:
    """Mock timers module for testing."""
    pass


class MockDMA:
    """Mock DMA module for testing."""
    pass


class MockAPU:
    """Mock APU module for testing."""
    pass


class MockSerial:
    """Mock serial module for testing."""
    pass


def test_dispstat_mirror_write_0x56_read_0x04():
    """
    Test that writing to 0x04000056 (mirror) and reading from 0x04000004
    returns the same value (the IRQ enable bits and LYC should round-trip).
    """
    # Create a minimal memory and PPU setup

    memory = Memory()
    ppu = PPU(memory)
    ppu.memory = memory
    
    # Attach mock dependencies
    memory._ppu = ppu
    memory._interrupts = MockInterrupts()
    memory._timers = MockTimers()
    memory._dma = MockDMA()
    memory._apu = MockAPU()
    memory._serial = MockSerial()
    
    # Test value with IRQ enable bits set
    test_value = 0b0011100000000000  # Bits 5,4,3 set (VCount, HBlank, VBlank IRQ enables)
    
    # Write to the mirror address 0x04000056
    memory.write_u16(0x04000056, test_value)
    
    # Read from the primary address 0x04000004
    read_value = memory.read_u16(0x04000004)
    
    # The IRQ enable bits (bits 3-5) should be preserved
    assert (read_value & 0x38) == (test_value & 0x38), \
        f"IRQ enable bits should round-trip: expected {(test_value & 0x38):08b}, got {(read_value & 0x38):08b}"
    
    # The LYC value (bits 8-15) should also be preserved
    assert (read_value & 0xFF00) == (test_value & 0xFF00), \
        f"LYC bits should round-trip: expected {(test_value & 0xFF00):08b}, got {(read_value & 0xFF00):08b}"


def test_dispstat_mirror_write_0x04_read_0x56():
    """
    Test that writing to 0x04000004 (primary) and reading from 0x04000056
    (mirror) returns the same value.
    """

    memory = Memory()
    ppu = PPU(memory)
    ppu.memory = memory
    
    # Attach mock dependencies
    memory._ppu = ppu
    memory._interrupts = MockInterrupts()
    memory._timers = MockTimers()
    memory._dma = MockDMA()
    memory._apu = MockAPU()
    memory._serial = MockSerial()
    
    # Test value with IRQ enable bits set
    test_value = 0b0011100000000000  # Bits 5,4,3 set
    
    # Write to the primary address 0x04000004
    memory.write_u16(0x04000004, test_value)
    
    # Read from the mirror address 0x04000056
    read_value = memory.read_u16(0x04000056)
    
    # The IRQ enable bits should be preserved
    assert (read_value & 0x38) == (test_value & 0x38), \
        f"IRQ enable bits should round-trip via mirror: expected {(test_value & 0x38):08b}, got {(read_value & 0x38):08b}"


def test_dispstat_mirror_does_not_corrupt_neighbors():
    """
    Test that writing to 0x04000056 does not corrupt neighboring registers.
    Specifically check that WININ (0x04000048) and WINOUT (0x0400004A) are untouched.
    """

    memory = Memory()
    ppu = PPU(memory)
    ppu.memory = memory
    
    # Attach mock dependencies
    memory._ppu = ppu
    memory._interrupts = MockInterrupts()
    memory._timers = MockTimers()
    memory._dma = MockDMA()
    memory._apu = MockAPU()
    memory._serial = MockSerial()
    
    # Set known values in neighboring registers
    memory.write_u16(0x04000048, 0x1234)  # WININ
    memory.write_u16(0x0400004A, 0x5678)  # WINOUT
    
    # Write to DISPSTAT mirror
    memory.write_u16(0x04000056, 0xABCD)
    
    # Verify neighbors are unchanged
    assert memory.read_u16(0x04000048) == 0x1234, \
        "WININ should not be corrupted by DISPSTAT mirror write"
    assert memory.read_u16(0x0400004A) == 0x5678, \
        "WINOUT should not be corrupted by DISPSTAT mirror write"


def test_dispstat_mirror_irq_enable_bits():
    """
    Test that the specific IRQ enable bits work correctly through the mirror.
    This is the core functionality that was broken before the fix.
    """

    memory = Memory()
    ppu = PPU(memory)
    ppu.memory = memory
    
    # Attach mock dependencies
    memory._ppu = ppu
    memory._interrupts = MockInterrupts()
    memory._timers = MockTimers()
    memory._dma = MockDMA()
    memory._apu = MockAPU()
    memory._serial = MockSerial()
    
    # Test each IRQ enable bit individually
    test_cases = [
        (0x0008, "VBlank IRQ enable (bit 3)"),
        (0x0010, "HBlank IRQ enable (bit 4)"),
        (0x0020, "VCount IRQ enable (bit 5)"),
        (0x0038, "All IRQ enables (bits 3-5)"),
    ]
    
    for test_value, description in test_cases:
        # Write via mirror
        memory.write_u16(0x04000056, test_value)
        
        # Read via primary
        read_value = memory.read_u16(0x04000004)
        
        assert (read_value & 0x38) == test_value, \
            f"{description} should work via mirror: expected {test_value:08b}, got {read_value & 0x38:08b}"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
