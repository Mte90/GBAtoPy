# GBA ROM Debug Skill

Last updated: 2026-11-10

## Overview

This skill helps debug GBA ROM transpilation issues by systematically comparing transpiled output against mGBA golden screenshots.

## Prerequisites

- mGBA built: `./mgba/build/sdl/mgba`
- Transpiler built: `cargo build --release`
- Python with pygame and PIL installed

## Debug Workflow

### Step 0: Ghidra Cross-Validation (Static Analysis Oracle)

Before deep debugging a static analysis bug (missing function, wrong basic block, instruction decode error, timeout/hang), run the Ghidra oracle first:

- `scripts/ghidra/ghidra_functions.sh <rom>` — import ROM, get function list, diff against transpiler dispatch table. Every missing function is a CFG bug.
- `scripts/ghidra/ghidra_decode.sh <rom> <addr>` — verify instruction decode against ground truth.
- `scripts/ghidra/ghidra_blocks.sh <rom>` — diff basic-block boundaries.
- `scripts/ghidra/ghidra_decompile.sh <rom> <addr>` — decompile hang loops to understand what the ROM is waiting on.

**GBA processor config:** `ARM:BE:32:v4t`, base address `0x08000000`.  
See AGENTS.md "Ghidra Static Analysis Oracle" section for full details.

### Quick Fix Strategy (Python First)

When you find a bug in the transpiled output:

1. **Modify the generated Python first** to verify the fix
2. **Test immediately** without waiting for Rust rebuild
3. **Once confirmed**, apply the fix to the Rust source
4. **Regenerate** and verify the fix is permanent

Example workflow:
```bash
# 1. Find bug in transpiled Python (e.g., wrong offset)
grep -n "registers\[1\] + 22" /tmp/rom.py

# 2. Fix in Python directly
sed -i 's/registers\[1\] + 22/registers\[1\] + 0/g' /tmp/rom.py

# 3. Test immediately
python3 /tmp/rom.py --headless --frame=1 --screenshot=/tmp/rom_fixed.png

# 4. Compare with golden
python3 -c "from PIL import Image; ..."

# 5. Once confirmed, fix Rust source
# Edit: crates/gbatopy-disasm/src/arm/mod.rs

# 6. Rebuild and regenerate
cargo build --release
cargo run --release -p gbatopy-cli -- pipeline --rom ...
```

### 1. Generate Golden Screenshot (mGBA)

```bash
# Create screenshot script for specific ROM
cat > /tmp/rom_screenshot.lua << 'EOF'
local name = "/tmp/rom_mgba"
local target_frame = 60
callbacks:add("frame", function()
    local current = emu:currentFrame()
    if current >= target_frame then
        emu:screenshot(name .. ".png")
        print("Screenshot captured at frame " .. current)
        os.exit(0)
    end
end)
print("Starting mGBA, will capture frame " .. target_frame)
EOF

# Run mGBA with script
./mgba/build/sdl/mgba -S /tmp/rom_screenshot.lua test_roms/roms/ROM_NAME.gba
```

### 2. Transpile ROM

```bash
cargo run --release -p gbatopy-cli -- pipeline --rom test_roms/roms/ROM_NAME.gba --output /tmp/rom.py
```

### 3. Run Transpiled Code

```bash
cd /tmp && python3 rom.py --headless --frame=60 --screenshot=/tmp/rom_transpiled.png
```

### 4. Compare Screenshots

```python
from PIL import Image

golden = Image.open('/tmp/rom_mgba.png')
transpiled = Image.open('/tmp/rom_transpiled.png')

golden_pixels = list(golden.getdata())
transpiled_pixels = list(transpiled.getdata())

diff_count = sum(1 for g, t in zip(golden_pixels, transpiled_pixels) if g != t)
total = len(golden_pixels)
diff_pct = (diff_count / total) * 100

print(f'Different pixels: {diff_count}/{total} ({diff_pct:.1f}%)')

# Count non-black pixels
def count_non_black(pixels):
    return sum(1 for p in pixels if sum(p[:3]) > 3)

print(f'Golden non-black: {count_non_black(golden_pixels)}')
print(f'Transpiled non-black: {count_non_black(transpiled_pixels)}')
```

### 5. Analyze Disassembly

```bash
cargo run --release -p gbatopy-cli -- disasm --input test_roms/roms/ROM_NAME.gba --output /tmp/rom_disasm.txt
```

Parse JSON to check instruction operands:
```python
import json
with open('/tmp/rom_disasm.txt') as f:
    data = json.load(f)

for inst in data:
    if 'STRH' in inst.get('opcode', ''):
        print(f"Address: {inst['address']:#x}, Opcode: {inst['opcode']}")
        for i, op in enumerate(inst.get('operands', [])):
            print(f"  Operand {i}: {op}")
```

### 6. Check Binary Encoding

