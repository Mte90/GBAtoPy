# GBAtoPy Python Runtime Architecture

> **Target Audience**: AI agents contributing to GBAtoPy code generation
>
> **Purpose**: Document the runtime architecture to prevent common mistakes in code generation and debugging
>
> **Related**: For the five core transpilation patterns (interpreter fallback, dispatch table, hotspot tracking, differential execution, code/data separation), see [`docs/design/transpilation-patterns.md`](design/transpilation-patterns.md) — the authoritative description of the current architecture.

---

## Runtime Invariants (DO NOT VIOLATE)

Established after multi-session debugging. Violating reintroduces solved bugs.

1. **Fallback interpreter = pure CPU executor.** `_interp_fallback` in `pipeline_cmd.rs` executes CPU instructions only — NEVER calls `step_scanline()`. Violating causes DMA double-stepping.
   **Codegen:** the fallback interpreter budget for IWRAM code must NOT exceed `instr_per_scanline` — a large budget (e.g., 100000) blocks VBlank IRQ delivery by running too long without returning to the main loop.
2. **Main loop is instruction-counted.** PPU advances one scanline per `instr_per_scanline` CPU instructions.
   **Codegen:** the dispatch loop template must use the same per-scanline budget for IWRAM code as for ROM code. No special-casing IWRAM with a larger budget.
3. **No step_scanline in memory reads.** `read_u16`/`read_u32`/`read_u64` must NEVER call `step_scanline()`.
4. **HBlank/VBlank DMA = full-count burst on first trigger.** `hblank_fire()` and `vblank_fire()` call `_do_transfer()`, NOT `_do_transfer_single()`.
5. **Per-scanline affine snapshots.** `step_scanline(capture_snapshot=True)` captures BG2PA/PB/PC/PD/X/Y BEFORE DMA fires. Fallback interpreter calls `step_scanline(capture_snapshot=False)`.
6. **All memory regions must be zero-initialized at construction.** `memory.py` must use `[0] * SIZE` for VRAM, Palette RAM, OAM, IWRAM, EWRAM. Debug patterns like `[(i%256) for i in range(SIZE)]` left in production cause uninitialized tiles to decode to non-zero palette indices → black screens.
   **Codegen:** must NOT emit pre-loading code that writes ROM-extracted data into VRAM/palette at init. The asset extractor's `is_valid_4bpp_tile` heuristic is too loose (accepts ARM code as tiles) — do not trust it. VRAM/palette start zeroed on real hardware.
7. **All instruction/SWI dispatch tables must be single-source.** Two SWI dispatchers existed (cpu.py:_arm_swi with 4 handlers, arm7tdmi.py:swi_handler with 32). The fast-path CPU silently dropped CpuSet/CpuFastSet. There must be ONE dispatch table for SWI instructions, shared by both the fast-path and fallback interpreters.
8. **PPU `forced_blank` must track DISPCNT bit 7 live.** `ppu.py` maintains `self.forced_blank` as the authoritative field; code that reads `self.dispcnt & 0x0080` uses a stale cached value (initialized to 0x0480 and never updated). This caused a GLOBAL white-screen regression — every ROM rendered blank. All forced-blank checks must read `self.forced_blank`, not `self.dispcnt`.
9. **IRQ entry LR must include the T bit, and all PC-writing codegen paths must mask bit 0.** On ARM, bit 0 of a PC value is the Thumb (T) state flag. The IRQ entry LR must be `((registers[15] + 4) & 0xFFFFFFFF) | (1 if cpsr['t'] else 0)` so that `BX LR` restores the correct mode. Every codegen path that writes `registers[15]` from a memory load — LDM {PC}^ (exception return with S bit), LDM {PC} (ARM mode, no S bit), Thumb POP {PC}, shifted-register MOV PC — must mask with `& 0xFFFFFFFE` to strip the T bit before writing PC. Without this, exception returns produce odd PC addresses, crashing with IndexError. The audit script `scripts/audit_pc_masking.py` verifies all codegen paths are masked.
   **Per-instruction IRQ return check:** `_deliver_irq` uses a lazy return mechanism — CPSR, mode, and R0-R3/R12 are restored only at scanline boundaries. When an IRQ handler runs as dispatched code and does `BX LR`, the next dispatch iteration runs with IRQ mode + handler's garbage registers. The transpiled dispatch loop must check `_irq_return_pc` after every instruction (after `func(registers, cpsr)`, after `_interp_fallback` returns, and in the ROM fallback path). The check is a no-op when `_irq_return_pc is None` (outside IRQ handling), so overhead is zero outside IRQ handling. All three execution paths must have this check: (a) dispatch table path (ROM handlers), (b) non-ROM fallback path (IWRAM handlers), (c) ROM fallback path. This fix eliminated all 11 timeouts and fixed irq_delay (+9 PASS in the full L3 sweep).

---

## 1. Memory Management

### 1.1 Memory Map Overview

The GBA memory map is implemented in `memory.py` with the following regions:

| Region | Start | End | Size | Purpose |
|--------|-------|-----|------|---------|
| BIOS | 0x00000000 | 0x00003FFF | 16KB | Boot code (read-only) |
| EWRAM | 0x02000000 | 0x0203FFFF | 256KB | External work RAM |
| IWRAM | 0x03000000 | 0x03007FFF | 32KB | Internal work RAM |
| IO | 0x04000000 | 0x040003FF | 1KB | Memory-mapped I/O registers |
| Palette | 0x05000000 | 0x050003FF | 1KB | Color palette RAM |
| VRAM | 0x06000000 | 0x06017FFF | 96KB | Video RAM |
| OAM | 0x07000000 | 0x070003FF | 1KB | Object attribute memory |
| ROM | 0x08000000 | 0x09FFFFFF | 32MB | Game ROM |
| SRAM | 0x0E000000 | 0x0E00FFFF | 64KB | Save RAM |

### 1.2 Address Mapping: `_map_address()`

The `_map_address()` function converts **relative addresses** (used by some test ROMs) to **absolute GBA addresses**.

