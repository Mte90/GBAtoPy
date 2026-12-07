# The Render/Precision Epic — the reopen specification

> Status: SPEC READY, not started. Successor to render-phase-epic.md (the F621 five-round archive).
> Every constraint below is MEASURED (source: the cited probe artifacts, all persisted).
> Every refutation below is PRE-PAID — do not retry them without new evidence.

## 1. The premise — the complete family map

Zero unprobed members remain. Every MARGINAL/INCONCLUSIVE residual in the suite
(82/9/0/0 at run_20261205_030124) is measured and owned by this epic or its named
co-owners:

| Member | Value | The measured answer | Owner |
|---|---|---|---|
| mode2 | 28.12% | the render-position contract; every mid-line variant measured worse (§3) | THIS EPIC |
| window_midframe | 0.61% | capture/render fusion — currently held safe; the hardest sentinel | THIS EPIC (guard) |
| basic-timing | 12.93% | the end-of-scanline HBL-DMA fire (the 1223 tell; 80–85% closable) | THIS EPIC |
| exact-timing | 12.75% | the 0x8CC data misplant (15=15 census-proven); the decode fix is F690-7's call | F690-7 |
| dispcnt-latch | 9.52% | the HBlank delivery-rate gap (N=1 vs 228, closure-proven) | THIS EPIC + clock-class |
| sprite-hmosaic | 6.28% | per-row size error (needs golden-side sequence) | parked |
| Skyland | 8.51% | the F420 boundary terminus | parked |
| basic/exact INC pair | — | the per-wake cost accounting | clock-class co-owner |

## 2. The three-way + constraint set (all inputs, with sources)

1. **mode2's matrix refutation** (`/tmp/gbatopy/f532d/` era, the render-matrix sessions):
   the fitted line-end divider (28.12) is a local optimum. Measured cells:
   mid-line arm + the batch divider → 20.0% blank; full progressive mid-line → 49.38%.
   Any mid-line DMA fire WITHOUT the render-contract recalibration breaks mode2's champion.
2. **window_midframe's capture/render fusion** (F621 rounds 1–3): moving step_scanline's
   capture+draw as a pair to @1008 fails at 45.53; draw-alone fails at 45.53; capture-alone
   is frame-stale. The fusion is load-bearing for the window family — it must be *separated*
   (R2's economics: ~8k lines/mode extraction, ~32k total), not moved.
3. **basic-timing's 1223 tell** (`/tmp/gbatopy/btrows/VERDICT.md`): the HBL DMA fires at
   cycle 1232 (end-of-scanline, inside advance_vcount) instead of HBlank start. The test's
   own printed value reads the fire position. Measured: 1223 ≈ 1232; golden ≈ 995;
   the sampling tests (HBL DMA, STAT HBL UNSET, STAT VCNT SET, HBL IRQ) flip FAIL on it —
   80–85% of the whole ROM's diff.
4. **dispcnt-latch's rate gap** (`/tmp/gbatopy/dlatch/DELIVERABLE.md`): the HBlank handler
   dispatches once per frame and is never *executed* (state frozen at DISPCNT 0x1140,
   zero writes; the never-executed class). The fix needs wake-any + per-wake cycle
   accounting (the parked F501 shape, now with the 8f probe mandate: the per-wake-cost live
   capture FIRST).
5. **The increment-C contradiction** (MUST reconcile before reuse): the IE census that
   closed increment-C claimed "the mid-line-during-halt consumer class does not exist in
   the fleet" — dispcnt-latch demonstrably IS one (holds, waits on HBlank, N=1 measured).
   Re-run the census including dispcnt-latch's IE bits and halt shape.

## 3. The refuted space (pre-paid — do not retry)

- R1 draw-alone at @1008 → window family fails (45.53).
- R3 pair-move (capture+draw together at @1008) → same breaker.
- R2 full capture/draw separation → economics (8k lines/mode) + the partial crashed mode3.
- Mid-line DMA arm without render recalibration → 20.0 blank.
- Full progressive mid-line delivery → 49.38.
- The blanket chain rework (M2d round-4) → the SWI-0x02/0x04 fleet (the discriminated
  chain landing is the surviving answer — extend it, never blanket).
- Flat-12 removal → destroys line_timing/fk/gba-frame-test (the v3 calibration is load-bearing).

## 4. The epic's shape — increments, each probe-gated

**Increment-E1 — the census reconciliation** (read-only, prerequisite): re-run the
increment-C IE census over the fleet INCLUDING dispcnt-latch; establish the true
consumer-class table (who holds mid-halt, who arms HBlank, who syncs VBlank). Every later
design cites this table.

**Increment-E2 — LANDED (2026-12-05)**: the TRUE mGBA HBlank-start = **1008**,
   structurally verified (video.h:27/video.c:151); the golden's ~996 = 1008 − 12 polling
   latency; our 1223 = the end-of-scanline fire. E4's fire position moves onto the EXISTING
   M2-A @1008 mid-line event (the landed substrate) — no new machinery needed.

**Increment-E3 — the capture/draw separation** (the R2 economics, done as infrastructure):
extract the per-mode render paths into renderable-per-line units with a fused-compat flag
preserving today's exact behavior; bit-identical sweep required (the M2a precedent makes
this safe when NOTHING changes behavior).