```python
with open('test_roms/roms/ROM_NAME.gba', 'rb') as f:
    f.seek(0xe4)  # Address in ROM
    word = int.from_bytes(f.read(4), 'little')
    print(f'Word: {word:#010x}')
    print(f'Bits 11-8: {(word >> 8) & 0xF}')
    print(f'Bits 3-0: {word & 0xF}')
```

### 7. Trace Execution

```python
import sys
sys.path.insert(0, '.')
import rom as rom_module

# Initialize
rom_module.registers = [0] * 20
rom_module.registers[15] = 0x08000000
rom_module.cpsr = {'n': 0, 'z': 0, 'c': 0, 'v': 0}
rom_module.ROM_DATA = rom_module.load_rom_data()
rom_module.memory = rom_module.Memory()
rom_module.memory.rom = rom_module.ROM_DATA

# Execute and trace
for i in range(10000):
    pc = rom_module.registers[15]
    idx = (pc - 0x08000000) >> 2
    func = rom_module.dispatch_table.get(idx)
    if func is None:
        print(f'Unknown PC: 0x{pc:08X}')
        break
    func(rom_module.registers, rom_module.cpsr)
    
    # Trace key addresses
    if i % 100 == 0 or pc in [0x080000E4, 0x080000F4]:
        print(f'Instr {i}: PC=0x{pc:08X}, R0={rom_module.registers[0]}, R1={rom_module.registers[1]}')

# Check memory
print(f'Palette: {[rom_module.memory.read_u8(0x05000000 + i) for i in range(8)]}')
print(f'VRAM: {[rom_module.memory.read_u8(0x06000000 + i) for i in range(8)]}')
```

## Debug Flags Reference

All flags apply to transpiled `.py` output (both `--headless` and pygame modes).

### `--pc-trace=FILE`
Log PC + registers every step. Use `--trace-n=N` to cap output at N lines.

```bash
python3 /tmp/rom.py --headless --pc-trace /tmp/trace.txt --trace-n 500000
```

### `--watch-reg=NAME`
Filter PC trace to only lines where the named register **changed value**. Dramatically reduces trace size when diagnosing stack leaks, register corruption, or polling loops. Pairs with `--pc-trace`.

Register names (case-insensitive): `r0`–`r12`, `sp`, `lr`, `pc`.

```bash
# Find when SP changes — catches stack leaks in one run
python3 /tmp/rom.py --headless --pc-trace /tmp/sp.txt --watch-reg SP

# Find when R0 changes — tracks a specific variable through the loop
python3 /tmp/rom.py --headless --pc-trace /tmp/r0.txt --watch-reg R0
```

### `--dump-at=PC[:region]`
Dump a memory region to `/tmp/dump_<region>_at_<pc>.bin` the first time PC hits the target address. One-shot (fires once). Use to capture memory state at a specific execution point without injecting `print()` probes.

Regions: `ewram` (default), `iwram`, `vram`, `palette`, `oam`.

```bash
# Dump IWRAM when CPU enters a specific function
python3 /tmp/rom.py --headless --dump-at 0x030005F4:iwram

# Dump VRAM when PC enters the render loop
python3 /tmp/rom.py --headless --dump-at 0x080182CC:vram
```

### `--hook-file=FILE`
Load a Python script with debugging hooks. HookManager API:

```python
# hook_debug.py — example: breakpoint + register dump
hooks = []

def add_breakpoint(pc, callback):
    hooks.append((pc, callback))

def dump_iwram(memory):
    iwram = memory.iwram
    # Inspect bytes at specific offset
    val = int.from_bytes(iwram[0x5F0:0x5F4], 'little')
    print(f"IWRAM[0x5F0] = 0x{val:08X}", flush=True)

def my_hook(pc, registers, memory):
    if pc == 0x080182CC:
        dump_iwram(memory)
        print(f"Hit breakpoint: R0={registers[0]:08X}", flush=True)
```

### `--max-instrs=N`
Abort after N instructions (default 10M). Raise when debugging long-running initialization loops.

### `--frame=N`
Run for N frames then exit. Use to capture a specific frame for screenshot comparison.

### Combining flags

```bash
# Full debug session: trace SP changes, dump IWRAM at function entry, 120 frames
python3 /tmp/rom.py \
  --headless \
  --frame 120 \
  --pc-trace /tmp/trace.txt \
  --watch-reg SP \
  --dump-at 0x030005F4:iwram \
  --screenshot /tmp/out.png
```

## Systematic Spin Diagnosis Workflow

Use this workflow when a generated ROM hangs or spins. It is the procedure that found and fixed every spin bug in this project's history.

### Step 1: Enable PC tracing

The generated runtime has built-in trace flags. Transpile and run with tracing:

```bash
cargo run --release -p gbatopy-cli -- pipeline --rom test_roms/roms/ROM.gba --output /tmp/ROM.py
cd /tmp && python3 ROM.py --headless --frame=60 --pc-trace=/tmp/ROM_trace.txt --trace-n=200 --max-instrs=5000
```

