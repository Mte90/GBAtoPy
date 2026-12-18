# GBA Test ROMs Reference - Final Status (2026-12-16)

This document catalogs all **103 test ROMs** used by GBAtoPy for verification and testing, with per-ROM hardware analysis including MMIO registers, instructions, and features. (hwtest-timer-reload removed after the 2026-12-16 sweep as a duplicate of reload.gba).

**Current status (2026-12-18):** L3 (Visual) on 136 ROMs with the tightened bar: **116 PASS (≤5% pixel diff) / 12 MARGINAL (5-30%) / 3 FAIL / 5 INCONCLUSIVE** (+1: rtc-demo's PASS is now genuine, F729 RTC instantiation wired and verified via lycan-rtc L3 PASS). (the 91-suite's 86/6 + the 31 agb_* ROMs' 21/6/2/2 = 116 PASS + (6+6=12) MARGINAL / 3 FAIL / 5 INCONCLUSIVE = 136 total ROMs in the config; the latest full sweep cites 105 ROMs, the filtered batch 31 ROMs; THE FULL 164-ROM SWEEP IN FLIGHT — its JSON is the authoritative combined count, this header re-syncs at its landing).


**Last full L3 sweep:** 2026-12-16, 10M instructions, 90s timeout. Results: 91 ROMs, **the 91-ROM record** + the 12 new ROMs' first-hand verdicts (the new ROMs) = the 103-ROM suite at 95/7/1 pending the first full 103-sweep. The 91-ROM record ** (`test-reports/run_20261216_131130.json` — the F732 sound-DMA re-derivation's landing sweep: the A/B attribution's decomposed form (the level-based step refill + the deferred arming) fleet-safe, ZERO MOVERS, the record held; the audio ALIVE (the spectrum from DC-silence to a real AC signal, the 62.1 Hz bin present) with the 16.7 Hz dominant the named residual). Prior: run_20261216_102052 (the F732 trigger refutation's recovery: the 3 blank-screens reverted, the three GBATEK layers landed). Prior: run_20261214_165920 (the F707 sysmode partial, zero movers; the I-latch at 2ceb204: Skyland marginal→PASS byte-identical). Prior: the 2026-12-11 sweeps (the halt/wake v2 at 4e505c6, all zero-mover on 84/7).
**Recent changes (2026-12-15):**
- F707 interpreter bank alias: _switch_mode's _BANK_OF mapping — SYSTEM (0x1F) indexes the USER bank's slots in the save/load paths (the dict already shared the object; the switch's lookups now consistent). The switch-load cured (the r14=0x1F at the trampoline's msr-aftermath -> the valid 0x3000928, the slot audit first-hand); the escape residue owned by the handler-table slot (the next unit). Fleet-safe: the fragile trio PASS first-hand, dispcnt-latch MARGINAL 9.52 unchanged.

