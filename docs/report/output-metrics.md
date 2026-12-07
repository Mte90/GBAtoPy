# GBAtoPy Output Metrics — Generated Output Size and Shape

**Purpose:** Baseline snapshot of transpiled output characteristics for observability over time.

**Date:** 2026-12-02  
**Verification command:** `python3 scripts/verify/output_metrics.py`  
**ROM set:** stripes, mode2, dynamic-isometric (representative small set)

## Re-run Cadence

Re-run this report when codegen size/time changes materially — e.g. after the F671-pair lands.

```bash
python3 scripts/verify/output_metrics.py > docs/report/output-metrics.md
```

## Output Metrics Table

| ROM | Lines | Defs | Dispatch Entries | Largest Function | Fallback Count | Stubs |
|-----|-------|------|------------------|------------------|----------------|-------|
| stripes | 11,412 | 415 | 8 | _run_game_loop (548l) | 4 | 52 |
| mode2 | 13,112 | 548 | 141 | _run_game_loop (548l) | 4 | 52 |
| dynamic-isometric | 419,551 | 18,245 | 17,838 | func_080162B2_t (4823l) | 4 | 52 |

## Notes

- **This is a snapshot, not a target.** The numbers document the current output contract; they are for observability and drift detection, not performance goals.
- **Not wired into T0.** This is a reporting tool, not a gate. Do not mistake it for a verification check.
- **Stub count baseline:** 50 stub markers per ROM (from runtime templates, consistent across all ROMs).
- **Dispatch entries:** Count of opcode handler entries in `dispatch_table_arm` and `dispatch_table_thumb` dictionaries.
- **Fallback count:** Static proxy — counts `_interp_fallback` occurrences (function definition + call sites) in the transpiled output. This measures the share of instructions routed through the fallback interpreter path vs the fast-path dispatch table. Current value: 4 per ROM (1 definition + 3 call sites).

## How to Update

Run the metrics script to regenerate:

```bash
python3 scripts/verify/output_metrics.py
```

The script outputs to `/tmp/gbatopy/o23/metrics.txt` and prints a table to stdout. The Fallback Count column now shows the static proxy measurement (see Notes below).

## Adjacent Field: Observability vs Gating

This metric is **documentation**, not a gate. It cannot fail the build by design — the generated output size and shape are informational, not correctness criteria. A future session should not mistake this for a check like `check_standalone.py` or `generated_compile.py`.

## Raw Data

Full raw output is available at `/tmp/gbatopy/o23/metrics.txt` (transient — regenerate as needed).
