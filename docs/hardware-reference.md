# GBA Hardware Reference

> Single source of truth for GBA hardware specs. Referenced by `AGENTS.md`.

**GBATEK — Authoritative Reference**
- 📚 **[GBATEK GBA Documentation](https://github.com/mgba-emu/gbatek/blob/gh-pages/gba.md)** — The definitive hardware reference for all GBA specifications

**Community Hardware References** (found via [awesome-gbadev](https://github.com/gbadev-org/awesome-gbadev)):
- 📖 **[Tonc](https://coranac.com/tonc/text/toc.htm)** — Comprehensive GBA tutorial by Jasper Vijn. Covers CPU, DMA, tiles, sprites, interrupts, timers, BIOS, audio.
- 📖 **[CowBite Spec](https://www.cs.rit.edu/~tjh8300/commodore/CowBite.htm)** — Hardware register reference by Tom Happ. Detailed MMIO register layout.
- 📖 **[copetti.org GBA Architecture](https://www.copetti.org/writings/consoles/game-boy-advanced/)** — System architecture overview with memory map, GPU pipeline, audio pipeline diagrams.
- 📖 **[stuij APU notes](https://github.com/gbadev-org/awesome-gbadev#sound)** — Audio hardware deep-dive linked from awesome-gbadev. Channel timing, FIFO, DMA sound routing.
- 📖 **[GBATEK GBA Sound](https://github.com/mgba-emu/gbatek/blob/gh-pages/gba.md#sound-controller)** — APU register and channel specifications.

## mGBA as Reference Implementation

**If mGBA renders something correctly, GBAtoPy MUST render the same thing.**

This is a **transpiler**, not an emulator with approximate behavior. The generated Python must produce **pixel-perfect** output matching mGBA.

**Rules:**
1. **Never blame the ROM** — If mGBA shows graphics, the ROM is valid and the transpiler has a bug
2. **Test ROMs may use unconventional patterns** — STRH with post-increment, non-standard tilemap strides, partial tile writes — the runtime must handle ALL valid GBA code
3. **mGBA screenshots are gold standard** — Use `compare_screenshots.py` to verify output, not "does it run without crashing"
4. **Edge cases are not excuses** — If a ROM writes tilemap entries with 4-byte stride instead of 2, the renderer must still read them correctly

## CPU

- ARM7TDMI (ARMv4T)
- ARM mode: 32-bit instructions, ~160 unique opcodes
- Thumb mode: 16-bit instructions, ~60 unique opcodes

## Display

- 240×160 pixels, 60 fps
- Background modes: 0-5 (text, affine, bitmap)
- Frame = 228 scanlines (160 visible + 68 VBlank); VCount wraps at 228

## Sound Registers

| Address   | Name         | R/W | Width | Description                              |
|-----------|--------------|-----|-------|------------------------------------------|
| 0x04000060 | SOUND1CNT_L  | R/W | 16    | Channel 1 sweep                          |
| 0x04000062 | SOUND1CNT_H  | R/W | 16    | Channel 1 duty/length/envelope           |
| 0x04000064 | SOUND1CNT_X  | R/W | 16    | Channel 1 frequency/control              |
| 0x04000068 | SOUND2CNT_L  | R/W | 16    | Channel 2 duty/length/envelope           |
| 0x0400006C | SOUND2CNT_H  | R/W | 16    | Channel 2 frequency/control              |
| 0x04000070 | SOUND3CNT_L  | R/W | 16    | Channel 3 stop/wave select               |
| 0x04000072 | SOUND3CNT_H  | R/W | 16    | Channel 3 length/volume                  |
| 0x04000074 | SOUND3CNT_X  | R/W | 16    | Channel 3 frequency/control              |
| 0x04000078 | SOUND4CNT_L  | R/W | 16    | Channel 4 length/envelope                |
| 0x0400007C | SOUND4CNT_H  | R/W | 16    | Channel 4 frequency/control              |
| 0x04000080 | SOUNDCNT_L   | R/W | 16    | Master volume + ch1-4 output enables (bits 8-15) |
| 0x04000082 | SOUNDCNT_H   | R/W | 16    | FIFO A/B enables (bits 8/12), output ratio (bits 0-1) |
| 0x04000084 | SOUNDCNT_X   | R/W | 16    | Master enable (bit 7), ch1-4 active status (bits 0-3, read-only) |
| 0x04000088 | SOUNDBIAS    | R/W | 16    | Sound bias / volume control              |
| 0x0400008A | SOUNDSTEP    | R/W | 16    | PWM step (undocumented)                  |
| 0x04000090 | WAVE_RAM     | R/W | 2x32  | Wave pattern RAM (8 entries)             |
| 0x040000A0 | FIFO_A       | W   | 32    | Channel A FIFO                           |
| 0x040000A4 | FIFO_B       | W   | 32    | Channel B FIFO                           |

## PPU Rendering Modes

- Mode 0: 4BPP text tiles — VERIFIED (shades, hello, helloWorld, hello_world)
- Mode 1: affine BG2 + text BG0/1 — implemented, 5 unit tests pass, no visual golden
- Mode 2: affine BG2/3 — renders; 23.75% pixel diff vs golden = MARGINAL. (The earlier "all-black screen / INCONCLUSIVE" was the state before the HBlank-DMA split and render-ordering fixes; F369 is closed.)
- Mode 3: 16-bit bitmap — VERIFIED (stripes, mode3, bgx)
- Mode 4: 8BPP bitmap — VERIFIED (mode4)
- Mode 5: 160x128 bitmap — implemented (not verified)
- Windows, blend, mosaic: implemented and verified

### Mode 2 VRAM Layout

With `BG2CNT` char base block (bits 3-2) = 0 and screen base block (bits 12-8) = 1:

| Region | VRAM Offset | Contents |
|--------|-------------|----------|
| 0x06000000 | 0x0000 | Tile data (char block 0) |
| 0x06000800 | 0x0800 | Tilemap (screen block 1) |
| 0x06001000 | 0x1000 | Tilemap (screen block 2) |

When debugging Mode 2 rendering, probe the **tilemap** at `VRAM[screen_block × 0x800]`, not the tile data at `VRAM[0]`. The tilemap entry at the sampled texel coordinate determines which palette index is rendered. With zero affine (BG2PA=BG2PB=BG2PC=BG2PD=0), all pixels sample texel (0,0), so the tilemap entry at offset 0x800 determines the entire screen color.

## Memory Map

| Region | Start | End | Size | Notes |
|--------|-------|-----|------|-------|
| BIOS ROM | 0x00000000 | 0x00003FFF | 16KB | |
| EWRAM | 0x02000000 | 0x0203FFFF | 256KB | |
| IWRAM | 0x03000000 | 0x03007FFF | 32KB | |
| MMIO | 0x04000000 | 0x040003FF | 1KB | Registers |
| Palette RAM | 0x05000000 | 0x050003FF | 1KB | |
| VRAM | 0x06000000 | 0x06017FFF | 96KB | |
| OAM | 0x07000000 | 0x070003FF | 1KB | Object attribute memory |
| Game Pak ROM | 0x08000000 | 0x09FFFFFF | 32MB | |
| Game Pak ROM WS1 | 0x0A000000 | 0x0BFFFFFF | 32MB | Wait state 1 |
| SRAM | 0x0E000000 | 0x0E00FFFF | 64KB | Save RAM |

## Address Mapping Constraint

- MUST handle both absolute addresses (e.g., `0x06000000`) and relative addresses correctly
- Memory regions include mirrors and aliases — verify correct mapping for all accesses
- See `docs/runtime-architecture.md` § "Address Mapping: `_map_address()`" for implementation details

## BIOS SWI Handlers

### VBlankIntrWait (SWI 0x05)

The mGBA HLE BIOS VBlankIntrWait handler at 0x01C4 performs:
1. If `checkFlag == 1`: reads IF, clears VBlank bit (IF.0), writes back, HALT
2. Writes IME=0 (to 0x04000208)
3. Polls IF for VBlank bit
4. If set: clear IF, write IME=1, return
5. If not set: HALT, loop to step 3

**Does NOT set:**
- IE.0 (Interrupt Enable bit 0 — VBlank enable)
- DISPSTAT.3 (VBlank IRQ enable)

**Does set:**
- IME=1 (Interrupt Master Enable)
- IF.0 clear (acknowledge pending VBlank)

Game ROM code is responsible for setting IE.0 and DISPSTAT.3 before calling VBlankIntrWait. All working ROMs do this (verified: mGBA's `GBATestIRQ` requires `IE & IF != 0` to schedule IRQ, and `_triggerIRQ` requires both `IE & IF != 0` AND `IME` to fire).

**Runtime implementation:** The transpiler's VBlankIntrWait handler (in `game_loop.py`, `cpu.py`, `arm7tdmi.py`) matches HLE BIOS behavior: sets IME=1, clears IF.0, halts. Does NOT set IE.0 or DISPSTAT.3.

## Timing Model (mGBA)

The per-instruction cycle costs mGBA charges, verified from the source in this checkout (`mgba/`). This is the calibration reference for any cycle-model work (the transpiler is calibrated against mGBA, not raw GBATEK — see the discrepancies at the end).

### Region waitstates (after init: `GBAAdjustWaitstates(0)` + `GBAAdjustEWRAMWaitstates(0x0D00)`, `mgba/src/gba/memory.c:129-130`)

| Region | nonseq16 | seq16 | nonseq32 | seq32 | Source |
|--------|----------|-------|----------|-------|--------|
| IWRAM  | 0 | 0 | 0 | 0 | base tables (`memory.c:35-38`, index 3) |
| EWRAM  | 2 | 2 | 5 | 5 | `GBAAdjustEWRAMWaitstates` (`memory.c:1754-1763`) |
| ROM0   | 4 | 2 | 7 | 5 | `GBAAdjustWaitstates` (`memory.c:1686-1717`) |

IWRAM is zero-waitstate in all four tables — IWRAM data access and IWRAM-resident instruction fetches carry no region penalty.

### The per-instruction model

Total = fetch + data access + POST_BODY.

- **Fetch**: `1 + activeSeqCycles{32,16}` — ARM uses the 32-bit seq waitstates, Thumb the 16-bit (`isa-arm.h:13`, `isa-thumb.c:50`, `memory.c:373-376`). For IWRAM code the fetch is 1 cycle (ARM and Thumb identical); for ROM0 code it is 6 (ARM) / 3 (Thumb).
- **Data access**: a flat base + the data region's nonseq waitstate. Loads: base 2 (`memory.c:523-528`, `:639`, `:750`); stores: base 1 (`memory.c:869`, `:1014`, `:1100`). IWRAM data adds 0; EWRAM adds 2/5 (16/32-bit); ROM adds 4/7.
- **POST_BODY** (loads/stores only): `activeNonseqCycles - activeSeqCycles` (`isa-arm.c:269-276`, `isa-thumb.c:52-56`). For IWRAM code it is 0; for ROM0 code it is 2.

### Per-instruction totals for IWRAM-resident code

| Op | Data region | Total |
|----|-------------|-------|
| ALU (any) | — | **1** |
| LDR/LDRH/LDRB (any width) | IWRAM | **3** |
| LDR (32-bit) | EWRAM / ROM | **8 / 10** |
| LDRH/LDRB | EWRAM / ROM | **5 / 7** |
| STR/STRH/STRB (any width) | IWRAM | **2** |
| STR (32-bit) | EWRAM | **7** |
| STRH/STRB | EWRAM | **4** |

For comparison, ROM0-resident code: ALU = 6 (ARM) / 3 (Thumb); a 32-bit LDR from ROM data = 17 (ARM). IWRAM-resident code runs ~2-6x faster per instruction than ROM-resident code — a cycle model that charges ROM fetch terms for IWRAM-installed code (e.g. through a dispatch redirect) overcharges by that factor (measured on proposal's decompressor: ~3.2x, F699).

### Calibration sanity check

The proposal decompressor census: 4.78M instructions in ~9.8M cycles ≈ 2.05 cycles/instruction. With a ~60% ALU / 20% load / 20% store mix, the model predicts 1.6 (IWRAM-data) to 2.2 (ROM-data) — consistent with a decompressor reading mixed IWRAM/ROM data.

### Known mGBA-vs-GBATEK discrepancies (use mGBA's model — the transpiler is calibrated against it)

- GBATEK charges 1N + 1I = 2 cycles for a simple IWRAM ALU; mGBA charges 1 (no separate internal cycle).
- GBATEK charges IWRAM data per-width (16-bit = 1, 32-bit = 2); mGBA charges a flat base (loads 2, stores 1) regardless of width.

## Unpredictable Things (GBATEK's edge rules — the audit 2026-12-16)

**Source:** GBATEK "GBA Unpredictable Things" (problemkaputt.de/gbatek.htm), lines 6786–6892. Runtime audited: `crates/gbatopy-cli/assets/gba_runtime/` (memory.py, ppu.py, arm7tdmi.py, dma.py). Read-only; no builds.

### Rules Summary Table

| # | Rule | GBATEK Form | Our Status | file:line |
|---|------|-------------|------------|-----------|
| 1 | STRB → BG/VRAM duplication | `[addr & ~1] = data*0x101` | **MISSING** | memory.py:950–957 |
| 2 | STRB → Palette duplication | `[addr & ~1] = data*0x101` | **MISSING** | memory.py:943–948 |
| 3 | STRB → OAM ignore | Writes ignored | **MISSING** (we write) | memory.py:959–963 |
| 4 | STRB → OBJ ignore | Writes ignored | **MISSING** (we write) | memory.py:950–957 |
| 5 | SRAM 16/32-bit width | LDRH: byte×0x101, LDR: byte×0x1010101 | **MISSING** | memory.py:965–970, 735–752, 851–866 |
| 6 | Invalid tile numbers | Fill with 16-bit map entry | **MISSING** | ppu.py:2808–2824 |
| 7 | Open-bus prefetch | WORD = [$+8] (ARM) | **PARTIAL** (last-value) | memory.py:80, 607 |
| 8 | BIOS read protection | PC-in-BIOS required | **PARTIAL** (no PC check) | memory.py:586–590 |
| 9 | Memory mirroring | Mirrored across 24/32MB | **IMPLEMENTED** (BIOS mirrored) | memory.py:492–520 |
| 10 | No cartridge ROM | N/A (always loads ROM) | **N/A** | memory.py:446–453 |

**Bottom line:** 8 rules total; 3 MISSING, 3 PARTIAL, 1 IMPLEMENTED. All missing rules are reachable through normal ROM code paths (STRB/STRH/STR and LDR/LDRH/LDR).

### Missing Rules (Hardware Truths)

#### 1. STRB → Video Memory Duplication (HIGH exposure)

**GBATEK rule:** "Video Memory (BG, OBJ, OAM, Palette) can be written to in 16bit and 32bit units only. Attempts to write 8bit data (by STRB opcode) won't work… Writes to BG (6000000h-600FFFFh) (or 6000000h-6013FFFh in Bitmap mode)… are writing the new 8bit value to BOTH upper and lower 8bits of the addressed halfword, ie. `[addr AND NOT 1]=data*101h`."

**Our implementation:** `write_u8` VRAM branch (memory.py:950–957) does `self.vram[offset] = value` — a single byte at the exact address. No `_from_multibyte` check, no duplication.

**Hardware truth:** A byte write to BG area duplicates to BOTH bytes of the halfword. A write to OAM/OBJ must be IGNORED (hardware leaves content unchanged).

**Fix hook:** The `_from_multibyte` flag (memory.py:994–995, 1027–1030) is the discriminator between a real STRB and a byte that is part of a 16/32-bit write. When `_from_multibyte is False` and address in BG/Palette range, set both bytes of `addr & ~1` to `value`. When address in OAM/OBJ range, return without writing.

#### 2. Invalid Tile Numbers (LOW exposure)

**GBATEK rule:** "In Text mode, large tile numbers (combined with a non-zero character base setting in BGnCNT register) may exceed the available 64K of BG VRAM. On GBA and GBA SP, such invalid tiles are displayed as if the character data is filled by the 16bit BG Map entry value (ie. as vertically striped tiles)."

**Our implementation:** The BG text-mode renderer reads the tilemap entry and passes the unclamped `tile_index` to the decoders (ppu.py:2810, 2822–2824). Decoders compute `addr = 0x06000000 + char_block + tile_index*{32|64}` and read via `memory.read_u8`, which mirror-wraps through `_vram_offset` (`& 0x17FFF`, memory.py:490). An out-of-range tile renders as whatever VRAM data the wrap lands on.

**Hardware truth:** Out-of-range tiles render as vertically-striped tiles filled with the 16-bit BG Map entry value.

**Fix shape:** Detect in the BG renderer that `addr` exceeds the char block's available VRAM; if so, fill the 64-pixel tile with `tilemap_entry & 0xFFFF` repeated. Low priority; defer unless a specific ROM hits it.

#### 3. SRAM 16/32-bit Access Width (LOW exposure)

**GBATEK rule:** "Accessing SRAM Area by 16bit/32-bit: Reading retrieves 8bit value from specified address, multiplied by 0101h (LDRH) or by 01010101h (LDR). Writing changes the 8bit value at the specified address only, being set to LSB of (source_data ROR (address*8))."

**Our implementation:** `read_u16` fallback (memory.py:735–752) returns `buf[start] | buf[start+1]<<8` (two different bytes). `read_u32` fallback (memory.py:851–866) returns four bytes. `write_u16`/`write_u32` decompose into `write_u8` (memory.py:994–995, 1027–1030) → the SRAM branch (memory.py:965–970) writes 2/4 bytes.

**Hardware truth:** 16-bit SRAM read = `byte * 0x0101`, 32-bit read = `byte * 0x01010101`. 16/32-bit writes change only ONE byte at the specified address.

**Fix shape:** Add explicit page-0x0E branch to `read_u16` (`sram[off] * 0x0101`) and `read_u32` (`sram[off] * 0x01010101`); in `write_u16`/`write_u32`, when target is SRAM, write only the single byte at the base address.

### Partial Rules (Approximation Only, Low Exposure)

#### 7. Open-bus / Unused-Memory Prefetch

**GBATEK rule:** "Reading from Unused Memory (00004000-01FFFFFF, 10000000-FFFFFFFF)… returns the recently pre-fetched opcode. For ARM code this is simply: `WORD = [$+8]`." Plus THUMB alignment-dependent fragment rules and unused/write-only I/O port rule: "returns zero if the lower 16bit fragment is readable."

**Our implementation:** `read_u8` keeps a single `self.open_bus` byte (memory.py:80) updated on every read/write; unmapped reads return `self.open_bus & 0xFF` (memory.py:607). Unused-IO reads return `self.io[offset]` = 0 (memory.py:540–542).

**Status:** "Last value seen" approximation, not the GBATEK prefetch-pipeline model (`[$+8]` for ARM, alignment-dependent fragments for THUMB). Zero-return for unused IO is correct.

#### 8. BIOS Read Protection

**GBATEK rule:** "The BIOS memory is protected against reading, the GBA allows to read opcodes or data only if the program counter is located inside of the BIOS area. If the program counter is not in the BIOS area, reading will return the most recent successfully fetched BIOS opcode."

**Our implementation:** `read_u8`/`read_u16`/`read_u32` return `self.bios[offset]` for page 0x00 with no PC-in-BIOS check (memory.py:586–590, 730–732, 843–848). `self.bios` is a near-zero stub (memory.py:47, 97–100) with only bytes 0–3 set to `0xEA,0x00,0x00,0x00`.

**Status:** No PC check; BIOS is a near-zero stub, so the "protected read" value is near-zero either way. Real BIOS calls go through `bios.py` SWIs, not data reads.

### Design Choice: BIOS Mirroring

**GBATEK rule:** "BIOS ROM, Normal ROM Cartridges, and I/O area are NOT mirrored, the only exception is the undocumented I/O port at 4000800h (repeated each 64K)."

**Our implementation:** `_map_address` (memory.py:492–520) mirrors 0x00000000–0x01FFFFFF to `addr & 0x00003FFF` — i.e., BIOS is mirrored across the first 32 MB.

**Status:** This is a common, defensible emulation simplification (and it makes small-address reads safe), not a correctness bug. Flagged for docs only, not WORKPLAN.

**Note:** The 0x4000800 64K-repeat exception is not separately modeled but is an undocumented port no ROM uses.

### N/A Rules

**10. Reading ROM with No Cartridge:** "Because Gamepak uses the same signal-lines… the entire gamepak ROM area is effectively filled by incrementing 16bit values (Address/2 AND FFFFh)."

**Status:** N/A — the transpiler always loads a ROM; the no-cartridge state is not modeled and not needed.

---

**Related edge sections (context, not new rules):**

- **Memory map / mirroring** (gbamemorymap, line 478): the mirroring is fully described in the design choice above; the map section adds no additional "unpredictable" write-width or read-conflict rule.
- **BIOS** (the SWI table): our `bios.py` implements the SWI routines (bios.py:24–619). The only BIOS "unpredictable" behavior is the read-protection rule above, already covered.
- **Register edge cases** (LCD control / window / mosaic, lines 747–1294): the one edge behavior that intersects our runtime is the **bitmap-mode (3/4) VRAM bad access** (0x06018000–0x0601BFFF rejected in modes ≥3) — this IS implemented: `_vram_offset` returns -1 and the read/write sites return 0 / discard (memory.py:483–484, 513–515, 567–569, 952–954). So that prohibited-mode behavior is covered; it is the reason the STRB rule-1/2 fix must respect the current DISPCNT mode for the BG/OBJ boundary.

**Read-write conflicts:** the section has no standalone "read-write conflict" rule beyond the BIOS read-protection (rule 8) and the STRB write-width rules (rule 6). `dma.py` has no source/destination-overlap handling (grep: 0 matches for overlap/conflict) — consistent with GBATEK not listing DMA overlap as an "unpredictable thing"; no gap.

**Not verified / search notes:**

- **Not verified:** exact on-hardware prefetch fragment for THUMB code in 32K-WRAM (GBATEK lines 6823–6831) — we do not model the prefetch pipeline at all, so no claim is made about matching it.
- **Not verified:** whether any of the 91 test ROMs actually performs a STRB to VRAM/palette/OAM/OBJ or a 16/32-bit SRAM access — the exposure ratings are from code reachability, not a per-ROM trace. A targeted `--pc-trace`/grep of transpiled output for `write_u8` calls into 0x5000000–0x70003FF would confirm which ROMs are affected (that is a follow-up for the fixer lane, not this read-only audit).
- **Searches that came back empty (exact queries):** `0x101|101h|dup|both bytes|STRB|strb` in memory.py → 0 matches (confirms no existing strb-dup handling); `overlap|conflict|source.*dest|dest.*source|read.*write|write.*read` in dma.py → 0 matches.

## Affine Background Math (TONC ch10+ch12)

**Source:** TONC "Affine Backgrounds" (coranac.com/tonc/text/toc.htm#affbg), chapters 10+12. Reference: `/tmp/gbatopy/toncsly/tonc_affine.md` and `/tmp/gbatopy/toncsly/tonc_affbg.md`.

### The Matrix Direction

The commonly-cited GBA affine matrix `[sx·cosα, sy·sinα; -sx·sinα, sy·cosα]` is **the wrong one** — it is A, the texture→screen map. The hardware registers hold **P = A⁻¹**, the screen→texture map (tonc ch10, affine.md:137: "describes the transformation from screen space to texture space").

**Derivation:** A = R(-α)·S(sx,sy) = `[sx·cosα, sy·sinα; -sx·sinα, sy·cosα]`. P = A⁻¹ = (1/det)·`[sy·cosα, -sy·sinα; sx·sinα, sx·cosα]`.

**Correct P formula** (tonc ch10, affine.md:526-543): **pa = cosα/sx, pb = -sinα/sx, pc = sinα/sy, pd = cosα/sy**. Note sx, sy are **divisors**: `foo_rotscale` "scales by 1/sx and 1/sy" — sx=256 is no scale, sx=128 is 2× zoom.

**Identity matrix:** pa = pd = 256 (1.0 in 8.8 fixed point).

### Per-Element Semantics

> pa: texture x-increment **per pixel** · pb: texture x-increment **per scanline** · pc: texture y-increment **per pixel** · pd: texture y-increment **per scanline** (tonc ch10, affine.md:552-566)

This is the hardware truth behind the two stepping loops: per-pixel texture += (PA, PC); per-scanline reference += (PB, PD).

### The Core Equation and Rotation Anchor

**Core equation** (tonc ch12, affbg.md:137-172): **dx + P·q = p** — texture point = reference + P × screen point.

- dx (BGxX/BGxY) = the texture coordinates **at the screen origin (0,0)**, 24.8 fixed point (actually 20.8).
- **Rotation anchor** (tonc ch12, affbg.md:274-279): to make texture point p0 land on screen point q0: **dx = p0 - P·q0**. The standard `bg_rotscale_ex` implements exactly this (affbg.md:304-319): `dx = tex_x - (pa·scr_x + pb·scr_y)`.

### Internal Reference Points (GBATEK Quote)

**tonc ch12, affbg.md:323-330** quotes GBATEK:

- Every **vblank**: internal ← BGxX/BGxY ("specifying the origin of the first scanline").
- **After each scanline**: internal += (PB, PD).
- **Write outside vblank**: "does immediately copy the new value to the corresponding internal register" — the new value specifies the origin of the **current** scanline, not the topmost.
- Edge case (affbg.md:330): writing BGxY during HBlank "things might not go as expected."

### Pitfalls

**tonc ch10, affine.md:568-570**:

- **Zero-matrix pitfall:** PA-PD are zero-initialized by default. A zero matrix maps everything to the first pixel — "If you get a single-color background or sprite, that's probably the cause."
- Angle convention: 0-0xFFFF = full circle (65536 steps); 512-entry 4.12f sine LUT (affine.md:235-257).
- Affine map (ch12): flat layout `n = tx + ty·tw`, 1-byte entries, 256-color tiles only; tile sizes 16/32/64/128 (affbg.md:60-80).
- "VRAM can only be accessed in 16-bit or 32-bit units" (affbg.md:47) — the byte-write warning (see VRAM byte-write rule below).

### Our Form vs Sly's Form (tonc/hardware vs Sly ppu.rs vs our ppu.py)

| Aspect | tonc/hardware | Sly | Ours |
|---|---|---|---|
| Per-pixel stepping | texture += (PA,PC)/256 per pixel | `ppu.rs:1091-1094`: `x += pa; y += pc` (8.8 integer accumulation) | `ppu.py:1408-1411`: `new_x = pa·x + pb·y + offset_x` (float, per-pixel recompute) |
| Per-scanline stepping | internal += (PB,PD) after each scanline | `ppu.rs:716-721`: `step_reference_points` at `start_hblank`, visible lines only | **MISSING** (F744B) — `ppu.py:1395-1396` reads `bg2_x/bg2_y` directly |
| Vblank latch | internal ← BGxX/Y | `ppu.rs:710-714`: `reload_reference_points` at `start_vblank` | **MISSING** (we re-read registers per line, which is equivalent only if the ROM rewrites BG2X per line) |
| Write copy-through | immediate, origin of current scanline | `ppu_io.rs:108-116`: `write_with` copies to internal immediately | `ppu.py:910-923`: updates `bg2_x/bg2_y` on write ✓ (equivalent for the no-auto-step case) |
| HBlank-DMA mid-frame | ROM rewrites BG2X via HDMA | registers re-read per line (no snapshot needed — it re-reads MMIO each scanline) | `ppu.py:656, 2095`: per-scanline snapshots indexed by vcount ✓ |
| Rounding | — | arithmetic shift `>> 8` (floor for negatives) | `int(new_x)` (truncation toward zero) — **diverges for negative texture coordinates** (e.g. `int(-0.5)=0` vs `(-128)>>8=-1`) |

**Divergence note:** our float recompute is algebraically identical to Sly's integer accumulation (both implement dx + P·q), so the only numeric difference is the negative-coordinate rounding. The structural gap is the missing internal stepping (F744B).

---

## VRAM Byte-Write Rule (TONC ch5 + GBATEK)

**Source:** TONC "Bitmaps" ch5, bitmaps.md:306; GBATEK "Unpredictable Things" (problemkaputt.de/gbatek.htm). Reference: `/tmp/gbatopy/toncsly/tonc_bitmaps.md:306` + GBATEK audit.

**The rule** (bitmaps.md:306): VRAM does not allow byte writes. A byte write duplicates the byte into both halves of the 16-bit halfword — "you're setting two pixels at once."

**Scope** (bitmaps.md:306): "this no-byte-write rule also extends to palette memory and OAM."

**GBATEK addition** (from the layle article, banked in F744): the SPRITE area (0x06010000+) **ignores** 8-bit writes entirely (no duplication there).

**Why it exists:** VRAM is physically 16-bit-wide; an 8-bit write can only address one half of a 16-bit word, so the hardware mirrors it into both halves for the background area (where 4bpp pixels "come in pairs") and drops it for the sprite area.

### Our Form vs Sly's Form

| | Sly | Ours |
|---|---|---|
| Background area byte write | `ppu.rs:588-608` (`write_vram`): byte write → both bytes of the halfword set to the same value | `memory.py:955`: `self.vram[offset] = value` — **plain write, no duplication** |
| Sprite area (0x06010000+) byte write | `ppu.rs:1209-1213`: **ignored** | `memory.py:955`: plain write — **not ignored** |
| Palette/OAM byte write | not separately handled in the fetched files (io buffer is plain) | `memory.py:943-948` (palette), `959-963` (OAM): plain byte writes |

**Gap:** F744(A). The fix shape is Sly's `write_vram` split (background duplicate / sprite ignore), applied at `memory.py:950-957`.

---

## DMA Trigger Semantics (TONC ch14)

**Source:** TONC "DMA" ch14, dma.md:136-146 (trigger model), dma.md:97-109 (timing modes incl. special), dma.md:400 (HDMA lag + visible-only), dma.md:76-85 (DST_RELOAD, no SRC_RELOAD), dma.md:238-242 (fill pitfall). Reference: `/tmp/gbatopy/toncsly/tonc_dma.md`.

### Channel Roles (dma.md:7-9)

- Channel 0: highest priority, time-critical, **internal RAM only**.
- Channels 1/2: sound FIFO refill.
- Channel 3: general purpose (VRAM, tile data).

### Register Layout (dma.md:11-28)

- 32-bit registers; count = low 16 bits (number of **chunks**, not bytes — dma.md:132), control = high 16 bits.
- SAD/DAD: 28/27-bit wide (dma.md:124).

### Trigger Semantics (dma.md:136-146) — the model

- **Immediate:** "it takes 2 cycles before it'll set in."
- **The core rule:** "as long as the channel is not enabled (REG_DMAxCNT{1f} is cleared), that channel won't do squat; only after REG_DMAxCNT{1f} has been set will the DMA process be initiated. At the appropriate time (determined by the timing bits), DMA will do **all N copies** and then shut itself off again. Unless the repeat-bit is set. In that case, it will keep doing the copies at the right time until you disable the channel yourself."
- **Timing modes** (dma.md:97-109): 00=immediate, 01=VBlank, 10=HBlank, 11=**special** — "For DMA1 and DMA2 it'll refill the FIFO when it has been emptied. Count and size are forced to 1 and 32bit, respectively. For DMA3 it will start the copy at the start of each rendering line, but with a 2 scanline delay."
- **HDMA lag** (dma.md:400): "The HBlank occurs *after* a given scanline, not before it, so we'll lag one otherwise" — a per-scanline source array must be indexed with a 1-line offset. "HDMA only occurs on the *visible* HBlanks, not the ones in the VBlank."
- **DST_RELOAD** (dma.md:76-78): "increment the destination during the transfer, and reset it so that repeat DMA will always start at the same destination."
- **Source code 3 is forbidden** (no SRC_RELOAD) (dma.md:83-85).
- **DMA halts the CPU** (dma.md:7); "DMA is fast ... it can be up to ten times as fast as array copies" but "it stops the CPU, which can screw up interrupts" (dma.md:246).
- **Fill pitfall** (dma.md:238-242): SAD takes the **address** of the fill value, not the value; local variables need `volatile` or the optimizer never initializes them.

### Our Form vs Sly's Form

| Aspect | tonc | Sly | Ours |
|---|---|---|---|
| Latch-on-enable | "only after {1f} has been set will the DMA process be initiated" | `dma.rs:108-133`: latches on 0→1 enable edge; immediate → runs now, else pending | `dma.py:124-155` (`read_from_memory` on enable) + `start_transfer:247` |
| All-N-at-trigger | "DMA will do all N copies and then shut itself off" | `dma.rs:155-180` (`process_transfers`): full count per trigger | `dma.py:296+` (`_do_transfer`): full count, **or metered via `max_units`** across triggers (mGBA model) |
| Repeat | "keep doing the copies at the right time until you disable" | `dma.rs:174-178`: repeat → re-latch after completion | `dma.py`: ENABLE cleared on completion for non-repeat (docstring: "GBATEK §12.5") |
| HBlank visible-only | "HDMA only occurs on the visible HBlanks" | `scheduler.rs:111-113`: HBlankStart event only for `scanline() < 160` | `ppu.py:2149`: `hblank_fire` only when `vcount < 160` ✓ |
| Special mode | DMA1/2 = FIFO refill when empty; DMA3 = per-render-line, 2-line delay | **Not implemented** (no APU; special mode unhandled) | `dma.py:517-556`: `custom_fire` (ch3, VCOUNT 2-162, 1 unit/event) + `fifo_a/b_empty_fire` ✓ |
| Startup delay | "2 cycles before it'll set in" | not modeled | `dma.py:253-256`: 3-cycle immediate startup (mGBA `dma.c:139`) |
| Per-unit stall | "DMA ... stops the CPU" | not modeled | `dma.py:320-340`: 9 cycles/unit (ROM) / 6 (RAM), calibrated |
| Address masks | — | `dma_io.rs:29-34`: SAD `& 0x00FF_FFFF`, DAD `& 0x007F_FFFF` | (not separately masked in the fetched sections — check `dma.py:121-124` if needed) |

**Divergence note:** no semantic conflict — ours is a superset. The one tonc detail we could verify against: the "2-cycle" immediate delay (tonc) vs our 3-cycle (mGBA-licensed). tonc itself hedges ("it's close enough"); mGBA's measurement (3) is the banked value.

---

## Timer REG_TMxD Semantics (TONC ch15)

**Source:** TONC "Timers" ch15, timers.md:15 (280,896 cycles frame), timers.md:102-120 (TMxD write semantics), timers.md:81-87 (cascade), timers.md:134 (pause trick). Reference: `/tmp/gbatopy/toncsly/tonc_timers.md`.

### Frequency Table (timers.md:15-28)

- Base = CPU clock = 2^24 ≈ 16.78 MHz. Prescalers: 1 / 64 / 256 / 1024 cycles.
- **Frame = 280,896 cycles exactly** (timers.md:15) — corroborates our 228 × 1232.

### REG_TMxD Semantics (timers.md:102-120) — the "weird" part

- **Read** = current count. **Write** = the **initial value** for the next run — "it does *not* set the timer value. Rather, it sets the *initial* value for the next timer run."
- While disabled, the read value is 0; on enable, count = written value; on overflow, count resets to the written value.
- "It is important to set n first, and enable the timer afterwards."
- Disable preserves the current count, but **re-enable resets to n**.
- Overflow after T = 0x10000 − n increments (timers.md:114).

### Cascade Mode (timers.md:81-87, 112, 134)

- Bit 2: timer x increments **only** when timer x−1 overflows. "A timer that has this bit set does *not* count on its own." Timer 0 cannot cascade.
- **Pause trick:** setting TM_CASCADE (with the preceding timer disabled) pauses a timer **while keeping its count** — "the latter is more appropriate" than disable/enable, which resets to n (timers.md:134).
- 1 Hz recipe (timers.md:124): TM2D = −0x4000, TM_FREQ_1024 → overflow every 0x4000 × 1024 = 2^24 cycles = 1 s; cascade into TM3.
- Typical use (timers.md:191): "hardware timers are usually reserved for timed DMA's, which are used in sound mixers ... not for game timers."

### Our Form vs Sly's Form

| Aspect | tonc | Sly | Ours |
|---|---|---|---|
| Write = initial value | "sets the initial value for the next timer run" | **No timers implemented** | `timers.py:66-95`: `set_reload` (write) / `set_timer` (count) split ✓ |
| Re-enable resets to n | yes | — | `timers.py:72-89`: "re-enabling a timer always restarts it from the reload value" ✓ |
| Overflow → reload | T = 0x10000 − n | — | `timers.py:168`: `new_count = (new_count - 0x10000) + channel.reload` ✓ |
| Cascade | bit 2, preceding overflow | — | `timers.py:154-157`: cascade requires `cascade[i-1]` overflow flag ✓ |
| IRQ on overflow | bit 6 | — | `timers.py:169-170` ✓ |

**Divergence note:** none — our timer model matches tonc's semantics on every point checked.
