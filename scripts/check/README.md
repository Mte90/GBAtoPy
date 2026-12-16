# GBAtoPy Check Scripts

This directory contains verification gates and self-test utilities for the GBAtoPy transpiler.

## Scripts Overview

### alias_dict_diff.sh
**Purpose:** Detect drift in `iwram_alias` dicts between transpiled ROMs.

**Rationale (retro 8.23):** The `iwram_alias` dict is an unmonitored surface — codegen changes can seed wrong sources or silently revert corrections. Render-based sentinels are blind to wrong seeds that still render identically. This gate makes dict-level drift VISIBLE and FAILING.

**Usage:**
```bash
# Compare two transpiled ROM files
./scripts/check/alias_dict_diff.sh --baseline /tmp/rom1.py --candidate /tmp/rom2.py

# Compare directories of transpiled ROMs
./scripts/check/alias_dict_diff.sh --baseline /tmp/dir1 --candidate /tmp/dir2
```

**Exit codes:**
- 0 — dicts are identical
- 1 — drift detected (prints drift table)
- 2 — usage error

### config_files_exist.sh
**Purpose:** Verify that test config entries match existing ROM files and allowlist.

### current_sweep.py
**Purpose:** Verify the doc's most-referenced run hash exists in test-reports/.

### doc-sync.sh
**Purpose:** Ensure code changes are accompanied by doc updates.

### docs_paths.sh
**Purpose:** Detect phantom paths in documentation (paths that don't resolve).

### generated_compile.py
**Purpose:** Verify transpiled Python has no syntax errors.

### goldens_ok.sh
**Purpose:** Validate golden screenshots are structurally correct 240×160 PNGs (not mGBA segfault artifacts).

### marginal_growth.sh
**Purpose:** Detect quality debt growth (MARGINAL count exceeding baseline).

### no-debug-probes.sh
**Purpose:** Detect stray `print(f"PC={...}")` probes in source.

### no-skip.sh
**Purpose:** Enforce ZERO-SKIP policy — every ROM must PASS or FAIL, never SKIP.

### runtime_duplicates.py
**Purpose:** Detect new duplicate function definitions in runtime code.

### status_detail_audit.py
**Purpose:** Verify LATEST report's Status: matches detail (F649 class — prevent liar rows).

### stub_metric.py
**Purpose:** Measure stub marker count in generated output.

### sweep_age.sh
**Purpose:** Verify the last full L3 sweep is recent enough.

### verify_pass_counts.py
**Purpose:** Verify doc summary counts match the latest sweep JSON.

### wp_row_insert.py
**Purpose:** Insert WORKPLAN.md rows with proper formatting validation.

## Self-Test

Run `gates_selftest.sh` to verify all gates work correctly with negative fixtures:

```bash
./scripts/check/gates_selftest.sh
```

Expected: All cases pass (currently 37/37).
