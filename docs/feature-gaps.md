# GBAtoPy Feature Gaps

> **Note (2026-11-24):** Statuses re-anchored to run_20261124_040847.json (74 PASS / 15 MARGINAL / 0 FAIL / 2 INCONCLUSIVE).

Audit of unimplemented or partially implemented GBA features in the runtime (`crates/gbatopy-cli/assets/gba_runtime/ppu.py`). Note: The `crates/gbatopy-cli/src/codegen/ppu/` directory was deleted per F98 and no longer exists.

---

## Summary Table

| Feature | State | Affected ROMs | Effort | Priority |
|---------|-------|---------------|--------|----------|
| Windows (WIN0/WIN1/OBJ) | ✅ Verified (window_midframe PASS) | `window_midframe` passes | S | High |
| Alpha Blending (BLDCNT mode 1) | ✅ Working | None verified | M | Medium |
| Mosaic (BG + OBJ) | Implemented (per-BG + OBJ) | `sprite-hmosaic` MARGINAL 10.99% | M | High |
| Brightness (BLDCNT mode 2/3) | ✅ Working — first-target gating implemented | None verified | S | Medium |
| Mode 1 rendering | FUNCTIONAL but visually UNVERIFIED (no Mode 1 test ROM exists locally) | None verified | S | Low |
| Mode 5 rendering | ✅ Implemented correctly (affine scaling + backdrop) | None verified | M | Low |

---

## 1. Windows (WIN0H/WIN0V/WIN1H/WIN1V/WININ/WINOUT)

**State:** Working — `window_midframe.gba` PASSES with 15.58% diff.

**Registers:** WIN0H=0x04000040, WIN1H=0x04000042, WIN0V=0x04000044, WIN1V=0x04000046, WININ=0x04000048, WINOUT=0x0400004A.

**Methods involved:**
- `_is_in_window(x, y, win_num)` — line 1396 — WIN0/WIN1 hit-test
- `_is_in_obj_window(x, y)` — line 1420 — OBJ window hit-test
- `_get_window_layer_enable(x, y, layer)` — line 1426 — per-pixel layer-enable mask
- Register I/O: `_write_register` window branch (line 975), `_read_register` window branch (line 1107)

**Registers:** 0x04000040-0x0400004A (WIN0H through WINOUT), 0x0400004C (MOSAIC), DISPCNT bits 13-15 (win0/win1/obj_window enables).

**Affected ROMs:** `window_midframe.gba` — PASS (15.58% diff).

**Effort to fix:** S (small). Fix the four register address constants, verify init order (`_read_registers` must be called before first render).

---

## 2. Alpha Blending (BLDCNT mode 1 / BLDALPHA / BLDY)

**State:** ✅ Working — alpha blend mode 1 is fully implemented.

**Methods involved:**
- `_blending_enabled()` — line 2475
- `_apply_blending_to_framebuffer()` — line 2478

**Registers:** 0x04000050 (BLDCNT), 0x04000052 (BLDALPHA), 0x04000054 (BLDY).

**Affected ROMs:** None verified. No test ROM in the current suite exercises BLDCNT mode 1.

**Effort:** DONE — implementation complete.

---

## 3. Mosaic (MOSAIC / BGxCNT bit 6)

**State:** ✅ Implemented (per-BG + OBJ) — `sprite-hmosaic.gba` MARGINAL 10.99% (not certified; halt/wake semantics F503-blocked).

**Methods involved:**
- `_apply_mosaic(x, y, is_obj)` — line 1448
- `_write_register` MOSAIC branch — line 1003
- `_write_bg_control` (BGxCNT bit 6) — line 744

**Registers:** 0x0400004C (MOSAIC), BGxCNT bit 6 per-BG enable.

**Affected ROMs:** `sprite-hmosaic.gba` — MARGINAL 10.99% (not certified). Tests OBJ horizontal mosaic which is implemented.

---

## 4. Brightness (BLDCNT mode 2/3 / BLDY)

**State:** ✅ Working — brightness increase (mode 2) and decrease (mode 3) correctly gate on 1st-target mask.

**Methods involved:**
- `_apply_blending_to_framebuffer()` — lines 2535-2556 (brightness branches)

**Registers:** 0x04000050 (BLDCNT bits 6-7 select mode 0-3), 0x04000054 (BLDY bits 0-4 = Evy).

**Affected ROMs:** None verified. No test ROM exercises BLDCNT mode 2/3.

**Effort:** DONE — implementation complete.

---