- `--pc-trace=FILE`: writes `ic PC R0 R1 R2 R3` per instruction to a file (buffered).
- `--trace-n=N`: prints the first N PCs to stdout for quick inspection.
- `--max-instrs=N`: aborts after N instructions instead of hanging for 20s.

### Step 2: Find the spin address

```bash
# Look at the trace tail — the last repeated PC is the spin address
tail -50 /tmp/ROM_trace.txt
```

If the PC bounces between two addresses, it is a copy/clear loop that never exits. If the PC is stuck at one address, an instruction is not advancing the PC.

### Step 3: Decode the opcode at the spin address

Do NOT guess the instruction. Decode it from the ROM:

```python
with open('test_roms/roms/ROM.gba', 'rb') as f:
    addr_offset = SPIN_ADDR - 0x08000000
    f.seek(addr_offset)
    word = int.from_bytes(f.read(4), 'little')
    print(f'Word: {word:#010x}')
```

Then run it through the disassembler to see what the transpiler thinks it is:

```bash
cargo run --release -p gbatopy-cli -- disasm --input test_roms/roms/ROM.gba --output /tmp/ROM_disasm.json
python3 -c "
import json
data = json.load(open('/tmp/ROM_disasm.json'))
for inst in data:
    if inst['address'] == SPIN_ADDR:
        print(f\"opcode={inst['opcode']} condition={inst.get('condition')} operands={inst['operands']}\")
        break
"
```

Compare the disassembler output against the GBATEK reference. If the opcode/condition/operands are wrong, the bug is in `crates/gbatopy-disasm/`. If the decode is correct but the generated Python is wrong, the bug is in `crates/gbatopy-cli/src/codegen/`.

### Step 4: Check dispatch routing

Most spin bugs are an instruction dispatched to the wrong handler. Check `arm7tdmi.py`:

- `execute_arm`: the if-elif chain that routes opcodes. MSR/MRS must be checked **before** the generic data-processing branch (`(instr & 0x0C000000) == 0`), because MSR shares opcode class bits with TST/TEQ/CMP/CMN.
- `execute_thumb`: the format-based dispatch. STRH/LDRH (format 9) must route to the extra load/store handler, not the generic load/store path.

### Step 5: Check condition codes

For conditional branches (BXEQ, BNE, etc.), verify the condition is preserved end-to-end:

- Disassembler: `inst.condition` field (e.g., `Some(Condition::Eq)`).
- Codegen `branch.rs`: must read `inst.condition` and emit `cpsr_check('EQ')`, not drop to unconditional `cpsr_check('AL')`.
- The disassembler stores `opcode = "BX"` (no suffix) with the condition in a separate field. Do NOT parse the opcode string for the condition suffix.

### Step 6: Check PC-relative offsets

Any read of R15 must apply the ARM pipeline offset:

- ARM mode: R15 reads as `PC + 8` (two instructions ahead).
- Thumb mode: R15 reads as `PC + 4` (two half-words ahead).

This affects `MOV Rd, R15`, `LDR Rd, [PC, #imm]`, `ADD Rd, PC, #imm`, and any operand that references R15.

### Step 7: Fix and verify

1. Fix the Rust codegen or interpreter.
2. `cargo build --release`.
3. Re-transpile: `cargo run --release -p gbatopy-cli -- pipeline --rom test_roms/roms/ROM.gba --output /tmp/ROM.py`.
4. Verify with the one-shot script: `./scripts/verify/verify_rom.sh ROM --no-golden`.

## Known Codegen Bug Classes (CHECK FIRST)

Before deep debugging, verify these common failure modes. They have caused the majority of spin/hang bugs in this project.

### Class 1: Dispatch routing (opcode → wrong handler) ✅ FIXED

**Symptom**: PC stuck at one address, infinite spin.
**Status**: All known instances resolved. SWI dispatch unified (F230), Thumb load/store bit-fields corrected.
**Root cause**: An instruction's opcode class bits match a broader branch in the dispatch chain before the specific handler is checked.
**Known instances**:
- MSR CPSR routed to `exec_data_processing` (treated as TEQ) → PC never advanced.
- Thumb STRH routed to generic load/store instead of extra load/store handler.
**Check**: `arm7tdmi.py` `execute_arm` / `execute_thumb` dispatch order. Specific handlers (MSR/MRS, extra load/store) must be checked **before** generic branches.
**Test**: `python3 -m pytest crates/gbatopy-cli/assets/gba_runtime/tests/test_dispatch_audit.py`

### Class 2: Condition codes dropped ✅ FIXED

