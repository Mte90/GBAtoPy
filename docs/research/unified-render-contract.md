# Unified Render Contract Design
*Design document for the F621-specified unified cycle-event domain.*

Issue reference: F532 row (“E3 units-complete-driver-unwired” and v3 init specs).

---

## 1\. Contract (Single Authoritative Cycle-Event Domain)

PPU, DMA, timers, IRQ, and the draw-sync frame hook **share one authoritative 32-bit cycle counter**; every hardware event (cycles until next HBLANK, DMA fire, timer tick, triggered IRQ, frame-draw trigger) **resolves to an event record indexed by that counter**.  As per *scheduler-m2.md*, the queue already lands in the template; this contract elevates it from a scaffold to the single source of truth.  The contract removes the “bolt-on union” (F621 ruling); the union does not commute across PPU/DMA/IRQ domains, creating integration discontinuities.

The live event-site code confirms the substrate: the `game_loop.py` template in `crates/gbatopy-cli/assets/templates/` implements the discriminated chain born from M2a→M2d.
*File: crates/gbatopy-cli/assets/templates/game_loop.py*

---

## 2\. Milestone Path (R2-Amendment Style)

Apply the E3-epic’s seven-stage discipline: each milestone passes a bit-identical bridge before the next milestone may begin.  No pre-measurement allowed—rule 8f applies inside each milestone step-0.

