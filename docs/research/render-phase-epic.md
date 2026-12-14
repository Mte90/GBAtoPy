# F621 — The Render-Phase Architecture Epic (implementation-ready spec)

Status: QUEUED. Consolidated 2026-11-28 from this session's probe chain:
- `/tmp/gbatopy/f609design/DESIGN.md` (the from-source design doc)
- `/tmp/gbatopy/irq7probe/` (the increment-4 probe-gate refutation + corrected mechanism)
- WORKPLAN rows F609/F619/F624 (the attempt history — three refuted/blocked lanes)

## Why this is an epic and not a lane

Two lanes already died on this wall, each honestly:
1. The HBL-DMA-fires-at-1008 lane — the DMA reposition alone BLANKED rendering
   (our pipeline renders at the line boundary; mGBA renders during the visible
   period, then DMAs in hblank: video.c:213-218 draws at the HBlank START).
2. The solo budget 1227→1232 constant (source-true, video.h:25-34) regressed
   the-purple-night (0.03→21.74) and pcmxx (1.35→6.24) — phase-locked consumers
   of the old geometry. Both restored exactly on a rebuilt binary.

Conclusion (measured, twice): the geometry constants, the DMA cadence, and the
render position form ONE coherent system. They land together or not at all.

## The mGBA truth (all citations verified read-only this session)

- Line = 1232 cycles = 1008 hdraw + 224 hblank (video.h:25-34).
- HBlank FLAG window: set t=1008, clear t=1232 (_startHblank video.c:212; the
  1008 constant landed already as F609-increment-2 — the ONLY landed piece).
- Scanline draw: `drawScanline` at the HBlank START (video.c:214) covers the
  line just drawn; HBlank DMA runs at video.c:218 INSIDE the hblank.
- DMA anchors (dma.c:137-155): immediate at arm+3; hblank/special at
  hblank-event+3; 16-bit unit = 2cy for IWRAM<->IWRAM (IOW: the unit chain has
  its OWN cycle cadence, 2cy/unit — this is what produces the sample geometry).
- HBlank IRQ: raised with `cyclesLate - 6` (video.c:224) — the -6 SHORTENS the
  7cy GBA_IRQ_DELAY for HBlank (entry at 1008+13, not 1008+7); IF sets at the
  RAISE instant (gba.c:585), never delayed.
- The 111 reproducation: ceil((1232-1011)/2) — a consequence of hdraw/hblank
  geometry + DMA+3 + 2cy/unit. NO free constants. (The prior LYC-111 hardcode
  was circular; refuted by attribution run.)
- The 486/614 sentinel values: DMA-sample CADENCE + raise POSITION (t=1008),
  NOT delivery latency — the sentinel tests never enable IME/IE at all
  (0 delivery events measured across a full run; basic main.c:98/105,
  exact main.c:144). The `__IRQ_ENTRY_DELAY__` +7 hook is unreachable code for
  this class; keep --enable-irq-latency OFF.

## The implementation shape (probe section-(d) + design doc, merged)

1. **Split the scanline step** (game_loop template) into two charge points:
   visible-phase (cycles 0-1008) and hblank-phase (1008-1232). The scanline
   budget constant becomes 1232 as part of this change (never solo).
2. **Render at the hblank boundary** from the visible-phase state (mGBA's
   architecture: the draw at the hblank start covers the line just drawn).
3. **HBlank events fire inside the hblank phase**: `fire_hblank_irq` (the IF
   raise + mirror write, ppu.py:1798-1811), the hblank-DMA anchor at +3.
4. **DMA as cycle-budgeted unit chains** (dma.py `_do_transfer` for 16-bit
   fast paths): n_units × (2 + ws_src + ws_dst) charged against the budget;
   immediate@arm+3; crossing a line boundary re-anchors to that line's
   hblank event (reproduces mGBA's exact-T5 614 artifact).
5. **IF mirror write-1-to-clear semantics** at the REG_IF mirror so
   clear-then-poll bursts sample raised bits (basic T3 window 485-495).
6. The reverted per-unit phase-advance hunks (this session's inert dma.py edit)
   re-land as part of item 4.

## Expected closure (derivable from mGBA goldens, not guesses)

- basic-timing T2 → 0/111/111/727 · T3 → 486±4 (currently 12.95% MARGINAL)
- exact-timing T2 → 0/111/613 · T5 → 614 · T7 → 0 (currently 12.77% MARGINAL)
- line_timing 5.59 → expected sub-5 (its 1-2-unit undershoot is the same
  sample-cadence class)
- reload / irq_delay / 128kb-band members: in-band movements expected

## Guard set (the phase-locked consumers — measure first on every increment)

**PCMXX CARVE-OUT (F629b decision, 2026-11-29 — supersedes the original guard):**
the F629b probe PROVED the original "pcmxx must not change" criterion unsatisfiable
at ANY epic geometry: the golden's 4 console lines are true mGBA frame-60 behavior
(byte-identical capture), and the match count is a DISCONTINUOUS PHASE function —
at B=1232 our walk already EQUALS mGBA's ~16/sweep yet yields 14 lines vs its 4
(1 cycle of loop-entry VCOUNT phase flips 4<->14<->0; no (B,W) in the model's
discretization hits 4). pcmxx measures NO DMA armed, the sweep motif is
phase-mechanistic not walk-mechanistic, and a fractional-cycle phase model is a
separate epic beyond this spec's scope. THE CARVE-OUT: pcmxx's guard criterion
for every epic increment shifts from 'no-change' to 'stays within the MARGINAL
band (<=15% class, never flips PASS->FAIL)'; the accepted-shift (its 1.35 PASS ->
~6.24 MARGINAL at the new geometry) is scheduled BEFORE the first increment lands
and documented in test-roms.md with the probe's citation. the-purple-night (0.03)
remains the STRICT bit-stable sentinel; the original strict pair is not recoverable.

**Original strict set (historical — the pair the solo-constant attempt broke):**

- start-delay 0.10 · window_midframe 0.61 · pong 0.02 · haltcnt 0.64 ·
  stripes 0.0 (bit-stable control) · the-purple-night 0.03 (proven
  phase-locked: regressed at 21.74 under a solo geometry constant) ·
  pcmxx 1.35 (same) · mode3/4/bgpd (DMA-config twins)
- Full 91-ROM L3 sweep after EVERY increment. The F503/v3/increment-3 history
  says solo pieces of this system regress phase-luck consumers; only the set
  keeps the fleet whole.

## Effort shape

Multi-lane epic: (a) the template split + render reposition — the riskiest
piece, canary-locked on mode2/window_midframe/the-purple-night first; (b) the
DMA unit-chain cadence; (c) the flag/raise anchoring; (d) the IF mirror
semantics. One increment at a time with the guard set, in that order. Fresh
session recommended: this arc consumed a full session's transcript already.
