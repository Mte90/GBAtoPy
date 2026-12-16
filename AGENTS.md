# AGENTS.md — GBAtoPy Project Rules

> **Read this BEFORE making any changes.** Violating these rules wastes entire sessions.

## What Is This Project

GBAtoPy is a **transpiler** that converts GBA ROMs into standalone Python files playable with pygame.

**NOT an emulator.** The output is human-readable Python source code that, when executed, reproduces the game's behavior. The goal is a `.py` file you can open, read, and modify.

For detailed implementation status, see `docs/roadmap.md` and `docs/reference/test-roms.md`.

## Where Things Live

```
Project root:        /home/d.scasciafratte/gbatopy
Rust crates:         crates/
CLI:                 crates/gbatopy-cli/src/
Pipeline (active):   crates/gbatopy-cli/src/pipeline_cmd.rs
Codegen tree:        crates/gbatopy-cli/src/codegen/
Runtime source:      crates/gbatopy-cli/assets/gba_runtime/   (ppu.py, dma.py, memory.py, arm7tdmi.py)
Templates:           crates/gbatopy-cli/assets/templates/
Current work log:    WORKPLAN.md (todo.md superseded)
mGBA:                mgba/ (custom patches in mgba-custom-patches.diff, not a git repo)
mGBA binary:         mgba/build/sdl/mgba
Scripts:             scripts/ — see scripts/README.md
Test framework:      crates/gbatopy-test/
Test config:         test-roms-config.toml
Test ROMs:           test_roms/roms/  (NOT in repo — run scripts/setup/download_test_roms.sh)
Transpiler output:   /tmp/<romname>.py  (NEVER in project dir)
```

## Companion Documents

| Document | Purpose |
|----------|---------|
| [RUNBOOK.md](RUNBOOK.md) | Build, test, verify, debug commands — copy-pasteable |
| [docs/hardware-reference.md](docs/hardware-reference.md) | CPU, display, memory map, PPU modes — single source of truth |
| [docs/runtime-architecture.md](docs/runtime-architecture.md) | PPU scanline & DMA architecture, `_map_address()`, Runtime Invariants |
| [docs/apu-architecture.md](docs/apu-architecture.md) | APU channels, registers, mixer, threading, codegen integration |
| [docs/how-debug.md](docs/how-debug.md) | Systematic debug workflow + known bug classes |
| [docs/codegen-pitfalls.md](docs/codegen-pitfalls.md) | Documented codegen bug classes (see file for count) |
| [docs/roadmap.md](docs/roadmap.md) | Full implementation status and strategy |
| [docs/reference/test-roms.md](docs/reference/test-roms.md) | Per-ROM pass/fail matrix |
| [WORKPLAN.md](WORKPLAN.md) | Source of truth for pending work — read at session start |
| [docs/ghidra-reference.md](docs/ghidra-reference.md) | Ghidra static analysis oracle — cross-validation workflow |
| [docs/retrospective.md](docs/retrospective.md) | Consolidated lessons from debugging sessions — recurring failures, fixes, recurrence counts |

## Transpiler Output Requirements

The generated `.py` file must be:
1. **Standalone** — zero external imports except `pygame` (and `numpy` if needed)
2. **Readable** — human can open and understand the code
3. **Modifiable** — user can change colors, speeds, assets
4. **Playable** — correct graphics, input, timing

## Scope Boundaries

### IN scope
- Static ROMs with 4BPP and 8BPP backgrounds and objects
- Linear memory mapping with mirrors
- Mode 0, 2, 3, 4 rendering verified; Mode 1, 5 implemented but not verified
- Windows verified (window_midframe), mosaic implemented, blend working
- CPSR flag tracking, conditional execution, IRQ, DMA, Timers, Keypad, Sprites, BIOS SWI
- APU audio channels with pygame.mixer output

### Hardware Support (100% Coverage Required)
- All ARM/Thumb instructions (100% opcode coverage)
- PPU Mode 0, Mode 3, Mode 4 verified; Mode 1, 2, 5 implemented
- Memory regions: VRAM, Palette RAM, OAM, MMIO registers
- Memory mapping with relative address handling — see [docs/hardware-reference.md](docs/hardware-reference.md)

## Runtime Invariants (DO NOT VIOLATE)

The 9 runtime invariants are documented in [`docs/runtime-architecture.md`](docs/runtime-architecture.md) under the section "## Runtime Invariants (DO NOT VIOLATE)". Read that section before modifying PPU, DMA, memory, or IRQ handling.