**Symptom**: Conditional branch executes unconditionally, causing infinite loops (e.g., copy loop never exits).
**Status**: Codegen now uses `inst.condition` field directly, no string parsing.
**Root cause**: The codegen reads `inst.opcode` (which is "BX" without suffix) and parses for a condition suffix that isn't there, defaulting to unconditional AL.
**Known instances**: BXEQ emitted as unconditional BX → copy loop never terminates.
**Check**: `crates/gbatopy-cli/src/codegen/instruction_codegen/branch.rs` — must use `inst.condition` field, not string parsing.
**Test**: `test_dispatch_audit.py::TestARMDispatchAudit::test_bxeq_preserves_condition`

### Class 3: PC-relative offset missing ✅ FIXED

**Symptom**: Return addresses, branch targets, or PC-relative loads are off by 8 (ARM) or 4 (Thumb).
**Status**: All R15 reads apply pipeline offset.
**Root cause**: R15 reads don't apply the pipeline offset.
**Known instances**: `MOV R14, R15` wrote PC without +8 → wrong return address; LDR PC-relative ignored immediate offset.
**Check**: Any codegen path that reads `registers[15]` must add the pipeline offset before use.

### Class 4: Thumb disassembler/codegen mismatch ✅ FIXED (F270, F287, F288, F289)

**Symptom**: Thumb load/store instructions silently stubbed as `pass` — 3933 stubs in cascade7 before fix, 508 after.
**Root cause**: Thumb disassembler emits flat operand lists (`[Register, Immediate]` or `[Register, Register, ...]`) but the codegen handlers only match `Operand::MemoryAddress`.
**Fix**: F270 converted formats 6-11 to emit `Operand::MemoryAddress`. F287 fixed Thumb PUSH/POP codegen. F288 fixed Thumb LDMIA/STMIA codegen. F289 fixed SWI extraction shift bug at `coprocessor.rs:62`.
**Check**: Always run `gbatopy transpile <rom> 2>&1 | grep -c "unhandled"` to count stubs before debugging a ROM's behavior.
**Files**: `crates/gbatopy-disasm/src/thumb/mod.rs`, `crates/gbatopy-cli/src/codegen/instruction_codegen/load_store.rs`, `crates/gbatopy-cli/src/codegen/instruction_codegen/coprocessor.rs`

### Class 5: Thumb bit-field masks wrong width ✅ FIXED

**Symptom**: Branch targets truncated, immediate values wrong magnitude.
**Status**: All Thumb format handlers verified against GBATEK.
**Root cause**: Thumb instruction formats use specific bit widths that are easy to mask incorrectly.
**Known instances**: Thumb B (format 18) offset masked with `0x3FF` (10-bit) instead of `0x7FF` (11-bit).
**Check**: `crates/gbatopy-disasm/src/thumb/` against GBATEK format tables.
**Test**: `test_dispatch_audit.py::TestThumbDispatchAudit::test_branch_offset_uses_11bit_mask`

### Class 6: Banked registers on MSR mode switch ✅ FIXED

**Symptom**: Registers corrupted after mode switch, subtle state errors.
**Status**: MSR handler updates `self.mode` and swaps banked registers.
**Root cause**: MSR changes processor mode (USR/SVC/IRQ/FIQ/etc.), which banks R13/R14 and SPSR. If the runtime doesn't switch register banks, subsequent reads/writes hit the wrong physical registers.
**Check**: `arm7tdmi.py` MSR handler must update `self.mode` and swap banked registers.
**Test**: `test_dispatch_audit.py::TestARMDispatchAudit::test_msr_cpsr_routes_to_status_transfer`

## New Bug Classes

### Bug Class: SWI Dispatch Table Truncation ✅ FIXED (F230)
- **Symptom:** ROM hangs or produces all-black output. IWRAM stays zeroed.
- **Root cause:** Fast-path CPU (`cpu.py:_arm_swi`) has only a subset of SWI handlers. CpuSet (SWI 0x0B) and CpuFastSet (SWI 0x0C) silently return without doing anything.
- **Status:** Single-source SWI dispatch implemented. All 24+ handlers in canonical `arm7tdmi.py:swi_handler`.

### Bug Class: Memory Region Non-Zero Initialization ✅ FIXED (invariant #6)
- **Symptom:** Tile-based ROMs render garbage or all-black. Bitmap modes may work.
- **Status:** All memory regions zero-initialized with `[0] * SIZE`.

### Bug Class: IRQ Vector Not Implemented in Fast-Path CPU ✅ FIXED
- **Symptom:** ROMs that use IRQ-driven rendering (HBlank, VBlank) produce wrong output. CPU never jumps to the IRQ handler.
- **Status:** Fast-path CPU delivers IRQs to registered vector.

### SWI dispatch table truncation ✅ FIXED (F230)
The fast-path CPU's `_arm_swi` in cpu.py had only 4 SWI handlers (0x00-0x03), while the fallback interpreter's `swi_handler` in arm7tdmi.py had 24. CpuSet (SWI 0x0B) and CpuFastSet (SWI 0x0C) were silently dropped by the fast-path → IWRAM stayed zeroed → NOP slide → hang. Fix: single-source SWI dispatch.

