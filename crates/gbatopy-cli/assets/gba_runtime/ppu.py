"""GBA PPU (Pixel Processing Unit) - Graphics rendering"""

import struct
import os
from typing import Optional, List, Tuple

# Debug flag for PPU exception reporting
_DEBUG_PPU = bool(os.environ.get('GBATOPY_DEBUG_PPU', ''))
_SWALLOWED_COUNT = 0

# Numpy vectorization for affine bitmap rendering
try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False


def _c5to8_arr(arr):
    """Vectorized 5-bit to 8-bit color channel expansion."""
    return ((arr << 3) | (arr >> 2)).astype(np.uint8)


def _get_vram_bytes(memory, start: int, size: int) -> bytes:
    """Extract VRAM bytes for JIT functions."""
    global _SWALLOWED_COUNT
    data = bytearray(size)
    for i in range(size):
        try:
            data[i] = memory.read_u8(start + i)
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at VRAM read offset={i}: {e}") from e
            _SWALLOWED_COUNT += 1
            data[i] = 0
    return bytes(data)


def _get_palette_bytes(memory, start: int = 0x05000000, size: int = 512) -> bytes:
    """Extract palette RAM bytes for JIT functions."""
    global _SWALLOWED_COUNT
    data = bytearray(size)
    for i in range(size):
        try:
            data[i] = memory.read_u8(start + i)
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at palette read offset={i}: {e}") from e
            _SWALLOWED_COUNT += 1
            data[i] = 0
    return bytes(data)


def compute_flags(result: int, width: int) -> int:
    """Compute ARM7TDMI CPSR flags from arithmetic result.
    
    Args:
        result: 32-bit arithmetic result
        width: Bit width (32 for ARM, 16 for Thumb)
    
    Returns:
        CPSR flags: N (bit 31), Z (bit 30), C (bit 29), V (bit 28)
    """
    # N (Negative): bit 31
    n = 1 if result < 0 else 0
    
    # Z (Zero): bit 30
    z = 1 if result == 0 else 0
    
    # C (Carry): bit 29
    # For add/sub, C=1 if result < operand (unsigned overflow)
    c = 0
    
    # V (Overflow): bit 28 - for signed overflow
    # This is complex to compute generically, default to 0
    v = 0
    
    return (n << 31) | (z << 30) | (c << 29) | (v << 28)


def _c5to8(c: int) -> int:
    """Convert 5-bit GBA color to 8-bit. Formula: (c << 3) | (c >> 2)"""
    return (c << 3) | (c >> 2)


class PPU:
    """Game Boy Advance Pixel Processing Unit"""


# ========================================================================
    # OAM (Object Attribute Memory) - Sprite rendering
    # ========================================================================
