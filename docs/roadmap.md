# GBAtoPy Roadmap — Project Status

> **Role:** Strategy, sequencing, and remaining work.
> For the current verification status, see [reference/test-roms.md](reference/test-roms.md).

> **Last updated**: 2026-11-25  
> **Note**: For current verification status and root causes, see [`docs/reference/test-roms.md`](reference/test-roms.md). Build: 0 errors, 0 warnings.
> **Status**: IN ACTIVE DEVELOPMENT — Core transpiler works end-to-end; remaining work focuses on PPU edge cases, audio synthesis, and runtime hang diagnosis.

## 1. Project Overview

GBAtoPy is a **transpiler** that converts GBA ROMs into standalone Python files playable with pygame. NOT an emulator — the output is human-readable Python source code that can be read, modified, and extended.

**Test suite:** 850 Python tests PASS (2 skipped) · 535 Rust tests PASS · L3 Visual: 84 PASS / 7 MARGINAL / 0 FAIL / 0 INCONCLUSIVE (run_20261211_130326).

---

## 2. Detailed Progress

### ✅ Wave 1: Core Infrastructure - COMPLETE
- Rust pipeline builds with zero warnings
- Disassembler decodes all 42 ARM and 51 Thumb encodings (dispatch routing pinned by
  `python3 -m pytest crates/gbatopy-cli/assets/gba_runtime/tests/test_dispatch_audit.py`,
  11 tests). Per-ROM instruction usage is reported by
  `python3 scripts/verify/coverage_tracker.py <transpiled.py>` — e.g. stripes uses 35/42
  ARM and 30/51 Thumb.
- Python generation produces syntactically valid output for all 91 ROMs
- Memory map implemented (ROM, EWRAM, IWRAM, MMIO, VRAM, Palette, OAM) with mirrors
- Basic block merging — the widely-quoted "52-80% code size reduction" is an un-reproduced estimate. Measure it per ROM with `target/release/gbatopy-cli pipeline --rom <rom> --output /tmp/<rom>.py` (run from build directory) and compare the emitted function count against the raw disassembly (`scripts/verify/coverage_tracker.py` reports total instructions and functions).

### ✅ Wave 2: CPU Core - COMPLETE
- ARM7TDMI core implemented (849 lines in arm7tdmi.py + 706 lines in cpu.py)
- All ARM data processing instructions (MOV, ADD, SUB, ORR, AND, EOR, BIC, MVN, SBC, ADC)
- Load/store instructions (LDR, STR, LDRH, STRH, LDRB, STRB) with PC-relative addressing
- Branch instructions (B, BL, BLX, BX, CBZ, CBNZ) with all 16 condition codes
- Multiply instructions (MUL, MLA)
- MRS/MSR, SWP/SWPB, LDM/STM (all variants: IA/IB/DA/DB + writeback)
- Thumb mode codegen — 51 Thumb encodings, per-ROM usage reported by
  `python3 scripts/verify/coverage_tracker.py <transpiled.py>`
- CPSR flag tracking (N/Z/C/V) with all 16 condition codes
- Global register propagation across function boundaries
- **Recent fix (2026-07-27)**: Fallback interpreter refactored to pure CPU executor — no PPU stepping
- **Recent fix (2026-07-27)**: HBlank/VBlank DMA uses full-count burst on first trigger via `_do_transfer()`

### ✅ Wave 3: BIOS Handlers - COMPLETE
- 21 live BIOS SWI handlers in `bios.py` — measured 2026-11-20 with `grep -c 'def swi_' crates/gbatopy-cli/assets/gba_runtime/bios.py` (F181 removed 40 dead handlers; this line said 13 and had drifted)
- Core handlers: Halt, IntrWait, VBlankIntrWait, Div, Sqrt, DivArm
- CPU operations: CPUSet, CPUFastSet, RegisterRamReset
- Decompression: LZ77, Huffman, RLE (LZ77UnComp, HuffmanUnComp, RLUnComp)
- Arithmetic: ArcTan, ArcTan2, BitCount, Sin, Cos, Sqrt
- Geometry: ObjAffineSet, BgAffineSet
- Time functions, Sound control (MIDI handlers removed as dead code in F181)