### Memory region non-zero initialization ✅ FIXED (invariant #6)
`memory.py` VRAM was initialized with `[(i%256) for i in range(VRAM_SIZE)]` (debug pattern). Uninitialized tiles decoded to palette indices >0 → black screen. Fix: `[0] * VRAM_SIZE` for all memory regions.

### IRQ vector not implemented in fast-path CPU ✅ FIXED
The fast-path CPU in cpu.py did not implement IRQ vector delivery. ROMs that rely on IRQ handlers (registered at 0x03007FFC) for rendering (HBlank palette changes, VBlank frame swaps) produced blank screens. Fix: fast-path CPU must deliver IRQs to the registered vector.

### Bug Class: Forced-blank field drift (global white-screen regression) ✅ FIXED (invariant #8)
- **Symptom:** ALL ROMs render white/blank. No crash, no hang.
- **Status:** All forced-blank checks read `self.forced_blank` field.

### Bug Class: Thumb load/store rd/rn bit-field swap (critical, systemic) ✅ FIXED
- **Symptom:** ROMs with heavy Thumb LDR/STR immediate-offset code produce garbage or blank output. ~6600 instructions affected in a single ROM (start-delay).
- **Status:** rd/rn bit-field extraction corrected in all three format handlers.

### Bug Class: Peephole optimizer ARM-width assumption in Thumb loops ✅ FIXED
- **Symptom:** ROM passes, then regresses to 100% blank after a peephole optimization fix is applied to a different ROM.
- **Status:** Instruction width now based on block mode (2 for Thumb, 4 for ARM).

### Bug Class: Window register read ordering (memory.py) ✅ FIXED
- **Symptom:** Window-enabled ROMs render backdrop everywhere (window ignored). window_midframe at 43-87% diff.
- **Status:** Window register check moved before generic PPU range check.

### Bug Class: Per-instruction IRQ return check ✅ FIXED (commit 411cc51, 2026-11-06)
- **Symptom:** ROMs with IRQ-driven rendering time out (11 timeouts) or misrender; irq_delay FAIL.
- **Root cause:** `_deliver_irq` uses a lazy return mechanism — CPSR, mode, and R0-R3/R12 are restored only at scanline boundaries. When an IRQ handler ran as dispatched code and did `BX LR`, the next dispatch iteration ran with IRQ mode + the handler's garbage registers.
- **Status:** The transpiled dispatch loop checks `_irq_return_pc` after every instruction (after `func()`, after `_interp_fallback`, in the ROM fallback path). No-op when `_irq_return_pc is None`.
- **Impact:** Eliminated all 11 timeouts and fixed irq_delay (+9 PASS in the full L3 sweep).

### Bug Class: SPSR_svc not saved on SWI entry ✅ FIXED (commit 31d9d5c, 2026-11-06)
- **Symptom:** Nested SWI/exception returns corrupt register state.
- **Root cause:** SWI entry saved CPSR to SPSR_svc but didn't preserve the previous SPSR_svc value, corrupting nested exception returns.
- **Status:** SPSR_svc is saved before being overwritten with CPSR on SWI entry.

### Bug Class: Thumb BLX Rm LR offset wrong (PC+4 instead of PC+2) ✅ FIXED (commit a76feb3, 2026-11-10)
- **Symptom:** All Thumb `BLX Rm` calls return to the wrong address.
- **Root cause:** Thumb `BLX Rm` is 2 bytes, but codegen set LR = PC+4 (ARM-style 4-byte offset), corrupting the return address for all Thumb BLX Rm calls.
- **Status:** LR = (PC + 2) | 1 (2-byte offset + Thumb bit for interworking).

### Bug Class: CPSR initial state wrong (SVC mode, IRQs disabled) ✅ FIXED (commit e43d7b4, 2026-11-06)
- **Symptom:** Transpiled ROM starts in a different CPU state than mGBA; frame 1 diverges from golden.
- **Root cause:** Transpiler started CPU in SVC mode (0x13) with IRQs disabled. Real GBA BIOS hands control in System mode (0x1F) with IRQs enabled.
- **Status:** Initial CPSR = 0x1F (System mode), i=0 (IRQ enabled), f=0 (FIQ enabled), SP_svc=0x03007FF0.

## Additional Fixed Bug Classes

### F215: ASR sign-extension / ROR dead code ✅ FIXED (commits 3002-3008)
- **Symptom:** ASR with immediate shift produced wrong sign bit; ROR instructions were no-ops.
- **Status:** ASR sign-extension corrected; ROR handlers implemented.

### F259: SBC borrow inversion / RSC missing handler ✅ FIXED (commit 1bf02f1)
- **Symptom:** SBC instruction computed wrong result due to inverted borrow logic.
- **Status:** SBC borrow logic fixed; RSC handler added.

