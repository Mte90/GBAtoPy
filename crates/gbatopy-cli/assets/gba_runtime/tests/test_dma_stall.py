"""F524: DMA CPU-stall cycle tests"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from unittest.mock import Mock
from dma import DMA, DMAChannel


class TestDMAStallAccumulation(unittest.TestCase):
    """Test DMA stall cycle accumulation and draining."""

    def test_pending_stall_initializes_to_zero(self):
        """Pending stall cycles should initialize to 0."""
        ch = DMAChannel(0, None)
        self.assertEqual(ch.pending_stall_cycles, 0)

    def test_accumulate_stall_adds_cycles(self):
        """Accumulate should add cycles to pending_stall_cycles."""
        ch = DMAChannel(0, None)
        ch.accumulate_stall(10)
        ch.accumulate_stall(5)
        self.assertEqual(ch.pending_stall_cycles, 15)

    def test_drain_stall_returns_and_resets(self):
        """Drain should return pending cycles and reset to 0."""
        ch = DMAChannel(0, None)
        ch.accumulate_stall(10)
        drained = ch.drain_stall()
        self.assertEqual(drained, 10)
        self.assertEqual(ch.pending_stall_cycles, 0)

    def test_drain_stall_on_empty_returns_zero(self):
        """Drain on empty accumulator should return 0."""
        ch = DMAChannel(0, None)
        drained = ch.drain_stall()
        self.assertEqual(drained, 0)
        self.assertEqual(ch.pending_stall_cycles, 0)

    def test_total_pending_stall(self):
        """Total pending stall should return current accumulator value."""
        ch = DMAChannel(0, None)
        ch.accumulate_stall(20)
        self.assertEqual(ch.total_pending_stall(), 20)
        ch.drain_stall()
        self.assertEqual(ch.total_pending_stall(), 0)


class TestDMAStallNoChargeWithoutDMA(unittest.TestCase):
    """Test that no stall is charged when no DMA fires."""

    def test_no_stall_without_transfer(self):
        """No DMA transfer should leave stall at 0."""
        dma = DMA()
        # Create mock memory
        mem = Mock()
        mem.io = [0] * 0x400
        dma.attach_memory(mem)
        
        # No transfers fired
        for ch in dma.channels:
            self.assertEqual(ch.pending_stall_cycles, 0)


class TestDMAStallEndToEnd(unittest.TestCase):
    """End-to-end test of stall accumulation and drain with memory-attached DMA."""

    def test_drain_wiring_end_to_end(self):
        """Simulate memory-attached DMA + drain call, verifying accumulation and drain."""
        dma = DMA()
        # Create mock memory
        mem = Mock()
        mem.io = [0] * 0x400
        dma.attach_memory(mem)
        
        # Simulate accumulation (as would happen during a DMA transfer)
        for ch in dma.channels:
            ch.accumulate_stall(10)
            ch.accumulate_stall(10)
            # Verify accumulation
            self.assertEqual(ch.pending_stall_cycles, 20)
        
        # Simulate drain (as would happen in game_loop template)
        total_drained = 0
        for ch in dma.channels:
            drained = ch.drain_stall()
            total_drained += drained
            # Verify drain returns accumulated value and resets
            self.assertEqual(drained, 20)
            self.assertEqual(ch.pending_stall_cycles, 0)
        
        # Verify total drained across all channels
        self.assertEqual(total_drained, 80)  # 4 channels * 20 cycles each


class TestTimerReadPeekPendingStall(unittest.TestCase):
    """Test that timer reads peek pending DMA stall (F528 attempt-2 fix)."""

    def test_timer_read_peeks_pending_stall(self):
        """Timer read should include pending stall cycles (peek, not drain)."""
        from memory import Memory
        from timers import Timers
        
        # Setup: memory + timers + dma
        mem = Memory()
        timers = Timers()
        dma = DMA()
        
        mem.attach_timers(timers)
        mem.attach_dma(dma)
        
        # Simulate a timer counter value
        timers.set_timer(0, 1000)
        
        # Simulate DMA stall accumulation (as would happen during transfer)
        dma.channels[0].accumulate_stall(50)
        dma.channels[1].accumulate_stall(30)
        # Total pending = 80
        
        # Read timer 0 counter (should include pending stall peek)
        addr = 0x04000100  # TM0CNT_L
        result = mem._handle_timer_read(addr)
        
        # Counter is 1000 + 80 (peek) = 1080, low byte = 1080 & 0xFF = 56
        self.assertEqual(result, 56)
        
        # Verify pending stall was NOT drained (still 80)
        total_pending = sum(ch.total_pending_stall() for ch in dma.channels)
        self.assertEqual(total_pending, 80)

    def test_single_charge_invariant(self):
        """Verify single-charge invariant: peek before drain == read after drain."""
        from memory import Memory
        from timers import Timers
        
        # Setup
        mem = Memory()
        timers = Timers()
        dma = DMA()
        
        mem.attach_timers(timers)
        mem.attach_dma(dma)
        
        # Set timer counter to 1000
        timers.set_timer(0, 1000)
        
        # Accumulate stall
        dma.channels[0].accumulate_stall(50)
        
        # Read before drain (peeks pending)
        addr = 0x04000100
        read_before = mem._handle_timer_read(addr)
        
        # Drain stall (as happens at batch boundary)
        drained = dma.channels[0].drain_stall()
        self.assertEqual(drained, 50)
        
        # Simulate timers.step() incorporating the drained stall
        # (in real game_loop, timers_instance.step() is called with the drained value)
        # For this test, we manually add it to the timer counter
        current = timers.get_timer(0)
        timers.set_timer(0, current + drained)
        
        # Read after drain (stall is now in timer itself)
        read_after = mem._handle_timer_read(addr)
        
        # Both reads should return the same value (single-charge invariant)
        # read_before = 1000 + 50 (peek) = 1050
        # read_after = 1050 (timer already includes drained stall)
        self.assertEqual(read_before, read_after)


if __name__ == '__main__':
    unittest.main()
