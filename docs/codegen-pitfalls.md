# Codegen Pitfalls

Catalogue of codegen bugs fixed across sessions.

> **Before debugging any codegen bug in this list, run the Ghidra oracle to get ground truth:** `scripts/ghidra/ghidra_functions.sh <rom>` for function discovery, `scripts/ghidra/ghidra_decode.sh <rom> <addr>` for instruction decode verification. See AGENTS.md "Ghidra Static Analysis Oracle" section.

## 1. STRH Immediate Offset (Disassembler)

**Symptom:** Half-word stores (STRH) used offset 22 instead of 0.
**Root cause:** Disassembler combined bits 11-8 and 7-3 as (imm4h << 5) | imm5 = 22. Correct formula for half-words is (imm4h << 4) | imm4l.
**Fix:** Changed offset calculation in disassembler.
**File:** disasm module.

## 2. NOP Detection Too Aggressive (Pipeline)

**Symptom:** Codegen marked several blocks as NOP, causing missing functions in the dispatch table (addresses 0xF8-0x104).
**Root cause:** NOP heuristic was overly aggressive, skipping initialization code.
**Fix:** Relaxed the NOP heuristic.
**File:** `crates/gbatopy-cli/src/codegen/instruction_codegen/regression_tests.rs:720` (`test_real_nop_is_nop` pins the behaviour); the heuristic itself moved out of `pipeline_cmd.rs`, which is now 215 lines.

## 3. PPU Default Mode Hard-coded (PPU)

**Symptom:** PPU initialized self.mode = 3 instead of reading DISPCNT.
**Root cause:** PPU initialization routine hard-coded mode 3.
**Fix:** Read DISPCNT register for mode.
**File:** ppu.py (runtime)

## 4. Character Block Base as Number Not Address (PPU)

**Symptom:** self.bg_char_block[bg] stored block number (0-3) instead of VRAM base address (e.g. 0x06004000), causing all tile reads to point at wrong memory.
**Fix:** Map block number to VRAM address before use.
**File:** ppu.py (runtime)

## 5. 4 BPP Nibble Order Reversed + Double-Scale (PPU)

**Symptom:** Only 160 non-black pixels rendered.
**Root cause:** _decode_tile_4bpp multiplied char_block_base by 0x4000 (double-scale) and interpreted 4BPP nibble order reversed (upper nibble used for left pixel).
**Fix:** Removed extra multiplication and swapped nibble extraction.
**File:** ppu.py (runtime)

## 6. Mode 4 Palette Fallback (PPU)

**Symptom:** hello.gba produced 38400 pixels with many colors instead of expected ~209 white pixels.
**Root cause:** Palette fallback routine treated zero palette entry as grayscale intensity instead of black.
**Fix:** Removed fallback; undefined entries return black.
**File:** ppu.py (runtime)

## 7. Block Transfer Write-back Ignored (CPU)

**Symptom:** STMFD/LDMFD never updated stack pointer, corrupting stack and leading to 0x04040404 PC values.
**Root cause:** exec_block_transfer ignored W (write-back) and P (pre/post-index) bits.
**Fix:** Implemented proper write-back handling.
**File:** load_store.rs (codegen) / cpu.py (runtime)

## 8. SP Initialized to 0 (Runtime Header)

**Symptom:** Pushes wrote into MMIO space.
**Root cause:** Generated runtime initialized SP (R13) to 0 instead of GBA default 0x03007F00.
**Fix:** Set SP to 0x03007F00 in header template.
**File:** crates/gbatopy-cli/assets/templates/ (header)

## 9. writes_r15() Only Checked Branches (Codegen)

**Symptom:** LDM ... {PC} returned to incorrect address because codegen appended fall-through registers[15]=... after load, overwriting proper return PC.
**Root cause:** writes_r15() only checked branch opcodes, neglecting PC-writes via LDM, LDR, or data-processing instructions.
**Fix:** Expanded writes_r15() to detect all instructions that modify R15.
**File:** `crates/gbatopy-cli/src/analysis.rs:61`

## 10. BL Did Not Set LR (Codegen)

**Symptom:** Functions that saved LR and later performed LDMFD ... {PC} loaded garbage, causing PC jumps to 0x04040404.
**Root cause:** BL code generation emitted same code as plain B, setting only PC and never writing return address to LR (R14).
**Fix:** Added registers[14]=registers[15]+4 assignment before PC update for BL.
**File:** crates/gbatopy-cli/src/codegen/instruction_codegen/branch.rs