**Why relative addresses exist**: Some ROMs (like `stripes.gba`) use relative addressing where:
- `0x00000-0x0FFFF` → MMIO (relative to 0x04000000)
- `0x10000-0x37FFF` → VRAM (relative to 0x06000000)
- `0x40000-0x403FF` → Palette (relative to 0x05000000)
- `0x60000-0x603FF` → OAM (relative to 0x07000000)

**Implementation** (lines 320-360 in memory.py):
```python
def _map_address(self, addr: int) -> int:
    # Handle relative addresses used by some test ROMs
    if 0x00000 <= addr <= 0x0FFFF:
        return ((addr - 0x00000) & 0x03FF) | 0x04000000  # MMIO
    
    if 0x10000 <= addr <= 0x37FFF:
        return ((addr - 0x10000) & 0x17FFF) | 0x06000000  # VRAM
    
    if 0x40000 <= addr <= 0x403FF:
        return ((addr - 0x40000) & 0x03FF) | 0x05000000  # Palette
    
    if 0x60000 <= addr <= 0x603FF:
        return ((addr - 0x60000) & 0x03FF) | 0x07000000  # OAM
    
    # Absolute address handling for all other regions
    if 0x00000000 <= addr <= 0x01FFFFFF:
        return addr & 0x00003FFF  # BIOS
    
    if 0x02000000 <= addr <= 0x02FFFFFF:
        return (addr & 0x0003FFFF) | 0x02000000  # EWRAM
    
    if 0x03000000 <= addr <= 0x03FFFFFF:
        return (addr & 0x00007FFF) | 0x03000000  # IWRAM
    
    if 0x04000000 <= addr <= 0x04FFFFFF:
        return (addr & 0x000003FF) | 0x04000000  # IO
    
    if 0x05000000 <= addr <= 0x05FFFFFF:
        return (addr & 0x000003FF) | 0x05000000  # Palette
    
    if 0x06000000 <= addr <= 0x06FFFFFF:
        return (addr & 0x00017FFF) | 0x06000000  # VRAM
    
    if 0x07000000 <= addr <= 0x07FFFFFF:
        return (addr & 0x000003FF) | 0x07000000  # OAM
    
    return addr  # ROM, SRAM, etc.
```

### 1.3 CRITICAL BUG PATTERN: Double Address Mapping

**The Bug**:
```python
# ❌ WRONG - Double mapping causes incorrect addresses
def write_u32(self, addr: int, value: int):
    addr = self._map_address(addr)  # First mapping
    self.write_u8(addr, value & 0xFF)  # write_u8 calls _map_address AGAIN!
```

**The Fix** (lines 483-548 in memory.py):
```python
def write_u8(self, addr: int, value: int):
    addr &= 0xFFFFFFFF
    value &= 0xFF
    # Note: write_u8 is called from write_u32/write_u16 AFTER _map_address
    # so we don't map again - the address is already absolute
    # Only map if this is a direct call (not from write_u32/write_u16)
    # We detect this by checking if addr is already in an absolute region
    if not (0x04000000 <= addr <= 0x07FFFFFF):
        addr = self._map_address(addr)
    
    # ... rest of implementation
```

**Why this works**:
- `write_u32()` and `write_u16()` call `_map_address()` first, then call `write_u8()`
- `write_u8()` detects if the address is already in the absolute range (0x04000000-0x07FFFFFF)
- If already absolute, it skips the second mapping
- If relative (0x00000-0x0FFFF), it performs the mapping

**Impact**: This bug causes writes to go to wrong memory regions, breaking game logic.

### 1.4 Read/Write Methods

| Method | Size | Mapping | Notes |
|--------|------|---------|-------|
| `read_u8(addr)` | 8-bit | Yes | Calls `_map_address()` internally; NO scanline advancement |
| `read_u16(addr)` | 16-bit | Yes | Calls `_map_address()` internally; NO scanline advancement |
| `read_u32(addr)` | 32-bit | Yes | Calls `_map_address()` internally; NO scanline advancement |
| `write_u8(addr, value)` | 8-bit | Conditional | Skips mapping if already absolute; NO scanline advancement |
| `write_u16(addr, value)` | 16-bit | Yes | Calls `_map_address()` internally; NO scanline advancement |
| `write_u32(addr, value)` | 32-bit | Yes | Calls `_map_address()` internally; NO scanline advancement |

**Key Insight**: All read/write methods call `_map_address()` internally. The "conditional mapping" in `write_u8()` is a workaround for the double-mapping issue when called from `write_u16()`/`write_u32()`.

**⚠️ CRITICAL**: Memory read/write methods do NOT advance the PPU scanline. Scanline advancement is owned exclusively by the main loop (see Section 2.5). This ensures that memory accesses during HBlank/VBlank do not interfere with PPU timing.

---

## 2. PPU Scanline & DMA Architecture

### 2.1 Per-Scanline Affine Parameter Snapshots

Affine background parameters (BG2PA, BG2PB, BG2PC, BG2PD, BG2X, BG2Y) are captured into a snapshot array at the start of each scanline, BEFORE HBlank DMA fires.

**Implementation**:

- `_bg2_affine_snapshots`: Array of 160 elements (one per scanline), each storing a 6-tuple of affine parameters.
- `step_scanline(capture_snapshot=True)`: Captures current affine register values into `self._bg2_affine_snapshots[self.vcount]` before rendering.
- The main loop passes `capture_snapshot=True`; the fallback interpreter passes `False`.

**Why this matters**: HBlank DMA can update affine parameters during the HBlank period. By capturing snapshots BEFORE DMA fires, we ensure that the correct parameter set is used for rendering each scanline.

**Rendering fallback**:

- `_render_mode3/4/5` read affine parameters from `self._bg2_affine_snapshots[y]`.
- If the snapshot is `None` (e.g., when called from fallback interpreter), falls back to reading live registers.

### 2.1.1 BG2 vs BG3 Affine Parameter Sources

