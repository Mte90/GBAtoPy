# F420-GapB: IWRAM Alias Table Design

## Problem

The CFG builder in `crates/gbatopy-disasm/src/cfg.rs` uses BFS reachability from the ROM entry point to discover transpile-able code. It only reads ROM bytes. When a game self-relocates (copies code from ROM to IWRAM at runtime, then BX to the IWRAM copy), the CFG builder cannot trace the copy or decode the IWRAM-resident code.

**Affected ROMs:** mode2 (IWRAM-resident init code), dynamic-isometric (IWRAM-resident state machine).

## Design

### IWRAM Alias Table

The CFG builder maintains an alias table mapping IWRAM addresses to their ROM source. When it encounters a code-copy sequence (e.g., `LDR r0, [src]` / `STR r0, [dst]` loop, or `CpuFastSet`/`CpuSet` SWI with IWRAM destination), it records the mapping:

```
IWRAM 0x03000000 → ROM 0x080004B4 (length 0x200)
```

When the BFS encounters a `BX Rm` where Rm points to IWRAM (0x03000000-0x03007FFF), it resolves the alias, fetches bytes from the ROM source, and continues BFS from there.

### Implementation (estimated ~50-70 lines in cfg.rs)

1. **Detect code-copy sequences:** Scan for patterns that copy data to IWRAM:
   - `CpuFastSet`/`CpuSet` SWI with `r1` (dest) in IWRAM range
   - Manual word-copy loops with `STR` to IWRAM destination

2. **Build alias table:** Record `{iwram_addr: rom_addr, length}` pairs.

3. **Resolve IWRAM BX targets:** When BFS encounters `BX Rm` and Rm is in IWRAM range:
   - Look up alias table for the IWRAM address
   - Fetch bytes from the ROM source address
   - Add the ROM source address to the BFS queue
   - Continue disassembly from the ROM source

4. **Decode IWRAM-resident code:** The CFG builder decodes instructions from the ROM source (aliased to IWRAM) using the same ARM/Thumb disassembler.

### Risk Assessment

- **Low risk:** The alias table is additive — it only adds new code to the BFS queue, never removes existing code. If a game doesn't self-relocate, the table stays empty and behavior is unchanged.
- **Complexity:** Medium-high. The code-copy detection needs to handle multiple patterns (SWI-based, manual loops). The alias table needs to handle overlapping copies and partial copies.
- **Testing:** Verify on mode2.gba (IWRAM copy loop at 0x080001A4) and dynamic-isometric.gba (IWRAM-resident state machine).

### Alternative Approaches Considered

1. **Runtime tracing:** Instead of static analysis, trace the game at runtime to discover IWRAM-resident code. Rejected — breaks the "standalone Python output" requirement (can't trace at transpile time without running the ROM).

2. **Conservative transpilation:** Transpile ALL IWRAM addresses as potential code entry points. Rejected — too noisy, produces large output with dead code.

3. **Hybrid:** Use the fallback interpreter for IWRAM-resident code (current behavior). Rejected — this is what's failing now. The fallback interpreter is correct but slow, and the fast-path codegen can't reach the IWRAM code.

## Next Steps

1. Implement the IWRAM alias table in `cfg.rs`
2. Verify on mode2.gba: IWRAM-resident init code should be reached by BFS
3. Verify on dynamic-isometric.gba: IWRAM-resident state machine should be reached
4. Run T2 mini-suite to check for regressions
5. Run T3 full sweep if T2 passes
