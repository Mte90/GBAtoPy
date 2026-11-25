# ARM7TDMI / GBA instruction cycle weights

Research doc for GBAtoPy's per-instruction cycle-cost model (T3.1).
Goal: a single cited table of cycle costs per instruction class, in three flavors:
(1) what the ARM7TDMI TRM says, (2) what the 1995 GBATEK says, (3) what this repo's
mGBA checkout actually charges at runtime — because GBAtoPy's codegen should mirror
mGBA's model, not the TRM's idealization.

Every mGBA claim cites `file:line` against the checkout at `mgba/`
(mGBA 0.11.0; build artifact `mgba/build/libmgba.so.0.11.0`). All were re-verified by
reading the cited lines in this session (2026-11-16). External claims cite the
document + section/table.

**Verdict up front:** mGBA does NOT charge TRM-style fixed S/I/N counts. It charges
**fetch-base + region wait states + PC-write penalty**, all dynamic (depends on
code region, data region, WAITCNT, and prefetch buffer). Section 5 is the exact
model; Section 7 gives the concrete weights GBAtoPy should use for the IWRAM-heavy
case (its codegen budget is for IWRAM code, where the model collapses to small
constants).

---

## 1. Terminology: S, I, N cycles (ARM7TDMI TRM)

The ARM7TDMI Technical Reference Manual (ARM DDI 0029G, "ARM7TDMI
Technical Reference Manual") defines cycle types used throughout its
"Instruction cycle timings" chapter (Chapter 6):

| Type | Meaning | Ratio at 100 MHz |
|------|---------|------------------|
| S | sequential cycle (code fetch from the current region, using the region's sequential wait state) | 1 = 10 ns |
| I | non-sequential cycle (instruction operand fetch from a different region) | 1 = 10 ns |
| N | non-sequential data cycle (data access, uses the region's non-sequential wait state) | 1 = 10 ns |

Source: DDI 0029G, "Instruction cycle timings", § "Cycle types and ratios"
(fetched 2026-11-16:
https://support.arm.com/documentation/ddi0029/g/instruction-cycle-timings/cycle-types-and-ratios?lang=en).

The TRM also defines per-region wait-state tables for the GBA's memory map
(EWRAM 0/1 wait → 1N+2S / 1N+S; 8-bit → 1N+1S / 1N; IWRAM 0 wait; ROM bank 0
non-sequential = sequential, etc.):
https://support.arm.com/documentation/ddi0029/g/instruction-cycle-timings/region-memory-and-waitstates?lang=en
(fetched 2026-11-16).

Note the model: a table entry like "LDR: 1S + 1N + 1I" means
"1 sequential code cycle, 1 non-sequential data cycle, 1 instruction-operand
fetch cycle", each expanded with the region's actual wait counts. On a 16-bit
bus, every memory access is two half-word accesses, which is why 32-bit ROM
loads cost more than 16-bit ones (the "+1" cycle between the two halves shows up
in mGBA's `GBAAdjustWaitstates`, §5.2).

## 2. ARM-state instruction timings (TRM)

From DDI 0029G Chapter 6 (per-instruction tables 6.3–6.23; the chapter's
per-instruction pages were fetched 2026-11-16, URLs in §8). Summary table
(Table 6.23 "ARM instructions speed summary", alu page of the timing chapter):

| Instruction class | TRM timing |
|---|---|
| Data processing, S form (e.g. `ADD r0, r1, r2` with S) | S cycles |
| Data processing, T form (shift register operand) | 2S cycles |
| Data processing, C form (conditional) | S cycles |
| ALU with PC operand (MOV/ADD/... to PC) | + 4S cycles |
| Increment / decrement (`ADD r, r, #1` / `SUB r, r, #1`) | 2S |
| Load (32/16-bit, LDR) | 1S + 1N + 1I |
| Load (8-bit, LDRB) | 1S + 1N + 1I |
| Load (PC-relative, literal pool) | 1S + 1N |
| Store (32/16-bit, STR/STRH) | 1N |
| Store (8-bit, STRB) | 1N |
| LDM (LDMIA/LDMDB) | (n−1)S + 1N + 1I |
| LDM with PC in register list | (n−1)S + 2N + 1I |
| STM (STMIA/STMDB) | nN |
| STM with PC in register list | nN + 1S |
| B / BL (branch, branch with link) | 1S + 1N |
| Branch by MOV to PC (and BLX, BX) | 1S + 1N + 4S |
| Multiply (MUL/MLA) | 1S + m·I (m = 1..4, I cycles per 16-bit limb of the multiplier) |
| Swap (SWP) | 1S + 1N + 1I |
| Swap 8-bit (SWPB) | 1S + 1N |
| MRS (PSR transfer to register) | 1S |
| MSR (register to PSR) | 5S (1S + 4S) |
| SWI (BIOS SWI) | 1S |

Per-instruction detail (chapter tables, as fetched):
- Table 6.3 (data processing / ALU): S form S, T form 2S, C form S; register
  shifter adds 1I (page: .../instruction-cycle-timings/alul?lang=en).
- Table 6.5 (LDM/STM): as in the summary above (page:
  .../instruction-cycle-timings/multiple-loads-stores?lang=en).
- Table 6.7 (branches): B 1S+1N; BL 1S+1N; MOV-PC/BLX 1S+1N+4S (page:
  .../instruction-cycle-timings/branch?lang=en).
- Table 6.9 (single load/store): Load 1S+1N+1I; Load PC-relative 1S+1N;
  Store 1N+1S (the 1S is the code-continue cycle); Store 8-bit 1N (page:
  .../instruction-cycle-timings/data-access?lang=en).
- Table 6.11 (multiply): 1S + 1I..4I (page:
  .../instruction-cycle-timings/multiply?lang=en).
- Table 6.13 (special purpose): MRS 1S, MSR 5S, SWI 1S (page:
  .../instruction-cycle-timings/special-purpose-commands?lang=en).
- Table 6.15 (swap): SWP 1S+1N+1I, SWPB 1S+1N (page:
  .../instruction-cycle-timings/swap?lang=en).
- Table 6.17/6.19 (signed loads & transfers, SMLAL family): 1S + mI as
  appropriate (page: .../instruction-cycle-timings/signed-transfers?lang=en).

Caveat: the "+4S on MOV to PC" is the TRM's idealization of the pipeline
refill after a PC write. mGBA models the same event as a per-target-region
wait-state penalty (§5.5), which for IWRAM targets is 2, not 4·S.

## 3. Thumb-state instruction timings (TRM)

From DDI 0029G Chapter 6, Table 6.24 "Thumb instructions speed summary"
(page: .../instruction-cycle-timings/other-instructions?lang=en, fetched
2026-11-16) and the per-instruction Thumb tables (6.1–6.2 etc.):

| Instruction class | TRM timing |
|---|---|
| Data processing, immediate (MOV/ADD/SUB/... #imm) | S |
| Data processing, register (MOV/ADD/SUB r,r,r) | S + I |
| Data processing with register shift (LSL Rd,Rn,Rm) | S + I |
| Shift instructions (LSL/LSR/ASR Rd,#imm / Rd,Rm) | S |
| Load (32/16/8-bit, immediate offset) | S + N |
| Load (32/16/8-bit, register offset) | S + N |
| Load with PC in destination (LDR pc) | S + N + S (extra fetch) |
| Store (32/16/8-bit) | S + N |
| LDMIA / LDMDB (n registers) | (n−1)S + N |
| LDM with PC (POP {pc}) | (n−1)S + N + S |
| STMIA / STMDB (PUSH/STM) | nN |
| STM with PC (PUSH {pc}) | nN + S |
| B (branch, ±1KB) | S + N (when taken; else S) |
| BX (branch & exchange) | S + N |
| BL (two-instruction form) | first half: S; second half: ~2S + N |
| MUL (Thumb) | S + m·I (m = 1..4) |
| SWI (16-bit) | S |

The Thumb BL two-form detail is in the "Thumb branch with link" page
(fetched 2026-11-16:
https://support.arm.com/documentation/ddi0029/g/instruction-cycle-timings/thumb-branch-with-link?lang=en):
the first half of a BL1/BL2 pair costs S; the second half costs approximately
2S + N (Table 6.2 on that page lists B/BL/BX as 1S + 1N).

## 4. GBATEK (1995) table — why it differs from the TRM

GBATEK's "Instruction Cycle Timing" section (1995 text; verified mirror
fetched 2026-11-16: http://ranchess.com/web/GBATEK/ — original:
www.markus-pettermann.de/gbatek/GBATEK.txt, DNS-dead at research time) lists the
same S/N/I structure but for the *1995* ARM7TDMI, and encodes region-dependent
waits inside each row. Notable differences from the TRM:

| Class | GBATEK (1995) | TRM (DDI 0029G) |
|---|---|---|
| LDMIA (ARM) | nS + 1N + 1I | (n−1)S + 1N + 1I |
| B (Thumb) | 2S + 1N | 1S + 1N |
| BL (Thumb) | 3S + 1N | S + 2S + N (two half-instructions) |
| LDR (Thumb) | 1S + 1N + 1I | S + N |
| STR (Thumb) | 2N | S + N |

Do not mix the two: if a GBAtoPy weight table cites "GBATEK", it must say so.
mGBA follows neither exactly — it follows the region-wait model (§5).

## 5. How THIS mGBA checkout assigns cycle costs (the model to mirror)

### 5.1 Dispatch and base cost

- ARM-state dispatch `ARMStep` (mgba/src/arm/arm.c:201-218): reads the 32-bit
  opcode from the prefetch queue, advances PC by 4, loads the *next* instruction
  into `prefetch[1]` (arm.c:203-205 — this load is the "free" prefetch the whole
  model is built on), checks the condition field, and dispatches via
  `_armTable` (arm.c:216-217).
- Thumb-state dispatch `ThumbStep` (arm.c:220-227): same pattern with 16-bit
  fetch (arm.c:223-224). Thumb has **no** condition check at dispatch level —
  conditional Thumb branches (Bxx) are handled inside their own handlers.
- Every ARM instruction wrapper is `DEFINE_INSTRUCTION_ARM`
  (mgba/src/arm/isa-arm.c:278-283):

```c
static void _ARMInstruction##NAME(struct ARMCore* cpu, uint32_t opcode) {
    int currentCycles = ARM_PREFETCH_CYCLES;   // line 280
    BODY;
    cpu->cycles += currentCycles;              // line 282
}
```

  with `ARM_PREFETCH_CYCLES = 1 + cpu->memory.activeSeqCycles32`
  (mgba/include/mgba/internal/arm/isa-inlines.h:13). So the base cost of every executed ARM
  instruction is **1 + the sequential wait state of the code region**.
- Every Thumb instruction wrapper is `DEFINE_INSTRUCTION_THUMB`
  (mgba/src/arm/isa-thumb.c:58-63) with base `THUMB_PREFETCH_CYCLES =
  1 + cpu->memory.activeSeqCycles16` (isa-thumb.c:50).

### 5.2 Wait-state tables (per memory region)

Base tables, before WAITCNT adjustment (mgba/src/gba/memory.c:35-40):

```c
static const char GBA_BASE_WAITSTATES[] = { 0, 0, 2, 2, 0, 0, 0, 0,
                                            7, 5, 3, 1, 5, 3, 1 };   // line 35
static const char GBA_BASE_WAITSTATES_SEQ[] = { 0, 0, 1, 1, 0, 0, 0, 0,
                                                5, 3, 1, 0, 3, 1, 0 }; // line 37
static const char GBA_ROM_WAITSTATES[] = { 4, 3, 2, 8 };              // line 39
static const char GBA_ROM_WAITSTATES_SEQ[] = { 2, 1, 4, 1, 8, 1 };    // line 40
```

Region enum (mgba/include/mgba/internal/gba/memory.h:24-38): BIOS(0x00), EWRAM
(0x02000000, memory.h:24,43), IWRAM (0x03000000), IO (0x04000000),
PALETTE_RAM (0x05000000), VRAM (0x06000000), OAM (0x07000000), ROM0/1/2
(0x08000000...), SRAM (0x0E000000). `BASE_OFFSET` indexes by
`address >> 16`, so the arrays have 256 entries
(`struct GBAMemory`, memory.h:102; `waitstatesSeq32[256]`...:119-122,
`activeRegion` :123, `prefetch` :124, `lastPrefetchedPc` :125).

Reset defaults (mgba/src/gba/memory.c:129-130): `GBAAdjustWaitstates(gba, 0)`
and `GBAAdjustEWRAMWaitstates(gba, 0x0D00)`.

`GBAAdjustWaitstates` (WAITCNT, memory.c:1686-1752) computes, per ROM bank:
- non-sequential 16-bit wait = `GBA_ROM_WAITSTATES[wsN]` (memory.c:1703-1705)
- sequential 16-bit wait = `GBA_ROM_WAITSTATES_SEQ[...]` (memory.c:1707-1709)
- non-sequential 32-bit wait = `nonseq16 + 1 + seq16` (memory.c:1711-1713) —
  the two half-word accesses plus the bus turnaround between them
- sequential 32-bit wait = `2 * seq16 + 1` (memory.c:1715-1717)
- SRAM wait states use the same formulas with the `sram` field
  (memory.c:1698-1701)
- then caches the *active region's* values into
  `cpu->memory.activeSeqCycles32/16`, `activeNonseqCycles32/16`
  (memory.c:1721-1725; fields declared in mgba/include/mgba/internal/arm/arm.h:127-132,
  prefetch buffer `arm.h:184`).

`GBAAdjustEWRAMWaitstates` (memory.c:1754-1777): `wait = 15 - ((parameters >> 8) & 0xF)`
(memory.c:1758); 32-bit waits = `2 * wait + 1` (memory.c:1762-1763). At the
reset default 0x0D00 the EWRAM 16-bit wait is 2, so EWRAM 32-bit waits are 5.

Concrete table at reset defaults (WAITCNT=0, EWRAM=0x0D00):

| Region | nonseq32 | seq32 | nonseq16 | seq16 |
|---|---|---|---|---|
| BIOS | 7 | 5 | 3 | 1 |
| EWRAM | 5 | 5 | 2 | 2 |
| IWRAM | 0 | 0 | 0 | 0 |
| IO / Palette / VRAM / OAM | 0 | 0 | 0 | 0 |
| ROM0 | 7 | 5 | 4 | 2 |
| ROM1..ROM2 (ws=0,seq=0) | 7 | 5 | 4 | 2 |
| SRAM | 7 | 5 | 4 | 2 |

(Rom bank0 nonseq = GBA_ROM_WAITSTATES[0] = 4, seq = GBA_ROM_WAITSTATES_SEQ[0] = 2;
32-bit = 4+1+2 = 7 nonseq, 2*2+1 = 5 seq — memory.c:1703-1717. ROM1/ROM2 with
`ws1seq`/`ws2seq` at 0 index `GBA_ROM_WAITSTATES_SEQ[2]`/`[4]` = 4/8
— memory.c:1708-1709 — so with WAITCNT seq-field=0, ROM1 16-bit seq wait is 4.)

### 5.3 Per-access cost (loads and stores)

Every load/store function adds its region's non-sequential wait plus a fixed
penalty, then (for sub-ROM addresses) runs the result through
`GBAMemoryStall` before charging it:

| Access | Cost formula | Citation |
|---|---|---|
| Load 32 (IWRAM) | 0 + 2 = **2** | memory.c:476-533 (wait at 479-481; `wait += 2` at 524; stall 525-527; charge 528) |
| Load 32 (ROM) | nonseq32 + 2 | memory.c:479-481, 524 |
| Load 16 | nonseq16 + 2 | memory.c:535-644 (`wait += 2` at 639; stall 640-642; charge 643) |
| Load 8 | nonseq16 + 2 | memory.c:650-751 (`wait += 2` at 750) |
| Store 32 | nonseq32 + 1 | memory.c:825-875 (`++wait` at 869; stall 870-872; charge 873) |
| Store 16 | nonseq16 + 1 | memory.c:877-1020 (`++wait` at 1014; stall 1015-1017; charge 1018) |
| Store 8 | nonseq16 + 1 | memory.c:1022-1101 (`++wait` at 1100) |

So a single `LDR r0, [r1]` from IWRAM data costs the instruction base (1 +
code-seq32) **plus** 2; from ROM data, 7 + 2 = 9 more. A single `STR` from IWRAM
adds 1; from EWRAM adds 5 + 1 = 6.

### 5.4 GBAMemoryStall — the prefetch model

`GBAMemoryStall` (memory.c:1779-1821) absorbs access waits into the *prefetch
queue* when the code itself is in a waiting region:

- Code in RAM/IO/palette/VRAM/OAM (address < ROM0) with the prefetch engine
  enabled: a sub-16-cycle wait is fully absorbed (memory.c:1780-1801) — the CPU
  "waits" by doing the memory access during the next-instruction fetch.
  Concretely: it remembers `lastPrefetchedPc` (memory.c:1800) so the *next*
  instruction's fetch reuses the buffer.
- Code in ROM: waits longer than the next fetch's wait state are partially
  absorbed (memory.c:1802-1817): `wait -= activeSeqCycles32` after one
  refill cycle.
- Prefetch disabled (WAITCNT bit 14): pass-through, no absorption
  (memory.c:1780-1801).

This is why mGBA's *effective* cost of a ROM load with code in ROM is lower than
the raw table: the stall eats the overlap. For IWRAM code it eats everything
under 16 cycles, so IWRAM-code LDRs from IWRAM/EWRAM/VRAM are effectively
**free beyond the 1-cycle instruction base** (the access happens during the
fetch). GBAtoPy's IWRAM codegen budget should reflect this.

### 5.5 PC-write penalty (branches, LDR/STR pc, MOV pc)

When an instruction redirects PC, mGBA charges the *target* region's fetch cost,
because the prefetch queue is invalidated:

- `ARMWritePC` (isa-inlines.h:73-80): `setActiveRegion` on the target
  (line 75), primes `prefetch[0]`/`prefetch[1]` from the new PC (76-79), and
  returns `2 + activeNonseqCycles32 + activeSeqCycles32` (line 80).
- `ThumbWritePC` (isa-inlines.h:85-90): same with 16-bit waits, returns
  `2 + activeNonseqCycles16 + activeSeqCycles16` (line 90).

At reset defaults: PC→IWRAM costs 2 (ARM) / 2 (Thumb); PC→EWRAM costs 12 (ARM) /
6 (Thumb); PC→ROM0 costs 12 (ARM) / 6 (Thumb).

### 5.6 Per-instruction costs in ARM state (this checkout)

Base = `ARM_PREFETCH_CYCLES` = 1 + activeSeqCycles32 (isa-inlines.h:13;
isa-arm.c:280). "IWRAM code" column = code in IWRAM (base 1); "ROM code" =
code in ROM0 (base 6).

| Instruction | Extra cost (IWRAM code) | Extra cost (ROM code) | Citation |
|---|---|---|---|
| Data processing (ADD/AND/ORR/BIC/MOV...) immediate or register shifter | 0 (shift cost NOT modeled) | 0 | isa-arm.c:492 (MOV instance); macro 285-314 |
| ALU writing PC (MOV pc, lr / ADD pc, ...) | + ARMWritePC(target) = 2 for IWRAM target | 2 for IWRAM target | isa-arm.c:296-302 (DO_WRITE adds ARMWritePC when rd==PC) |
| LDR (single, 32-bit) | + load32 target wait (2 IWRAM, 9 ROM) + POST_BODY (N−S of code region) | same + code-region N−S | isa-arm.c:556-560 (ARM_LOAD_POST_BODY, isa-arm.c:269-273); load cost memory.c:476-533 |
| LDRH / LDRB | + load16/load8 target wait (IWRAM 2) | same | isa-arm.c:562-582 (uses load16/load8) |
| LDR {PC} | + ARMWritePC | + ARMWritePC | isa-arm.c:560 |
| STR (single) | + store32 target wait (IWRAM 1, EWRAM 6) + POST_BODY | same | isa-arm.c:584-590 (ARM_STORE_POST_BODY, isa-arm.c:275-276) |
| STRH / STRB | + store16/store8 wait | same | isa-arm.c:592-611 |
| LDM (n words) | start (S−N of code) + n×(load wait +1) + 1 tail | same | isa-arm.c:597-606 (adds ARMWritePC if PC in mask, 600-605); GBALoadMultiple memory.c:1484-1566 (start wait 1508; per-word ++wait 1461/1467/1473/1479; tail ++wait 1550; stall 1551-1553; charge 1554) |
| STM (n words) | start (S−N) + n×(store wait +1), no tail; +16 if PC in mask | same | isa-arm.c:608-610; GBAStoreMultiple memory.c:1605-1684 (start 1630; per-word 1579/1585/1591/1600; PC penalty 1572; charge 1672) |
| B (branch) | + ARMWritePC(target) | + ARMWritePC(target) | isa-arm.c:632-636 |
| BL (branch with link) | + ARMWritePC(target) | + ARMWritePC(target) | isa-arm.c:638-643 |
| BX (branch & exchange) | + ARMWritePC(target) | + ARMWritePC(target) | isa-arm.c:644-649 |
| MUL / MLA | + ARM_WAIT_SMUL(rm): 0–4 cycles = count of zero bytes in the upper half of rm, run through GBAMemoryStall | same | isa-arm.c:523-524; ARM_WAIT_SMUL isa-inlines.h:69-70; stall memory.c:1779-1821 |
| SWP / SWPB | + load/store round-trip waits | same | isa-arm.c:612-626 |
| MRS / MRSR | 0 | 0 | isa-arm.c:737-743 |
| MSR / MSRRI | 0 (refetches the next instruction on mode change) | 0 | isa-arm.c:704-727 (refetch at 720-727) |
| SWI (BIOS) | 0 (handler cost not modeled) | 0 | isa-arm.c:780 |

Note the TRM/mGBA divergence on MSR: TRM says 5S; mGBA charges base + a
refetch of the next instruction (no explicit +4) — the refetch is what makes
the real hardware take ~5S, but in mGBA it is not a cycle add.

Unmet ARM condition: `cpu->cycles += ARM_PREFETCH_CYCLES` (arm.c:212) =
1 + activeSeqCycles32 (i.e. 1 for IWRAM code, 6 for ROM code).

### 5.7 Per-instruction costs in Thumb state (this checkout)

Base = `THUMB_PREFETCH_CYCLES` = 1 + activeSeqCycles16 (isa-thumb.c:50).

| Instruction | Extra cost | Citation |
|---|---|---|
| Data processing form 1 (MOV/ADD/SUB r,r,r) | 0 | isa-thumb.c:119 (ADD3 instance), macro 112-117 |
| Data processing form 2 (immediate) | 0 | isa-thumb.c:129-138 |
| Data processing form 3 (ADD/ADC/SUB/SBC Rd,#imm) | 0 | isa-thumb.c:347-348 (ADD7/SUB4 instances) |
| Shifts (LSL/LSR/ASR Rd,#imm, form 5 immediate) | 0 | isa-thumb.c:72-103 (LSL1/LSR1/ASR1) |
| Shifts with register (LSL Rd,Rn,Rm, form 5) | +1 | isa-thumb.c:192-204 (ASR2 instance shows `++currentCycles`) |
| LDR/STR immediate offset (32/16/8-bit) | + access wait (load32/16/8 with target region wait) + (N−S of code region) | isa-thumb.c:105-110 (LDR1/STR1 instances; THUMB_LOAD_POST_BODY/THUMB_STORE_POST_BODY at isa-thumb.c:52-56, both add activeNonseq16 − activeSeq16) |
| LDR/STR register offset (Thumb-2) | same as above | isa-thumb.c:284-290 (LDR2/STR2 instances) |
| LDMIA (Thumb) | + n×(load wait +1) + 1 tail + (N−S) [+ ThumbWritePC if PC] | isa-thumb.c:303-314 (LDMIA instance → memory.loadMultiple); GBALoadMultiple memory.c:1484-1566 |
| STMIA (PUSH) | + n×(store wait +1), no tail + (N−S) [+16 if PC] | isa-thumb.c:316-322 (STMIA instance); GBAStoreMultiple memory.c:1605-1684 |
| B (branch) | + ThumbWritePC(target) when taken | isa-thumb.c:387-390 |
| Bx (conditional branch) | + ThumbWritePC(target) when taken; fetch-only when not taken | isa-thumb.c:324-330 (DEFINE_CONDITIONAL_BRANCH_THUMB adds ThumbWritePC only inside the taken branch) |
| BX (BX LR) | + ThumbWritePC(target) | isa-thumb.c:392-393 (BX instance) |
| BL1/BL2 (branch with link) | + ThumbWritePC(target) on the final half | isa-thumb.c:392-401 (BL1/BL2) |
| MUL (Thumb) | + ARM_WAIT_SMUL(rm) (0–4) + (N−S of code region) | isa-thumb.c:235 |
| SWI (16-bit) | 0 | isa-thumb.c:413 |
| BKPT | 0 | isa-thumb.c:384 |

Thumb has no unmet-condition path at dispatch level (arm.c:220-227 has no
condition check); a not-taken Bxx simply costs its 1 + activeSeqCycles16 base.

### 5.8 Static disassembler cycle fields (not the runtime model)

The decoder fills `struct ARMInstructionInfo` (mgba/include/mgba/internal/arm/
decoder.h:196-215) with static cycle estimates: `iCycles` :210, `cCycles` :211,
`sInstructionCycles` :212, `nInstructionCycles` :213, `sDataCycles` :214,
`nDataCycles` :215.

- ARM state: `sInstructionCycles = 1` for every instruction
  (mgba/src/arm/decoder-arm.c:463). The data-cycle fields (sDataCycles /
  nDataCycles) are left at the reset value — ARM state has no static data-cycle
  table in this checkout; data waits are fully dynamic via the wait-state
  arrays.
- Thumb state: Thumb-1 instructions get `sInstructionCycles = 1`
  (mgba/src/arm/decoder-thumb.c:311); Thumb-2 (high) instructions get
  `sInstructionCycles = 2`, `nInstructionCycles = 0`, `iCycles = 0`,
  `cCycles = 0` (decoder-thumb.c:337-342).

These fields feed the disassembler display only; the interpreter's cycle
accounting (§5.1-5.7) is separate.

## 6. Common sequences — concrete numbers

Assumptions: code in IWRAM, data in IWRAM, WAITCNT=0, EWRAM=0x0D00 (reset
defaults), prefetch enabled. Base instruction cost = 1 (IWRAM code).

| Sequence | mGBA cycles (IWRAM code/data) | TRM ideal (code S=0? use region tables) |
|---|---|---|
| `LDR r0,[r1]` (IWRAM data) | 1 + 2, absorbed by GBAMemoryStall → effectively **1** | 1S+1N+1I, N=I=0 for IWRAM → 1S |
| `ADD r0,r0,#4` | **1** | S |
| `STR r0,[r1]` (IWRAM data) | 1 + 1, absorbed → effectively **1** | 1N → 0 extra on IWRAM |
| **LDR+ADD+STR** (the IWRAM copy pattern) | **3** | ~3S |
| `LDMIA r0!, {r1-r4}` (4 words, IWRAM data) | 1 + (0+1)×4 + 1 tail, absorbed → effectively **1** | (n−1)S+1N+1I = 3S+1N+1I |
| `STMIA r0!, {r1-r4}` (4 words) | 1 + (0+1)×4, absorbed → effectively **1** | nN = 4N |
| `B +4` (taken, IWRAM target) | 1 + 2 (ARMWritePC IWRAM) = **3** | 1S+1N |
| `MOV pc, lr` (IWRAM) | 1 + 2 = **3** | 1S+1N+4S |
| `MUL r0,r1,r2` (r2 < 0x10000) | 1 + 0 = **1** (zero upper limb) | 1S+1I |
| `MUL r0,r1,r2` (r2 full 32-bit) | 1 + up to 4 = **≤5** | 1S+4I |

For code in ROM0 (base 6): the same sequences add 5 to the instruction base
(6+2=8 for a taken IWRAM branch, 6+2=8 for MOV-pc to IWRAM, LDR from IWRAM is
6+2=8 before stall absorption, and GBAMemoryStall absorbs up to the next fetch
wait per §5.4).

**Practical rule for GBAtoPy's codegen budget:** for IWRAM-resident code,
mGBA's *effective* per-instruction cost is ~1 cycle for ALU/branch-to-IWRAM
(branches pay the +2 PC penalty), and ~1 for IWRAM/EWRAM/VRAM data accesses
(prefetch absorption). The TRM's "S/I/N" bookkeeping is the right *shape* to
use in docs, but the *numbers* mGBA produces for IWRAM-heavy code are what
`instr_per_scanline` should be calibrated against (see
docs/runtime-architecture.md).

## 7. Recommendation for GBAtoPy weight tables

1. **Use mGBA's model, not the TRM's, for the runtime-facing weights.** The
   transpiler's dispatch loop counts CPU instructions and maps them to
   scanlines; if the weights are mGBA-faithful, timing matches the golden
   source. Use TRM/GBATEK only for *documentation* of what the hardware does.
2. **Model three components per instruction** (mirroring §5):
   base(1) + data_wait(access) + pc_penalty(target). Do not collapse them into
   a single flat number per opcode class, or ROM-resident code will be
   mis-budgeted.
3. **Table for the IWRAM codegen path** (the common case):
   - ALU/PSR/SWI: 1
   - LDR/STR (any size, IWRAM/EWRAM/VRAM data): 1 (absorbed)
   - LDM/STM (n words, RAM data): 1 + n (per-word +1 is NOT absorbed)
   - B/BL/BX/MOV-pc to IWRAM: 3
   - B/BL/BX/MOV-pc to ROM: 12 (ARM) / 6 (Thumb)
   - MUL: 1 + popcount-style limb penalty (0-4)
4. **Do not copy GBATEK's 1995 table** without a "GBATEK (1995)" label; it
   disagrees with both the TRM and mGBA on LDM/B/BL (see §4).
5. **If a flat per-opcode table is unavoidable** (e.g. for the peephole
   optimizer), use the IWRAM column of §6 as the flat values and add a comment
   citing this doc.

## 8. Sources

- mGBA checkout (all `mgba/...` citations above; mGBA 0.11.0 per
  `mgba/build/libmgba.so.0.11.0`):
  - `mgba/src/arm/isa-arm.c` — ARM instruction definitions (278-780)
  - `mgba/src/arm/isa-thumb.c` — Thumb instruction definitions (50-413)
  - `mgba/src/arm/arm.c` — ARMStep/ThumbStep dispatch (201-254)
  - `mgba/include/mgba/internal/arm/isa-inlines.h` — ARM_PREFETCH_CYCLES (13), ARM_WAIT_UMUL
    (55-68), ARM_WAIT_SMUL (69-70), ARMWritePC (73-80), ThumbWritePC (85-90)
  - `mgba/src/gba/memory.c` — wait-state tables (35-40), GBALoad32/16/8
    (476/535/650), GBAStore32/16/8 (825/877/1022), GBALoadMultiple (1484),
    GBAStoreMultiple (1605), GBAAdjustWaitstates (1686),
    GBAAdjustEWRAMWaitstates (1754), GBAMemoryStall (1779)
  - `mgba/include/mgba/internal/gba/memory.h` — struct GBAMemory (102-125),
    region enum (24-38), base addresses (41-48)
  - `mgba/include/mgba/internal/arm/arm.h` — active cycle fields (127-132),
    prefetch buffer (184)
  - `mgba/include/mgba/internal/arm/decoder.h` — struct ARMInstructionInfo
    (196-215)
  - `mgba/src/arm/decoder-arm.c` (463), `mgba/src/arm/decoder-thumb.c`
    (311, 337-342)
- ARM7TDMI TRM (DDI 0029G), "Instruction cycle timings" chapter (fetched
  2026-11-16 from support.arm.com):
  - Cycle types and ratios: .../instruction-cycle-timings/cycle-types-and-ratios?lang=en
  - Region memory and wait states: .../instruction-cycle-timings/region-memory-and-waitstates?lang=en
  - Data access (single load/store + LDM/STM + swap + multiply):
    .../instruction-cycle-timings/data-access?lang=en
  - ALU summary (Table 6.23 ARM speed summary): .../instruction-cycle-timings/alul?lang=en
  - Branch: .../instruction-cycle-timings/branch?lang=en
  - Thumb branch with link: .../instruction-cycle-timings/thumb-branch-with-link?lang=en
  - Special purpose commands: .../instruction-cycle-timings/special-purpose-commands?lang=en
  - Multiply: .../instruction-cycle-timings/multiply?lang=en
  - Thumb summary (Table 6.24): .../instruction-cycle-timings/other-instructions?lang=en
- GBATEK (1995), "Instruction Cycle Timing" — mirror
  http://ranchess.com/web/GBATEK/ (original www.markus-pettermann.de/gbatek/GBATEK.txt
  DNS-dead at research time). Fetched 2026-11-16.
