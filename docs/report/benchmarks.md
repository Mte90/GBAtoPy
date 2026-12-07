# GBAtoPy Performance Benchmarks

## Baseline Snapshot (2026-12-02)

**Purpose:** Record transpile and runtime performance baseline for regression detection.

**Re-run this report:**
```bash
python3 scripts/verify/bench.py --runs 3 > docs/report/benchmarks.md
```
Re-run when codegen size/time changes materially — e.g. after the F671-pair lands.

**Important:** These are **snapshot** values. Run-to-run variance is expected and must be understood before treating a delta as a regression. See "Variance Measurement" below.

---

## Machine Context (Baseline: 2026-11-20)

| Field | Value |
|-------|-------|
| **Date** | 2026-11-20 |
| **Hostname** | dev001-regolo |
| **Platform** | Linux-7.0.0-43-generic-x86_64-with-glibc2.43 |
| **CPU** | Intel Xeon Processor (Icelake) |
| **Memory** | 15474 MB (~15 GB) |
| **Python** | 3.14.4 |

*Machine info is captured automatically by `scripts/verify/bench.py` — run the benchmark to see current values.*

---

## Benchmark Command

```bash
python3 scripts/verify/bench.py
```

For JSON output (machine-readable):
```bash
python3 scripts/verify/bench.py --json
```

For more runs (better variance estimate):
```bash
python3 scripts/verify/bench.py --runs 5
```

---

## Baseline Results (2026-11-20)

**Measured with:** `python3 scripts/verify/bench.py --runs 3`

| ROM | Transpile (s) | Runtime (s) | Lines |
|-----|---------------|-------------|-------|
| stripes | 0.006 | 2.315 | 11,412 |
| mode2 | 0.008 | 12.018 | 13,112 |
| dynamic-isometric | 0.520 | 7.837 | 419,551 |
| the-purple-night | 1.676 | 15.839 | 984,374 |

**Total benchmark time:** ~392s (6.5 min) for 4 ROMs × 3 runs each.

### Variance Analysis (stripes, 3 runs)

**Transpile variance:**
- min=0.005s, max=0.006s, median=0.006s
- Range: 0.001s (16.7% of median)

**Runtime variance:**
- min=2.293s, max=2.401s, median=2.315s
- Range: 0.108s (4.7% of median)

**Interpretation:** Runtime has ~5% natural variance. A delta <5% is likely noise. Use the median as baseline, not min or max.

**Deltas vs 2026-11-20 snapshot:**
- stripes: runtime 50.417s → 2.315s (⬇️ 95.4% — runtime path changed significantly)
- mode2: runtime 48.644s → 12.018s (⬇️ 75.3% — runtime path changed significantly)
- dynamic-isometric: runtime 8.471s → 7.837s (⬇️ 7.5% — minor improvement)
- the-purple-night: runtime 19.202s → 15.839s (⬇️ 17.5% — improvement)
- Line counts increased slightly across all ROMs (codegen growth)

---

## Variance Measurement

**Why measure variance?** A benchmark without a noise floor invites chasing noise as regression. If transpile time varies by ±0.5s naturally, a 0.3s delta is not evidence of regression.

**How to measure:** Run one ROM ≥5 times and report min/max/median:

```bash
python3 scripts/verify/bench.py --rom stripes --runs 5
```

The benchmark script automatically prints variance analysis for the first ROM:

```
VARIANCE ANALYSIS (first ROM, 5 runs):
------------------------------------------------------------
Transpile times: min=1.234s, max=1.456s, median=1.345s
  Range: 0.222s (16.5% of median)
Runtime times:   min=2.345s, max=2.567s, median=2.456s
  Range: 0.222s (9.0% of median)

NOTE: A delta smaller than the observed variance is likely noise.
      Use the median as the baseline, not min or max.
------------------------------------------------------------
```

**Interpretation:**
- If variance is ±10% and you see a 5% delta → likely noise
- If variance is ±10% and you see a 50% delta → likely regression
- Document the variance range so future readers know what's "normal"

---

## Usage Notes

### Reporting, Not Gating

This benchmark is **reporting-only**. It does NOT:
- Block commits
- Fail CI
- Gate merges

Use `scripts/verify/tiers.sh` for actual verification gates (T0/T1/T2/T3).

### Scratch Location

All temporary files go to `/tmp/gbatopy/o25/` per AGENTS.md resource rules. Clean after use:

```bash
rm -rf /tmp/gbatopy/o25/
```

### JSON Output for Diffing

For automated comparison across runs:

```bash
python3 scripts/verify/bench.py --json > /tmp/bench_$(date +%Y%m%d).json
```

Then diff two runs:
```bash
diff /tmp/bench_20261120.json /tmp/bench_20261121.json
```

Or use `jq` for structured comparison:
```bash
jq '.roms[] | {name, transpile: .transpile.median, runtime: .runtime.median}' file.json
```

---

## When to Re-Benchmark

Re-run the baseline when:
1. Changing codegen (Rust → Python output)
2. Modifying runtime (`.py` assets in `crates/gbatopy-cli/assets/gba_runtime/`)
3. Updating dependencies (numpy, pygame)
4. Noticing slower T0/T3 times in CI

---

## Historical Notes

- **2026-12-02:** Baseline refreshed. T0 runs in ~20s. L3 suite: 91 PASS / 0 FAIL / 0 INCONCLUSIVE. Runtime path significantly optimized (stripes/mode2 runtime dropped from ~50s to ~2-12s).

---

## Related Documentation

- [RUNBOOK.md](../../RUNBOOK.md) — Build, test, verify commands
- [scripts/verify/tiers.sh](../../scripts/verify/tiers.sh) — Verification tiers (T0/T1/T2/T3)
- [scripts/verify/bench.py](../../scripts/verify/bench.py) — Benchmark script source