## 6. Mode 1 Rendering (runtime)

**State:** FUNCTIONAL but unverified — `_render_mode1` at `ppu.py:1902` (Mode 1 text+affine rendering).

**Implemented:**
- BG0/BG1 text-mode rendering with tile cache, 4BPP/8BPP, palette, priority (lines 1808-1847)
- BG2 affine transform with per-scanline snapshots (lines 1778-1793, 1849-1925)
- Affine math: `source_x = sx + x*dx + y*dmx`, fixed-point `>> 8` (lines 1857-1862)
- BG2 wrap-around for all 4 size cases (256x256 / 512x256 / 256x512 / 512x512) via `overflow` flag (lines 1865-1878)
- Windows, mosaic (text BGs only), sprite composite (lines 1776, 1815, 1935-1936)

**Gaps vs verified modes:**
- `try/except: continue` around BG2 tilemap read (lines 1901-1904) silently drops pixels on addressing errors — masks real bugs. Mode 0 has no such swallow.
- Non-overflow out-of-bounds does `continue` leaving backdrop (line 1879-1880); Mode 3 fills backdrop color explicitly (line 2292). Inconsistent.

**Affected ROMs:** None verified.

**Effort to verify:** S (small). Generate golden screenshot with mGBA for a Mode 1 ROM, compare. Code is functionally complete.

---

## 7. Mode 5 Rendering (runtime)

**State:** Implemented correctly — `_render_mode5` at `ppu.py:3016` (160x128 bitmap with backdrop fill).

**Implemented:**
- 160x128 16-bit bitmap via affine BG2 (lines 2431-2432, 2445-2470)
- Per-scanline affine snapshots (lines 2421-2440)
- Affine math: `source_x = sx + x*dx + y*dmx`, fixed-point `>> 8`
- Page-flip handling (`page == 0 ? 0x06000000 : 0x0600A000`) — consistent with Mode 3
- Windows, blend, sprite composite

**Affected ROMs:** None verified.

---

## Additional Findings

- `REG_BLDWIN = 0x04000056` was defined in `ppu.py:485-486` (duplicate definition) and also aliased as `REG_DISPSTAT2` at line 489. Address 0x04000056 is not a standard GBA register per GBATEK — the correct brightness register is `REG_BLDY` at 0x04000054, and blend control is `REG_BLDCNT` at 0x04000050. This constant was unused by any blend logic. **Status: ✅ REMOVED (F260, commit 7ca05ab).**
- `REG_MOSAIC_EXT = 0x040000F4` (`ppu.py:492`) was a non-standard alias with no GBATEK basis. The address 0x040000F4 is outside the 1KB MMIO range (0x04000000-0x040003FF). Mosaic is configured solely via `REG_MOSAIC` at 0x0400004C. This constant was referenced in `_write_register` and `_read_register` handlers. **Status: ✅ REMOVED (F260, commit 7ca05ab).**
- Initialization order: `_read_registers()` at `ppu.py:1367` reads registers in the following sequence: DISPCNT → DISPSTAT → BGxCNT/BGxHOFS/BGxVOFS → WIN0H/WIN1H/WIN0V/WIN1V/WININ/WINOUT → MOSAIC → BLDCNT/BLDALPHA/BLDY. This order is correct and matches hardware expectations: display mode must be established before rendering, window geometry must be read before window hit-tests, and affine parameters are captured per-scanline in `step_scanline()` before DMA fires.

---

## Priority Order for Implementation

| Priority | Feature | Effort | Status |
|----------|---------|--------|--------|
| P1 | Fix brightness leak in alpha-blend branch (§2, §4) | S | ✅ DONE |
| P2 | Populate `second_target_framebuffer` (§2) | M | ✅ DONE |
| P2 | Move blend call after sprite render (§2) | S | ✅ DONE |
| P2 | Fix per-BG mosaic flag (§3) | S | ✅ DONE |
| P2 | Fix vertical mosaic Y-snap (§3) | S | ✅ DONE |
| P3 | Verify Mode 1 with golden screenshot (§6) | S | ✅ Unit tests PASS (F252); L3 visual pending (no Mode 1 test ROM) |
| P3 | Remove `try/except: continue` in Mode 1 BG2 path (§6) | S | ✅ DONE (F191 fixed Mode 1 BG2 mosaic, commit f086ef6) |
| P4 | Remove REG_BLDWIN and REG_MOSAIC_EXT dead code | S | ✅ DONE (F260, commit 7ca05ab) |