## 11. DMA Double-Stepping (Fallback Interpreter + Main Loop)

**Symptom:** DMA transfers fire twice per scanline, exhausting the DMA source table by scanline ~94. In bgpd.gba, BG2PD plateaus at 159, producing a vertically stretched gradient.
**Root cause:** Both the fallback interpreter (_interp_fallback) and the main execution loop called step_scanline(). Each scanline advanced the PPU twice, firing HBlank DMA twice per scanline.
**Fix:** Fallback interpreter is now a pure CPU executor (no step_scanline()). Main loop is instruction-counted: advances PPU one scanline per instr_per_scanline CPU instructions. **HBlank/VBlank DMA uses full-count burst on first trigger via `_do_transfer()`** (not one-unit-per-trigger via `_do_transfer_single()`). The old one-unit-per-trigger behavior caused bgpd's gradient to render with a 32-row period instead of the correct ~50-row period. See AGENTS.md runtime invariant #4.
**Files:** crates/gbatopy-cli/assets/gba_runtime/dma.py, crates/gbatopy-cli/src/pipeline_cmd.rs

## 12. Fast-Forward DISPSTAT Read (Memory Read Methods)

**Symptom:** Tight IWRAM poll loops reading DISPSTAT caused premature DMA source table exhaustion. In bgpd.gba, each DISPSTAT read called step_scanline() up to 228 times.
**Root cause:** read_u16 and read_u32 in memory.py had a fast-forward path calling self._ppu.step_scanline() during DISPSTAT/VCount reads.
**Fix:** Removed the fast-forward DISPSTAT reads from memory.py. Removed _last_vcount_read and _last_dispstat_read attributes. PPU stepping is exclusively in the main loop.
**File:** crates/gbatopy-cli/assets/gba_runtime/memory.py

## 13. Thumb BL Prefix/Suffix Split (Codegen + CFG)

**Symptom:** Spurious dispatch entries at BL_ADDR+2 caused garbage jumps and unwanted EWRAM writes in cascade7. BL instructions were split into BL_PREFIX and BL_SUFFIX dispatch entries, and the code generator wrote the full target address to LR instead of the upper bits.
**Root cause:** The decoder stored the full target in the BL_PREFIX operand; the code generator emitted separate prefix/suffix steps that computed wrong branch targets. The CFG BFS advanced by 2 bytes for BL_PREFIX, creating a mid-instruction fall-through.
**Fix:** (1) Decoder now stores only the upper bits of the target in BL_PREFIX operand. (2) Code generator merges prefix/suffix into a single 4-byte emission: `LR = (PC + 3) | 1`, `PC = target & ~1`. (3) CFG BFS advances by 4 bytes for BL_PREFIX, eliminating mid-instruction fall-throughs.
**Files:** crates/gbatopy-disasm/src/thumb/mod.rs, crates/gbatopy-cli/src/codegen/instruction_codegen/branch.rs, crates/gbatopy-disasm/src/cfg.rs

## 14. Thumb disassembler/codegen operand mismatch (F270)

**Symptom:** Thumb load/store instructions silently stubbed as `pass` — 3933 stubs in cascade7, 5118 in fantasy-knight.
**Root cause:** Thumb disassembler emits flat operands `[Register, Immediate]` for load/store instructions, but codegen's `load_store.rs:74-81` only matches `Operand::MemoryAddress`.
**Fix:** Convert Thumb disassembler formats 6-11 to emit `Operand::MemoryAddress` matching ARM pattern. Committed: cascade7 stubs reduced 3933→508.
**Files:** crates/gbatopy-disasm/src/thumb/mod.rs

## 15. SWI number extraction shift bug (F289)

**Symptom:** Every Thumb SWI routed to SoftReset handler (0x0), breaking CpuSet, CpuFastSet, VBlankIntrWait, Diff8bitUnFilter across every ROM.
**Root cause:** `coprocessor.rs:62` extracts SWI number with `(*n >> 16) & 0xFF`. Both disassemblers already extract the SWI number (ARM: `word & 0xFFFFFF`, Thumb: `hw & 0xFF`). For SWI 0x16 (SoftReset): `(0x16 >> 16) & 0xFF = 0`.
**Fix:** `*n & 0xFF` (one line). Committed at e1cf1da.
**Files:** crates/gbatopy-cli/src/codegen/instruction_codegen/coprocessor.rs

## 16. Thumb PUSH/POP codegen gap (F287)

