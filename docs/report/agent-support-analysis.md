# Agent Support Analysis — making this repo help the agent work faster

**Goal:** reduce the time an agent loses to *unreliable documentation*, and name the
concrete doc/instruction changes that do it.

**Method:** two read-only investigations (tooling inventory; dyniso/mode2 root-cause check)
plus direct verification of every cited `file:line` by the orchestrator.

## Finding 1 — The docs actively mislead (3 verified cases)

| Doc | Claim | Truth | Check |
|-----|-------|-------|-------|
| `scripts/README.md:961` | "This version of mGBA's Lua API does not expose CPU registers… use the Rust-based oracle in `crates/gbatopy-mgba`" | `mgba/src/core/scripting.c:532` registers `readRegister`; build has `ENABLE_SCRIPTING=ON` + `USE_LUA=ON`; `crates/` = cli, disasm, ir, test — **no `gbatopy-mgba`** | `grep -n readRegister mgba/src/core/scripting.c`; `ls crates/` |
| `docs/reference/mgba-lua-api.md:549-559` | `traceMemory` / `traceInstructions` / `watchRegister` / `traceInterrupts` "COMPLETED – READY FOR MERGE" | No such bindings exist in the tree | `grep -rn traceMemory mgba/src` → empty |
| `docs/runtime-architecture.md:239-247` | mode2 requires cycle-accurate DMA (major architectural change) | `WORKPLAN.md:285` attributes mode2 to F420-GapB; `docs/research/sub-scanline-dma.md` concludes the DMA is one-shot and full-burst is correct | read all three |

Cost: case 1 denies a working capability *and* recommends a non-existent module; case 2
invites an agent to build on a phantom API; case 3 splits one ROM's cause across three
mutually exclusive answers.

## Finding 2 — The dominant manual cost has no tool

Comparison tooling covers **pixels** (`scripts/verify/compare_screenshots.py`) and **audio**
(`compare_audio.py`) only. No tool diffs CPU state (PC / registers / memory) between the
transpiler and mGBA — yet that is exactly what 15-100+ compartments of mode2/dyniso debugging
did by hand.

The pieces already exist and match:
- mGBA Lua exposes `emu:step()` and `emu:readRegister(name)` (`mgba/src/core/scripting.c:511,532`).
- `scripts/trace/instr_trace.lua` already emits `PC=0x… R0=… mode=…` — the same format as the
  transpiler's `--pc-trace` (`crates/gbatopy-cli/assets/templates/game_loop.py:486-491`).

One script that aligns the two traces by instruction index and prints the first divergent PC +
register removes the loop's largest manual step.

## Finding 3 — One fact, many homes

- mode2's root cause lives in at least three docs with three different answers (Finding 1, case 3).
- dyniso's F420-GapB is marked `READY` in `WORKPLAN.md:21` while `cfg.rs:429-433,2228-2241` already
  implements it (commit `80c77ff`) — and the last sweep (2026-11-12) predates it, so the effect is
  unknown. Doc says pending, code says done, verification says nothing.
- `WORKPLAN.md` is the most-edited file in 60 days (95 commits); `docs/reference/test-roms.md` is
  second (60). Process documents out-churn every source file.
- Phantom references recur: `scripts/README.md` names `crates/gbatopy-mgba`; `docs/retrospective.md`
  named `scripts/compare_traces.py` — neither exists.

## Recommendations (ranked)

1. **Anchor actionable claims.** Any capability, permission, or root-cause line cites `file:line` or a
   command. If it cannot, label it a hypothesis. Enforce with `scripts/check/docs_anchored.sh`.
2. **One source of truth per ROM.** `test-roms.md` is the only place a ROM's status and root cause are
   stated; every other doc links to it.
3. **Phantom-path check.** `scripts/check/docs_paths.sh` fails when a repo path named in a doc does not
   resolve.
4. **Supersede, do not coexist.** Banner or delete `runtime-architecture.md:239-247`; two live truths
   guarantee a wrong pick.
5. **Agent routing index.** Extend `docs/README.md` into a routing table: for each question (debug a ROM /
   verify a change / build), name the authoritative doc, and state "docs marked STALE are hypotheses —
   verify before acting".
6. **Build `scripts/verify/compare_traces.py`.** Highest leverage of all: it removes the manual
   trace-diff from the loop.

## What the human can do that helps most

1. When two docs disagree, decide which is authoritative — do not leave both live.
2. Prefer executable docs (a command that prints current truth) over prose that drifts.
3. Keep the doc surface small; every document is a drift surface.

## Confidence

85%. Verified: the three doc defects and the tooling gap (checks above). Not yet verified: that a
`compare_traces.py` diff is *sufficient* to localize mode2/dyniso (needs a prototype). Weakest section:
Recommendation 5 (routing index) — design untested.

## Verified commands

- `grep -n readRegister mgba/src/core/scripting.c` → lines 402, 411, 532, 533, 618
- `grep -n "ENABLE_SCRIPTING\|USE_LUA" mgba/build/CMakeCache.txt` → `ENABLE_SCRIPTING:BOOL=ON`, `USE_LUA:BOOL=ON`
- `ls crates/` → `gbatopy-cli gbatopy-disasm gbatopy-ir gbatopy-test`
- `grep -rn traceMemory mgba/src` → (empty)
- `ls -d crates/gbatopy-mgba` → `No such file or directory`