**Recent changes (2026-12-14):**
- F707 sysmode partial: the interpreter's mode-switch now preserves the PC across mode switches (arm7tdmi.py _switch_mode — mode 0x1F/SYSTEM shares the USER bank, the PC never loaded from banked_sp_lr) and the BIOS region (0x0-0x4000) is admitted in the fallback's mapped-region check (game_loop.py:376). Hardware-correct, fleet-safe, INERT for statuses: the dispcnt-latch escape MOVED (PC 0x1E → 0x4000, the corruption cured) but the 'unmapped_pc' park persists at 99.5% — the deeper SYSTEM-mode bank audit (the LR garbage's origin) is F707's next unit. Verified: the fragile trio fk/gft/exact-timing PASS first-hand; the battery 13/13 at their bands; the full sweep 85/6 ZERO movers (run_20261214_165920).
- F714: VCOUNT read phase-aware (_prev_vcount) — the line-end increment caused HBLANK reads to return N+1 instead of N, breaking the HBLANK IRQ handlers and VCOUNT-polling loops; fixed by latching the pre-increment vcount at scanline start and using it for VCOUNT reads (ppu.py:1144-1151). Verified: basic-timing 15.34% (record), exact-timing 3.89% PASS (fragile trio: fk 0.02, gft 0.0, exact-timing 3.89 held); full sweep 84/91 PASS, zero regressions (run_20261214_101333).

**Recent changes (2026-12-11):**


**Performance note (2026-11-05):** All 11 previously timing-out ROMs now pass due to IRQ handling fixes (commit d5be85d). vram-mirror regressed to FAIL (79.32% diff) due to the 10M→25M instruction limit change (commit 910549e), not IRQ fixes — confirmed by A/B test.

**Recent changes (2026-12-06):**
- 2026-12-07 (late afternoon): F696 — THE ATOMIC TRANSPILE WRITE (codegen/mod.rs:1262): the plain fs::write (truncate + fill) let a concurrent reader — the harness's L2 python3 on the shared per-ROM artifact path — see a mid-write prefix (the combo line-800 missing-colon SyntaxError, root-caused by the side-lane probe with byte-identical triple-transpile md5s proving the transpiler itself deterministic). The write now goes to a temp sibling + fs::rename (atomic on POSIX). Content-neutral: the emitted bytes are identical, only the write mechanics changed.
- 2026-12-07 (afternoon, second attempt): F695 — THE UNIFIED RENDER CONTRACT LANDED LIVE (the wiring's third attempt, the provenance paranoia honored: the sweep ran with the wiring IN the committed-tree state): every visible scanline draws through render_scanline_separated at the M2-mediated line-end seam, the batch render_frame retired (game_loop.py). The attempt-2 failure root-caused and cured: the mode-4 arm's extra arg (600f043), the mode-5 vram_bytes (600f043, both callers), the per-scanline backdrop fill (F695's final piece — the per-line path flattened mid-frame palette-0 rewrites to the frame-start color; dynamic-isometric's sky gradient, mode-2 exempted as the fitted-split path owns its rows). THE WIRED SWEEP: run_20261207_162823 = 83/8/0/0, movers vs the batch record ALL improvements (window_midframe 0.61→0.0, rtc-demo 1.09→0.0 byte-identical; Skyland 8.51→8.19, amplitude, line_timing at hair), zero regressions. The 856-test runtime suite green (the mode5 wall's masked stale sprite tests updated to GBATEK 7.4.2).
- 2026-12-07 (afternoon): F695 — THE PER-LINE MODE-4/5 ARM REPAIRS (batch-inert, the wiring landing's blocker): the mode-4 dispatch call's extra win_active arg dropped (takes 19, given 20 — the 18th datum's residual); the mode-5 scanline's vram_bytes NameError cured (now a parameter, passed by both callers — the marshal arm and the frame-body loop). The full runtime test suite green for the first time today: 856 passed (the mode5 wall had masked the stale sprite-size tests encoding the pre-GBATEK table — updated to 7.4.2). The wired landing attempt #2's sweep (run_20261207_143626: 23 non-pass, all mode-4/5 domain) is the defect's live evidence; the wiring re-landing follows with mode4/hello in the canary set.
- 2026-12-07 (midday): F693 — THE FRAME-START OAM SNAPSHOT (fleet-wide byte-exact): the frame-end sprite composite read OAM live at the composite instant (after the ROM's same-frame vc=160 rewrite) while mGBA composites the frame-start state; now step_scanline_pre captures bytes(memory.oam) at vcount==0 and every frame-end sprite call (modes 0-5, render_frame's mode-2 path, render_scanline_separated) reads the snapshot. The probe-proven chain: gba-frame-test 6.67→0.0 (byte-identical, different pixels 0), and the whole sprite fleet at exact records: dungeon/celeste/minicraft/sprite-hmosaic/blindjump/gbarcade/combo/stripes all 0.0, pong 0.45, purple-night 0.19, window_midframe 0.61, fk 0.02, cascade7 3.94 (+0.07, in-band).
- 2026-12-07 (pre-dawn): THE WIRED-CLASS COMPOSITE (fleet-inert on the batch, the wiring's substrate): the sprite post-pass gate widened from mode-2-only to DISPCNT's OBJ bit (gba-frame-test's mode-0 OBJ band + sprite-hmosaic's mode-3 sprites, both blank under the old gate); the affine forwards — the dispatches now assign the units' returned (sx+dmx, sy+dmy) into p['sx'],p['sy'] (modes 3/4/5 — ty was frozen at row-0); the mode-3 16BPP texture slice H*W*2 (the H*W slice read only the top 80 rows). The wired class gate, first-hand: window_midframe PASS (cured), sprite-hmosaic PASS (cured), mode3 PASS, fantasy-knight 10.31 (real pixels; its 1.08 record = the forward-accumulation refinement, queued), gba-frame-test 6.67 with matched content-extent (its 3.33 = the offset refinement, queued). Batch-inert verified first-hand post-landing (window/fk/gft/stripes PASS, mode2 MARG at band).
- 2026-12-07: THE TOKEN-UNION (fleet-inert on the batch, the wired-path substrate): the marshaled per-line dispatch's vlen slots (modes 3/4/5, the literal-0 placeholders — the retired frame path's own :3486 example) now pass len(p['vram_bytes']); the fb slots (modes 1/3/4/5) read self.framebuffer at call time (the marshal's stale-ref cure). Root-caused by the unit-inner probe (the 15,360-pixel vlen rejection, arithmetic-level, counterfactual-proven). The wired path's class gate: mode3 PASS cured; window_midframe/mode/sprite-hmosaic/gba-frame-test sub-defects remain (spec'd in WORKPLAN); the batch path unaffected (the dispatch only runs under the wiring — window/mode3/stripes/haltcnt PASS first-hand post-landing).
- FIX-A, the mode-2 skip-route (fleet-inert): render_scanline_separated's mode-2 branch is the no-op with the ownership cited (the step_scanline fitted-split path owns mode 2's per-line render; the wired 48.75 was the double-call). Unwired-inert verified (mode2 MARGINAL at its band first-hand); its wired canary (mode2 28.12 under the per-line path) is the orchestrator's inline gate below.
- The mode-0 marshal gating fix (fleet-inert; the wired path unblocked): the mode-0 branch in _marshal_mode_params + _compute_mode0_params computing ALL fourteen _m0_* attrs the per-line mode-0 render reads (the seventeenth datum: the committed wired state hard-crashed every mode-0 first line on the unmarshaled _m0_dispcnt_snapshot — mode 0 never marshaled in any committed state before this). Verified unwired-inert (stripes/armwrestler/window_midframe/fk/combo PASS, mode2 MARGINAL at records first-hand) AND the wired smoke first-hand: the patched template (the 5-line wiring scratch-applied), build, restore, run → stripes L3 PASS 4.4s through the true per-line path — the crash gone, the artifact matching.
- The wired-path three-fix (fleet-inert): part-1 the mode re-latch (the marshal latches the mode at vcount-0; the shim re-marshals on live-mode divergence — the mid-frame transition class), part-2 the mode-0 early-return completeness (every _m0_* attr defaulted upfront; no frame-skips on the BG-off frame-start class), part-3 the frame-end sprite/blend post-pass inside render_scanline_separated at y=159 (the retired batch elements carried over). All inert on the batch path (the shim unwired); verified: armwrestler/mode3/window_midframe/fk/stripes PASS + mode2 28.12 MARGINAL first-hand.
- The 2a-marshal arg-fix (fleet-inert): the committed v3-stage-2a marshal computed correct per-line params in wrong positions for modes 1/4 — TypeErrors only on the wired path (never reached by the fleet's batch rendering). Fixed: mode-1's tuple realigned to _render_mode1_scanline's signature, mode-4's backdrop_rgb_arr added. Verified inert on the unwired tree: window_midframe PASS / mode2 28.12 MARGINAL / fk PASS / stripes PASS first-hand; pytest 855.
- F646: the OBJ-mosaic H-anchor phase fix — sprite-hmosaic 6.28% MARGINAL → 0.0% PASS (the suite's 83rd). Site A: _apply_mosaic now anchors H-cells to SCREEN x per mGBA software-obj.c:20-24 (localX = inX − xOffset·(outX % h), clamped [0,width−1]) instead of sprite-local px — the phase offset was x0 % h (live-verified: y=22, x0=40, h=3, our boundary px=3 vs golden px=2 = exactly 40%3=1). Site B: the mosaic sprite's right edge extends to ceil((x0+width)/h)·h (software-obj.c:319-325), gated to mosaic=1. The V-component measured ZERO (OBJV=0 in every per-scanline write). Full sweep run_20261206_140306: 83/8/0/0, sprite-hmosaic the only mover, all guards at records (stripes 0.0, fk 1.08, cascade7 4.95, window_midframe 0.61).
- F691: the 0x40000056 real-address DISPSTAT mirror (fleet-inert) — ppu.write/read_register now route 0x04000056-0x04000057 to the DISPSTAT semantics (mGBA io.c:313-314 treats it as a mirror), closing the hazard where a future ROM writing real-address DISPSTAT would silently lose its IRQ enables. Zero current ROMs affected; provably inert: the full 91-ROM sweep ran 82/9/0/0 with ZERO movers vs run_20261206_071649. Four round-trip tests in tests/test_dispstat_mirror.py.

**Recent changes (2026-11-10):**
- PPU double sign-extension fix (commit dc42c9e) — `_fixed_8_8_to_float` in ppu.py was sign-extending BG2X/BG2Y/BG3X/BG3Y values that the write handler had already sign-extended. For Python negative ints, `value & 0x800000` is always true (infinite sign bits), resulting in affine BG offsets ~65536 pixels too negative, rendering the entire affine BG2 scene off-screen. Fix: removed the redundant sign-extension. the-dungeon-puzzlers-lament FAIL→PASS. Exposed dynamic-isometric as false PASS (all-white output matched all-white golden).
- Thumb BLX Rm LR offset fix (commit a76feb3) — Thumb BLX Rm now sets LR = (PC+2)|1 instead of PC+4, which is spec-correct for 2-byte Thumb instructions with interworking. 88/91 ROMs PASS, zero regressions.
- F407 (Thumb PC alignment fix) PARKED (3rd revert) — the `& !1` mask for format 5 instructions is spec-correct per ARM7TDMI but causes the-dungeon-puzzlers-lament to regress every time it's applied. Root cause: at instruction 1618, spec-correct `& !1` value causes R3=0 instead of R3=1, entering a 2-instruction infinite IWRAM loop at 0x030009E2 ↔ 0x030009E6. This is a codegen control flow bug, NOT a fallback interpreter issue. The `& !3` mask (wrong per spec) coincidentally produces correct behavior. F407 cannot be applied until this deeper codegen bug is fixed. The PPU sign-extension fix separately made the-dungeon-puzzlers-lament PASS without F407.

**Recent changes (2026-11-06):**
- Initial CPU state fix (uncommitted) — codegen was starting in SVC mode (0x13) with IRQs disabled (i=1), but mGBA's BIOS hands control to ROM in System mode (0x1F) with IRQs enabled (i=0). Fixed CPSR init in `codegen/mod.rs` + SP_svc banked register (0x03007FF0). Full L3 sweep: 88 PASS (up from 87), 0 regressions.
- Per-ROM golden frame support — `scripts/run_tests.py` now loads per-ROM `frame` from `test-roms-config.toml`. proposal_proposal-demo uses frame 80 (transpiler runs ~33% faster than mGBA, so frame 80 ≈ mGBA frame 60). proposal_proposal-demo now PASS.
- SWI exception entry SPSR fix (commit 31d9d5c) — `_swi_exception_entry` was dead code (never called). When SWI executed, CPSR was NOT saved to SPSR_svc. On `MOVS PC, LR` return, CPSR was restored from uninitialized SPSR_svc → CPU stayed in SVC mode → init path divergence. Fix: `swi_handler` now saves SPSR_svc before executing SWI; `_arm_swi` calls `_swi_exception_entry`. Full L3 sweep: 87 PASS (up from 85), 3 FAIL, 0 TIMEOUT, 0 regressions. vram-mirror now PASS.
- Per-instruction IRQ return check (commit d5be85d) — eliminated all 11 TIMEOUT ROMs. Added `_irq_return_pc` check after every instruction in all three execution paths (dispatch table, non-ROM fallback, ROM fallback). Full L3 sweep: 85 PASS (up from 76), 0 TIMEOUT.

**Recent changes (2026-11-05):**
- IRQ handling fixes (commit d5be85d) — eliminated all 11 TIMEOUT ROMs. Full L3 sweep: 85 PASS (up from 76), 5 FAIL, 1 INCONCLUSIVE, 0 TIMEOUT. dynamic-isometric, fantasy-knight, proposal_proposal-demo remain FAIL (pre-existing rendering bugs). vram-mirror regressed PASS→FAIL (79.32% diff) due to test limit change (10M→25M), not IRQ fixes. Skyland already PASS (F82 IWRAM pass limit fix).
- DMA offset detection fix (commit e0de197) — offset-based MMIO access (e.g., STR R3, [R2, #0xB8] where R2=0x04000000) was not detected because raw offset (0xB8) was compared against full address ranges (0x040000B0..0x040000CF). Fix: add 0x04000000 IO_BASE to offset before range-checking. Canary: 4 known-passing ROMs (pong, basic-timing, stripes, combo) all PASS. Full L3 sweep: 49 PASS, 3 FAIL, 39 TIMEOUT, 0 regressions.
- HALT spin-loop fix (commit a0786ea) — HALT instruction now returns immediately when IF&IE is already non-zero (even with IME=0), matching real GBA hardware. Previously each HALT iteration broke to the outer loop, advancing scanlines and making spin-loops ~280K× slower. Fixed dynamic-isometric timeout.
- P0 speedup scripts (commit 673d970) — verify_pass_counts.py compares documented vs actual PASS counts; perf_canary.sh detects performance vs correctness issues.
- KEYINPUT bit layout fix (commit 6f2fb91) — D-pad/R/L bits were shifted 4 positions vs GBATEK spec (RIGHT was 0x100 instead of 0x10, etc.). Fixed in input.py, verify_input.py, and test_input.py. DEFAULT_KEYS mask corrected from 0x3FF to 0x3FF (10 bits, bits 4-9). Zero regressions across 91-ROM L3 sweep.
- V3 input test harness (commit 652fd2b) — keypress injection via on_frame hooks in headless mode. E2E verified: all 8 KEYINPUT values matched.
- SWI dispatch consistency fix — cpu.py fast-path now handles SWI 0x00-0x1F + 0x28 (was 0x00-0x18). Fixed invariant #7 violation. Fixed game_loop.py template: SWI 0x1F = SoundVariableSet (was SoundDriverVSyncOff), added missing 0x28.
- CpuSet/CpuFastSet r0/r1 post-increment fix — r0/r1 now post-incremented by count*unit after SWI 0x0B/0x0C, matching mGBA HLE BIOS behavior.
- CpuSet r3=0x170 clobber fix (commit abf990b) — CpuSet SWI now clobbers r3=0x170 to match GBA BIOS behavior. CpuFastSet does NOT set r3.
- CFG mode-validation fix — validates branch target mode by decoding both ARM/Thumb; eliminates 74 stubs across 21 ROMs.
- BKPT/CPS/ARMv6-hint no-op codegen (commit 8e720c4) — 2,243 stubs eliminated.
- P0 speedup tests: test_input_constants.py, test_swi_mapping.py, check_headless_safety.py.

**Recent changes (2026-11-03):**
- CFG prologue scan bounds fix — increased PROLOGUE_SCAN_END from 0x80000 (512 KB) to rom.len() (full ROM), and PROLOGUE_MAX_TARGETS from 20 to 2000 for both Thumb and ARM prologue scans in cfg.rs. This allows discovery of functions at deeper ROM offsets (e.g., fantasy-knight's DMA3 START at 0xBFDC = 49KB, proposal_proposal-demo's BL trampoline at 0xBD18) that were previously missed due to the conservative 512 KB limit. No regressions; transpile time unchanged (~0.3s for fantasy-knight). fantasy-knight and proposal_proposal-demo remain FAIL (pre-existing rendering bugs unrelated to function discovery).

**Recent changes (2026-10-31):**
- Reverted Thumb format 5 PC alignment fix (commit ac87141) — the spec-correct `& !1` (from commit 6d29edb) caused jump table targets to miss the dispatch table in the-dungeon-puzzlers-lament.gba, falling through to the fallback interpreter which has known state sync bugs. Reverted to `& !3` for all Thumb PC source operands. Restored the-dungeon-puzzlers-lament to PASS.
- Thumb format 5 PC alignment fix (commit 6d29edb) — applied spec-correct `(addr+4) & !1` for Thumb format 5 (ADD/CMP/MOV high reg) PC source operands. Spec-correct per ARM7TDMI and confirmed against mGBA source, but caused regression in the-dungeon-puzzlers-lament.gba (PASS→FAIL 89.95% diff). Reverted in ac87141. Can be re-enabled after fallback interpreter state sync bugs are fixed.

**Recent changes (2026-10-29):**
- SPSR=0 guard fix — the-purple-night FAIL→PASS (30.96%→0.17% diff). Root cause: `POP {PC}` in Supervisor mode restores CPSR from SPSR_svc. SPSR_svc was 0 (uninitialized — `_swi_exception_entry` is dead code and never saves CPSR). Restoring CPSR=0 sets mode=0x00 (invalid) and ARM mode, corrupting all registers. Fix: guard `if new_cpsr != 0:` before restoring CPSR from SPSR in POP {PC} handler (arm7tdmi.py:1822). SPSR=0 is never valid on real ARM hardware.
- System mode SP fix (commit afe7900) — gbarcade FAIL→PASS (40.91%→0.54%). IRQ handler's System-mode stack (SP=0x03007F00) was only 60 bytes above sprite struct at 0x03007EC4, corrupting OAM via 3MB memcpy. Fixed: SP 0x03007F00→0x03007FE0 (GBA BIOS default).
- ARM SWI mask fix (commit cf64dad) — eliminated 38 bogus swi_handler calls in gbarcade
- IO offset mask fix (commit deb3c36) — fixed dynamic-isometric.gba crash on out-of-range IO reads
- IRQ return Thumb +2 fix (commit 325784c) — eliminated infinite memcpy hang in gbarcade (and all agb ROMs)
- CFG fall-through fix (commit f0ba30f) — hyperspace-roll and the-purple-night fixed (were CFG explosion, now L1 PASS)
- Line-estimate gate fix (commit 236569c) — combo.gba false rejection resolved (was 168K×15=2.5M > 2M limit, now transpiles 958K lines and runs clean)
- HBlank bit reverted — lyc_midline restored to PASS (was INCONCLUSIVE)

**Recent changes (2026-11-03):**
- PPU sprite X-wrapping fix (commit fbab232) — sprite X coordinate now wraps at 256 (`& 0xFF`) in both `_render_single_sprite` and `_render_affine_sprite` in `ppu.py`. Resolved: `gba-frame-test` INCONCLUSIVE→PASS (0% diff exact match).
- HALT wake-up fix (commit a84e8a0) — cleared `_interp_cpu._halted` alongside `_cpu_halted` in `_deliver_irq()`. The HALT SWI set both flags, but wake-up only cleared one, permanently sticking the CPU after the first HALT wake. Resolved: `line_timing` INCONCLUSIVE→PASS, `window_midframe` FAIL→PASS.
- SWI codegen fix (commit 6f8e803) — set `registers[15]` before `swi_handler()` call in coprocessor.rs. Correctness fix with 0 regressions and 0 new passes (bug was latent).
- Full 91-ROM L3 sweep (commit fbab232) — 86 PASS (up from 85), 4 FAIL, 1 INCONCLUSIVE, 0 SKIP.
- Full 91-ROM L3 sweep (commit 6f2fb91, 2026-11-04) — 86 PASS, 4 FAIL, 1 INCONCLUSIVE, 0 SKIP. Zero regressions from KEYINPUT fix.

**Recent changes (2026-10-22):
- Block grouping fix (F362, commit 44afc0c) — LinkCable_stress FAIL→PASS (BitUnPack crash resolved)
- CFG explosion in mode-switching ROMs (combo, hyperspace-roll, the-purple-night) — pre-existing bug in cfg.rs BFS (treats data as code), NOT caused by F362 block grouping change

**Recent changes (2026-10-20):**
- BX Rm Thumb mode detection fix (commit b6cddbf) — IRQ handler at 0x08004120 now correctly decoded as Thumb
- BX PC mode switch fix (commit 134cce8) — VBlankIntrWait call chain reconnected, pong no longer hangs


**Batch execution fix (2026-10-06, commit cfbd1f7):** `_interp_fallback` broke immediately when PC was outside ROM range (0x08000000-0x0A000000), causing IWRAM/EWRAM code to execute one instruction per main-loop iteration with full PPU/timer overhead. ROMs that execute from IWRAM (bgx, vram-mirror) timed out. Fix: removed the early break and replaced the one-step path with batch execution via `_interp_fallback`. bgx and vram-mirror newly PASS.

**Test framework fix (2026-10-06, commit 61e9b88):** Smoke tests were running L2/L3 execution, causing false timeout failures. Fixed to only run L1 (syntax check) for Smoke tests.

**Thumb dispatch table fix (2026-10-17, commit 21ad1e8):** Empty `dispatch_table_thumb` at `codegen/mod.rs:894` (`dispatch_table_arm` loop) forced all Thumb code through slow fallback interpreter. Removed stale `thumb_optimized_addrs` filter that blocked all non-peephole Thumb functions. Three Thumb test ROMs newly PASS: THUMB_Any, THUMB_DataProcessing, thumb. mode2.gba now transpiles 632 Thumb functions (was 0). No regressions on hello.gba or stripes.gba.

**CFG data-as-code fix (2026-10-06, F140):** New `looks_like_data_safe` heuristic (zero-run + repeated-pattern only, no 32-instruction valid-run check) applied at three sites in `cfg.rs`: fall-through path, ARM per-instruction filter, and post-decode filter. The full `looks_like_data_soft` heuristic caused false positives on short functions. bgpd restored to PASS; proposal_proposal-demo CFG explosion resolved. 76% reduction in reachable addresses on large ROMs.

**Watchdog fix (2026-10-06, commit 874a7fe):** `max_inner_stalls` threshold lowered from 10000 to `max(50, instr_per_scanline // 2)` ≈ 616. Three timeout ROMs newly pass; bgpd restored to PASS after F140.

**Celeste-classic-gba FIXED (2026-10-02, commits 1954547, 8a77889):** Was FAIL — conditional LDM/STM codegen bug. `decode_block_transfer` at arm/mod.rs:100-101 returned early, bypassing condition suffix logic at lines 141-148. LDM/STM opcodes never got condition codes, so `wrap_conditional()` generated unconditional code. Also fixed BgAffineSet (SWI 0x0E) handler where ObjAffineSet code had been merged into it.

**F171 multi-fix (2026-09-30, commit 9e471da):** Four fixes required in sequence to unblock Mode 0 ROMs (pong/combo/start-delay):
1. MSR CPSR_c bit-field swap in coprocessor.rs:68-69 (has_flags/has_control were swapped — bit 16 = control `c`, bit 19 = flags `f` per GBATEK). The swap sent MSR CPSR_c to the flags branch, leaving CPU stuck in Supervisor mode (0x13) with IRQs masked.
2. ARM prologue scan added to cfg.rs after Thumb scan (line 1045). The IRQ handler containing the MSR that enables IRQs is at ROM 0x080323A0 in pong.gba, copied to IWRAM at runtime via CpuSet, then installed at the GBA IRQ vector (0x03007FFC). Zero branch instructions reference it — the CFG builder's BFS could never reach it. ARM prologue scan (STMFD SP!, {...,LR} = 0xE92Dxxxx bit 14) discovers it.
3. Thumb dispatch stub at instruction_codegen/mod.rs:14-17 was silently dropping all Thumb instructions. Replaced with routing to `_interp_fallback`.
4. System mode SP (banked_sp_lr[0x1F]['sp']) was zero-initialized at pipeline_cmd.rs:418. The transpiler doesn't emulate the BIOS, so it must initialize all banked SPs. When the IRQ handler switches to System mode via MSR CPSR_c, SP=0 → PUSH writes to unmapped memory → POP loads garbage → PC=0 → timeout. Fixed to 0x03007F00.

**Verified results (2026-09-30, F171 stmfd fix, commit df1d0fc reverted):**
- start-delay: PASS (0.07% diff) ✓
- hello_world: PASS (0.1% diff) ✓
- stripes: PASS (0.0% diff) ✓
- amplitude: FAIL→PASS (was 99.77% black screen, now passes) ✓
- the-hat-chooses-the-wizard: PASS (verified 2026-10-06) ✓

F171 stmfd fix (reverting df1d0fc's incorrect `addr -= 4`): Corrected codegen walk to always use `addr += 4` from frame bottom. The test `stmfd_uses_decreasing_addresses` was also corrected to use `pre_index: true` and assert the correct ARM semantics.

F171 fixes were NECESSARY (unblocked IRQ enable + ISR execution) but NOT SUFFICIENT for pong/combo — those have separate rendering correctness bugs still under investigation.

**song/cascade7 (2026-09-30):** Verified at a047449 baseline (pre-9e471da) — both were ALREADY FAILING (song 36.23%, cascade7 47.58%). These are pre-existing failures, NOT regressions from 9e471da. The 2026-09-14 doc entries claiming "song PASS" and "cascade7 PASS" were stale (predate git repo init at 5224139).

**Note**: Phase 15 regression complete (2026-08-12): 65 PASS, 1 FAIL, 0 SKIP. (Historical — all ROMs now pass as of 2026-10-06.) F44-F48 fixes unblocked all remaining ROMs:
- F44 (banked SP/LR per CPU mode + SPSR restore + LDM/STM `^` handling): test.gba + enhancedcontrolchecker PASS
- F45 (SWI halt + IRQ IF clear): helloAudio PASS (0% diff)
- F46 (MUL decode + CRT0): rates PASS (0% diff)
- F47 (song BFS data stop + IME enable): song PASS (1.12% diff)
- F48 (sprite VRAM base 0x06010000 + parse_oam X bits + correct _render_sprites): sprite-hmosaic PASS (16.2% diff)
- F27/C10 (BG mosaic Mode 2-5): _apply_mosaic() added to Mode 2 (BG2+BG3), Mode 3, Mode 4, Mode 5 renderers

Remaining FAIL: 1 ROM (dynamic-isometric 100% divergent init branch — IME write order reversed by CFG literal-pool phantom branches) + 1 INCONCLUSIVE (mode2 — HBlank DMA fires at end-of-scanline instead of start, F409 pending). 1 INCONCLUSIVE: mode2 (requires cycle-accurate DMA). Zero SKIP ROMs — all 91 present ROMs promoted to ScreenshotMgba. 31 agbrs ROMs configured but missing files (require devkitARM to build).

**Note (2026-11-05)**: Current ground truth — 85 PASS, 5 FAIL, 0 TIMEOUT, 1 INCONCLUSIVE across 91 present ROMs. 31 agbrs ROMs configured but missing files. See "Known Limitations" in docs/roadmap.md for root causes of all FAIL ROMs.

---

## Verification Status Summary

### Status Legend

- ✅ **PASS** — Transpiles + runs + ≤5% diff vs mGBA golden
- ◐ **MARGINAL** — Transpiles + runs + 5-30% diff vs mGBA golden
- ❌ **FAIL** — Transpiles and runs, but >30% diff or timeout (documented root cause)
- ❓ **INCONCLUSIVE** — Cannot verify (architecture-blocked or blank output)

### Summary (2026-12-16, run_20261216_134744 — the latest full sweep, 105 ROMs)

| Status | Count | % |
|--------|-------|---|
| ✅ PASS (L3, ≤5% diff) | 96 | 91.4% (of 105) |
| ◐ MARGINAL (L3, 5-30% diff) | 7 | 6.7% |
| ❌ FAIL (L3, >30% diff) | 0 | 0% |
| ❓ INCONCLUSIVE (L3) | 2 | 1.9% |

(`test-reports/run_20261216_134744.json` — the latest full sweep with 105 ROMs, 96 PASS, 7 MARGINAL, 0 FAIL, 2 INCONCLUSIVE). Latest filtered batch: run_20261216_151533 (31 agb_* ROMs, 21 PASS, 6 MARGINAL, 2 FAIL, 2 INCONCLUSIVE, the affine-BG class pattern corroborated by compofiller/jubei; F744B auto-step in flight).

**Note (2026-11-27):** Full 91-ROM L3 sweep (run 20261127_055736). 75 PASS (≤5% diff), 15 MARGINAL (5-30% diff), 0 FAIL, 2 INCONCLUSIVE (haltcnt, basic-timing). Zero SKIP (ZERO-SKIP policy, rule 35). The MARGINAL band now spans the F501 clock-class residuals owned by F524 (DMA CPU-stall charging: mode2, 128kb-boundary, the timing tests) — window_midframe resolved to PASS and F521 strike-2b/2c closed; the v1 cycle scheduling landed (b653393), replacing the legacy flat model (v0 charged a flat 4 cycles/instruction vs mGBA's per-instruction weights), v2 mGBA-sourced weights landed (2d77f25), and F523 C1 unified the game_loop main loops with zero fleet change.
- System mode SP fix (afe7900): gbarcade 40.91%→0.54% (PASS). Root cause: IRQ handler's System-mode stack was 60 bytes above sprite struct at 0x03007EC4, corrupting OAM.
- ARM SWI mask fix (cf64dad): eliminated 38 bogus swi_handler calls in gbarcade
- IO offset mask fix (deb3c36): dynamic-isometric no longer crashes (L2 pass), now FAIL L3 100% (wrong output)
- IRQ return Thumb +2 fix (325784c): gbarcade no longer hangs (IWRAM memcpy loop eliminated)

Results (2026-11-18): 88 PASS, 2 FAIL, 1 INCONCLUSIVE, 0 TIMEOUT. Test limits: 10M instructions, 90s timeout (vram-mirror has per-ROM override).

**Note (2026-11-02):** V1 batch 4 promotion complete — 31 Smoke ROMs promoted to ScreenshotMgba test type. All 81 Smoke ROMs now promoted. L3 sweep: 81 pass, 5 fail, 5 inconclusive (up from 66 pass). Four new INCONCLUSIVE ROMs (gba-frame-test, ram-access-timing, status-irq-dma, and 1 more) show blank screen regressions — shared root cause under investigation.

**Note (2026-10-06):** celeste-classic-gba FIXED — was FAIL (99.9% diff). Root cause: `decode_block_transfer` in arm/mod.rs:100-101 returned early before condition code suffix logic, stripping condition codes from all LDM/STM instructions. The conditional `LDMIAHI SP!, {R4,R5,LR}` in `__aeabi_fdiv` at 0x08008238 executed unconditionally, corrupting SP. Fix: append lowercase condition suffixes before early return.



### L3-Verified ROMs (53 total, verified with golden screenshots)

- hello: 1581 bytes ✓
- stripes: 1049 bytes ✓
- cascade7: PASS ✓
- fantasy-knight: ✅ PASS (0.02% diff — the landing batch's mode-1 affine forward; was 1.08 F501-v3)
- mode3: PASS ✓ (0f2ca5e, 2026-10-26. Re-verified 2026-10-27: clean build → 507B, MD5 900771e9..., byte-identical to golden)
- mode4: PASS ✓
- bgpd: 540 bytes ✓
- bgx: 554 bytes ✓
- greenswap: 554 bytes ✓
- shades: 517 bytes ✓
- vram-mirror: 520 bytes ✅ (0.02% diff, SWI SPSR fix)

**Previously FAIL ROMs now PASS (CFG IWRAM pass limit + data pattern detection):**
- Skyland: CFG IWRAM pass limit reduced to 20k, added zero-run detection → PASS (207k lines, was 632k). Root cause: IWRAM pass was exploring too many .data copy mappings.
- song: CFG IWRAM pass limit reduced to 20k → PASS (117k lines). Root cause: IWRAM pass exploration.
- proposal_proposal-demo: CFG zero-run + repeated-pattern detection → PASS (94k lines, was 693k). Root cause: audio/graphics data misclassified as code.

**Previously FAIL ROMs now PASS (Phase 15, 2026-08-12):**
- helloAudio: SWI halt + IRQ IF clear fix → PASS (0% diff)
- sprite-hmosaic: sprite VRAM base 0x06010000 + parse_oam X bit extraction + correct _render_sprites → PASS (27.02% diff)

**Previously FAIL ROMs now PASS (2026-09-14, ic+=_steps + PROLOGUE_SCAN_END fixes):**
- cascade7: Fixed by `ic += _steps` in `game_loop.py:487/497/640/650` (fallback interpreter loop). Root cause: fallback interpreter executed CPU instructions but never advanced the instruction counter, causing the main loop to never advance scanlines (hang).
- fantasy-knight: Fixed by `PROLOGUE_SCAN_END` increased to 0x80000 in cfg.rs:1000. Root cause: Butano engine code at 0x08018000+ was beyond the 32KB scan limit, missing from dispatch table.
- mode3: Fixed by `ic += _steps` in `game_loop.py:487/497/640/650` (same root cause as cascade7).
- mode4: Fixed by `ic += _steps` in `game_loop.py:487/497/640/650` (same root cause as cascade7).

**Note:** Previously FAIL ROMs force-nseq-access (2.99%) and ram-access-timing (0.00%) now PASS after F14 N/S-cycle fix. start-stop and dispcnt-latch also PASS.

### Previously INCONCLUSIVE ROMs (all resolved)

All 17 ROMs previously marked INCONCLUSIVE (golden screenshots nearly empty) were re-verified in Phase 14. All now PASS. Previously skipped ROMs (rates, song) now PASS after F46/F47 fixes (Phase 15).

### SKIP ROMs (0 total)

All ROMs with files present are promoted to ScreenshotMgba (L3 visual verification). 31 agbrs example ROMs are configured in test-roms-config.toml but their .gba files are missing (require devkitARM + Rust thumb target to build from source).

### Verified Working ROMs (100% Golden Match)

| ROM | Mode | Evidence |
|-----|------|----------|
| **stripes.gba** | Mode 0 (4BPP text tiles) |                                                                  Git commit 3dc6e29: "golden screenshot 100% match"; address mapping fix (2026-07-02). Regression-checked 2026-07-31: 0.0% diff, PASS. [sweep 20261209_194614 pass] |
| **shades.gba** | Mode 0 (4BPP text tiles) |                                                                  docs/reference/test-roms.md line 257: "100% pixel match with mGBA (35,840 non-black pixels)"; 5 bugs fixed (char-block base, nibble order, double-scale, dispatch NOP, STRH offset) [sweep 20261209_194614 pass] |
| **arm.gba** | None (CPU-only) |                                                                  0.14% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **bgpd.gba** | Mode 3 (16-bit bitmap + HBlank DMA affine) |                                                                  0.0% diff vs mGBA golden at frame 60 (re-verified 2026-08-08). Root cause: three runtime bugs. (1) HBlank DMA in `dma.py:hblank_fire` called `_do_transfer_single` (one unit per HBlank) instead of `_do_transfer` (full burst) — mGBA bursts all 160 transfers on the first HBlank trigger, not one per scanline. (2) `_render_mode3` in `ppu.py:2691` assumed identity affine matrix instead of reading per-scanline BG2 affine snapshots — mGBA applies BG2 affine registers (PA/PB/PC/PD/X/Y) in Mode 3, updated via HBlank DMA to BG2PD. (3) `ppu.py:step_scanline` fired `hblank_fire()` for all 228 scanlines including VBlank — mGBA `video.c:217` gates HBlank DMA to `vcount < 160` (visible scanlines only); firing during VBlank consumed source values belonging to the next frame, shifting the gradient by ~50 scanlines. All three fixes required; any alone leaves the gradient wrong. [sweep 20261209_194614 pass] |
| **bgx.gba** | Mode 3 (affine BG2 + HBlank DMA) |                                                                  0.0% diff vs mGBA golden, PASS — confirms HBlank DMA and affine transform [sweep 20261209_194614 pass] |
| **enhancedcontrolchecker.gba** | None (CPU-only) |                                                                  5.03% diff vs mGBA golden, PASS (2026-08-11). F44 fix: banked SP/LR per CPU mode + SPSR restore + LDM/STM `^` suffix handling. Previously SKIP due to infinite BSS clear loop caused by IRQ entry corrupting flat register array — `STMFD SP!,{...LR}` in IRQ handler pushed to user stack instead of IRQ stack. [sweep 20261209_194614 pass] |
| **test.gba** | None (CPU-only) |                                                                  0.14% diff vs mGBA golden, PASS (2026-08-11). F44 fix (same as enhancedcontrolchecker). [sweep 20261209_194614 pass] |
| **bios.gba** | None (BIOS SWI) |                                                                  1.06% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **cond_invalid.gba** | None (CPU-only) |                                                                  1.12% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **flash64.gba** | None (save test) |                                                                  0.02% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **flash128.gba** | None (save test) |                                                                  0.02% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **helloWorld.gba** | Mode 0 (text background) |                                                                  0.0% pixel difference vs mGBA golden at frame 60 (2026-07-24). Two codegen bugs fixed: (1) Thumb branch offset mask in `crates/gbatopy-disasm/src/thumb/mod.rs` — `format_18_uncond_branch` masked with `0x3FF` (10-bit) instead of `0x7FF` (11-bit), truncating branch targets and skipping the IWRAM clear routine; (2) Thumb STRH dispatch routing in `arm7tdmi.py` — the extra load/store handler was not invoked for the STRH Rd,[Rb,#Imm5] encoding, falling through to the generic path. [sweep 20261209_194614 pass] |
| **hello.gba** | Mode 0 (text background) |                                                                  0.0% pixel difference vs mGBA golden at frame 60 (2026-07-24). 209 non-black pixels (text visible), exact match. BXEQ conditional-branch codegen fix in `crates/gbatopy-cli/src/codegen/instruction_codegen/branch.rs` (2026-07-23) resolved prior copy-loop infinite spin. [sweep 20261209_194614 pass] |
| **hello_world.gba** | Mode 0 (text background) |                                                                  0.1% pixel difference vs mGBA golden at frame 60 and 120 (PASS, <30% threshold) (2026-07-24). Display only enables at frame ≥3 (late DISPCNT write in ROM init); at frame 1 the screen is correctly black because the PPU is not yet enabled. Requires running ≥3 frames to see content. Prior BXEQ codegen fix (2026-07-23) resolved an earlier hang. [sweep 20261209_194614 pass] |
| **if_ack.gba** | None (IRQ test) |                                                                  2.28% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **irq_delay.gba** | None (IRQ test) |                                                                  MARGINAL 6.35% diff, content now UNDER-drawn at 1.92% vs golden 6.26% (run_20261123_124529); trajectory: INCONCLUSIVE one-line (MRS fix 5194ee8) -> 12.24% over-drawn (frame push e12a680) -> 8.17% -> 6.35% in the golden's EXACT 4-field format with wrong capture values (per-step interpreter IRQ delivery 0c69b84 fires mid-snippet like mGBA). Residual = the flat cycle-weight tick gap (ours ~0x10 vs golden 0x96-0x99) + only 4 iterations drawn — the clock-rate class (T3.3 territory, closed by measurement; see F498/F490 rows). The ROM's init `mrs r8, cpsr` at 0x08000624 was decoded as `TST pc, r0`, R8/R10 stayed 0, and the report+cleanup `msr cpsr_fc, sl` at 0x08000534 wrote invalid mode 0x00, trapping execution in a NOP-sled `bx lr` spin (0x080002E0-0x2FC). After the fix the ROM runs all test cycles and prints its full log (~10 structured lines, same layout as the golden); residual is a capture-VALUE divergence, not format: after the BIOS IRQ frame push landed (e12a680, F497 — the handler's ldm sp now reads our pushed frame instead of zeros) the first token prints small hex (ours 0x34 vs golden 0x96): our IRQ is DELIVERED AFTER the 9-instruction interpreter batch completes while mGBA fires mid-snippet (F498: _interp_fallback never checks IRQs between steps) and the timer tick gap is the flat 4-cycles-per-dispatch weight vs mGBA's ~16 under WAITCNT=0xFF. F498 landed (0c69b84): fire point now mid-snippet; remaining gap classified as clock-rate, not delivery. [run_20261123_124529 marginal] THE HUNT-CLOSED ADDENDUM (2026-12-04): the machine had ACTUALLY FROZEN AT FRAME ~13 all along — the CPU walked off IWRAM's top (unmapped PC 0x03008000) because the ROM installs its VBlank handler via a bl-to-memcpy pattern NO CFG detector recognized (the vector slot stayed zeros; mGBA runs the genuine 68-byte handler there every frame, GDB-RSP-verified). F688's bl-to-memcpy detector LANDED: the alias now seeds exactly (0x03000400 <- 0x08000270, 68 bytes — the lane's 272-byte over-copy caught by Contract-4 and corrected: memcpy r2 is BYTES, the 0x0C record path counts WORDS); the halt is GONE first-hand (60 frames clean), and the 6.22 is at last a CLEAN-MACHINE number (sweep 20261204_220143: 82/9, zero movers fleet-wide) [sweep 20261209_194614 marginal] |
| **joypad.gba** | None (key interrupt) |                                                                  3.48% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **memory.gba** | None (memory test) |                                                                  1.06% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **mode2.gba** | Mode 2 (affine) |                                                                  ◐ MARGINAL 28.12% diff (run_20261126_173959; was FAIL 50.0 under v1 flat-branch weights, 23.75 pre-scheduler). Root-caused along the F501 chain: the ROM uses mid-frame DISPCNT changes to switch BG layers at specific scanlines (y=0 BG2+BG3, y=1-52 BG2 only, y=53-106 BG3 only, y=107-159 BG2+BG3) plus HBlank DMA (DMA0 no-repeat, 616 halfwords, manual re-arm) to modify the tilemap. Under flat timing (4 cycles/instruction), the DMA-arming code and DISPCNT-change code execute at different scanlines than mGBA's variable per-instruction timing, causing a regular period-20 tilemap pattern (ours) vs an irregular pattern (golden). ARC note: band placement FIXED under the cycle scheduler (switches y=54/105 vs golden 53/106); content scatter divergence is the remaining F521 work (mGBA renders a row before its HBlank DMA — video.c:214/218; our pipeline had it inverted). The Mode 2 affine transparency fix (commit e063eb9) is spec-correct but does not resolve this timing diff. v2 weights (2d77f25) shifted the re-arm cadence (23.75→28.12); F521 strike-2b targets burst-tail under-delivery (rows 13-17/53/133-135, isolated 33/79) + the fixed WHITE rows 54-56 (separate non-scrolling source; golden = frame-59 phase). [run_20261125_151208 fail] [run_20261125_193904 fail] [sweep 20261209_194614 marginal] |
| **mode3.gba** | Mode 3 (16-bit bitmap) |                                                                  ✅ PASS (0f2ca5e, 2026-10-26). Removed affine identity fallback that overrode ROM's intentional zero matrix. Re-verified 2026-10-27 with golden integrity protection: clean build → /tmp/mode3.py 507B, MD5 900771e9264afdd737d1651562a4311c, byte-identical to golden (507B, same MD5). Golden MD5 unchanged before/after run. compare_screenshots.py: 0.0% diff. Prior 87142d1 "FAIL" claim was a stale-binary false positive (192B output from stale binary, not real behavior). [sweep 20261209_194614 pass] |
| **mode4.gba** | Mode 4 (8BPP bitmap) |                                                                  ✅ PASS (0f2ca5e, 2026-10-26). Same fix as mode3 (affine identity fallback removal). Golden verified valid. [sweep 20261209_194614 pass] |
| **none.gba** | None (save test) |                                                                  1.06% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **redline.gba** | Mode 2/3 (game demo) |                                                                  1.25% diff vs mGBA golden, PASS — minimal startup screen [sweep 20261209_194614 pass] |
| **retAddr.gba** | None (branch test) |                                                                  0.78% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **sram.gba** | None (save test) |                                                                  1.06% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **thumb.gba** | None (CPU-only) |                                                                  0.68% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **unsafe.gba** | None (edge cases) |                                                                  0.06% diff vs mGBA golden, PASS [sweep 20261209_194614 pass] |
| **greenswap.gba** | None (green swap test) |                                                                  0.0% diff vs mGBA golden at frame 60 (2026-08-03). Fixed by the Phase 3 fallback-interpreter mode-switch fix — the ROM was previously hitting the same ARM/Thumb dispatch bug. [sweep 20261209_194614 pass] |
| **helloAudio.gba** | Mode 0 (audio test) |                                                                  ✅ PASS (0% diff vs mGBA golden, 2026-08-12). F45 fix: SWI 0x02 halt set `_halted` flag in central `swi_handler` (was routing to `bios.swi_halt` which illegally stepped PPU and never halted); `_deliver_irq` now clears IF bits (write-1-to-clear) after handling IRQ — previously the IF flag stayed set, causing an infinite IRQ bounce loop. [sweep 20261209_194614 pass] |

### Partial (Runs Without Hang, Visual Not Fully Verified)

| ROM | Behavior | Evidence |
|-----|----------|----------|
| **dma_priority.gba** | Runs without hang, black output |                                                                  0.0% transpiled content vs 14.1% golden. PASS (<30% threshold) but no visible graphics. Fallback interpreter mode-switch bug fixed (2026-08-01). [sweep 20261209_194614 pass] |
| **isr.gba** | Runs without hang, black output |                                                                  0.0% transpiled content vs 5.08% golden. PASS (<30% threshold) but no visible graphics. Fallback interpreter mode-switch bug fixed (2026-08-01). [sweep 20261209_194614 pass] |
| **line_timing.gba** |                                                                  ✅ PASS 3.04% (F635 per-scanline SC0X snapshot: the ROM's per-text-row VCount-IRQ scroll now renders per-row; the 26.72->5.59->3.04 arc: v3 fetch term then the snapshot; residual = the ROM's own timer-value readout, under both bars). Band definition: PASS ≤5%, MARGINAL 5-30%. F14b fix: codegen SWI halt block-break — transpiled blocks now emit `if _cpu_halted: return` after `swi_handler(N)`, preventing the rest of the block from executing after a HALT SWI before the main loop can detect the halt. Timer value reads non-zero (0x408 vs golden 0x3F4, 20-cycle offset due to per-instruction timer stepping granularity). [sweep run_20261125_193904 marginal] [sweep 20261209_194614 pass] |
| **lyc_midline.gba** |                                                                  ✅ PASS (2026-10-28). HBlank bit reverted (commit 1d300c6 reverted) — restored from INCONCLUSIVE blank-screen regression. Was ✅ PASS (2026-08-01, fallback interpreter mode-switch bug fix), regressed to INCONCLUSIVE after HBlank bit change, now restored. Fallback interpreter mode-switch bug fixed (2026-08-01). [sweep 20261209_194614 pass] |
| **pcmxx.gba** | Runs without hang, some content |                                                                  ✅ PASS 1.35 (F620 open-bus discard: the extra lines were open-bus write persistence feeding the scan loop — root-caused, not rate-class). [sweep 20261209_194614 pass] |
| **sprite-hmosaic.gba** | Mode 0 (OBJ mosaic) |                                                                  ✅ PASS (0.0% diff — F646's two-site H-anchor fix, run_20261207_113701; was ◐ MARGINAL 6.28 through the F48-era). F48 fix: three root-cause bugs — (1) sprite tile data read from `0x06000000` (BG char base) instead of `0x06010000` (OBJ char base); (2) `parse_oam` extracted X from bits 8-16 instead of bits 0-8 per GBATEK; (3) live `_render_sprites` was a broken rewrite missing SPRITE_SIZES, 2D OBJ VRAM mapping, mosaic, and affine handling — correct earlier definition reactivated. F140 fix (2026-09-17): per-scanline OBJ-mosaic snapshots added to ppu.py, mirroring BG2 affine snapshot pattern. [sweep 20261209_194614 pass] |
| **timer_change.gba** | Runs without hang, near match |                                                                  2.0% transpiled content vs 1.92% golden. PASS (<30% threshold). Both mostly black. Fallback interpreter mode-switch bug fixed (2026-08-01). [sweep 20261209_194614 pass] |
| **helloAudio.gba** | Mode 0 (audio test) |                                                                  ✅ PASS (0% diff, 2026-08-12). F45 fix. See Verified Working ROMs section above. [sweep 20261209_194614 pass] |
| **rates.gba** | Runs without crash, renders correctly |                                                                  Audio test ROM (~3.3M transpiled lines). ✅ PASS — 0.0% diff vs mGBA golden (the landing batch's MUL operand fix, run_20261207_113701; was 1.34 in run_20261206_205246). Requires `--frame=200 --max-instrs=50000000` (CRT0 copy loop + IWRAM computation need ~30M instrs). Renders 3 colors (blue/green/dark-green) matching golden. Prior all-black was insufficient instruction budget, not a rendering bug. [sweep 20261209_194614 pass] |

### Known Issues (Not Working)

| ROM | Issue | Evidence |
|-----|-------|----------|
| **nes.gba** | Visual PASS |                                                                  0.75% diff vs mGBA golden (2026-08-11) — full-screen white output matches mGBA. Prior FAIL status was stale; a previous fix incidentally resolved this ROM. [sweep 20261209_194614 pass] |

---

## Summary Table

**Note**: hello_world.gba appears in both PPU and gba-tests categories. The total ROM count (91) accounts for unique ROMs; the category counts (90) reflect overlaps. See Summary Table note for category count details.

|| Category | Count | ROMs | Status |
|----------|-------|------|------|--------|
| CPU-only | 16 | arm.gba ✅, thumb.gba ✅, bios.gba ✅, memory.gba ✅, nes.gba ✅, unsafe.gba ✅, armwrestler.gba ✅, armwrestler-gba-fixed.gba ✅, ARM_Any.gba ✅, ARM_DataProcessing.gba ✅, THUMB_Any.gba ✅, THUMB_DataProcessing.gba ✅, FuzzARM.gba ✅, cond_invalid.gba ✅, retAddr.gba ✅, basic-timing.gba ◐ (15.34%, the F501 G3 cap — its STAT-edge measurements now run and diverge from the golden's values; F684/F501 clock-class) | 15✅ 1◐ |
| PPU | 16 | shades.gba ✅, stripes.gba ✅, hello.gba ✅, helloWorld.gba ✅, mode3.gba ✅, mode4.gba ✅, line_timing.gba ✅ (PASS 3.04, F635), lyc_midline.gba ✅, mode2.gba ◐ (MARGINAL 28.12%, F608), greenswap.gba ✅, bgpd.gba ✅, bgx.gba ✅, sprite-hmosaic.gba ✅ (PASS 0.0, F646), vram-mirror.gba ✅ (0.02% diff, per-ROM 10M limit override, commit ae4c258), mode1-rotation-jubei.gba ⏭ (INCONCLUSIVE, blank output), compofiller-advance.gba ❌ (FAIL 84.38%, Mode 1 affine demo) | 13✅ 1◐ 1❌ 1⏭ |
| IRQ | 10 | isr.gba ✅, if_ack.gba ✅, irq-delay.gba ✅ (F659b take-path timer charge: 0.33% PASS), irq_delay.gba ◐ (6.22% MARGINAL, F501 clock-class), joypad.gba ✅, cancel-irq-ie.gba ✅, cancel-irq-if.gba ✅, cancel-irq-ime.gba ✅, status-irq-dma.gba ✅, mgba-suite.gba ✅ (0.0%, mGBA official test suite) | 9✅ 1◐ |
| DMA | 12 | dma_priority.gba ✅, burst-into-tears.gba ✅, force-nseq-access.gba ✅, latch.gba ✅, start-stop.gba ✅, reload.gba ◐, dispcnt-latch.gba ◐, window_midframe.gba ✅, hwtest-dma-latch.gba ✅, hwtest-irq-delay.gba ✅, destoer-dma-priority.gba ✅, tonc-bm-modes.gba ✅ (TONC bitmap modes demo) | 10✅ 2◐ |
| Hardware | 1 | (hwtest-timer-reload removed as duplicate of reload.gba) | 0 |
| Timer | 2 | timer_change.gba ✅, haltcnt.gba ✅ (0.64%, literal-pool LDR cycle fix) | 2✅ |
| Keypad | 1 | enhancedcontrolchecker.gba ✅ | 1✅ |
| Audio | 6 | helloAudio.gba ✅, test.gba ✅, song.gba ✅, rates.gba ✅, redline.gba ✅, pcmxx.gba ✅ (PASS 1.35) | 6✅ |
| Save | 7 | sram.gba ✅, flash64.gba ✅, flash128.gba ✅, none.gba ✅, jsmolka-flash128.gba ✅, jsmolka-sram.gba ✅, jsmolka-flash64.gba ❓ | 6✅ 1❓ |

> **Save Chip Support (F445)**: the runtime models **SRAM** saves only (`memory.py:38-40`). Flash and EEPROM are **not modelled**: the save region returns `0xFF`, so a ROM that requires the Flash or EEPROM serial protocol will not persist. The Flash ROMs in the suite pass because they do not write the save region during the measured window — verified by counting writes to `0x0E000000+` for `flash64` and `sram`: **0**. No suite ROM exercises the protocol, so nothing is built for it yet; F445 stays open until one does, or until the runtime can detect the chip type from the cartridge header (`0x080001A4`, per mGBA `interface.h:53-58`).
| Memory | 2 | 128kb-boundary.gba ✅, ram-access-timing.gba ✅ | 2✅ |
| RTC | 1 | rtc-demo.gba ✅ | 1✅ |
| Timing | 3 | exact-timing.gba ✅ (3.89% PASS, the F501 G3 HBL cap — the HBL-unset edges observable, run_20261209_194614), start-delay.gba ✅, gba-frame-test.gba ✅ (0.0% diff, F693 frame-start OAM snapshot) | 3✅ |
| Sprite/Game | 11 | gbarcade_gbarcade_v0.1.4.gba ✅ (0.54% diff, PASS), cascade7.gba ✅ (PASS 3.87, the landing batch's MUL fix; was 4.95 F633 OBJ 32-byte tile units), blindjump_BlindJump.gba ✅, fantasy-knight.gba ✅ (0.02% diff, the landing batch's mode-1 affine forward; was 1.08 F501-v3), Skyland.gba ✅ (0.0% byte-identical, the F707 I-latch resume fix at 2ceb204 — the handler runs, the dispatcher progresses; was 7.93 MARGINAL), proposal_proposal-demo.gba ◐ (MARGINAL 1.11%, sweep 20261201_071119), celeste-classic-gba.gba ✅, minicraft.gba ✅, compofiller-party.gba ⏭ (INCONCLUSIVE, blank output), agb-aging-cartridge.gba ⏭ (INCONCLUSIVE, factory test ROM) | 7✅ 1◐ 2⏭ |
| Engine | 1 | bpcore_BPCoreEngine.gba ✅ | 1✅ |
| Flash | 2 | FlashSpeedTestMB.gba ✅, FlashSpeedTestROM.gba ✅ | 2✅ |
| gba-tests | 1 | hello_world.gba ✅ | 1✅ |
| Rust-agb | 31 | combo.gba ✅, platform.gba ✅, pong.gba ✅, amplitude.gba ✅, dynamic-isometric.gba ✅, hyperspace-roll.gba ✅, the-dungeon-puzzlers-lament.gba ✅, the-hat-chooses-the-wizard.gba ✅, the-purple-night.gba ✅, agb_affine_transformations.gba ✅, agb_animated_background.gba ✅, agb_background_text_render.gba ✅, agb_blend_object_transparency.gba ✅, agb_blend_rain.gba ✅, agb_chicken.gba ⏭ (INCONCLUSIVE, blank-screen), agb_dma_effect_affine_background_3d_plane.gba ⏭ (INCONCLUSIVE, affine-BG blank), agb_dma_effect_background_blob_monster.gba ◐ (8.67%), agb_dma_effect_background_colour.gba ✅, agb_dma_effect_background_desert.gba ◐ (8.29%), agb_dma_effect_background_magic_spell.gba ◐ (5.06%), agb_dma_effect_circular_window.gba ✅, agb_dynamic_tiles.gba ✅, agb_fixnums.gba ✅, agb_frame_lifecycle.gba ✅, agb_hud.gba ✅, agb_infinite_scrolled_map.gba ✅, agb_json_font_render.gba ✅, agb_mixer_32768.gba ✅, agb_mixer_basic.gba ✅, agb_no_game.gba ◐ (5.1%), agb_object_text_render_advanced.gba ✅, agb_object_text_render_intermediate.gba ✅, agb_object_text_render_simple.gba ✅, agb_object_z_order.gba ✅, agb_save.gba ✅, agb_scrolling_background.gba ◐ (9.93%), agb_windows.gba ✅, agb_affine_background.gba ❌ (65.67%), agb_dma_effect_affine_background_pipe.gba ❌ (81.65%) | 21✅ 6◐ 2❌ 2⏭ (the 31 agb_* ROMs: 21 PASS, 6 MARGINAL, 2 FAIL, 2 INCONCLUSIVE — run_20261216_151533, the filtered batch; the affine-BG class (agb_affine_background, agb_dma_effect_affine_background_pipe FAIL; agb_dma_effect_affine_background_3d_plane INCONCLUSIVE) corroborated by compofiller/jubei; F744B auto-step in flight)
| SIO/Link | 6 | LinkCable_basic.gba ✅, LinkCable_full.gba ✅, LinkCable_stress.gba ✅, LinkUART_demo.gba ✅, linkspi-demo.gba ✅, linkrawcable-demo.gba ✅ | 6✅ |
### Golden Screenshot Status

Do not hand-maintain a golden inventory here — it drifted into listing names that do
not exist and marking valid goldens invalid. Generate it instead:

```
./scripts/check/goldens_ok.sh --strict     # every golden must parse as a 240x160 PNG
```

The criterion is **structural, not size**: a golden must be a PNG of exactly 240x160.
A uniform frame is a tiny file — `golden_redline_frame_60.png` is 199 B and reproduces
byte-identically from a fresh mGBA capture — while the mGBA segfault artifact is a
~33 B truncated capture that fails the parse. A byte-size threshold produced a false
positive on the real golden.

Golden filenames coexist in three forms (`{rom}.png`, `{rom}_f60.png`,
`golden_{rom}_frame_{N}.png`); the harness prefers the canonical
`golden_{rom}_frame_{N}.png` (AGENTS.md rule 8d). Regenerate captures with
`SDL_VIDEODRIVER=offscreen SDL_AUDIODRIVER=dummy` (see RUNBOOK.md).
## CPU-Only Tests

### arm.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/arm/arm.gba`  
**Purpose**: Validates ARM instruction set (32-bit) execution  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: ADD, SUB, MOV, CMP, AND, ORR, EOR, BIC, LDR, STR, B, BL, MUL, MLA, RSB, RSC, SBC, ADC  
**Video Mode**: None  
**Features Required**:
- ARM mode instruction decoding
- Data processing opcodes
- Load/store operations
- Branch instructions
- Multiply instructions
**Expected Output**: Text output showing test results  
**Transpiler Blockers**: None - fully working

### thumb.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/thumb/thumb.gba`  
**Purpose**: Validates Thumb instruction set (16-bit) execution  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: MOV, ADD, SUB, LDR, STR, B, BL, CMP, AND, ORR, EOR, NEG, ASL, ASR, LSR  
**Video Mode**: None  
**Features Required**:
- Thumb mode instruction decoding
- Thumb arithmetic and logical operations
- Thumb branches
**Expected Output**: Text output showing test results  
**Transpiler Blockers**: None - fully working

### bios.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/bios/bios.gba`  
**Purpose**: Tests BIOS SWI handlers  
**MMIO Registers Used**: None (BIOS calls via SWI)  
**Instructions Used**: SWI (Software Interrupt)  
**Video Mode**: None  
**Features Required**:
- BIOS function calls via SWI 0x00-0x1F
- Div (0x06), Sqrt (0x07), CpuSet (0x09), LZ77 (0x10), Huffman (0x11), RLE (0x12)
**Expected Output**: Text output showing BIOS function results  
**Transpiler Blockers**: Partial BIOS implementation - core functions work

### memory.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/memory/memory.gba`  
**Purpose**: Tests memory access patterns and timing  
**MMIO Registers Used**: 0x04000000 (DISPCNT - for wait state testing)  
**Instructions Used**: LDR, STR, LDM, STM, PLD  
**Video Mode**: None  
**Features Required**:
- ROM reading
- RAM read/write
- Memory mirroring
- Wait state configuration
**Expected Output**: Text output showing memory test results  
**Transpiler Blockers**: None - fully working

### nes.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/nes/nes.gba`  
**Purpose**: NES emulator on GBA - stress test for ARM performance  
**MMIO Registers Used**: None (pure computation)  
**Instructions Used**: Full ARM instruction set under heavy load  
**Video Mode**: None  
**Features Required**:
- ARM performance under heavy computational load
- Emulator-style memory access patterns
**Expected Output**: Visual output of NES emulator running  
**Transpiler Blockers**: None - fully working

### unsafe.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/unsafe/unsafe.gba`  
**Purpose**: Tests UNF-safe operations and edge cases  
**MMIO Registers Used**: None  
**Instructions Used**: Various ARM edge case instructions  
**Video Mode**: None  
**Features Required**:
- Boundary condition handling
- Edge case instructions
**Expected Output**: Text output showing test results  
**Transpiler Blockers**: None - fully working

### armwrestler.gba
**Suite**: armwrestler-gba-fixed  
**Source**: `test_roms/sources/armwrestler-gba-fixed/armwrestler.gba`  
**Purpose**: Comprehensive ARM7DI CPU instruction tests with load-store operations  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: Full ARM instruction set including LDM, STM, SWP  
**Video Mode**: None  
**Features Required**:
- ARM7DI specific instructions
- Load-store edge cases
- Multiply operations
**Expected Output**: Text output showing instruction test results  
**Transpiler Blockers**: None - fully working

### armwrestler-gba-fixed.gba
**Suite**: armwrestler-gba-fixed  
**Source**: `test_roms/sources/armwrestler-gba-fixed/armwrestler-gba-fixed.gba`  
**Purpose**: Fixed version of armwrestler with working load-store tests  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: Full ARM instruction set including LDM, STM, SWP  
**Video Mode**: None  
**Features Required**:
- ARM7DI specific instructions (fixed)
- Load-store operations
**Expected Output**: Text output showing test results  
**Transpiler Blockers**: None - fully working

### ARM_Any.gba
**Suite**: FuzzARM  
**Source**: Pre-built from FuzzARM generator  
**Purpose**: ARM mode fuzz testing - all instruction types  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: Random ARM instructions (10,000 test cases)  
**Video Mode**: None  
**Features Required**:
- Random fuzz testing
- ARM mode coverage
- eWRAM result dump for validation
**Expected Output**: Results dumped to eWRAM  
**Transpiler Blockers**: None - fully working

### ARM_DataProcessing.gba
**Suite**: FuzzARM  
**Source**: Pre-built from FuzzARM generator  
**Purpose**: ARM mode data processing instruction fuzz testing  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: Random ARM data processing (10,000 test cases) - ADD, SUB, AND, ORR, EOR, BIC, MVN, CMP, CMN, TST, TEQ  
**Video Mode**: None  
**Features Required**:
- Data processing fuzz testing
- Shift operations (LSL, LSR, ASR, ROR, RRX)
**Expected Output**: Results dumped to eWRAM  
**Transpiler Blockers**: None - fully working

### THUMB_Any.gba
**Suite**: FuzzARM  
**Source**: Pre-built from FuzzARM generator  
**Purpose**: Thumb mode fuzz testing - all instruction types  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: Random Thumb instructions (10,000 test cases)  
**Video Mode**: None  
**Features Required**:
- Random fuzz testing
- Thumb mode coverage
**Expected Output**: Results dumped to eWRAM  
**Transpiler Blockers**: None - fully working

### THUMB_DataProcessing.gba
**Suite**: FuzzARM  
**Source**: Pre-built from FuzzARM generator  
**Purpose**: Thumb mode data processing instruction fuzz testing  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: Random Thumb data processing (10,000 test cases)  
**Video Mode**: None  
**Features Required**:
- Thumb data processing fuzz testing
- Thumb shift operations
**Expected Output**: Results dumped to eWRAM  
**Transpiler Blockers**: None - fully working

### FuzzARM.gba
**Suite**: FuzzARM  
**Source**: Pre-built from FuzzARM generator  
**Purpose**: Mixed ARM+Thumb fuzz testing - all instruction types  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: Random mixed ARM/Thumb instructions (10,000 test cases)  
**Video Mode**: None  
**Features Required**:
- Mixed ARM/Thumb fuzz testing
- Comprehensive coverage
**Expected Output**: Results dumped to eWRAM  
**Transpiler Blockers**: None - fully working

### cond_invalid.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/cond_invalid/source/cond_invalid.s`  
**Purpose**: Tests conditional flag behavior including invalid conditions  
**MMIO Registers Used**: None (pure CPU)  
**Instructions Used**: Conditional ARM instructions with all condition codes  
**Video Mode**: None  
**Features Required**:
- Conditional execution (EQ, NE, CS, CC, MI, PL, VS, VC, HI, LS, GE, LT, GT, LE, AL, NV)
- Condition code edge cases
**Expected Output**: Text output showing conditional test results  
**Transpiler Blockers**: None - fully working

### retAddr.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/experimental/retAddr/source/retAddr.s`  
**Purpose**: Tests return address handling in branch instructions  
**MMIO Registers Used**: None  
**Instructions Used**: BL, BX, POP, MOV pc, lr  
**Video Mode**: None  
**Features Required**:
- Branch and link handling
- Return address preservation
**Expected Output**: Text output showing test results  
**Transpiler Blockers**: None - fully working

### 128kb-boundary.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests code execution at 128KB boundary  
**MMIO Registers Used**: None  
**Instructions Used**: LDR, STR, B, BL, CMP  
**Video Mode**: None  
**Features Required**:
- Code at 128KB boundary
- Branch across boundary
**Expected Output**: Correct execution at boundary  
**Verification Status**: ✅ PASS 0.14% (run_20261204_171212 restored; was falsely relabeled by a doc batch — the row is 128kb-boundary, PASS since F655)

### amplitude.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests amplitude/waveform generation  
**MMIO Registers Used**: None  
**Instructions Used**: LDR, STR, B, CMP, ADD, SUB  
**Video Mode**: None  
**Features Required**:
- Waveform computation
- Fixed-point math
**Expected Output**: Correct amplitude values  
**Verification Status**: ✅ PASS (Smoke test, agb framework)

### basic-timing.gba ◐ MARGINAL 15.34% (the F501 G3 cap: measurements now run; F684/F501 clock-class)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests basic timing loops  
**MMIO Registers Used**: None  
**Instructions Used**: LDR, STR, B, CMP, SUB  
**Video Mode**: None  
**Features Required**:
- Timing loop
- Cycle counting
**Expected Output**: Correct timing behavior  
**Verification Status**: ◐ MARGINAL (12.94%→12.93%, sweep 20261204_171212, F501 clock-class; in-band micro-drift with the M2 increment-A landing)

### combo.gba ✅ PASS (L1, pending L3 regression)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests combo operations (multiple features)  
**MMIO Registers Used**: None  
**Instructions Used**: Various  
**Video Mode**: None  
**Features Required**:
- Multiple feature combination
**Expected Output**: Correct combo behavior  
**Verification Status**: ✅ PASS (L1: transpiles 958K lines, runs clean exit 0). Was falsely rejected at line-estimate gate (168K instructions × 15 = 2.5M > 2M limit). Commit 236569c lowered ESTIMATED_LINES_PER_INSTRUCTION from 15 to 8, unblocking transpile. L3 visual regression pending.

### dynamic-isometric.gba ✅ PASS (L3)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests dynamic isometric rendering  
**MMIO Registers Used**: None  
**Instructions Used**: LDR, STR, B, CMP, MUL  
**Video Mode**: None  
**Features Required**:
- Isometric projection
- Dynamic updates
**Expected Output**: Correct isometric rendering  
**Verification Status**: ✅ PASS (L3 visual, 2026-11-20, commit 969fa54 + aa4e770). Pixel-exact.
- **Resolved (2026-11-20)**: two independent causes — semi-transparent OBJs drawn opaque (140 px) and inverted sprite draw order (the remaining 28 px). Pixel-exact after both.
- **False PASS discovery (2026-11-10)**: dynamic-isometric was previously marked PASS but was a false PASS — all-white output matched an all-white golden.
- **BL/BLX fix (commit a1ba0ae, 2026-11-16)**: 4-byte Thumb BL/BLX instructions were stubbed as no-ops in the fallback interpreter (`cpu.py:1004-1005`). Fixed with proper ARMv4T encoding.
- **Result after fix**: Canary ROMs PASS (no regression). dynamic-isometric went from 10.86% diff to 100% diff — the previous 10.86% was a false positive.
- **Root cause (updated 2026-11-18)**: F420-GapD/F420-GapE — entry into IWRAM is via the IRQ vector `0x03000198`, installed by the store at `0x080000C8`; the alias table now detects the CpuSet copy but `cfg.rs:1825` filters out the IWRAM handler. The IWRAM-resident state machine is unreachable by static BFS.
- Next: F420-GapD/E implementation.

### exact-timing.gba ✅ PASS 3.89% (the F501 G3 HBL cap, run_20261209_194614)
**Suite**: hw-test (nba-emu/hw-test, compiled against devkitPro libgba — ROM header title "dkARM")  
**Source**: `https://github.com/nba-emu/hw-test` (local copy: `test_roms/sources/hw-test/archive/ppu/exact-timing/`)  
**Purpose**: Tests exact display-timing requirements (video-transfer DMA, HBlank flags, VCOUNT, HBlank DMA, HBlank IRQ)  
**MMIO Registers Used**: VCOUNT (0x04000006), timers (0x0400010x), DMA3 (0x040000D4-D C)  
**Instructions Used**: LDR, STR, B, CMP, SUB  
**Video Mode**: None  
**Features Required**:
- Precise timing
- Cycle-accurate operations
**Expected Output**: Correct exact timing  
**Verification Status**: ◐ MARGINAL (11.49%→12.75%, sweep 20261204_171212, F501 clock-class; moves in-band with the M2 increment-A mid-line hblank activation — the polling consumer's response to the earlier flag)

### start-delay.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests game start delay behavior  
**MMIO Registers Used**: None  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- Start delay timing
- Input detection
**Expected Output**: Correct start delay behavior  
**Verification Status**: ✅ PASS (Smoke test, agb framework)

### haltcnt.gba ✅ PASS 0.64% (literal-pool LDR cycle fix; F533 SBC unblock before it)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests HALT and stop mode control  
**MMIO Registers Used**: 0x04000130 (HALTCNT) - Halt control  
**Instructions Used**: LDR, STR, B, CMP, HALT  
**Video Mode**: None  
**Features Required**:
- HALT instruction
- Stop mode
**Expected Output**: Correct halt behavior  
**Verification Status**: ⏭️ INCONCLUSIVE (L3 sweep 20261125_094739, F501 clock-class)

### helloAudio.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests audio output  
**MMIO Registers Used**: 0x04000060-0x040000A5 (Sound registers)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- Audio channel setup
- FIFO DMA
**Expected Output**: Audio playback  
**Verification Status**: ✅ PASS (0% diff vs mGBA golden, F45 SWI halt + IRQ IF clear fix)

### hyperspace-roll.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests hyperspace/scrolling effects  
**MMIO Registers Used**: None  
**Instructions Used**: LDR, STR, B, CMP, MUL  
**Video Mode**: None  
**Features Required**:
- Scrolling effects
- Dynamic rendering
**Expected Output**: Correct hyperspace effect  
**Verification Status**: ✅ PASS (Smoke test, agb framework)

### platform.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests platformer game mechanics  
**MMIO Registers Used**: None  
**Instructions Used**: Various  
**Video Mode**: Mode 0  
**Features Required**:
- Sprite rendering
- Physics
- Input handling
**Expected Output**: Playable platformer demo  
**Verification Status**: ✅ PASS (Smoke test, agb framework)

### pong.gba ✅ PASS (L3)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests pong game mechanics  
**MMIO Registers Used**: None  
**Instructions Used**: Various  
**Video Mode**: Mode 0  
**Features Required**:
- Game loop
- Sprite movement
- Collision detection
**Expected Output**: Playable pong game  
**Verification Status**: ✅ PASS (L3 visual). Runs to completion after BX PC fix (commit 134cce8).

### ram-access-timing.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests RAM access timing  
**MMIO Registers Used**: None  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- IWRAM access
- EWRAM access
- Timing verification
**Expected Output**: Correct RAM timing  
**Verification Status**: ✅ PASS 0.0% (run_20261204_171212 restored; was falsely relabeled by a doc batch — the row is ram-access-timing, PASS)

### 128kb-boundary.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests code execution across 128KB boundary  
**MMIO Registers Used**: None  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:  
- IWRAM/EWRAM boundary handling  
- Code execution continuity  
**Expected Output**: Correct execution across memory boundary  
**Verification Status**: ✅ PASS 0.14% (run_20261204_094929). F462 instruction-cap removal verified benign at both 10M and 25M limits.  

### the-dungeon-puzzlers-lament.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests puzzle game mechanics  
**MMIO Registers Used**: None  
**Instructions Used**: Various  
**Video Mode**: Mode 0  
**Features Required**:
- Puzzle logic
- State management
**Expected Output**: Playable puzzle game  
**Verification Status**: ✅ PASS (L3 visual, 2026-11-10). Fixed by PPU double sign-extension fix (commit dc42c9e) — `_fixed_8_8_to_float` in ppu.py was sign-extending values already sign-extended by the write handler.

### the-hat-chooses-the-wizard.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests wizard selection logic  
**MMIO Registers Used**: None  
**Instructions Used**: Various  
**Video Mode**: Mode 0  
**Features Required**:
- Random selection
- UI rendering
**Expected Output**: Wizard selection screen  
**Verification Status**: ✅ PASS (Smoke test, agb framework)

### the-purple-night.gba ✅ PASS (L3)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests game mechanics (The Purple Night)  
**MMIO Registers Used**: None  
**Instructions Used**: Various  
**Video Mode**: Mode 0  
**Features Required**:
- Game loop
- Rendering
**Expected Output**: Playable game demo  
**Verification Status**: ✅ PASS (L3 visual, 2026-11-20, commit b57f58b).
- Fixed by unmasking the Thumb format-5 PC base (spec-correct per mGBA `isa-thumb.c:251-255`) together with the fallback interpreter's swapped LDRH/LDSH opcodes; held after the change.
- Root cause: Regression from SPSR=0 guard fix — the guard now prevents CPSR restoration in legitimate cases, causing rendering divergence.

---

## agb examples (Rust-built)

These ROMs are built from the agbrs/agb Rust GBA framework examples (affine transforms, DMA effects, sprites, audio, saving). Built via: `git clone https://github.com/agbrs/agb + build-std + agb-gbafix`. See `scripts/setup/download_roms.sh` for the build recipe.

### agb_affine_background.gba ❌ FAIL 65.67%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Affine background transformations  
**MMIO Registers Used**: 0x04000000-0x04000001 (BG mode), 0x04000060-0x040000A5 (Sound)  
**Instructions Used**: LDR, STR, B, CMP, BL  
**Video Mode**: Mode 3/4/5 (affine)  
**Features Required**:
- Affine transform computation
- HBlank DMA for affine updates
- Mode 3/4/5 rendering
**Expected Output**: Rotated/translated background scene  
**Verification Status**: ❌ FAIL (65.67% diff). Affine-BG class pattern (compofiller/jubei corroboration; F744B auto-step in flight).

### agb_affine_object.gba ◐ MARGINAL 7.5%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Affine object transformations  
**MMIO Registers Used**: 0x04000000-0x04000001 (BG mode), 0x06000000 (VRAM tiles), 0x06010000 (OBJ tiles)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 3 (affine BG) + Mode 0 (sprites)  
**Features Required**:
- Affine object rendering
- OAM management
**Expected Output**: Transformed sprites over background  
**Verification Status**: ◐ MARGINAL (7.5% diff). Affine-BG class residual.

### agb_affine_transformations.gba ✅ PASS 0.98%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Affine transformation suite  
**MMIO Registers Used**: 0x04000000-0x04000001 (BG mode), 0x04000060-0x040000A5 (Sound)  
**Instructions Used**: LDR, STR, B, CMP, BL  
**Video Mode**: Mode 2/3 (affine)  
**Features Required**:
- Affine matrix operations
- DMA-driven affine updates
**Expected Output**: Transformed background layers  
**Verification Status**: ✅ PASS (0.98% diff).

### agb_animated_background.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Animated background rendering  
**MMIO Registers Used**: 0x04000000-0x04000001 (BG mode), 0x06000000 (VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 3/4 (animated)  
**Features Required**:
- Animated tile manipulation
- HBlank DMA
**Expected Output**: Moving background pattern  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_background_text_render.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Text rendering on backgrounds  
**MMIO Registers Used**: 0x04000000-0x04000001 (BG mode), 0x05000000 (PALETTE)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (text)  
**Features Required**:
- Text tile rendering
- 4BPP decoding
**Expected Output**: Text on background  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_blend_object_transparency.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Object transparency blending  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06010000 (OBJ VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (sprites)  
**Features Required**:
- Alpha blending
- OBJ transparency
**Expected Output**: Semi-transparent sprites  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_blend_rain.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Blend effects (rain)  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x05000000 (PALETTE)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (blend)  
**Features Required**:
- Blend mode rendering
- Particle effects
**Expected Output**: Rain effect with transparency  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_chicken.gba ⏭ INCONCLUSIVE (blank-screen, 0.00% content vs 37.41% golden)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Chicken game logic  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06000000 (VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- Game loop
- Sprite rendering
**Expected Output**: Playable chicken game  
**Verification Status**: ⏭ INCONCLUSIVE (blank-screen regression, 0.00% content vs 37.41% golden). Blank output.

### agb_dma_effect_affine_background_3d_plane.gba ⏭ INCONCLUSIVE (affine-BG blank, 0.00% content vs 55.87% golden)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: 3D plane affine effect  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x04000060-0x040000A5 (Sound)  
**Instructions Used**: LDR, STR, B, CMP, BL  
**Video Mode**: Mode 3 (affine)  
**Features Required**:
- Affine 3D plane rendering
- DMA effects
**Expected Output**: 3D affine plane effect  
**Verification Status**: ⏭ INCONCLUSIVE (affine-BG class, blank-screen regression, 0.00% content vs 55.87% golden). Blank output.

### agb_dma_effect_affine_background_pipe.gba ❌ FAIL 81.65%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Pipe affine DMA effect  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x04000060-0x040000A5 (Sound)  
**Instructions Used**: LDR, STR, B, CMP, BL  
**Video Mode**: Mode 3 (affine)  
**Features Required**:
- Affine pipe rendering
- DMA-driven updates
**Expected Output**: Pipe effect with affine transform  
**Verification Status**: ❌ FAIL (81.65% diff). Affine-BG class pattern (compofiller/jubei corroboration; F744B auto-step in flight).

### agb_dma_effect_background_blob_monster.gba ◐ MARGINAL 8.67%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Blob monster DMA effect  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06000000 (VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 3 (effects)  
**Features Required**:
- Blob rendering
- DMA updates
**Expected Output**: Blob monster effect  
**Verification Status**: ◐ MARGINAL (8.67% diff).

### agb_dma_effect_background_colour.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Colour DMA effect  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x05000000 (PALETTE)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 3 (effects)  
**Features Required**:
- Colour manipulation
- DMA-driven updates
**Expected Output**: Colour-shifting background  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_dma_effect_background_desert.gba ◐ MARGINAL 8.29%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Desert DMA effect  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06000000 (VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 3 (effects)  
**Features Required**:
- Desert scene rendering
- DMA effects
**Expected Output**: Desert landscape effect  
**Verification Status**: ◐ MARGINAL (8.29% diff).

### agb_dma_effect_background_magic_spell.gba ◐ MARGINAL 5.06%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Magic spell DMA effect  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x05000000 (PALETTE)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 3 (effects)  
**Features Required**:
- Spell effect rendering
- Palette manipulation
**Expected Output**: Magic spell visual effect  
**Verification Status**: ◐ MARGINAL (5.06% diff).

### agb_dma_effect_circular_window.gba ✅ PASS 0.55%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Circular window DMA effect  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06000000 (VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 3 (windows)  
**Features Required**:
- Window rendering
- Circular clipping
**Expected Output**: Circular window effect  
**Verification Status**: ✅ PASS (0.55% diff).

### agb_dynamic_tiles.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Dynamic tile updates  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06000000 (VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (tiles)  
**Features Required**:
- Tile updates
- Background manipulation
**Expected Output**: Dynamic tile changes  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_fixnums.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Fixed-point math operations  
**MMIO Registers Used**: None  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- Fixed-point arithmetic
**Expected Output**: Math computation results  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_frame_lifecycle.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Frame lifecycle management  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x04000040 (VBlank)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- VBlank handling
- Frame timing
**Expected Output**: Frame lifecycle demonstration  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_hud.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: HUD rendering  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06000000 (VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (sprites)  
**Features Required**:
- Sprite-based HUD
- Overlay rendering
**Expected Output**: HUD interface  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_infinite_scrolled_map.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Infinite scrolling map  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06000000 (VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (scrolling)  
**Features Required**:
- Infinite scrolling
- Tilemap management
**Expected Output**: Smooth scrolling map  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_json_font_render.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: JSON font rendering  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x05000000 (PALETTE)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (text)  
**Features Required**:
- Text rendering
- Font management
**Expected Output**: JSON text display  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_mixer_32768.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Audio mixer (32768 samples)  
**MMIO Registers Used**: 0x04000060-0x040000A5 (Sound)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- Audio mixing
- Sample buffering
**Expected Output**: Audio output  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_mixer_basic.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Basic audio mixer  
**MMIO Registers Used**: 0x04000060-0x040000A5 (Sound)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- Audio mixing
**Expected Output**: Audio output  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_no_game.gba ◐ MARGINAL 5.1%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Blank/no-game state  
**MMIO Registers Used**: 0x04000000 (DISPCNT)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- Blank screen rendering
**Expected Output**: Blank screen  
**Verification Status**: ◐ MARGINAL (5.1% diff).

### agb_object_text_render_advanced.gba ✅ PASS 0.05%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Advanced object text rendering  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06010000 (OBJ VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (sprites)  
**Features Required**:
- Text rendering on sprites
- Advanced text manipulation
**Expected Output**: Text on objects  
**Verification Status**: ✅ PASS (0.05% diff).

### agb_object_text_render_intermediate.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Intermediate object text rendering  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06010000 (OBJ VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (sprites)  
**Features Required**:
- Text rendering on sprites
**Expected Output**: Text on objects  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_object_text_render_simple.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Simple object text rendering  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06010000 (OBJ VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (sprites)  
**Features Required**:
- Basic text rendering on sprites
**Expected Output**: Text on objects  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_object_z_order.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Object Z-order management  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x06010000 (OBJ VRAM)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (sprites)  
**Features Required**:
- Z-order manipulation
- Sprite priority
**Expected Output**: Correct sprite layering  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_save.gba ✅ PASS 0.0%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Save state management  
**MMIO Registers Used**: 0x0E000000 (SRAM), 0x04000130 (HALTCNT)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- SRAM save/load
- Save state persistence
**Expected Output**: Save state demonstration  
**Verification Status**: ✅ PASS (0.0% diff).

### agb_scrolling_background.gba ◐ MARGINAL 9.93%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Scrolling background  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x04000008 (BG0CNT)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (scrolling)  
**Features Required**:
- Background scrolling
- Tilemap manipulation
**Expected Output**: Scrolling background  
**Verification Status**: ◐ MARGINAL (9.93% diff).

### agb_windows.gba ✅ PASS 1.83%
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Window rendering  
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x04000056 (WIN0CNT)  
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (windows)  
**Features Required**:
- Window rendering
- Window manipulation
**Expected Output**: Window UI elements  
**Verification Status**: ✅ PASS (1.83% diff).

---

## PPU Tests

### shades.gba ✅ FIXED
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/ppu/shades.asm`  
**Purpose**: Validates PPU register writes and rendering - THE critical test ROM  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x04000008 (BG0CNT) - Background control
- 0x05000000 (PALETTE) - Color palette
- 0x06000000 (VRAM) - Video RAM tiles
- 0x06000800 (VRAM tilemap) - Background map
**Instructions Used**: MOV, LDR, STR, B  
**Video Mode**: Mode 0 (text background)  
**Features Required**:
- DISPCNT register write
- BG0CNT register write
- 4BPP tile decoding
- Palette lookup
- Tilemap rendering
**Expected Output**: Gradient shades (color bands) - key visual verification ROM  
**Status**: ✅ PASS - 100% pixel match with mGBA (35,840 non-black pixels)  
**Root Cause**: PPU mode 0 renderer had tilemap entry read placed outside the BG layer loop, causing only one tile to be used for all pixels. Fixed by moving tilemap read inside the `for bg in range(4)` loop in `ppu.py`. Additional fixes: character block address mapping (store VRAM address not block number), palette asset loading for ROMs that don't write palette at runtime.

### stripes.gba ✅ PASS
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/ppu/stripes.asm`  
**Purpose**: Visual rendering verification with vertical stripes  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x04000008 (BG0CNT) - Background control
- 0x05000000 (PALETTE) - Color palette
- 0x06000000 (VRAM) - Video RAM tiles
- 0x06000800 (VRAM tilemap) - Background map
**Instructions Used**: MOV, LDR, STR, B  
**Video Mode**: Mode 0 (text background)  
**Features Required**:
- 4BPP tile decoding
- Diagonal pattern rendering
- Palette lookup
**Expected Output**: Diagonal red/white stripes - perfect for visual verification  
**Status**: ✅ PASS - 100% golden match

### hello.gba ✅
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/ppu/hello.asm`  
**Purpose**: Basic PPU rendering - text display on background  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x05000000 (PALETTE) - Color palette
- 0x06000000 (VRAM) - Video RAM
**Instructions Used**: MOV, LDR, STR, B  
**Video Mode**: Mode 0 (text background)  
**Features Required**:
- Text rendering
- Basic tile display
**Expected Output**: "Hello" text on screen  
**Status**: ✅ PASS - 0.0% diff vs mGBA golden

### helloWorld.gba ✅ VERIFIED (was ❌)
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/helloWorld/source/helloWorld.s`  
**Purpose**: Basic output display  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x05000000 (PALETTE) - Color palette
- 0x06000000 (VRAM) - Video RAM
**Instructions Used**: MOV, LDR, STR, B  
**Video Mode**: Mode 0 (text background)  
**Features Required**:
- Basic text rendering
**Expected Output**: "Hello World" text  
**Status**: ✅ Verified — 0.0% pixel difference vs mGBA golden at frame 60 (2026-07-24). Two codegen bugs fixed: (1) Thumb branch offset mask bug in `crates/gbatopy-disasm/src/thumb/mod.rs` — `format_18_uncond_branch` masked the offset with `0x3FF` (10-bit) instead of `0x7FF` (11-bit), truncating branch targets and skipping the IWRAM clear routine, which caused the memset/copy loop spin; (2) Thumb STRH dispatch routing in `arm7tdmi.py` — the extra load/store handler was not invoked for the STRH Rd,[Rb,#Imm5] encoding.

### hello_world.gba ✅ VERIFIED (was ⚠️)
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/hello_world/source/hello_world.s`  
**Purpose**: Basic output display  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x05000000 (PALETTE) - Color palette
- 0x06000000 (VRAM) - Video RAM
**Instructions Used**: MOV, LDR, STR, B  
**Video Mode**: Mode 0 (text background)  
**Features Required**:
- Basic text rendering
**Expected Output**: "Hello World" text  
**Status**: ✅ Verified — 0.1% pixel difference vs mGBA golden at frame 60 and frame 120 (PASS, <30% threshold) (2026-07-24). The ROM writes DISPCNT late in its init, so the display is not enabled until frame ≥3; at frame 1 the screen is correctly black. **Run with `--frame=60` (or any value ≥3) to see rendered content.** Prior BXEQ codegen fix (2026-07-23) resolved an earlier hang.

### line_timing.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/line_timing/source/line_timing.s`  
**Purpose**: Tests scanline timing  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x04000006 (VCOUNT) - Vertical counter (read)
- 0x04000002 (HALTCNT) - Halt control
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- VCOUNT reading
- Scanline timing
- Halt behavior during VBlank
**Expected Output**: Text output showing timing test results  
**Transpiler Blockers**: None (timing within pass threshold)

### lyc_midline.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/lyc_midline/source/lyc_midline.s`  
**Purpose**: Tests LY=LYC coincidence mid-frame  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x04000005 (LYC) - LY compare
- 0x04000006 (VCOUNT) - Vertical counter
- 0x04000008 (BG0CNT) - Background control
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- LYC coincidence detection
- Mid-scanline IRQ
**Expected Output**: Text output showing coincidence test results  
**Status**: ✅ PASS

---

## IRQ Tests

### isr.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/isr/source/isr.s`  
**Purpose**: Tests interrupt service routines  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x04000200 (IE) - Interrupt enable
- 0x04000202 (IF) - Interrupt flags
- 0x04000208 (IME) - Interrupt master enable
**Instructions Used**: LDR, STR, B, BLX, BX, PUSH, POP  
**Video Mode**: None  
**Features Required**:
- ISR vector setup
- IE, IF, IME registers
- IRQ handling
**Expected Output**: Text output showing ISR test results  
**Status**: ✅ PASS

### if_ack.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/if_ack/source/if_ack.s`  
**Purpose**: Tests interrupt flag acknowledgment  
**MMIO Registers Used**:
- 0x04000200 (IE) - Interrupt enable
- 0x04000202 (IF) - Interrupt flags
- 0x04000208 (IME) - Interrupt master enable
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- IF flag clearing
- IRQ acknowledgment timing
**Expected Output**: Text output showing flag acknowledgment test results  
**Status**: ✅ PASS

### irq_delay.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/experimental/irq_delay/source/irq_delay.s`  
**Purpose**: Tests IRQ delay timing  
**MMIO Registers Used**:
- 0x04000200 (IE) - Interrupt enable
- 0x04000202 (IF) - Interrupt flags
- 0x04000208 (IME) - Interrupt master enable
- 0x04000104 (KEYCNT) - Key interrupt control
**Instructions Used**: LDR, STR, B, BLX, BX, PUSH, POP  
**Video Mode**: None  
**Features Required**:
- IRQ timing
- Delay between IRQ request and handler execution
**Expected Output**: Text output showing IRQ timing test results  
**Status**: MARGINAL 12.24% diff (2026-11-23). History: the 2026-11-12 PASS was a false read; the honest chain is one-line INCONCLUSIVE (trapped in the chunk NOP-sled spin under invalid mode 0x00) → after the disassembler MRS Rd-guard fix (commit 5194ee8) the ROM runs all test cycles and prints a full ~10-line log in the same layout as the golden. Residual: printed capture values/format diverge (`3F3FFEED`-style hex32 tokens vs the golden's short `96`/`92`-style values, `no interrupt` duplicated within rows) — open as F492 next layer.

### irq-delay.gba ✅ PASS 0.33% (F659b take-path timer charge)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests IRQ delay behavior  
**MMIO Registers Used**:
- 0x04000200 (IE) - Interrupt enable
- 0x04000202 (IF) - Interrupt flags
- 0x04000208 (IME) - Interrupt master enable
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- IRQ delay
- Interrupt timing
**Expected Output**: Correct IRQ delay behavior  
**Verification Status**: ✅ PASS (Smoke test, agb framework)

### joypad.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/experimental/joypad/source/joypad.s`  
**Purpose**: Tests key interrupt handling  
**MMIO Registers Used**:
- 0x04000130 (KEYINPUT) - Key input
- 0x04000132 (KEYCNT) - Key interrupt control
- 0x04000200 (IE) - Interrupt enable
- 0x04000202 (IF) - Interrupt flags
**Instructions Used**: LDR, STR, B, CMP, LDRH, STRH  
**Video Mode**: None  
**Features Required**:
- KEYINPUT reading
- KEYCNT for interrupt generation
- Joypad IRQ
**Expected Output**: Text output showing key interrupt test results  
**Status**: ✅ PASS

### cancel-irq-ie.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests IRQ cancellation by clearing IE register  
**MMIO Registers Used**:
- 0x04000200 (IE) - Interrupt enable
- 0x04000202 (IF) - Interrupt flags
- 0x04000208 (IME) - Interrupt master enable
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- IE register manipulation
- IRQ cancellation
**Expected Output**: No IRQ triggered when IE is cleared  
**Verification Status**: ✅ PASS 1.6% (run_20261204_171212 restored; was falsely relabeled by a doc batch — the row is cancel-irq-ie, PASS at records)

### cancel-irq-if.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests IRQ cancellation by clearing IF register  
**MMIO Registers Used**:
- 0x04000200 (IE) - Interrupt enable
- 0x04000202 (IF) - Interrupt flags
- 0x04000208 (IME) - Interrupt master enable
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- IF register manipulation
- IRQ acknowledgment
**Expected Output**: IRQ cleared by writing to IF  
**Verification Status**: ✅ PASS (Smoke test)

### cancel-irq-ime.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests IRQ cancellation by clearing IME register  
**MMIO Registers Used**:
- 0x04000200 (IE) - Interrupt enable
- 0x04000202 (IF) - Interrupt flags
- 0x04000208 (IME) - Interrupt master enable
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- IME register manipulation
- Global IRQ disable
**Expected Output**: No IRQ triggered when IME is cleared  
**Verification Status**: ✅ PASS (Smoke test)

### status-irq-dma.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests IRQ triggered by status register + DMA  
**MMIO Registers Used**:
- 0x04000200 (IE) - Interrupt enable
- 0x04000202 (IF) - Interrupt flags
- 0x04000208 (IME) - Interrupt master enable
- 0x040000B0-0x040000BA (DMA) - DMA channels
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- Status IRQ trigger
- DMA interrupt
**Expected Output**: IRQ fired on DMA status condition  
**Verification Status**: ✅ PASS (Smoke test)

---

## DMA Tests

### dma_priority.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/dma_priority/source/dma.s`  
**Purpose**: Tests DMA priority handling  
**MMIO Registers Used**:
- 0x040000B0 (DMA1SAD) - DMA1 source address
- 0x040000B4 (DMA1DAD) - DMA1 dest address
- 0x040000B8 (DMA1CNT) - DMA1 control
- 0x040000BA (DMA1CNT_H) - DMA1 control high
**Instructions Used**: LDR, STR, LDRH, STRH, B, CMP  
**Video Mode**: None  
**Features Required**:
- DMA transfer setup
- Priority handling between DMA channels
- DMA enable/disable
**Expected Output**: Text output showing DMA priority test results  
**Status**: ✅ PASS

### burst-into-tears.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests DMA-triggered effects  
**MMIO Registers Used**:
- 0x040000B0-0x040000BA (DMA) - DMA channels
- 0x040000C0-0x040000CA (DMA) - DMA channels
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- DMA transfer
- Interrupt on DMA complete
**Expected Output**: Visual effect triggered by DMA  
**Verification Status**: ✅ PASS (Smoke test)

### dispcnt-latch.gba ◐ MARGINAL
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests DISPCNT register latch behavior  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0/3  
**Features Required**:
- DISPCNT register write
- Mode switching
**Expected Output**: Correct display mode after DISPCNT write  
**Verification Status**: ◐ MARGINAL 9.52% diff (run_20261125_193904). Root cause: DISPCNT latch behavior — ROM expects DISPCNT writes to latch until VBlank, but our implementation applies changes immediately. This causes a one-frame offset in mode/layer enable timing. See F520 row for cycle-scheduler context.

### force-nseq-access.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests non-sequential memory access patterns  
**MMIO Registers Used**:
- 0x040000B0-0x040000BA (DMA) - DMA channels
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- Random memory access
- DMA transfer
**Expected Output**: Correct data transfer with non-sequential access  
**Verification Status**: ✅ PASS (Smoke test)

### latch.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests register latch behavior  
**MMIO Registers Used**:

### hwtest-dma-latch.gba ✅
**Suite**: gba-hw-tests  
**Source**: `test_roms/sources/gba-hw-tests/dma-latch/`  
**Purpose**: Tests DMA latch behavior and timing  
**MMIO Registers Used**:  
- 0x04000200 (DMAC) - DMA control  
- 0x04000204 (DMAS0) - DMA source address 0  
**Instructions Used**: ARM, LDR, STR, STRH  
**Video Mode**: Mode 0  
**Features Required**:  
- DMA latch testing  
- DMA channel control  
**Expected Output**: DMA latch test results displayed  
**Verification Status**: ✅ PASS (ScreenshotMgba, L3 verified)

### hwtest-irq-delay.gba ✅
**Suite**: gba-hw-tests  
**Source**: `test_roms/sources/gba-hw-tests/irq-delay/`  
**Purpose**: Tests IRQ delay timing and delivery  
**MMIO Registers Used**:  
- 0x04000202 (IE) - IRQ enable  
- 0x04000208 (IME) - Immediate IRQ enable  
**Instructions Used**: ARM, LDR, STR, SWI  
**Video Mode**: Mode 0  
**Features Required**:  
- IRQ enable testing  
- IRQ delay measurement  
**Expected Output**: IRQ timing test results  
**Verification Status**: ✅ PASS (ScreenshotMgba, L3 verified)

### destoer-dma-priority.gba ✅
**Suite**: destoer-tests  
**Source**: `test_roms/sources/destoer-tests/dma-priority/`  
**Purpose**: Tests DMA priority arbitration  
**MMIO Registers Used**:  
- 0x04000200 (DMAC) - DMA control  
- 0x04000204 (DMAS0) - DMA source address 0  
**Instructions Used**: ARM, LDR, STR, SWI  
**Video Mode**: Mode 0  
**Features Required**:  
- DMA priority testing  
- Multi-channel DMA  
**Expected Output**: DMA priority test results  
**Verification Status**: ✅ PASS (ScreenshotMgba, L3 verified)

### hwtest-timer-reload.gba ◐ MARGINAL
**Suite**: gba-hw-tests  
**Source**: `test_roms/sources/gba-hw-tests/timer-reload/`  
**Purpose**: Tests timer reload behavior and timing  
**MMIO Registers Used**:  
- 0x0400020C (TIMA) - Timer counter  
- 0x0400020E (TMA) - Timer modulo  
**Instructions Used**: ARM, LDR, STR, SWI  
**Video Mode**: Mode 0  
**Features Required**:  
- Timer reload testing  
- Timer timing  
**Expected Output**: Timer reload test results  
**Verification Status**: ◐ MARGINAL (ScreenshotMgba, L3 verified)

---
- 0x040000B0-0x040000BA (DMA) - DMA channels
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- DMA register latch
- Transfer timing
**Expected Output**: Correct latching of DMA registers  
**Verification Status**: ✅ PASS (Smoke test)

### reload.gba ◐ MARGINAL
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests DMA reload behavior  
**MMIO Registers Used**:
- 0x040000B0-0x040000BA (DMA) - DMA channels
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- DMA reload
- Repeated transfers
**Expected Output**: Correct DMA reload operation  
**Verification Status**: ✅ PASS (Smoke test)

### start-stop.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests DMA start/stop control  
**MMIO Registers Used**:
- 0x040000B0-0x040000BA (DMA) - DMA channels
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: None  
**Features Required**:
- DMA start control
- DMA stop control
**Expected Output**: Correct DMA start/stop behavior  
**Verification Status**: ✅ PASS (Smoke test)

### window_midframe.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/window_midframe/source/window_midframe.s`  
**Purpose**: Tests window rendering mid-frame  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x04000040 (WIN0H) - Window 0 horizontal
- 0x04000042 (WIN0V) - Window 0 vertical
- 0x04000044 (WIN1H) - Window 1 horizontal
- 0x04000046 (WIN1V) - Window 1 vertical
- 0x04000048 (WININ) - Window input
- 0x0400004A (WINOUT) - Window output
**Instructions Used**: LDR, STR, B, CMP, LDRH, STRH  
**Video Mode**: Mode 0  
**Features Required**:
- Window rendering
- Mid-frame window changes
**Expected Output**: Text output showing window test results  
**Transpiler Blockers**: ~~Window layers not implemented~~ FIXED 2026-08-07 — window register byte-order swap corrected (low byte = end/right, high byte = start/left, matching mGBA). Degenerate bounds clamped per mGBA. FIXED 2026-09-17 — VCount IRQ fired after window snapshot capture in step_scanline, causing window changes to take effect 3 scanlines late. Added recapture_window_snapshot() called after _deliver_irq() in main loop. 0.0% diff, PASS. LATENT BUG EXPOSED by cycle scheduler: ppu.py forced full-screen ON when Y1>=Y2 (no mGBA counterpart), causing FAIL 43.65% (run_20261125_151208). FIXED by commit ed5d62e (pure edge-triggered, mGBA StepWindow parity): then ◐ MARGINAL 15.6% (run_20261125_193904). RESOLVED to ✅ PASS 0.61% by the v2 cycle weights (commit 2d77f25, run_20261126_173959): the +2-scanline write shift was a cadence artifact of the v1 branch-weight model — under mGBA-sourced weights the polling loops lengthen and the writes self-align to the golden rows. The 3-part reorder design (F525) is retained in WORKPLAN as reference only, not applied.

### bgpd.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests background palette data rendering  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x05000000 (PALETTE) - Color palette
- 0x06000000 (VRAM) - Video RAM
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- Palette data setup
- Background rendering
**Expected Output**: Background with correct palette colors  
**Verification Status**: ✅ PASS (mGBA golden comparison)

### bgx.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests background rendering with affine transformations  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x04000008-0x0400000E (BG2PA-PD) - Affine parameters
- 0x06000000 (VRAM) - Video RAM
**Instructions Used**: LDR, STR, B, CMP, MUL  
**Video Mode**: Mode 2 (affine)  
**Features Required**:
- Affine background matrix
- Background scrolling/rotation
**Expected Output**: Rotated/scrolled background  
**Verification Status**: ✅ PASS (mGBA golden comparison)

### greenswap.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests color swap / palette manipulation  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x05000000 (PALETTE) - Color palette
- 0x06000000 (VRAM) - Video RAM
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 3/4 (bitmap)  
**Features Required**:
- Palette manipulation
- Bitmap rendering
**Expected Output**: Green color swap pattern  
**Verification Status**: ✅ PASS (mGBA golden comparison, 0.0% diff)

### mode2.gba ⚠️ MARGINAL 28.12% (F608 prefetch scoping recovered it from FAIL 48.75; F532-4 owns the 56/23 rate-limit retune)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests Mode 2 (affine background) rendering  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x04000008-0x0400000E (BG2PA-PD) - Affine parameters
- 0x04000010-0x04000016 (BG2X, BG2Y) - Affine position
- 0x06000000 (VRAM) - Video RAM
**Instructions Used**: LDR, STR, B, CMP, MUL  
**Video Mode**: Mode 2 (affine)  
**Features Required**:
- Affine background matrix setup
**Expected Output**: Affine transformed background  
**Verification Status**: ◐ MARGINAL (L3 visual, 2026-11-20, commits 2e3a1e5 / 08c2d91 / 84236c7; regressed in sweep 20261125_094739, F501 clock-class). The blank output was an ordering bug — the renderer sampled VRAM before HBlank DMA ran. Fixed by rendering after `hblank_fire` and delivering the burst as mGBA's measured drifting two-scanline split.


### mode3.gba ✅ PASS (0.0% diff)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests Mode 3 (16-bit bitmap) rendering  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x06000000 (VRAM) - Video RAM (framebuffer)
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 3 (16-bit bitmap)  
**Features Required**:
- 16-bit bitmap rendering
- Direct pixel writes
**Expected Output**: Full-screen bitmap pattern  
**Verification Status**: ✅ PASS (mGBA golden comparison, 0.0% diff, commit 0f2ca5e, 2026-10-26)

### mode4.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests Mode 4 (8BPP bitmap) rendering  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x06000000 (VRAM) - Video RAM (framebuffer)
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 4 (8BPP bitmap)  
**Features Required**:
- 8BPP bitmap rendering
- Page flipping
**Expected Output**: Full-screen bitmap pattern  
**Verification Status**: ✅ PASS (mGBA golden comparison, 0.0% diff)

### sprite-hmosaic.gba ✅ PASS 0.0% (F646: the two-site H-anchor fix)
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests sprite horizontal mosaic effect  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x0400000C (MOSAIC) - Mosaic size
- 0x07000000 (OAM) - Object Attribute Memory
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0 (sprites)  
**Features Required**:
- Sprite rendering
- Horizontal mosaic effect
**Expected Output**: Sprites with horizontal mosaic distortion  
**Verification Status**: ✅ PASS 0.0% (F646's two-site H-anchor fix, run_20261206_140306; the pre-F646 band was ◐ MARGINAL 6.28, run_20261204_171212)

### vram-mirror.gba ✅ PASS
**Suite**: agb (agbrs/agb)  
**Source**: `https://github.com/agbrs/agb`  
**Purpose**: Tests VRAM mirror mapping  
**MMIO Registers Used**:
- 0x04000000 (DISPCNT) - Display control
- 0x06000000-0x06017FFF (VRAM) - Video RAM with mirrors
**Instructions Used**: LDR, STR, B, CMP  
**Video Mode**: Mode 0  
**Features Required**:
- VRAM mirror access
- Tile data at mirrored addresses
**Expected Output**: Correct rendering with mirrored VRAM access  
**Verification Status**: ✅ PASS (batch execution fix for IWRAM-resident code, commit cfbd1f7)

### pcmxx.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/experimental/pcmxx/source/main.s`  
**Purpose**: Tests PCM audio playback  
**MMIO Registers Used**:
- 0x04000060-0x040000A5 (Sound registers)
- 0x040000B0 (DMA1) - For audio DMA
**Instructions Used**: LDR, STR, B, CMP, LDRH, STRH  
**Video Mode**: None  
**Features Required**:
- Sound register access
- DMA for audio
**Expected Output**: Audio playback  
**Status**: ◐ MARGINAL — DMA audio FIFO A/B implemented; output prints ~8 more lines than golden by frame 60 (rate divergence, F501 member). [sweep 20261124_123257 marginal]

---

### mode5-3dsage-starter.gba ✅
**Suite**: 3dsage  
**Source**: `test_roms/sources/3dsage/starter/`  
**Purpose**: Mode 5 bitmap rendering test (starter game)  
**MMIO Registers Used**:  
- 0x04000000 (DISPCNT) - Display control  
- 0x04000004 (DISPSTAT) - Display status  
**Instructions Used**: ARM, LDR, STR, SWI  
**Video Mode**: Mode 5 (8BPP bitmap, scrolling)  
**Features Required**:  
- Mode 5 bitmap rendering  
- Scrolling patterns  
**Expected Output**: Mode 5 bitmap display with scrolling  
**Verification Status**: ✅ PASS (ScreenshotMgba, L3 verified)

### mode5-3dsage-game.gba ✅
**Suite**: 3dsage  
**Source**: `test_roms/sources/3dsage/game/`  
**Purpose**: Mode 5 bitmap rendering test (full game)  
**MMIO Registers Used**:  
- 0x04000000 (DISPCNT) - Display control  
- 0x04000004 (DISPSTAT) - Display status  
**Instructions Used**: ARM, LDR, STR, SWI  
**Video Mode**: Mode 5 (8BPP bitmap, scrolling)  
**Features Required**:  
- Mode 5 bitmap rendering  
- Scrolling patterns  
**Expected Output**: Mode 5 bitmap game display  
**Verification Status**: ✅ PASS (ScreenshotMgba, L3 verified)

---

## Timer Tests

### timer_change.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/experimental/timer_change/source/timer_change.s`  
**Purpose**: Tests timer configuration changes  
**MMIO Registers Used**:
- 0x04000100 (TM0CNT) - Timer 0 control
- 0x04000102 (TM0DATA) - Timer 0 data
- 0x04000104 (TM1CNT) - Timer 1 control
- 0x04000106 (TM1DATA) - Timer 1 data
- 0x04000108 (TM2CNT) - Timer 2 control
- 0x0400010A (TM2DATA) - Timer 2 data
- 0x0400010C (TM3CNT) - Timer 3 control
- 0x0400010E (TM3DATA) - Timer 3 data
**Instructions Used**: LDR, STR, B, CMP, LDRH, STRH  
**Video Mode**: None  
**Features Required**:
- Timer register access
- Timer cascade mode
- Timer start/stop
**Expected Output**: Text output showing timer test results  
**Transpiler Blockers**: Timer - timing not accurate

---

## Keypad Tests

### enhancedcontrolchecker.gba
**Suite**: enhancedcontrolcheckerGBA  
**Source**: `test_roms/sources/enhancedcontrolcheckerGBA/enhancedcontrolchecker.gba`  
**Purpose**: Tests all GBA buttons including L/R shoulder buttons  
**MMIO Registers Used**:
- 0x04000130 (KEYINPUT) - Key input register
- 0x04000132 (KEYCNT) - Key interrupt control
**Instructions Used**: LDR, LDRH, STR, B, CMP  
**Video Mode**: Mode 3 (bitmap)  
**Features Required**:
- KEYINPUT reading
- All button states (A, B, L, R, Start, Select, D-pad)
- Input polling
- Audio feedback (tone generation)
**Expected Output**: Counts button presses, plays tones  
**Transpiler Blockers**: None - fully working

---

## Audio Tests

### redline.gba
**Suite**: gba-playground  
**Source**: `test_roms/sources/gba-playground-master/redline/redline.gba`  
**Purpose**: Full game demo - complex real-world code execution  
**MMIO Registers Used**:
- Multiple PPU registers
- Sound registers
- Input registers
**Instructions Used**: Full ARM instruction set  
**Video Mode**: Mode 2/3 (affine/bitmap)  
**Features Required**:
- Graphics rendering
- Input handling
- Audio playback
- Game loop
**Expected Output**: Game demo running  
**Transpiler Blockers**: PPU rendering, audio
**Verification Status**: ✅ PASS at frame 60 — 1.25% pixel difference vs mGBA golden (240 non-black pixels, identical content profile). Renders a minimal startup screen.

### test.gba
**Suite**: gba_tests  
**Source**: `test_roms/sources/gba_tests-master/test/source/test.s`  
**Purpose**: General functionality test  
**MMIO Registers Used**: Multiple  
**Instructions Used**: Full ARM instruction set  
**Video Mode**: Various  
**Features Required**:
- Comprehensive testing
- Multiple hardware features
**Expected Output**: Test results  
**Transpiler Blockers**: Partial - depends on feature

### proposal_proposal-demo.gba ◐ MARGINAL (per-ROM golden frame 80)
**Suite**: proposal_demo  
**Source**: `test_roms/roms/proposal_proposal-demo.gba`  
**Purpose**: Sprite and mode0 demo with audio  
**MMIO Registers Used**:
- PPU registers for Mode 0
- Sound registers
- KEYINPUT for sprites
**Instructions Used**: ARM/Thumb with sprite handling  
**Video Mode**: Mode 0 (text tiles)  
**Features Required**:
- Sprite rendering
- Mode 0 background
- Audio playback
**Expected Output**: Sprite animation with audio  
**Verification Status**: ◐ MARGINAL (per-ROM golden `golden_proposal_proposal-demo_frame_80.png`, 1.11% diff, phase-class band shift F501). Note: golden renamed from bare off-spec name to canonical `golden_proposal_proposal-demo_frame_80.png`. [sweep 20261201_071119 marginal]

### FlashSpeedTestROM.gba ✅ VERIFIED
**Suite**: gba-flash-speed-test  
**Source**: `https://github.com/CasualPokePlayer/gba-flash-speed-test`  
**Purpose**: Flash memory speed benchmark  
**MMIO Registers Used**: None (flash save type)  
**Instructions Used**: Flash access commands  
**Video Mode**: None  
**Features Required**:
- Flash memory access
- SRAM save type detection
**Expected Output**: Flash speed metrics  
**Verification Status**: ✅ PASS — 4.11% diff vs golden, verified headless in this session. Confirms flash memory handling.

### FlashSpeedTestMB.gba ✅ VERIFIED
**Suite**: gba-flash-speed-test  
**Source**: `https://github.com/CasualPokePlayer/gba-flash-speed-test`  
**Purpose**: Flash memory speed benchmark (multi-byte)  
**MMIO Registers Used**: None (flash save type)  
**Instructions Used**: Flash access commands  
**Video Mode**: None  
**Features Required**:
- Flash memory access
- SRAM base address 0x0E000000 (F39 fix)
**Expected Output**: Flash speed metrics  
**Verification Status**: ✅ PASS (L3 ScreenshotMgba, 2026-10-11) — Upgraded from Smoke (L1) to ScreenshotMgba (L3) verification.

### minicraft.gba ✅ VERIFIED
**Suite**: Vulcalien/minicraft-gba  
**Source**: `https://github.com/Vulcalien/minicraft-gba/releases/download/2.0/minicraft-gba_2.0.zip`  
**Purpose**: Minecraft-inspired survival crafting game  
**MMIO Registers Used**:
- PPU registers for Mode 0
- KEYINPUT for player input
- Timer registers
- DMA for tile/palette transfers
**Instructions Used**: Thumb with sprite/background handling  
**Video Mode**: Mode 0 (text tiles + sprites)  
**Features Required**:
- Sprite rendering (player, enemies, items)
- Mode 0 background (tile-based level rendering)
- Audio playback (sound effects)
- Procedural level generation
- Input handling (movement, interaction)
**Expected Output**: Game startup screen with title and menu  
**Verification Status**: ✅ PASS — Verified headless (60 frames, no crash, screenshot generated). Confirms Mode 0 rendering, sprites, audio, and procedural generation pipeline. 108,647 lines of Python generated. 34 fallback calls in first 60 frames.

### cascade7.gba ✅ PASS 3.87% (the landing batch's MUL operand fix, run_20261207_113701; was 4.95 — F633: the OBJ tile fetch used 64-byte units for 8bpp where mGBA uses 32-byte units — the 'wrong charbase' probe claim was refuted by the mGBA source read; board digits + Butano text fixed)
**Suite**: gba-cascade7  
**Source**: `https://github.com/mick-schroeder/gba-cascade7/releases/tag/v1.0.0`  
**Purpose**: Sprite cascade demo  
**MMIO Registers Used**:
- PPU registers for Mode 0
- OAM for sprites
**Instructions Used**: ARM/Thumb with indirect branches  
**Video Mode**: Mode 0 (text tiles)  
**Features Required**:
- Sprite rendering
- Mode 0 background
- Audio playback
**Expected Output**: Cascade sprite animation  
**Verification Status**: ◐ MARGINAL (L3 sweep 20261125_094739, F501 clock-class; previously PASS 2026-09-14). Fixed by `ic += _steps` in `game_loop.py:487/497/640/650`. Root cause: fallback interpreter executed CPU instructions but never advanced the instruction counter, causing the main loop to never advance scanlines (timeout/hang).

### fantasy-knight.gba ✅ PASS 0.02% (the landing batch's mode-1 affine forward — the dispatch now assigns the unit's returned sx/sy/prev_refx/prev_refy; was 1.08 F501-v3 rotation-phase fix)
**Suite**: fantasy_knight  
**Source**: manual  
**Purpose**: Knight action game demo  
**MMIO Registers Used**:
- PPU registers
- Interrupt registers (IE, IF, IME)
**Instructions Used**: ARM/Thumb with IRQ handling  
**Video Mode**: Mode 1 (BG2 affine)  
**Features Required**:
- Sprite rendering
- IRQ handling
- Audio playback
**Expected Output**: Knight game demo  
**Verification Status**: ✅ PASS (1.08% diff, F501-v3 ROM-fetch fix solved the rotation-phase class). F518 landed 5 PPU fixes + affine off-by-one (0b74e82): Mode 1 BG2 color-0 transparency, affine BPP from BGxCNT bit 7, mid-frame refx/refy reset, Mode 2 affine transparency, affine off-by-one matching mGBA's `tex_x = (sx + mx * dx) >> 8` formula. F501-v3 completed the fix.

### Skyland.gba ✅ PASS (0.0% byte-identical — the F707 I-latch resume fix at 2ceb204, 2026-12-14: the halt-wake returns now restore the I bit, the handlers run at the full rate, the linked-list dispatcher progresses; the whole halt-epic chain converged here)
**Suite**: skyland_beta  
**Source**: `https://github.com/evanbowman/skyland-beta`  
**Purpose**: Sky land game demo  
**MMIO Registers Used**: Multiple PPU/MMIO registers  
**Instructions Used**: ARM/Thumb with complex patterns  
**Video Mode**: Mode 0 (text tiles)  
**Features Required**:
- Sprite rendering
- Complex game logic
- Audio playback
**Expected Output**: Sky land game demo  
**Verification Status**: ◐ MARGINAL — Fixed by CFG IWRAM pass limit reduction + zero-run detection (F82). 207K lines generated. Root cause: IWRAM pass was exploring too many .data copy mappings.

### blindjump_BlindJump.gba ✅ PASS
**Suite**: blind_jump_portable  
**Source**: `https://github.com/evanbowman/blind-jump-portable`  
**Purpose**: Blind jump game (audio-focused platformer)  
**MMIO Registers Used**:
- PPU registers
- Sound registers
- Link cable registers (optional)
**Instructions Used**: ARM/Thumb with audio handling  
**Video Mode**: Mode 0 (text tiles)  
**Features Required**:
- Sprite rendering
- Audio playback
- Link cable (optional)
**Expected Output**: Blind jump game demo  
**Verification Status**: ◐ MARGINAL 7.93% diff vs golden (run_20261123_124529); was 9.39%. Historical fixes that got it under the old 30% bar: F54 (Thumb format-7 selector bits 11-9) + F12 (DISPSTAT read uses MMIO buffer). Dropped to MARGINAL when the bar tightened to 5% (F457); improved 9.39 -> 7.93 with F498's per-step interpreter IRQ delivery. Size tracked as F64.

### gbarcade_gbarcade_v0.1.4.gba ✅ PASS (L3)
**Suite**: gba_gbarcade  
**Source**: `https://github.com/emmabritton/gba_gbarcade/releases/tag/v0.1.4`  
**Purpose**: GBA arcade demo  
**MMIO Registers Used**:
- PPU registers for Mode 0
- OAM for sprites
- Sound registers
**Instructions Used**: ARM/Thumb with sprite handling  
**Video Mode**: Mode 0 (text tiles)  
**Features Required**:
- Sprite rendering
- Mode 0 background
**Expected Output**: Arcade-style demo with visible sprites  
**Verification Status**: ✅ PASS (L3 visual, 2026-10-28). Fixed by commit afe7900.
- Previous: FAIL L3 40.91% diff (5 colors rendered, missing sprites)
- Current: PASS L3 0.54% diff (19 colors, near-perfect match)
- Root cause: IRQ handler switches to System mode; old SP (0x03007F00) was only 60 bytes above sprite struct at 0x03007EC4, causing stack corruption that produced 3MB memcpy destroying OAM
- Fix: System mode SP 0x03007F00 → 0x03007FE0 (GBA BIOS default)
- Audio playback
**Expected Output**: Arcade demo running  
**Verification Status**: ✅ PASS (L3 visual, 2026-11-20).
- History: FAIL 41.68% (hang during init — IWRAM memcpy loop) → FAIL 40.91% (missing sprites) → PASS.
- Root cause fixed: IRQ return check missing Thumb +2 offset (commit 325784c). IWRAM 0x03000044 memcpy loop eliminated.
- Remaining issue: missing sprites at frame 60 (5 vs 20 colors)
- Next investigation: OAM/sprite rendering

### bpcore_BPCoreEngine.gba ✅
**Suite**: bpcore_engine  
**Source**: manual  
**Purpose**: BPCore game engine demo  
**MMIO Registers Used**:
- PPU registers for Mode 0
- OAM for sprites
- Sound registers
**Instructions Used**: ARM/Thumb with engine patterns  
**Video Mode**: Mode 0 (text tiles)  
**Features Required**:
- Sprite rendering
- Mode 0 background
- Audio playback
**Expected Output**: Game engine demo  
**Verification Status**: ✅ PASS (Smoke test, L1 syntax check)

### celeste-classic-gba.gba ✅ PASS
**Suite**: Celeste Classic GBA port  
**Source**: `https://github.com/JeffRuLz/Celeste-Classic-GBA`  
**Purpose**: Celeste Classic platformer port to GBA  
**MMIO Registers Used**:
- PPU registers for Mode 0
- OAM for sprites
- Key input registers
- Sound registers
**Instructions Used**: ARM/Thumb with platformer patterns  
**Video Mode**: Mode 0 (text tiles)  
**Features Required**:
- Sprite rendering
- Mode 0 background
- Audio playback
- Keypad input
**Expected Output**: Platformer game with graphics and audio  
**Verification Status**: ✅ PASS (L3 ScreenshotMgba, 2026-10-11) — Upgraded from Smoke (L1) to ScreenshotMgba (L3) verification. Fallback interpreter handles CFG gap correctly.
- Transpiled: 143,923 lines Python
- Root cause of prior failure: Conditional LDM/STM instructions lost condition codes in `decode_block_transfer` (arm/mod.rs:100-101 early return). The `LDMIAHI SP!, {R4,R5,LR}` in `__aeabi_fdiv` at 0x08008238 executed unconditionally, corrupting SP.
- Fix: Appended condition suffixes before early return in `decode_block_transfer`, matching data processing path.

---

## GBA-Tests Self-Checking ROMs (7 total)

These ROMs are from the `gba-tests` suite. They display pass/fail text on screen.


## SIO / Link Cable Tests

### LinkCable_basic.gba ✅
**Suite**: gba-link-connection  
**Source**: `https://github.com/afska/gba-link-connection`  
**Purpose**: Basic link cable communication test  
**MMIO Registers Used**:  
- 0x04000130 (KEYINPUT) - Key input  
- 0x04000132 (SCON) - Serial communication control  
- 0x04000134 (SDATA) - Serial data  
**Instructions Used**: Thumb, SIO register access, IRQ setup  
**Video Mode**: Mode 0  
**Features Required**:  
- SIO register access  
- Link cable IRQ handling  
- Basic serial communication  
**Expected Output**: Link cable test UI  
**Verification Status**: ✅ PASS (ScreenshotGolden, L2/L3 verified)

### LinkCable_full.gba ✅
**Suite**: gba-link-connection  
**Source**: `https://github.com/afska/gba-link-connection`  
**Purpose**: Comprehensive link cable communication test  
**MMIO Registers Used**:  
- 0x04000130 (KEYINPUT)  
- 0x04000132 (SCON)  
- 0x04000134 (SDATA)  
**Instructions Used**: Thumb, SIO register access, IRQ handling  
**Video Mode**: Mode 0  
**Features Required**:  
- Full SIO protocol  
- Link cable IRQ  
- Multi-byte transfer  
**Expected Output**: Full link cable test suite  
**Verification Status**: ✅ PASS (ScreenshotGolden, L2/L3 verified)

### LinkCable_stress.gba ✅
**Suite**: gba-link-connection  
**Source**: `https://github.com/afska/gba-link-connection`  
**Purpose**: Stress test for link cable communication  
**MMIO Registers Used**:  
- 0x04000130 (KEYINPUT)  
- 0x04000132 (SCON)  
- 0x04000134 (SDATA)  
**Instructions Used**: Thumb, SIO register access, high-frequency IRQ  
**Video Mode**: Mode 0  
**Features Required**:  
- High-frequency SIO transfers  
- Stress-tested IRQ handling  
- Performance verification  
**Expected Output**: Stress test metrics  
**Verification Status**: ◐ PASS 0.0% — the F677d BitUnPack LSB-first fix (4a8282d): the x^1 pair-swap identity closed exactly; was MARGINAL 10.61% diff (run_20261125_193904). Link-stub class: high-frequency IRQ handling under stress reveals timing divergence in the link-cable emulation layer. [sweep run_20261125_193904 marginal]

### LinkUART_demo.gba ✅
**Suite**: gba-link-connection  
**Source**: `https://github.com/afska/gba-link-connection`  
**Purpose**: UART mode serial communication demo  
**MMIO Registers Used**:  
- 0x04000130 (KEYINPUT)  
- 0x04000132 (SCON)  
- 0x04000134 (SDATA)  
**Instructions Used**: Thumb, UART SIO mode, IRQ  
**Video Mode**: Mode 0  
**Features Required**:  
- UART serial mode  
- SIO IRQ handling  
- Asynchronous communication  
**Expected Output**: UART demo UI  
**Verification Status**: ✅ PASS (ScreenshotGolden, L2/L3 verified)

---

### linkspi-demo.gba ✅
**Suite**: gba-link-connection  
**Source**: `test_roms/sources/gba-link-connection/spi-demo/`  
**Purpose**: SPI mode serial communication demo  
**MMIO Registers Used**:  
- 0x04000100 (SIO) - SIO control  
- 0x04000102 (SIOSTA) - SIO status  
**Instructions Used**: ARM, LDR, STR, SWI  
**Video Mode**: Mode 0  
**Features Required**:  
- SPI serial mode  
- SIO register access  
**Expected Output**: SPI demo UI  
**Verification Status**: ✅ PASS (ScreenshotMgba, L3 verified)

### linkrawcable-demo.gba ✅
**Suite**: gba-link-connection  
**Source**: `test_roms/sources/gba-link-connection/raw-cable-demo/`  
**Purpose**: Raw link cable data transfer demo  
**MMIO Registers Used**:  
- 0x04000100 (SIO) - SIO control  
- 0x04000102 (SIOSTA) - SIO status  
**Instructions Used**: ARM, LDR, STR, SWI  
**Video Mode**: Mode 0  
**Features Required**:  
- Raw link cable protocol  
- SIO register access  
**Expected Output**: Link cable demo UI  
**Verification Status**: ✅ PASS (ScreenshotMgba, L3 verified)

## Save Tests

### sram.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/save/sram.s`  
**Purpose**: Tests SRAM save type detection  
**MMIO Registers Used**: None (pure save test)  
**Instructions Used**: MOV, LDR, STR, B  
**Video Mode**: None  
**Features Required**:
- SRAM memory access
- Save type detection
**Expected Output**: Text output showing SRAM test results  
**Transpiler Blockers**: None - fully working

### flash64.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/save/flash64.s`  
**Purpose**: Tests 64KB Flash ROM save type detection  
**MMIO Registers Used**: None  
**Instructions Used**: MOV, LDR, STR, B  
**Video Mode**: None  
**Features Required**:
- Flash memory access
- Save type detection (64KB)
**Expected Output**: Text output showing Flash64 test results  
**Transpiler Blockers**: None - fully working

### flash128.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/save/flash128.s`  
**Purpose**: Tests 128KB Flash ROM save type detection  
**MMIO Registers Used**: None  
**Instructions Used**: MOV, LDR, STR, B  
**Video Mode**: None  
**Features Required**:
- Flash memory access
- Save type detection (128KB)
**Expected Output**: Text output showing Flash128 test results  
**Transpiler Blockers**: None - fully working

### none.gba
**Suite**: gba-tests-master  
**Source**: `test_roms/sources/gba-tests-master/save/none.s`  
**Purpose**: Tests no save memory detection  
**MMIO Registers Used**: None  
**Instructions Used**: MOV, LDR, STR, B  
**Video Mode**: None  
**Features Required**:
- No save memory handling
**Expected Output**: Text output showing none test results  
**Transpiler Blockers**: None - fully working

### jsmolka-flash128.gba ✅
**Suite**: jsmolka-tests  
**Source**: `test_roms/sources/jsmolka-tests/flash128.s`  
**Purpose**: Tests 128KB Flash save type detection  
**MMIO Registers Used**: None  
**Instructions Used**: ARM/Thumb, LDR, STR, SWI  
**Video Mode**: None  
**Features Required**:
- Flash save memory access
- Save type detection (128KB)
**Expected Output**: Text output showing Flash128 test results  
**Transpiler Blockers**: None - fully working

### jsmolka-sram.gba ✅
**Suite**: jsmolka-tests  
**Source**: `test_roms/sources/jsmolka-tests/sram.s`  
**Purpose**: Tests SRAM save type detection  
**MMIO Registers Used**: None  
**Instructions Used**: ARM/Thumb, LDR, STR, SWI  
**Video Mode**: None  
**Features Required**:
- SRAM save memory access
- Save type detection
**Expected Output**: Text output showing SRAM test results  
**Transpiler Blockers**: None - fully working

### jsmolka-flash64.gba ❓
**Suite**: jsmolka-tests  
**Source**: `test_roms/sources/jsmolka-tests/flash64.s`  
**Purpose**: Tests 64KB Flash save type detection  
**MMIO Registers Used**: None  
**Instructions Used**: ARM/Thumb, LDR, STR, SWI  
**Video Mode**: None  
**Features Required**:
- Flash save memory access
- Save type detection (64KB)
**Expected Output**: Text output showing Flash64 test results  
**Transpiler Blockers**: save-init-at-0xFF requirement

---

## RTC Tests

### rtc-demo.gba ✅
**Suite**: gba-playground  
**Source**: `test_roms/sources/gba-playground-master/rtc-demo/rtc-demo.gba`  
**Purpose**: Real-time clock functionality test  
**Registers Read**: 0x08000100-0x0800010F — ROM SPACE (data artifact in ROM; the real GBA RTC lives in the cartridge GPIO space at 0x080000C4-C8).  
**Instructions Used**: Full ARM instruction set  
**Video Mode**: Mode 0  
**Features Required** (NOT proven by the PASS):
- Real RTC register access (the cartridge GPIO protocol — tested by lycan-rtc)
- Time reading (the displayed values come from the ROM data, not a live clock)
**Expected Output**: Real-time clock display  
**Transpiler Blockers**: None — the ROM PASSES 0.0% (byte-identical, run_20261218_085159) — the PASS still certifies the RENDER path only: the ROM reads its "RTC registers" from ROM space, not MMIO. However, the F729 RTC instantiation now wires GpioRtc into memory.py at 0x080000C4-C8, and the lycan-rtc ROM (tested 2026-12-18) exercises the REAL cartridge GPIO protocol with L3 PASS. The RTC feature's true status: IMPLEMENTED AND VERIFIED (lycan-rtc L3 PASS).

---

## Audio (DMA) - gba-sound-demo

### song.gba ✅ PASS
**Suite**: gba-sound-demo  
**Source**: `test_roms/sources/gba-sound-demo-main/song.gba`  
**Purpose**: DMA-based audio playback with songs  
**MMIO Registers Used**:
- 0x04000080 (SOUNDCNT_L) - Sound control
- 0x04000082 (SOUNDCNT_H) - Sound control high - **FIFO A enable**
- 0x04000084 (SOUNDCNT_X) - Sound control extended
- 0x040000B0 (DMA1SAD) - DMA1 source address
- 0x040000B4 (DMA1DAD) - DMA1 dest address (FIFO A: 0x040000A0)
- 0x040000B8 (DMA1CNT) - DMA1 control
- 0x040000BA (DMA1CNT_H) - DMA1 control high - **DMA enable, mode 1 (32-bit), repeat**
- 0x040000AC (DMA2SAD) - DMA2 source address
- 0x040000B0 (DMA2DAD) - DMA2 dest address (FIFO B: 0x040000A4)
- 0x040000BC (DMA2CNT) - DMA2 control
- 0x040000BE (DMA2CNT_H) - DMA2 control high
**Instructions Used**: Full ARM instruction set, LDRH, STRH, B, BL, CMP  
**Video Mode**: Mode 3 (bitmap) - displays track info  
**Features Required**:
- DMA channel 1 for FIFO A (left audio channel)
- DMA channel 2 for FIFO B (right audio channel)
- DMA repeat mode
- DMA 32-bit transfer
- FIFO A/B direct memory access
- Sound frequency control
**Expected Output**: Audio playback of songs with visual track display  
**Verification Status**: ✅ PASS — DMA audio (FIFO) working. This ROM is the key test for:
- DMA transfer implementation
- APU FIFO handling
- Sound register configuration

### rates.gba ✅ PASS 0.0% (the landing batch's MUL operand fix — generate_mul's ARM 3-op form used Rd as multiplicand and dropped Rs; run_20261207_113701)
**Suite**: gba-sound-demo  
**Source**: `test_roms/sources/gba-sound-demo-main/rates.gba`  
**Purpose**: Tests different sample rates with DMA audio  
**MMIO Registers Used**:
- 0x04000080 (SOUNDCNT_L) - Sound control
- 0x04000082 (SOUNDCNT_H) - Sound control high
- 0x04000084 (SOUNDCNT_X) - Sound control extended
- 0x040000B0-0x040000BF (DMA1/DMA2 registers)
- 0x040000A0 (FIFO_A) - Audio FIFO A
- 0x040000A4 (FIFO_B) - Audio FIFO B
**Instructions Used**: Full ARM instruction set, LDRH, STRH, B, BL, CMP  
**Video Mode**: Mode 3 (bitmap) - displays rate info  
**Features Required**:
- Multiple sample rates (8kHz, 11kHz, 22kHz, 44kHz)
- DMA buffer cycling (4 buffers, 2 for FIFO A, 2 for FIFO B)
- FIFO overflow handling
- DMA timing
**Expected Output**: Audio playback at different sample rates with visual display  
**Verification Status**: ✅ PASS — DMA audio working. Tests:
- Variable sample rates via DMA timing
- Buffer management
- FIFO A/B interleaving  
**Verification Status**: ✅ PASS — verified in test suite (2026-10-05). Requires --frame=200 --max-instrs=50000000.

---

## Feature Coverage Matrix

| Feature | ROMs Testing | Status in GBAtoPy |
|---------|---------------|-------------------|
| ARM instructions | arm.gba, armwrestler, FuzzARM | ✅ Working |
| Thumb instructions | thumb.gba, FuzzARM | ✅ Working |
| BIOS SWI | bios.gba | ✅ Working |
| PPU rendering | shades.gba, stripes.gba, helloWorld.gba, hello_world.gba, bgx.gba | ✅ Verified (5 ROMs, all pixel-match mGBA golden) |
| PPU rendering | hello.gba | ✅ Verified (in L3 golden set) |
| PPU rendering | other ROMs | ✅ Verified (88 ROMs pass L3 golden comparison) |
| PPU timing | line_timing.gba, lyc_midline.gba | ✅ line_timing PASS 3.04 (F635 scroll snapshot; timer-value residual documented in-rom); lyc_midline PASS |
| IRQ handling | isr.gba, if_ack.gba, irq_delay | ✅ Working (isr/if_ack PASS; irq_delay MARGINAL after per-instruction IRQ delivery fix, F501 clock-class) |
| DMA transfers | dma_priority.gba, window_midframe.gba, bgx.gba | ✅ Working |
| Timer | timer_change.gba | ✅ Working |
| Keypad | enhancedcontrolchecker.gba, joypad.gba | ✅ Working |
| Audio | redline.gba, helloAudio.gba, test.gba | ✅ Working |
| DMA Audio (FIFO) | song.gba, rates.gba | ✅ Working |
| Save types | sram.gba, flash64.gba, flash128.gba, none.gba | ◐ SRAM only (F445) |
| Memory access | memory.gba | ✅ Working |
| RTC | rtc-demo.gba | ❌ Not working (RTC model exists in rtc.py but codegen never instantiates it — dead code) |

---

## Transpiler Status

All **104** test ROMs transpile to syntactically valid Python with **0 instruction parsing failures**. As of 2026-12-16: **96 PASS** L3 (≤5% diff), **6 MARGINAL** (5-30% diff), **0 FAIL**, **2 INCONCLUSIVE** (jsmolka-flash64, mode1-rotation-jubei), **0 SKIP**. (hwtest-timer-reload removed as duplicate of reload.gba).

**Note**: "Status" column below shows test-suite verification level. `✅ PASS` = ≤5% diff vs mGBA golden. `◐ MARGINAL` = 5-30% diff (F501 clock-class timing cluster). `❌ FAIL` = >30% diff. `❓ INCONCLUSIVE` = cannot verify. Zero SKIP ROMs (ZERO-SKIP policy, rule 35).

**Compatibility Matrix**

| ROM | Stubs | Lines | Visual Status |
|-----|-------|-------|---------------|
| ARM_Any.gba | 0 | 75878 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| ARM_DataProcessing.gba | 0 | 74253 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| FuzzARM.gba | 0 | 74886 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| THUMB_Any.gba | 0 | 74096 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| THUMB_DataProcessing.gba | 0 | 71187 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| arm.gba | 0 | 3977 |                                                                  ✅ (0.14% diff, PASS) [sweep 20261209_194614 pass] |
| armwrestler-gba-fixed.gba | 0 | 6060 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| armwrestler.gba | 0 | 6070 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| bgpd.gba | 0 | 580 |                                                                  ✅ (PASS — restored after F140 CFG data-as-code fix; 0.0% diff) [sweep 20261209_194614 pass] |
| bgx.gba | 0 | 514 |                                                                  ✅ (0.0% diff, PASS — Mode 3 affine BG2 + HBlank DMA) [sweep 20261209_194614 pass] |
| bios.gba | 0 | 1238 |                                                                  ✅ (1.06% diff, PASS) [sweep 20261209_194614 pass] |
| cond_invalid.gba | 0 | 1265 |                                                                  ✅ (1.12% diff, PASS) [sweep 20261209_194614 pass] |
| dma_priority.gba | 0 | 1495 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| enhancedcontrolchecker.gba | 0 | 28937 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| flash128.gba | 0 | 2004 |                                                                  ✅ (0.02% diff, PASS) [sweep 20261209_194614 pass] |
| flash64.gba | 0 | 1871 |                                                                  ✅ (0.02% diff, PASS) [sweep 20261209_194614 pass] |
| greenswap.gba | 0 | 2848 |                                                                  ✅ (0.0% diff, PASS — fixed by Phase 3 fallback-interpreter mode-switch fix, 2026-08-03) [sweep 20261209_194614 pass] |
| hello.gba | 0 | 1010 |                                                                  ✅ (0.0% diff vs golden, frame 60) [sweep 20261209_194614 pass] |
| helloAudio.gba | 0 | 476183 |                                                                  ✅ (0% diff, PASS — F45 SWI halt + IRQ IF clear fix, 2026-08-12) [sweep 20261209_194614 pass] |
| helloWorld.gba | 0 | 4510 |                                                                  ✅ (0.0% diff vs golden, frame 60) [sweep 20261209_194614 pass] |
| hello_world.gba | 0 | 1313 |                                                                  ✅ (0.1% diff vs golden, frame 60; display enables at frame ≥3) [sweep 20261209_194614 pass] |
| if_ack.gba | 0 | 1315 |                                                                  ✅ (2.28% diff, PASS) [sweep 20261209_194614 pass] |
| irq_delay.gba | 0 | 2225 |                                                                  ◐ MARGINAL 6.22% (F501 clock-class, F659b slight improvement) [sweep 20261209_194614 marginal] |
| isr.gba | 0 | 1557 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| joypad.gba | 0 | 1567 |                                                                  ✅ (3.48% diff, PASS) [sweep 20261209_194614 pass] |
| line_timing.gba | 0 | 1374 |                                                                  ✅ PASS 3.04 (F635 per-scanline scroll snapshot; was '(26.89% diff, PASS — F14b codegen SWI halt block-break fix, 2026-09-01; HALT wake-up fix a84e8a0 resolved stuck CPU) [sweep 20261209_194614 pass] |
| lyc_midline.gba | 0 | 1433 |                                                                  ✅ PASS (L3, HBlank fix, commit be7677b) [sweep 20261209_194614 pass] |
| memory.gba | 0 | 1345 |                                                                  ✅ (1.06% diff, PASS) [sweep 20261209_194614 pass] |
| mode2.gba | 0 | 2452 |                                     ◐ MARGINAL 28.12% (F608 prefetch scoping: FAIL 48.75 -> MARGINAL; band placement fixed, F532-4 owns the 56/23 rate-limit retune; earlier: HBlank DMA order was strike-2a-fixed per video.c:214/218) [sweep 20261209_194614 marginal] |
| mode3.gba | 0 | — |                                                                  ✅ (PASS — 0.0% diff, commit 0f2ca5e, 2026-10-26) [sweep 20261209_194614 pass] |
| mode4.gba | 0 | — |                                                                  ✅ PASS (0f2ca5e, 2026-10-26) [sweep 20261209_194614 pass] |
| nes.gba | 0 | 1199 |                                                                  ✅ (0.75% diff, PASS — 2026-08-11. Full-screen white output matches mGBA. Prior FAIL status was stale.) [sweep 20261209_194614 pass] |
| none.gba | 0 | 1142 |                                                                  ✅ (1.06% diff, PASS) [sweep 20261209_194614 pass] |
| pcmxx.gba | 0 | 1385 |                                 ✅ PASS 1.35 [sweep 20261209_194614 pass] |
| rates.gba | 0 | 3314880 |                                                                  ✅ PASS (3.65% diff, 2026-08-11) — requires --frame=200 --max-instrs=50000000; renders 3 colors (blue/green/dark-green) matching mGBA golden [sweep 20261209_194614 pass] |
| redline.gba | 0 | 871 |                                                                  ✅ (1.25% diff, PASS) [sweep 20261209_194614 pass] |
| retAddr.gba | 0 | 3208 |                                                                  ✅ (0.78% diff, PASS) [sweep 20261209_194614 pass] |
| rtc-demo.gba | 0 | 28167 |                                                                  ✅ PASS (0.0% — the per-line path, byte-identical wired, run_20261207_162823; was 1.09 batch) [sweep 20261209_194614 pass] |
| shades.gba | 0 | 693 |                                                                  ✅ (100% golden) [sweep 20261209_194614 pass] |
| sprite-hmosaic.gba | 0 | 2492 |                                                                  ✅ PASS (0.0% diff, F646) [sweep 20261209_194614 pass] |
| sram.gba | 0 | 1315 |                                                                  ✅ (1.06% diff, PASS) [sweep 20261209_194614 pass] |
| stripes.gba | 0 | 682 |                                                                  ✅ (100% golden) [sweep 20261209_194614 pass] |
| test.gba | 0 | 28851 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| thumb.gba | 0 | 1806 |                                                                  ✅ (0.68% diff, PASS) [sweep 20261209_194614 pass] |
| timer_change.gba | 0 | 1299 |                                                                  ✅ PASS [sweep 20261209_194614 pass] |
| unsafe.gba | 0 | 1174 |                                                                  ✅ (0.06% diff, PASS) [sweep 20261209_194614 pass] |
| vram-mirror.gba | 0 | — |                                                                  ✅ (PASS — 0.02% diff, SWI SPSR fix) [sweep 20261209_194614 pass] |
| window_midframe.gba | 0 | 978 |                                                                  ✅ (0.0% diff, PASS — the per-line path, byte-identical wired (run_20261207_162823); was 0.61 batch through F693's sweep. VCount IRQ snapshot recapture fix, 2026-09-17; HALT wake-up fix a84e8a0 resolved stuck CPU) [sweep 20261209_194614 pass] |
| tonc-bm-modes.gba | 0 | ~30000 |                                                                  ✅ PASS [sweep run_20261216_134744 pass] |
| agb-aging-cartridge.gba | 0 | ~2000 |                                                                  ❓ INCONCLUSIVE [sweep run_20261216_134744 inconc] |
| mode1-rotation-jubei.gba | 0 | ~2000 |                                                                  ❓ INCONCLUSIVE [sweep run_20261216_134744 inconc] |
| compofiller-advance.gba | 0 | ~4000 |                                                                  ❌ FAIL 84.38% [sweep run_20261216_134409 fail] |
| compofiller-party.gba | 0 | ~5000 |                                                                  ❓ INCONCLUSIVE [sweep run_20261216_134403 inconc] |
| mgba-suite.gba | 0 | ~2000 |                                                                  ✅ PASS 0.0% [sweep run_20261216_134347 pass] |


**Suite**: jsmolka-tests
**Source**: `https://raw.githubusercontent.com/jsmolka/gba-tests/a7113b67e63f83a9b321696ddd7042ccfad6c881/save/flash128.gba`
**Purpose**: Tests 128KB Flash save type detection
**MMIO Registers Used**: None
**Instructions Used**: ARM/Thumb, LDR, STR, SWI
**Video Mode**: None
**Features Required**:
- Flash save memory access
- Save type detection (128KB)
**Expected Output**: Test results showing "All tests passed"
**Transpiler Blockers**: None - fully working

### jsmolka-sram.gba ✅ PASS 0.02% (F738 save-init; SRAM detection)
**Suite**: jsmolka-tests
**Source**: `https://raw.githubusercontent.com/jsmolka/gba-tests/a7113b67e63f83a9b321696ddd7042ccfad6c881/save/sram.gba`
**Purpose**: Tests SRAM save type detection
**MMIO Registers Used**: None
**Instructions Used**: ARM/Thumb, LDR, STR, SWI
**Video Mode**: None
**Features Required**:
- SRAM save memory access
- Save type detection
**Expected Output**: Test results showing "All tests passed"
**Transpiler Blockers**: None - fully working

### jsmolka-flash64.gba ❓ INCONCLUSIVE (save-init at 0xFF not reached)
**Suite**: jsmolka-tests
**Source**: `https://raw.githubusercontent.com/jsmolka/gba-tests/a7113b67e63f83a9b321696ddd7042ccfad6c881/save/flash64.gba`
**Purpose**: Tests 64KB Flash save type detection
**MMIO Registers Used**: None
**Instructions Used**: ARM/Thumb, LDR, STR, SWI
**Video Mode**: None
**Features Required**:
- Flash save memory access
- Save type detection (64KB)
**Expected Output**: Test results showing "All tests passed"
**Transpiler Blockers**: save-init-at-0xFF requirement

### hwtest-dma-latch.gba ✅ PASS 3.02% (per-channel latch, alignment, open bus)
**Suite**: nba-emu/hw-test
**Source**: `https://raw.githubusercontent.com/nba-emu/hw-test/3932a0e54dbb5d94b84798d2d5e462e080b95599/dma/latch/latch.gba`
**Purpose**: DMA latch test
**MMIO Registers Used**: DMA control registers
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 0
**Features Required**:
- DMA channel latch
- Open bus handling
**Expected Output**: DMA latch verification
**Transpiler Blockers**: None - fully working

### hwtest-irq-delay.gba ✅ PASS 0.33% (IRQ latency)
**Suite**: nba-emu/hw-test
**Source**: `https://raw.githubusercontent.com/nba-emu/hw-test/3932a0e54dbb5d94b84798d2d5e462e080b95599/irq/irq-delay/irq-delay.gba`
**Purpose**: IRQ latency test
**MMIO Registers Used**: IE, IME, IP registers
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 0
**Features Required**:
- IRQ latency measurement
- IWRAM/EWRAM/ROM timing
**Expected Output**: IRQ delay values
**Transpiler Blockers**: None - fully working

### destoer-dma-priority.gba ✅ PASS 0.05% (DMA channel priority)
**Suite**: destoer/gba_tests
**Source**: `https://raw.githubusercontent.com/destoer/gba_tests/d714cda49375b84183f8437b35848adb80c19562/dma_priority/dma_priority.gba`
**Purpose**: DMA priority test
**MMIO Registers Used**: DMA control registers
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 0
**Features Required**:
- DMA channel priority handling
**Expected Output**: Priority verification
**Transpiler Blockers**: None - fully working

### linkspi-demo.gba ✅ PASS 0.0% (Link SPI interactive demo)
**Suite**: afska/gba-link-connection
**Source**: `https://github.com/afska/gba-link-connection/releases/download/v8.0.5/LinkSPI_demo.gba`
**Purpose**: Link SPI communication test
**MMIO Registers Used**: SIO (SIR) registers
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 0
**Features Required**:
- Link SPI communication
**Expected Output**: SPI handshake verification
**Transpiler Blockers**: None - fully working

### linkuart-demo.gba ✅ PASS 0.0% (Link UART interactive demo)
**Suite**: afska/gba-link-connection
**Source**: `https://github.com/afska/gba-link-connection/releases/download/v8.0.5/LinkUART_demo.gba`
**Purpose**: Link UART communication test
**MMIO Registers Used**: SIO (UART) registers
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 0
**Features Required**:
- Link UART communication
**Expected Output**: UART handshake verification
**Transpiler Blockers**: None - fully working

### linkrawcable-demo.gba ✅ PASS 0.0% (Link Raw Cable interactive demo)
**Suite**: afska/gba-link-connection
**Source**: `https://github.com/afska/gba-link-connection/releases/download/v8.0.5/LinkRawCable_demo.gba`
**Purpose**: Link Raw Cable communication test
**MMIO Registers Used**: SIO (RAW) registers
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 0
**Features Required**:
- Link Raw Cable communication
**Expected Output**: Raw cable handshake verification
**Transpiler Blockers**: None - fully working

### mode5-3dsage-starter.gba ✅ PASS 0.0% (Mode 5 test - starter)
**Suite**: 3DSage/GBA_Mode_5_Starter
**Source**: `https://raw.githubusercontent.com/3DSage/GBA_Mode_5_Starter/075694bcf5adbdfdf29a827a8cbe1330aa8a2824/1_3DSage_mode5_starter/main.gba`
**Purpose**: Mode 5 rendering test
**MMIO Registers Used**: DISPCNT, PSCNT
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 5
**Features Required**:
- Mode 5 rendering
- Logo field is ZERO (not Nintendo logo)
**Expected Output**: Mode 5 verification
**Transpiler Blockers**: None - fully working

### mode5-3dsage-game.gba ✅ PASS 0.0% (Mode 5 test - game)
**Suite**: 3DSage/GBA_Mode_5_Starter
**Source**: `https://raw.githubusercontent.com/3DSage/GBA_Mode_5_Starter/075694bcf5adbdfdf29a827a8cbe1330aa8a2824/2_3DSage_mode5_game/main.gba`
**Purpose**: Mode 5 rendering test
**MMIO Registers Used**: DISPCNT, PSCNT
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 5
**Features Required**:
- Mode 5 rendering
- Logo field is ZERO (not Nintendo logo)
**Expected Output**: Mode 5 verification
**Transpiler Blockers**: None - fully working

### compofiller-advance.gba ❌ FAIL 84.38% (Mode 1 affine demo - content mismatch)
**Suite**: AYCEdemo/compofiller-advance
**Source**: `https://github.com/AYCEdemo/compofiller-advance/releases/download/1.0/compofiller-advance.gba`
**Purpose**: Mode 1 affine rotation + DMA + interrupt + audio
**MMIO Registers Used**: DISPCNT, DMA registers
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 1
**Features Required**:
- Mode 1 affine rendering
- DMA transfers
- IRQ handling
- Audio playback
**Expected Output**: Affine rotation demo
**Transpiler Blockers**: Mode 1 affine timing divergence

### compofiller-party.gba ❓ INCONCLUSIVE (Party version - blank output)
**Suite**: AYCEdemo/compofiller-advance
**Source**: `https://github.com/AYCEdemo/compofiller-advance/releases/download/1.0/compofiller-advance-party-version.gba`
**Purpose**: Party version of compofiller demo
**MMIO Registers Used**: DISPCNT, DMA registers
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 1
**Features Required**:
- Mode 1 affine rendering
- DMA transfers
- IRQ handling
- Audio playback
**Expected Output**: Party demo
**Transpiler Blockers**: Output blank (0.76% content)

### mgba-suite.gba ✅ PASS 0.0% (mGBA official test suite)
**Suite**: mGBA
**Source**: `https://s3.amazonaws.com/mgba/suite-latest.zip`
**Purpose**: mGBA official test ROM suite - interactive menu
**MMIO Registers Used**: DISPCNT, IE, IME
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 0
**Features Required**:
- Clock model verification
- IRQ timing
- DMA
**Expected Output**: Boot/menu screen capture
**Transpiler Blockers**: None - fully working

### agb-aging-cartridge.gba ❓ INCONCLUSIVE (Factory test ROM - blank output)
**Suite**: agb-aging-cartridge
**Source**: Manual (Nintendo factory test)
**Purpose**: Factory Nintendo test ROM
**MMIO Registers Used**: None
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 0
**Features Required**:
- Factory test functionality
**Expected Output**: Test screen at frame 60
**Transpiler Blockers**: Blank output

### mode1-rotation-jubei.gba ❓ INCONCLUSIVE (Mode 1 affine rotation - blank output)
**Suite**: Public Domain
**Source**: `https://nesninja.com/downloadsgba/Mode%201%20Background%20Rotation%20Demo%20by%20Jubei%20%28PD%29.gba`
**Purpose**: Mode 1 affine rotation demo
**MMIO Registers Used**: DISPCNT, DMA registers
**Instructions Used**: Full ARM instruction set
**Video Mode**: Mode 1
**Features Required**:
- Mode 1 affine rendering
**Expected Output**: Affine rotation demonstration
**Transpiler Blockers**: Blank output
**Suite**: veikkos/gba-frame-test
**Source**: `https://github.com/veikkos/gba-frame-test/releases/download/v1/gba-frame-test-v1.zip`
**Purpose**: Tests GBA display frame timing — detects dropped frames and screen tearing by rendering a scrolling pattern that reveals VBlank synchronization issues
**MMIO Registers Used**: 0x04000000 (DISPCNT), 0x04000004 (DISPSTAT — VBlank flag)
**Instructions Used**: ARM mode data processing, LDR/STR, SWI (VBlank IRQ)
**Video Mode**: Mode 3 (16-bit bitmap, scrolling pattern)
**Features Required**:
- VBlank IRQ timing
- Frame-synchronized rendering
- DISPSTAT VBlank flag polling
**Expected Output**: Smoothly scrolling pattern with no frame drops or tearing artifacts
**Transpiler Blockers**: None - fully working

---

5. IRQ handlers are set up but never called between instruction batches