**Symptom:** 335 stubs in cascade7 ROM (67.1% of remaining stubs).
**Root cause:** Thumb PUSH/POP opcodes have no codegen handler at all. Codegen LDM/STM handler at `codegen/instruction_codegen/load_store.rs:577-696` requires `Operand::MemoryAddress` with `AddressingMode::Multi`, but Thumb disassembler emits flat register lists.
**Status:** ✅ FIXED (commit c3ec69e).
**Files:** crates/gbatopy-disasm/src/thumb/mod.rs, crates/gbatopy-cli/src/codegen/instruction_codegen/load_store.rs

## 17. Thumb LDMIA/STMIA codegen gap (F288)

**Symptom:** 111 stubs in cascade7 ROM (22.2% of remaining stubs).
**Root cause:** Thumb LDMIA/STMIA opcodes match codegen's `starts_with("LDM") || starts_with("STM")` pattern, but Thumb disassembler emits `ops[0]` as `Register`, codegen expects `MemoryAddress`.
**Status:** ✅ FIXED (commit c3ec69e).
**Files:** crates/gbatopy-disasm/src/thumb/mod.rs, crates/gbatopy-cli/src/codegen/instruction_codegen/load_store.rs

## 18. Per-Scanline Affine Parameter Snapshots (PPU)

**Symptom:** Affine background rendering in Mode 3/4/5 used stale affine parameters — HBlank DMA updates to BG2PD were not reflected per-scanline.
**Root cause:** _render_mode3/4/5 read affine parameters directly from live registers once per frame, ignoring per-scanline HBlank DMA updates.
**Fix:** step_scanline() captures BG2PA/PB/PC/PD/X/Y into _bg2_affine_snapshots[vcount] before DMA fires. _render_mode3/4/5 read from snapshots, falling back to live read if snapshot is None. step_scanline() takes a capture_snapshot=True flag (main loop=True, fallback=False).
**Files:** crates/gbatopy-cli/assets/gba_runtime/ppu.py

## 19. EWRAM vtable dispatch resolution gap (CFG Builder) — RESOLVED

**Symptom:** Butano C++ engine ROMs (fantasy-knight, proposal_proposal-demo) failed L3 visual verification.
**Root cause (ORIGINAL):** Butano copies vtables from ROM to EWRAM via CpuSet SWI, then dispatches virtual functions via `LDR Rm,[EWRAM addr] + BLX Rm`. The CFG builder only resolved indirect calls via LDR-literal × BX pairs. It could not resolve targets loaded from EWRAM.
**Fix (commit b2dbee8):** Vtable scan implemented — CFG builder now discovers vtable targets through EWRAM. Verified: fantasy-knight has 24 vtable targets discovered + 31808 instructions visited; proposal_proposal-demo has 8 vtable targets. All targets are correctly transpiled.
**Status:** ✅ FIXED (commit b2dbee8). Vtable dispatch is NO LONGER the problem.
**Actual remaining issues (2026-11-03):**
- **fantasy-knight**: VCOUNT polling stall at 0x080182C6 (64.3% execution time). Timing model limitation: 1 instr = 1 cycle makes VCOUNT advance 3x slower than real hardware. See F377 in WORKPLAN.md.
- **proposal_proposal-demo**: Invalid golden (580B segfault artifact). Completely different execution profile: no VCOUNT poll loop, memory zero-fill at 54.8% + IWRAM calls at 17.3% are top time consumers. Needs golden regeneration. See F378 in WORKPLAN.md.
**Files:** crates/gbatopy-disasm/src/cfg.rs (indirect call resolution), crates/gbatopy-cli/src/codegen/ (SWI CpuSet tracking).

## 20. Vector-installed IWRAM handler is not a CFG entry (CFG Builder)

**Symptom:** `dynamic-isometric.gba` never decodes its IRQ handler; the ROM stays FAIL with no route to the code that services interrupts.

**Root cause:** the ROM self-relocates. ARM startup copies ROM `0x0802D380` → IWRAM `0x03000000` (556 bytes, ARM `svc #0x0B` CpuSet), then installs its handler by storing `0x03000198` into the vector `0x03007FFC` (`str r0,[r1]` with literals at ROM `0xFC`/`0x100`). The handler (ROM `0x0802D518`) is therefore **never a function entry anywhere in the ROM** — it is reachable only through the vector — so the CFG decodes the copied block but not the handler.

**What does NOT work (measured, reverted):** seeding the IWRAM pass from the copied block's *start*. The alias table is built **after** the main BFS (`cfg.rs:499` vs `:1316`) and the IWRAM pass shares the main `visited` set (`cfg.rs:1460`), so an already-visited seed is skipped instantly — `IWRAM pass complete, 0 instructions visited`, output byte-identical.