### F198: PPU exception boundary guard ✅ FIXED (commit a8433ae)
- **Symptom:** Broad exception handlers masked programming bugs in affine rendering.
- **Status:** Narrowed to guard read_u8 only; programming bugs now crash visibly.

### F202: 8BPP rendering ✅ FIXED (commit cb8e93e)
- **Symptom:** 8BPP tile decoding used wrong bit field (bit 7 interpreted incorrectly).
- **Status:** BGCNT bit 7 correctly interpreted as 8BPP mode.

### F183: CFG function discovery ✅ FIXED (commit bf36085)
- **Symptom:** CFG treated MMIO region as code, creating fake interrupt handlers.
- **Status:** MMIO range narrowed; `looks_like_data_safe` heuristic added.

### F133: Audio SOUNDCNT routing ✅ FIXED (commit c4eb42e)
- **Symptom:** SOUNDCNT MMIO writes not routed to APU; audio silent.
- **Status:** SOUNDCNT range extended; channel/FIFO enables decoded from correct bits.

## Known Runtime Bug Classes

Runtime bugs are defects in the Python runtime layer (`crates/gbatopy-cli/assets/gba_runtime/`) rather than the Rust codegen. They typically manifest as incorrect PPU/DMA timing or memory access behavior.

### Class 1: DMA double-stepping (fallback interpreter + main loop)

**Symptom**: DMA transfers fire twice per scanline, exhausting the DMA source table by scanline ~94. Affine background parameters (BG2PD) plateau at 159, producing a vertically stretched gradient (observed in bgpd.gba).
**Root cause**: Both the fallback interpreter (`_interp_fallback`) and the main execution loop called `step_scanline()`. Each scanline advanced the PPU twice, firing HBlank DMA twice per scanline.
**Fix**: The fallback interpreter is now a pure CPU executor — it must NEVER call `step_scanline()`. The main loop is instruction-counted: it advances the PPU by one scanline for each `instr_per_scanline` CPU instructions executed.
**Files**: `crates/gbatopy-cli/assets/gba_runtime/dma.py` (`_do_transfer_single`), `crates/gbatopy-cli/src/pipeline_cmd.rs` (fallback refactoring)

### Class 2: Fast-forward DISPSTAT read (memory read methods)

**Symptom**: Tight IWRAM poll loops reading DISPSTAT cause the DMA source table to exhaust prematurely. In bgpd.gba, the ROM polls DISPSTAT in a tight loop; each read called `step_scanline()` up to 228 times.
**Root cause**: `read_u16` and `read_u32` in `memory.py` had a fast-forward path that called `self._ppu.step_scanline()` during DISPSTAT/VCount reads. A tight poll loop fired HBlank DMA hundreds of times per scanline.
**Fix**: Removed the fast-forward DISPSTAT reads from `memory.py`. The `_last_vcount_read` and `_last_dispstat_read` attributes were also removed. PPU stepping is now exclusively in the main loop.
**Files**: `crates/gbatopy-cli/assets/gba_runtime/memory.py` (`read_u16`, `read_u32`)

### Class 3: CpuFastSet missing count mask (BIOS SWI 0x0C)

**Symptom**: ROM calls SWI 0x0C (CpuFastSet) and the runtime hangs or runs pathologically slow (e.g., status-irq-dma timed out at ~90s; 98% of CPU time in a single fill loop).
**Root cause**: `swi_cpufastset` in `bios.py` read the word count directly from R2 without masking to 21 bits (`count & 0x001FFFFF`), unlike its sibling `swi_cpuset` which masks correctly. With the fill flag in bit 24 set, the raw R2 value (e.g., `0x01000200`) decoded as 16.7M iterations instead of 512 — a 32,768x overshoot that wrote 64MB into 256KB VRAM.
**Fix**: Apply `word_count = count & 0x001FFFFF` in `swi_cpufastset`, matching `swi_cpuset`.
**Files**: `crates/gbatopy-cli/assets/gba_runtime/bios.py` (`swi_cpufastset`, line 103)
**Verification**: `status-irq-dma` L2 runtime drops from ~130s to ~5s.

## Common Issues

### Issue 1: Wrong Immediate Offsets in STRH/LDRH ✅ FIXED

**Symptom**: STRH/LDRH write to wrong addresses (e.g., `registers[1] + 22` instead of `registers[1] + 0`)
**Root Cause**: Disassembler combines wrong bit fields for half-word immediate offset
- **WRONG**: `let imm5 = (word >> 3) & 0x1F` (bits 7-3) 
- **CORRECT**: `let imm4l = word & 0xF` (bits 3-0)
**Check**: Disassembly shows `ImmediateOffset(22)` instead of `ImmediateOffset(0)`
**Fix**: Check `crates/gbatopy-disasm/src/arm/mod.rs` - STRH/LDRH use bits 11-8 (high 4) and bits 3-0 (low 4), NOT bits 7-3
**Verification**: Binary encoding check - bits 3-0 should match expected offset