| Milestone | Mechanism Delta | Canary Set | Failure-mode Mover |
|---|---|---|---|
| M1\_INTRO — **CLOSED LANDED-BY-PRIOR-WORK (2026-12-06, verified first-hand)**: the frame-scoped init at the boundary + the y-snapshot per-line consumption (no init copies) is the standing state the M2d/E3/F672 landings composed (_cycle_count the authority; _dispcnt_snapshot[vcount] the consumption shape) | canaries verified at records: window_midframe 0.61, stripes 0.0, fk 1.08, line_timing 3.04 | (the canary runs of the standing tree — no code change needed) |
| M2\_EVENT\_QUEUE — **STAGE-1 LANDED (cf45f8f: the split on the tree, ZERO movers 144647); STAGE-2 STRIKE-1 (banked) → **STRIKE-2 LANDED (08e564e, 2026-12-06): M2 MILESTONE COMPLETE** — the same-iteration mediation (pre → the inline line-end events → post, no inter-half re-entry), the inter-half delta MEASURED ZERO (cycle/timer/IRQ all 0), hyperspace-roll (the strike-1 breaker) GATED and PASSING, the sweep 154445 = 83/8 ZERO movers; the queue now owns the DMA delivery authority at the mediated seam — M3_IRQ_ENGRAVE is the next milestone: the mediation FAILED at the full-sweep gate — every named sentinel + the order-audit held, but hyperspace-roll (NOT in the canaries; the F671-bake-era cycle-sensitive class) blanked to INCONCLUSIVE 97.84; reverted, records confirmed first-hand. THE SHARPENED HYPOTHESIS: the stage-1 shim composes pre();post() in ONE call; the mediation runs the queue consume-loop BETWEEN the halves — a fast-path iteration boundary (cycle/timer/IRQ tick) can now land between capture and fire where none did before; hyperspace-roll is that boundary-class sentinel. THE RETRY SPEC (strike-2): (a) hyperspace-roll JOINS the mandatory gate; (b) the mediation must be boundary-clean — post() in the SAME consume-iteration as the drained events OR the inter-half boundary carries ZERO cycle ticks (the audit EXTENDED: the inter-half cycle delta measured == 0); (c) the composite-order audit carries the boundary-tick check. RE-SCOPED BY ATTEMPT-1 (2026-12-06, the lane stopped honestly)**: the true mechanism is NOT a routing tweak — the fire's inline position lives INSIDE step_scanline's ordered sequence (capture→fire→vcount-increment), so the queue-as-authority REQUIRES THE STEP_SCANLINE PRE/POST SPLIT (pre: the capture/render-half; post: the fire/increment-half; the queue mediates the boundary, the order preserved exactly). THE IMPLEMENTATION SHAPE: the split first (a pure-extraction stage, E3-surgery-script class, bit-identical-provable on its own), THEN the queue's mediation between the halves | the split's bridge: the two halves appendixed in the same call = behavior-identical by construction; the mediation's bridge: the event-order audit (before/after sequences identical) | { combo, basic-timing } + mode2 28.12 EXACT (the non-linear sentinel) | the M2 attempt-1's failures: the missing-snapshot and wrong-ordering classes in the split — proof the split is the real unit |
| M3\_IRQ\_ENGRAVE — **CLOSED LANDED-BY-M2 (2026-12-06, verified first-hand)**: the position-source audit found NO DISPSTAT polling in the IRQ delivery path (the template's only 0x04000004 references: the boot-init write, the HLE-BIOS comment, and the LYC-match event's data read — all scheduling rides the M2-landed event queue on the shared cycle domain); the discriminated-chain heritage verified intact; haltcnt PASS first-hand post-audit; the M2d-chain's wake semantics untouched. The design's milestones are collapsing into the landed substrate: M1 by prior work, M3 by M2 — the queue's authority was already the IRQ's authority | { combo 0.0, reload 10.34, irq_delay 6.22-honest } | (the standing-tree canary runs; zero code change needed) |
| M4\_DISPCTR\_LATCH — **CLOSED-AS-STALED (2026-12-06, M4 pre-impl probe, /tmp/gbatopy/m4probe/)**: (1) MECHANISM IS THE STANDING STATE — F600 (2026-12-02, closure 18dacf0) landed the per-scanline capture at vcount==currentLine (ppu.py:1640); the capture was never at HBlank. mGBA's per-line sample is the same instant (video.c:159-162); its line-N computation at cycle 1008 additionally reflects draw-phase writes — the only residual (the ≤1-line lag) = the yield artifact, an EXTERNAL unit consumed by NO current ROM (the F600 zero-mover sweep = fleet-wide proof). (2) CUSTOMER PREMISE (Skyland) REFUTED — its 8.51 mover is F672-layer-2 halt-sync (2267087); no latch mechanism ever probed; the F600 capture change moved it 0. (3) THE DISPCNT-LATCH CUSTOMER CLASS IS THE E5c-REFUTED CLASS (retro 8.24; the boot-window NO-YIELD closed). GUARD: a future ROM whose pixels consume a draw-phase DISPCNT write reopens the yield-artifact unit, not M4 | none needed — the standing-tree proof | (read-only probe; zero code change) |
| M5\_WINDOW\_FUSION — **CLOSED-AS-REFUTED (2026-12-06, M5 pre-impl probe, /tmp/gbatopy/m5probe/)**: (1) CUSTOMER CLASS CONTRACT-REFUTED — the winprobe proof: WIN writes sparse at line-start (7/82/102); mGBA reads WIN live at draw-time (video-software.c:306-340, no latch); the y-indexed STEP snapshots read at frame end are the live-at-draw equivalent — window_midframe 0.61 PROVEN correct; the E3.5 failures the stale/frozen-init class. (2) CANARIES NON-CUSTOMERS — mode2 28.12 = render-position class (E4-v2: 4 recal shapes, no convergence); Skyland 8.51 = halt-class (2267087; F600 zero-mover). (3) SPLIT RETIREMENT SELF-CONTRADICTORY — the completion criterion already owns it external; no measured path to mode2 convergence exists. (4) RESIDUALS RE-OWNED: M6 (the draw contract + the F584 yardstick); the window_midframe backdrop off-by-one (its own parked leaf); mode2's render-position (the retro:426 archaeology gate). NOTE: the winprobe-era 'STEP t=1008' description is STALE — post-M2 the STEP site sits at line-end@1232, 1008 carries the HBlank IRQ, the DMA fire is queue-owned in post. GUARD: a ROM whose pixels differ on lines where a WIN* write lands mid-draw (disassembly-verified, rule 8e) reopens the precise-vcount-hit capture unit, not M5 | none needed — the standing-tree proof | (read-only probe; zero code change) |
| M6\_STEP\_CONTRACT — **RE-SCOPED BY THE FRESH F584 BASELINE (2026-12-06, M6 step-0, /tmp/gbatopy/f584v2/)**: the current tree reproduces the banked digits EXACTLY (e6c/0/wrap/1/1/1/wrap — the M2 mediation moved ZERO rows, bit-stable instrument) AND the row-by-row decomposition proves ALL 7 rows are DELIVERY-POSITION class (DMA3 XFER + HBL DMA + HBL IRQ = the M2 fire position's deliberately-untouched bar; HBL UNSET + VCNT FLAG/CHANGE = the M5-closed edge class) — ZERO draw-contract class. THE YARDSTICK-PAIRING WAS A CATEGORY ERROR: the digits measure fire positions, the draw contract owns pixels. M6 RE-SCOPED: the draw contract's REAL mechanism = the E3.5-v3 per-line driver (the two-strike park with its v3 decomposed-init spec ready); its validator = the pixel-diff sentinels (window_midframe 0.61 + the fleet), NOT the F584 digits; the F584 POSITION ROWS re-assign to their true owner — the fire-position move, which per the whole failure-map converges ONLY as the E3.5-v3-driver + the fire-position TOGETHER (the F621-oracle's original unified verdict, now narrowed to exactly ONE remaining unit) | the E3.5-v3 guards (window_midframe 0.61, fk 1.08, mode2 28.12, line_timing 3.04) | the fresh baseline is M6's 8f step-0 complete |
| M7\_FLIP | Retire all legacy cycle paths; enforce 100% queue-bound event delivery | All eight dated marginals in WORKPLAN F532 row | Fleet-wide sweep asserts zero movement in all except external-owner units. |

Rule 26a compliance: each milestone edits exactly one shared-code unit.

---

## 3\. Init Decomposition (v3 spec accepted)

- Frame-scoped table: held in RAM across frames, rebuilt once per frame-start (cycles 0..240) so DMA/PPU inherit consistent counters for the new frame.
- Per-line-snapshots: drawn on VCOUNT change, but **never copied across frames**. Draw contract (M6) consumes these snapshots and invalidates them at frame end.
*Consumed rule: y-snapshots never init copies; each frame builds its line-state organically from the cycle counter.*

---

## 4\. Yardstick Protocol

The exact-digit validation yardstick derives from the F584 table.  Commit 16441e6 banked the F584 rows and their golden targets:
* { 0xe6c → 0xd7e, garbage → 111, −110 → 111, −110 → 111, −613 → 614, wrap → 0 }.
The probe source (`/tmp/gbatopy/f584probe/f584_report.md`) was evicted; step-0 inside milestone-6 is now to reproduce the 16441e6 table and assert the row-wise string match to the persistent golden string set documented in WORKPLAN F532 row.

Measurement gate (no fabricated numbers): perform a full L3 verification per rule 8b after this milestone completes; the digit-string match is the controlling gate, not pixel %.

---

## 5\. Risk Table (unchanged except wording polished)

| Risk | When It Retires |
|---|---|
| Mode2 non-linearity fallback codegen | Retired at M6 only; contract enforces multi-line rendering from shared counters by M6. |
| Fitted-split retirement timing | Only after M5 (window fusion) completes; before M5 the fitted-split approximation remains to preserve bit-identical progress. |
| Window-family fusion failures | Retired at M5; legacy windows remain hooked to legacy counters until window fusion milestone. |

---

## 6\. Completion Criterion

At fleet end:
- Unified contract owns and fixes: IRQ\_DELAY, DISPCTR\_LATCH, init-stale/frozen, mode2 28.12-class failures, fitted-split marginals, window-family fusion.
- Requires **external units to own**:
  – Mode2 split recalc-under-mid-line-delivery (per-model rendering heuristic orthogonal to cycle counter).
  – DISPCTR yield artifact (timing-race; too micro for the contract gate).

The fleet’s eight marginals from WORKPLAN F532 row are mapped to owning units; only the two above remain outside unified contract by design.

---

## References (source-verified, non-evictee items only)

- [render-precision-epic.md] F621-era ruling confirmed above.
- [scheduler-m2.md] – landed event machinery substrate.
- WORKPLAN.md F532 row – enumerates eight marginals and the external-owner flags.
- Commit 16441e6 – durable host of the F584 exact-digit table; included in WORKPLAN F532 row (golden digit strings tabulated there).
- */tmp/gbatopy/winprobe/WINPROBE_REPORT.md* – draw contract via y-indexed STEP snapshots (rule 8c verified).