**Fix (commit 62c2daf):** scan ROM for vector literals (`0x03007FFC/FF8/FF4`), take the sibling literal in IWRAM range, resolve it through `iwram_alias_table` to a ROM address, and seed `iwram_entry_targets` with **that** address (it is unvisited, so the pass runs).

**Verified:** `vector handler 0x03000198 -> ROM 0x0802D518 (Arm)`; `IWRAM pass complete, 266 instructions visited`; `def func_0802D518` emitted; functions 17434 → 17437. T0 PASS, T2 8/8.

**Not verified as a fix:** pixels did not improve — dynamic-isometric and mode2 still fail. Reachability was a prerequisite, not the cause.

**Files:** crates/gbatopy-disasm/src/cfg.rs

**Related lesson (gates):** `scripts/verify/tiers.sh` contained two independent silent failures found on 2026-11-18 — `PROJECT_ROOT` one `..` short (pytest ran from the wrong directory) and `((pass_count++))` under `set -e` (an arithmetic command whose value is 0 has exit status 1, so T2 exited after the first of eight ROMs). A gate that silently does nothing is worse than no gate, because it is trusted.

## 21. Unpredictable Things Class (GBATEK edge rules)

**Symptom:** The transpiler silently diverges from hardware on a small set of edge cases because the rules are marked 'unpredictable' by GBATEK and thus never implemented.

**Root cause:** GBATEK's "Unpredictable Things" section (problemkaputt.de/gbatek.htm, lines 6786–6892) identifies hardware behaviors that are difficult to emulate precisely. Our runtime implements none of these rules, relying on approximations or ignoring them entirely. The source is the GBATEK section; the audit (`/tmp/gbatopy/gbatekaudit/AUDIT.md`) documents our implementation status.

**Live instances:**

1. **STRB byte-write duplication:** Byte writes (STRB) to BG/VRAM and Palette must duplicate to BOTH bytes of the 16-bit halfword (`[addr & ~1] = data*0x101`). Byte writes to OAM and OBJ must be IGNORED (hardware leaves content unchanged). Our `write_u8` writes a single byte to all four regions (memory.py:943–963). Exposure: HIGH for BG/VRAM (tile editing, pixel writes, palette manipulation).

2. **Invalid tile numbers:** Out-of-range tile numbers in Text-mode BG must render as vertically-striped tiles filled with the 16-bit BG Map entry value. Our renderer mirror-wraps into VRAM (`& 0x17FFF`, memory.py:490) and renders whatever data the wrap lands on (ppu.py:2808–2824). Exposure: LOW (only when a ROM uses overflow tile numbers with non-zero char base).

3. **SRAM 16/32-bit width:** 16-bit SRAM read must return `byte * 0x0101`, 32-bit `byte * 0x01010101`. 16/32-bit writes must change only ONE byte. Our `read_u16`/`read_u32` fallbacks return 2/4 different bytes (memory.py:735–752, 851–866); `write_u16`/`write_u32` decompose into `write_u8` which writes 2/4 bytes (memory.py:965–970). Exposure: LOW (save-data code uses 8-bit stores; 16/32-bit SRAM access is rare).

**Partial approximations (low exposure):**
- Open-bus prefetch: We use a last-value byte model instead of GBATEK's `WORD = [$+8]` ARM/alignment-dependent fragment rules (memory.py:80, 607).
- BIOS read protection: No PC-in-BIOS check; BIOS is a near-zero stub (memory.py:586–590, 47, 97–100).
- Unused-IO reads: Return 0, which matches GBATEK's "returns zero" for readable unused I/O (memory.py:540–542).

**Design choice:** BIOS is mirrored across 0x00000000–0x01FFFFFF (memory.py:496–497) despite GBATEK saying BIOS is NOT mirrored (that region is unused/open-bus). This is a common, defensible emulation simplification (makes small-address reads safe) — flagged for docs only.

**Status:** PARKED. These rules are not correctness bugs per se (low exposure), but they represent a class of silent divergence where the transpiler and hardware differ on edge cases. The GBATEK section is the authoritative source; the audit is the implementation status. Any future fixes must address the specific rule instances above, not add new ones.

**Files:** `crates/gbatopy-cli/assets/gba_runtime/memory.py:943–974`, `ppu.py:2808–2824`, `memory.py:634–636, 735–752, 851–866, 965–970`.
