# GBAtoPy Output Metrics — Generated Output Size and Shape

**Purpose:** Baseline snapshot of transpiled output characteristics for observability over time.

**Date:** 2026-11-20  
**Verification command:** `python3 scripts/verify/output_metrics.py`  
**ROM set:** stripes, mode2, dynamic-isometric (representative small set)

## Output Metrics Table

| ROM | Lines | Defs | Dispatch Entries | Largest Function | Fallback Count | Stubs |
|-----|-------|------|------------------|------------------|----------------|-------|
| stripes | 10,844 | 402 | 5 | run_with_pygame (311l) | 0 | 50 |
| mode2 | 12,420 | 537 | 140 | run_with_pygame (311l) | 0 | 50 |
| dynamic-isometric | 401,192 | 18,235 | 17,838 | func_080162B2_t (4822l) | 0 | 50 |

## Notes

- **This is a snapshot, not a target.** The numbers document the current output contract; they are for observability and drift detection, not performance goals.
- **Not wired into T0.** This is a reporting tool, not a gate. Do not mistake it for a verification check.
- **Stub count baseline:** 50 stub markers per ROM (from runtime templates, consistent across all ROMs).
- **Dispatch entries:** Count of opcode handler entries in `dispatch_table_arm` and `dispatch_table_thumb` dictionaries.
- **Fallback count:** Currently 0 — the heuristic for counting instructions routed through the fallback interpreter path is not yet implemented.

## How to Update

Run the metrics script to regenerate:

```bash
python3 scripts/verify/output_metrics.py
```

The script outputs to `/tmp/gbatopy/o23/metrics.txt` and prints a table to stdout.

## Adjacent Field: Observability vs Gating

This metric is **documentation**, not a gate. It cannot fail the build by design — the generated output size and shape are informational, not correctness criteria. A future session should not mistake this for a check like `check_standalone.py` or `generated_compile.py`.

## Raw Data

Full raw output is available at `/tmp/gbatopy/o23/metrics.txt` (transient — regenerate as needed).