**Dual source of truth** (see issue #7734):

- **BG2 affine parameters**: Read from `self.memory._affine_params` — a byte buffer initialized to identity values at construction time. This is the authoritative source for BG2 affine transforms.

- **BG3 affine parameters**: Read from MMIO registers `io[0x30-0x0400003F]` (BG3PA, BG3PB, BG3PC, BG3PD, BG3X, BG3Y). These registers are now initialized to identity values at construction in `memory.py`:
  - `io[0x30-0x33]` (BG3PA, BG3PB): Set to `0x0100, 0x0000, 0x0000, 0x0100` (identity matrix)
  - `io[0x34-0x37]` (BG3PC, BG3PD): Set to `0x0100, 0x0000, 0x0000, 0x0100` (identity matrix)
  - `io[0x38-0x3B]` (BG3X, BG3Y): Set to `0x0000, 0x0000` (origin)

**Previous bug**: MMIO region was zero-initialized, causing Mode 2 BG3 to map every pixel to texture coordinate (0,0) → solid color output. The fix (commit 9fa068a) initializes affine parameters to identity, matching mGBA's reset behavior (`io.c:287-290`).

**mGBA reference**: On reset, mGBA initializes both BG2 and BG3 affine registers to identity matrices, ensuring affine backgrounds render with no transformation by default.
### 2.2 Fallback Interpreter Contract

The fallback interpreter (`_interp_fallback` in `pipeline_cmd.rs`) is a PURE CPU executor with strict boundaries:

**What it DOES**:
- Executes CPU instructions (ARM/Thumb)
- Handles branch targets not in the dispatch table
- Delivers VBlank IRQ before breaking on VBlank detection

**What it does NOT DO**:
- NEVER calls `step_scanline()`
- NEVER advances PPU scanlines
- NEVER handles DMA transfers

**Why**: PPU timing is owned exclusively by the main loop. The fallback interpreter exists only to execute CPU instructions that cannot be dispatched via the generated code path.

### 2.3 Instruction-Counted Main Loop

The main loop synchronizes CPU execution with PPU timing using instruction counting:

**Algorithm**:

1. Track CPU instructions executed since last scanline advance
2. When `instr_count >= instr_per_scanline`:
   - Call `step_scanline(capture_snapshot=True)`
   - Reset instruction counter
3. Continue until VBlank IRQ or frame complete

**instr_per_scanline calculation**: `(gba_hz / 60) // 228` — approximately 1227 instructions per scanline (16789800 / 60 // 228 = 1227). A previous `// 2` halving (yielding 613) caused VBlank IRQ wake failures and 7-frame timing divergence in cascade7 (hash routine ran at F2 instead of F9). The halving has been removed.

**Key properties**:

- `step_scanline()` is called ONLY from the main loop, never from memory reads or the fallback interpreter.
- PPU timing is proportional to actual CPU execution, not loop iterations.
- This ensures accurate synchronization between CPU and PPU.

### 2.4 DMA Full-Count Burst Semantics

HBlank and VBlank DMA transfers follow full-count burst-on-trigger semantics:

**Implementation**:

- `_do_transfer()`: Transfers the entire `count` in one burst (used by HBlank/VBlank/manual DMA).
- `_do_transfer_single()`: Transfers exactly ONE unit per call (unused by HBlank/VBlank path; retained for other internal uses).
- `hblank_fire()` and `vblank_fire()` call `_do_transfer()` once per trigger.

**Repeat flag behavior**:

- The Repeat flag controls count reload, NOT per-trigger transfer size.
- On each HBlank/VBlank trigger, the full `count` is transferred in one burst (~2 cycles per unit).
- If Repeat is set, the count is reloaded after the burst; otherwise, DMA is disabled.

**VBlank gating**: `step_scanline()` fires `hblank_fire()` only when `vcount < 160` (visible scanlines), matching mGBA `video.c:217`. Firing during VBlank consumes source values that belong to the next frame's visible lines, shifting per-scanline gradients (bgpd) by ~50 scanlines.

**Why this matters**: This matches mGBA's `GBADMAService` behavior. The old per-unit-per-trigger model caused bgpd's gradient to render with a ~128-scanline period instead of the correct ~52-scanline period (verified pixel-perfect, 0.0% diff).

### 2.5 Known Limitation: DMA Transfer Duration Not Simulated

> **⚠️ SUPERSEDED**: This section describes a limitation that has been resolved. See [`docs/research/sub-scanline-dma.md`](sub-scanline-dma.md) for the correct DMA timing model:
> - DMA is **full-burst** (all units transferred in one HBlank trigger), not progressive
> - DMA is **one-shot / DstFixed** for mode2.gba, not cycle-accurate simulation required
> - The transpiler's instant-burst model is correct for the verified use case

> **Root cause for affected ROMs**: See [`docs/reference/test-roms.md#mode2gba`](docs/reference/test-roms.md#mode2gba) for the current status and root cause.
---

## 3. Code Generation Pipeline

The transpiler uses a **3-stage pipeline**:

```
Stage 1: Disassembly
  ↓
Stage 2: Asset Extraction
  ↓
Stage 3: Python Code Generation
```

### 3.1 Stage 1: Disassembly

**Location**: `gbatopy_disasm` crate (separate from codegen)

**What it does**:
- Decodes ARM/Thumb instructions from ROM bytes
- Tracks ARM/Thumb mode via `ModeTracker`
- Builds control flow graph (CFG) for branch target analysis
- Identifies reachable addresses for large ROMs

**Output**: `Vec<DecodedInstruction>` with:
- `address`: PC address (0x08000000-based)
- `opcode`: Instruction mnemonic (e.g., "ADD", "LDR", "BEQ")
- `operands`: List of operand types (Register, Immediate, MemoryAddress)
- `width`: Instruction size (2 for Thumb, 4 for ARM)

### 3.2 Stage 2: Asset Extraction

**Location**: `asset_extractor` module

**What it extracts**:
- **Palette data**: 16-bit RGB555 colors (up to 256 colors)
- **Tile data**: 4BPP/8BPP tile graphics (32 bytes per 4BPP tile, 64 bytes per 8BPP tile)
- **Tilemap data**: 16-bit tile indices with palette/priority/flip flags
- **Wave data**: Audio samples for APU Channel 3
- **Sample metadata**: (start_addr, length, format) tuples

**Output**: `Assets` struct with embedded bytearray data

### 3.3 Stage 3: Python Code Generation

**Location**: `pipeline_cmd.rs` (main entry point)

**What it generates**:

1. **Runtime embedding** (lines 279-345):
   - Embeds all runtime modules (memory.py, ppu.py, arm7tdmi.py, bios.py, etc.)
   - Strips relative imports (`.`, `from gba_runtime`)
   - Minifies by removing blank lines

2. **ROM data loading** (lines 616-624):
   ```python
   def load_rom_data():
       with open('rom_name.bin', 'rb') as f:
           return bytearray(f.read())
   ROM_DATA = load_rom_data()
   ```

3. **Asset embedding** (lines 627-713):
   - `WAVE_DATA`: Audio samples
   - `bg0_tilemap`: Background tilemap
   - `tile_data`: Tile graphics
   - `palette_data`: Color palette
   - `SAMPLES`: Sample metadata

4. **Basic block generation** (lines 477-869):
   - Groups sequential instructions into basic blocks
   - Branch targets start new blocks
   - Branch instructions terminate their block
   - Generates `func_{address}()` for each block

5. **Dispatch table** (lines 874-886):
   ```python
   dispatch_table = {
       0x0000000: func_08000000,
       0x0000001: func_08000004,
       # ... sparse mapping
   }
   ```

6. **Game loop** (lines 889-1080):
    - Counts CPU instructions executed
    - Advances PPU by one scanline per `instr_per_scanline` instructions
    - Calls `step_scanline(capture_snapshot=True)` to capture affine parameters and render
    - Handles pygame events
    - Manages frame timing
    - Supports headless mode and screenshots

### 3.4 Basic Block Merging

**Algorithm** (lines 527-599 in pipeline_cmd.rs):

1. **Pass 1**: Collect all branch targets from branch instructions (B, BEQ, BNE, etc.)
2. **Pass 2**: Group instructions into blocks:
   - Branch targets start new blocks
   - Branch instructions terminate their block
   - Non-sequential addresses start new blocks
   - Sequential instructions merge into same block

**Example**:
```
0x08000000: ADD r0, r1, r2    \
0x08000004: ADD r0, r0, r3     }→ Block 1 (0x08000000)
0x08000008: BNE 0x08000020   /
0x0800000C: ADD r1, r2, r3    \
0x08000010: LDR r0, [r1]      }→ Block 2 (0x0800000C)
0x08000014: ADD r0, r0, r4   /
0x08000020: STR r0, [r2]      }→ Block 3 (0x08000020)
```

**Benefits**:
- Reduces function call overhead
- Improves execution speed (52-80% code size reduction)
- Better JIT compilation opportunities

**⚠️ CRITICAL BUG: NOP Block Detection**

The pipeline marks blocks as "NOP" if they only contain PC advances and comments. This is WRONG for initialization code that sets up registers before loops.

**Symptom**: Code jumps over initialization, loops execute with wrong register values (e.g., R0=0 instead of expected value)

**Check**: Search dispatch table for missing addresses:
```python
# In generated Python, check if addresses between branch source and target exist
grep -n "0x000003E" rom.py  # Should find func_080000F8
```

**Fix**: In `pipeline_cmd.rs`, the NOP detection logic (lines 841-869) must be updated to NOT mark blocks as NOP if they contain register initialization instructions.

**Workaround**: Manually add missing functions to dispatch table in generated Python.

---

## 4. MMIO Register Handling

### 4.1 MMIO Register Map

| Range | Purpose | Key Registers |
|-------|---------|---------------|
| 0x04000000-0x0400005F | PPU | DISPCNT, BG0CNT, BG1CNT, BG2CNT, BG3CNT |
| 0x04000060-0x040000A5 | APU | SOUNDCNT_L, SOUNDCNT_H, SOUNDCNT_X, SOUNDBIAS, SOUNDSTEP, FIFO_A/B |
| 0x040000B0-0x040000BF | DMA | DMA0SAD, DMA0DAD, DMA0CNT_L, etc. |
| 0x040000B0-0x040000CF | DMA | DMA1-3 registers |
| 0x04000100-0x0400010F | Timers | TM0CNT_L, TM0CNT_H, TM1CNT_L, etc. |
| 0x04000130-0x04000133 | Input | KEYINPUT, KEYCNT |
| 0x04000200-0x04000208 | IRQ | IE, IF, IME |

### 4.2 Dispatch Mechanism

**`_dispatch_hal_write()`** (lines 136-159 in memory.py):

```python
def _dispatch_hal_write(self, addr: int, value: int):
    # PPU registers (0x04000000-0x0400005F)
    if 0x04000000 <= addr <= 0x0400005F:
        if self._ppu:
            self._ppu.write_register(addr, value)
    
    # Window registers (0x04000048-0x0400004F)
    if 0x04000048 <= addr <= 0x0400004F:
        self._handle_window_write(addr, value)
    
    # Affine background registers (0x04000080-0x0400008E)
    if 0x04000080 <= addr <= 0x0400008E:
        self._handle_affine_bg_write(addr, value)
    
    # Sound registers (0x04000060-0x040000A5)
    if 0x04000060 <= addr <= 0x040000A5:
        self._handle_sound_write(addr, value)
    
    # APU registers (0x04000090-0x040000AF)
    if 0x04000090 <= addr <= 0x040000AF:
        if self._apu:
            self._apu.write_register(addr, value)
    
    # DMA registers (0x040000B0-0x040000EF)
    if 0x040000B0 <= addr <= 0x040000EF:
        if self._dma:
            self._handle_dma_write(addr, value)
    
    # Timer registers (0x04000100-0x0400010F)
    if 0x04000100 <= addr <= 0x0400010F:
        if self._timers:
            self._handle_timer_write(addr, value)
    
    # Interrupt registers (0x04000200-0x04000208)
    if 0x04000200 <= addr <= 0x04000208:
        if self._interrupts:
            self._handle_interrupt_write(addr, value)
```

### 4.3 Register Handlers

**DISPCNT (0x04000000)**:
- Controls display mode (bits 0-2)
- Enables background layers (bits 8-13)
- Sets frame buffer mode (bit 7)

**Example**: `DISPCNT = 0x0400` → Mode 1, BG0/BG1 enabled

**Timer Registers** (lines 230-262 in memory.py):
```python
def _handle_timer_write(self, addr: int, value: int):
    timer_idx = (addr - 0x04000100) // 4
    reg_offset = (addr - 0x04000100) % 4
    
    if reg_offset == 0:  # CNT_L: reload value
        self._timers.set_reload(timer_idx, value & 0xFFFF)
    elif reg_offset == 2:  # CNT_H: control register
        self._timers.set_control(timer_idx, value & 0xFFFF)
```

### 4.4 Register Registration

**`register_mmio_write()`** (lines 113-119 in memory.py):
```python
def register_mmio_write(self, offset: int, handler: Callable[[int, int], None]):
    if 0 <= offset < MemoryMap.IO_SIZE:
        self._mmio_write_handlers[offset] = handler
```

**Usage in codegen**: Runtime modules register handlers for their registers:
```python
# In timers.py
memory.register_mmio_write(0x00, timers.handle_timer0_write)
memory.register_mmio_write(0x04, timers.handle_timer1_write)
# ...
```

---

## 5. Common Pitfalls for AI Agents

### 5.1 Never Modify .gba ROM Files

**Rule**: All debugging/fixes must be done in the **generated Python**, not the ROM.

**Why**:
- ROM files are binary blobs that can't be easily modified
- Changes to ROM require re-transpilation
- Python output is human-readable and modifiable

**Correct workflow**:
1. Transpile ROM → Python
2. Run Python and observe bug
3. Patch Python code to fix bug
4. Fix the codegen (Rust) to prevent future occurrences

### 5.2 Address Mapping Gotchas

**Absolute vs Relative Addresses**:
- Most ROMs use absolute addresses (0x06000000 for VRAM)
- Some test ROMs use relative addresses (0x10000 for VRAM)
- `_map_address()` handles both, but codegen must be aware

**Codegen tip**: When generating LDR/STR with immediate offsets:
```python
# ❌ WRONG - doesn't handle relative addresses
memory.write_u32(0x06000000, value)

# ✅ CORRECT - uses register + offset (lets _map_address handle it)
memory.write_u32(r0 + 0, value)
```

### 5.3 Double Mapping Bug

**Symptoms**:
- Writes go to wrong memory regions
- VRAM writes affect OAM or Palette
- MMIO writes affect ROM data

**Fix**: `write_u8()` must check if address is already absolute:
```python
if not (0x04000000 <= addr <= 0x07FFFFFF):
    addr = self._map_address(addr)
```

### 5.4 PC-Relative LDR/STR

**Problem**: PC-relative loads use PC+8 offset (ARM) or PC+4 (Thumb):
```python
# ARM: LDR r0, [PC, #12] → reads from address (PC+8+12)
# Thumb: LDR r0, [PC, #4] → reads from address (PC+4+4)
```

**Codegen handling** (in `load_store.rs`):
- Calculate target address as `PC + offset + instruction_size`
- For ARM: `PC + 8 + offset`
- For Thumb: `PC + 4 + offset`

### 5.5 LDM/STM Parsing Limitations

**Known Issue**: LDM/STM instruction parsing is imperfect.

**Symptoms**:
- Multiple register loads/stores may not work correctly
- Writeback mode may not update base register

**Workaround**: Test with simple LDM/STM cases first. Complex cases may need manual codegen.

### 5.6 CPSR Flag Tracking

**Critical**: All conditional instructions must track CPSR flags.

**Flag bits**:
- N (bit 31): Negative result
- Z (bit 30): Zero result
- C (bit 29): Carry/borrow
- V (bit 28): Overflow

**Codegen tip**: Generate flag updates after every data processing instruction:
```python
# After ADD r0, r1, r2
result = (r1 + r2) & 0xFFFFFFFF
r0 = result
cpsr['n'] = 1 if result & 0x80000000 else 0
cpsr['z'] = 1 if result == 0 else 0
# ... carry, overflow
```

### 5.7 Basic Block Boundaries

**Rule**: Branch instructions always start and terminate their own block.

**Correct**:
```
Block 1: ... → BNE target
Block 2: target: ... (starts new block)
```

**Incorrect**:
```
Block 1: ... → BNE target → next instruction
```

### 5.8 Dispatch Table Indexing

**Formula**: `idx = (pc - 0x08000000) >> 2`

**Why**: Instructions are 4-byte aligned (ARM) or 2-byte (Thumb), but dispatch uses 4-byte slots.

**Example**:
```
PC = 0x08000000 → idx = 0
PC = 0x08000004 → idx = 1
PC = 0x08000008 → idx = 2
```

---

## 6. Runtime Module Reference

### 6.1 Core Modules

| Module | Lines | Purpose |
|--------|-------|---------|
| `memory.py` | 791 | Memory map, read/write, MMIO dispatch |
| `arm7tdmi.py` | 849 | CPU core, instruction execution |
| `cpu.py` | 706 | ARM/Thumb instruction handlers |
| `ppu.py` | 2800+ | Graphics rendering (Modes 0-5) |
| `bios.py` | 500+ | SWI handlers (54 functions) |

### 6.2 Optional Modules

| Module | Enabled by | Purpose |
|--------|------------|---------|
| `apu.py` | `--audio` | Audio processing (4 channels) |
| `dma.py` | `--dma` | DMA controller (4 channels) |
| `timers.py` | `--timers` | Timer units (4 timers) |
| `interrupts.py` | `--irq` | IRQ handling (VBlank, HBlank, etc.) |

### 6.3 Feature Detection

**Auto-detection** (lines 42-127 in pipeline_cmd.rs):
- Scans instructions for MMIO register accesses
- Enables features based on ROM usage
- Can be overridden via CLI flags

---

## 7. Supporting Runtime Modules

### 7.1 ROM Handling — `rom.py`

**Purpose**: Loads and parses GBA ROM files, extracting header information (title, game code, maker code, entry point).

**Key Classes**:
- `ROM`: Represents a loaded ROM image with header parsing
  - `load(path: str) -> None`: Loads a .gba file from disk
  - `get_header() -> dict`: Returns parsed header fields
  - `data` (property): Raw ROM bytes
  - `title` (property): Game title (12 bytes, null-padded)
  - `game_code` (property): 4-character game code
  - `maker_code` (property): 2-character maker code
  - `entry_point` (property): ARM branch instruction address
  - `read_bytes(offset, length) -> bytes`: Read raw ROM bytes

**ROM Header Parsing** (lines 44-66):
- Entry point at offset 0x00 (4 bytes)
- Nintendo logo at 0x04 (156 bytes)
- Title at 0xA0 (12 bytes, ASCII)
- Game code at 0xAC (4 bytes)
- Maker code at 0xB0 (2 bytes)
- ROM size code at 0xB4 (1 byte)

**Integration**: Used by the transpiler CLI to validate ROM files and extract metadata before disassembly. Not embedded in transpiled output.

---

### 7.2 Real-Time Clock — `rtc.py`

**Purpose**: Implements the S-3511A RTC chip used in Pokemon Gold/Silver, Mario Artist, and other GBA games with real-time clock functionality.

**Key Classes**:
- `RTC`: Real-time clock implementation
  - `__init__(memory, state_file="rtc_state.json")`: Initializes with MMIO registration
  - `update_time()`: Updates time based on elapsed real time
  - `get_time_string() -> str`: Returns HH:MM:SS format
  - `get_date_string() -> str`: Returns YYYY-MM-DD format
  - `detect_rtc(rom_data) -> bool`: Auto-detects RTC usage in ROM
  - `create_rtc(memory, rom_data, state_file) -> Optional[RTC]`: Factory function

**RTC Commands** (lines 30-41):
- `0x6E`: Read status register 1
- `0x6A`: Read status register 2
- `0x66`: Read time data (seconds/minutes/hours)
- `0x62`: Read date data (day/month/year)
- `0x80`: Write time data
- `0x82`: Write date data
- `0xA0`: Write status register

**MMIO Registers** (lines 32-38):
- `REG_RTC_SI` (0x04000134): Serial input
- `REG_RTC_SO` (0x04000136): Serial output
- `REG_RTC_SCK` (0x04000138): Serial clock
- `REG_RTC_CS` (0x0400013C): Chip select

**Design Decisions**:
- Uses BCD format for time/date storage (lines 234-258)
- Persists state to JSON file for continuity across runs (lines 404-428)
- Tracks elapsed time via timestamps rather than frame counting (lines 285-300)
- Auto-detection via known game identifiers (lines 439-472)

**Integration**: Registered with memory system via `register_mmio()` (lines 88-99). Called by transpiler when ROM uses RTC hardware.

---

### 7.3 Serial Communication — `serial.py`

**Purpose**: Implements GBA serial communication (SIO) for multiplayer and UART modes.

**Key Classes**:
- `Serial`: Serial I/O controller
  - `write_register(addr, value)`: Write to SIO registers
  - `read_register(addr) -> int`: Read from SIO registers
  - `attach_interrupts(interrupts)`: Connect to interrupt controller
  - `step()`: Advance serial state (called each frame)

**SIO Registers** (lines 2-10):
- `REG_SIOCNT` (0x04000128/0x0400012C): Control register
- `REG_SIODATA8` (0x0400012A): 8-bit data
- `REG_SIOMULTI0-3` (0x04000120-0x04000126): Multiplayer data

**Modes Supported**:
- Mode 0: UART (simple 8-bit transfer)
- Mode 1: Multiplayer (4-player)

**Transfer Semantics**:
- Transfer starts when SIOCNT bit 7 transitions 0→1 (lines 54-63)
- Transfer completes on next `step()` call (lines 98-101)
- IRQ fired if SIOCNT bit 14 enabled (lines 85-93)

**Integration**: Registered with MMIO dispatch in memory system. `attach_interrupts()` connects to `interrupts.py` for serial IRQ callbacks.

---

### 7.4 Save State — `save_state.py`

**Purpose**: Provides complete emulator state serialization/deserialization using JSON format for human readability.

**Key Classes**:
- `SaveState`: Full emulator state persistence
  - `__init__(cpu, memory, ppu, apu, dma, timers, interrupts, input_state)`: Initialize with component references
  - `save(filepath) -> bool`: Save state to JSON file
  - `load(filepath) -> bool`: Load state from JSON file

**State Components Saved** (lines 48-67):
- CPU: registers, CPSR, SPsR, mode, thumb_mode, running, cycles
- Memory: EWRAM, IWRAM, IO, palette, VRAM, OAM, SRAM
- PPU: display controls, BG registers, affine params, windows, framebuffer
- APU: 4 channels, FIFO buffers, wave RAM, master volume
- DMA: 4 channels (src_addr, dst_addr, control, enabled)
- Timers: 4 timers (count, control, reload)
- Interrupts: IE, IF, IME registers, pending flags
- Input: key_input, key_cnt

**Versioning** (line 6): `VERSION = 1` for future compatibility

**Integration**: Used by transpiler output for save/load state functionality. Components must expose serializable attributes.

---

### 7.5 Hook System — `hooks.py`

**Purpose**: Zero-overhead debugging and tracing system for instruction execution, memory access, and frame callbacks.

**Key Classes**:
- `HookManager`: Manages debugging hooks
  - `on_instruction(addr, callback)`: Register instruction execution hook
  - `on_write(addr, callback)`: Register memory write hook
  - `on_read(addr, callback)`: Register memory read hook
  - `on_frame(callback)`: Register frame callback
  - `add_breakpoint(addr)`: Add execution breakpoint
  - `remove_breakpoint(addr)`: Remove breakpoint
  - `enable_step_mode(enabled)`: Single-step execution
  - `check_hooks(pc, event_type)`: Check and execute hooks
  - `has_hooks() -> bool`: Fast check if any hooks registered

**Hook Types** (lines 17-120):
1. **Instruction hooks**: Called with PC when specific address executes
2. **Write hooks**: Called with (addr, value) on memory write
3. **Read hooks**: Called with addr, returns value to use
4. **Frame hooks**: Called with frame number after each render
5. **Breakpoints**: Pause execution at specific PC
6. **Step mode**: Pause after every instruction

**Zero-Overhead Design** (line 33): `_has_any_hooks` flag updated when hooks added/removed, allowing fast-path skip when no hooks registered.

**Integration**: Called from memory read/write paths and main loop. Breakpoints return `True` from `check_hooks()` to halt execution.

---

### 7.6 Exception Types — `exceptions.py`

**Purpose**: Defines custom exception hierarchy for GBA runtime errors.

**Exception Classes** (lines 1-22):
- `GameError`: Base exception for all GBA runtime errors
- `GBARuntimeError`: General runtime error
- `InvalidRom` / `InvalidROMError`: ROM validation failures
- `InvalidAddress`: Invalid memory address access

**Usage Pattern**: Exceptions are raised for recoverable errors (invalid ROM format, out-of-bounds access) rather than crashes. Allows graceful error handling in transpiler and runtime.

**Integration**: Imported by `rom.py` for header validation, `memory.py` for address bounds checking.

---

### 7.7 Numba JIT — `numba.py`

**Purpose**: Optional Numba JIT acceleration for performance-critical code paths.

**Key Functions**:
- `set_numba_enabled(enabled: bool)`: Enable/disable Numba JIT

**Implementation** (lines 1-10):
- Tries to import `numba.njit` and `numba.prange`
- Falls back to `None` if numba not installed
- `_HAS_NUMBA` flag tracks availability
- `_NUMBA_ENABLED` runtime flag controls usage

**Design Decision**: Optional dependency — transpiler output works without numba. When available, can accelerate hot loops (PPU rendering, DMA transfers).

**Integration**: Checked before applying `@njit` decorators in generated code. Disabled by default, enabled via `--numba` CLI flag.

---

### 7.8 Oracle Assets — `oracle_assets.py`

**Purpose**: Runtime asset extraction via oracle trace monitoring — tracks VRAM/OAM/palette writes during execution to extract game assets.

**Key Classes**:
- `OracleAssetTracker`: Asset tracking from runtime traces
  - `track_vram_write(addr, data, size)`: Track VRAM write (tiles, tilemaps, framebuffer)
  - `track_palette_write(addr, data, size)`: Track palette write
  - `track_oam_write(addr, data)`: Track sprite (OAM) write
  - `load_oracle_trace(trace_path)`: Load JSON trace and extract writes
  - `extract_assets_from_trace() -> Dict`: Extract complete asset data
  - `generate_python_assets(output_path, assets)`: Generate Python assets file

**VRAM Regions Tracked** (lines 25-41):
- 0x06000000-0x06003FFF: Tile data (16KB)
- 0x06004000-0x06007FFF: Tile data (16KB)
- 0x06008000-0x0600BFFF: BG0/1 tilemaps
- 0x0600C000-0x0600FFFF: BG2/3 tilemaps
- 0x06010000-0x06017FFF: Framebuffer (bitmap modes)

**Asset Extraction Pipeline**:
1. Load oracle trace JSON with memory write events
2. Categorize writes by region (VRAM, palette, OAM)
3. Extract tiles, palettes, sprites into structured format
4. Generate Python file with embedded asset data

**Integration**: Used with oracle test framework to extract assets from reference execution. Output feeds into transpiler asset embedding.

---

### 7.9 Asset Extraction — `assets.py`

**Purpose**: Static asset extraction from GBA ROMs — decompresses and identifies tiles, palettes, tilemaps, and sprites.

**Key Classes**:
- `AssetType`: Enum for asset types (TILE_4BPP, TILE_8BPP, PALETTE, TILEMAP, SPRITE, COMPRESSED)
- `AssetExtractor`: ROM asset extraction
  - `decompress_lz77(data) -> bytes`: LZ77 decompression (method 0x10)
  - `decompress_huffman(data) -> bytes`: Huffman decompression (method 0x11)
  - `decompress_rle(data) -> bytes`: RLE decompression (method 0x12)
  - `extract_palette(addr, num_colors) -> List[Tuple[int,int,int]]`: Extract 15-bit colors
  - `extract_tile_4bpp(addr, tile_num) -> bytes`: Extract 32-byte 4BPP tile
  - `extract_tile_8bpp(addr, tile_num) -> bytes`: Extract 64-byte 8BPP tile
  - `scan_rom_for_assets(rom_data) -> Dict`: Scan ROM for asset regions
  - `detect_asset_type(data) -> AssetType`: Detect type from raw data
  - `find_palette_in_rom(rom_data) -> Optional[int]`: Locate palette in ROM
  - `load_assets(assets_dir, ppu) -> bool`: Load assets into PPU

**Compression Formats** (lines 21-220):
- **LZ77** (0x10): 24-bit decompressed size, flag bytes with 8-bit runs
- **Huffman** (0x11): 32-bit decompressed size, tree-based decoding
- **RLE** (0x12): 32-bit decompressed size, run-length encoding

**Asset Detection Heuristics** (lines 319-393):
- **Palette**: Valid 15-bit BGR555 colors (bits 15=0, 10-14≤31, 5-9≤31, 0-4≤31)
- **4BPP tiles**: 32-byte chunks, 16-255 unique bytes
- **8BPP tiles**: 64-byte chunks, >32 unique bytes
- **Tilemaps**: 2-byte entries, tile index ≤1023

**Integration**: Used by transpiler during Stage 2 (asset extraction). Embeds extracted assets into generated Python output (lines 627-713 in pipeline_cmd.rs).

---

## 8. Quick Reference

### 8.1 Memory Map (Absolute Addresses)

```
0x00000000-0x00003FFF  BIOS (16KB)
0x02000000-0x0203FFFF  EWRAM (256KB)
0x03000000-0x03007FFF  IWRAM (32KB)
0x04000000-0x040003FF  IO (1KB)
0x05000000-0x050003FF  Palette (1KB)
0x06000000-0x06017FFF  VRAM (96KB)
0x07000000-0x070003FF  OAM (1KB)
0x08000000-0x09FFFFFF  ROM (32MB)
0x0E000000-0x0E00FFFF  SRAM (64KB)
```

### 8.2 Relative Address Mapping

```
0x00000-0x0FFFF  → MMIO (0x04000000)
0x10000-0x37FFF  → VRAM (0x06000000)
0x40000-0x403FF  → Palette (0x05000000)
0x60000-0x603FF  → OAM (0x07000000)
```

### 8.3 Key Functions

| Function | Purpose |
|----------|---------|
| `_map_address(addr)` | Convert relative → absolute |
| `read_u8/16/32(addr)` | Read from memory |
| `write_u8/16/32(addr, value)` | Write to memory |
| `_dispatch_hal_write(addr, value)` | Route MMIO writes |
| `func_map[idx]` | Dispatch to basic block |

---

## Affine Internal Reference-Point Model (F744B Context)

**Source:** TONC ch12 affbg.md:323-330 (GBATEK quote) + F744B fix spec. Reference: `/tmp/gbatopy/toncsly/tonc_affbg.md:323-330` + `/tmp/gbatopy/toncsly/MATERIAL.md`.

**What the hardware does**:

1. Every **vblank**: internal registers ← BGxX/BGyY ("specifying the origin of the first scanline").
2. **After each scanline**: internal registers += (PB, PD).
3. **Write outside vblank**: "does immediately copy the new value to the corresponding internal register" — the new value specifies the origin of the **current** scanline, not the topmost.
4. Edge case: writing BGxY during HBlank "things might not go as expected." (tonc affbg.md:330).

**What our ppu.py does today**:

- `ppu.py:1386-1411`: computes per-pixel directly from `bg2_x/bg2_y` (the live registers) — **no internal stepping**.
- `ppu.py:910-923`: copy-through on write (updates `bg2_x/bg2_y` on register write) — equivalent for the no-auto-step case.
- `ppu.py:656, 2095`: per-scanline HBlank-DMA snapshots (BG2PA/PB/PC/PD/X/Y captured before DMA fires) — partial cover for mid-frame DMA updates.

**The gap**:

- No internal stepping → ROMs that write BG2X once per frame and rely on the auto-step (PB/PD increment per scanline) will **drift**. ROMs that rewrite BG2X via HDMA every line work (our snapshots capture the updated value).
- This is the F744B structural gap: our code re-reads registers per line, but the hardware maintains internal state that auto-steeps.

**Spec for the fix**:

Implement internal registers that:
1. Latch BGxX/BGxY at vblank (`reload_reference_points`-style).
2. Increment by PB/PD after each scanline (`step_reference_points`-style).
3. Copy-through on write (immediate update of current scanline origin).

---

## DMA Fire Sites (Our Model vs TONC Trigger Semantics)

**Source:** Our fire sites: `ppu.py:2149-2160` (hblank_fire, visible-only), `ppu.py:2196` (vblank_fire), `dma.py:517-531` (custom_fire), `dma.py:533-556` (fifo_a/b_empty_fire). TONC trigger model: tonc_dma.md:136-146.

**Our fire sites**:

1. **`hblank_fire`** (`ppu.py:2149-2160`):
   - Fires at line-end (after HBlank period).
   - Visible-only: `hblank_fire()` only when `vcount < 160` (visible scanlines).
   - Calls `_do_transfer()` (full-count burst) — matches tonc "all N copies at trigger."
   - Matches mGBA `video.c:217`.

2. **`vblank_fire`** (`ppu.py:2196`):
   - Fires at vblank start.
   - Calls `_do_transfer()` (full-count burst).

3. **`custom_fire`** (`dma.py:517-531`):
   - Channel 3 special mode.
   - VCOUNT 2-162, 1 unit/event.

4. **`fifo_a/b_empty_fire`** (`dma.py:533-556`):
   - DMA1/2 FIFO refill when empty.
   - TONC special mode (dma.md:104-108): DMA1/2 refill FIFO when empty; DMA3 per-render-line with 2-line delay.

**TONC cross-reference**:

- **Disabled-does-nothing**: "as long as the channel is not enabled (REG_DMAxCNT{1f} is cleared), that channel won't do squat" (tonc_dma.md:136).
- **All-N-at-trigger**: "DMA will do all N copies and then shut itself off" (tonc_dma.md:136).
- **Repeat re-trigger**: "keep doing the copies at the right time until you disable" (tonc_dma.md:136).
- **HDMA visible-only**: "HDMA only occurs on the *visible* HBlanks, not the ones in the VBlank" (tonc_dma.md:400).
- **Startup delay**: tonc "2 cycles before it'll set in"; ours 3-cycle (mGBA-licensed).
- **Per-unit stall**: tonc "DMA ... stops the CPU"; ours 9 cycles/unit (ROM) / 6 (RAM).

**Note:** Our model is a superset of tonc/Sly — we add startup delay, per-unit stall, cross-scanline metering that tonc omits.

---

**Document Version**: 1.2  
**Last Updated**: 2026-11-04  
**Maintained By**: GBAtoPy Core Team

**Changelog**:
- v1.2 (2026-11-04): Added Section 7 documenting 9 supporting runtime modules: rom.py, rtc.py, serial.py, save_state.py, hooks.py, exceptions.py, numba.py, oracle_assets.py, assets.py. Updated version and changelog.
- v1.1 (2026-07-30): Added Section 2 documenting PPU scanline architecture, affine parameter snapshots, fallback interpreter contract, instruction-counted main loop, and DMA single-unit semantics. Updated Section 1.4 to clarify that memory reads/writes do not advance scanlines. Renumbered subsequent sections.
- v1.3 (2026-12-16): Added "Affine Internal Reference-Point Model (F744B Context)" section documenting the vblank latch + per-scanline step semantics; added "DMA Fire Sites" section cross-referencing tonc trigger semantics.

---

## 9. Debugging Checklist

### 9.1 Visual Issues

1. **Check DISPCNT register** (0x04000000):
   - Mode bits (0-2) match expected mode
   - Background enable bits (8-13) set correctly

2. **Verify VRAM writes**:
   - Check `memory.vram` array is being written
   - Verify tile data at correct offsets

3. **Palette verification**:
   - Check `memory.palette` for color data
   - Verify palette index in tilemap

### 9.2 Execution Issues

1. **Check dispatch table**:
   - Is PC in expected range?
   - Is dispatch_table entry present?

2. **Verify CPSR flags**:
   - Are flags being updated after operations?
   - Are condition checks using correct flag values?

3. **Basic block boundaries**:
   - Are branch targets starting new blocks?
   - Are branch instructions terminating blocks?

### 9.3 Memory Issues

1. **Address mapping**:
   - Is address already absolute (0x04000000+)?
   - Is double mapping occurring?

2. **Memory region bounds**:
   - Is address within valid region?
   - Are mirrors handled correctly?

---

