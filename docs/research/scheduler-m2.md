# F648-M2 — The Unified Cycle-Event Scheduler: Design Spec

> Author: ORACLE design review, 2026-11-29 (session ses_dd69d2e22ffe); citations
> spot-verified by the orchestrator (game_loop.py:542, video.h:27, hle-bios.s:182-191).
> Supersedes the retired bolt-on epic (F621, `render-phase-epic.md` — kept for history).
> Status: SPEC LANDED; M2a (the scaffold) is the first implementation lane.

## Executive summary

- A per-scanline, strictly cycle-sorted event queue (vcount-tick, hblank, DMA-stall,
  timer-tick, irq-raise, line-end) replaces the fixed 1227-cycle CPU budget — the
  structure that ends F621's constituent-valid-union failures by making the pollers'
  1-cycle phase discriminant a queue position, not an arithmetic accident.
- The CPU loop's minimal diff: consume instructions until the next event's cycle,
  switch on the event, repeat — preserving F523's unified loop and its inline IRQ
  placement (now as the `irq-raise` event handler).
- The halt/hold is FIRST-CLASS: `_cpu_halted` becomes a three-valued wait-for-event
  state checked at event boundaries — the F646 SWI-stub hold hosted between events
  (the design that retires the four-round approximation cycle), with the
  ROM-maintained shadow (hle-bios.s:182-191 `[r12,#-8]`) checked at the SWI exit.
- Four HORIZONTAL milestones (M2a–M2d), each landing a whole runnable structure
  gated on measured bit-stability or expected movement BEFORE the next slice —
  the F621 lesson enforced by construction.
- Rollbacks are per-milestone, per the risk table; the only honest alternative
  (continuing bolt-ons) is formally retired by the five-round evidence.

## 1) The Event Model

