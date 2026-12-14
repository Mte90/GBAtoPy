# F501 CLOCK EPIC — DESIGN PASS (Scope Document)

Tree: e5bc5ad · Date: 2026-12-09 · Read-only (git status verified clean at start and end).
This is a DESIGN, not an implementation. No tree changes.

## The Answer (5 bullets)

1. **The intra-line clock model has SIX concrete divergences from mGBA**, each verified at file:line below: the scanline budget (ours 1227 vs mGBA 1232), the HBL window start in the read path (ours 1006 vs mGBA 1008), the HBL window end in the read path (ours UNBOUNDED vs mGBA clear-at-1232), the instruction-landing granularity (ours per-BLOCK vs mGBA per-INSTRUCTION), the DMA fire position (ours line-end vs mGBA Hblank-start@1008), and the vcount increment point (ours line-end vs mGBA next-Hdraw-start).
2. **The F684 bug (the unbounded HBL window, ppu.py:1164) is the smallest, most scoped divergence** — it only touches the DISPSTAT read path, and it is the one the four angles (F684/F698/F699/F701) named as the convergence point.
3. **The entry unit is the HBL window's upper bound, PROBE-GATED** by a targeted mGBA overshoot measurement. It has the best (prize × probe-cost) / blast-radius ratio: HIGH prize (basic-timing off 12.93, a real PASS shot), LOW probe-cost (a single mGBA DISPSTAT capture), LOW-MED blast-radius (only the timing class, not the render class).
4. **The epic's sequence**: (a) HBL window upper bound [entry] → (b) HBL window start 1006→1008 → (c) scanline budget 1227→1232 → (d) DMA fire position line-end→Hblank-start → (e) vcount increment point → (f) instruction-landing granularity [the F628-class endgame].
5. **The honest risk**: the fleet's 83/8 record and mode2's render equilibrium are calibrated on the CURRENT clock model (F701's load-bearing proof). Any change to the instruction-landing granularity or the scanline budget could regress the render class. The entry unit must be SCOPED to the DISPSTAT read path, PROBE-GATED, and CANARY-GATED. The endgame (instruction-landing) is the F628-class clean-slate reweight the fleet vetoed twice — it is the epic's end, not its entry.

---

## 1. The Current Model (mapped, file:line)

**The scanline's cycle budget.**
- `gba_hz = 16789800` — `crates/gbatopy-cli/assets/templates/game_loop.py:17`.
- `_cycles_per_scanline = int(gba_hz / 60.0) // 228` — `game_loop.py:501`. Computed: `int(16789800/60.0)//228 = 279830//228 = 1227`. **Our scanline budget is 1227 cycles**, not 1232.
- The inner consumption loop: `while _cycles_this_scanline < _cycles_per_scanline` — `game_loop.py:511`. The loop exits when the accumulated charge reaches 1227.

**The event model.**
- The per-scanline event queue: `[(0,'vcount-tick'), (1008,'hblank'), (1011,'dma-stall'), (1232,'line-end')]` — `game_loop.py:504`.
- Only the `'hblank'@1008` event fires MID-LINE (inside the inner while loop, `game_loop.py:782-792`, calling `ppu_instance.fire_hblank_irq()`).
- All other events (`vcount-tick@0`, `dma-stall@1011`, `line-end@1232`) fire at the LINE-END, in the post-loop drain (`game_loop.py:763-824`). The `line-end` body runs the mediated sequence: `_deliver_irq()` → `step_scanline_pre()` → `step_scanline_post()` → `render_scanline_separated()` → `recapture_window_snapshot()` → `timers_instance.step(max(0, _cycles_per_scanline - _cycles_this_scanline))` (`game_loop.py:804-816`).

**Where instructions land (the cycle accounting).**
- `_cycles_this_scanline` is a per-scanline accumulator, reset at line-start (`game_loop.py:511` region).
- It is charged PER DISPATCHED BLOCK: after each dispatched ROM block, `_cycles_this_scanline += _c` then `ppu_instance._cycle_offset_this_scanline = _cycles_this_scanline` — `game_loop.py:729-731`. The `_c` includes the F501-v3 ROM-fetch waitstate terms (ARM 12 / Thumb 6, or +2 on a prefetch hit) — `game_loop.py:709-728`.
- The interpreter path charges per interpreter step (`_interp_fallback`), also updating the offset after each step — `game_loop.py:645, 669, 693`.
- **The offset is updated ONCE PER BLOCK, not per instruction.** A single block can push the offset past the budget (1227) and into the overshoot (1233-1239). This is the overshoot source.

**The PPU's per-scanline state (the vcount/offset/HBL/VBL windows).**
- The HBL bit in the **DISPSTAT READ path**: `if 1006 <= cycle_offset:` → `dispstat |= 0x0002` — `crates/gbatopy-cli/assets/gba_runtime/ppu.py:1164`. **THIS IS UNBOUNDED** — no upper bound. The bit is 1 for `cycle_offset >= 1006`, including the overshoot (1233-1239). This is the F684-named window.
- The HBL bit in the **snapshot latching paths** (step_scanline_pre / step_scanline_post / next-line pre-populate): `if 1008 <= cycle_offset < 1232:` — `ppu.py:2068, 2170, 2210`. **These ARE bounded** at 1232.
- **The read path and the snapshot paths DISAGREE**: the read path is unbounded (1006→∞), the snapshot paths are bounded (1008→1232). A ROM that reads DISPSTAT live (the timing class) sees the unbounded window; the rendered snapshot sees the bounded window.
- The vcount increment: `self.vcount = (self.vcount + 1) % 228` — `ppu.py:2155`, inside `step_scanline_post` (line-end).
- The DMA fire: `dma.hblank_fire(self.vcount)` — `ppu.py:2143`, inside `step_scanline_post` (line-end).

## 2. The mGBA Model (the reference, file:line)

**The phase lengths.**
- `VIDEO_HDRAW_LENGTH = 1008` — `mgba/include/mgba/internal/gba/video.h:27`.
- `VIDEO_HBLANK_LENGTH = 224` — `video.h:28`.
- `VIDEO_VERTICAL_TOTAL_PIXELS = 228` — `video.h:32`.
- **mGBA's scanline is exactly 1008 + 224 = 1232 cycles.**

**The phase placement (the two callback states).**
- `_startHdraw` (`mgba/src/gba/video.c:~150-203`): schedules `_startHblank` at `VIDEO_HDRAW_LENGTH - cyclesLate` (`video.c:151`); increments vcount (`video.c:153`); **clears the HBlank bit** (`dispstat = GBARegisterDISPSTATClearInHblank(dispstat)`, `video.c:165`).
- `_startHblank` (`video.c:205-228`): schedules `_startHdraw` at `VIDEO_HBLANK_LENGTH - cyclesLate` (`video.c:208`); **fills the HBlank bit** (`dispstat = GBARegisterDISPSTATFillInHblank(dispstat)`, `video.c:212`); **draws the scanline** (`video->renderer->drawScanline`, `video.c:214`); **fires the HBlank DMA** (`GBADMARunHblank`, `video.c:218`); fires the HBlank IRQ (`video.c:224`).

**The HBL bit is a PHASE, not a one-way latch:**
- 0 during [0, 1008) — the Hdraw (visible) phase.
- 1 during [1008, 1232) — the Hblank phase.
- Cleared at 1232 — the next line's Hdraw start (video.c:165). **mGBA's HBL bit CLEARS at the next line start (cycle 1232). There is no overshoot in mGBA — the scanline ends at 1232 and the next begins at 1232.**

**How the instruction stream interleaves (the scheduler).**
- `GBAProcessEvents` (`mgba/src/gba/gba.c:327-360`): `while (cpu->cycles >= nextEvent)` (`gba.c:336`). The CPU accumulates cycles PER INSTRUCTION; when the accumulated cycles cross the next scheduled event boundary, the event fires and the CPU resumes. **mGBA charges per instruction and lands at exact event boundaries — there is no per-block overshoot.**

**The vcount and DMA points.**
- vcount increments at the NEXT-HDRAW-START (`video.c:153`, inside `_startHdraw`), not at the line-end.
- The HBlank DMA fires at the HBLANK-START (cycle 1008, `video.c:218`), not at the line-end.
- The scanline is drawn at the HBLANK-START (cycle 1008, `video.c:214`).

## 3. The Gap Table (the concrete divergences)

Each row: current behavior (file:line) · mGBA's (file:line) · ROMs affected · blast radius of changing it.

| # | Divergence | Current (file:line) | mGBA (file:line) | Gap | ROMs affected | Blast radius |
|---|-----------|--------------------|--------------------|-----|---------------|--------------|
| G1 | **Scanline budget** | 1227 (`game_loop.py:501`, `int(16789800/60)//228`) | 1232 (`video.h:27-28`, 1008+224) | 5 cycles/scanline; our instruction landing is compressed | All (every scanline's landing shifts) | HIGH — changes the instruction landing for all ROMs; the render equilibrium is calibrated on 1227 |
| G2 | **HBL window start (read path)** | 1006 (`ppu.py:1164`) | 1008 (`video.h:27`) | 2 cycles; the read path's HBL onset is 2 cycles early | Timing class (basic-timing, exact-timing) | LOW — only the DISPSTAT read path |
| G3 | **HBL window end (read path) — THE F684 BUG** | UNBOUNDED: `1006 <= cycle_offset`, no upper bound (`ppu.py:1164`) | clear-at-1232: the bit is a phase, 1 during [1008,1232), 0 at 1232 (`video.c:165,212`) | The unbounded window keeps bit1=1 in the overshoot (1233-1239); mGBA's bit1=0 there (next line started) | Timing class — the 0xCCCC poison rows (basic-timing 88% pixel share, exact-timing) | LOW-MED — only the DISPSTAT read path, only the timing class; does NOT touch the render class |
| G4 | **Instruction-landing granularity** | per-BLOCK: offset updated once per dispatched block (`game_loop.py:731`) | per-INSTRUCTION: CPU runs until event boundary (`gba.c:336`) | Our blocks overshoot the event boundaries (the overshoot 1233-1239); mGBA lands at exact cycle boundaries | All — the boot offset (F699: 43 vs 35 frames), the DMA fire-position (F698), the timing class | HIGH — the F628-class clean-slate reweight; the fleet's 83/8 record is calibrated on the current charges |
| G5 | **DMA fire position** | line-end: `dma.hblank_fire` in `step_scanline_post` (`ppu.py:2143`) | Hblank-start (cycle 1008, `video.c:218`) | Our DMA fires at the line-end (after step_scanline); mGBA's fires at the Hblank-start | mode2 (the render equilibrium — the 614/10 fitted split, F698) | MED — the DMA fire-position; the mode2 render is calibrated on the current fire point |
| G6 | **vcount increment point** | line-end: `self.vcount = (self.vcount+1)%228` in `step_scanline_post` (`ppu.py:2155`) | next-Hdraw-start (`video.c:153`) | Our vcount increments at the line-end; mGBA's at the next-Hdraw-start | All — the vcount sampling, the timing class | MED — the vcount sampling; the timing class |

**The four angles map onto the gaps:**
- **F684** (the 0xCCCC poison rows) → **G3** (the unbounded HBL window) + **G4** (the instruction landing puts the ROM's sampling in the overshoot).
- **F698** (the DMA fire-position/delivery matrix) → **G5** (the DMA fire position) + **G4** (the landing granularity).
- **F699** (the boot offset 43 vs 35) → **G4** (the instruction-landing granularity — the dispatched path charges ~3.2x more cycles per unit of work than the interpreted path; the deep root is the ROM-fetch waitstate terms baked into the generated functions' charges, which do not apply to IWRAM-resident code).
- **F701** (the branch charges are load-bearing for the render class, inert for the timing class) → **G1/G4** (the two classes' equilibria are calibrated on the current clock model — the render class on the current charges, the timing class on the current landing).

## 4. The Entry Unit (the smallest piece with a measurable yield)

**Design constraint (F701's load-bearing proof):** the mode2 render equilibrium and the fleet's 83/8 record are calibrated on the CURRENT clock model. The epic CANNOT be a clean-slate reweight. The entry unit must be a SCOPED, PROBE-GATED change (the F628-veto discipline).

**The three candidates, ranked by (prize × probe-cost) / blast-radius:**

| Candidate | Prize | Probe cost | Blast radius | Rank |
|-----------|-------|-----------|--------------|------|
| **(a) HBL window upper bound (G3)** | HIGH — basic-timing off 12.93 (a real PASS shot; the 0xCCCC 88% pixel share closes with the clock epic) | LOW — a single mGBA DISPSTAT capture at the overshoot | LOW-MED — only the DISPSTAT read path, only the timing class; does NOT touch the render class | **1 (the entry)** |
| **(b) Line-end overshoot semantics (G3+G4)** | MED — defines the 1233-1239 window | MED — requires understanding mGBA's exact scanline boundary | MED — the line-end boundary is where step_scanline fires; could shift the render equilibrium | 2 |
| **(c) Instruction-landing granularity (G4)** | HIGHEST — the root cause of the boot offset (F699) and the DMA fire-position (F698) | HIGH — a full differential trace + a cycle-charge model | HIGH — the F628-class clean-slate reweight; touches the render class and the fleet record | 3 (the endgame) |

**The entry unit: candidate (a) — the HBL window's upper bound.**

**The exact change.**
- File: `crates/gbatopy-cli/assets/gba_runtime/ppu.py:1164`.
- Current: `if 1006 <= cycle_offset:` (unbounded).
- Change to: `if 1008 <= cycle_offset < 1232:` (bounded, matching the snapshot paths at `ppu.py:2068, 2170, 2210` and mGBA's clear-at-1232 at `video.c:165,212`).
- This makes the DISPSTAT read path AGREE with the snapshot paths (they currently disagree) and with mGBA's phase semantics. It is a ONE-LINE change to the read path.

**The probe that gates it (the F628-veto discipline: no implementation without a ≤2-session-old live-capture measurement).**
- **The question the probe answers**: does mGBA clear the HBL bit within the overshoot (1233-1239)? I.e., is mGBA's HBL bit 0 at the overshoot (the next line has started), or 1 (mGBA's scanline extends past 1232)?
- **The measurement**: run mGBA headless (the documented setup: `SDL_VIDEODRIVER=offscreen` + `SDL_AUDIODRIVER=dummy` + `LD_LIBRARY_PATH=$PROJECT_ROOT/mgba/build:$PROJECT_ROOT/mgba/build/sdl`) with basic-timing (or a minimal probe ROM that polls DISPSTAT in a tight loop). Instrument mGBA (or use its existing debug hooks) to log the DISPSTAT bit1 (bit 0x0002) at each cycle across the line-end boundary. Find the cycle where bit1 transitions 1→0.
- **The license**: if the transition is at cycle 1232 (the next line start), the cap is licensed — mGBA's HBL bit is 0 at the overshoot, so capping our read path at 1232 matches mGBA. If the transition is at a different cycle (e.g., mGBA's scanline is 1235), the cap is NOT licensed — the overshoot semantics need a different fix (candidate b).
- **Why the probe is required** (the F684 row's warning): "a window-cap 'fix' would DIVERGE from mGBA's own clear-at-next-line-start semantics (video.c:164) — do NOT cap without a probe proving mGBA clears within the overshoot." The cap is a SYMPTOM fix (it makes the HBL bit correct at the overshoot), not a ROOT fix (the root is G4, the instruction-landing granularity). The probe confirms the symptom fix matches mGBA before it is applied.
- **Probe cost**: LOW. A single mGBA DISPSTAT capture. The mGBA binary is built (`mgba/build/sdl/mgba`); the headless setup is documented. No rebuild of the transpiler needed for the probe (it measures mGBA, not our output).

**The canary battery (the F684 row's "before any change to shared dispatch, peephole, or codegen headers, run the last known-passing set").**
- **basic-timing** (the target): the HBL-unset edges become observable. Expect basic-timing to move off 12.93 toward PASS (the 0xCCCC 88% pixel share closes). Command: `python3 scripts/run_tests.py --level 3 --rom basic-timing`.
- **exact-timing** (the other timing ROM): should also benefit (same unbounded-window symptom).
- **mode2** (the render sentinel): must NOT regress. mode2 does not read DISPSTAT in the overshoot, so the cap should be inert for mode2. Expect mode2 to hold at 28.12.
- **stripes** (the control): must stay PASS.
- **The fleet's 83/8 record**: must NOT regress. Run the full L3 sweep (`python3 scripts/run_tests.py --level 3 --parallel 4`) after the canary passes (AGENTS.md rule 8b).

**The blast-radius assessment.**
- The cap touches ONLY the DISPSTAT read path (`ppu.py:1164`). It changes what a ROM sees when it reads DISPSTAT live in the overshoot.
- It does NOT change: the instruction landing (G4), the DMA fire position (G5), the scanline budget (G1), the vcount increment (G6), or the snapshot paths (already bounded at 1232).
- Therefore the render equilibrium (mode2) is NOT affected (mode2 renders from the bounded snapshot paths, not the unbounded read path). The timing class (basic-timing, exact-timing) IS affected (they read DISPSTAT live in the overshoot).
- **Blast radius: LOW-MED.** Scoped to the timing class. The render class and the fleet record are the canary guards.

## 5. The Epic's Full Sequence (entry → next units)

Each unit is SCOPED and PROBE-GATED. No unit is a clean-slate reweight. The sequence is ordered by (prize × probe-cost) / blast-radius, with each unit's probe gating the next.

1. **Unit 1 (the entry) — HBL window upper bound (G3).** Cap the read path at 1232 (`ppu.py:1164`). Probe: the mGBA overshoot DISPSTAT capture. Canary: basic-timing, exact-timing, mode2, stripes, the fleet record. **Yield: basic-timing off 12.93 (a real PASS shot).**
2. **Unit 2 — HBL window start 1006→1008 (G2).** Align the read path's HBL onset with mGBA's 1008. A 2-cycle change, low blast-radius. Probe: the same mGBA DISPSTAT capture (confirm the onset is at 1008, not 1006). Canary: the timing class. **Yield: the 2-cycle onset alignment; may sharpen the timing-class edges.**
3. **Unit 3 — scanline budget 1227→1232 (G1).** Align our scanline length with mGBA's 1232. This changes the instruction landing for all ROMs. Probe: a differential trace of the instruction landing at the line-end boundary (ours vs mGBA). Canary: the FULL fleet record (this is the first unit that touches the render class). **Yield: the 5-cycle/scanline landing alignment; the timing class sharpens further.** HIGH RISK — the render equilibrium is calibrated on 1227.
4. **Unit 4 — DMA fire position line-end→Hblank-start@1008 (G5).** Move the DMA fire from the line-end to the Hblank-start (cycle 1008), matching mGBA (`video.c:218`). Probe: a DMA delivery-position measurement (where the units land intra-line, ours vs mGBA). Canary: mode2 (the render sentinel — the 614/10 fitted split). **Yield: the DMA fire-position alignment; may close the F698 delivery-shape gap.** MED RISK — the mode2 render is calibrated on the current fire point.
5. **Unit 5 — vcount increment point line-end→next-Hdraw-start (G6).** Move the vcount increment from the line-end to the next-Hdraw-start, matching mGBA (`video.c:153`). Probe: a vcount-sampling measurement (the vcount value at the line boundary, ours vs mGBA). Canary: the timing class. **Yield: the vcount-sampling alignment.** MED RISK.
6. **Unit 6 (the endgame) — instruction-landing granularity per-block→per-instruction (G4).** The root cause of the boot offset (F699) and the DMA fire-position (F698). This is the F628-class clean-slate reweight: the generated functions' cycle charges must use the IWRAM timing model (no ROM fetch terms) for IWRAM-resident code, and the dispatch must land per-instruction at event boundaries. Probe: a full differential trace (the F699 fourth unit) + a cycle-charge model. Canary: the FULL fleet record + the boot offset (proposal 43→35 frames). **Yield: the boot offset closes (proposal MARG→PASS, the record 83→84) AND the 4.78M interpreter steps become dispatch-fast.** HIGHEST RISK — the fleet's 83/8 record is calibrated on the current charges; the fleet vetoed this class twice (F628).

**The sequence's dependency structure:** Units 1-2 are independent (both touch only the read path). Unit 3 (the budget) must come before Units 4-5 (the DMA and vcount points depend on the scanline boundary being correct). Unit 6 (the endgame) is last — it requires Units 1-5 to have aligned the phase windows, so the per-instruction landing has a correct target.

## 6. The Honest Risk Statement

1. **The entry unit is PROBE-GATED, and the probe can fail.** If the mGBA overshoot capture shows the HBL bit does NOT clear at cycle 1232 (e.g., mGBA's scanline is 1235 cycles, or the HBL bit persists past 1232), the cap is NOT licensed, and the entry unit fails. The fallback is candidate (b) — the line-end overshoot semantics — which requires a different probe.
2. **The cap is a SYMPTOM fix, not a ROOT fix.** It makes the HBL bit correct at the overshoot, but the ROM's sampling still lands in the overshoot (not mid-line, as in mGBA). The root is G4 (the instruction-landing granularity), which is the endgame (Unit 6). The cap may improve basic-timing but may not fully close it — the F684 row says the 0xCCCC poison is "tests that never ran" (the STAT-edge measurements), and the goldens are NOT all-pass tables (basic golden = 5/6 pass, exact golden = 0/7). So the cap's yield is a real PASS SHOT, not a guaranteed PASS.
3. **The render equilibrium is calibrated on the current model (F701's load-bearing proof).** Any unit that touches the instruction landing (Unit 3, Unit 6) or the scanline budget (Unit 3) could regress mode2 and the fleet's 83/8 record. The F701 A/B proved the branch charges are load-bearing for the render class. Units 1-2 (the read path only) are safe; Units 3-6 are progressively riskier. The canary battery (mode2 + the fleet record) is the guard.
4. **The endgame (Unit 6) is the F628-class clean-slate reweight the fleet vetoed twice.** It requires a full differential trace and a cycle-charge model. It is the epic's end, not its entry. It should not be attempted until Units 1-5 have aligned the phase windows and the canary battery has confirmed no regression.
5. **The probe-gate discipline is non-negotiable (AGENTS.md rule 8f).** No unit may change shared code (PPU, DMA, memory, codegen, templates, timers) without a live-capture measurement of the thing it changes that is ≤2 sessions old. Each unit's probe is the gate. A unit whose design references an "expected" number it has never measured gets its probe dispatched FIRST. When the probe and the design brief disagree, the probe wins.

## Open Questions (for the next session)

1. **The exact overshoot offset**: the F684 row says the ROM's capture driver samples at offset 1233-1239. The exact offset depends on the block size (ARM 12 / Thumb 6). The probe should confirm the exact offset range.
2. **mGBA's exact HBL bit transition cycle**: the probe should confirm the transition is at 1232, not 1231 or 1233. The 1-cycle precision matters for the cap's upper bound.
3. **The 0xCCCC poison's full extent**: the F684 row says the poison is 0xCCCC (ROM-written init data). The probe should confirm whether the poison is purely the unbounded window (G3) or also the instruction landing (G4). If it's G4, the cap (Unit 1) will not fully close it — the endgame (Unit 6) is required.
4. **The boot offset's true owner**: the F699 row says the boot offset (43 vs 35 frames) is the intra-line consumption model (G4). The endgame (Unit 6) is the fix. But the F699 row also says the dispatched path charges ~3.2x more cycles per unit of work than the interpreted path — the deep root is the ROM-fetch waitstate terms baked into the generated functions' charges, which do not apply to IWRAM-resident code. The endgame's probe should confirm this attribution.

## Verification (this design pass)

- git status: clean at start (HEAD e5bc5ad, no porcelain output) and clean at end (verified after writing the deliverable).
- All file:line claims verified by direct read (ppu.py, game_loop.py, video.c, video.h, gba.c).
- No tree changes. No builds. No sweeps. Scratch: /tmp/gbatopy/f501design/ (this file only).