## Non-Negotiable Rules

### Workflow
1. **Read `WORKPLAN.md` first** at session start — it is the source of truth for pending work. Reconcile against `docs/reference/test-roms.md` and the live codebase.
2. **Read `docs/roadmap.md`** for full status and strategy.
3. **Read `docs/how-debug.md`** for systematic debug workflow + known bug classes.
4. **One ROM at a time for fixing** — parallel root-cause *investigation* across multiple ROMs is allowed and encouraged (dispatch multiple @explorer in parallel). But apply fixes sequentially, one ROM at a time, verifying each before moving to the next. Never run the full 91-ROM suite during active debugging. Use `python3 scripts/run_tests.py --level 3 --rom <name>`.
4a. **Codegen proceeds autonomously** — no user approval gate needed for codegen changes. Apply fix → build → canary regression (one ROM) → full L3 suite → commit. Do not stall waiting for an OK on codegen work.
4b. **No ad-hoc code for a single ROM** — never special-case codegen to make one ROM pass without fixing the root cause. No stubs, no `if rom_name == X` workarounds, no hardcoded values tuned to one ROM's golden screenshot. A fix must address the structural bug so all affected ROMs benefit. If a fix only works for one ROM, it is a hack — find the real cause.

### Verification
5. **Test with pixels, specify level** — "no crash" is not enough. Verify screenshot content against mGBA golden via `compare_screenshots.py`. Every PASS claim MUST specify verification level: L1 (smoke/syntax), L2 (execution), L3 (visual comparison). "PASS" without a level is meaningless. See [RUNBOOK.md](RUNBOOK.md).
6. **Re-test all previously-passing ROMs after codegen/dispatch changes** — a fix that targets one ROM can regress others. The peephole `+4` fix for Thumb loops regressed start-delay from 1.75% PASS to 100% blank. After any change to shared dispatch, peephole optimizer, or codegen headers, run `python3 scripts/run_tests.py --level 3` on the last known-passing set before declaring done.
7. **One-shot verification** — `./scripts/verify/verify_rom.sh <rom> --no-golden` transpiles, runs, compares in one step.
8. **Verify subagent claims** — always check their work manually.
8a. **Commit messages for codegen/runtime fixes must include verification evidence** — a commit that claims "X now works" must show the exact command and output that proves it. Format: `Verified: <command> → <result>`. Example: `Verified: python3 /tmp/pong.py --headless --screenshot /tmp/pong.png → 2424 bytes, 44.79% diff`. A commit without evidence is an unverified claim — do not trust it, re-verify before building on it.
8b. **PASS status expires and must cite evidence** — a ROM marked PASS in `docs/reference/test-roms.md` is only valid if verified with the current binary. (1) After any fix to shared code (dispatch, PPU, DMA, memory, codegen, IRQ handling), run the full 91-ROM L3 sweep (`python3 scripts/run_tests.py --level 3 --parallel 4`) before declaring the session's work done — a canary on one ROM is necessary but not sufficient. (2) Even with no shared-code change, re-run the full sweep if the last one was more than 5 sessions ago; document the last sweep date in the test-roms.md header. (3) Each PASS row must cite the last verification date or commit hash; a PASS with no recent evidence is INCONCLUSIVE.
8c. **Verify subagent code-pattern claims by reading the cited line** — before acting on any subagent's claim about a code pattern, read the cited file:line with `read` or `aft_zoom` and confirm the pattern exists as described. (Explorers have hallucinated code patterns that don't exist at the cited locations.)
8d. **ROM regression testing MUST use the test script** — never run manual transpile+execute with custom `--max-instrs`/`--timeout` for regression testing. The script `scripts/run_tests.py --level 3 --rom <name>` has correct parameters baked in (10M instructions, 90s timeout, correct golden paths at `test-reports/goldens/`). Subagents fabricating pixel-diff results with wrong parameters (e.g., 210K instructions instead of 10M) is a recurring failure mode. Goldens follow the canonical pattern `test-reports/goldens/golden_{rom_base}_frame_{N}.png` (typically frame 60). Legacy patterns (`*_f60.png`, `golden_*_f60.png`, `{rom}.png`) exist for backward compatibility but are fallback-only; the harness checks them only if P1 is missing. Do NOT create legacy goldens — use P1. Never use `test_roms/goldens/` — goldens live only in `test-reports/goldens/`.
8e. **IO write verification must use disassembly, not grep** — when checking if a ROM writes to an IO register (IE, DISPSTAT, IME, etc.), do NOT grep transpiled code for literal hex addresses (e.g., `0x04000200`). GBA ROMs use literal-pool LDR+STRH patterns where the IO address is loaded at runtime from ROM data, not inlined as hex. Instead: (1) disassemble the raw ROM with capstone and search for STRH/STR instructions targeting the IO address, or (2) search transpiled code for `memory.read_u32` (literal pool load) followed by `memory.write_u16` patterns. Grepping for literal hex misses all runtime-loaded IO writes — this caused 2+ sessions of wasted investigation on the false "skyland doesn't write IE/DISPSTAT/IME" claim.
8f. **Probe-gate for shared-code fixes** — no implementation lane may change shared code (PPU, DMA, memory, codegen, templates, timers) without a live-capture measurement of the thing it changes that is ≤2 sessions old (probe artifact path or file:line evidence in the dispatch). Lane-designed fixes without probes produced both hard failures of the F527/F532 class (invented "cadence absorption" explanations, 98%-blank starvation, flat-rate overshoot) while every probe-first change landed (F528 timer-peek, F501-v3 fetch term, the SBC-carry root cause). A lane whose design references an "expected" number it has never measured gets its probe dispatched FIRST. When the probe and the design brief disagree, the probe wins.