# OAM at 0x07000000-0x070003FF (1KB, 128 sprites × 8 bytes)
    #
    # Each sprite has 3 attributes (8 bytes total per sprite):
    #   Attribute 0 (offset 0): Y position (bits 0-7), various flags
    #   Attribute 1 (offset 2): X position (bits 8-0 of word), size, affine
    #   Attribute 2 (offset 4): Tile number (bits 0-9), priority, palette
    #
    # GBATEK Reference:
    #   Attr0 bits: 0-7=Y, 8=rot/scale enable, 9=obj_disable/double_size, 10-11=mode, 12=mosaic, 13=color mode(0=4bpp,1=8bpp), 14-15=shape
    #   Attr1 bits: 0-8=X, 9-13=affine param (when affine) / 9=H flip, 10=V flip (when non-affine), 14-15=size
    #   Attr2 bits: 0-9=tile#, 10-11=priority, 12-15=palette (4bpp only)
    # ========================================================================

    # Sprite size lookup table: [shape][size] = (width, height)
    SPRITE_SIZES = {
        # Square shapes (shape 0)
        0: {0: (8, 8), 1: (16, 16), 2: (32, 32), 3: (64, 64)},
        # Horizontal rectangles (shape 1): wider than tall — GBATEK 7.4.2
        1: {0: (16, 8), 1: (32, 8), 2: (32, 16), 3: (64, 32)},
        # Vertical rectangles (shape 2): taller than wide — GBATEK 7.4.2
        2: {0: (8, 16), 1: (8, 32), 2: (16, 32), 3: (32, 64)},
        # Reserved shape 3 - treat as 8x8
        3: {0: (8, 8), 1: (8, 8), 2: (8, 8), 3: (8, 8)},
    }

    # OAM affine matrix parameter addresses (32 bytes per matrix)
    # Matrix 0: 0x07000000 + 0x20 = 0x07000020
    # Matrix 1: 0x07000000 + 0x28 = 0x07000028
    # etc. Each matrix is 32 bytes (8 u16 values)
    OAM_AFFINE_BASE = 0x07000000
    OAM_AFFINE_STRIDE = 32  # 32 bytes between matrices

    def parse_oam(self, oam_snapshot=None):
        """Parse OAM to build sprite display list.
        
        Args:
            oam_snapshot: Optional pre-captured OAM bytes. If None, reads live
                from memory (for mid-frame sprite rendering). If provided,
                reads from the frame-start snapshot (for frame-end compositing
                to match mGBA's visible-period semantics).
        
        Reads all 128 sprite entries from OAM at 0x07000000-0x070003FF.
        Filters out sprites with Y=224+ (off-screen vertically).
        Returns list of sprite dictionaries with parsed attributes.
        """
        self.sprite_list = []
        
        for i in range(128):
            if oam_snapshot is not None:
                # Frame-end composite: read from the frame-start snapshot
                offset = i * 8
                attr0 = self._read_u16_from_snapshot(oam_snapshot, offset)
                attr1 = self._read_u16_from_snapshot(oam_snapshot, offset + 2)
                attr2 = self._read_u16_from_snapshot(oam_snapshot, offset + 4)
            else:
                # Mid-frame render: read live from memory
                oam_addr = 0x07000000 + (i * 8)
                attr0 = self.memory.read_u16(oam_addr)
                attr1 = self.memory.read_u16(oam_addr + 2)
                attr2 = self.memory.read_u16(oam_addr + 4)
            
            # Extract Attribute 0 fields (GBATEK reference)
            y = attr0 & 0xFF  # Y position (0-255, 224+ = offscreen)
            rotate_scale = (attr0 >> 8) & 0x1  # Bit 8: Rotation/Scaling flag
            obj_disable = (attr0 >> 9) & 0x1  # Bit 9: OBJ disable (when not affine)
            mode = (attr0 >> 10) & 0x3  # Bits 10-11: OBJ Mode (0=normal, 1=semi-trans, 2=obj window, 3=prohibited)
            mosaic = (attr0 >> 12) & 0x1  # Bit 12: Mosaic
            color_mode = (attr0 >> 13) & 0x1  # Bit 13: 0=4BPP, 1=8BPP
            shape = (attr0 >> 14) & 0x3  # Bits 14-15: Shape (0=square, 1=horizontal, 2=vertical, 3=prohibited)
            
            # Extract Attribute 1 fields
            x = attr1 & 0x1FF  # X position (0-511, wraps at 256 for display)
            affine_param = (attr1 >> 9) & 0x1F  # Bits 9-13: Rotation/scaling parameter (when affine) or unused
            flip_h = (attr1 >> 12) & 0x1  # Bit 12: Horizontal flip (when NOT affine)
            flip_v = (attr1 >> 13) & 0x1  # Bit 13: Vertical flip (when NOT affine)
            size = (attr1 >> 14) & 0x3  # Bits 14-15: Size index
            
            # Extract Attribute 2 fields
            tile_num = attr2 & 0x3FF  # Tile number (0-1023)
            priority = (attr2 >> 10) & 0x3  # Priority (0-3, 0=highest)
            palette_num = (attr2 >> 12) & 0xF  # Palette number (0-15, 4BPP only)
            
            # Filter: Y >= 224 means sprite is off-screen vertically
            # X is 9-bit (0-511) but displayable range is 0-239
            if y >= 224:
                continue
            
            # Get sprite dimensions based on shape and size
            if shape in self.SPRITE_SIZES and size in self.SPRITE_SIZES[shape]:
                width, height = self.SPRITE_SIZES[shape][size]
            else:
                width, height = 8, 8  # Default fallback
            
            # Calculate affine matrix index (0-31, 4 groups of 8)
            matrix_idx = (i // 4) % 32
            
            self.sprite_list.append({
                "y": y,
                "x": x,
                "width": width,
                "height": height,
                "attr0": attr0,
                "attr1": attr1,
                "attr2": attr2,
                "mode": mode,
                "shape": shape,
                "size": size,
                "color_mode": color_mode,
                "rotate_scale": rotate_scale,  # From attr0 bit 8
                "obj_disable": obj_disable,
                "affine_param": affine_param,
                "flip_h": flip_h,
                "flip_v": flip_v,
                "tile_num": tile_num,
                "priority": priority,
                "oam_index": i,
                "palette_num": palette_num,
                "matrix_idx": matrix_idx,
                "mosaic": mosaic,
            })

    def _render_sprites(self, layer_enable: int = 0x3F, oam_snapshot=None):
        """Render all sprites from OAM after background layers.
        
        Args:
            layer_enable: Bitmask for which layers to render
            oam_snapshot: Optional pre-captured OAM bytes. If None, reads live
                from memory (for mid-frame sprite rendering). If provided,
                reads from snapshot (for frame-end compositing to match mGBA).
        
        Called from render_frame() after backgrounds are rendered.
        Handles:
        - 4BPP/8BPP color modes (index 0 = transparent)
        - 2D and 1D OBJ character VRAM mapping (DISPCNT bit 6)
        - Sprite priority (lower value = draw on top)
        - Rotation/scaling (affine sprites)
        - Per-object mosaic
        - Blend target capture (second_target_framebuffer/layer_origin)
        """
        self.parse_oam(oam_snapshot=oam_snapshot)
        # Painter's algorithm: later draws land on top. The reference puts the lowest
        # priority value frontmost, and for equal priorities the lowest OAM index
        # frontmost (GBATEK), so draw descending by priority and OAM index.
        self.sprite_list.sort(key=lambda s: (-s["priority"], -s["oam_index"]))
        for sprite in self.sprite_list:
            self._render_single_sprite(sprite)

    def _render_single_sprite(self, sprite: dict):
        """Render a single sprite to the framebuffer.
        
        Args:
            sprite: Sprite dictionary from parse_oam()
        """
        # Skip disabled sprites per GBATEK:
        # When rotate_scale=0, bit 9 (obj_disable) disables the sprite
        # When rotate_scale=1, bit 9 means double-size (not disable)
        if sprite["rotate_scale"] == 0 and sprite["obj_disable"] == 1:
            return
        
        # Skip forbidden mode (mode 3 is prohibited per GBATEK)
        if sprite["mode"] == 3:
            return
        
        # Skip hidden sprites (mode 2 - obj window)
        if sprite["mode"] == 2:
            return
        
        # Semi-transparent sprites (mode 1) require blend enable check
        semi_transparent = sprite["mode"] == 1
        
        y = sprite["y"]
        x = sprite["x"] & 0xFF
        width = sprite["width"]
        height = sprite["height"]
        tile_num = sprite["tile_num"]
        palette_num = sprite["palette_num"]
        color_mode = sprite["color_mode"]

        # Apply rotation/scaling if enabled
        if sprite["rotate_scale"]:
            self._render_affine_sprite(sprite)
            return
        
        # Render normal (non-rotated) sprite
        # Calculate base tile address in VRAM (OBJ char base = 0x06010000 per mGBA BASE_TILE)
        # mGBA uses 32-byte units for tile addressing regardless of color mode:
        # - 4BPP: 32 bytes per tile (8x8 pixels × 4 bits / 8)
        # - 8BPP: 32-byte chunks (tile index refers to 32-byte units, not 64-byte tiles)
        vram_base = 0x06010000  # mGBA BASE_TILE = 0x00010000 → physical 0x06010000
        tile_size = 32  # mGBA uses 32-byte units for both 4BPP and 8BPP
        
        # VRAM tile addressing - DISPCNT bit 6 controls OBJ character VRAM mapping
        #   1D mapping (bit 6 == 1): tiles are linear, stride = sprite width in tiles
        #   2D mapping (bit 6 == 0): 32-tile row stride
        if self.obj_character_vram_mapping:
            tiles_per_row = width // 8
        else:
            tiles_per_row = 32
        vram_offset = 0
        
        for py in range(height):
            # SITE B: extend right edge when mosaic=1 (mGBA rounds to ceil((x0+width)/h)*h)
            if sprite.get("mosaic", 0):
                h_size = self._obj_mosaic_snapshots[(y + py) % self.screen_height][0] if (y + py) % self.screen_height < self.screen_height else self.obj_mosaic_h
                if h_size > 0:
                    import math
                    extended_width = min(math.ceil((x + width) / h_size) * h_size - x, self.screen_width - x)
                else:
                    extended_width = width
            else:
                extended_width = width
            
            for px in range(extended_width):
                # Calculate actual scanline Y for this pixel (handles screen wrap)
                scanline_y = (y + py) % self.screen_height
                if sprite.get("mosaic", 0):
                    # SITE A: pass screen x and flip status for mGBA's screen-anchored formula
                    src_px, src_py = self._apply_mosaic(px, py, is_obj=True, scanline_y=scanline_y,
                                                        sprite_x=x, sprite_width=width, flip_h=sprite["flip_h"])
                else:
                    src_px, src_py = px, py
                tile_x = src_px // 8
                tile_y = src_py // 8
                local_x = src_px % 8
                local_y = src_py % 8
                
                # Handle horizontal flip
                if sprite["flip_h"]:
                    tile_x = (width // 8) - 1 - tile_x
                    local_x = 7 - local_x
                
                # Handle vertical flip
                if sprite["flip_v"]:
                    tile_y = (height // 8) - 1 - tile_y
                    local_y = 7 - local_y
                
                # Calculate global tile number (with 2D mode offset if applicable)
                global_tile = tile_num + vram_offset + tile_y * tiles_per_row + tile_x
                
                # Calculate address in VRAM
                tile_addr = vram_base + global_tile * tile_size
                
                # Read pixel from tile
                if color_mode == 0:
                    # 4BPP: 2 pixels packed in 1 byte
                    byte_offset = local_y * 4 + (local_x // 2)
                    byte_val = self.memory.read_u8(tile_addr + byte_offset)
                    if local_x % 2 == 0:
                        color_idx = byte_val & 0x0F
                    else:
                        color_idx = (byte_val >> 4) & 0x0F
                else:
                    # 8BPP: 1 byte per pixel
                    byte_offset = local_y * 8 + local_x
                    color_idx = self.memory.read_u8(tile_addr + byte_offset)

                # Skip transparent pixels
                if color_idx == 0:
                    continue
                
                # Calculate screen position
                screen_x = x + px
                screen_y = y + py
                
                # Check bounds
                if not (0 <= screen_x < self.screen_width and 
                        0 <= screen_y < self.screen_height):
                    continue
                
                # Get color from sprite palette
                if color_mode == 0:
                    # 4BPP: 16-color sprite palette
                    sprite_palette_base = 0x05000200
                    palette_addr = sprite_palette_base + (sprite["palette_num"] * 32) + (color_idx * 2)
                else:
                    # 8BPP: 256-color sprite palette at 0x05000200
                    palette_addr = 0x05000200 + (color_idx * 2)
                
                color_val = self.memory.read_u16(palette_addr)
                sprite_r = _c5to8((color_val >> 0) & 0x1F)
                sprite_g = _c5to8((color_val >> 5) & 0x1F)
                sprite_b = _c5to8((color_val >> 10) & 0x1F)
                
                # Handle semi-transparent sprites (mode 1)
                if semi_transparent:
                    # A semi-transparent OBJ blends against the pixel already present,
                    # using the BLDALPHA factors. Measured on dynamic-isometric: with
                    # EVA=EVB=8 and under=(140,82,57) this yields (70,41,28), which is
                    # the reference value, so the blend applies regardless of BLDCNT's
                    # first-target bits (the ROM has bldcnt=0x0100 there).
                    eva = min(self.bldalpha_eva, 16)
                    evb = min(self.bldalpha_evb, 16)
                    under_r, under_g, under_b = self.framebuffer[screen_y][screen_x]

                    r = min((sprite_r * eva + under_r * evb) // 16, 255)
                    g = min((sprite_g * eva + under_g * evb) // 16, 255)
                    b = min((sprite_b * eva + under_b * evb) // 16, 255)
                else:
                    r, g, b = sprite_r, sprite_g, sprite_b
                
                self.second_target_framebuffer[screen_y][screen_x] = self.framebuffer[screen_y][screen_x]
                self.second_target_layer[screen_y][screen_x] = self.layer_origin[screen_y][screen_x]
                self.framebuffer[screen_y][screen_x] = (r, g, b)
                self.layer_origin[screen_y][screen_x] = 4

    def _render_affine_sprite(self, sprite: dict):
        """Render a sprite with rotation/scaling transformation.
        
        Reads affine transformation matrix from OAM and applies
        rotation and scaling to sprite pixels.
        
        Args:
            sprite: Sprite dictionary with rotate_scale=True
        """
        y = sprite["y"]
        x = sprite["x"] & 0xFF
        width = sprite["width"]
        height = sprite["height"]
        tile_num = sprite["tile_num"]
        matrix_idx = sprite["matrix_idx"]
        
        # Read affine matrix parameters from OAM
        # Matrix format: PA, PB, PC, PD (4 × s16.8 = 8 bytes)
        # Followed by X, Y position (2 × s19.8 = 4 bytes) - not used for sprites
        matrix_base = self.OAM_AFFINE_BASE + 0x20 + (matrix_idx * self.OAM_AFFINE_STRIDE)
        
        try:
            pa = self._read_oam_fixed16_8(matrix_base + 0)
            pb = self._read_oam_fixed16_8(matrix_base + 2)
            pc = self._read_oam_fixed16_8(matrix_base + 4)
            pd = self._read_oam_fixed16_8(matrix_base + 6)
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at sprite x={x} y={y} OAM matrix read: {e}") from e
            # Default to identity if read fails
            pa, pb, pc, pd = 1.0, 0.0, 0.0, 1.0
        
        # Center of sprite for rotation
        cx = width / 2
        cy = height / 2
        
        # VRAM tile addressing - OBJ char base is 0x06010000 per mGBA BASE_TILE
        # mGBA uses 32-byte units for tile addressing regardless of color mode
        vram_base = 0x06010000  # mGBA BASE_TILE = 0x00010000 → physical 0x06010000
        tile_size = 32  # mGBA uses 32-byte units for both 4BPP and 8BPP
        if self.obj_character_vram_mapping:
            tiles_per_row = width // 8
        else:
            tiles_per_row = 32
        vram_offset = 0
        
        # Render sprite with affine transformation
        for py in range(height):
            for px in range(width):
                if sprite.get("mosaic", 0):
                    mpx, mpy = self._apply_mosaic(px, py, is_obj=True)
                else:
                    mpx, mpy = px, py
                rel_x = mpx - cx
                rel_y = mpy - cy
                src_x = pa * rel_x + pb * rel_y + cx
                src_y = pc * rel_x + pd * rel_y + cy
                
                # Check if source pixel is within sprite bounds
                if not (0 <= src_x < width and 0 <= src_y < height):
                    continue
                
                # Calculate source tile and pixel
                tile_x = int(src_x) // 8
                tile_y = int(src_y) // 8
                local_x = int(src_x) % 8
                local_y = int(src_y) % 8
                
                # Calculate global tile number (with 2D mode offset if applicable)
                global_tile = tile_num + vram_offset + tile_y * tiles_per_row + tile_x
                tile_addr = vram_base + global_tile * tile_size
                
                # Read pixel from tile
                byte_offset = local_y * 4 + (local_x // 2)
                byte_val = self.memory.read_u8(tile_addr + byte_offset)

                if local_x % 2 == 0:
                    color_idx = byte_val & 0x0F
                else:
                    color_idx = (byte_val >> 4) & 0x0F
                
                # Skip transparent
                if color_idx == 0:
                    continue
                
                # Calculate screen position
                screen_x = x + px
                screen_y = y + py
                
                if not (0 <= screen_x < self.screen_width and 
                        0 <= screen_y < self.screen_height):
                    continue
                
                # Get color from sprite palette
                sprite_palette_base = 0x05000200
                palette_addr = sprite_palette_base + (sprite["palette_num"] * 32) + (color_idx * 2)
                
                try:
                    color_val = self.memory.read_u16(palette_addr)
                    r = _c5to8((color_val >> 0) & 0x1F)
                    g = _c5to8((color_val >> 5) & 0x1F)
                    b = _c5to8((color_val >> 10) & 0x1F)
                    self.second_target_framebuffer[screen_y][screen_x] = self.framebuffer[screen_y][screen_x]
                    self.second_target_layer[screen_y][screen_x] = self.layer_origin[screen_y][screen_x]
                    self.framebuffer[screen_y][screen_x] = (r, g, b)
                    self.layer_origin[screen_y][screen_x] = 4
                except (IndexError, KeyError, ValueError) as e:
                    if _DEBUG_PPU:
                        raise RuntimeError(f"PPU error at sprite x={screen_x} y={screen_y} palette read: {e}") from e
                    continue

    def _read_u16_from_snapshot(self, snapshot: bytes, offset: int) -> int:
        """Read a 16-bit value from OAM snapshot.
        
        Args:
            snapshot: The OAM snapshot bytes
            offset: Offset within the snapshot bytes
            
        Returns:
            16-bit unsigned value
        """
        if offset + 1 >= len(snapshot):
            return 0
        return snapshot[offset] | (snapshot[offset + 1] << 8)
    
    def _read_oam_fixed16_8(self, addr: int) -> float:
        """Read a s1.7.8 fixed-point value from OAM.
        
        Args:
            addr: Memory address to read from
            
        Returns:
            Float value representing the fixed-point number
        """
        value = self.memory.read_u16(addr)
        # Convert from s1.7.8 to float
        if value & 0x8000:
            value = value - 0x10000
        return value / 256.0
    # MMIO Register addresses
    REG_DISPCNT = 0x04000000
    REG_GREENSWP = 0x04000002
    REG_DISPSTAT = 0x04000004
    REG_VCOUNT = 0x04000006

    # BG Control registers
    REG_BG0CNT = 0x04000008
    REG_BG1CNT = 0x0400000A
    REG_BG2CNT = 0x0400000C
    REG_BG3CNT = 0x0400000E

    # BG Scroll registers
    REG_BG0HOFS = 0x04000010
    REG_BG0VOFS = 0x04000012
    REG_BG1HOFS = 0x04000014
    REG_BG1VOFS = 0x04000016
    REG_BG2HOFS = 0x04000018
    REG_BG2VOFS = 0x0400001A
    REG_BG3HOFS = 0x0400001C
    REG_BG3VOFS = 0x0400001E

    # BG2 Affine parameters
    REG_BG2PA = 0x04000020  # 16.16 fixed point
    REG_BG2PB = 0x04000022
    REG_BG2PC = 0x04000024
    REG_BG2PD = 0x04000026
    REG_BG2X = 0x04000028  # 8.8 fixed point
    REG_BG2Y = 0x0400002C

    # BG3 Affine parameters
    REG_BG3PA = 0x04000030  # 16.16 fixed point
    REG_BG3PB = 0x04000032
    REG_BG3PC = 0x04000034
    REG_BG3PD = 0x04000036
    REG_BG3X = 0x04000038  # 8.8 fixed point
    REG_BG3Y = 0x0400003C

    # Window registers
    REG_WIN0H = 0x04000040
    REG_WIN1H = 0x04000042
    REG_WIN0V = 0x04000044
    REG_WIN1V = 0x04000046
    REG_WININ = 0x04000048
    REG_WINOUT = 0x0400004A

    # Mosaic register
    REG_MOSAIC = 0x0400004C

    # Blending registers
    REG_BLDCNT = 0x04000050
    REG_BLDALPHA = 0x04000052
    REG_BLDY = 0x04000054

    # Sprite/OBJ registers
    REG_DISPSTAT2 = 0x04000056

    def __init__(self, memory):
        self.memory = memory

        # Asset storage (for runtime tilemap/palette/sprite data)
        self.palette_bg = []
        self.tiles_4bpp = []
        self.bg0_tilemap = [0] * 1024
        self.bg1_tilemap = [0] * 1024
        self.bg2_tilemap = [0] * 1024
        self.bg3_tilemap = [0] * 1024
        self.sprite_list = []

        # Display control - use sensible defaults (mode 3, all BGs)
        # But read actual DISPCNT from memory if available
        self.mode = 3
        self.display_frame_select = 0
        self.hblank_interval_free = False
        self.obj_character_vram_mapping = False
        self.forced_blank = True  # Match dispcnt init value 0x0480 (bit 7 = forced blank ON)
        self.bg0_enable = True
        self.bg1_enable = True
        self.bg2_enable = True
        self.bg3_enable = True
        self.obj_enable = True
        self.win0_enable = False
        
        # Read DISPCNT from memory to get actual mode
        if self.memory:
            dispcnt = self.memory.read_u16(self.REG_DISPCNT)
            mode = dispcnt & 0x7
            if mode <= 5:
                self.mode = mode
            self.display_frame_select = (dispcnt >> 4) & 1
            self.hblank_interval_free = bool((dispcnt >> 5) & 1)
            self.obj_character_vram_mapping = bool((dispcnt >> 6) & 1)
            self.forced_blank = bool((dispcnt >> 7) & 1)
            self.bg0_enable = bool(dispcnt & 0x0100)
            self.bg1_enable = bool(dispcnt & 0x0200)
            self.bg2_enable = bool(dispcnt & 0x0400)
            self.bg3_enable = bool(dispcnt & 0x0800)
            self.obj_enable = bool(dispcnt & 0x1000)
        self.win1_enable = False
        self.obj_window_enable = False
        self.dispcnt = dispcnt if self.memory else 0x0480
        self._obj_window_rects = []
        
        # Cache for VRAM/palette data (updated each frame for JIT)
        self._vram_cache = None
        self._palette_cache = None
        
        # F693 FIX: OAM snapshot for frame-end sprite compositing (captured at
        # frame start in step_scanline_pre, read by the frame-end composite).
        self._oam_snapshot = None
        
        # Screen dimensions
        self.screen_width = 240
        self.screen_height = 160

        # Per-scanline BG2 affine snapshots for HBlank-DMA support.
        # Fixed-size array indexed by vcount (0..159) so that step_scanline() being
        # called from both the main loop and the fallback interpreter is idempotent:
        # the same vcount overwrites the same slot instead of appending duplicates.
        self._bg2_affine_snapshots = [None] * self.screen_height
        # Palette entry 0 per scanline: games rewrite it mid-frame for gradients.
        self._backdrop_snapshots = [None] * self.screen_height

        # Per-scanline OBJ mosaic snapshots for mid-frame MOSAIC register changes.
        # Each entry is (h_size, v_size) tuple for that scanline's sprite rendering.
        self._obj_mosaic_snapshots = [(1, 1)] * self.screen_height

        # Per-scanline BG scroll snapshots (SC0X/SC0Y) for VCount IRQ updates.
        # Games write scroll registers mid-frame via VCount IRQ; the renderer must
        # read the latched per-row values, not the frame-start constants.
        self._bg_hofs_snapshots = [None] * self.screen_height
        self._bg_vofs_snapshots = [None] * self.screen_height

        # BG configurations (per layer)
        self.bg_priority = [0] * 4
        self.bg_char_block = [0] * 4
        self.bg_mosaic = [False] * 4
        self.bg256 = [False] * 4
        self.bg_screen_block = [0] * 4
        self.bg_affine = [False] * 4
        self.bg_size = [0] * 4  # 0=256x256, 1=512x256, 2=256x512, 3=512x512
        
        # Read BGxCNT registers to get BG configuration (after initializing lists)
        if self.memory:
            for bg in range(4):
                bg_cnt_addr = 0x04000008 + bg * 2  # BG0CNT=0x04000008, BG1CNT=0x0400000A, etc.
                bg_cnt = self.memory.read_u16(bg_cnt_addr)
                self.bg_priority[bg] = bg_cnt & 0x03
                self.bg_char_block[bg] = (bg_cnt >> 2) & 0x03
                self.bg_mosaic[bg] = bool(bg_cnt & 0x0040)
                self.bg256[bg] = bool(bg_cnt & 0x0080)  # 8BPP if set
                self.bg_screen_block[bg] = (bg_cnt >> 8) & 0x1F
                self.bg_affine[bg] = bool((bg_cnt >> 13) & 1)  # Area Overflow bit (bit 13, affine BG2/BG3 only)
                self.bg_size[bg] = (bg_cnt >> 14) & 0x03

        # BG scroll offsets
        self.bg_hofs = [0] * 4
        self.bg_vofs = [0] * 4

        # BG2 affine transformation parameters (read from MMIO)
        self.bg2_pa = 256  # 1.0 in 16.16 fixed point
        self.bg2_pb = 0
        self.bg2_pc = 0
        self.bg2_pd = 256  # 1.0 in 16.16 fixed point
        self.bg2_x = 0
        self.bg2_y = 0

        # BG3 affine transformation parameters (read from MMIO)
        self.bg3_pa = 256  # 1.0 in 16.16 fixed point
        self.bg3_pb = 0
        self.bg3_pc = 0
        self.bg3_pd = 256  # 1.0 in 16.16 fixed point
        self.bg3_x = 0
        self.bg3_y = 0

        # Blending configuration
        self.bldcnt = 0
        self.bldalpha_eva = 0
        self.bldalpha_evb = 0
        self.bldy = 0
        # Window blend configuration (from BLDWIN)
        self.bldwin_alpha_win0 = 0
        self.bldwin_y_win0 = 0
        self.bldwin_alpha_win1 = 0
        self.bldwin_y_win1 = 0

        # Window configuration
        self.win0_left = 0
        self.win0_right = 240
        self.win0_top = 0
        self.win0_bottom = 160
        self.win1_left = 0
        self.win1_right = 240
        self.win1_top = 0
        self.win1_bottom = 160

        # F714 FIX: Track the previous line's vcount (before increment) for
        # phase-aware VCOUNT reads. mGBA increments vcount at the HBLANK→HDRAW
        # transition (next line's Hdraw start), so VCOUNT reads N throughout
        # scanline N (both HDRAW and HBLANK phases). We store the pre-increment
        # vcount to return the correct value during HBLANK.
        self._prev_vcount = 0

        # Edge-triggered window Y state. mGBA's GBAVideoSoftwareRendererStepWindow
        # (mgba/src/gba/renderers/video-software.c:881-890) turns a window ON only when
        # the scanline equals its start row and OFF only when it equals its end row:
        #
        #     if (y == win->v.start + win->offsetY) win->on = true;
        #     if (y == win->v.end + win->offsetY)   win->on = false;
        #
        # So a mid-frame write that MOVES the start row does not turn a window off. A
        # range test instead (start <= y < end) does turn it off, which is wrong for
        # window_midframe.gba: it writes WIN0V Y1=101 -> 110 mid-frame and the reference
        # keeps the window on until Y2=141.
        self._win0_on = False
        self._win1_on = False

        # Per-scanline window snapshots: (left, right, top, bottom) for WIN0/WIN1
        # captured at the start of each scanline, before VBlank IRQs update them.
        # Mirrors _bg2_affine_snapshots so mid-frame WIN0V/WIN1V writes take effect.
        self._win0_snapshots = [None] * self.screen_height
        self._win1_snapshots = [None] * self.screen_height
        
        # Per-scanline window control snapshots: winin, winout, and dispcnt window-enable bits
        # These are needed for mid-frame window changes to take effect per-scanline
        self._win0_in_snapshots = [None] * self.screen_height
        self._win0_out_snapshots = [None] * self.screen_height
        self._win1_in_snapshots = [None] * self.screen_height
        self._win1_out_snapshots = [None] * self.screen_height
        self._win0_enable_snapshots = [None] * self.screen_height
        self._win1_enable_snapshots = [None] * self.screen_height

        # Per-scanline DISPCNT snapshots for mid-frame DISPCNT writes.
        # Stores full DISPCNT value indexed by scanline (0..159).
        self._dispcnt_snapshot = [0] * self.screen_height

        # Per-scanline DISPSTAT/VCOUNT latches for games that poll these registers.
        # Captured at the START of each scanline (before vcount increment),
        # so reads during HBlank/VBlank return the correct latched values.
        self._dispstat_snapshot = [0] * 228
        self._vcount_snapshot = [0] * 228

        # Window control bits (which layers enabled in each window)
        self.win0_in_enable = 0  # Bits: 0-3 = BG0-3, 4 = OBJ, 5 = Blend
        self.win0_out_enable = 0
        self.win1_in_enable = 0
        self.win1_out_enable = 0
        self.win_obj_enable = 0
        # Full WINOUT register value (for OBJ window bits 8-12)
        self.winout_register = 0
        # WINOUT OBJ enable bit (OBJ displayed outside window area)
        self.winout_obj_enable = False

        # Mosaic configuration
        self.bg_mosaic_h = 1  # Horizontal size (1-16 pixels)
        self.bg_mosaic_v = 1  # Vertical size (1-16 pixels)
        self.obj_mosaic_h = 1
        self.obj_mosaic_v = 1
        self.mosaic_enabled = False

        # Display status
        self.vcount = 0
        self.vblank = False
        self.hblank = False
        self.vcount_trigger = False
        self.lyc = 0  # LY Compare register (bits 8-15 of DISPSTAT)
        self.vblank_irq_enable = False
        self.hblank_irq_enable = False
        self.vcount_irq_enable = False

        # Framebuffer
        self.framebuffer: List[List[Tuple[int, int, int]]] = []
        self._init_framebuffer()
        self._mode2_active = False

    def get_surface(self) -> "pygame.Surface":
        """Convert framebuffer to pygame Surface for screenshot.

        Uses surfarray.blit_array() for bulk pixel transfer (~100x faster than set_at)."""
        import pygame

        try:
            import numpy as np

            arr = np.array(self.framebuffer, dtype=np.uint8)
            # Transpose from (height, width, 3) to (width, height, 3) for blit_array
            arr = np.transpose(arr, (1, 0, 2))
            surf = pygame.Surface((self.screen_width, self.screen_height))
            pygame.surfarray.blit_array(surf, arr)
            return surf
        except ImportError:
            # Fallback: per-pixel set_at if numpy not available
            surf = pygame.Surface((self.screen_width, self.screen_height))
            for y in range(self.screen_height):
                for x in range(self.screen_width):
                    color = self.framebuffer[y][x]
                    surf.set_at((x, y), color)
            return surf

    def get_swallowed_count(self) -> int:
        """Return the count of swallowed PPU exceptions."""
        return _SWALLOWED_COUNT

    def _init_framebuffer(self):
        """Initialize the framebuffer with the backdrop color (palette entry 0)."""
        global _SWALLOWED_COUNT
        backdrop = (0, 0, 0)
        try:
            color_val = self.memory.read_u16(0x05000000)
            r = (color_val >> 0) & 0x1F
            g = (color_val >> 5) & 0x1F
            b = (color_val >> 10) & 0x1F
            backdrop = (_c5to8(r), _c5to8(g), _c5to8(b))
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at backdrop color read: {e}") from e
            _SWALLOWED_COUNT += 1
        self.framebuffer = [
            [backdrop for _ in range(self.screen_width)] for _ in range(self.screen_height)
        ]
        # Track which BG layer (0-3) or OBJ (4) or backdrop (5) each pixel belongs to
        self.layer_origin = [[5]*240 for _ in range(160)]
        # Second target framebuffer for blend operations
        self.second_target_framebuffer = [[None]*240 for _ in range(160)]
        # Second target layer index for blend operations (5 = backdrop)
        self.second_target_layer = [[5]*240 for _ in range(160)]

    def _get_vram_data(self) -> bytes:
        """Get VRAM data as bytes for JIT functions.

        Returns 128KB = 96KB VRAM + 16KB copy of start for double buffering.
        Mode 3/5 page 1 (0x0600A000 + 0x18000 max) reads contiguously at 0xA000-0x1BFFF.
        """
        vram_start = 0x06000000
        vram_size = 0x18000  # 96KB
        pad_size = 0x4000    # 16KB
        global _SWALLOWED_COUNT
        try:
            raw = bytearray(self.memory.read_range(vram_start, vram_size))
            raw.extend(raw[:pad_size])
            return bytes(raw)
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at VRAM data read: {e}") from e
            _SWALLOWED_COUNT += 1
            return b'\x00' * (vram_size + pad_size)

    def _get_palette_data(self) -> bytes:
        """Get palette RAM data as bytes for JIT functions."""
        palette_start = 0x05000000
        palette_end = 0x05000400
        global _SWALLOWED_COUNT
        try:
            return bytes(self.memory.read_range(palette_start, palette_end - palette_start))
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at palette data read: {e}") from e
            _SWALLOWED_COUNT += 1
            return b'\x00' * (palette_end - palette_start)

    def write_register(self, addr: int, value: int):
        """Handle MMIO writes to PPU registers"""

        # Handle affine matrix registers for BG2
        if addr == self.REG_BG2PA:
            self.bg2_pa = value
        elif addr == self.REG_BG2PB:
            self.bg2_pb = value
        elif addr == self.REG_BG2PC:
            self.bg2_pc = value
        elif addr == self.REG_BG2PD:
            self.bg2_pd = value
        elif addr == self.REG_BG2X:
            self.bg2_x = (self.bg2_x & 0xFFFF0000) | (value & 0xFFFF)
        elif addr == self.REG_BG2X + 2:
            self.bg2_x = (self.bg2_x & 0x0000FFFF) | (value << 16)
            # Sign-extend from 28 bits
            self.bg2_x &= 0x0FFFFFFF
            if self.bg2_x & 0x08000000:
                self.bg2_x -= 0x10000000
        elif addr == self.REG_BG2Y:
            self.bg2_y = (self.bg2_y & 0xFFFF0000) | (value & 0xFFFF)
        elif addr == self.REG_BG2Y + 2:
            self.bg2_y = (self.bg2_y & 0x0000FFFF) | (value << 16)
            self.bg2_y &= 0x0FFFFFFF
            if self.bg2_y & 0x08000000:
                self.bg2_y -= 0x10000000

        # Handle affine matrix registers for BG3
        elif addr == self.REG_BG3PA:
            self.bg3_pa = value
        elif addr == self.REG_BG3PB:
            self.bg3_pb = value
        elif addr == self.REG_BG3PC:
            self.bg3_pc = value
        elif addr == self.REG_BG3PD:
            self.bg3_pd = value
        elif addr == self.REG_BG3X:
            self.bg3_x = (self.bg3_x & 0xFFFF0000) | (value & 0xFFFF)
        elif addr == self.REG_BG3X + 2:
            self.bg3_x = (self.bg3_x & 0x0000FFFF) | (value << 16)
            self.bg3_x &= 0x0FFFFFFF
            if self.bg3_x & 0x08000000:
                self.bg3_x -= 0x10000000
        elif addr == self.REG_BG3Y:
            self.bg3_y = (self.bg3_y & 0xFFFF0000) | (value & 0xFFFF)
        elif addr == self.REG_BG3Y + 2:
            self.bg3_y = (self.bg3_y & 0x0000FFFF) | (value << 16)
            self.bg3_y &= 0x0FFFFFFF
            if self.bg3_y & 0x08000000:
                self.bg3_y -= 0x10000000

        # Window registers
        # mGBA layout: low byte = end (right/bottom), high byte = start (left/top)
        elif addr == self.REG_WIN0H:
            self.win0_right = value & 0xFF
            self.win0_left = (value >> 8) & 0xFF
            if self.win0_left > 240 and self.win0_left > self.win0_right:
                self.win0_left = 0
            if self.win0_right > 240:
                self.win0_right = 240
                if self.win0_left > 240:
                    self.win0_left = 240
        elif addr == self.REG_WIN1H:
            self.win1_right = value & 0xFF
            self.win1_left = (value >> 8) & 0xFF
            if self.win1_left > 240 and self.win1_left > self.win1_right:
                self.win1_left = 0
            if self.win1_right > 240:
                self.win1_right = 240
                if self.win1_left > 240:
                    self.win1_left = 240
        elif addr == self.REG_WIN0V:
            self.win0_bottom = value & 0xFF
            self.win0_top = (value >> 8) & 0xFF

        elif addr == self.REG_WIN1V:
            self.win1_bottom = value & 0xFF
            self.win1_top = (value >> 8) & 0xFF
        elif addr == self.REG_WININ:
            # WININ: bits 0-5 = window 0 in, bits 8-13 = window 1 in
            self.win0_in_enable = value & 0x3F
            self.win1_in_enable = (value >> 8) & 0x3F
        elif addr == self.REG_WINOUT:
            # WINOUT: bits 0-3 = BG0-3 out, bit 4 = OBJ out, bit 5 = Blend out
            # Bits 8-11 = BG0-3 in OBJ window, bit 12 = OBJ in OBJ window
            self.winout_register = value
            self.win0_out_enable = value & 0x1F
            self.win1_out_enable = (value >> 8) & 0x1F
            self.winout_obj_enable = bool((value >> 4) & 1)

        # Mosaic register
        elif addr == self.REG_MOSAIC:
            self.bg_mosaic_h = ((value >> 0) & 0xF) + 1
            self.bg_mosaic_v = ((value >> 4) & 0xF) + 1
            self.obj_mosaic_h = ((value >> 8) & 0xF) + 1
            self.obj_mosaic_v = ((value >> 12) & 0xF) + 1
            self.mosaic_enabled = value != 0

        elif addr == self.REG_BLDCNT:
            self.bldcnt = value & 0x3FFF
        elif addr == self.REG_BLDALPHA:
            self.bldalpha_eva = value & 0x1F
            self.bldalpha_evb = (value >> 8) & 0x1F
        elif addr == self.REG_BLDY:
            self.bldy = value & 0x1F

        # DISPCNT - Display Control
        elif addr == self.REG_DISPCNT:
            mode = value & 0x7
            if mode > 5:
                mode = 5  # Invalid mode, prefer Mode 5 (bitmapped) for visibility
            self.mode = mode
            self.display_frame_select = (value >> 4) & 1
            self.hblank_interval_free = bool((value >> 5) & 1)
            self.obj_character_vram_mapping = bool((value >> 6) & 1)
            self.forced_blank = bool((value >> 7) & 1)
            self.bg0_enable = bool((value >> 8) & 1)
            self.bg1_enable = bool((value >> 9) & 1)
            self.bg2_enable = bool((value >> 10) & 1)
            self.bg3_enable = bool((value >> 11) & 1)
            self.obj_enable = bool((value >> 12) & 1)
            self.win0_enable = bool((value >> 13) & 1)
            self.win1_enable = bool((value >> 14) & 1)
            self.obj_window_enable = bool((value >> 15) & 1)

        # DISPSTAT - Display Status (write LYC and IRQ enables)
        # Also handle 0x04000056-0x04000057 mirror (GBATEK: DISPSTAT mirror at 0x56)
        elif addr == self.REG_DISPSTAT or addr == 0x04000056:
            self.lyc = (value >> 8) & 0xFF
            self.vblank_irq_enable = bool((value >> 3) & 1)
            self.hblank_irq_enable = bool((value >> 4) & 1)
            self.vcount_irq_enable = bool((value >> 5) & 1)

        # BG Control registers
        elif addr == self.REG_BG0CNT:
            self._write_bg_control(0, value)
        elif addr == self.REG_BG1CNT:
            self._write_bg_control(1, value)
        elif addr == self.REG_BG2CNT:
            self._write_bg_control(2, value)
        elif addr == self.REG_BG3CNT:
            self._write_bg_control(3, value)

        # BG Scroll registers
        elif addr == self.REG_BG0HOFS:
            self.bg_hofs[0] = value & 0x1FF
        elif addr == self.REG_BG0VOFS:
            self.bg_vofs[0] = value & 0x1FF
        elif addr == self.REG_BG1HOFS:
            self.bg_hofs[1] = value & 0x1FF
        elif addr == self.REG_BG1VOFS:
            self.bg_vofs[1] = value & 0x1FF
        elif addr == self.REG_BG2HOFS:
            self.bg_hofs[2] = value & 0x1FF
        elif addr == self.REG_BG2VOFS:
            self.bg_vofs[2] = value & 0x1FF
        elif addr == self.REG_BG3HOFS:
            self.bg_hofs[3] = value & 0x1FF
        elif addr == self.REG_BG3VOFS:
            self.bg_vofs[3] = value & 0x1FF

    def _write_bg_control(self, bg_num: int, value: int):
        """Write to BG control register"""
        if bg_num < 0 or bg_num > 3:
            return
        self.bg_priority[bg_num] = value & 0x3
        self.bg_char_block[bg_num] = (value >> 2) & 0x3
        self.bg_mosaic[bg_num] = bool((value >> 6) & 1)
        self.bg256[bg_num] = bool((value >> 7) & 1)
        self.bg_screen_block[bg_num] = (value >> 8) & 0x1F
        self.bg_affine[bg_num] = bool((value >> 13) & 1)
        self.bg_size[bg_num] = (value >> 14) & 0x3

    def read_register(self, addr: int) -> int:
        """Handle MMIO reads from PPU registers - returns 16-bit values"""

        # Handle affine matrix registers for BG2 (read as signed 16-bit)
        if addr == self.REG_BG2PA:
            return self.bg2_pa & 0xFFFF
        elif addr == self.REG_BG2PB:
            return self.bg2_pb & 0xFFFF
        elif addr == self.REG_BG2PC:
            return self.bg2_pc & 0xFFFF
        elif addr == self.REG_BG2PD:
            return self.bg2_pd & 0xFFFF

        # Handle affine matrix registers for BG3 (read as signed 16-bit)
        elif addr == self.REG_BG3PA:
            return self.bg3_pa & 0xFFFF
        elif addr == self.REG_BG3PB:
            return self.bg3_pb & 0xFFFF
        elif addr == self.REG_BG3PC:
            return self.bg3_pc & 0xFFFF
        elif addr == self.REG_BG3PD:
            return self.bg3_pd & 0xFFFF

        # Window registers
        elif addr == self.REG_WIN0H:
            return self.win0_right | (self.win0_left << 8)
        elif addr == self.REG_WIN1H:
            return self.win1_right | (self.win1_left << 8)
        elif addr == self.REG_WIN0V:
            return self.win0_bottom | (self.win0_top << 8)
        elif addr == self.REG_WIN1V:
            return self.win1_bottom | (self.win1_top << 8)
        elif addr == self.REG_WININ:
            return self.win0_in_enable | (self.win1_in_enable << 8)
        elif addr == self.REG_WINOUT:
            return self.win0_out_enable | ((1 if self.winout_obj_enable else 0) << 4) | (self.win1_out_enable << 8)
        # Mosaic register
        elif addr == self.REG_MOSAIC:
            mosaic = 0
            mosaic |= ((self.bg_mosaic_h - 1) & 0xF) << 0
            mosaic |= ((self.bg_mosaic_v - 1) & 0xF) << 4
            mosaic |= ((self.obj_mosaic_h - 1) & 0xF) << 8
            mosaic |= ((self.obj_mosaic_v - 1) & 0xF) << 12
            return mosaic

        elif addr == self.REG_BLDCNT:
            return self.bldcnt
        elif addr == self.REG_BLDALPHA:
            return self.bldalpha_eva | (self.bldalpha_evb << 8)
        elif addr == self.REG_BLDY:
            return self.bldy

        # DISPCNT read
        elif addr == self.REG_DISPCNT:
            dispcnt = 0
            dispcnt |= self.mode & 0x7
            dispcnt |= (self.display_frame_select & 1) << 4
            dispcnt |= (self.hblank_interval_free & 1) << 5
            dispcnt |= (self.obj_character_vram_mapping & 1) << 6
            dispcnt |= (self.forced_blank & 1) << 7
            dispcnt |= (self.bg0_enable & 1) << 8
            dispcnt |= (self.bg1_enable & 1) << 9
            dispcnt |= (self.bg2_enable & 1) << 10
            dispcnt |= (self.bg3_enable & 1) << 11
            dispcnt |= (self.obj_enable & 1) << 12
            dispcnt |= (self.win0_enable & 1) << 13
            dispcnt |= (self.win1_enable & 1) << 14
            dispcnt |= (self.obj_window_enable & 1) << 15
            return dispcnt

        # VCOUNT read — return current scanline counter.
        # F714 FIX: Use _prev_vcount (latched at scanline start) instead of
        # self.vcount (which is incremented at line-end) to match mGBA's phase
        # semantics: VCOUNT reads N throughout scanline N (both HDRAW and HBLANK).
        elif addr == self.REG_VCOUNT:
            if 0 <= self._prev_vcount < 228:
                return self._vcount_snapshot[self._prev_vcount]
            return self._prev_vcount

        # DISPSTAT read — return per-scanline latched value.
        # Games polling DISPSTAT mid-scanline need the value latched at the
        # START of the current scanline, including VBlank/HBlank/VCOUNT-match bits.
        # Also handle 0x04000056 mirror (GBATEK: DISPSTAT mirror at 0x56)
        elif addr == self.REG_DISPSTAT or addr == 0x04000056:
            # Compute DISPSTAT dynamically based on CURRENT self.vcount.
            # This ensures that ROMs polling in tight loops see VBlank=1 when
            # self.vcount >= 160, even if they started polling in the visible region.
            if 0 <= self.vcount < 228:
                dispstat = 0
                # VBlank bit: set when vcount >= 160 (VBlank period)
                if self.vcount >= self.screen_height:
                    dispstat |= 0x0001
                # HBlank bit: cycle-accurate (F609; the F703 license probe, 2026-12-09)
                # The HBlank bit is a PHASE, not a one-way latch: mGBA sets it at the
                # Hblank phase start (cycle 1008, VIDEO_HDRAW_LENGTH — live-confirmed)
                # and CLEARS it at the next line start (cycle 1232, video.c:165 —
                # live-confirmed: the bit reads 0 at the line-end overshoot 1233-1239,
                # which falls in the next scanline's Hdraw phase). The old unbounded
                # window (>= 1006, no cap) kept the bit 1 through the overshoot, making
                # HBL-unset edges structurally unobservable for the timing class (the
                # F684 poison: basic/exact-timing's STAT-edge measurements never ran).
                cycle_offset = getattr(self, '_cycle_offset_this_scanline', 0)
                if 1008 <= cycle_offset < 1232:
                    dispstat |= 0x0002
                # LYC match bit: cycle-accurate (F609)
                # VCount flag is set at cycle 111 of the scanline, not at the end.
                # This matches mGBA's behavior where the VCount IRQ fires at cycle 111.
                cycle_offset = getattr(self, '_cycle_offset_this_scanline', 0)
                if self.vcount == self.lyc:
                    dispstat |= 0x0004
                # Preserve IRQ enable bits from io[] (VBlank IRQ=3, HBlank IRQ=4, VCount IRQ=5)
                # Check both primary (io[4]) and mirror (io[0x56]) locations
                # Mirror takes precedence if set, otherwise use primary
                irq_bits = self.memory.io[4] & 0x38
                if not irq_bits and (self.memory.io[0x56] & 0x38):
                    irq_bits = self.memory.io[0x56] & 0x38
                dispstat |= irq_bits
                # Preserve LYC value (bits 8-15)
                # Mirror takes precedence if set, otherwise use primary
                lyc_val = self.memory.io[5] << 8
                if not lyc_val and (self.memory.io[0x57] << 8):
                    lyc_val = self.memory.io[0x57] << 8
                dispstat |= lyc_val
                return dispstat
            # Fallback: compute from current io[] state
            # Check both primary and mirror locations (mirror takes precedence if set)
            io_val = self.memory.io[4]
            if not io_val and self.memory.io[0x56]:
                io_val = self.memory.io[0x56]
            io_val_high = self.memory.io[5]
            if not io_val_high and self.memory.io[0x57]:
                io_val_high = self.memory.io[0x57]
            return io_val | (io_val_high << 8)
        elif addr == self.REG_BG0CNT:
            return self._read_bg_control(0)
        elif addr == self.REG_BG1CNT:
            return self._read_bg_control(1)
        elif addr == self.REG_BG2CNT:
            return self._read_bg_control(2)
        elif addr == self.REG_BG3CNT:
            return self._read_bg_control(3)

        # BG Scroll read
        elif addr == self.REG_BG0HOFS:
            return self.bg_hofs[0]
        elif addr == self.REG_BG0VOFS:
            return self.bg_vofs[0]
        elif addr == self.REG_BG1HOFS:
            return self.bg_hofs[1]
        elif addr == self.REG_BG1VOFS:
            return self.bg_vofs[1]
        elif addr == self.REG_BG2HOFS:
            return self.bg_hofs[2]
        elif addr == self.REG_BG2VOFS:
            return self.bg_vofs[2]
        elif addr == self.REG_BG3HOFS:
            return self.bg_hofs[3]
        elif addr == self.REG_BG3VOFS:
            return self.bg_vofs[3]

        # BG2 affine X/Y read
        elif addr == self.REG_BG2X:
            return self.bg2_x & 0xFFFF
        elif addr == self.REG_BG2X + 2:
            return (self.bg2_x >> 16) & 0xFFFF
        elif addr == self.REG_BG2Y:
            return self.bg2_y & 0xFFFF
        elif addr == self.REG_BG2Y + 2:
            return (self.bg2_y >> 16) & 0xFFFF

        # BG3 affine X/Y read
        elif addr == self.REG_BG3X:
            return self.bg3_x & 0xFFFF
        elif addr == self.REG_BG3X + 2:
            return (self.bg3_x >> 16) & 0xFFFF
        elif addr == self.REG_BG3Y:
            return self.bg3_y & 0xFFFF
        elif addr == self.REG_BG3Y + 2:
            return (self.bg3_y >> 16) & 0xFFFF

        # Unmapped MMIO register — standard GBA behavior returns 0 for undefined addresses
        return 0

    def _read_bg_control(self, bg_num: int) -> int:
        """Read BG control register"""
        if bg_num < 0 or bg_num > 3:
            # Invalid BG number - return 0
            return 0
        value = 0
        value |= self.bg_priority[bg_num] & 0x3
        value |= (self.bg_char_block[bg_num] & 0x3) << 2
        value |= (self.bg_mosaic[bg_num] & 1) << 6
        value |= (self.bg256[bg_num] & 1) << 7
        value |= (self.bg_screen_block[bg_num] & 0x1F) << 8
        value |= (self.bg_affine[bg_num] & 1) << 13
        value |= (self.bg_size[bg_num] & 0x3) << 14
        return value

    def _decode_tile_4bpp(
    self,
    tile_index: int,
     char_block_base: int) -> List[int]:
        """Decode a 4bpp tile into 64 palette indices (8x8 pixels).

        Args:
            tile_index: Tile number (0-511 for 4bpp mode)
            char_block_base: Character Block Base Address (0-3)

        Returns:
            List of 64 palette indices (0-15) for each pixel in row-major order
        """
        # GBA VRAM structure for 4bpp tiles:
        # Each tile is 64 bytes (512 bits), storing 8x8 pixels with 4 bits per pixel
        # Each row of 8 pixels requires 4 bytes (32 bits)
        # Total: 8 rows * 4 bytes = 32 bytes per tile in standard mapping

        # VRAM address calculation
        vram_base = 0x06000000
        char_block = char_block_base * 0x4000  # Each block is 16KB
        # 32 bytes per 4bpp tile (lower resolution mapping)
        tile_offset = tile_index * 32

        addr = vram_base + char_block + tile_offset

        palette_indices = []

        for row in range(8):
            for col in range(8):
                byte_offset = row * 4 + (col // 2)
                byte_addr = addr + byte_offset

                try:
                    byte_val = self.memory.read_u8(byte_addr)

                    if col % 2 == 0:
                        color_idx = byte_val & 0x0F
                    else:
                        color_idx = (byte_val >> 4) & 0x0F

                    palette_indices.append(color_idx)
                except (IndexError, KeyError, ValueError) as e:
                    if _DEBUG_PPU:
                        raise RuntimeError(f"PPU error at tile 4bpp decode row={row} col={col}: {e}") from e
                    palette_indices.append(0)

        return palette_indices

    
    def _decode_tile_8bpp(
        self,
        tile_index: int,
        char_block_base: int) -> List[int]:
        """Decode an 8BPP tile into 64 palette indices (8x8 pixels).

        Args:
            tile_index: Tile number (0-255 for 8bpp mode)
            char_block_base: Character Block Base Address (0-1 for 8bpp)

        Returns:
            List of 64 palette indices (0-255) for each pixel in row-major order
        """
        # GBA VRAM structure for 8BPP tiles:
        # Each tile is 64 bytes, storing 8x8 pixels with 8 bits per pixel
        # Each row of 8 pixels requires 8 bytes (1 byte per pixel)
        # Total: 8 rows * 8 bytes = 64 bytes per tile

        # VRAM address calculation
        vram_base = 0x06000000
        char_block = char_block_base * 0x4000  # Each block is 16KB
        tile_offset = tile_index * 64  # 64 bytes per 8BPP tile

        addr = vram_base + char_block + tile_offset

        palette_indices = []

        for row in range(8):
            for col in range(8):
                byte_addr = addr + (row * 8) + col

                try:
                    color_idx = self.memory.read_u8(byte_addr)
                    palette_indices.append(color_idx)
                except (IndexError, KeyError, ValueError) as e:
                    if _DEBUG_PPU:
                        raise RuntimeError(f"PPU error at tile 8bpp decode row={row} col={col}: {e}") from e
                    palette_indices.append(0)

        return palette_indices

    def _get_palette_color(self, palette_idx: int) -> Tuple[int, int, int]:
        """Get RGB color from background palette.

        Args:
            palette_idx: Palette entry index (0-15 for BG palettes)

        Returns:
            Tuple of (R, G, B) values (0-255 each)
        """
        # GBA background palettes start at 0x05000000
        # Each palette entry is 2 bytes (15-bit RGB555)
        # Total: 256 entries = 512 bytes (16 palettes * 16 entries * 2 bytes)

        palette_addr = 0x05000000 + (palette_idx * 2)

        try:
            color_val = self.memory.read_u16(palette_addr)
            r = _c5to8((color_val >> 0) & 0x1F)
            g = _c5to8((color_val >> 5) & 0x1F)
            b = _c5to8((color_val >> 10) & 0x1F)
            return (r, g, b)
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at palette index {palette_idx}: {e}") from e
            return (0, 0, 0)

    def _apply_affine_transform(
        self, bg_num: int, x: int, y: int) -> Tuple[int, int]:
        """Apply affine transformation to coordinates using MMIO register values"""

        if bg_num == 2:
            pa = self._fixed_to_float(self.bg2_pa)
            pb = self._fixed_to_float(self.bg2_pb)
            pc = self._fixed_to_float(self.bg2_pc)
            pd = self._fixed_to_float(self.bg2_pd)
            offset_x = self._fixed_8_8_to_float(self.bg2_x)
            offset_y = self._fixed_8_8_to_float(self.bg2_y)
        elif bg_num == 3:
            pa = self._fixed_to_float(self.bg3_pa)
            pb = self._fixed_to_float(self.bg3_pb)
            pc = self._fixed_to_float(self.bg3_pc)
            pd = self._fixed_to_float(self.bg3_pd)
            offset_x = self._fixed_8_8_to_float(self.bg3_x)
            offset_y = self._fixed_8_8_to_float(self.bg3_y)
        else:
            return x, y

        # Apply transformation matrix
        new_x = pa * x + pb * y + offset_x
        new_y = pc * x + pd * y + offset_y

        return int(new_x), int(new_y)

    def _fixed_to_float(self, value: int) -> float:
        """Convert 8.8 fixed point to float (GBA affine BG2PA/PB/PC/PD)"""
        if value & 0x8000:
            value = value - 0x10000
        return value / 256.0

    def _fixed_8_8_to_float(self, value: int) -> float:
        """Convert 8.8 fixed point to float.

        BG2X/BG2Y/BG3X/BG3Y are already sign-extended from 28 bits by the
        write handler. This function must NOT re-extend: Python negative
        ints have infinite leading 1 bits, so `value & 0x800000` is always
        true for negative values, causing double sign-extension.
        """
        return value / 256.0

    def _s178_to_float(self, value: int) -> float:
        """Convert s1.7.8 fixed point to float (16-bit, 256 = 1.0)"""
        if value & 0x8000:
            value = value - 0x10000
        return value / 256.0

    def _is_in_window(self, x: int, y: int, win_num: int) -> bool:
        """Check if coordinate is inside specified window using per-scanline snapshots.
        The Y range is implicit: a scanline only has a snapshot if it falls within
        the window's Y bounds at step_scanline time. The X check is geometric:
        left <= x < right, with GBATEK's left >= right => full width (right=240)."""
        if not (0 <= y < self.screen_height):
            return False
        if win_num == 0:
            snap = self._win0_snapshots[y]
        elif win_num == 1:
            snap = self._win1_snapshots[y]
        else:
            return False
        if snap is None:
            return False
        left, right = snap
        if left >= right:
            return False
        return left <= x < right

    def _is_in_obj_window(self, x: int, y: int) -> bool:
        for sx, sy, w, h in self._obj_window_rects:
            if sy <= y < sy + h and sx <= x < sx + w:
                return True
        return False

    def _get_window_layer_enable(self, x: int, y: int) -> int:
        """Get which layers are enabled at the given coordinate based on windows"""
        # Use per-scanline snapshots to capture mid-frame window register changes
        if 0 <= y < self.screen_height:
            win0_in = self._win0_in_snapshots[y] if self._win0_in_snapshots[y] is not None else self.win0_in_enable
            win0_out = self._win0_out_snapshots[y] if self._win0_out_snapshots[y] is not None else self.win0_out_enable
            win0_en = self._win0_enable_snapshots[y] if self._win0_enable_snapshots[y] is not None else self.win0_enable
            win1_in = self._win1_in_snapshots[y] if self._win1_in_snapshots[y] is not None else self.win1_in_enable
            win1_out = self._win1_out_snapshots[y] if self._win1_out_snapshots[y] is not None else self.win1_out_enable
            win1_en = self._win1_enable_snapshots[y] if self._win1_enable_snapshots[y] is not None else self.win1_enable
        else:
            win0_in = self.win0_in_enable
            win0_out = self.win0_out_enable
            win0_en = self.win0_enable
            win1_in = self.win1_in_enable
            win1_out = self.win1_out_enable
            win1_en = self.win1_enable
        
        # Check WIN0 first
        if win0_en and self._is_in_window(x, y, 0):
            return win0_in

        # Check WIN1
        if win1_en and self._is_in_window(x, y, 1):
            return win1_in

        if self.obj_window_enable and self._obj_window_rects:
            if self._is_in_obj_window(x, y):
                # Inside OBJ window: use WINOUT bits 8-12 for BG+OBJ enables
                # This matches mGBA's objwin.packed = WINOUT >> 8 semantics
                # Bits 8-11 = BG0-BG3, bit 12 = OBJ
                winout_objwin = (self.winout_register >> 8) & 0x1F
                return winout_objwin
            # Outside OBJ window: fall through to normal window logic

        # Outside all windows: use out enables if any window is enabled
        if win0_en or win1_en:
            return win0_out

        return 0x3F  # All enabled by default (BG0-3 + OBJ + Blend)

    def _apply_mosaic(self, x: int, y: int,
                      is_obj: bool = False, bg: int = 0, scanline_y: int = None,
                      sprite_x: int = None, sprite_width: int = None, flip_h: bool = False) -> Tuple[int, int]:
        """Apply mosaic effect to pixel coordinates.
        
        For OBJ with mosaic, use mGBA's screen-anchored formula:
          localX = inX - xOffset*(outX % mosaicH), clamped [0, width-1]
        where outX is screen x, inX is sprite-local x, xOffset=+1 (no flip) or -1 (flip).
        """
        if is_obj:
            if scanline_y is not None and 0 <= scanline_y < self.screen_height:
                h_size, v_size = self._obj_mosaic_snapshots[scanline_y]
            else:
                h_size = self.obj_mosaic_h
                v_size = self.obj_mosaic_v
        else:
            if not self.bg_mosaic[bg]:
                return x, y
            h_size = self.bg_mosaic_h
            v_size = self.bg_mosaic_v

        # Snap Y to block boundaries (V-component, unchanged)
        mosaic_y = (y // v_size) * v_size if v_size > 0 else y
        
        # H-component: use mGBA's screen-anchored formula for OBJ
        if is_obj and sprite_x is not None and h_size > 0:
            # outX = screen x, inX = sprite-local x
            # xOffset = +1 for no flip, -1 for flip
            # localX = inX - xOffset * (outX % h_size), clamped to [0, sprite_width-1]
            outX = sprite_x + x  # screen x
            inX = x  # sprite-local x
            xOffset = -1 if flip_h else 1
            localX = inX - xOffset * (outX % h_size)
            # Clamp to sprite width
            localX = max(0, min(localX, sprite_width - 1))
            mosaic_x = localX
        else:
            # Non-OBJ or no sprite_x: use sprite-local anchor (original behavior)
            mosaic_x = (x // h_size) * h_size if h_size > 0 else x

        return mosaic_x, mosaic_y

    def _read_registers(self):
        """Read PPU state from MMIO registers before rendering.
        
        This is necessary because the PPU may be created before the ROM
        initializes DISPCNT/BGxCNT, and Memory writes do not notify the PPU.
        """
        if not self.memory:
            return
            
        # DISPCNT
        dispcnt = self.memory.read_u16(self.REG_DISPCNT)
        mode = dispcnt & 0x7
        if mode > 5:
            mode = 5
        self.mode = mode
        self.display_frame_select = (dispcnt >> 4) & 1
        self.hblank_interval_free = bool((dispcnt >> 5) & 1)
        self.obj_character_vram_mapping = bool((dispcnt >> 6) & 1)
        self.forced_blank = bool((dispcnt >> 7) & 1)
        self.bg0_enable = bool((dispcnt >> 8) & 1)
        self.bg1_enable = bool((dispcnt >> 9) & 1)
        self.bg2_enable = bool((dispcnt >> 10) & 1)
        self.bg3_enable = bool((dispcnt >> 11) & 1)
        self.obj_enable = bool((dispcnt >> 12) & 1)
        self.win0_enable = bool((dispcnt >> 13) & 1)
        self.win1_enable = bool((dispcnt >> 14) & 1)
        self.obj_window_enable = bool((dispcnt >> 15) & 1)
        
        # DISPSTAT
        dispstat = self.memory.read_u16(self.REG_DISPSTAT)
        self.lyc = (dispstat >> 8) & 0xFF
        self.vblank_irq_enable = bool((dispstat >> 3) & 1)
        self.hblank_irq_enable = bool((dispstat >> 4) & 1)
        self.vcount_irq_enable = bool((dispstat >> 5) & 1)
        
        # BG Control and scroll registers
        for bg in range(4):
            bg_cnt = self.memory.read_u16(self.REG_BG0CNT + bg * 2)
            self._write_bg_control(bg, bg_cnt)
            self.bg_hofs[bg] = self.memory.read_u16(self.REG_BG0HOFS + bg * 4) & 0x1FF
            self.bg_vofs[bg] = self.memory.read_u16(self.REG_BG0VOFS + bg * 4) & 0x1FF

        # Window geometry registers
        # Window geometry registers (mGBA layout: low byte = end, high byte = start)
        win0h = self.memory.read_u16(self.REG_WIN0H)
        self.win0_right = win0h & 0xFF
        self.win0_left = (win0h >> 8) & 0xFF
        if self.win0_left > 240 and self.win0_left > self.win0_right:
            self.win0_left = 0
        if self.win0_right > 240:
            self.win0_right = 240
            if self.win0_left > 240:
                self.win0_left = 240
        win1h = self.memory.read_u16(self.REG_WIN1H)
        self.win1_right = win1h & 0xFF
        self.win1_left = (win1h >> 8) & 0xFF
        if self.win1_left > 240 and self.win1_left > self.win1_right:
            self.win1_left = 0
        if self.win1_right > 240:
            self.win1_right = 240
            if self.win1_left > 240:
                self.win1_left = 240
        win0v = self.memory.read_u16(self.REG_WIN0V)
        self.win0_bottom = win0v & 0xFF
        self.win0_top = (win0v >> 8) & 0xFF
        win1v = self.memory.read_u16(self.REG_WIN1V)
        self.win1_bottom = win1v & 0xFF
        self.win1_top = (win1v >> 8) & 0xFF
        winin = self.memory.read_u16(self.REG_WININ)
        self.win0_in_enable = winin & 0x3F
        self.win1_in_enable = (winin >> 8) & 0x3F
        winout = self.memory.read_u16(self.REG_WINOUT)
        self.winout_register = winout
        self.win0_out_enable = winout & 0x1F
        self.win1_out_enable = (winout >> 8) & 0x1F
        self.winout_obj_enable = bool(winout & 0x10)

        # Pre-scan OAM for OBJ window sprites (obj_mode == 3) once per frame
        self._obj_window_rects = []
        if self.obj_window_enable:
            OAM_BASE = 0x07000000
            for sprite_idx in range(128):
                sprite_addr = OAM_BASE + (sprite_idx * 8)
                try:
                    attr0 = self.memory.read_u16(sprite_addr)
                    attr1 = self.memory.read_u16(sprite_addr + 2)
                except (IndexError, KeyError, ValueError) as e:
                    if _DEBUG_PPU:
                        raise RuntimeError(f"PPU error at OAM sprite {sprite_idx}: {e}") from e
                    continue
                if ((attr0 >> 10) & 3) != 2:
                    continue
                sy = attr0 & 0xFF
                sx = attr1 & 0x1FF
                h = ((attr0 >> 12) & 7) * 8 + 8
                w = ((attr1 >> 8) & 0x3) * 8 + 8
                if w > 64:
                    w = 64
                if h > 64:
                    h = 64
                self._obj_window_rects.append((sx, sy, w, h))

    def step_scanline(self):
        """Advance one scanline during instruction execution.
        Delegates to step_scanline_pre() then step_scanline_post().
        """
        self.step_scanline_pre()
        self.step_scanline_post()

    def frame_begin(self):
        """Frame-scoped initialization at vcount==0 (non-clearing pieces).
        
        Extracted from step_scanline_pre's vcount==0 block:
        - Snapshot array RESET
        - Register READ (_read_registers)
        - Mode-2 setup (_mode2_frame_setup)
        
        NOTE: _init_framebuffer() (buffer clear) stays inline upstream of capture/render.
        """
        # Snapshot array RESET
        self._bg2_affine_snapshots = [None] * self.screen_height
        self._win0_snapshots = [None] * self.screen_height
        self._win1_snapshots = [None] * self.screen_height
        # Reset window control snapshots
        self._win0_in_snapshots = [None] * self.screen_height
        self._win0_out_snapshots = [None] * self.screen_height
        self._win1_in_snapshots = [None] * self.screen_height
        self._win1_out_snapshots = [None] * self.screen_height
        self._win0_enable_snapshots = [None] * self.screen_height
        self._win1_enable_snapshots = [None] * self.screen_height
        # Reset OBJ mosaic snapshots
        self._obj_mosaic_snapshots = [(1, 1)] * self.screen_height
        # Reset DISPSTAT/VCOUNT snapshots at frame start
        self._dispstat_snapshot = [0] * 228
        self._vcount_snapshot = [0] * 228
        # Reset DISPCNT snapshot at frame start
        self._dispcnt_snapshot = [0] * self.screen_height
        # Note: _oam_snapshot is NOT reset at frame start. It is refreshed by the
        # capture logic in step_scanline_pre at vcount==0.
        
        # Register READ
        self._read_registers()
        
        # Mode-2 setup
        if self.mode == 2 and not self.forced_blank:
            self._mode2_frame_setup()
        
        # Mode-0/1/3/4/5 param marshaling (for render_scanline_separated)
        # These are computed once per frame and stashed on self for per-scanline use
        self._marshal_mode_params()

    def _marshal_mode_params(self):
        """Compute and stash mode-specific params for render_scanline_separated.
        
        This avoids the "ARGS CRASH" where the shim calls per-line functions
        with bare (y) but they expect frame-scoped parameters.
        
        PART-1 FIX: Also latch the mode at marshal time for divergence detection.
        """
        mode = self.mode
        
        # PART-1 FIX: Latch the mode at marshal time (vcount-0 frame start)
        self._m_params_latched_mode = mode
        
        # Common params for all modes
        self._m_params_dispcnt_snapshot = self._dispcnt_snapshot
        self._m_params_fb = self.framebuffer
        self._m_params_lo = self.layer_origin
        self._m_params_sw = self.screen_width
        self._m_params_sh = self.screen_height
        self._m_params_snaps = self._bg2_affine_snapshots
        self._m_params_win_active = self.win0_enable or self.win1_enable or self.obj_window_enable
        
        if mode == 0:
            # Mode 0 params (text BG0-3)
            self._m_params_mode0 = self._compute_mode0_params()
            # Copy to _m0_* attrs that _render_mode0_scanline reads
            p = self._m_params_mode0
            self._m0_dispcnt_snapshot = p['dispcnt_snapshot']
            self._m0_bg_hofs_snapshots = p['bg_hofs_snapshots']
            self._m0_bg_vofs_snapshots = p['bg_vofs_snapshots']
            self._m0_win_active = p['win_active']
            self._m0_bg_enabled_frame = p['bg_enabled_frame']
            self._m0_bg_priority = p['bg_priority']
            self._m0_bg_bpp8 = p['bg_bpp8']
            self._m0_bg_char_block = p['bg_char_block']
            self._m0_bg_screen_block = p['bg_screen_block']
            self._m0_bg_mosaic_on = p['bg_mosaic_on']
            self._m0_tile_cache = p['tile_cache']
            self._m0_palette_colors = p['palette_colors']
            self._m0_obj_enable_final = p['obj_enable_final']
            self._m0_scanline_cache = p['scanline_cache']
        elif mode == 1:
            # Mode 1 params (text BG0/1 + affine BG2)
            self._m_params_mode1 = self._compute_mode1_params()
        elif mode == 3:
            # Mode 3 params (16-bit bitmap + affine BG2)
            self._m_params_mode3 = self._compute_mode3_params()
        elif mode == 4:
            # Mode 4 params (8BPP bitmap + affine BG2)
            self._m_params_mode4 = self._compute_mode4_params()
        elif mode == 5:
            # Mode 5 params (160x128 16-bit bitmap + affine BG2)
            self._m_params_mode5 = self._compute_mode5_params()

    def _compute_mode1_params(self):
        """Compute Mode 1 frame-scoped params (from _render_mode1)."""
        # Cache BG control registers for BG0/1 (text mode)
        bg_cnt = [0, 0, 0, 0]
        bg_priority = [0, 0, 0, 0]
        bg_bpp8 = [False, False, False, False]
        bg_char_block = [0, 0, 0, 0]
        bg_screen_block = [0, 0, 0, 0]
        bg_hofs = [0, 0, 0, 0]
        bg_vofs = [0, 0, 0, 0]
        
        # Pre-check: BG0/1/2 enable bits from frame-latched DISPCNT
        dispcnt_initial = self.memory.read_u16(self.REG_DISPCNT)
        bg_enabled_initial = [
            bool((dispcnt_initial >> 8) & 1),  # BG0
            bool((dispcnt_initial >> 9) & 1),  # BG1
            bool((dispcnt_initial >> 10) & 1),  # BG2
        ]
        
        for bg in range(3):
            if not bg_enabled_initial[bg]:
                continue
            cnt = self.memory.read_u16(0x04000008 + bg * 2)
            bg_cnt[bg] = cnt
            bg_priority[bg] = cnt & 0x03
            bg_bpp8[bg] = bool((cnt >> 7) & 1)
            bg_char_block[bg] = self.bg_char_block[bg]
            bg_screen_block[bg] = self.bg_screen_block[bg]
            bg_hofs[bg] = self.bg_hofs[bg]
            bg_vofs[bg] = self.bg_vofs[bg]

        # Tile decode cache
        tile_cache = {}
        palette_colors = [self._get_palette_color(i) for i in range(256)]

        # Affine params
        snaps = self._bg2_affine_snapshots
        if snaps and snaps[0] is not None:
            _, _, _, _, refx, refy, _ = snaps[0]
        else:
            _, _, _, _, refx, refy, _ = self._read_affine_bg2_params()

        return {
            'bg_cnt': bg_cnt,
            'bg_priority': bg_priority,
            'bg_bpp8': bg_bpp8,
            'bg_char_block': bg_char_block,
            'bg_screen_block': bg_screen_block,
            'bg_hofs': bg_hofs,
            'bg_vofs': bg_vofs,
            'tile_cache': tile_cache,
            'palette_colors': palette_colors,
            'bg_enabled_initial': bg_enabled_initial,
            'sx': refx,
            'sy': refy,
            'prev_refx': refx,
            'prev_refy': refy,
        }

    def _compute_mode0_params(self):
        """Compute Mode 0 frame-scoped params (from _render_mode0).
        
        Computes ALL _m0_* attributes that _render_mode0_scanline reads.
        """
        # Frame-level BG config - stored in instance vars for per-scanline access
        bg_enabled_frame = [self.bg0_enable, self.bg1_enable, self.bg2_enable, self.bg3_enable]
        bg_priority = [0, 0, 0, 0]
        bg_bpp8 = [False, False, False, False]
        bg_char_block = [0, 0, 0, 0]
        bg_screen_block = [0, 0, 0, 0]
        bg_mosaic_on = [False, False, False, False]
        
        # Read BG control registers for enabled BGs
        for bg in range(4):
            if not bg_enabled_frame[bg]:
                continue
            cnt = self.memory.read_u16(0x04000008 + bg * 2)
            bg_priority[bg] = cnt & 0x03
            bg_bpp8[bg] = bool((cnt >> 7) & 1)
            bg_char_block[bg] = self.bg_char_block[bg]
            bg_screen_block[bg] = self.bg_screen_block[bg]
            bg_mosaic_on[bg] = bool(self.bg_mosaic[bg])
        
        # Frame-level tile cache and palette
        tile_cache = {}
        palette_colors = [self._get_palette_color(i) for i in range(256)]
        win_active = self.win0_enable or self.win1_enable or self.obj_window_enable
        
        # Frame-level snapshot references
        bg_hofs_snapshots = self._bg_hofs_snapshots
        bg_vofs_snapshots = self._bg_vofs_snapshots
        dispcnt_snapshot = self._dispcnt_snapshot
        
        return {
            'bg_enabled_frame': bg_enabled_frame,
            'bg_priority': bg_priority,
            'bg_bpp8': bg_bpp8,
            'bg_char_block': bg_char_block,
            'bg_screen_block': bg_screen_block,
            'bg_mosaic_on': bg_mosaic_on,
            'tile_cache': tile_cache,
            'palette_colors': palette_colors,
            'win_active': win_active,
            'bg_hofs_snapshots': bg_hofs_snapshots,
            'bg_vofs_snapshots': bg_vofs_snapshots,
            'dispcnt_snapshot': dispcnt_snapshot,
            'obj_enable_final': False,
            'scanline_cache': {},
        }

    def _compute_mode3_params(self):
        """Compute Mode 3 frame-scoped params (from _render_mode3)."""
        page = self.display_frame_select
        vram_base = 0x06000000 if page == 0 else 0x0600A000
        try:
            vram_arr, vram_off = self.memory._buffer_for_addr(vram_base)
            # Mode 3 is 16BPP: one frame = H*W*2 bytes (the H*W slice read only the
            # top 80 rows — every display row past 79 fetched OOB and painted backdrop).
            vram_bytes = bytes(vram_arr[vram_off:vram_off + self.screen_height * self.screen_width * 2])
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at Mode 3 VRAM read: {e}") from e
            vram_bytes = bytes(self.screen_height * self.screen_width * 2)

        # Backdrop
        backdrop_rgb = self._get_backdrop_rgb()

        # Affine params
        snaps = self._bg2_affine_snapshots
        if snaps and snaps[0] is not None:
            _, _, _, _, refx, refy, _ = snaps[0]
        else:
            _, _, _, _, refx, refy, _ = self._read_affine_bg2_params()

        return {
            'vram_bytes': vram_bytes,
            'backdrop_rgb': backdrop_rgb,
            'sx': refx,
            'sy': refy,
        }

    def _compute_mode4_params(self):
        """Compute Mode 4 frame-scoped params (from _render_mode4)."""
        page = self.display_frame_select
        vram_base = 0x06000000 if page == 0 else 0x0600A000
        try:
            vram_arr, vram_off = self.memory._buffer_for_addr(vram_base)
            vram_bytes = bytes(vram_arr[vram_off:vram_off + self.screen_height * self.screen_width])
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at Mode 4 VRAM read: {e}") from e
            vram_bytes = bytes(self.screen_height * self.screen_width)
        
        try:
            pal_arr, pal_off = self.memory._buffer_for_addr(0x05000000)
            palette_bytes = bytes(pal_arr[pal_off:pal_off + 512])
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at Mode 4 palette read: {e}") from e
            palette_bytes = bytes(512)
        
        palette_rgb = []
        for i in range(256):
            cv = palette_bytes[i * 2] | (palette_bytes[i * 2 + 1] << 8)
            palette_rgb.append((
                _c5to8((cv >> 0) & 0x1F),
                _c5to8((cv >> 5) & 0x1F),
                _c5to8((cv >> 10) & 0x1F),
            ))
        
        # Backdrop is palette index 0 in Mode 4
        backdrop_rgb = palette_rgb[0]
        
        # Convert to numpy arrays
        palette_np = None
        vram_np = None
        backdrop_rgb_arr = None
        if _HAS_NUMPY:
            import numpy as np
            palette_np = np.array(palette_rgb, dtype=np.uint8)
            vram_np = np.frombuffer(vram_bytes, dtype=np.uint8)
            backdrop_rgb_arr = np.array(backdrop_rgb, dtype=np.uint8)

        # Affine params
        snaps = self._bg2_affine_snapshots
        if snaps and snaps[0] is not None:
            _, _, _, _, refx, refy, _ = snaps[0]
        else:
            _, _, _, _, refx, refy, _ = self._read_affine_bg2_params()

        return {
            'vram_bytes': vram_bytes,
            'palette_bytes': palette_bytes,
            'palette_rgb': palette_rgb,
            'palette_np': palette_np,
            'vram_np': vram_np,
            'backdrop_rgb': backdrop_rgb,
            'backdrop_rgb_arr': backdrop_rgb_arr,
            'sx': refx,
            'sy': refy,
        }

    def _compute_mode5_params(self):
        """Compute Mode 5 frame-scoped params (from _render_mode5)."""
        page = self.display_frame_select
        vram_base = 0x06000000 if page == 0 else 0x0600A000
        try:
            vram_arr, vram_off = self.memory._buffer_for_addr(vram_base)
            vram_bytes = bytes(vram_arr[vram_off:vram_off + 128 * 160 * 2])
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at Mode 5 VRAM read: {e}") from e
            vram_bytes = bytes(128 * 160 * 2)

        # Backdrop
        try:
            bdv = self.memory.read_u16(0x05000000)
            backdrop_rgb = (
                _c5to8((bdv >> 0) & 0x1F),
                _c5to8((bdv >> 5) & 0x1F),
                _c5to8((bdv >> 10) & 0x1F),
            )
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at backdrop read: {e}") from e
            backdrop_rgb = (0, 0, 0)

        # Affine params
        snaps = self._bg2_affine_snapshots
        if snaps and snaps[0] is not None:
            _, _, _, _, refx, refy, _ = snaps[0]
        else:
            _, _, _, _, refx, refy, _ = self._read_affine_bg2_params()

        return {
            'vram_bytes': vram_bytes,
            'backdrop_rgb': backdrop_rgb,
            'bw': 160,
            'bh': 128,
            'sx': refx,
            'sy': refy,
        }

    def _get_backdrop_rgb(self):
        """Get backdrop color from palette[0] or VRAM."""
        try:
            bdv = self.memory.read_u16(0x05000000)
            return (
                _c5to8((bdv >> 0) & 0x1F),
                _c5to8((bdv >> 5) & 0x1F),
                _c5to8((bdv >> 10) & 0x1F),
            )
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at backdrop read: {e}") from e
            return (0, 0, 0)

    def step_scanline_pre(self):
        """Capture/render half: snapshots, state latching, Mode 2 render.
        Called by step_scanline() before step_scanline_post().
        """
        # F714 FIX: Latch the pre-increment vcount (this line's vcount, N)
        # for phase-aware VCOUNT reads during HBLANK.
        self._prev_vcount = self.vcount
        
        if self.vcount == 0:
            # Frame-scoped initialization (non-clearing pieces)
            self.frame_begin()
            
            # F693 FIX: OAM snapshot for frame-end sprite compositing. Captured at
            # frame start (after the previous frame's vblank OAM writes) — the state
            # mGBA composites for this frame's visible period.
            self._oam_snapshot = bytes(self.memory.oam)  # Native little-endian byte copy
            
            # Buffer clear stays inline upstream of capture/render
            self._init_framebuffer()

        if 0 <= self.vcount < self.screen_height:
            # Capture DISPCNT for this scanline (mGBA samples io[DISPCNT] per-scanline)
            # Read directly from MMIO to capture mid-frame writes
            self._dispcnt_snapshot[self.vcount] = self.memory.read_u16(self.REG_DISPCNT)
            
            # Always capture window control bits for this scanline
            self._win0_in_snapshots[self.vcount] = self.win0_in_enable
            self._win0_out_snapshots[self.vcount] = self.win0_out_enable
            self._win0_enable_snapshots[self.vcount] = self.win0_enable
            self._win1_in_snapshots[self.vcount] = self.win1_in_enable
            self._win1_out_snapshots[self.vcount] = self.win1_out_enable
            self._win1_enable_snapshots[self.vcount] = self.win1_enable
            
            # Only capture window position (left/right) when the window is on for this
            # scanline. Edge-triggered bounds only, matching mGBA's StepWindow
            # (video-software.c:881-892): on at y==start, off at y==end, no
            # Y1>=Y2 full-screen special case — a vblank state like (161,5) is a
            # no-op on hardware, not a full-screen ON.
            win0_y1, win0_y2 = self.win0_top, self.win0_bottom
            # Edge-triggered: on at the start row, off at the end row. Matching
            # mGBA means a mid-frame start-row write leaves the window on.
            if self.vcount == win0_y1:
                self._win0_on = True
            if self.vcount == win0_y2:
                self._win0_on = False
            if self._win0_on:
                self._win0_snapshots[self.vcount] = (self.win0_left, self.win0_right)

            win1_y1, win1_y2 = self.win1_top, self.win1_bottom
            if self.vcount == win1_y1:
                self._win1_on = True
            if self.vcount == win1_y2:
                self._win1_on = False
            if self._win1_on:
                self._win1_snapshots[self.vcount] = (self.win1_left, self.win1_right)

        # Capture per-scanline DISPSTAT/VCOUNT latches BEFORE vcount increment.
        # Games polling these registers mid-scanline need the values valid at
        # the START of this scanline. This mirrors the affine/window snapshot
        # pattern: latch before any HBlank/VBlank state changes.
        # CRITICAL: Also populate snapshot for the NEXT scanline at the END of
        # this function, so that ROMs spinning in tight loops see the correct
        # value when they read DISPSTAT during instruction execution.
        if 0 <= self.vcount < 228:
            # Build current DISPSTAT value
            # Update VBlank bit based on CURRENT vcount (before increment)
            # VBlank = scanlines 160-227 (after visible display completes)
            vblank_current = self.vcount >= self.screen_height
            dispstat = 0
            if vblank_current:
                dispstat |= 0x0001
            # HBlank bit: reflect hblank phase based on cycle_offset
            cycle_offset = getattr(self, '_cycle_offset_this_scanline', 0)
            if 1008 <= cycle_offset < 1232:
                dispstat |= 0x0002
            # Update LYC match bit (VCount compare) - read from memory.io[5]
            lyc_value = self.memory.io[5] & 0xFF
            if self.vcount == lyc_value:
                dispstat |= 0x0004
            # Latch for this scanline
            self._dispstat_snapshot[self.vcount] = dispstat
            self._vcount_snapshot[self.vcount] = self.vcount

        # Snapshot BG2 affine params for the CURRENT scanline BEFORE HBlank-DMA
        # modifies them. On hardware the PPU latches the affine matrix at the
        # start of the scanline; HBlank DMA fires later and prepares the
        # value for the NEXT scanline.
        if 0 <= self.vcount < self.screen_height:
            try:
                self._bg2_affine_snapshots[self.vcount] = self._read_affine_bg2_params()
            except (IndexError, KeyError, ValueError) as e:
                if _DEBUG_PPU:
                    raise RuntimeError(f"PPU error at scanline {self.vcount} affine snapshot: {e}") from e
                self._bg2_affine_snapshots[self.vcount] = None

            # The backdrop is palette entry 0, and games rewrite it per scanline to
            # produce a gradient. Snapshot it per scanline: the mode 0 renderer runs
            # once for the whole frame and must read these, not a frame-start value.
            try:
                self._backdrop_snapshots[self.vcount] = self.memory.read_u16(0x05000000)
            except (IndexError, KeyError, ValueError) as e:
                if _DEBUG_PPU:
                    raise RuntimeError(f"PPU error at scanline {self.vcount} backdrop snapshot: {e}") from e
                self._backdrop_snapshots[self.vcount] = None

            # Snapshot OBJ mosaic params for the CURRENT scanline BEFORE HBlank-DMA
            # or VCount IRQ modifies them. The MOSAIC register (0x0400004C) can be
            # changed mid-frame, so each scanline needs its own (h_size, v_size).
            # write_register keeps self.obj_mosaic_h/v as 1-based sizes (value+1);
            # the previous io[0x4C >> 1] read indexed MMIO byte 0x26 (undefined
            # space), so the snapshot was always (1, 1) — OBJ mosaic never fired
            # through this path.
            self._obj_mosaic_snapshots[self.vcount] = (self.obj_mosaic_h, self.obj_mosaic_v)

            # Snapshot BG scroll offsets (SC0X/SC0Y) for the CURRENT scanline.
            # ROMs write these registers per text-row via VCount IRQ; the mode 0
            # renderer must read the latched per-row values, not the frame-start
            # constants. Mirror the backdrop/affine snapshot pattern.
            try:
                self._bg_hofs_snapshots[self.vcount] = tuple(self.bg_hofs)
                self._bg_vofs_snapshots[self.vcount] = tuple(self.bg_vofs)
            except (IndexError, KeyError, ValueError) as e:
                if _DEBUG_PPU:
                    raise RuntimeError(f"PPU error at scanline {self.vcount} scroll snapshot: {e}") from e
                self._bg_hofs_snapshots[self.vcount] = None
                self._bg_vofs_snapshots[self.vcount] = None

        # Mode 2 renders BEFORE the HBlank DMA fires: mGBA's _startHblank draws
        # the scanline first (video.c:213-214, drawScanline) and THEN runs the
        # HBlank DMA (video.c:218, GBADMARunHblank). The previous render-after
        # ordering was fitted to the retired 614-drift metering and inverted
        # the reference's per-row sampling by one HBlank.
        if self.mode == 2 and not self.forced_blank and self.vcount < self.screen_height:
            self._mode2_render_scanline(self.vcount)

        # Fire HBlank DMA AFTER the render and snapshot so DMA-written values
        # land in the next scanline's line, not the current one.

    def step_scanline_post(self):
        """Fire/increment half: DMA fire, vcount increment, IRQs.
        Called by step_scanline() after step_scanline_pre().
        """
        dma = self.memory._dma
        if dma is not None and self.vcount < self.screen_height:
            # F424 needs the display mode to scope progressive DMA to Mode 2. Pass
            # it as an attribute rather than a parameter: test doubles stub
            # hblank_fire(vcount), and widening the signature breaks them.
            dma.ppu_mode = self.mode
            dma.hblank_fire(self.vcount)
            # Channel-3 special DMA (video capture) fires every HBlank with
            # VCOUNT in [2, 162) — mGBA video.c:220-222 routes these HBlanks to
            # GBADMARunDisplayStart (dma.c:187-196, channel 3 only), one unit
            # per event.
            if 2 <= self.vcount < 162:
                dma.custom_fire()

        # Save old vcount for DISPSTAT write (before increment)
        old_vcount = self.vcount
        
        # STEP 2: Increment vcount AFTER all snapshots are captured
        self.vcount = (self.vcount + 1) % 228
        self.vblank = self.vcount >= self.screen_height

    
        io = self.memory.io
        io[6] = self.vcount & 0xFF
        io[7] = 0
    
        # Update DISPSTAT in io[] array
        old_dispstat = io[4] | (io[5] << 8)
        dispstat = 0
        if self.vblank:
            dispstat |= 0x0001
        # HBlank bit: reflect hblank phase based on cycle_offset
        cycle_offset = getattr(self, '_cycle_offset_this_scanline', 0)
        if 1008 <= cycle_offset < 1232:
            dispstat |= 0x0002
        lyc_value = self.memory.io[5] & 0xFF
        if old_vcount == lyc_value:
            dispstat |= 0x0004
        # Preserve IRQ enable bits (VBlank IRQ=3, HBlank IRQ=4, VCount IRQ=5)
        dispstat |= old_dispstat & 0x00F8
        # Preserve LYC value (bits 8-15)
        dispstat |= old_dispstat & 0xFF00
        io[4] = dispstat & 0xFF
        io[5] = (dispstat >> 8) & 0xFF
    
        # STEP 3: Fire IRQs AFTER vcount increment (IRQ handlers may change window settings)
        if dma is not None:
            if self.vblank:
                dma.vblank_fire()
    
        # HBlank IRQ is fired separately via fire_hblank_irq() AFTER
        # timer.step() in the main loop, so timer-driven code (e.g.
        # line_timing) sees the correct elapsed count when it wakes from HALT.
        irq = self.memory._interrupts
        if irq is not None:
            if self.vcount == self.screen_height:
                irq.if_reg |= 1 << irq.IRQ_VBLANK
                self.memory.io[0x202] = irq.if_reg & 0xFF
                self.memory.io[0x203] = (irq.if_reg >> 8) & 0xFF
                if dispstat & 0x0008:
                    irq.vblank_irq()
            if (dispstat & 0x0004) and (dispstat & 0x0020):
                irq.vcounter_irq()
    
        # PRE-populate snapshot for the NEXT scanline (after vcount increment).
        next_vcount = self.vcount
        if 0 <= next_vcount < 228:
            next_vblank = next_vcount >= self.screen_height
            next_dispstat = 0
            if next_vblank:
                next_dispstat |= 0x0001
            # HBlank bit: reflect hblank phase based on cycle_offset
            cycle_offset = getattr(self, '_cycle_offset_this_scanline', 0)
            if 1008 <= cycle_offset < 1232:
                next_dispstat |= 0x0002
            # LYC match bit
            if next_vcount == self.lyc:
                next_dispstat |= 0x0004
            self._dispstat_snapshot[next_vcount] = next_dispstat
            self._vcount_snapshot[next_vcount] = next_vcount


    def recapture_window_snapshot(self):
        """Re-capture window register snapshot for the current vcount after IRQ handlers run.

        Called by the main loop AFTER _deliver_irq() so that window changes made by
        VCount IRQ handlers are captured for the CURRENT scanline. This fixes the
        timing bug where window position changes would take effect one scanline late.

        Reads the live PPU register attributes — the same source as the primary
        capture in step_scanline — because write_register keeps them current on
        every write (io[] does not hold window-position bytes: 16-bit writes also
        route through _handle_window_write only for 0x48-0x4F). The previous
        version parsed io[0x52..0x5C] — BLDALPHA/BLDY and undefined space — as
        window geometry, and io[4]/io[5] (DISPSTAT) as DISPCNT.
        """
        if 0 <= self.vcount < self.screen_height:
            win0_left = self.win0_left
            win0_right = self.win0_right
            win1_left = self.win1_left
            win1_right = self.win1_right
            win0_top = self.win0_top
            win0_bottom = self.win0_bottom
            win1_top = self.win1_top
            win1_bottom = self.win1_bottom

            # Re-capture window position snapshot (attributes are already clamped
            # by write_register, so no re-clamping is needed here).
            win0_y1, win0_y2 = win0_top, win0_bottom
            if win0_y1 >= win0_y2:
                if 0 <= self.vcount < self.screen_height:
                    self._win0_snapshots[self.vcount] = (win0_left, win0_right)
            else:
                if win0_y1 <= self.vcount < win0_y2:
                    self._win0_snapshots[self.vcount] = (win0_left, win0_right)

            win1_y1, win1_y2 = win1_top, win1_bottom
            if win1_y1 >= win1_y2:
                if 0 <= self.vcount < self.screen_height:
                    self._win1_snapshots[self.vcount] = (win1_left, win1_right)
            else:
                if win1_y1 <= self.vcount < win1_y2:
                    self._win1_snapshots[self.vcount] = (win1_left, win1_right)

            # Re-capture window control/enable bits from the live attributes,
            # mirroring the primary capture in step_scanline.
            self._win0_in_snapshots[self.vcount] = self.win0_in_enable & 0x3F
            self._win1_in_snapshots[self.vcount] = self.win1_in_enable & 0x3F
            self._win0_out_snapshots[self.vcount] = self.win0_out_enable & 0x1F
            self._win1_out_snapshots[self.vcount] = self.win1_out_enable & 0x1F
            self._win0_enable_snapshots[self.vcount] = bool(self.win0_enable)
            self._win1_enable_snapshots[self.vcount] = bool(self.win1_enable)

            # Re-capture the OBJ mosaic snapshot from the live attribute sizes.
            self._obj_mosaic_snapshots[self.vcount] = (self.obj_mosaic_h, self.obj_mosaic_v)
    def fire_hblank_irq(self):
        """Fire the HBlank IRQ for the scanline just completed by step_scanline.

        Called from the main loop AFTER timer.step() so that timer-driven
        HBlank handlers (line_timing) read a timer value that reflects the
        elapsed instruction budget, not zero.
        """
        irq = self.memory._interrupts
        if irq is None:
            return
        io = self.memory.io
        dispstat = io[4] | (io[5] << 8)
        if dispstat & 0x0010:
            irq.hblank_irq()


    def render_scanline_separated(self, y: int):
        """Per-scanline render API (E3 infrastructure).
        
        Mode-direct routing to per-line functions (STAGE-2 WIRED).
        
        Args:
            y: Scanline index (0-159)
        """
        # Frame init is already done in frame_begin() at vcount==0
        # (the pre's vcount-0 block owns the frame init; this shim only dispatches)
        # See Lesson 7: removed y==0 frame_begin() + _init_framebuffer() duplicate call
        
        # PART-1 FIX: Check for mode divergence — the marshal latched mode at vcount-0,
        # but the live self.mode may have changed mid-frame. If diverged, re-marshall.
        if y < self.screen_height:
            # PER-SCANLINE BACKDROP (F695): fill this line's backdrop from the
            # frame_begin-captured palette-0 snapshot — the batch path fills
            # per-scanline (its _render_mode0 :2570-2578); without this the
            # per-line path flattens mid-frame palette-0 rewrites (dynamic-isometric's
            # sky gradient) to the frame-start color. Mode 2 EXEMPT: its rows are
            # owned by the step_scanline fitted-split path (the F621 contract's
            # skip-route) — filling here would clobber its just-rendered lines.
            if self.mode != 2:
                _snap = self._backdrop_snapshots[y] if y < len(self._backdrop_snapshots) else None
                if _snap is not None:
                    _color = (_c5to8(_snap & 0x1F), _c5to8((_snap >> 5) & 0x1F), _c5to8((_snap >> 10) & 0x1F))
                    _row = self.framebuffer[y]
                    for _x in range(self.screen_width):
                        _row[_x] = _color
            if hasattr(self, '_m_params_latched_mode') and self.mode != self._m_params_latched_mode:
                # Mode changed mid-frame — re-marshall for the live mode
                self._marshal_mode_params()
            
            # Mode-direct routing (per-line functions with marshaled params)
            if self.mode == 0:
                self._render_mode0_scanline(y)
            elif self.mode == 1:
                # Pass marshaled mode1 params (Lesson 8: args marshaling)
                p = self._m_params_mode1
                p['sx'], p['sy'], p['prev_refx'], p['prev_refy'] = self._render_mode1_scanline(
                    y, self._m_params_dispcnt_snapshot,
                    p['bg_cnt'], p['bg_priority'], p['bg_bpp8'],
                    p['bg_char_block'], p['bg_screen_block'], p['bg_hofs'], p['bg_vofs'],
                    p['tile_cache'], p['palette_colors'], self._m_params_win_active, self._m_params_snaps,
                    self.framebuffer, self.layer_origin, self._m_params_sw, self._m_params_sh,
                    0, len(self._m_params_snaps),
                    p['sx'], p['sy'], p['prev_refx'], p['prev_refy'],
                    p['bg_enabled_initial']
                )
            elif self.mode == 2:
                # FIX-A: mode 2's per-line rendering is owned by the step_scanline fitted-split path
                # (step_scanline_pre's mode==2 block calls _mode2_render_scanline at HBlank time).
                # This is a NO-OP to prevent double-render (the 48.75% artifact was the double-call).
                pass
            elif self.mode == 3:
                # Pass marshaled mode3 params (Lesson 8: args marshaling)
                p = self._m_params_mode3
                p['sx'], p['sy'] = self._render_mode3_scanline(
                    y, self._m_params_dispcnt_snapshot, p['vram_bytes'], p['backdrop_rgb'],
                    self._m_params_snaps, self.framebuffer, self.layer_origin, self._m_params_sw, self._m_params_sh,
                    len(p['vram_bytes']), len(self._m_params_snaps), self._m_params_win_active,
                    p['sx'], p['sy']
                )
            elif self.mode == 4:
                # Pass marshaled mode4 params (Lesson 8: args marshaling)
                p = self._m_params_mode4
                p['sx'], p['sy'] = self._render_mode4_scanline(
                    y, self._m_params_dispcnt_snapshot, p['vram_bytes'], p['palette_bytes'], p['palette_rgb'],
                    p['palette_np'], p['vram_np'], p['backdrop_rgb'], p['backdrop_rgb_arr'],
                    self._m_params_snaps, self.framebuffer, self.layer_origin, self._m_params_sw, self._m_params_sh,
                    len(p['vram_bytes']), len(self._m_params_snaps),
                    p['sx'], p['sy']
                )
            elif self.mode == 5:
                # Pass marshaled mode5 params (Lesson 8: args marshaling)
                p = self._m_params_mode5
                p['sx'], p['sy'] = self._render_mode5_scanline(
                    y, self._m_params_snaps, self.framebuffer, self.layer_origin, self._m_params_sw, self._m_params_sh,
                    p['bw'], p['bh'], len(p['vram_bytes']), len(self._m_params_snaps), self._m_params_win_active,
                    p['backdrop_rgb'], p['sx'], p['sy'], p['vram_bytes']
                )
            
            # PART-3 FIX: Frame-end sprite/blend post-pass for the per-line path.
            # The retired batch's frame-level elements (mode-2 sprites + blending) were
            # only in render_frame(); now wire them into the per-line path at frame end.
            if y == self.screen_height - 1:
                # Sprites for any mode whose DISPCNT OBJ bit is set (gba-frame-test's
                # mode-0 OBJ band and sprite-hmosaic's mode-3 sprites were both blank
                # under the mode-2-only gate — the OBJ bit is the hardware's own gate).
                if self.obj_enable:
                    self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)
                # Blending for all modes - same as render_frame's apply blending
                if self._blending_enabled():
                    self._apply_blending_to_framebuffer()

    def _render_frame_separated(self):
        """Frame-level render that uses per-line API (E3 STAGE 2 - modes 0,2 extracted).
        
        Mode 0: calls _render_mode0 which does frame-level init + scanline loop.
        Mode 2: calls _mode2_frame_setup() once, then _mode2_render_scanline(y) per row.
        Other modes: still use original render methods.
        """
        mode = self.mode
        if mode == 0:
            # Mode 0: frame-level init + scanline loop in _render_mode0
            self._render_mode0()
        elif mode == 1:
            self._render_mode1()
        elif mode == 2:
            # Mode 2: frame-level setup once, then per-scanline rendering
            self._mode2_frame_setup()
            for y in range(self.screen_height):
                self._mode2_render_scanline(y)
        elif mode == 3:
            self._render_mode3()
        elif mode == 4:
            self._render_mode4()
        elif mode == 5:
            self._render_mode5()

    def _render_mode0_scanline(self, y: int):
        """Render one scanline of Mode 0 (E3 per-line unit - STAGE 2 extracted).
        
        This is the true per-scanline body: BG rendering, window enable, sprite
        compositing for scanline y. Frame-level init (backdrop fill, BG config,
        palette cache) lives in _render_mode0 before calling _render_frame_separated().
        """
        # Per-scanline DISPCNT: derive bg_enabled, obj_enable from snapshot
        dispcnt_snapshot = self._m0_dispcnt_snapshot
        dispcnt_y = dispcnt_snapshot[y] if dispcnt_snapshot[y] != 0 else dispcnt_snapshot[0] if y > 0 else self.memory.read_u16(self.REG_DISPCNT)
        bg_enabled_y = [
            bool((dispcnt_y >> 8) & 1),  # BG0
            bool((dispcnt_y >> 9) & 1),  # BG1
            bool((dispcnt_y >> 10) & 1),  # BG2
            bool((dispcnt_y >> 11) & 1),  # BG3
        ]
        obj_enable_y = bool((dispcnt_y >> 12) & 1)
        
        # Per-scanline scroll offsets (latched via VCount IRQ).
        bg_hofs_snapshots = self._m0_bg_hofs_snapshots
        bg_vofs_snapshots = self._m0_bg_vofs_snapshots
        bg_hofs_row = bg_hofs_snapshots[y] if bg_hofs_snapshots[y] is not None else self.bg_hofs
        bg_vofs_row = bg_vofs_snapshots[y] if bg_vofs_snapshots[y] is not None else self.bg_vofs
        
        win_active = self._m0_win_active
        
        screen_width = self.screen_width
        framebuffer = self.framebuffer
        second_target_framebuffer = self.second_target_framebuffer
        second_target_layer = self.second_target_layer
        layer_origin = self.layer_origin
        
        # Reset per-scanline cache
        self._m0_scanline_cache = {}
        
        for x in range(screen_width):
            if win_active:
                layer_enable = self._get_window_layer_enable(x, y)
            else:
                layer_enable = 0x0F

            best_priority = 99
            best_color = None
            best_bg = -1

            for bg in range(4):
                # Per-scanline BG enable check
                if not bg_enabled_y[bg]:
                    continue
                if not (layer_enable & (1 << bg)):
                    continue

                if self._m0_bg_mosaic_on[bg]:
                    mx, my = self._apply_mosaic(x, y, is_obj=False, bg=bg)
                else:
                    mx, my = x, y
                tile_x = (mx + bg_hofs_row[bg]) & 0xFF
                tile_y = (my + bg_vofs_row[bg]) & 0xFF

                tilemap_x = tile_x >> 3
                tilemap_y = tile_y >> 3
                tilemap_index = (tilemap_y << 5) + tilemap_x

                # Per-BG tilemap cache key - must be per-scanline because y changes
                cache_key = f"{bg}_{tilemap_index}"
                if cache_key not in self._m0_scanline_cache:
                    tilemap_addr = 0x06000000 + (self._m0_bg_screen_block[bg] << 11) + (tilemap_index << 1)
                    tilemap_entry = self.memory.read_u16(tilemap_addr)
                    self._m0_scanline_cache[cache_key] = (
                        tilemap_entry & 0x03FF,  # tile index
                        (tilemap_entry >> 12) & 0xF,  # palette bank
                        (tilemap_entry >> 10) & 1,  # h_flip
                        (tilemap_entry >> 11) & 1,  # v_flip
                    )
                
                cached_tile_index, palette_bank, h_flip, v_flip = self._m0_scanline_cache[cache_key]
                
                # Tile cache (frame-level, reused across scanlines)
                tile_cache_key = (cached_tile_index, self._m0_bg_char_block[bg], self._m0_bg_bpp8[bg])
                palette_indices = self._m0_tile_cache.get(tile_cache_key)
                if palette_indices is None:
                    if self._m0_bg_bpp8[bg]:
                        palette_indices = self._decode_tile_8bpp(cached_tile_index, self._m0_bg_char_block[bg])
                    else:
                        palette_indices = self._decode_tile_4bpp(cached_tile_index, self._m0_bg_char_block[bg])
                    self._m0_tile_cache[tile_cache_key] = palette_indices

                pixel_x = tile_x & 7
                pixel_y = tile_y & 7
                if h_flip:
                    pixel_x = 7 - pixel_x
                if v_flip:
                    pixel_y = 7 - pixel_y
                pixel_index = (pixel_y << 3) + pixel_x
                if pixel_index >= 64:
                    continue
                color_idx = palette_indices[pixel_index]
                if color_idx == 0:
                    continue

                if self._m0_bg_priority[bg] < best_priority:
                    if best_color is not None:
                        second_target_framebuffer[y][x] = best_color
                        second_target_layer[y][x] = best_bg
                    best_priority = self._m0_bg_priority[bg]
                    if self._m0_bg_bpp8[bg]:
                        best_color = self._m0_palette_colors[color_idx]
                    else:
                        best_color = self._m0_palette_colors[palette_bank * 16 + color_idx]
                    best_bg = bg

            if best_color is not None:
                framebuffer[y][x] = best_color
                layer_origin[y][x] = best_bg

        # Store obj_enable for end-of-frame sprite render (last scanline)
        if y == self.screen_height - 1:
            self._m0_obj_enable_final = obj_enable_y

    def render_frame(self):
        """Render one frame of graphics. Called once per frame after all scanlines."""
        # Mode 2 renders per-scanline in step_scanline(); skip frame-level rendering.
        # _read_registers() and _init_framebuffer() were already called at vcount==0.
        if self.mode == 2 and not self.forced_blank:
            # Mode 2 already rendered per-scanline; just render sprites + blending
            if self.obj_enable:
                self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)
        else:
            self._read_registers()
            if self.forced_blank:
                self.framebuffer = [[(255, 255, 255) for _ in range(self.screen_width)] for _ in range(self.screen_height)]
                self.layer_origin = [[5]*self.screen_width for _ in range(self.screen_height)]
                return
            self._init_framebuffer()
            _fc = getattr(self, '_frame_count', 0) + 1
            self._frame_count = _fc
            
            # E3 STAGE 1: Render through per-line API (fused mode - still end-of-frame batch)
            self._render_frame_separated()

        # Apply blending if enabled
        if self._blending_enabled():
            self._apply_blending_to_framebuffer()

    def _render_mode0(self):
        """Render Mode 0: Text backgrounds (BG0-3) with priority-based compositing.
        
        E3 STAGE 2: Frame-level init only; per-scanline body delegated to
        _render_mode0_scanline(y) via _render_frame_separated().
        """
        # PART-2 FIX: Early-return completeness — set EVERY _m0_* attribute before ANY return path.
        # The per-line path reads these attrs even when BG/OBJ are disabled; missing attrs = crash.
        # Initialize all frame attrs upfront (defaults for disabled state).
        self._m0_bg_enabled_frame = [False, False, False, False]
        self._m0_bg_priority = [0, 0, 0, 0]
        self._m0_bg_bpp8 = [False, False, False, False]
        self._m0_bg_char_block = [0, 0, 0, 0]
        self._m0_bg_screen_block = [0, 0, 0, 0]
        self._m0_bg_mosaic_on = [False, False, False, False]
        self._m0_tile_cache = {}
        self._m0_palette_colors = [self._get_palette_color(i) for i in range(256)]
        self._m0_win_active = self.win0_enable or self.win1_enable or self.obj_window_enable
        self._m0_bg_hofs_snapshots = self._bg_hofs_snapshots
        self._m0_bg_vofs_snapshots = self._bg_vofs_snapshots
        self._m0_dispcnt_snapshot = self._dispcnt_snapshot
        self._m0_obj_enable_final = False
        
        any_bg = self.bg0_enable or self.bg1_enable or self.bg2_enable or self.bg3_enable
        if not any_bg and not self.obj_enable:
            # PART-2 FIX: Do NOT skip the frame — per-line draws still run (their dispcnt_y reads govern).
            # The per-line units handle the off-state correctly; we just return early from frame-level work.
            return

        # Fill each row's backdrop from its own per-scanline snapshot. Games rewrite
        # palette entry 0 mid-frame to build a gradient; the single frame-start fill
        # from _init_framebuffer would flatten every row to one colour.
        if self._backdrop_snapshots and any(s is not None for s in self._backdrop_snapshots):
            for y in range(self.screen_height):
                snap = self._backdrop_snapshots[y]
                if snap is None:
                    continue
                color = (_c5to8(snap & 0x1F), _c5to8((snap >> 5) & 0x1F), _c5to8((snap >> 10) & 0x1F))
                row = self.framebuffer[y]
                for x in range(self.screen_width):
                    row[x] = color

        # Frame-level BG config - stored in instance vars for per-scanline access
        self._m0_bg_enabled_frame = [self.bg0_enable, self.bg1_enable, self.bg2_enable, self.bg3_enable]
        self._m0_bg_priority = [0, 0, 0, 0]
        self._m0_bg_bpp8 = [False, False, False, False]
        self._m0_bg_char_block = [0, 0, 0, 0]
        self._m0_bg_screen_block = [0, 0, 0, 0]
        self._m0_bg_mosaic_on = [False, False, False, False]
        for bg in range(4):
            if not self._m0_bg_enabled_frame[bg]:
                continue
            cnt = self.memory.read_u16(0x04000008 + bg * 2)
            self._m0_bg_priority[bg] = cnt & 0x03
            self._m0_bg_bpp8[bg] = bool((cnt >> 7) & 1)
            self._m0_bg_char_block[bg] = self.bg_char_block[bg]
            self._m0_bg_screen_block[bg] = self.bg_screen_block[bg]
            self._m0_bg_mosaic_on[bg] = bool(self.bg_mosaic[bg])

        # Frame-level tile cache and palette
        self._m0_tile_cache = {}
        self._m0_palette_colors = [self._get_palette_color(i) for i in range(256)]
        self._m0_win_active = self.win0_enable or self.win1_enable or self.obj_window_enable

        # Frame-level snapshot references
        self._m0_bg_hofs_snapshots = self._bg_hofs_snapshots
        self._m0_bg_vofs_snapshots = self._bg_vofs_snapshots
        self._m0_dispcnt_snapshot = self._dispcnt_snapshot

        # Loop through scanlines - the per-scanline body is in _render_mode0_scanline
        for y in range(self.screen_height):
            self._render_mode0_scanline(y)

        # End-of-frame: render sprites (obj_enable from last scanline)
        if getattr(self, '_m0_obj_enable_final', False):
            self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)


    def _render_mode1(self):
        """Render Mode 1: Text BG0/1 + Affine BG2
        
        BG0 and BG1: text-mode (4BPP tiled, same as Mode 0)
        BG2: affine background (256x256 or 512x512 pixels, 8-bit or 4-bit tiles)
        BG3: NOT available in Mode 1
        """
        any_bg = self.bg0_enable or self.bg1_enable or self.bg2_enable
        if not any_bg and not self.obj_enable:
            return

        # Per-scanline DISPCNT snapshot for mid-frame DISPCNT changes.
        dispcnt_snapshot = self._dispcnt_snapshot

        # Cache BG control registers for BG0/1 (text mode)
        bg_cnt = [0, 0, 0, 0]
        bg_priority = [0, 0, 0, 0]
        bg_bpp8 = [False, False, False, False]
        bg_char_block = [0, 0, 0, 0]
        bg_screen_block = [0, 0, 0, 0]
        bg_hofs = [0, 0, 0, 0]
        bg_vofs = [0, 0, 0, 0]
        
        # Pre-check: BG0/1/2 enable bits from frame-latched DISPCNT (for initial check only)
        # The actual per-scanline enable is derived from dispcnt_snapshot in the render loop
        # Read DISPCNT directly from MMIO
        dispcnt_initial = self.memory.read_u16(self.REG_DISPCNT)
        bg_enabled_initial = [
            bool((dispcnt_initial >> 8) & 1),  # BG0
            bool((dispcnt_initial >> 9) & 1),  # BG1
            bool((dispcnt_initial >> 10) & 1),  # BG2
        ]
        
        for bg in range(3):
            if not bg_enabled_initial[bg]:
                continue
            cnt = self.memory.read_u16(0x04000008 + bg * 2)
            bg_cnt[bg] = cnt
            bg_priority[bg] = cnt & 0x03
            bg_bpp8[bg] = bool((cnt >> 7) & 1)
            bg_char_block[bg] = self.bg_char_block[bg]
            bg_screen_block[bg] = self.bg_screen_block[bg]
            bg_hofs[bg] = self.bg_hofs[bg]
            bg_vofs[bg] = self.bg_vofs[bg]

        # Tile decode cache
        tile_cache = {}

        palette_colors = [self._get_palette_color(i) for i in range(256)]
        win_active = self.win0_enable or self.win1_enable or self.obj_window_enable

        # Per-scanline affine snapshots for BG2
        snaps = self._bg2_affine_snapshots
        if snaps and snaps[0] is not None:
            _, _, _, _, refx, refy, overflow0 = snaps[0]
        else:
            dx_f, dmx_f, dy_f, dmy_f, refx, refy, overflow0 = self._read_affine_bg2_params()

        sx = refx
        sy = refy
        prev_refx = refx
        prev_refy = refy

        fb = self.framebuffer
        lo = self.layer_origin
        sw = self.screen_width
        sh = self.screen_height
        vlen = 0  # Not used for mode 1 (text BGs), kept for signature consistency
        n_snaps = len(snaps)

        # Per-scanline render loop
        for y in range(sh):
            sx, sy, prev_refx, prev_refy = self._render_mode1_scanline(
                y, dispcnt_snapshot, bg_cnt, bg_priority, bg_bpp8,
                bg_char_block, bg_screen_block, bg_hofs, bg_vofs,
                tile_cache, palette_colors, win_active, snaps,
                fb, lo, sw, sh, vlen, n_snaps, sx, sy, prev_refx, prev_refy,
                bg_enabled_initial
            )

        if self.obj_enable:
            self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)
    def _render_mode1_scanline(self, y: int, dispcnt_snapshot, bg_cnt, bg_priority, bg_bpp8,
                                   bg_char_block, bg_screen_block, bg_hofs, bg_vofs,
                                   tile_cache, palette_colors, win_active, snaps,
                                   fb, lo, sw, sh, vlen, n_snaps, sx, sy, prev_refx, prev_refy,
                                   bg_enabled_initial):
        """Render one scanline of Mode 1 (E3 per-line unit - STAGE 6 extracted).

        This is the true per-scanline body: text BG0/1 render + affine BG2 render + composite.
        Frame-level init (bg_cnt, tile_cache, palette_colors, refx/refy) lives in _render_mode1.

        Args:
            y: Scanline index (0-159)
            dispcnt_snapshot: Per-scanline DISPCNT snapshot
            bg_cnt, bg_priority, bg_bpp8, bg_char_block, bg_screen_block, bg_hofs, bg_vofs: BG configs
            tile_cache: Tile decode cache
            palette_colors: Palette color lookup
            win_active: Whether windows are active
            snaps: Per-scanline affine snapshots
            fb: Framebuffer
            lo: Layer origin
            sw, sh: Screen width/height
            vlen: Length of VRAM buffer (unused for mode 1, kept for signature consistency)
            n_snaps: Number of snapshots
            sx, sy: Current source coordinates for BG2 (updated per scanline)
            prev_refx, prev_refy: Previous reference coordinates (for reset detection)
            bg_enabled_initial: Initial BG enable state from frame-latched DISPCNT

        Returns:
            Tuple of (new_sx, new_sy, new_prev_refx, new_prev_refy) for the next scanline
        """
        # Per-scanline DISPCNT: derive bg_enabled from snapshot
        dispcnt_y = dispcnt_snapshot[y] if dispcnt_snapshot[y] != 0 else dispcnt_snapshot[0] if y > 0 else self.memory.read_u16(self.REG_DISPCNT)
        bg_enabled_y = [
            bool((dispcnt_y >> 8) & 1),  # BG0
            bool((dispcnt_y >> 9) & 1),  # BG1
            bool((dispcnt_y >> 10) & 1),  # BG2
            False,  # BG3 not available in mode 1
        ]
        
        # Get per-scanline affine params for BG2
        if y < len(snaps) and snaps[y] is not None:
            dx, dmx, dy, dmy, snap_refx, snap_refy, overflow = snaps[y]
        else:
            dx, dmx, dy, dmy, snap_refx, snap_refy, overflow = self._read_affine_bg2_params()

        # mGBA resets bg->sx = bg->refx when the BG2X/BG2Y register is
        # written (video-software.c register write handler).  HBlank DMA
        # commonly writes new refx mid-frame; detect the change between
        # per-scanline snapshots and reset the accumulation to match.
        if snap_refx != prev_refx or snap_refy != prev_refy:
            sx = snap_refx
            sy = snap_refy
        prev_refx = snap_refx
        prev_refy = snap_refy

        row_fb = fb[y]
        row_lo = lo[y]
        
        for x in range(sw):
            if win_active:
                layer_enable = self._get_window_layer_enable(x, y)
            else:
                layer_enable = 0x0F

            best_priority = 99
            best_color = None
            best_bg = -1

            # Render text BGs (BG0, BG1)
            for bg in [0, 1]:
                if not bg_enabled_y[bg]:
                    continue
                if not (layer_enable & (1 << bg)):
                    continue

                mx, my = self._apply_mosaic(x, y, is_obj=False, bg=bg)
                tile_x = (mx + bg_hofs[bg]) % 256
                tile_y = (my + bg_vofs[bg]) % 256

                screen_block = bg_screen_block[bg]
                tilemap_base = 0x06000000 + (screen_block * 0x0800)
                tilemap_x = tile_x // 8
                tilemap_y = tile_y // 8
                tilemap_index = tilemap_y * 32 + tilemap_x
                tilemap_addr = tilemap_base + (tilemap_index * 2)
                tilemap_entry = self.memory.read_u16(tilemap_addr)

                tile_index = tilemap_entry & 0x03FF
                palette_num = (tilemap_entry >> 12) & 0x0F

                pixel_x = tile_x % 8
                pixel_y = tile_y % 8
                pixel_index = pixel_y * 8 + pixel_x

                tile_cache_key = (tile_index, bg_char_block[bg], bg_bpp8[bg])
                if tile_cache_key in tile_cache:
                    palette_indices = tile_cache[tile_cache_key]
                else:
                    if bg_bpp8[bg]:
                        decoded = self._decode_tile_8bpp(tile_index, bg_char_block[bg])
                    else:
                        decoded = self._decode_tile_4bpp(tile_index, bg_char_block[bg])
                    tile_cache[tile_cache_key] = decoded
                    palette_indices = decoded
                    
                if pixel_index >= len(palette_indices):
                    continue
                color_idx = palette_indices[pixel_index]
                if color_idx == 0:
                    continue

                if bg_priority[bg] < best_priority:
                    # Save previous color as second target (it was underneath)
                    if best_color is not None:
                        self.second_target_framebuffer[y][x] = best_color
                        self.second_target_layer[y][x] = best_bg
                    best_priority = bg_priority[bg]
                    if bg_bpp8[bg]:
                        best_color = palette_colors[color_idx]
                    else:
                        best_color = palette_colors[palette_num * 16 + color_idx]
                    best_bg = bg

            # Render affine BG2
            if bg_enabled_y[2] and (layer_enable & 0x04):
                mx, my = self._apply_mosaic(x, y, is_obj=False, bg=2)

                # mGBA increments x by dx BEFORE fetch (MODE_2_LOOP,
                # software-bg.c:46). Integer arithmetic matches mGBA's
                # arithmetic-shift (floor) for negative coordinates.
                source_x = sx + (mx * dx)
                source_y = sy + (mx * dy)
                tx = source_x >> 8
                ty = source_y >> 8
                
                # Handle wrap-around or out-of-bounds
                if overflow:
                    bg_size = self.bg_size[2]
                    if bg_size == 0:  # 128x128 (affine)
                        tx &= 127
                        ty &= 127
                    elif bg_size == 1:  # 256x256 (affine)
                        tx &= 255
                        ty &= 255
                    elif bg_size == 2:  # 512x512 (affine)
                        tx &= 511
                        ty &= 511
                    else:  # 1024x1024 (affine)
                        tx &= 1023
                        ty &= 1023
                elif tx < 0 or ty < 0:
                    tx = -1
                else:
                    bg_size = self.bg_size[2]
                    affine_bg_sizes = {0: (128, 128), 1: (256, 256), 2: (512, 512), 3: (1024, 1024)}
                    bg_width, bg_height = affine_bg_sizes[bg_size]
                    if tx >= bg_width or ty >= bg_height:
                        tx = -1

                if tx >= 0:
                    # Read tilemap
                    screen_block = bg_screen_block[2]
                    tilemap_base = 0x06000000 + (screen_block * 0x0800)
                    tilemap_x = tx // 8
                    tilemap_y = ty // 8
                    
                    # Affine BG: 8-bit tilemap entries, 1-byte stride
                    affine_tilemap_widths = {0: 16, 1: 32, 2: 64, 3: 128}
                    tilemap_width = affine_tilemap_widths[bg_size]
                    tilemap_index = tilemap_y * tilemap_width + tilemap_x
                    tilemap_addr = tilemap_base + tilemap_index
                    
                    try:
                        tilemap_entry = self.memory.read_u8(tilemap_addr)
                    except (IndexError, KeyError, ValueError) as e:
                        if _DEBUG_PPU:
                            raise RuntimeError(f"PPU error at affine BG2 tilemap tx={tx} ty={ty}: {e}") from e
                    else:
                        tile_index = tilemap_entry & 0xFF
                        pixel_x = int(tx) % 8
                        pixel_y = int(ty) % 8
                        pixel_index = pixel_y * 8 + pixel_x

                        tile_cache_key = (tile_index, bg_char_block[2], bg_bpp8[2])
                        if tile_cache_key in tile_cache:
                            palette_indices = tile_cache[tile_cache_key]
                        else:
                            if bg_bpp8[2]:
                                decoded = self._decode_tile_8bpp(tile_index, bg_char_block[2])
                            else:
                                decoded = self._decode_tile_4bpp(tile_index, bg_char_block[2])
                            tile_cache[tile_cache_key] = decoded
                            palette_indices = decoded
                            
                        if pixel_index < len(palette_indices):
                            color_idx = palette_indices[pixel_index]
                            # Color 0 is transparent for affine BGs; skip assignment
                            # but do NOT continue — the framebuffer write below
                            # must still fire so underlying BG1/backdrop shows through.
                            if color_idx != 0 and bg_priority[2] < best_priority:
                                # Save previous color as second target (it was underneath)
                                if best_color is not None:
                                    self.second_target_framebuffer[y][x] = best_color
                                    self.second_target_layer[y][x] = best_bg
                                best_priority = bg_priority[2]
                                # Affine BGs use palette 0 for 4BPP, direct index for 8BPP
                                best_color = palette_colors[color_idx]
                                best_bg = 2

            if best_color is not None:
                row_fb[x] = best_color
                row_lo[x] = best_bg

        # Accumulate affine offsets for next scanline
        sx += dmx
        sy += dmy
        
        return sx, sy, prev_refx, prev_refy
    def _read_affine_bg3_params(self):
        """Read and sign-extend BG3 affine parameters from MMIO.
        Returns (dx, dmx, dy, dmy, refx, refy, overflow)."""
        def _s16(lo, hi):
            v = lo | (hi << 8)
            return v - 0x10000 if v & 0x8000 else v

        try:
            bg3pa = self.memory.read_u16(0x04000030)
            bg3pb = self.memory.read_u16(0x04000032)
            bg3pc = self.memory.read_u16(0x04000034)
            bg3pd = self.memory.read_u16(0x04000036)
            bg3x_lo = self.memory.read_u16(0x04000038)
            bg3x_hi = self.memory.read_u16(0x0400003A)
            bg3y_lo = self.memory.read_u16(0x0400003C)
            bg3y_hi = self.memory.read_u16(0x0400003E)

            dx = _s16(bg3pa & 0xFF, (bg3pa >> 8) & 0xFF)
            dmx = _s16(bg3pb & 0xFF, (bg3pb >> 8) & 0xFF)
            dy = _s16(bg3pc & 0xFF, (bg3pc >> 8) & 0xFF)
            dmy = _s16(bg3pd & 0xFF, (bg3pd >> 8) & 0xFF)

            raw_refx = bg3x_lo | (bg3x_hi << 16)
            raw_refy = bg3y_lo | (bg3y_hi << 16)

            refx = raw_refx - 0x10000000 if raw_refx & 0x08000000 else raw_refx
            refy = raw_refy - 0x10000000 if raw_refy & 0x08000000 else raw_refy

            overflow = self.bg_affine[3]
            return dx, dmx, dy, dmy, refx, refy, overflow
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at affine BG3 params read: {e}") from e
            return 256, 0, 0, 256, 0, 0, False

    def _mode2_frame_setup(self):
        """Frame-start setup for Mode 2 affine BG rendering.
        Called once at vcount==0 before per-scanline rendering begins.
        Stores state in self._mode2_* instance variables."""
        any_bg = self.bg2_enable or self.bg3_enable
        if not any_bg and not self.obj_enable:
            self._mode2_active = False
            return
        self._mode2_active = True

        self._mode2_bg_enabled = [False, False, self.bg2_enable, self.bg3_enable]
        self._mode2_bg_priority = [0, 0, 0, 0]
        self._mode2_bg_char_block = [0, 0, 0, 0]
        self._mode2_bg_screen_block = [0, 0, 0, 0]
        self._mode2_bg_size = [0, 0, 0, 0]
        self._mode2_bg_bpp8 = [False, False, False, False]

        for bg in [2, 3]:
            if not self._mode2_bg_enabled[bg]:
                continue
            cnt = self.memory.read_u16(0x04000008 + bg * 2)
            self._mode2_bg_priority[bg] = cnt & 0x03
            self._mode2_bg_char_block[bg] = self.bg_char_block[bg]
            self._mode2_bg_screen_block[bg] = self.bg_screen_block[bg]
            self._mode2_bg_size[bg] = self.bg_size[bg]
            self._mode2_bg_bpp8[bg] = bool((cnt >> 7) & 1)

        self._mode2_tile_cache = {}
        self._mode2_palette_colors = [self._get_palette_color(i) for i in range(256)]
        self._mode2_win_active = self.win0_enable or self.win1_enable or self.obj_window_enable

        snaps = self._bg2_affine_snapshots
        if snaps and len(snaps) > 0 and snaps[0] is not None:
            _, _, _, _, refx_bg2, refy_bg2, _ = snaps[0]
        else:
            _, _, _, _, refx_bg2, refy_bg2, _ = self._read_affine_bg2_params()

        _, _, _, _, refx_bg3, refy_bg3, _ = self._read_affine_bg3_params()

        self._mode2_sx_bg2 = refx_bg2
        self._mode2_sy_bg2 = refy_bg2
        self._mode2_sx_bg3 = refx_bg3
        self._mode2_sy_bg3 = refy_bg3

    def _mode2_render_scanline(self, y):
        """Render one scanline of Mode 2 affine BG.
        Called per-scanline from step_scanline() between snapshot capture
        and HBlank DMA fire, so VRAM reflects the current scanline's state."""
        if not getattr(self, '_mode2_active', False):
            return

        # The renderer samples VRAM once per scanline, so the tile decode must not be
        # reused across scanlines: HBlank DMA can rewrite char data between them.
        self._mode2_tile_cache.clear()

        snaps = self._bg2_affine_snapshots
        if y < len(snaps) and snaps[y] is not None:
            dx_bg2, dmx_bg2, dy_bg2, dmy_bg2, _, _, overflow_bg2 = snaps[y]
        else:
            dx_bg2, dmx_bg2, dy_bg2, dmy_bg2, _, _, overflow_bg2 = self._read_affine_bg2_params()

        dx_bg3, dmx_bg3, dy_bg3, dmy_bg3, _, _, overflow_bg3 = self._read_affine_bg3_params()

        # Per-scanline DISPCNT for mode 2
        dispcnt_y = self._dispcnt_snapshot[y] if self._dispcnt_snapshot[y] != 0 else self._dispcnt_snapshot[0] if y > 0 else self.memory.read_u16(self.REG_DISPCNT)
        bg_enabled = [
            False, False,  # BG0, BG1 not available in mode 2
            bool((dispcnt_y >> 10) & 1),  # BG2
            bool((dispcnt_y >> 11) & 1),  # BG3
        ]
        obj_enable_y = bool((dispcnt_y >> 12) & 1)
        
        bg_priority = self._mode2_bg_priority
        bg_char_block = self._mode2_bg_char_block
        bg_screen_block = self._mode2_bg_screen_block
        bg_size = self._mode2_bg_size
        bg_bpp8 = self._mode2_bg_bpp8
        tile_cache = self._mode2_tile_cache
        palette_colors = self._mode2_palette_colors
        win_active = self._mode2_win_active

        sx_bg2 = self._mode2_sx_bg2
        sy_bg2 = self._mode2_sy_bg2
        sx_bg3 = self._mode2_sx_bg3
        sy_bg3 = self._mode2_sy_bg3

        def get_tile(tile_index, char_block, bpp8):
            key = (tile_index, char_block, bpp8)
            cached = tile_cache.get(key)
            if cached is not None:
                return cached
            if bpp8:
                decoded = self._decode_tile_8bpp(tile_index, char_block)
            else:
                decoded = self._decode_tile_4bpp(tile_index, char_block)
            tile_cache[key] = decoded
            return decoded

        row_fb = self.framebuffer[y]
        row_lo = self.layer_origin[y]

        for x in range(self.screen_width):
            if win_active:
                layer_enable = self._get_window_layer_enable(x, y)
            else:
                layer_enable = 0x0F

            best_priority = 99
            best_color = None
            best_bg = -1

            # Render affine BG2
            if bg_enabled[2] and (layer_enable & 0x04):
                mx, my = self._apply_mosaic(x, y, is_obj=False, bg=2)

                source_x = sx_bg2 + (mx * dx_bg2)
                source_y = sy_bg2 + (mx * dy_bg2)
                tx = source_x >> 8
                ty = source_y >> 8

                if overflow_bg2:
                    size = bg_size[2]
                    if size == 0:
                        tx &= 127
                        ty &= 127
                    elif size == 1:
                        tx &= 255
                        ty &= 255
                    elif size == 2:
                        tx &= 511
                        ty &= 511
                    else:
                        tx &= 1023
                        ty &= 1023
                elif tx < 0 or ty < 0:
                    tx = -1
                else:
                    affine_bg_sizes = {0: (128, 128), 1: (256, 256), 2: (512, 512), 3: (1024, 1024)}
                    bg_width, bg_height = affine_bg_sizes[bg_size[2]]
                    if tx >= bg_width or ty >= bg_height:
                        tx = -1

                if tx >= 0:
                    screen_block = bg_screen_block[2]
                    tilemap_base = 0x06000000 + (screen_block * 0x0800)
                    tilemap_x = tx // 8
                    tilemap_y = ty // 8

                    affine_tilemap_widths = {0: 16, 1: 32, 2: 64, 3: 128}
                    tilemap_width = affine_tilemap_widths[bg_size[2]]
                    tilemap_index = tilemap_y * tilemap_width + tilemap_x
                    tilemap_addr = tilemap_base + tilemap_index

                    try:
                        tilemap_entry = self.memory.read_u8(tilemap_addr)
                    except (IndexError, KeyError, ValueError) as e:
                        if _DEBUG_PPU:
                            raise RuntimeError(f"PPU error at affine BG2 tilemap tx={tx} ty={ty}: {e}") from e
                    else:
                        tile_index = tilemap_entry & 0xFF
                        pixel_x = int(tx) % 8
                        pixel_y = int(ty) % 8
                        pixel_index = pixel_y * 8 + pixel_x

                        palette_indices = get_tile(tile_index, bg_char_block[2], bg_bpp8[2])
                        if pixel_index < len(palette_indices):
                            color_idx = palette_indices[pixel_index]
                            if color_idx != 0 and bg_priority[2] < best_priority:
                                best_priority = bg_priority[2]
                                best_color = palette_colors[color_idx]
                                best_bg = 2

            # Render affine BG3
            if bg_enabled[3] and (layer_enable & 0x08):
                mx, my = self._apply_mosaic(x, y, is_obj=False, bg=3)

                source_x = sx_bg3 + (mx * dx_bg3)
                source_y = sy_bg3 + (mx * dy_bg3)
                tx = source_x >> 8
                ty = source_y >> 8

                if overflow_bg3:
                    size = bg_size[3]
                    if size == 0:
                        tx &= 127
                        ty &= 127
                    elif size == 1:
                        tx &= 255
                        ty &= 255
                    elif size == 2:
                        tx &= 511
                        ty &= 511
                    else:
                        tx &= 1023
                        ty &= 1023
                elif tx < 0 or ty < 0:
                    tx = -1
                else:
                    affine_bg_sizes = {0: (128, 128), 1: (256, 256), 2: (512, 512), 3: (1024, 1024)}
                    bg_width, bg_height = affine_bg_sizes[bg_size[3]]
                    if tx >= bg_width or ty >= bg_height:
                        tx = -1

                if tx >= 0:
                    screen_block = bg_screen_block[3]
                    tilemap_base = 0x06000000 + (screen_block * 0x0800)
                    tilemap_x = tx // 8
                    tilemap_y = ty // 8

                    affine_tilemap_widths = {0: 16, 1: 32, 2: 64, 3: 128}
                    tilemap_width = affine_tilemap_widths[bg_size[3]]
                    tilemap_index = tilemap_y * tilemap_width + tilemap_x
                    tilemap_addr = tilemap_base + tilemap_index

                    try:
                        tilemap_entry = self.memory.read_u8(tilemap_addr)
                    except (IndexError, KeyError, ValueError) as e:
                        if _DEBUG_PPU:
                            raise RuntimeError(f"PPU error at affine BG3 tilemap tx={tx} ty={ty}: {e}") from e
                    else:
                        tile_index = tilemap_entry & 0xFF
                        pixel_x = int(tx) % 8
                        pixel_y = int(ty) % 8
                        pixel_index = pixel_y * 8 + pixel_x

                        palette_indices = get_tile(tile_index, bg_char_block[3], bg_bpp8[3])
                        if pixel_index < len(palette_indices):
                            color_idx = palette_indices[pixel_index]
                            if color_idx != 0 and bg_priority[3] < best_priority:
                                best_priority = bg_priority[3]
                                best_color = palette_colors[color_idx]
                                best_bg = 3

            if best_color is not None:
                row_fb[x] = best_color
                row_lo[x] = best_bg

        # Accumulate affine offsets for next scanline
        self._mode2_sx_bg2 += dmx_bg2
        self._mode2_sy_bg2 += dmy_bg2
        self._mode2_sx_bg3 += dmx_bg3
        self._mode2_sy_bg3 += dmy_bg3

    def _render_mode2(self):
        """Render Mode 2: Affine BG2/3 only
        
        BG2 and BG3: both affine backgrounds
        Same affine parameters as Mode 1's BG2
        BG2 and BG3 can both be affine-transformed independently
        """
        any_bg = self.bg2_enable or self.bg3_enable
        if not any_bg and not self.obj_enable:
            return

        # Cache BG control registers for BG2/3 (both affine)
        bg_enabled = [False, False, self.bg2_enable, self.bg3_enable]
        bg_priority = [0, 0, 0, 0]
        bg_bpp8 = [False, False, False, False]
        bg_char_block = [0, 0, 0, 0]
        bg_screen_block = [0, 0, 0, 0]
        bg_size = [0, 0, 0, 0]
        
        for bg in [2, 3]:
            if not bg_enabled[bg]:
                continue
            cnt = self.memory.read_u16(0x04000008 + bg * 2)
            bg_priority[bg] = cnt & 0x03
            bg_bpp8[bg] = bool((cnt >> 7) & 1)
            bg_char_block[bg] = self.bg_char_block[bg]
            bg_screen_block[bg] = self.bg_screen_block[bg]
            bg_size[bg] = self.bg_size[bg]

        # Tile decode cache
        tile_cache = {}

        def get_tile(tile_index, char_block, bpp8):
            key = (tile_index, char_block, bpp8)
            cached = tile_cache.get(key)
            if cached is not None:
                return cached
            if bpp8:
                decoded = self._decode_tile_8bpp(tile_index, char_block)
            else:
                decoded = self._decode_tile_4bpp(tile_index, char_block)
            tile_cache[key] = decoded
            return decoded

        palette_colors = [self._get_palette_color(i) for i in range(256)]
        win_active = self.win0_enable or self.win1_enable or self.obj_window_enable

        # Per-scanline affine snapshots
        snaps = self._bg2_affine_snapshots
        
        # For BG3, we need to read its affine params separately
        # BG3 uses different registers (BG3PA, BG3PB, etc.)
        def read_affine_bg3_params():
            """Read BG3 affine parameters from MMIO."""
            ap = self.memory._affine_params if hasattr(self.memory, '_affine_params') else None
            
            def _s16(lo, hi):
                v = lo | (hi << 8)
                return v - 0x10000 if v & 0x8000 else v
            
            # Read from BG3 registers directly
            try:
                bg3pa = self.memory.read_u16(0x04000030)
                bg3pb = self.memory.read_u16(0x04000032)
                bg3pc = self.memory.read_u16(0x04000034)
                bg3pd = self.memory.read_u16(0x04000036)
                bg3x_lo = self.memory.read_u16(0x04000038)
                bg3x_hi = self.memory.read_u16(0x0400003A)
                bg3y_lo = self.memory.read_u16(0x0400003C)
                bg3y_hi = self.memory.read_u16(0x0400003E)
                
                dx = _s16(bg3pa & 0xFF, (bg3pa >> 8) & 0xFF)
                dmx = _s16(bg3pb & 0xFF, (bg3pb >> 8) & 0xFF)
                dy = _s16(bg3pc & 0xFF, (bg3pc >> 8) & 0xFF)
                dmy = _s16(bg3pd & 0xFF, (bg3pd >> 8) & 0xFF)
                
                raw_refx = bg3x_lo | (bg3x_hi << 16)
                raw_refy = bg3y_lo | (bg3y_hi << 16)
                
                refx = raw_refx - 0x10000000 if raw_refx & 0x08000000 else raw_refx
                refy = raw_refy - 0x10000000 if raw_refy & 0x08000000 else raw_refy
                
                overflow = self.bg_affine[3]
                return dx, dmx, dy, dmy, refx, refy, overflow
            except (IndexError, KeyError, ValueError) as e:
                if _DEBUG_PPU:
                    raise RuntimeError(f"PPU error at affine BG3 params read: {e}") from e
                return 256, 0, 0, 256, 0, 0, False

        # Frame-start reference positions
        if snaps and snaps[0] is not None:
            _, _, _, _, refx_bg2, refy_bg2, overflow0_bg2 = snaps[0]
        else:
            dx_f, dmx_f, dy_f, dmy_f, refx_bg2, refy_bg2, overflow0_bg2 = self._read_affine_bg2_params()
        
        # BG3 reference position
        _, _, _, _, refx_bg3, refy_bg3, overflow0_bg3 = read_affine_bg3_params()

        sx_bg2 = refx_bg2
        sy_bg2 = refy_bg2
        sx_bg3 = refx_bg3
        sy_bg3 = refy_bg3

        for y in range(self.screen_height):
            # Get per-scanline affine params
            if y < len(snaps) and snaps[y] is not None:
                dx_bg2, dmx_bg2, dy_bg2, dmy_bg2, _, _, overflow_bg2 = snaps[y]
            else:
                dx_bg2, dmx_bg2, dy_bg2, dmy_bg2, _, _, overflow_bg2 = self._read_affine_bg2_params()
            
            dx_bg3, dmx_bg3, dy_bg3, dmy_bg3, _, _, overflow_bg3 = read_affine_bg3_params()

            row_fb = self.framebuffer[y]
            row_lo = self.layer_origin[y]
            
            for x in range(self.screen_width):
                if win_active:
                    layer_enable = self._get_window_layer_enable(x, y)
                else:
                    layer_enable = 0x0F

                best_priority = 99
                best_color = None
                best_bg = -1

                # Render affine BG2
                if bg_enabled[2] and (layer_enable & 0x04):
                    mx, my = self._apply_mosaic(x, y, is_obj=False, bg=2)

                    source_x = sx_bg2 + (mx * dx_bg2)
                    source_y = sy_bg2 + (mx * dy_bg2)
                    tx = source_x >> 8
                    ty = source_y >> 8
                    
                    # Handle wrap-around based on BG2 size (affine sizes)
                    if overflow_bg2:
                        size = bg_size[2]
                        if size == 0:  # 128x128 (affine)
                            tx &= 127
                            ty &= 127
                        elif size == 1:  # 256x256 (affine)
                            tx &= 255
                            ty &= 255
                        elif size == 2:  # 512x512 (affine)
                            tx &= 511
                            ty &= 511
                        else:  # 1024x1024 (affine)
                            tx &= 1023
                            ty &= 1023
                    elif tx < 0 or ty < 0:
                        # Out of bounds (negative), skip this pixel
                        tx = -1
                    else:
                        # Check bounds (affine sizes)
                        affine_bg_sizes = {0: (128, 128), 1: (256, 256), 2: (512, 512), 3: (1024, 1024)}
                        bg_width, bg_height = affine_bg_sizes[bg_size[2]]
                        if tx >= bg_width or ty >= bg_height:
                            tx = -1  # Mark as invalid

                    if tx >= 0:
                        screen_block = bg_screen_block[2]
                        tilemap_base = 0x06000000 + (screen_block * 0x0800)
                        tilemap_x = tx // 8
                        tilemap_y = ty // 8
                        
                        # Affine BG: 8-bit tilemap entries, 1-byte stride
                        affine_tilemap_widths = {0: 16, 1: 32, 2: 64, 3: 128}
                        tilemap_width = affine_tilemap_widths[bg_size[2]]
                        tilemap_index = tilemap_y * tilemap_width + tilemap_x
                        tilemap_addr = tilemap_base + tilemap_index
                        
                        try:
                            tilemap_entry = self.memory.read_u8(tilemap_addr)
                        except (IndexError, KeyError, ValueError) as e:
                            if _DEBUG_PPU:
                                raise RuntimeError(f"PPU error at affine BG2 tilemap tx={tx} ty={ty}: {e}") from e
                        else:
                            tile_index = tilemap_entry & 0xFF
                            pixel_x = int(tx) % 8
                            pixel_y = int(ty) % 8
                            pixel_index = pixel_y * 8 + pixel_x

                            palette_indices = get_tile(tile_index, bg_char_block[2], bg_bpp8[2])
                            if pixel_index < len(palette_indices):
                                color_idx = palette_indices[pixel_index]
                                if color_idx != 0 and bg_priority[2] < best_priority:
                                    best_priority = bg_priority[2]
                                    best_color = palette_colors[color_idx]
                                    best_bg = 2

                # Render affine BG3
                if bg_enabled[3] and (layer_enable & 0x08):
                    mx, my = self._apply_mosaic(x, y, is_obj=False, bg=3)

                    source_x = sx_bg3 + (mx * dx_bg3)
                    source_y = sy_bg3 + (mx * dy_bg3)
                    tx = source_x >> 8
                    ty = source_y >> 8
                    
                    # Handle wrap-around based on BG3 size (affine sizes)
                    if overflow_bg3:
                        size = bg_size[3]
                        if size == 0:  # 128x128 (affine)
                            tx &= 127
                            ty &= 127
                        elif size == 1:  # 256x256 (affine)
                            tx &= 255
                            ty &= 255
                        elif size == 2:  # 512x512 (affine)
                            tx &= 511
                            ty &= 511
                        else:  # 1024x1024 (affine)
                            tx &= 1023
                            ty &= 1023
                    elif tx < 0 or ty < 0:
                        # Out of bounds (negative), skip this pixel
                        tx = -1
                    else:
                        affine_bg_sizes = {0: (128, 128), 1: (256, 256), 2: (512, 512), 3: (1024, 1024)}
                        bg_width, bg_height = affine_bg_sizes[bg_size[3]]
                        if tx >= bg_width or ty >= bg_height:
                            tx = -1

                    if tx >= 0:
                        screen_block = bg_screen_block[3]
                        tilemap_base = 0x06000000 + (screen_block * 0x0800)
                        tilemap_x = tx // 8
                        tilemap_y = ty // 8
                        
                        # Affine BG: 8-bit tilemap entries, 1-byte stride
                        affine_tilemap_widths = {0: 16, 1: 32, 2: 64, 3: 128}
                        tilemap_width = affine_tilemap_widths[bg_size[3]]
                        tilemap_index = tilemap_y * tilemap_width + tilemap_x
                        tilemap_addr = tilemap_base + tilemap_index
                        
                        try:
                            tilemap_entry = self.memory.read_u8(tilemap_addr)
                        except (IndexError, KeyError, ValueError) as e:
                            if _DEBUG_PPU:
                                raise RuntimeError(f"PPU error at affine BG3 tilemap tx={tx} ty={ty}: {e}") from e
                        else:
                            tile_index = tilemap_entry & 0xFF
                            pixel_x = int(tx) % 8
                            pixel_y = int(ty) % 8
                            pixel_index = pixel_y * 8 + pixel_x

                            palette_indices = get_tile(tile_index, bg_char_block[3], bg_bpp8[3])
                            if pixel_index < len(palette_indices):
                                color_idx = palette_indices[pixel_index]
                                if color_idx != 0 and bg_priority[3] < best_priority:
                                    best_priority = bg_priority[3]
                                    best_color = palette_colors[color_idx]
                                    best_bg = 3

                if best_color is not None:
                    row_fb[x] = best_color
                    row_lo[x] = best_bg

            # Accumulate affine offsets for next scanline
            sx_bg2 += dmx_bg2
            sy_bg2 += dmy_bg2
            sx_bg3 += dmx_bg3
            sy_bg3 += dmy_bg3

        if self.obj_enable:
            self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)

    def _read_affine_bg2_params(self):
        """Read and sign-extend BG2 affine parameters from _affine_params.
        Returns (dx, dmx, dy, dmy, refx, refy, overflow).
        Matches mGBA's GBAVideoSoftwareBackground layout.
        """
        ap = self.memory._affine_params

        def _s16(lo, hi):
            v = lo | (hi << 8)
            return v - 0x10000 if v & 0x8000 else v

        dx = _s16(ap[0], ap[1])    # BG2PA: per-pixel X increment
        dmx = _s16(ap[2], ap[3])   # BG2PB: per-scanline X increment
        dy = _s16(ap[4], ap[5])    # BG2PC: per-pixel Y increment
        dmy = _s16(ap[6], ap[7])   # BG2PD: per-scanline Y increment

        raw_refx = (ap[8] | (ap[9] << 8) | (ap[10] << 16) | (ap[11] << 24)) & 0x0FFFFFFF
        refx = raw_refx - 0x10000000 if raw_refx & 0x08000000 else raw_refx
        raw_refy = (ap[12] | (ap[13] << 8) | (ap[14] << 16) | (ap[15] << 24)) & 0x0FFFFFFF
        refy = raw_refy - 0x10000000 if raw_refy & 0x08000000 else raw_refy

        overflow = self.bg_affine[2]
        return dx, dmx, dy, dmy, refx, refy, overflow

    def _render_mode3(self):
        """Render Mode 3: 240x160 16-bit bitmap via affine BG2 transformation.

        mGBA's GBAVideoSoftwareRendererDrawBackgroundMode3 applies the BG2 affine
        matrix per scanline. Per-scanline snapshots captured by step_scanline()
        before HBlank DMA provide the correct dx/dy/dmx/dmy values.
        """
        # Per-scanline DISPCNT for mode 3
        dispcnt_snapshot = self._dispcnt_snapshot

        # Per-scanline check: derive bg2_enable from DISPCNT snapshot
        def _bg2_enabled_at(y):
            dispcnt_y = dispcnt_snapshot[y] if dispcnt_snapshot[y] != 0 else dispcnt_snapshot[0] if y > 0 else self.memory.read_u16(self.REG_DISPCNT)
            return bool((dispcnt_y >> 10) & 1)

        if not _bg2_enabled_at(0):
            if self.obj_enable:
                self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)
            return
        page = self.display_frame_select
        vram_base = 0x06000000 if page == 0 else 0x0600A000
        try:
            vram_arr, vram_off = self.memory._buffer_for_addr(vram_base)
            vram_bytes = bytes(vram_arr[vram_off:vram_off + self.screen_height * self.screen_width * 2])
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at Mode 2 VRAM read: {e}") from e
            vram_bytes = bytes(self.screen_height * self.screen_width * 2)

        try:
            bdv = self.memory.read_u16(0x05000000)
            backdrop_rgb = (
                _c5to8((bdv >> 0) & 0x1F),
                _c5to8((bdv >> 5) & 0x1F),
                _c5to8((bdv >> 10) & 0x1F),
            )
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at backdrop read: {e}") from e
            backdrop_rgb = (0, 0, 0)

        snaps = self._bg2_affine_snapshots
        if snaps and snaps[0] is not None:
            _, _, _, _, refx, refy, overflow0 = snaps[0]
        else:
            dx_f, dmx_f, dy_f, dmy_f, refx, refy, overflow0 = self._read_affine_bg2_params()

        fb = self.framebuffer
        lo = self.layer_origin
        sw = self.screen_width
        sh = self.screen_height
        vlen = len(vram_bytes)
        n_snaps = len(snaps)

        # Check if windows are active
        win_active = self.win0_enable or self.win1_enable or self.obj_window_enable

        sx = refx
        sy = refy

        # Per-scanline render loop
        for y in range(sh):
            sx, sy = self._render_mode3_scanline(y, dispcnt_snapshot, vram_bytes, backdrop_rgb,
                                                 snaps, fb, lo, sw, sh, vlen, n_snaps, win_active, sx, sy)
        if self.obj_enable:
            self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)


    def _render_mode3_scanline(self, y: int, dispcnt_snapshot, vram_bytes, backdrop_rgb,
                               snaps, fb, lo, sw, sh, vlen, n_snaps, win_active, sx, sy):
        """Render one scanline of Mode 3 (E3 per-line unit - STAGE 2 extracted).

        This is the true per-scanline body: affine transform and bitmap render for scanline y.
        Frame-level init (backdrop, VRAM buffer, refx/refy) lives in _render_mode3.

        Args:
            y: Scanline index (0-159)
            dispcnt_snapshot: Per-frame DISPCNT snapshot array
            vram_bytes: VRAM buffer for this frame
            backdrop_rgb: Backdrop color for this frame
            snaps: Per-scanline affine snapshots
            fb: Framebuffer
            lo: Layer origin
            sw: Screen width (240)
            sh: Screen height (160)
            vlen: Length of vram_bytes
            n_snaps: Number of snapshots
            win_active: Whether windows are active
            sx, sy: Current source coordinates (updated per scanline)

        Returns:
            Tuple of (new_sx, new_sy) for the next scanline
        """
        if y < n_snaps and snaps[y] is not None:
            dx, dmx, dy, dmy, _, _, overflow = snaps[y]
        else:
            dx, dmx, dy, dmy, _, _, overflow = self._read_affine_bg2_params()
        row_fb = fb[y]
        row_lo = lo[y]
        x = sx - dx
        y_coord = sy - dy
        self._render_bitmap_affine_bg2(row_fb, row_lo, dx, dy, dmx, dmy, x, y_coord,
                                       win_active, sw, sh, vlen, vram_bytes, backdrop_rgb,
                                       overflow, y=y)
        # Return updated coordinates for next scanline
        return sx + dmx, sy + dmy

    def _render_mode4(self):
        """Render Mode 4: 240x160 8BPP bitmap via affine BG2 transformation.

        E3 STAGE 4: Frame-level init only; per-scanline body delegated to
        _render_mode4_scanline(y) via the scanline loop below.
        """
        # Per-scanline DISPCNT for mode 4
        dispcnt_snapshot = self._dispcnt_snapshot

        # Per-scanline check: derive bg2_enable from DISPCNT snapshot
        def _bg2_enabled_at(y):
            dispcnt_y = dispcnt_snapshot[y] if dispcnt_snapshot[y] != 0 else dispcnt_snapshot[0] if y > 0 else self.memory.read_u16(self.REG_DISPCNT)
            return bool((dispcnt_y >> 10) & 1)

        if not _bg2_enabled_at(0):
            if self.obj_enable:
                self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)
            return
        page = self.display_frame_select
        vram_base = 0x06000000 if page == 0 else 0x0600A000

        try:
            vram_arr, vram_off = self.memory._buffer_for_addr(vram_base)
            vram_bytes = bytes(vram_arr[vram_off:vram_off + self.screen_height * self.screen_width])
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at Mode 4 VRAM read: {e}") from e
            vram_bytes = bytes(self.screen_height * self.screen_width)
        try:
            pal_arr, pal_off = self.memory._buffer_for_addr(0x05000000)
            palette_bytes = bytes(pal_arr[pal_off:pal_off + 512])
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at Mode 4 palette read: {e}") from e
            palette_bytes = bytes(512)
        palette_rgb = []
        for i in range(256):
            cv = palette_bytes[i * 2] | (palette_bytes[i * 2 + 1] << 8)
            palette_rgb.append((
                _c5to8((cv >> 0) & 0x1F),
                _c5to8((cv >> 5) & 0x1F),
                _c5to8((cv >> 10) & 0x1F),
            ))

        # Backdrop is palette index 0 in Mode 4
        backdrop_rgb = palette_rgb[0]

        # Convert to numpy arrays for vectorized operations
        palette_np = None
        vram_np = None
        if _HAS_NUMPY:
            palette_np = np.array(palette_rgb, dtype=np.uint8)  # (256, 3)
            vram_np = np.frombuffer(vram_bytes, dtype=np.uint8)

        # Per-scanline affine snapshots captured by step_scanline() before HBlank-DMA.
        snaps = self._bg2_affine_snapshots
        if snaps and snaps[0] is not None:
            _, _, _, _, refx, refy, overflow0 = snaps[0]
            _ap = snaps[0]

        sx = refx
        sy = refy
        fb = self.framebuffer
        lo = self.layer_origin
        sw = self.screen_width
        sh = self.screen_height
        vlen = len(vram_bytes)
        n_snaps = len(snaps)

        # Pre-convert backdrop to numpy array
        backdrop_rgb_arr = np.array(backdrop_rgb, dtype=np.uint8) if _HAS_NUMPY else backdrop_rgb

        # Per-scanline render loop
        for y in range(sh):
            sx, sy = self._render_mode4_scanline(y, dispcnt_snapshot, vram_bytes, palette_bytes, palette_rgb,
                                              palette_np, vram_np, backdrop_rgb, backdrop_rgb_arr,
                                              snaps, fb, lo, sw, sh, vlen, n_snaps, sx, sy)

        if self.obj_enable:
            self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)

    def _render_mode4_scanline(self, y: int, dispcnt_snapshot, vram_bytes, palette_bytes, palette_rgb,
                                   palette_np, vram_np, backdrop_rgb, backdrop_rgb_arr,
                                   snaps, fb, lo, sw, sh, vlen, n_snaps, sx, sy):
        """Render one scanline of Mode 4 (E3 per-line unit - STAGE 4 extracted).

        This is the true per-scanline body: affine transform and bitmap render for scanline y.
        Frame-level init (backdrop, VRAM buffer, palette, refx/refy) lives in _render_mode4.

        Args:
            y: Scanline index (0-159)
            dispcnt_snapshot: Per-frame DISPCNT snapshot array
            vram_bytes: VRAM buffer for this frame
            palette_bytes: Palette buffer for this frame
            palette_rgb: Palette RGB lookup for this frame
            palette_np: Numpy palette array for vectorized ops
            vram_np: Numpy VRAM array for vectorized ops
            backdrop_rgb: Backdrop color for this frame
            backdrop_rgb_arr: Numpy backdrop array
            snaps: Per-scanline affine snapshots
            fb: Framebuffer
            lo: Layer origin
            sw: Screen width (240)
            sh: Screen height (160)
            vlen: Length of vram_bytes
            n_snaps: Number of snapshots
            sx, sy: Current source coordinates (updated per scanline)

        Returns:
            Tuple of (new_sx, new_sy) for the next scanline
        """
        if y < n_snaps and snaps[y] is not None:
            dx, dmx, dy, dmy, _, _, overflow = snaps[y]
        else:
            dx, dmx, dy, dmy, _, _, overflow = self._read_affine_bg2_params()
        row_fb = fb[y]
        row_lo = lo[y]

        if _HAS_NUMPY and not self.bg_mosaic[2]:
            # Vectorized fast path (no mosaic, no window check in mode 4)
            xs = sx + np.arange(sw, dtype=np.int64) * dx
            ys = sy + np.arange(sw, dtype=np.int64) * dy
            txs = (xs >> 8).astype(np.int64)
            tys = (ys >> 8).astype(np.int64)

            if overflow:
                txs = txs % sw
                tys = tys % sh
                oob = np.zeros(sw, dtype=bool)
            else:
                oob = (txs < 0) | (tys < 0) | (txs >= sw) | (tys >= sh)
                txs = np.clip(txs, 0, sw - 1)
                tys = np.clip(tys, 0, sh - 1)

            # Gather palette colors
            offsets = txs + tys * sw
            valid = (offsets >= 0) & (offsets < vlen)
            safe_offsets = np.where(valid, offsets, 0)
            palette_indices = vram_np[safe_offsets]
            colors = palette_np[palette_indices]

            # Apply backdrop for invalid/OOB pixels
            colors = colors.copy()
            colors[oob | ~valid] = backdrop_rgb_arr

            # Write back to framebuffer
            row_fb[:] = [tuple(c) for c in colors]
            row_lo[:] = np.where(oob | ~valid, 0, 2).tolist()
        else:
            # Original per-pixel loop (mosaic path or no numpy)
            x = sx - dx
            y_coord = sy - dy
            for px in range(sw):
                x += dx
                y_coord += dy
                if self.bg_mosaic[2]:
                    mx, my = self._apply_mosaic(px, y, is_obj=False, bg=2)
                    tx = (x + (mx - px) * dx + (my - y) * dmx) >> 8
                    ty = (y_coord + (my - y) * dy + (my - y) * dmy) >> 8
                else:
                    tx = x >> 8
                    ty = y_coord >> 8
                if overflow:
                    tx %= sw
                    ty %= sh
                elif tx < 0 or ty < 0 or tx >= sw or ty >= sh:
                    row_fb[px] = backdrop_rgb
                    row_lo[px] = 0
                    continue
                offset = tx + ty * sw
                if offset < vlen:
                    row_fb[px] = palette_rgb[vram_bytes[offset]]
                    row_lo[px] = 2
                else:
                    row_fb[px] = backdrop_rgb
                    row_lo[px] = 0

        # Return updated coordinates for next scanline
        return sx + dmx, sy + dmy
    def _get_palette_color_256(self, palette_idx: int) -> Tuple[int, int, int]:
        """Get RGB color from 256-color palette (Mode 4)."""
        palette_addr = 0x05000000 + (palette_idx * 2)

        try:
            color_val = self.memory.read_u16(palette_addr)
            # On real hardware, palette entry 0 = color 0 = black.
            # Do NOT generate fallback grayscale for uninitialized entries.
            r = _c5to8((color_val >> 0) & 0x1F)
            g = _c5to8((color_val >> 5) & 0x1F)
            b = _c5to8((color_val >> 10) & 0x1F)
            return (r, g, b)
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at palette index {palette_idx}: {e}") from e
            return (0, 0, 0)

    def _render_bitmap_affine_bg2(self, fb, lo, dx, dy, dmx, dmy, x, y_coord,
                                   win_active, fb_w, bm_h, vlen, vram_bytes, backdrop_rgb,
                                   overflow, bm_w=None, y=None):
        """Render affine BG2 bitmap into framebuffer row.

        Args:
            fb: framebuffer row
            lo: layer origin row
            dx, dy, dmx, dmy: affine transformation parameters
            x, y_coord: current source coordinates
            win_active: whether windows are active
            fb_w: framebuffer width (sw for both modes)
            bm_h: bitmap height for overflow wrap (sh for Mode 3, bh for Mode 5)
            vlen: length of VRAM bytes
            vram_bytes: VRAM data
            backdrop_rgb: backdrop color
            overflow: overflow flag from snapshot
            bm_w: bitmap width for overflow wrap (sw for Mode 3, bw for Mode 5); defaults to fb_w
            y: current scanline y (needed for window checks)
        """
        if bm_w is None:
            bm_w = fb_w
        
        # Vectorized fast path (no mosaic, no window)
        if _HAS_NUMPY and not win_active and not self.bg_mosaic[2]:
            # Compute source coordinates for all pixels
            xs = (x + dx) + np.arange(fb_w, dtype=np.int64) * dx
            ys = (y_coord + dy) + np.arange(fb_w, dtype=np.int64) * dy
            txs = (xs >> 8).astype(np.int64)
            tys = (ys >> 8).astype(np.int64)
            
            if overflow:
                txs = txs % bm_w
                tys = tys % bm_h
                oob = np.zeros(fb_w, dtype=bool)
            else:
                oob = (txs < 0) | (tys < 0) | (txs >= bm_w) | (tys >= bm_h)
                txs = np.clip(txs, 0, bm_w - 1)
                tys = np.clip(tys, 0, bm_h - 1)
            
            # For 16-bit RGB555 pixels (Mode 3/5)
            offsets = (txs + tys * bm_w) * 2
            valid = (offsets + 1) < vlen
            safe_offsets = np.where(valid, offsets, 0)
            
            # Read 16-bit color values
            vram_np = np.frombuffer(vram_bytes, dtype=np.uint8)
            color_vals = vram_np[safe_offsets].astype(np.uint16) | (vram_np[safe_offsets + 1].astype(np.uint16) << 8)
            
            # Extract and expand RGB channels
            r = _c5to8_arr(color_vals & 0x1F)
            g = _c5to8_arr((color_vals >> 5) & 0x1F)
            b = _c5to8_arr((color_vals >> 10) & 0x1F)
            colors = np.stack([r, g, b], axis=-1)
            
            # Apply backdrop for invalid/OOB pixels
            backdrop_arr = np.array(backdrop_rgb, dtype=np.uint8)
            colors = colors.copy()
            colors[oob | ~valid] = backdrop_arr
            
            # Write back to framebuffer
            fb[:] = [tuple(c) for c in colors]
            lo[:] = np.where(oob | ~valid, 0, 2).tolist()
        else:
            # Original per-pixel loop (mosaic/window path or no numpy)
            for px in range(fb_w):
                x += dx
                y_coord += dy
                
                if win_active:
                    layer_enable = self._get_window_layer_enable(px, y)
                    if not (layer_enable & 0x04):
                        fb[px] = backdrop_rgb
                        lo[px] = 0
                        continue
                
                if self.bg_mosaic[2]:
                    mx, my = self._apply_mosaic(px, y, is_obj=False, bg=2)
                    tx = (x + (mx - px) * dx + (my - y) * dmx) >> 8
                    ty = (y_coord + (mx - px) * dy + (my - y) * dmy) >> 8
                else:
                    tx = x >> 8
                    ty = y_coord >> 8
                if overflow:
                    tx %= bm_w
                    ty %= bm_h
                elif tx < 0 or ty < 0 or tx >= bm_w or ty >= bm_h:
                    fb[px] = backdrop_rgb
                    lo[px] = 0
                    continue
                offset = (tx + ty * bm_w) * 2
                if offset + 1 < vlen:
                    color_val = vram_bytes[offset] | (vram_bytes[offset + 1] << 8)
                    fb[px] = (
                        _c5to8((color_val >> 0) & 0x1F),
                        _c5to8((color_val >> 5) & 0x1F),
                        _c5to8((color_val >> 10) & 0x1F),
                    )
                    lo[px] = 2
                else:
                    fb[px] = backdrop_rgb
                    lo[px] = 0

    def _render_mode5(self):
        """Render Mode 5: 160x128 16-bit bitmap via affine BG2 transformation.

        E3 STAGE 5: Frame-level init only; per-scanline body delegated to
        _render_mode5_scanline(y) via the scanline loop below.

        Bitmap is 160x128 but screen is 240x160. Pixels outside the 160x128
        bitmap region are filled with the backdrop color (palette[0]).
        """
        # Per-scanline DISPCNT for mode 5
        dispcnt_snapshot = self._dispcnt_snapshot

        # Per-scanline check: derive bg2_enable from DISPCNT snapshot
        def _bg2_enabled_at(y):
            dispcnt_y = dispcnt_snapshot[y] if dispcnt_snapshot[y] != 0 else dispcnt_snapshot[0] if y > 0 else self.memory.read_u16(self.REG_DISPCNT)
            return bool((dispcnt_y >> 10) & 1)

        if not _bg2_enabled_at(0):
            if self.obj_enable:
                self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)
            return
        page = self.display_frame_select
        vram_base = 0x06000000 if page == 0 else 0x0600A000
        try:
            vram_arr, vram_off = self.memory._buffer_for_addr(vram_base)
            vram_bytes = bytes(vram_arr[vram_off:vram_off + 128 * 160 * 2])
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at Mode 5 VRAM read: {e}") from e
            vram_bytes = bytes(128 * 160 * 2)

        try:
            bdv = self.memory.read_u16(0x05000000)
            backdrop_rgb = (
                _c5to8((bdv >> 0) & 0x1F),
                _c5to8((bdv >> 5) & 0x1F),
                _c5to8((bdv >> 10) & 0x1F),
            )
        except (IndexError, KeyError, ValueError) as e:
            if _DEBUG_PPU:
                raise RuntimeError(f"PPU error at backdrop read: {e}") from e
            backdrop_rgb = (0, 0, 0)

        snaps = self._bg2_affine_snapshots
        if snaps and snaps[0] is not None:
            _, _, _, _, refx, refy, overflow0 = snaps[0]
        else:
            dx_f, dmx_f, dy_f, dmy_f, refx, refy, overflow0 = self._read_affine_bg2_params()

        fb = self.framebuffer
        lo = self.layer_origin
        sw = self.screen_width
        sh = self.screen_height
        bw = 160
        bh = 128
        vlen = len(vram_bytes)
        n_snaps = len(snaps)

        win_active = self.win0_enable or self.win1_enable or self.obj_window_enable

        sx = refx
        sy = refy

        # Per-scanline render loop
        for y in range(sh):
            sx, sy = self._render_mode5_scanline(y, snaps, fb, lo, sw, sh, bw, bh, vlen, n_snaps,
                                               win_active, backdrop_rgb, sx, sy, vram_bytes)

        if self.obj_enable:
            self._render_sprites(0x3F, oam_snapshot=self._oam_snapshot)

    def _render_mode5_scanline(self, y: int, snaps, fb, lo, sw, sh, bw, bh, vlen, n_snaps,
                                   win_active, backdrop_rgb, sx, sy, vram_bytes):
        """Render one scanline of Mode 5 (E3 per-line unit - STAGE 5 extracted).

        This is the true per-scanline body: affine transform and bitmap render for scanline y.
        Frame-level init (backdrop, VRAM buffer, refx/refy) lives in _render_mode5.

        Args:
            y: Scanline index (0-159)
            snaps: Per-scanline affine snapshots
            fb: Framebuffer
            lo: Layer origin
            sw: Screen width (240)
            sh: Screen height (160)
            bw: Bitmap width (160)
            bh: Bitmap height (128)
            vlen: Length of vram_bytes
            n_snaps: Number of snapshots
            win_active: Whether windows are active
            backdrop_rgb: Backdrop color for this frame
            sx, sy: Current source coordinates (updated per scanline)

        Returns:
            Tuple of (new_sx, new_sy) for the next scanline
        """
        if y < n_snaps and snaps[y] is not None:
            dx, dmx, dy, dmy, _, _, overflow = snaps[y]
        else:
            dx, dmx, dy, dmy, _, _, overflow = self._read_affine_bg2_params()
        row_fb = fb[y]
        row_lo = lo[y]
        x = sx - dx
        y_coord = sy - dy
        self._render_bitmap_affine_bg2(row_fb, row_lo, dx, dy, dmx, dmy, x, y_coord,
                                       win_active, sw, bh, vlen, vram_bytes, backdrop_rgb,
                                       overflow, bw, y)
        # Return updated coordinates for next scanline
        return sx + dmx, sy + dmy
    def _blending_enabled(self) -> bool:
        return (self.bldcnt & 0x3FFF) != 0

    def _apply_blending_to_framebuffer(self):
        blend_mode = (self.bldcnt >> 6) & 0x3
        
        if blend_mode == 1:  # Special effect: alpha blend between 1st and 2nd targets
            eva = min(self.bldalpha_eva, 16)
            evb = min(self.bldalpha_evb, 16)
            if eva > 0 or evb > 0:
                # BLDCNT bits 0-5: 1st target (BG0=bit0, BG1=bit1, BG2=bit2, BG3=bit3, OBJ=bit4, BD=bit5)
                # BLDCNT bits 8-13: 2nd target (same mapping)
                first_target_mask = self.bldcnt & 0x3F
                second_target_mask = (self.bldcnt >> 8) & 0x3F
                
                # Read backdrop color for BD (bit 5 of each mask) from palette entry 0
                try:
                    backdrop_color_val = self.memory.read_u16(0x05000000)
                    bg_backdrop_r = _c5to8((backdrop_color_val >> 0) & 0x1F)
                    bg_backdrop_g = _c5to8((backdrop_color_val >> 5) & 0x1F)
                    bg_backdrop_b = _c5to8((backdrop_color_val >> 10) & 0x1F)
                except (IndexError, KeyError, ValueError) as e:
                    if _DEBUG_PPU:
                        raise RuntimeError(f"PPU error at blend backdrop read: {e}") from e
                    bg_backdrop_r, bg_backdrop_g, bg_backdrop_b = 0, 0, 0
                if second_target_mask & (1 << 5):  # BD is 2nd target
                    pass  # backdrop already read above
                
                for y in range(self.screen_height):
                    for x in range(self.screen_width):
                        source_layer = self.layer_origin[y][x]
                        r, g, b = self.framebuffer[y][x]
                        
                        # Check if this pixel's source layer is in 1st target
                        if (first_target_mask >> source_layer) & 1:
                            # Find 2nd target pixel color
                            second_r, second_g, second_b = bg_backdrop_r, bg_backdrop_g, bg_backdrop_b
                            
                            # Check if 2nd target includes backdrop (BD)
                            if (second_target_mask >> 5) & 1:
                                second_r, second_g, second_b = bg_backdrop_r, bg_backdrop_g, bg_backdrop_b
                            else:
                                # Look for 2nd target layer at this position
                                stf_color = self.second_target_framebuffer[y][x]
                                stf_layer = self.second_target_layer[y][x]
                                if stf_color is not None and ((second_target_mask >> stf_layer) & 1):
                                    second_r, second_g, second_b = stf_color
                            
                            # Apply blend formula: result = (pixel * eva + second_target * evb) / 16
                            r = (r * eva + second_r * evb) // 16
                            g = (g * eva + second_g * evb) // 16
                            b = (b * eva + second_b * evb) // 16
                        
                        self.framebuffer[y][x] = (r, g, b)
        elif blend_mode == 2 or blend_mode == 3:  # Brightness up (2) / down (3)
            first_target_mask = self.bldcnt & 0x3F
            if first_target_mask == 0:
                return
            evy = min(self.bldy, 16)
            if evy == 0:
                return
            factor = evy / 16.0
            for y in range(self.screen_height):
                row = self.framebuffer[y]
                origin_row = self.layer_origin[y]
                for x in range(self.screen_width):
                    source_layer = origin_row[x]
                    if not ((first_target_mask >> source_layer) & 1):
                        continue
                    r, g, b = row[x]
                    if blend_mode == 2:
                        r = min(int(r + (255 - r) * factor), 255)
                        g = min(int(g + (255 - g) * factor), 255)
                        b = min(int(b + (255 - b) * factor), 255)
                    else:
                        r = int(r * (1.0 - factor))
                        g = int(g * (1.0 - factor))
                        b = int(b * (1.0 - factor))
                    row[x] = (r, g, b)

    def save_screenshot(self, path: str):
        """Save current framebuffer as screenshot"""
        try:
            import PIL.Image

            img = PIL.Image.new("RGB", (self.screen_width, self.screen_height))
            pixels = img.load()
            for y in range(self.screen_height):
                for x in range(self.screen_width):
                    r, g, b = self.framebuffer[y][x]
                    pixels[x, y] = (r, g, b)
            img.save(path)
        except ImportError:
            # Fallback if PIL not available - create PPM file
            with open(path.replace(".png", ".ppm"), "wb") as f:
                f.write(f"P6 {self.screen_width} {self.screen_height} 255\n".encode())
                for y in range(self.screen_height):
                    for x in range(self.screen_width):
                        r, g, b = self.framebuffer[y][x]
                        f.write(bytes([r, g, b]))

    def _is_affine_sprite(self, attr1: int) -> bool:
        """Check if sprite uses affine transformation (attr1 bit 11)"""
        return bool((attr1 >> 11) & 1)

    def _get_sprite_affine_params(self, attr1: int) -> Tuple[int, int, int, int, int, int]:
        """Get affine parameters for sprite from OAM affine parameter table.
        
        attr1 bits 8-10 store the affine parameter table index (0-31).
        Each entry in the table is 8 bytes: PA, PB, PC, PD (16-bit each).
        """
        affine_index = (attr1 >> 8) & 0x1F
        affine_base = 0x07000020 + (affine_index * 8)
        pa = self.memory.read_u16(affine_base + 0)
        pb = self.memory.read_u16(affine_base + 2)
        pc = self.memory.read_u16(affine_base + 4)
        pd = self.memory.read_u16(affine_base + 6)
        center_x = 0
        center_y = 0
        return pa, pb, pc, pd, center_x, center_y

    def _apply_affine_transform_sprite(
        self, x: int, y: int, pa: int, pb: int, pc: int, pd: int, center_x: int, center_y: int
    ) -> Tuple[int, int]:
        """Apply affine transform using s1.7.8 fixed-point parameters."""
        pa_float = self._s178_to_float(pa)
        pb_float = self._s178_to_float(pb)
        pc_float = self._s178_to_float(pc)
        pd_float = self._s178_to_float(pd)
        new_x = pa_float * (x - center_x) + pb_float * (y - center_y) + center_x
        new_y = pc_float * (x - center_x) + pd_float * (y - center_y) + center_y
        return int(new_x), int(new_y)

    def _render_sprite_line(
        self,
        sprite_x: int,
        sprite_y: int,
        line: int,
        width: int,
        height: int,
        attr0: int,
        attr1: int,
    ) -> List[Tuple[int, int, int]]:
        colors = []

        if self._is_affine_sprite(attr1):
            pa, pb, pc, pd, _, _ = self._get_sprite_affine_params(attr1)
            sprite_width = ((attr1 >> 8) & 0x3) * 8 + 8 if width > 8 else 8
            
            # Check double-size flag (attr0 bit 8)
            double_size = bool(attr0 & 0x100)
            if double_size:
                # Double the bounding box dimensions
                sprite_width *= 2
                height *= 2
            
            center_x = sprite_width // 2
            center_y = height // 2

            local_line = line - sprite_y
            for px in range(width):
                local_x = px
                src_x, src_y = self._apply_affine_transform_sprite(
                    local_x, local_line, pa, pb, pc, pd, center_x, center_y
                )

                if 0 <= src_x < sprite_width and 0 <= src_y < height:
                    vram_addr = 0x06014000 + (src_y * sprite_width + src_x) * 2
                    try:
                        color_val = self.memory.read_u16(vram_addr)
                        r = _c5to8((color_val >> 0) & 0x1F)
                        g = _c5to8((color_val >> 5) & 0x1F)
                        b = _c5to8((color_val >> 10) & 0x1F)
                        if color_val & 0x8000:
                            colors.append((r, g, b))
                        else:
                            colors.append(None)
                    except (IndexError, KeyError, ValueError) as e:
                        if _DEBUG_PPU:
                            raise RuntimeError(f"PPU error at sprite 16bpp color read x={src_x} y={src_y}: {e}") from e
                        colors.append(None)
                else:
                    colors.append(None)
        else:
            # Check flip flags for normal (non-affine) sprites
            hflip = bool(attr1 & 0x0800)  # bit 12
            vflip = bool(attr1 & 0x1000)  # bit 13
            
            for px in range(width):
                if sprite_x + px < 0 or sprite_x + px >= self.screen_width:
                    colors.append(None)
                    continue
                if line < 0 or line >= self.screen_height:
                    colors.append(None)
                    continue
                
                # Apply horizontal flip
                src_px = width - 1 - px if hflip else px
                
                # Apply vertical flip
                src_line = height - 1 - (line - sprite_y) if vflip else (line - sprite_y)
                
                vram_addr = 0x06014000 + (src_line * width + src_px) * 2
                try:
                    color_val = self.memory.read_u16(vram_addr)
                    if color_val & 0x8000:
                        r = _c5to8((color_val >> 0) & 0x1F)
                        g = _c5to8((color_val >> 5) & 0x1F)
                        b = _c5to8((color_val >> 10) & 0x1F)
                        colors.append((r, g, b))
                    else:
                        colors.append(None)
                except (IndexError, KeyError, ValueError) as e:
                    if _DEBUG_PPU:
                        raise RuntimeError(f"PPU error at sprite 16bpp color read x={src_px} line={src_line}: {e}") from e
                    colors.append(None)

        return colors