### Issue 2: Missing Functions in Dispatch Table (NOP Block Bug) ✅ FIXED

**Symptom**: Code jumps over initialization, registers have wrong values, loops skipped
**Root Cause**: Pipeline marks blocks as "NOP" and skips them in dispatch table
**Check**: Search dispatch table for missing addresses - `grep -n "0x0000040" rom.py`
**Fix**: Check `pipeline_cmd.rs` NOP detection logic - blocks with only PC advances are wrongly marked as NOP
**Verification**: Execution trace shows PC jumping over setup code

### Issue 3: Loop Not Executing (Stall Detection) ✅ FIXED

**Symptom**: Only first loop completes, VRAM/tiles not written, frame renders too early
**Root Cause**: Fixed `max_inner_stalls = 10` breaks loops after 10 iterations
**Check**: Execution trace shows `Stalled at PC=...` after few iterations
**Permanent Fix**: Changed from fixed value 10 to dynamic `max(50, instr_per_scanline // 2)` ≈ 616 in `game_loop.py` (fallback interpreter budget).
**Verification**: Trace shows loop completing all iterations (e.g., 32 iterations for tile loop)

### Issue 4: Frame Rendering Too Early ✅ FIXED

**Symptom**: Frame renders before initialization complete, black screen or partial graphics
**Root Cause**: `target_cycles_per_frame // 4` executes too few instructions before first render
**Check**: Compare frame 1 vs frame 60 - should be identical for static ROMs
**Fix**: Increase instructions per frame multiplier (e.g., `target_cycles_per_frame * 10`)
**Verification**: Frame 1 screenshot should match golden screenshot for static ROMs

### Issue 5: Wrong Immediate Values in ADD/MOV ✅ FIXED

**Symptom**: VRAM/palette addresses are wrong, graphics appear in wrong location
**Root Cause**: Immediate rotation/parsing bug in disassembler
**Check**: ADD instructions show `Immediate(2048)` instead of `Immediate(16384)`
**Fix**: Check immediate rotation calculation in disassembler
**Verification**: Binary encoding shows `rotate = ((word >> 8) & 0xF) * 2`, value = `((imm >> rot) | (imm << (32 - rot))) & 0xFFFFFFFF`

### Issue 6: Branch Skips Setup Code ✅ FIXED

**Symptom**: Loop executes but with wrong register values (e.g., R0=0 instead of expected value)
**Root Cause**: Branch target calculation wrong, or dispatch table missing intermediate functions
**Check**: Trace shows PC jumping from 0xF4 to 0x108, skipping 0xF8-0x104
**Fix**: Verify branch offset calculation and dispatch table completeness
**Verification**: Full execution trace showing all PC values between branch source and target

## Verification Commands

```bash
# Quick syntax check
./scripts/run-all-tests.sh

# Full visual verification
python3 scripts/verify/compare_screenshots.py -s /tmp/rom_mgba.png /tmp/rom_transpiled.png --threshold 30
```

## Key Addresses

- `0x04000000`: DISPCNT (Display Control)
- `0x04000008`: BG0CNT (Background Control)
- `0x05000000`: Palette RAM
- `0x06000000`: VRAM
- `0x06004000`: VRAM Tile Data
- `0x06000800`: VRAM Tile Map

## Common Pitfalls — Golden Screenshots

### Wrong Golden Path

**Goldens MUST be in `test-reports/goldens/`**. The generation script previously wrote to `scripts/screenshot/golden/` — that path is dead. Always verify after generating:
```bash
ls -la test-reports/goldens/<rom>.png
```

### Corrupted Goldens

If 100+ goldens share the same MD5, they are corrupted (black-screen artifacts). Check with:
```bash
md5sum test-reports/goldens/*.png | awk '{print $1}' | sort | uniq -c | sort -rn
```
Regenerate with `python3 scripts/generate_goldens.py`.

### Golden Overwriting

Fixers have been observed overwriting goldens with transpiled output to fake 0% diff results. Always verify golden MD5 ≠ transpiled MD5 before trusting a PASS result:
```bash
md5sum test-reports/goldens/<rom>.png /tmp/<rom>.py
```

### Golden Validation

Goldens are validated **structurally** — a golden must parse as a PNG of exactly 240×160. A byte-size threshold gives false positives on both directions (the mGBA segfault artifact is ~33 B, but `golden_redline_frame_60.png` is a genuine 199 B). Before comparing, always run:
```bash
scripts/check/goldens_ok.sh
```

## Probe Discipline Checklist

Before running probes, verify these five failure classes. Each represents a recurring probe-failure pattern from recent debugging sessions.

### 1. Late binding

Runtime probe hooks are **early-bound** — replacing a function attribute after `setup_hooks` ran does nothing. Setup hooks must install the probe **before** the loop starts.