### ✅ Wave 4: PPU Rendering — PARTIAL
- **Mode 0 (4BPP text)**: Verified on shades, hello, helloWorld, hello_world (all <30% diff vs mGBA)
- **Mode 2 (affine)**: See [`test-roms.md#mode2gba`](reference/test-roms.md#mode2gba) for current status
- **Mode 3 (16-bit bitmap)**: Verified on stripes, mode3, bgx (all 0.0% diff)
- **Mode 4 (8BPP bitmap)**: Verified on mode4 (0.0% diff)
- **Mode 1 (affine)**: FUNCTIONAL but visually UNVERIFIED (no Mode 1 test ROM exists locally); F252 added 5 unit tests, all PASS. (See F730: Mode 1 visual verification env-blocked, needs a Mode 1 test ROM).
- **Mode 5**: Implemented, unit tested (test_ppu_rendering.py — test_mode5_renders_small_bitmap)
- **Per-scanline affine parameter snapshots**: Implemented for Mode 3/4/5 (2026-07-27)
- **Window layers (WIN0/WIN1/OBJWIN)**: IMPLEMENTED and verified (window_midframe passes)
- **Blend effects**: IMPLEMENTED — alpha blend with 2nd target, brightness 1st-target only
- **Mosaic effect**: IMPLEMENTED for Mode 0-5 (BG) and OBJ (F27 ✅ — Mode 2-5 BG mosaic added); sprite-hmosaic MARGINAL 10.99%
- **Sprite rendering**: Implemented; sprite-hmosaic MARGINAL 10.99% (not certified; halt/wake semantics F503-blocked)
- **8BPP tile decoding**: Code exists, unit tested (test_ppu_rendering.py — test_8bpp_tile_rendering)

### ✅ Wave 5: Audio System — IMPLEMENTED
- APU with 4 audio channels (CH1-CH4) fully implemented
- SquareWaveChannel (CH1/2), WaveChannel (CH3), NoiseChannel (CH4) with full synthesis
- FIFO A/B buffers with DMA integration
- ✅ DMA audio (FIFO A/B): IMPLEMENTED — DMA writes to FIFO registers. Verified: helloAudio PASS (0% diff), song PASS (1.12% diff), rates PASS (3.65% diff).
- ✅ **MIDI BIOS SWI handlers (0x1B-0x24)**: REMOVED as dead code in F181 (commit 0cdca1f). Zero callers existed in any SWI dispatch table. No ROM in the 91-ROM test suite exercised these handlers.



**Audio Output Accuracy (Audit 2026-09-11):**

| Component | Status | Verification |
|-----------|--------|--------------|
| Square wave (CH1/2) | Implemented | Unverified against hardware spectrum |
| Wave channel (CH3) | Implemented | Unverified against hardware spectrum |
| Noise channel (CH4) | Implemented | Unverified against hardware spectrum |
| FIFO A/B DMA | Implemented | helloAudio PASS (0% diff), song PASS (1.12% diff), rates PASS (3.65% diff) |
| MIDI synthesis | REMOVED | Handlers 0x1B-0x24 removed as dead code in F181 |
| Automated audio testing | EXISTS (opt-in; F665 five-gate wake: wire, step-fire, re-arm, pan-decode, value path — helloAudio audible 94.68% first-hand; F669 mask fix; honest battery state: 0 PASS / 4 INCONCLUSIVE / 7 SKIP with ROM-pump class + live-workload costs; capture fast path) | F186 spectral harness (a03951d); F341 runner (9c1c110); F638 pipeline repair (c782329); F662 comparator now has teeth; F665 five-gate wake; F669 mask fix; F638-4-PASS noted as the artifact it was |

**Note:** Audio spectral comparison harness exists (compare_audio.py --spectral, F186 commit a03951d; run_audio_tests.py, F341 commit 9c1c110). helloAudio/song/rates PASS based on visual output; audio spectrum validation pending.

**Sound Output Accuracy:**
- Square wave channels (CH1/CH2): Duty cycles, envelope, sweep implemented. Unverified against hardware.
- Wave channel (CH3): 8/4-bit wave RAM playback with volume scaling. Unverified against hardware.
- Noise channel (CH4): LFSR-based noise with 7/15-bit width. Unverified against hardware.
- FIFO playback (CH1/2 via DMA): Verified with helloAudio (0% diff), song (1.12% diff), rates (3.65% diff).
- **Audio verification:** Audio spectral comparison harness exists (F186, commit a03951d).

### ✅ Wave 6: Interrupt System - COMPLETE
- VBlank/HBlank/VCount interrupt dispatch
- Timer interrupts (0-3)
- DMA interrupts (all 4 channels)
- Keypad interrupt
- IRQ handler with ARM/Thumb mode switching
- IE/IF/IME register handling

### ✅ Wave 7: DMA & Timers - COMPLETE
- 4 DMA channels (0-3) with all trigger modes (immediate/VBlank/HBlank/special)
- 16/32-bit transfers with inc/dec/fixed address modes
- **Recent fix (2026-07-27)**: HBlank/VBlank DMA fixed to transfer full-count burst on first trigger via `_do_transfer()` (not one-unit-per-trigger) (bgx verified)
- Repeat mode with FIFO A/B for audio (integrated — DMA writes to FIFO registers)
- Timers 0-3 with prescaler (1/64/256/1024) and cascade mode
- Timer overflow detection and reload

### ✅ Wave 8: Input System - COMPLETE
- KEYINPUT register (0x04000130) — 10-bit keypad state
- KEYCNT register (0x04000132) — interrupt conditions
- 8-bit and 16-bit read support

### ✅ Wave 9: Phase 16 Fixes - COMPLETE
- IWRAM CFG BFS discovery (FlashSpeedTestROM fixed)
- 0x03000128 trampoline removal
- read_u8 MMIO & 0xFF fix
- VBlankIntrWait IF clear
- IRQ register save/restore R0-R3/R12
- Banked register System mode 0x1F

### ✅ Wave 10: Test Framework — PARTIAL
- Rust-based automated testing with 91 ROMs configured
- **Smoke tests**: 91/91 passing (100%)
- **ScreenshotGolden tests**: WIRED — 91 f60 goldens in `test-reports/goldens/` (glob-driven), compared via `scripts/verify/regress_all.sh` (full regression) and `ScreenshotGoldenVerifier` (Rust). Golden path: `test-reports/goldens/{rom}_f60.png`. 31 additional agb_* ROMs configured in test-roms-config.toml (allowlist-gated, pending devkitARM).
- **Manual golden matches**: PASS means <=5% of pixels differ; 5-30% is MARGINAL, not certified. Run `python3 scripts/run_tests.py --level 3 --parallel 4 --strict` for the current counts — a hard-coded count here goes stale in one sweep.
- **ScreenshotMgba tests**: 91 ROMs configured (all ROMs — V1 milestone complete, all Smoke ROMs promoted)
- **Golden coverage**: closed by the V1 promotion — all 91 ROMs run ScreenshotMgba with goldens at `test-reports/goldens/` (158 unique golden names incl. legacy forms); the 83/8 L3 record is the pixel-diff over the full fleet.
- Verifier types in config: Smoke, ScreenshotGolden, EWRAM, Assertion, Performance, Coverage
- Smoke + ScreenshotGolden verifiers exercised
- Parallel execution (4 workers)
- JSON/JUnit report generation

---

## 3. Test Results

### Smoke Tests (Transpile + Syntax)
```
Total: 91 ROMs
Passed: 91 (100%)
Failed: 0
```

### Visual Verification (ScreenshotGolden vs mGBA)
```
Total: 91 ROMs (2026-11-28 verification)
L3 PASS: 79
L3 MARGINAL: 12
L3 FAIL: 0
L3 INCONCLUSIVE: 0
SKIP: 0
```

### Golden Screenshot Coverage Audit (2026-10-03, updated 2026-11-04)
- **Total f60 golden files**: 91 in `test-reports/goldens/`
- **ScreenshotMgba test ROMs**: 91 (all ROMs — V1 milestone complete, all Smoke ROMs promoted)
- **Golden coverage**: 91/91 (100%)
- **V1 milestone (2026-11-03):** All 81 Smoke ROMs promoted to ScreenshotMgba. Zero SKIP ROMs remain.

**Level 2 (Assertion Text) Results:** 82/82 PASS (2026-11-06 sweep). Includes status-irq-dma (CpuFastSet mask fix), dispcnt-latch (IRQ return alignment fix), and all L1 ROMs.

---

## 4. Known Limitations

### Timing Model Limitations
- **1 instruction = 1 cycle**: Real ARM7TDMI averages ~3 CPI (cycles per instruction). The transpiler treats 1 instruction = 1 cycle, making instruction-count-based timing run ~3x faster than real hardware. Affects ROMs that drive timing via instruction counts (e.g., proposal_proposal-demo fade-in animation).
- **Timer clocking formula `4 * instructions + 960` per scanline is 4.76x too fast** compared to PPU's 1:1 model (1227 instr/scanline = 1232 cycles).
- **No IRQ entry latency**: GBA has 2-4 cycle IRQ entry latency. The transpiler delivers IRQs instantly with zero latency. Affects irq_delay.gba (45.73% diff).
- **No sub-scanline DMA timing**: PPU advances one scanline per instruction budget, not per cycle. See [`test-roms.md#mode2gba`](reference/test-roms.md#mode2gba) for affected ROMs.

### CFG Builder Limitations
- **C++ vtable dispatch resolution**: FIXED (commit b2dbee8). CFG builder now scans ROM for runs of ≥8 consecutive 4-byte values matching Thumb function pointer pattern, validates as code, and adds as branch targets. Found 14 new targets in fantasy-knight, all 24 vtable functions discovered. Zero regressions across 91-ROM L3 sweep.

### Known Codegen Bug Classes
- **F106: BL-split bug** — 32-bit Thumb BL instructions incorrectly split into two 2-byte dispatch entries, creating mid-instruction block boundaries. Affects all ROMs with Thumb BL calls. Fixed in cfg.rs to merge BL prefix/suffix pairs.

### Smoke Test Failures (Historical)
- **helloAudio.gba**: RESOLVED — F45 fix (SWI halt + IRQ IF clear) → PASS (0% diff)
- **rates.gba**: RESOLVED — F46 fix (MUL decode + CRT0) → PASS (3.65% diff)

### Visual Verification Failures (0 ROMs)
- Suite has 0 FAIL. fantasy-knight is PASS 1.08% (F501-v3 ROM-fetch fix solved the rotation-phase class; F518's 5 PPU fixes brought it from 39.88% to 14.33% MARGINAL).

### Architecture-Limited ROMs (require major feature work)
- **mode2.gba**: See [`test-roms.md#mode2gba`](reference/test-roms.md#mode2gba) for current status and root cause.
- **fantasy-knight.gba**: PASS 1.08% (F501-v3 ROM-fetch fix; F518's 5 PPU fixes brought it from 39.88% to 14.33% MARGINAL).

### Recently Fixed (2026-09-01)
- **blindjump_BlindJump**: PASS at 9.39% diff. Root causes: (F54) Thumb format-7 selector used bit 12 + bits 11-10 instead of bits 11-9, mis-decoding all register-offset load/store; (F12) DISPSTAT read path used stale Python attrs instead of the live MMIO buffer `io[4]/io[5]` that `step_scanline()` writes. Size tracked as F64.

### SKIP
- Zero ROMs skipped — zero-skip policy in effect. All 91 ROMs verified at L3.

### Implemented — Not Hardware-Verified
- **PPU Mode 1 (affine)**: FUNCTIONAL but visually UNVERIFIED (F252 added 5 unit tests, all PASS — no Mode 1 ROM exists locally)
- **PPU Mode 5**: Implemented, unit tested (test_ppu_rendering.py)
- **Windows/Alpha Blending/Mosaic**: IMPLEMENTED (window_midframe verified; sprite-hmosaic MARGINAL 10.99%)
- **Sprite rendering**: Implemented; sprite-hmosaic MARGINAL 10.99%, proposal_proposal-demo MARGINAL 7.94% (phase-class band shift, F501)
- **Audio synthesis**: Infrastructure exists, some verification (helloAudio PASS 0% diff, song PASS 1.12% diff, rates PASS 3.65% diff)
- **RTC**: NOT instantiated in codegen (rtc.py exists but never used; rtc-demo's PASS is a ROM-data artifact — its RTC registers live at ROM 0x08000100, not MMIO)
- **Per-instruction IRQ delivery**: IMPLEMENTED (irq_delay MARGINAL 6.35%, F501 clock-class)
- **Automated ScreenshotGolden**: 91 goldens in `test-reports/goldens/` (glob-driven); 31 additional agb_* config entries allowlist-gated pending devkitARM

---

## 5. Build & Test Commands

```bash
# Build transpiler
cargo build --release

# Transpile a ROM
cargo run -p gbatopy-cli -- pipeline --rom test_roms/roms/stripes.gba --output /tmp/stripes.py

# Run generated Python
python3 /tmp/stripes.py --headless --frame=60 --screenshot=/tmp/stripes.png

# Verify screenshot
python3 scripts/verify/compare_screenshots.py -s /tmp/stripes.png /tmp/stripes_transpiled.png --threshold 30

# Run all smoke tests
./scripts/run-all-tests.sh

# Run specific ROM test
python3 scripts/run_tests.py --level 3 --rom stripes
```

---

## 6. Next Steps (Priority Order)

1. **C8/F25a: ELF .init_array constructor processing** — CLOSED: .init_array processed by ROM CRT0, not runtime; 0x030000FC was typo for 0x03007FFC IRQ ptr
3. ~~**C10/F27: PPU BG mosaic for Mode 2-5**~~ — ✅ FIXED: `_apply_mosaic()` calls added to Mode 2 (BG2/BG3), Mode 3, Mode 4, Mode 5 renderers
4. ~~**C11/F28: BIOS SWI LZ77/Huff/RL decompression**~~ — ✅ FIXED: LZ77, Huffman, Run-Length decompression rewritten against mGBA reference; verified with functional test loading compressed data into EWRAM
5. ~~**C12/F29: swi_intr_wait IF wake check**~~ — ✅ FIXED: `IntrWait` now checks IF before halting (R0=1 mode consumes pending IRQ)
6. ~~**C16: MMIO strict width/mask audit**~~ — ✅ DONE: 3 bugs fixed (DMA read high-byte, write_u8 full MMIO dispatch, timer read high-byte); runtime suite green, line_timing canary PASS
7. ~~**F54: blindjump codegen correctness**~~ — ✅ FIXED: Thumb format-7 selector bits 11-9 (was bit 12 + bits 11-10); DISPSTAT read uses MMIO buffer. PASS at 9.39% diff. Size tracked as F64.
8. ~~**Generate goldens for 2 NEW ROMs** (gbarcade, bpcore_BPCoreEngine)~~ — ✅ DONE: Both ROMs have goldens and pass visual verification
9. ~~**numba JIT (future work)**~~ — ✅ NOT NEEDED: Performance target of 60 FPS exceeded without JIT (see perf_canary.sh for bounded measurement). The 209.3 FPS headline was historical; current performance is verified via frame 10/60 canary tests. numba remains available behind `--jit` flag if future ROMs need even higher throughput.
10. **F14: N/S-cycle memory access timing — PERMANENTLY DEFERRED (KILL)** — Oracle analysis (92% confidence) found that adding cycle-accurate memory timing violates all 5 runtime invariants. Zero failing ROMs require cycle-accurate timing. Full analysis in `WORKPLAN.md`.
11. **F40: Link cable transfer — DEFERRED** — No ROM in the test suite exercises real link-cable data transfer. The runtime implements SIO registers (`serial.py`) for read/write compatibility, but no actual link-cable peer-to-peer transfer logic exists.

---

## 7. Project Statistics

| Metric | Value |
|--------|-------|
| Rust source lines | ~15,000 (across 3 crates) |
| Python runtime lines | ~9,800 (memory.py + ppu.py + cpu.py + arm7tdmi.py + input.py + bios.py + save_state.py + hooks.py + timers.py + dma.py + apu.py + interrupts.py) |
| Test ROMs | 91 |
| BIOS handlers | 21 live (measured 2026-12-02 with `grep -c 'def swi_' crates/gbatopy-cli/assets/gba_runtime/bios.py`) |
| ARM instructions | ~160 unique opcodes |
| Thumb instructions | ~60 unique opcodes |
| Test pass rate | see the latest `test-reports/run_*.json` — the suite now reports PASS (<=5% pixel diff) and MARGINAL (5-30%, not certified) separately. Do not quote a snapshot count as current. |
| Build time | ~30s (release) |
| Transpile time | ~1-5s per ROM |

---

## 8. Performance Audit (2026-09-11)

### Generated Python Output Size

Sample line counts from transpiled ROMs in `/tmp/` (audit 2026-09-11):

| ROM | Lines | Size (bytes) |
|-----|-------|--------------|
| LinkCable_basic | 84,738 | 3.24 MB |
| LinkCable_full | 129,483 | 4.94 MB |
| LinkCable_stress | 108,088 | 4.33 MB |
| LinkUART_demo | 82,540 | 3.11 MB |
| cascade7 | 99,647 | 4.45 MB |
| fantasy-knight | 131,553 | ~5.2 MB (estimated) |

**Total generated Python in /tmp/:** ~504K+ lines across measured ROMs

**Latest samples:**
- cascade7: 99,647 lines
- fantasy-knight: 131,553 lines (largest measured)
- Combined sample: 231,200 lines from 2 ROMs

**Observations:**
- Generated files range from 80K-130K lines per ROM
- File sizes range from 3-5 MB per ROM
- Larger ROMs with more code blocks produce proportionally larger output
- Block merging (Wave 1) — measure code size reduction per ROM with `target/release/gbatopy-cli pipeline --rom <rom> --output /tmp/<rom>.py` and compare function counts

### Numba JIT Usage

**Status:** Infrastructure present but **NOT ENABLED** in production

Numba is referenced in 4 runtime files:
- `arm7tdmi.py` - CPU core JIT decorators
- `ppu.py` - PPU rendering JIT decorators  
- `apu.py` - Audio channel JIT decorators
- `numba.py` - Optional numba JIT shim with graceful ImportError fallback

**Implementation:**
- Graceful fallback when numba not installed (no-op decorators)
- `set_numba_enabled()` and `is_numba_available()` APIs exist
- JIT compilation gated behind opt-in flag

**Why not enabled by default:**
- Breaks standalone output requirement (numba is a runtime dependency)
- Deferrable optimization (F99) — defer until transpiler output format stabilizes
- Current performance acceptable for testing/development use cases

**Potential impact:**
- F52 profiling shows `read_u16` + `dict.get` dominate runtime (4.76s/2.3M calls)
- JIT-compiling memory access hot path could provide 10x speedup
- Recommended as future optimization behind `--jit` flag

---

**Status**: IN ACTIVE DEVELOPMENT — core transpiler works end-to-end; remaining work focuses on PPU edge cases, audio synthesis, and runtime hang diagnosis

## Appendix: Phase 16/17 Runtime Fixes (2026-08-04 to 2026-08-17)

These fixes brought the test suite to initial L3 (Visual) verification baseline. Current status (2026-11-06): 88 PASS / 2 FAIL / 1 INCONCLUSIVE / 0 SKIP out of 91 ROMs.

### Phase 16 (2026-08-04 to 2026-08-13)

| Fix | ROM(s) | Impact |
|-----|--------|--------|
| ARM BX Rn bug | burst-into-tears, nes, reload, 128kb-boundary | Indirect branch via register now works |
| Timer fractional accumulator | haltcnt | Timer precision matches hardware |
| LDR-literal alignment mask | basic-timing, start-stop | `(PC+4) & !3` applied to literal loads |
| _deliver_irq re-entry guard | cancel-irq-if, irq-delay, status-irq-dma | IRQ handler cannot re-enter itself |
| CFG literal pool detection | dispcnt-latch, force-nseq-access, ram-access-timing | Data pools skipped in BFS traversal |
| IE/IF/IME sync | cancel-irq-if, status-irq-dma | Interrupt enable/flag/ack properly synchronized |
| IWRAM execution dispatch | vram-mirror | Code at 0x03000000-0x03007FFF executes correctly |
| PPU MMIO read dispatch | dispcnt-latch | DISPCNT reads via _dispatch_hal_read |
| io[] DISPCNT byte swap | window_midframe | Byte order matches hardware |
| Thumb dispatch routing | reload | Thumb→ARM mode switches correctly |
| CPSR/SPSR banking | cancel-irq-ie | Mode-specific status registers preserved |
| N/S timing | force-nseq-access, ram-access-timing | N and S cycle timing matches hardware |
| Sprite_list memory leak | All ROMs >60 frames | No more OOM on long runs |
| OBJ mosaic implementation | sprite-hmosaic | Object mosaic effect renders |
| Window register addresses | window_midframe | Window regs at correct MMIO addresses |
| Alpha blend second target | All blend ROMs | Blend target B selected properly |
| Brightness first-target only | All brightness ROMs | Brightness affects target A only |
| DMA Audio FIFO A/B | song, rates | Audio DMA FIFOs dispatch to APU |
| SRAM address mapping 0x0E000000 | Save ROMs | SRAM at correct Game Pak address |
| CP/CPUT/CPUSet fill-mode bit 24 | 1024-transfer-loop, openbus-cpu, spsr | DMA fill mode toggled by bit 24 |
| VBlank IRQ once-per-entry | All IRQ ROMs | IRQ fires exactly once per VBlank |
| IRQ Thumb-bit preservation | irq-delay, status-irq-dma | T-bit kept across IRQ entry/exit |

### Phase 17 (2026-08-14 to 2026-08-17)

| Fix | ROM(s) | Impact |
|-----|--------|--------|
| F44 IWRAM CFG BFS discovery | FlashSpeedTestROM | IWRAM-resident code discovered and emitted |
| F45 0x03000128 trampoline removal | FlashSpeedTestROM | Spurious trampoline no longer generated |
| F46 read_u8 MMIO & 0xFF mask | cascade7, fantasy-knight | 8-bit MMIO reads masked correctly |
| F47 VBlankIntrWait IF clear on unhalt | cascade7, fantasy-knight | IF bit cleared after halt loop exits |
| F48 IRQ register save/restore | fantasy-knight | R0-R3, R12 preserved during IRQ |
| F49 IRQ return mid-scanline | fantasy-knight | _irq_return_pc checked immediately |
| F50 Banked register System mode 0x1F | fantasy-knight | System mode (0x1F) mapped in _switch_mode |
| F51 cascade7 indirect BX Rn CFG | cascade7 | LDR Rd,[Rn,Rm] + BX/BLX Rm thunk discovery |
| F53 Skyland IWRAM circuit-breaker | Skyland | code validity filter + min copy size |
| F55 APU FIFO A/B DMA dispatch | song, rates | Audio FIFO A/B DMA MMIO implemented |
| F56 Deduplicate _deliver_irq | All IRQ ROMs | Shared const body, no more dual copies |
| C0 Remove embedded runtime | All ROMs | gba_runtime_embedded.py deleted (10,924 lines) |

### Phase 18 (2026-08-31 to 2026-09-01)

| Fix | ROM(s) | Impact |
|-----|--------|--------|
| F14b Halt wake IME requirement removed | line_timing | SWI 0x02 (Halt) no longer requires IME=1 to wake; 0%→23.92% content match |
| F14b codegen SWI halt block-break | line_timing | Transpiled blocks emit `if _cpu_halted: return` after `swi_handler(N)`; prevents rest of block executing after HALT before main loop detects halt. 26.89% diff, PASS |
| swi_cpufastset count mask | status-irq-dma | Missing `& 0x001FFFFF` count mask in bios.py CpuFastSet caused timeout (130s→4.9s) |
| CFG final-sweep seed validation | All ROMs | Requires consecutive valid decodes to filter audio data pools from BFS |
| CFG BFS deduplication | All ROMs | Eliminated duplicated BFS loop in cfg.rs |
| ARM SWP/SWPB routing + _set_nz + long-multiply flags | All ARM ROMs | SWP/SWPB correctly routed; _set_nz preserves T-bit; UMULL/SMULL/UMLAL/SMLAL set flags |
| Pre-flight OOM guard | blindjump | Output size checked before write; prevents 2G OOM crash |
| C9/F26 Coprocessor silent-pass stubs | All ROMs | Coprocessor opcodes and unknown opcodes now raise NotImplementedError instead of silent NOP |
| IRQ return alignment mask | dispcnt-latch | ARM-mode MOV PC,LR masks LR to 4-byte boundary; return detection now accepts masked PC at 4 sites |
| Codegen exception-return cpsr.clear() fix | All IRQ ROMs | 4 exception-return paths (MOVS/SUBS/LDM PC^/ANDS PC) no longer erase SPSR dict entries; T-bit restored from SPSR |
| C12/F29 IntrWait IF pre-check | All IntrWait users | SWI 0x04 (R0=1) now checks IF before halting; consumes pending IRQ, sets R0=1, returns without halt. SWI 0x03 (Stop) separated from SWI 0x04 |
| C10/F27 BG mosaic Mode 2-5 | bitmap/affine ROMs | `_apply_mosaic()` calls added to Mode 2 (BG2+BG3), Mode 3, Mode 4, Mode 5 renderers; coordinates snapped before affine transform |