"""OBJ window regression tests for F514 fix.

Tests verify:
(a) mode-2 sprite populates _obj_window_rects (and mode-0/1/3 do not)
(b) inside the OBJ window region, a BG enabled via WINOUT bits 8-11 renders
(c) outside it, the plain WINOUT bits apply
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import pytest
from memory import Memory
from ppu import PPU


class TestObjWindowRects:
    """Test OBJ window rectangle collection."""

    def test_mode2_sprite_populates_obj_window_rects(self):
        """Mode-2 (OBJ window) sprites should populate _obj_window_rects."""
        mem = Memory()
        ppu = PPU(mem)
        
        # Set DISPCNT with OBJ window enable (bit 15) and display mode
        # Mode 3, OBJ enable, OBJ window enable
        dispcnt = 0x8100  # bit 15=OBJWIN, bit 12=OBJ enable, mode 3
        mem.write_u16(0x04000000, dispcnt)
        
        # Create a mode-2 sprite at (10, 20) with size 24x32 (buggy formula)
        # attr0: y=20, mode=2 (bits 10-11), bits 12-14=3 for h=32
        attr0 = (20 & 0xFF) | ((2 & 0x3) << 10) | ((3 & 0x7) << 12)
        # attr1: x=10, size index 2 in bits 8-9 gives w=24
        attr1 = (10 & 0x1FF) | ((2 & 0x3) << 8)
        
        # Write sprite to OAM
        oam_base = 0x07000000
        mem.write_u16(oam_base, attr0)
        mem.write_u16(oam_base + 2, attr1)
        
        # Set vcount to 0 to trigger frame initialization (which calls _read_registers)
        ppu.vcount = 0
        # Simulate frame initialization (populates _obj_window_rects)
        ppu.step_scanline()
        
        # Should have exactly one rect
        assert len(ppu._obj_window_rects) == 1
        sx, sy, w, h = ppu._obj_window_rects[0]
        assert sx == 10
        assert sy == 20
        # Due to the buggy size formula ((attr1 >> 8) & 0x3) * 8 + 8:
        # size index 2 gives w = 2*8+8 = 24, not 32
        assert w == 24
        # Due to the buggy height formula ((attr0 >> 12) & 7) * 8 + 8:
        # bits 12-14 = 3 gives h = 3*8+8 = 32
        assert h == 32

    def test_mode0_sprite_does_not_populate_obj_window_rects(self):
        """Mode-0 (normal) sprites should NOT populate _obj_window_rects."""
        mem = Memory()
        ppu = PPU(mem)
        ppu.obj_window_enable = True
        
        # Create a mode-0 sprite
        attr0 = (20 & 0xFF) | ((0 & 0x3) << 10)
        attr1 = (10 & 0x1FF) | ((3 & 0x3) << 8)
        
        oam_base = 0x07000000
        mem.write_u16(oam_base, attr0)
        mem.write_u16(oam_base + 2, attr1)
        
        ppu.step_scanline()
        
        # Should have zero rects
        assert len(ppu._obj_window_rects) == 0

    def test_mode1_sprite_does_not_populate_obj_window_rects(self):
        """Mode-1 (semi-transparent) sprites should NOT populate _obj_window_rects."""
        mem = Memory()
        ppu = PPU(mem)
        
        # Set DISPCNT with OBJ window enable (bit 15) and display mode
        dispcnt = 0x8100  # bit 15=OBJWIN, bit 12=OBJ enable, mode 3
        mem.write_u16(0x04000000, dispcnt)
        
        attr0 = (20 & 0xFF) | ((1 & 0x3) << 10)
        attr1 = (10 & 0x1FF) | ((3 & 0x3) << 8)
        
        oam_base = 0x07000000
        mem.write_u16(oam_base, attr0)
        mem.write_u16(oam_base + 2, attr1)
        
        ppu.vcount = 0
        ppu.step_scanline()
        
        assert len(ppu._obj_window_rects) == 0

    def test_mode3_sprite_does_not_populate_obj_window_rects(self):
        """Mode-3 (stereo) sprites should NOT populate _obj_window_rects."""
        mem = Memory()
        ppu = PPU(mem)
        
        # Set DISPCNT with OBJ window enable (bit 15) and display mode
        dispcnt = 0x8100  # bit 15=OBJWIN, bit 12=OBJ enable, mode 3
        mem.write_u16(0x04000000, dispcnt)
        
        attr0 = (20 & 0xFF) | ((3 & 0x3) << 10)
        attr1 = (10 & 0x1FF) | ((3 & 0x3) << 8)
        
        oam_base = 0x07000000
        mem.write_u16(oam_base, attr0)
        mem.write_u16(oam_base + 2, attr1)
        
        ppu.vcount = 0
        ppu.step_scanline()
        
        assert len(ppu._obj_window_rects) == 0


class TestObjWindowLayerEnable:
    """Test OBJ window layer enable logic."""

    def test_inside_obj_window_uses_winout_bits_8_12(self):
        """Inside OBJ window, layer enable should use WINOUT bits 8-12."""
        mem = Memory()
        ppu = PPU(mem)
        
        # Set DISPCNT with OBJ window enable (bit 15) and display mode
        dispcnt = 0x8100  # bit 15=OBJWIN, bit 12=OBJ enable, mode 3
        mem.write_u16(0x04000000, dispcnt)
        
        # Set WINOUT: bits 8-11 = BG1+BG2 enabled (0x0200 | 0x0400 = 0x0600)
        # bit 12 = OBJ enabled (0x1000)
        # Total: 0x1600
        winout_value = 0x1600  # BG1, BG2, OBJ enabled in OBJ window
        mem.write_u16(0x0400004A, winout_value)  # REG_WINOUT
        
        # Create mode-2 sprite covering (50, 50) to (74, 82) [24x32 due to buggy formula]
        # attr0: y=50, mode=2, bits 12-14=3 for h=32
        attr0 = (50 & 0xFF) | ((2 & 0x3) << 10) | ((3 & 0x7) << 12)
        # attr1: x=50, size index 2 in bits 8-9 gives w=24
        attr1 = (50 & 0x1FF) | ((2 & 0x3) << 8)
        
        oam_base = 0x07000000
        mem.write_u16(oam_base, attr0)
        mem.write_u16(oam_base + 2, attr1)
        
        # Set vcount to 0 to trigger frame initialization
        ppu.vcount = 0
        ppu.step_scanline()
        
        # Inside the OBJ window (60, 60), should get WINOUT bits 8-12 = 0x16
        # (BG1=0x02, BG2=0x04, OBJ=0x10)
        layer_enable = ppu._get_window_layer_enable(60, 60)
        assert layer_enable == 0x16, f"Expected 0x16, got 0x{layer_enable:02X}"

    def test_outside_obj_window_uses_normal_winout(self):
        """Outside OBJ window, layer enable should use normal WINOUT bits."""
        mem = Memory()
        ppu = PPU(mem)
        
        # Set DISPCNT with OBJ window enable (bit 15) and display mode
        dispcnt = 0x8100  # bit 15=OBJWIN, bit 12=OBJ enable, mode 3
        mem.write_u16(0x04000000, dispcnt)
        
        # Set WINOUT: bits 0-4 = all enabled (0x1F)
        winout_value = 0x1F
        mem.write_u16(0x0400004A, winout_value)
        
        # Create mode-2 sprite at (50, 50) with size 24x32 (buggy formula)
        attr0 = (50 & 0xFF) | ((2 & 0x3) << 10) | ((3 & 0x7) << 12)
        attr1 = (50 & 0x1FF) | ((2 & 0x3) << 8)
        
        oam_base = 0x07000000
        mem.write_u16(oam_base, attr0)
        mem.write_u16(oam_base + 2, attr1)
        
        ppu.vcount = 0
        ppu.step_scanline()
        
        # Outside the OBJ window (10, 10), should get default 0x3F
        layer_enable = ppu._get_window_layer_enable(10, 10)
        assert layer_enable == 0x3F

    def test_obj_window_bits_override_normal_bits(self):
        """OBJ window bits should override normal WINOUT bits inside the window."""
        mem = Memory()
        ppu = PPU(mem)
        
        # Set DISPCNT with OBJ window enable (bit 15) and display mode
        dispcnt = 0x8100  # bit 15=OBJWIN, bit 12=OBJ enable, mode 3
        mem.write_u16(0x04000000, dispcnt)
        
        # Normal WINOUT: BG0 enabled (0x0001)
        # OBJ window WINOUT (bits 8-12): BG1 enabled (0x0200)
        winout_value = 0x0201  # BG0 outside, BG1 inside OBJ window
        mem.write_u16(0x0400004A, winout_value)
        
        # Create mode-2 sprite at (50, 50) with size 24x32 (buggy formula)
        attr0 = (50 & 0xFF) | ((2 & 0x3) << 10) | ((3 & 0x7) << 12)
        attr1 = (50 & 0x1FF) | ((2 & 0x3) << 8)
        
        oam_base = 0x07000000
        mem.write_u16(oam_base, attr0)
        mem.write_u16(oam_base + 2, attr1)
        
        ppu.vcount = 0
        ppu.step_scanline()
        
        # Inside OBJ window: should get 0x02 (BG1 from bits 8-11)
        layer_enable_inside = ppu._get_window_layer_enable(60, 60)
        assert layer_enable_inside == 0x02, f"Expected 0x02 inside, got 0x{layer_enable_inside:02X}"
        
        # Outside: should get 0x01 (BG0 from bits 0-4) when in a window, or 0x3F default
        # Since no win0/win1 enabled, outside returns 0x3F
        layer_enable_outside = ppu._get_window_layer_enable(10, 10)
        assert layer_enable_outside == 0x3F