Per-scanline queue: `[(cycle_within_scanline, type, payload)]`, strict ascending
order, rebuilt each line. The invariant the pollers (pcmxx's VRAM scan loop,
the-purple-night's VCOUNT latches) integrate against is a queue slot, so ≤1-cycle
slippage is *visible as a bug* rather than silently absorbed.

| Event | Cycle | Payload & notes | Source |
|-------|-------|-----------------|--------|
| vcount-tick | 0 | vcount advance + DISPSTAT LYC==VCOUNT scan at start-of-line | mGBA video.c:147-168 |
| hblank | 1008 | HBlank boundary: flag set, visible-period render flush anchor | video.c:213-218, video.h:25-34 (HDRAW=1008) |
| dma-stall | 1011 | once-per-line anchor: armed HBlank channels' units at 2cy/unit into the pending stall (the M1b semantics as an event) | mGBA dma.c unit cadence; landed M1a/M1b |
| timer-tick | varies | enabled timers' increment/overflow against the event stream | landed F603 charging |
| irq-raise | varies | IF set + delivery evaluation at the raise instant (no deferred lump) | mGBA gba.c triggerIRQ |
| line-end | 1232 | budget wrap, vcount next, the render/DMA flush order per mGBA | GBA_SCANLINE_CYCLES=1232 |
| frame-end | 228×1232 | frame loop reset; the safe boundary for SWI-hold state resets | codegen loop top |

## 2) The CPU Loop Rewrite Shape

Current: the inner while (`game_loop.py:542`) burns instructions against
`_cycles_this_scanline < _cycles_per_scanline` with per-step accumulation
(403-405) and the F523 unified loop's inline IRQ check.

M2 shape (minimal diff, one loop):

```python
while _cycles_this_scanline < _cycles_per_scanline:
    if _cpu_halted:            # the three-state wait — see §3
        break                  # the event loop advances past the halt position
    _c = min(events[0].cycle - _cycles_this_scanline, _MAX_STEP)
    if _c > 0: run_instructions_upto(_c)
    _cycles_this_scanline = events[0].cycle
    on_event(events.pop(0))    # vcount/hblank/dma/timer/irq/line-end dispatch
```

- Replaces the 542-566 block; `_cycle_count` accumulation folds into the event runs.
- The inline `_deliver_irq()` becomes the `irq-raise` event handler — the same
  F523/F497 semantics, once per raise, never mid-batch.
- The 5 drain sites and the line-end timer top-up become the `dma-stall` and
  `line-end` events' bodies — one code path each, no dual bookkeeping.

## 3) Halt/Hold Hosting (the F646 requirement)

`_cpu_halted` becomes a three-valued state machine positioned in the event stream:

- `idle` — the CPU consumes instructions normally.
- `waiting_until(event)` — inserted by the SWI-stub hold: no instructions run; the
  hold occupies a real position between events (what mGBA's stub does at its
  re-halt).
- `resume_after(event)` — the unblocking transition when a qualifying event lands.

The SWI-0x05 stub's decision uses the ROM-maintained shadow at `0x03FFFFF8`
(hle-bios.s:182-191), checked at the SWI exit on event boundaries: shadow bit set
(the ROM's VBlank handler signaled) → return to the ROM; clear → insert
`waiting_until` (the re-halt). sprite-hmosaic's 228 handler runs/frame with one
ROM return; Skyland's per-tick handlers with its per-frame scene — both from the
same mechanism, no per-ROM shapes. This is the design that retires the F646
approximation cycle (rounds 3-5's archive: the wake-only, the IF-state check,
the delivered-bit re-halt — all superseded by first-class hosting).

## 4) The Migration Sequence (horizontal slices — the F621 lesson)

| Milestone | Lands | Gate | Expected |
|-----------|-------|------|----------|
| M2a | The queue scaffold with TWO events: line-end@1232 + the existing drain/top-up wound into it | FULL 91-ROM L3 sweep | **Bit-identical** to HEAD (a no-op refactor by construction) |
| M2b | vcount-tick@0, hblank@1008, dma-stall@1011 (the M1b semantics as events) | sentinels + the timing trio | measured movement; line_timing toward sub-5 |
| M2c | timer-tick + irq-raise as queued events | the haltcnt/basic/exact class | movement within measured expectations |
| M2d | The three-state halt/hold host (F646's revival) | sprite-hmosaic + Skyland + reload + start-delay | the F646 pair closes or the milestone rolls |

Each milestone is a WHOLE structure; overrides of a gate = milestone revert and
re-measure on a rebuilt binary (the include_str! lesson — stale binaries amplify
noise).

## 5) The Guard Lattice

Per-milestone gates (≡ = bit-stable mandatory):

| ROM | M2a | M2b | M2c | M2d |
|-----|-----|-----|-----|-----|
| stripes / pong / the-purple-night 0.03 | ≡ | ≡ 0.03-class | ≡ | ≡ |
| start-delay / window_midframe | ≡ | small | small | ≡ |
| line_timing | ≡ | toward sub-5 | toward <1 | ≡ |
| haltcnt 0.60-0.64 | ≡ | ≡ | improve | ≡ |
| pcmxx | ≡ 1.35 | the F629b carve-out band (≤15 MARGINAL, never PASS→FAIL) | same | same |
| sprite-hmosaic | ≡ | ≡ | ≡ | CLOSES (10.99 → the 6.28 signpost or better) |
| Skyland 7.93 | ≡ | ≡ | ≡ | ≡ MARGINAL held — the F503/R3 failure mode directly tested |
| mode3/mode4/bgpd/mode2 28.12 | ≡ | ≡ | ≡ | ≡ |
| 128kb / reload / irq_delay | ≡ | ≡ | ≡ | minor-stabilize acceptable |

Any gate violation → milestone revert → re-measure → widen the lattice before retry.

## 6) Risks, Rollbacks, Honest Alternatives

| Risk | Mechanism | Rollback |
|------|-----------|----------|
| Poller integration still breaks at 1-cycle tightness | pcmxx/purple-night integrate the queue order | F629b-class probe on the breach; carve-out band per the F629b verdict, never a silent accept |
| mode2's fitted constants drift under the new geometry | the split-path's C1..C3 were fitted under line-end firing | freeze + revert the milestone (the bit-stable rollback is proven) |
| IF mirror race with event delivery | write-1-to-clear vs raise-instant | re-land the old lump as a 2-line event hook, full-sweep validated |
| The hold's state machine misorders | the three-state transitions | the fallback form: a per-instruction cycle-skip latch (~60 lines) — LAST resort only, documented if taken |
| Stale-binary measurement noise | include_str! rebuild trap | every gate measurement on a freshly rebuilt binary |

The conservative alternatives (bolt-on continuations) are retired by the five-round
evidence; the queue is the only honest path the evidence admits.