**Increment-E4 — REORDERED after attempt-1 (2026-12-05)**: the fire move alone measured BLANK on both canaries — the DMA transfer is SYNCHRONOUS in the fire call, so a mid-line fire is a mid-line transfer, breaking draw-before-DMA (the F532-9 matrix cells exactly). **E3 (the capture/draw separation) MUST PRECEDE E4**: E4's fire move lands only on the separated substrate, with the draw consuming per-visible-period. Revised order: E3 (bit-identical infra) → E4 (the 1008 fire + mode2 recalibration on the new substrate). E3's economics are the known R2 cost (~8k lines/mode, ~32k project-wide) — a big-work unit for a fresh session, not a tail lane.

**Increment-E5 — RE-RANKED (E1 + the reachability probe, 2026-12-05)**: three parts, in order:
   (E5a) THE BOOT-LOOP ROOT — the crt0-copy loop at 0x192/0x196 never terminates (R1 crosses
   0x03007FA0 without exit; zero IWRAM PCs; the machine never reaches main) — its own bounded
   probe first (the exit condition: a memory-read bound [0x03007FA0]? a loop-body halfword-decode
   bug is a live suspect), then the fix. (E5b) THE ISR SEED — the HBlank-ISR install is a NEW
   runtime-indirect class (no ROM literal; aagb stores the handler into [0x03007FFC] via a
   table-derived indirect STR): fix the vector-scanner's candidate seeding (GBATOPY_DEBUG_CFG=1
   verification: expect `vector handler 0x03000Dxx → ROM 0x0800Fxxx`). (E5c) WAKE-ANY
   SELF-DELIVERS — SWI-4 already maps to wake-any (game_loop.py:179-193, E1-verified): once the
   machine boots and the ISR exists, the N=1→228 fix may largely self-deliver; the cycle-
   accounting co-owner likely shrinks to per-wake-cost tuning. YIELD HONESTY: the ISR alone
   yields nothing while main starves — boot-loop first.

F690-7 (independent of the epic's ordering): the decode fix for exact-timing's glue,
carrying the two hard constraints — the AUDITED heuristic (the read-only is_data_address
form, never an invented signature) and REGISTER-ONLY-NEW (never mode-flip). The 15=15
census match is the proof the mechanism works. Whether it runs before or after E4 is a
fresh session's judgment.

## 5. The gates (standing, non-negotiable)

- The dict-diff (alias dict) on every cfg-touching change.
- The sentinel family: the eight-sentinel batch minimum (stripes, window_midframe,
  line_timing, fk, gba-frame-test, haltcnt, sprite-hmosaic, mode2) — the F690-6 lesson:
  three sentinels were honest-but-insufficient.
- The full 91-ROM sweep detached + reconciled (every mover named old→new).
- The probe-fresh rule (8f): no shared-code change without a live capture ≤2 sessions old.
- One behavioral unit per landing (26a); bit-identical sweeps for infrastructure units.

## 6. The honest yield expectations

- basic-timing: 12.93 → ~2-3% (PASS-adjacent) if E4 lands the 4 flips.
- dispcnt-latch: 9.52 → the white band renders (PASS-adjacent) if E5 delivers 228×.
- mode2: direction open (the fitted contract must be recalibrated under any new position).
- window_midframe: expected HOLD at 0.61 (the guard, not the target).
- exact-timing: 12.75 → the T3/T7 lines marshal real values (F690-7's own gate).
- The suite ceiling at this epic's full success: ~85-87 PASS plausible (mode2,
  basic-timing, dispcnt-latch, exact-timing all closing).**Increment-E5 — the live chain (E5a cancelled, 2026-12-05)**: the boot-loop premise was
   REFUTED at adequate budget (the loop is bzero, terminates, main IS reached — the "hang" was
   a trace-budget artifact twice over; retro 8.21 gains the budget-audit rule: the probe's
   trace-bound must exceed the structure's expected extent, else the truncation is a probe bug).
   **E5b — THE ISR SEED** (the live root): the HBlank-ISR install is a runtime-indirect pattern
   (no ROM literal; the handler at IWRAM 0x03000D29/ROM 0x0800FB05 stored via a table-derived
   indirect STR). Fix the vector-scanner's candidate seeding when a 0x03007FFC-class literal
   exists: scan the .iwram ROM source for Thumb prologues + table-neighbor candidates; verify
   via GBATOPY_DEBUG_CFG=1 expecting `vector handler 0x03000Dxx → ROM 0x0800Fxxx`. **E5c — THE
   WAKE-ANY DELIVERY**: SWI-4 = wake-any is already live (game_loop.py:179-193); with the ISR
   seeded, the delivery-rate gap (N=1 → 228) closes through the discriminated-chain substrate
   (M2d's landed guards); the per-wake-cost live capture (8f) gates any accounting change.
   Canaries: dispcnt-latch (the target), haltcnt, combo, fk, sprite-hmosaic (the chain's
   sentinels) + the fleet sweep.
