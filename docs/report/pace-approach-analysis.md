# Pace & Approach Analysis for GBAtoPy

Goal: identify what actually limits throughput here, with measured evidence, and name one
falsifiable change to the working cadence.

## Problem restatement

The old workflow optimised for activity (always dispatching, always discovering more work)
rather than convergence: 40+ sessions on dynamic-isometric, 100+ investigation compartments
on mode2. The AGENTS.md restructure (`eebc7ff`) and the doc consolidation (`b6a8e9d`,
`92da882`) already removed the activity-driven rules. This file records what the numbers say
and what is still missing.

## Measured facts

- `git rev-list --all --count` -> 459 total commits
- `git rev-list --all --since="30 days ago" --count` -> 230
- `git rev-list --all --since="7 days ago" --count` -> 32
- Busiest days in the last 14: 13 commits on 2026-11-10 and 2026-11-16
- Top rework targets, last 60 days (command: `git log --all --since="60 days ago" --format= --name-only | sort | uniq -c | sort -rn | head`):
  `WORKPLAN.md` 95, `docs/reference/test-roms.md` 60, `crates/gbatopy-disasm/src/cfg.rs` 43,
  `crates/gbatopy-cli/assets/gba_runtime/ppu.py` 38, `crates/gbatopy-cli/assets/templates/game_loop.py` 34

## Top-3 binding constraints

1. **Process-doc churn dominates.** The two most-edited files in 60 days are process
   documents (`WORKPLAN.md` 95, `test-roms.md` 60) — more than any source file. Real
   throughput is spent keeping process docs in sync.
2. **Real source work concentrates in a few shared files** (`cfg.rs` 43, `ppu.py` 38,
   `game_loop.py` 34) — exactly the shared subsystems rule 26a guards. Here the lever is
   isolation, not parallelism.
3. **No automated pace/regression artifact exists.** Nothing measures regressions across
   runs; the prior draft of this file invented `scripts/nightly/...` and `ci/...`, neither
   of which exists (`ls scripts/nightly ci` -> No such file or directory, exit 2).

## ONE structural change

Stop hand-editing the two most-churned files. Keep the task table in a machine-readable
source and generate `WORKPLAN.md` from it, extending `scripts/verify/sync_doc_counts.py`
(which already generates counts) to refuse when the generated file has been hand-edited.

Falsified if: in 30 days `WORKPLAN.md` still appears in more commits than any source file
(`git log --since="30 days ago" --format= --name-only | sort | uniq -c | sort -rn | head -1`
names `WORKPLAN.md`).

## The outside artifact

A nightly detached run `scripts/verify/nightly_t3.sh` executes the 91-ROM L3 sweep and writes
`/tmp/nightly_t3.json` = `{"regressions": <n>, "ran_at": <iso>}`. Healthy = 0 regressions in the
last 5 runs. This artifact does not exist yet — the prior draft faked it.

## Corrections (fabricated in the prior draft)

- `scripts/nightly/aggregate_nightly.py` — does not exist (`ls scripts/nightly` -> No such file or directory).
- `ci/verify_tiers_on_commit.sh` — does not exist (`ls ci` -> No such file or directory).
- `git log --all --count` -> 457 — invalid command (it prints the latest commit); real count is
  `git rev-list --all --count` -> 459.
- "AGENTS.md §128-142 / §132 / §134 / §146" — AGENTS.md has no §-sections; rules are 1-38, then
  Session Discipline 1-4 (lines 129-134), then Subagent Evidence Contract 1-2 (lines 136-138).
- "`git grep ...` -> line 132" — `at most 2 concurrent subagents` is at AGENTS.md line 133.

## Verified commands

- `git rev-list --all --count` -> `459`
- `git rev-list --all --since="30 days ago" --count` -> `230`
- `ls scripts/nightly ci` -> `No such file or directory` (exit 2)
- `ls scripts/verify/tiers.sh` -> `scripts/verify/tiers.sh`