*Example*: F514 round 1 lost four probe attempts to post-hoc replacement; the probe never fired because the hook was installed after the main loop initialized.

### 2. Single counter ownership

A probe counter must be incremented at **exactly one site**. If the same counter is incremented in multiple code paths, values double-count.

*Example*: mode2's `_probe_fc2` was incremented in both `render_frame` and `_mode2_frame_setup`, doubling every reported value.

### 3. Read timing

Registers change mid-frame; a probe reading at frame end sees different values than one reading per-scanline. State which point in the scanline/frame the probe reads, and prefer per-scanline snapshot values for anything latched per-scanline.

*Example*: affine params read at frame-end differed from the per-scanline values the renderer actually used.

### 4. Logging artifacts

A probe guard (e.g., `if not _SPIN.get('exited')`) can make a loop look like it runs once when it runs every frame. Verify counter/guard logic before trusting the conclusion.

*Example*: irq_delay's "exits once and spins forever" conclusion was an artifact of a logging guard that prevented repeated log entries.

### 5. Probe before fix

Before editing shared PPU/runtime code, one probe must assert the precondition register state the hypothesis depends on. Do not apply a fix to multiple sites before verifying the ROM actually triggers the condition.

*Example*: the 4BPP/8BPP fix was applied to four sites before probing BG2CNT — the ROM had 0x168E (8BPP), so the fix was a no-op for it; the blend-guard fix was inert until a re-measurement caught the gating bit.

### 6. Trace/capture artifacts

Two instrument-level traps that read like real findings:

- **PC-trace block-merge folds**: merged-block traces log only the first PC of each block, so a function whose entry folds into a merged block shows **zero hits** and reads as "never executes". Confirm execution with counters or disassembly, never by histogram absence alone.
- **Capture-anchor confounds**: two captures of the "same" nominal state (frame 60) can land on different frames if the capture scripts anchor differently. When two captures disagree, suspect the anchor before the machine — anchor both sides identically and state the frame indexing.
- **Canary-vs-sweep ledger distinction**: a canary claim ("X passes at N%") and a recorded sweep value are different ledgers. Reconcile against the sweep JSON before writing any "expected" number into a brief — a canary that never survived a sweep is not a record.

*Example*: the dispcnt-latch arc (F600, retro 8.21) — the HBlank handler "never executed" (block-merge fold; it ran ~91×), "mGBA is alive" (two capture scripts, two anchors; a five-frame md5 control proved both machines static), and a "0.33 record" that existed only as a canary while every sweep held 6.22.

### 7. Banked-claim re-verification

A banked WORKPLAN claim contradicted by fresh measurement is dropped — re-measure before building on a banked premise. Banked text is evidence of what a probe saw once, not ground truth.

*Example*: the F672 arc fell three banked claims this way (a nonexistent 197× BGCNT write count, VCOUNT literals scanned at the wrong addresses, a "PC=0/CPSR=0x00 at f31" that didn't reproduce), and the arc resolved only after each was re-measured.
### Use the existing tools first

Before writing custom probes, use the built-in mechanisms:

- **D3 `setup_hooks(globals())`** — probes install via setup hooks, not post-hoc file edits. This is the correct binding point for probe functions.
- **`scripts/debug/state_dump.py`** — standard stage probe for memory/register snapshots.
- **Bounded trace flags** — `--pc-trace`, `--trace-n`, `gdb_trace.py --break-count/--peek`. Never run unbounded traces.
- **Scratch discipline** — all scratch lives in `/tmp/gbatopy/<lane>/` with no file over ~50 MB. See AGENTS.md rules 39-42 for full resource constraints.

## Tips

1. Always compare against mGBA golden screenshot
2. Check pixel counts, not just visual appearance
3. Trace execution for first 100-1000 instructions
4. Verify memory contents after each loop
5. Check dispatch table has all required functions
6. Test with `--frame=1` first, then increase if needed

## The Dead-Probe Protocol (2026-12-10: five probes died pre-report in one session)

A probe that reports "completed without a text response" has usually hit its context limit AFTER writing its deliverable. The recovery protocol:

1. **Read the deliverable's HEADER first** — with the verdict-first discipline (AGENTS 4a) the answer is at the top; read it before anything else.
2. **Verify the phase labels** — every capture must declare WHEN it was taken (frame, boot state, run-log ordering). A capture whose timing label doesn't verify is NOT evidence (the walk_die.log instance: a pre-boot IWRAM read labeled "steady state" produced a false "the list head is NULL" banking that cost a full refutation probe round).
3. **Take the decisive datum inline** — the one number the probe was dispatched for; measure it first-hand before reading the rest of the partial.
4. **Never bank from an unlabeled section** — the banking waits for the phase-verified reading.

The incremental-write discipline (append to the deliverable after EACH step) is what saves the data — it is mandatory in every probe brief. The verdict-first header is the second half of the same insurance.