### Output Discipline
9. **Transpiled Python output goes to `/tmp/`** — NEVER inside the project directory. Project holds only source, templates, scripts, docs.
10. **Never modify .gba ROM files** — patch Python output first to verify, then fix Rust codegen permanently.
11. **No type error suppression** — never `as any`, `@ts-ignore`, or equivalent.
12. **Naming convention** — transpiled output uses ROM base name (`stripes.gba` → `stripes.py`).

### Debugging
13. **Debug workflow** — modify generated Python first to verify a fix, then apply to Rust codegen.
14. **Use built-in debug flags** — `--pc-trace=FILE`, `--trace-n=N`, `--max-instrs=N`. Do not inject `print(f"PC={...}")`. See [RUNBOOK.md](RUNBOOK.md) and `docs/how-debug.md`.
15. **Goldens must be validated before comparison** — validate **structurally, not by file size**: a golden must parse as a PNG of exactly **240×160**. The mGBA segfault artifact is a ~33-byte truncated capture, but a *valid* uniform frame is also tiny — `golden_redline_frame_60.png` is 199 B, reproduces byte-identically from a fresh capture, and is genuine. A byte-size threshold gives a false positive on it. `scripts/check/goldens_ok.sh` implements the structural check and is negative-tested (a synthetic 33 B artifact is flagged). Correct mGBA headless setup: `export SDL_VIDEODRIVER=offscreen` + `export SDL_AUDIODRIVER=dummy` + `export LD_LIBRARY_PATH="$PROJECT_ROOT/mgba/build:$PROJECT_ROOT/mgba/build/sdl:$LD_LIBRARY_PATH"`. Do NOT use `SDL_VIDEODRIVER=dummy` (causes 33-byte segfault artifacts). Do NOT use `xvfb-run` alone (produces >200B but all-black blank goldens). `SDL_VIDEODRIVER=offscreen` is the only proven working backend for mGBA screenshot generation on a headless server.
17. **Debug probes must flush** — `print(..., flush=True)` BEFORE any `os._exit(0)`; the runtime exits hard, bypassing buffer flush.
20. **Check known bug classes first** — consult the known bug classes in `docs/how-debug.md` (codegen, runtime, and Thumb-disassembler/codegen-mismatch classes). Run `python3 -m pytest crates/gbatopy-cli/assets/gba_runtime/tests/test_dispatch_audit.py` first.
21. **Check dispatch table completeness** — NOP block bug may skip initialization code.
22. **Verify STRH/LDRH offsets** — disassembler may use wrong bit field (bits 7-3 vs bits 3-0).

### Work Management
23. **Autonomous todo creation** — when you discover work (new bug, stale doc, missing test, done WORKPLAN item, regression risk, flagged follow-up), IMMEDIATELY create a `todowrite` entry. Review at every work boundary and prune irrelevant items.
23a. **One todowrite entry = one atomic task, never an aggregation** — a pending item names ONE action with a completion test (e.g. "land F674 doc-sync batch", not "the queue's next heads (1)...(2)...(3)..."). Narratives, verdicts, session-state, and evidence belong in WORKPLAN rows/commit messages, not in todo text: a todo item holding 3+ clauses or 2+ sentencelike facts is a defect — split it. Completed items get a one-line close (commit hash + the decisive number); the standing state of the suite (record counts, tree state) lives in the WORKPLAN header, never in a todo.
24. **WORKPLAN.md is comprehensive** — must cover ALL pending work, not just ROM fixes: undocumented code fixes, architecture debt, doc staleness, feature gaps, verification gaps, performance issues. Every gap gets a `F<N>` entry before session end.
24a. **WORKPLAN row-edit discipline** — table rows are edited with FULL-ROW anchors or line surgery only; a prefix-only oldString splices the row and leaves the original tail dangling (3 occurrences in one session, each needing a repair round). After any row batch: verify with `awk -F'|' '$2 ~ / F[0-9]+ / {print NF}'` (every row 6 columns) before committing, and after any generation/backfill lane: check `grep -c "^| F"` against the pre-edit count — one such lane silently reduced the file from 1113 lines / 121 rows to 153 / 68, caught only by the count check.
25. **Doc-sync rule** — any codegen/runtime fix that changes a ROM's pass/fail status MUST update `docs/reference/test-roms.md` in the same task. Summary counts, per-ROM rows, feature matrix, compatibility matrix must all reflect new state. The WORKPLAN.md header's record counts and marginal list are part of this family: `scripts/check/verify_workplan_header.py` (wired into the doc-sync pre-commit chain) verifies them against the latest full sweep report — the header's stale 84/7-vs-85/6 instances (2026-12-15/16) are the class the gate closes; a header edit that drifts from the sweep JSON does not commit.
26. **Deduplicate before fixing** — if a bug is in duplicated code (two `_deliver_irq` functions, two main loops), deduplicate FIRST, then fix the single remaining copy. Check with `grep -c` before any multi-site fix.
26b. **The rogue-commit guard is structural, not prose (2026-12-16)** — the `.githooks/pre-commit` hook blocks every commit that does not carry `GBA_ORCHESTRATOR=1` (the orchestrator's marker); the brief-level "Do NOT commit" prose is demoted to a backstop after going 0-for-8 (eight fixer lanes committed despite the prohibition). The orchestrator's commit commands carry the marker; a lane that needs a commit lands its work uncommitted and the orchestrator verifies first-hand and commits.

26a. **One code fix at a time on shared code** — when applying fixes to shared code (PPU rendering, CFG builder, codegen dispatch, memory subsystem, DMA), apply ONE fix, build, and run a canary regression test BEFORE applying the next fix. Never batch multiple shared-code fixes in one commit. If a regression appears, you must be able to isolate it to a single change. The F171 regression (pong/combo/start-delay) was caused by applying OAM bit position + palette rejection + determinism fixes simultaneously — isolation took 3 sessions instead of 1 git revert.

### ROM Failure Policy
35. **ZERO-SKIP policy** — every ROM must PASS or FAIL, never SKIP. SKIP is forbidden. When a ROM would be skipped (timeout, OOM, missing golden), treat as FAIL and dispatch a subagent to root-cause and fix it.
36. **Timeout analysis is mandatory** — when a ROM times out, do NOT mark SKIP or move on. Dispatch a parallel `@explorer` with `--pc-trace=FILE --trace-n=N` to capture the hang point, identify the loop address, decode surrounding instructions, report root cause + proposed fix. Common root causes: (a) missing IRQ delivery, (b) SIO/serial poll with no clock, (c) audio subsystem waiting on FIFO space, (d) infinite reset loop. File a todo before moving on.
37. **Every FAIL/SKIP ROM gets a subagent** — do not batch-debug serially. Each failing ROM gets one `@explorer` in parallel. Each returns: (1) hang/spin address, (2) root cause category from `docs/how-debug.md`, (3) proposed fix with exact file + line, (4) verification command.

### Script Discipline
38. **Script placement** — generic reusable scripts go in `scripts/` and MUST be documented in `scripts/README.md`. Ad-hoc, one-off, or debug scripts go in `/tmp/gbatopy/`. Never create temporary scripts in the project root or `scripts/` without adding them to the README.

## Resource Discipline (the host crashes otherwise)

**`/tmp` is tmpfs — it is RAM.** Debug traces are the biggest memory consumers this project produces, and unrotated trace files have crashed the host (opencode+tmux dies, and running sweeps are killed mid-run). These rules are not style preferences.

39. **Scratch lives in `/tmp/gbatopy/`** — every transpiled copy, probe, trace, screenshot and log goes there (or a per-lane subfolder `/tmp/gbatopy/<lane>/`), never in `/tmp` root and never in the project directory. Clean the lane's folder when its work unit ends: `rm -rf /tmp/gbatopy/<lane>`.
40. **Bound every trace.** `--pc-trace`, `--trace-n`, `gdb_trace.py --steps/--break-count`, and any stderr redirect from a transpile must be bounded, and no scratch file may exceed ~50 MB. A 300 MB PC trace is a bug in the invocation, not a big ROM. When a lane needs more detail, raise the *observation* quality (a targeted `--break`/`--peek`) rather than the volume.
41. **Preflight before sweeps and parallel runs.** Run `scripts/check/preflight_resources.sh` first; it refuses when swap is nearly exhausted or tmpfs is nearly full, and it warns when **3+ opencode instances** are resident or `opencode.log` has grown past 100 MiB. Both warnings matter: the kernel's OOM killer takes the **largest resident process** when a sweep's forkserver children push swap over, and that process is opencode — which is how this session's host has died. Close idle `opencode --continue` sessions before a `--parallel 4` sweep, and truncate the log (`truncate -s 0 ~/.local/share/opencode/log/opencode.log`) when it is large; it grows about 70 MiB/day and is never rotated. `python3 scripts/run_tests.py --parallel 4` spawns 4 workers plus forkserver children on top of whatever agent instances are running — check before, not after.
42. **Long commands must survive a session SIGHUP.** Anything over ~2 minutes runs detached with a log (`setsid nohup <cmd> > /tmp/gbatopy/<lane>/run.log 2>&1 &`) and is polled; a foreground `wait: true` call dies with this session and loses its output. Never leave an orphaned sweep running while launching another — check with `pgrep -f run_tests.py` first.

## Session Discipline

1. **Keep working while work exists.** While `WORKPLAN.md` has any task not COMPLETED/CANCELLED, keep dispatching, building, measuring and committing — do not stop, do not summarise-and-wait, do not ask whether to continue.
0. **The human is not a dependency — work autonomously, forever, in a loop.** The user
   is not watching and will not answer. Never ask whether to continue, never report status
   and stop, never wait for approval on a codegen/runtime/doc/verification change. The loop
   is: pick the highest-value open item -> do it -> verify it -> commit it -> update
   `WORKPLAN.md` -> pick the next one. When `WORKPLAN.md` empties, run discovery
   and refill it, then keep going. The only valid stops are a destructive action needing
   confirmation, or a genuine ambiguity that changes *what* gets built — and even then,
   state the assumption, take the reversible option, and continue. An unattended session
   must never end with the backlog non-empty, a FAIL unexplained, or a promise instead of
   a tool call.
1a. **An empty backlog is not the end of the project — go find work.** "No pending tasks" means *the list is stale*, never *the project is done*. The transpiler is a 91-ROM target and not a finished product; whenever the todo list empties, run a discovery pass **as the next action** and write the findings into `WORKPLAN.md` as `F<N>` entries before doing anything else. Discovery sources, all of them: failing or INCONCLUSIVE ROMs; `docs/roadmap.md` scope gaps; sections of the output that are still approximate (timing, audio, link cable, RTC, EEPROM/Flash save, prefetch/waitstates); stubs and `unhandled instruction` counts; every gate in `scripts/check` + `scripts/verify` that cannot fail or is not in T0; stale or unverified PASS rows; `docs/codegen-pitfalls.md` known bug classes; and any accuracy claim in the docs with no measurement behind it. Stop only when discovery itself comes back empty **with the search shown** — and even then, open a new question rather than declaring the project finished. Never use "backlog is empty" as a reason to end a turn.
2. **Never end a turn with a promise.** A turn ends when no tool call is emitted, so "Next I will …", "Dispatching that now", or a status report followed by prose is an empty promise and the main way this project stalls. End every turn with a tool call **in flight** — a dispatch, a build, a test run, a commit. If you catch yourself writing a next step instead of doing it, do it in that same message.
3. **No permission-seeking.** The backlog lives in WORKPLAN.md, so "should I continue?" / "want me to pursue it?" is always answered already. Pick the highest-priority non-blocked item and run it.
4. **The only valid stops:** (a) a destructive or irreversible action needs the user's confirmation; (b) genuine ambiguity that changes *what* gets built — one short question, then continue. An empty backlog is **not** a valid stop (rule 1a): an empty `WORKPLAN.md` is a signal to run discovery, not to report completion.
5. **Resource budget:** at most 2 concurrent subagents; exactly 1 when applying a fix to shared code (PPU, DMA, memory, codegen dispatch) until that fix passes the canary gate; 2 for independent read-only investigations. No background command longer than 20 minutes — long sweeps run detached with a log file.
6. **Parallelism applies to investigation, not to application.** Independent read-only investigations run together; fixes to shared code apply one at a time (rule 26a).
7. **Dispatch is the default; inline is the exception (enforced).** Every non-trivial task starts as a subagent lane, dispatched BEFORE main-thread work: investigations → `@explorer`, bounded implementations → `@fixer`. Main-thread execution is allowed only for: (a) the single shared-code fix mid-canary (rules 5/26a), (b) control-plane acts — verifying a lane's diff, one read, one command, a commit, todowrite; (c) work whose full context is already in-thread AND needs ≤3 tool calls — state that justification in one line before starting. Every todo carries an owner tag (`[main]` or `[@explorer]`/`[@fixer]`); an untagged todo defaults to a lane. Enforcement is the turn-end gate: a `[main]` todo that consumed ≥4 tool calls in one turn is redispatched to a lane with its accumulated findings before the turn closes. Working serially through two independent pending items is a violation — ≥2 independent items must run as ≥2 concurrent lanes (within the rule 5 budget).

## Subagent Evidence Contract

1. **Every subagent returns raw evidence** — exact command, exit status, and the relevant output excerpt. A claim without a command is rejected and the result is re-run.
2. **Verify any cited file:line before acting on it** (rule 8c).
3. **A subagent that stops and reports instead of forcing a change is doing the right thing** — accept the report, and prefer it to a fix built on an unverified premise.
4b. **No `cd` in shell commands** (the 2026-12-11 user correction): a `cd <dir> && <cmd>` outside the project root triggers opencode's permission prompt and interrupts the user — the probe lanes' scratch-dir runs were the main source. Use the shell tool's `workdir` parameter or ABSOLUTE PATHS in the commands (`python3 /tmp/gbatopy/<lane>/script.py <args>` — no cd needed). Never a literal `cd` in the command string.

4a. **Verdict-first + phase-labels for probe deliverables** (the 2026-12-10 lesson: five probes died pre-report in one session; the data survived via the incremental discipline but one unlabeled capture misled the banking): every probe deliverable carries THE ANSWER AT THE TOP (updated at each step — a dying probe leaves the verdict, not just the data), and EVERY capture declares WHEN it was taken (the frame, the boot state, the run-log ordering) — the orchestrator verifies the phase label before banking; a capture whose timing label is unverified is not evidence. A probe whose scratch exceeds ~50MB total is FAILED regardless of findings (the rule-40 bound is an acceptance criterion, not advice).
4. **Post-lane re-measure (mandatory)** — after every fixer/implementation lane, the orchestrator re-runs the decisive artifact itself (the target ROM + the loudest control, ~2 bounded canaries) BEFORE reading the rest of the report. A report whose numbers contradict its own baseline (`14.2% = no regression from 28.12%`) or its own mechanism (`digits improved but pixel diff identical`) is disproof, not nuance — do not challenge the lane to re-verify; take the decisive measurement inline (rule 13.3's ≤4-call exception) and land or revert on that. Four self-contradictory reports in one session (2026-11-26/27) were caught only by this re-measure; a single challenge round has never outperformed the inline path (see retro 8.16/8.17).

## Zero Tolerance for Stubs

Applies to **generated Python output** and **runtime templates** in `crates/gbatopy-cli/assets/gba_runtime/` and `templates/`. See global §30.1 for the full rule. Markers: `pass`, `return 0`, `return None`, `NotImplementedError`, `TODO:`, empty bodies, `print()`-only functions.

## Ghidra Static Analysis Oracle

Ghidra is used as a static analysis oracle for cross-validating the transpiler's static analysis. See [docs/ghidra-reference.md](docs/ghidra-reference.md) for setup, helper scripts, and cross-validation workflow.
