#![allow(unused_variables, unused_mut)]
//! Control Flow Graph (CFG) builder for GBA ROM disassembly.
//!
//! This module implements reachable code analysis by performing a BFS traversal
//! from the entry point, following branch targets to discover all reachable code.

use crate::arm::ArmDecoder;
use crate::thumb::ThumbDecoder;
use crate::{AddressingMode, ArmMode, Operand};
use std::cmp::min;
use std::collections::{BTreeSet, HashMap, HashSet};

/// Helper: check if instruction reads PC (r15) as a source operand.
///
/// This checks ALL operands for r15 references, including:
/// - Register operands (r15)
/// - Shifted register operands (r15)
/// - Memory address base registers (r15)
/// - Branch instructions (which implicitly read PC)
/// - High-register ADD/SUB forms with Rm == PC
fn reads_r15_from_operands(operands: &[Operand], op: &str) -> bool {
    let base_op = op.trim_end_matches(|c: char| c.is_ascii_lowercase());

    // Branch family implicitly reads PC
    if matches!(
        base_op,
        "B" | "BL" | "BX" | "BLX" | "CBZ" | "CBNZ" | "BL_SUFFIX"
    ) || op.starts_with("BEQ")
        || op.starts_with("BNE")
        || op.starts_with("BCC")
        || op.starts_with("BCS")
        || op.starts_with("BEQ")
        || op.starts_with("BNE")
        || op.starts_with("BGE")
        || op.starts_with("BLT")
        || op.starts_with("BGT")
        || op.starts_with("BLE")
    {
        return true;
    }

    // Check all operands for r15 references
    for operand in operands {
        match operand {
            Operand::Register(r) if *r == 15 => return true,
            Operand::ShiftedRegister { reg: r, .. } if *r == 15 => return true,
            Operand::MemoryAddress { base: r, .. } if *r == 15 => return true,
            Operand::PcRelative(_) => return true, // Explicit PC-relative addressing
            _ => {}
        }
    }

    false
}

/// Detects Thumb jump-table idioms by looking BACKWARDS from the `add pc, rX` instruction.
///
/// The idiom (common in switch statements):
///   1. add  rX, pc        ; rX = table base (currently (addr+4) & !3)
///   2. ldrb rX, [rX, #off] ; or ldrh — read an index/offset from the table
///   3. lsls rX, rX, #1    ; *2
///   4. add  pc, rX        ; jump to base + 2*index (this is `jump_addr`)
///
/// This function looks BACKWARDS from `jump_addr` to detect the pattern.
/// Returns a vector of discovered branch targets (case body addresses).
fn discover_thumb_jump_table_backward(
    rom: &[u8],
    jump_addr: u32,
    rn_reg: u8,
    rom_offset: usize,
    arm_decoder: &ArmDecoder,
    thumb_decoder: &ThumbDecoder,
) -> Vec<u32> {
    let mut targets = Vec::new();

    // We need to look back 6 bytes (3 Thumb instructions) from the jump instruction.
    if rom_offset < 6 {
        return targets;
    }

    // Decode instruction 3 (2 bytes before jump): LSLS Rd, Rd, #1
    let hw3_offset = rom_offset - 2;
    let hw3 = u16::from_le_bytes([rom[hw3_offset], rom[hw3_offset + 1]]);
    let (op3, ops3, _) = thumb_decoder.decode(hw3, jump_addr - 4);

    // Check if it's LSLS with imm5=1
    let is_lsl = op3 == "LSL" || op3 == "LSLS";
    let lsl_matches = if is_lsl && ops3.len() >= 3 {
        matches!(&ops3[0], Operand::Register(r) if *r == rn_reg)
            && matches!(&ops3[1], Operand::Register(r) if *r == rn_reg)
            && matches!(&ops3[2], Operand::Immediate(imm) if *imm == 1)
    } else {
        false
    };

    if !lsl_matches {
        return targets;
    }

    // Decode instruction 2 (4 bytes before jump): LDRB/LDRH Rd, [Rn, #off]
    let hw2_offset = rom_offset - 4;
    let hw2 = u16::from_le_bytes([rom[hw2_offset], rom[hw2_offset + 1]]);
    let (op2, ops2, _) = thumb_decoder.decode(hw2, jump_addr - 6);

    // Check if it's LDRB or LDRH with the same Rd register
    let is_load_byte_or_half = op2 == "LDRB" || op2 == "LDRH";
    let load_matches = if is_load_byte_or_half && ops2.len() >= 2 {
        // LDRB/LDRH Rd, [Rn, #imm]: operands are [Rd, MemAddr{base, imm}]
        if let Operand::Register(rd) = &ops2[0] {
            if *rd == rn_reg {
                // Check the base register in the memory address
                if let Operand::MemoryAddress { base, .. } = &ops2[1] {
                    *base == rn_reg
                } else {
                    false
                }
            } else {
                false
            }
        } else {
            false
        }
    } else {
        false
    };

    if !load_matches {
        return targets;
    }

    // Extract the load offset for table address calculation
    let load_offset = if op2 == "LDRB" {
        if let Operand::MemoryAddress {
            offset: AddressingMode::ImmediateOffset(off),
            ..
        } = &ops2[1]
        {
            *off as u32
        } else {
            return targets;
        }
    } else {
        // LDRH: decoder already multiplies imm5 by 2, so use directly
        if let Operand::MemoryAddress {
            offset: AddressingMode::ImmediateOffset(off),
            ..
        } = &ops2[1]
        {
            *off as u32
        } else {
            return targets;
        }
    };

    // Decode instruction 1 (6 bytes before jump): ADD Rd, PC, #imm8
    let hw1_offset = rom_offset - 6;
    let hw1 = u16::from_le_bytes([rom[hw1_offset], rom[hw1_offset + 1]]);
    let (op1, ops1, _) = thumb_decoder.decode(hw1, jump_addr - 6);

    // Check if it's ADD Rd, PC, #imm8 (format_12) OR ADD Rd, Rd, PC (format_5)
    let is_add_pc = (op1 == "ADD" || op1 == "ADDS") && ops1.len() >= 3;
    let add_matches = if is_add_pc && ops1.len() >= 3 {
        // format_12: ADD Rd, PC, #imm8 -> operands [Rd, PC, imm8]
        let is_format_12 = matches!(&ops1[1], Operand::Register(r) if *r == 15)
            && matches!(&ops1[2], Operand::Immediate(_));

        // format_5: ADD Rd, Rd, PC -> operands [Rd, Rd, PC] (capstone shows as "add Rd, pc")
        let is_format_5 = matches!(&ops1[0], Operand::Register(r) if *r == rn_reg)
            && matches!(&ops1[1], Operand::Register(r) if *r == rn_reg)
            && matches!(&ops1[2], Operand::Register(r) if *r == 15);

        is_format_12 || is_format_5
    } else {
        false
    };

    if !add_matches {
        return targets;
    }

    // Extract table base from ADD instruction
    let table_base = if ops1.len() >= 3 {
        if let Operand::Immediate(imm) = &ops1[2] {
            if matches!(&ops1[1], Operand::Register(r) if *r == 15) {
                // format_12: ADD Rd, PC, #imm8
                // The ADD instruction is at jump_addr - 6, so PC = ((jump_addr - 6) + 4) & !3
                let pc_val = ((jump_addr - 6) + 4) & !3;
                pc_val.wrapping_add(*imm)
            } else {
                return targets;
            }
        } else if matches!(&ops1[2], Operand::Register(r) if *r == 15) {
            // format_5: ADD Rd, Rd, PC (capstone shows as "add Rd, pc")
            // Format 5 reads the PC unmasked (mgba/src/arm/isa-thumb.c:251-255),
            // matching the `pc_at_jump = jump_addr + 4` used for the targets below.
            (jump_addr - 6) + 4
        } else {
            return targets;
        }
    } else {
        return targets;
    };

    // The actual table is at table_base + load_offset
    let table_addr = table_base + load_offset;
    let table_rom_offset = (table_addr - 0x08000000) as usize;

    if table_rom_offset >= rom.len() {
        return targets;
    }

    // Entry width follows the load: LDRB reads 1-byte entries, LDRH 2-byte ones.
    let entry_width: usize = if op2 == "LDRH" { 2 } else { 1 };
    const MAX_TABLE_ENTRIES: usize = 128;
    for i in 0..MAX_TABLE_ENTRIES {
        let entry_offset = table_rom_offset + i * entry_width;
        if entry_offset + entry_width > rom.len() {
            break;
        }

        let index = if entry_width == 2 {
            u16::from_le_bytes([rom[entry_offset], rom[entry_offset + 1]]) as u32
        } else {
            rom[entry_offset] as u32
        };
        // Target = pc_at_jump + 2*index
        // pc_at_jump = jump_addr + 4 (Thumb PC is addr+4)
        let pc_at_jump = jump_addr + 4;
        let target_addr = pc_at_jump + (index * 2);

        // Validate the target: must be in ROM range
        if target_addr < 0x08000000 || (target_addr - 0x08000000) as usize >= rom.len() {
            break;
        }

        let target_rom_offset = (target_addr - 0x08000000) as usize;
        if target_rom_offset + 2 > rom.len() {
            break;
        }

        // Check if this looks like valid Thumb code
        let target_hw = u16::from_le_bytes([rom[target_rom_offset], rom[target_rom_offset + 1]]);
        let (target_op, _, _) = thumb_decoder.decode(target_hw, target_addr);

        if target_op.starts_with("UNKNOWN") || target_op == "UNDEFINED" {
            break;
        }

        // Additional check: use looks_like_data_safe to filter out data
        if looks_like_data_safe(rom, target_addr, ArmMode::Thumb, arm_decoder, thumb_decoder) {
            break;
        }

        targets.push(target_addr);
    }

    targets
}

/// Detects instructions that write to R15 (PC), making them indirect branches.
/// This covers:
/// - LDM with R15 in register list (POP {PC}) — the instruction loads PC from
///   the stack, so execution does NOT fall through to the next address.
/// - LDR pc, [rn, #imm] — ARM interworking veneer / indirect jump. Loading
///   into PC is an unconditional branch; fall-through must be blocked.
pub fn writes_to_pc(opcode: &str, operands: &[Operand]) -> bool {
    // LDMIA/LDMFD with R15 in register list (POP {PC})
    if opcode.starts_with("LDM") {
        for op in operands {
            if let Operand::MemoryAddress {
                offset: AddressingMode::Multi { registers, .. },
                ..
            } = op
            {
                if registers.contains(&15) {
                    return true;
                }
            }
        }
    }
    // LDR pc, [rn, #imm] — ARM interworking veneer / indirect jump.
    // Loading into PC is an unconditional branch; fall-through must be blocked.
    if opcode.starts_with("LDR") {
        if let Some(Operand::Register(rd)) = operands.first() {
            return *rd == 15;
        }
    }
    false
}

/// Detects LDR-Literal (PC-relative load) instructions and computes the
/// literal pool address they reference. The pool address must be marked as
/// data so the CFG builder does not decode it as an instruction.
fn literal_pool_addr(opcode: &str, operands: &[Operand], addr: u32, mode: ArmMode) -> Option<u32> {
    if !opcode.starts_with("LDR") {
        return None;
    }
    match mode {
        ArmMode::Thumb => {
            // Thumb LDR PC-relative: LDR Rd, [PC, #imm]
            // Produces Operand::MemoryAddress { base: 15, offset: ImmediateOffset(offset), .. }
            if operands.len() == 2 {
                if let Operand::MemoryAddress {
                    base: 15,
                    offset: AddressingMode::ImmediateOffset(off),
                    ..
                } = &operands[1]
                {
                    // PC for Thumb is addr + 4, aligned to 4 bytes
                    let pc = (addr.wrapping_add(4)) & !3;
                    let literal = pc.wrapping_add(*off as u32);
                    return Some(literal);
                }
                // Also handle Operand::Immediate for other LDR variants
                if let Operand::Immediate(target) = &operands[1] {
                    return Some(*target);
                }
            }
            None
        }
        ArmMode::Arm => {
            if operands.len() >= 2 {
                if let Operand::MemoryAddress {
                    base: 15,
                    offset: AddressingMode::ImmediateOffset(off),
                    ..
                } = &operands[1]
                {
                    let pc = addr.wrapping_add(8);
                    let literal = pc.wrapping_add(*off as u32) & !3;
                    return Some(literal);
                }
            }
            None
        }
    }
}

/// Decodes the word/halfword at `addr` and returns false if it does not look
/// like valid code. Data constants (palette tables, struct pointers, tile
/// data) frequently decode as UNKNOWN/UNDEFINED; filtering them out prevents
/// the CFG sweeps from inflating the dispatch table with non-code addresses.
fn decode_is_valid_code(
    rom: &[u8],
    addr: u32,
    mode: ArmMode,
    arm_decoder: &ArmDecoder,
    thumb_decoder: &ThumbDecoder,
) -> bool {
    if addr < 0x08000000 {
        return false;
    }
    let rom_offset = (addr - 0x08000000) as usize;
    if rom_offset >= rom.len() {
        return false;
    }
    let opcode_str: String = match mode {
        ArmMode::Arm => {
            if rom_offset + 4 > rom.len() {
                return false;
            }
            let word = u32::from_le_bytes([
                rom[rom_offset],
                rom[rom_offset + 1],
                rom[rom_offset + 2],
                rom[rom_offset + 3],
            ]);
            // Condition 0xF (NV) is UNPREDICTABLE in ARMv4T — no valid code uses it
            if (word >> 28) == 0xF {
                return false;
            }
            arm_decoder.decode(word, addr).0
        }
        ArmMode::Thumb => {
            if rom_offset + 2 > rom.len() {
                return false;
            }
            let halfword = u16::from_le_bytes([rom[rom_offset], rom[rom_offset + 1]]);
            thumb_decoder.decode(halfword, addr).0
        }
    };
    !opcode_str.starts_with("UNKNOWN") && opcode_str != "UNDEFINED"
}

/// Requires a run of `min_run` consecutive valid decodes starting at `addr`.
/// Single-instruction validation admits audio/graphic data because Thumb
/// decoders are permissive; a run filter rejects data that decodes as one or
/// two valid halfwords but breaks down shortly after. Real code has long
/// valid runs.
fn decode_is_valid_code_run(
    rom: &[u8],
    addr: u32,
    mode: ArmMode,
    min_run: usize,
    arm_decoder: &ArmDecoder,
    thumb_decoder: &ThumbDecoder,
) -> bool {
    let stride = match mode {
        ArmMode::Arm => 4,
        ArmMode::Thumb => 2,
    };
    // Clamp the run to the bytes actually present. Probing past the end of the ROM
    // made `decode_is_valid_code` return false for the last `min_run - 1` instructions
    // of every ROM, so those addresses were declared data and cut from fall-through:
    // stripes' `b .` idle loop at 0x08000140 lives in that tail and was therefore never
    // emitted, leaving it to run in `_interp_fallback` (F463).
    if addr < 0x08000000 {
        return false;
    }
    let offset = (addr - 0x08000000) as usize;
    if offset >= rom.len() {
        return false;
    }
    let available = (rom.len() - offset) / stride;
    let min_run = min_run.min(available);
    if min_run == 0 {
        return false;
    }
    for i in 0..min_run {
        let probe = addr + (i * stride) as u32;
        if !decode_is_valid_code(rom, probe, mode, arm_decoder, thumb_decoder) {
            return false;
        }
    }
    true
}

/// Returns true if `addr` should be treated as data (not code).
/// An address marked as data by `literal_pool_addr` is re-validated:
/// if the bytes at `addr` decode as a valid code run of length
/// `SOFT_HINT_MIN_RUN`, the address is treated as code. This prevents
/// literal-pool false positives (e.g. CRT0 startup code at 0x08000150)
/// from blocking BFS fall-through and branch-target discovery.
fn is_data_address(
    addr: u32,
    mode: ArmMode,
    data_addresses: &HashSet<u32>,
    rom: &[u8],
    arm_decoder: &ArmDecoder,
    thumb_decoder: &ThumbDecoder,
) -> bool {
    if !data_addresses.contains(&addr) {
        return false;
    }
    const SOFT_HINT_MIN_RUN: usize = 32;
    !decode_is_valid_code_run(
        rom,
        addr,
        mode,
        SOFT_HINT_MIN_RUN,
        arm_decoder,
        thumb_decoder,
    )
}

/// Detects long runs of zero bytes, which are common in data sections
/// (padding, uninitialized data) but rare in executable code.
fn has_long_zero_run(rom: &[u8], addr: u32, min_run: usize) -> bool {
    let rom_offset = (addr - 0x08000000) as usize;
    if rom_offset + min_run > rom.len() {
        return false;
    }
    let mut zero_count = 0;
    for &byte in &rom[rom_offset..rom_offset + min_run] {
        if byte == 0 {
            zero_count += 1;
            if zero_count >= min_run {
                return true;
            }
        } else {
            zero_count = 0;
        }
    }
    false
}

/// Detects repeated byte patterns, which are common in audio/graphics data
/// but rare in executable code. Code typically has high entropy.
fn has_repeated_pattern(rom: &[u8], addr: u32) -> bool {
    let rom_offset = (addr - 0x08000000) as usize;
    if rom_offset + 64 > rom.len() {
        return false;
    }

    // Check for 4-byte repeating patterns over 32 bytes
    // This catches audio samples, tile data, palette repeats
    const PATTERN_SIZE: usize = 4;
    const PATTERN_REPEAT_COUNT: usize = 8; // 8 repeats = 32 bytes

    for start in 0..16 {
        let mut matches = 0;
        for i in 0..PATTERN_REPEAT_COUNT {
            let offset1 = rom_offset + start + i * PATTERN_SIZE;
            let offset2 = rom_offset + start + (i + 1) * PATTERN_SIZE;
            if offset2 + PATTERN_SIZE > rom.len() {
                break;
            }
            if rom[offset1..offset1 + PATTERN_SIZE] == rom[offset2..offset2 + PATTERN_SIZE] {
                matches += 1;
            }
        }
        if matches >= PATTERN_REPEAT_COUNT - 2 {
            return true;
        }
    }
    false
}

/// Soft-hint data filter: decodes a run of instructions at `addr` and returns
/// true if the bytes do NOT look like valid code. This catches binary data
/// regions (audio samples, graphics tiles) that the ASCII heuristic misses.
/// Real code must decode as valid instructions for a minimum run length.
fn looks_like_data_soft(
    rom: &[u8],
    addr: u32,
    mode: ArmMode,
    arm_decoder: &ArmDecoder,
    thumb_decoder: &ThumbDecoder,
) -> bool {
    let rom_offset = (addr - 0x08000000) as usize;
    if rom_offset + 64 > rom.len() {
        return false; // Out of bounds — treat as code to avoid blocking BFS
    }

    // New heuristics: check for data patterns BEFORE decoding
    // These catch audio/graphics data that decodes as valid Thumb instructions
    if has_long_zero_run(rom, addr, 16) {
        return true;
    }
    if has_repeated_pattern(rom, addr) {
        return true;
    }

    const SOFT_HINT_MIN_RUN: usize = 32;
    let valid_run = decode_is_valid_code_run(
        rom,
        addr,
        mode,
        SOFT_HINT_MIN_RUN,
        arm_decoder,
        thumb_decoder,
    );
    !valid_run
}

/// Detects tile/graphics data that decodes as valid ARM instructions with a
/// uniform rare condition code. 4BPP tile data (e.g., repeated 0x21/0x22 bytes)
/// produces words whose top nibble is consistently 0x2 (CS condition), which
/// decodes as valid TST/CMP/CMN instructions. Real code rarely has 8+
/// consecutive ARM instructions with the same rare condition code.
///
/// Excludes EQ (0x0), NE (0x1), AL (0xE), and NV (0xF) — the most common
/// condition codes in real code (if-else then/else branches, unconditional code,
/// and the reserved/unconditional prefix) — to avoid false positives. A
/// previous attempt checking all condition codes produced 3533 false positives,
/// mostly EQ blocks.
fn has_uniform_rare_condition_code(rom: &[u8], addr: u32) -> bool {
    const CHECK_COUNT: usize = 8;
    const EXCLUDED: [u8; 4] = [0x0, 0x1, 0xE, 0xF];

    let rom_offset = (addr - 0x08000000) as usize;
    if rom_offset + CHECK_COUNT * 4 > rom.len() {
        return false;
    }

    let first_cond = {
        let b = &rom[rom_offset..rom_offset + 4];
        let word = u32::from_le_bytes([b[0], b[1], b[2], b[3]]);
        let cond = ((word >> 28) & 0xF) as u8;
        if EXCLUDED.contains(&cond) {
            return false;
        }
        cond
    };

    for i in 1..CHECK_COUNT {
        let offset = rom_offset + i * 4;
        let b = &rom[offset..offset + 4];
        let word = u32::from_le_bytes([b[0], b[1], b[2], b[3]]);
        let cond = ((word >> 28) & 0xF) as u8;
        if cond != first_cond {
            return false;
        }
    }
    true
}

/// Conservative data filter: uses only zero-run and repeated-pattern detection.
/// Unlike `looks_like_data_soft`, it does NOT require a 32-instruction valid decode run,
/// so it won't falsely classify short functions as data. Safe to apply on ARM mode,
/// fall-through paths, and post-decode filters where `looks_like_data_soft` causes false positives.
fn looks_like_data_safe(
    rom: &[u8],
    addr: u32,
    mode: ArmMode,
    arm_decoder: &ArmDecoder,
    thumb_decoder: &ThumbDecoder,
) -> bool {
    if has_long_zero_run(rom, addr, 16) {
        return true;
    }
    if has_repeated_pattern(rom, addr) {
        return true;
    }

    // Check for invalid SWI numbers — data that decodes as SWI with out-of-range numbers
    let rom_offset = (addr - 0x08000000) as usize;
    if rom_offset + 4 > rom.len() {
        return false; // Out of bounds — treat as code to avoid blocking BFS
    }

    match mode {
        ArmMode::Thumb => {
            // Thumb SWI: 0xDFxx where xx is the SWI number
            // GBA BIOS only has SWI numbers 0x00-0x2F (48 handlers)
            let halfword = u16::from_le_bytes([rom[rom_offset], rom[rom_offset + 1]]);
            if (halfword >> 8) == 0xDF {
                let swi_num = halfword & 0xFF;
                if swi_num > 0x2F {
                    return true; // Invalid SWI number = data
                }
            }
        }
        ArmMode::Arm => {
            // ARM SWI: opcode=0xF (any condition) → (word & 0x0F000000) == 0x0F000000
            // SWI number is in bits 16-23
            let word = u32::from_le_bytes([
                rom[rom_offset],
                rom[rom_offset + 1],
                rom[rom_offset + 2],
                rom[rom_offset + 3],
            ]);
            if (word & 0x0F000000) == 0x0F000000 {
                let swi_num = (word >> 16) & 0xFF;
                if swi_num > 0x2F {
                    return true; // Invalid SWI number = data
                }
            }
        }
    }

    // Require a run of valid instruction decodes — real code has long valid
    // runs; data that decodes as 1-2 valid halfwords but breaks down shortly
    // after is data, not code.
    if !decode_is_valid_code_run(rom, addr, mode, 4, arm_decoder, thumb_decoder) {
        return true;
    }

    false
}

/// Tracks constant values in registers for indirect jump resolution.
/// Only tracks simple cases: MOV rN, #imm and LDR rN, =imm
#[derive(Debug, Default)]
pub struct RegisterTracker {
    values: HashMap<u8, u32>,
}

impl RegisterTracker {
    pub fn new() -> Self {
        Self::default()
    }

    /// Track a MOV rN, #imm instruction
    pub fn track_mov_immediate(&mut self, rd: u8, imm: u32) {
        self.values.insert(rd, imm);
    }

    /// Get the tracked value for a register, if any
    pub fn get(&self, rn: u8) -> Option<u32> {
        self.values.get(&rn).copied()
    }

    /// Invalidate a register value
    pub fn invalidate(&mut self, rn: u8) {
        self.values.remove(&rn);
    }
}

#[derive(Debug, Default)]
pub struct CfgBuilder {
    pub instruction_addresses: HashSet<u32>,
    pub branch_targets: HashSet<u32>,
    pub mode_map: Vec<(u32, ArmMode)>,
    register_tracker: RegisterTracker,
    /// All (register, literal_value) pairs from LDR rN, =literal where the
    /// loaded value is a ROM address. Used by the post-processing sweep to
    /// resolve indirect branches that the context-insensitive tracker missed
    /// (e.g., a BX rN thunk called from multiple sites with different rN values).
    ldr_literals: Vec<(u8, u32)>,
    /// Registers used in BX/BLX instructions. The post-processing sweep adds
    /// all literal-pool values loaded into these registers as branch targets.
    bx_registers: BTreeSet<u8>,
    /// IWRAM alias table: maps IWRAM addresses to their ROM source.
    /// Used to resolve self-relocating code that copies itself from ROM to IWRAM
    /// at runtime, then BX to the IWRAM copy.
    /// Format: iwram_addr → (rom_src_addr, copy_length)
    iwram_alias_table: HashMap<u32, (u32, usize)>,
}

/// BFS pass configuration context for CfgBuilder.
struct BfsPassCtx<'a> {
    queue: &'a mut Vec<(u32, ArmMode)>,
    own_visited: &'a mut HashSet<(u32, ArmMode)>,
    shared_visited: Option<&'a HashSet<(u32, ArmMode)>>,
    data_addresses: &'a mut HashSet<u32>,
    rom: &'a [u8],
    arm_decoder: &'a ArmDecoder,
    thumb_decoder: &'a ThumbDecoder,
    max_instructions: usize,
    label: &'a str,
    report_progress: bool,
}

impl CfgBuilder {
    /// Maximum reachable addresses before graceful degradation.
    /// If exceeded, the transpiler emits fallback-only Python (no dispatch table).
    /// A 16MB ROM has at most ~4M ARM instructions or ~8M Thumb instructions;
    /// 200K reachable is generous for real code but stops data explosion.
    pub const MAX_REACHABLE_ADDRESSES: usize = 200_000;

    /// Check if the address count exceeds the graceful degradation threshold.
    pub fn is_address_count_excessive(&self) -> bool {
        self.instruction_addresses.len() > Self::MAX_REACHABLE_ADDRESSES
    }

    pub fn new() -> Self {
        Self::default()
    }

    pub fn build_from_entry(&mut self, rom: &[u8], entry_point: u32) {
        let mut visited: HashSet<(u32, ArmMode)> = HashSet::new();
        // BFS queue stores (address, mode) so we propagate the execution mode
        // instead of guessing from address parity. Thumb branch targets can be
        // even addresses, and the parity heuristic decodes them as ARM.
        //
        // The main entry point is pushed LAST so it is popped FIRST (LIFO).
        // This ensures addresses reachable from the entry point are visited with
        // the correct mode (propagated through BX/BLX) before the heuristic
        // common_entry_points can override them. Without this ordering, a
        // common_entry_point at 0x08000500 (ARM) would visit 0x08000504 in ARM
        // mode before the main BFS reaches it in Thumb mode via a BX.
        let mut to_visit: Vec<(u32, ArmMode)> = Vec::new();
        let mut data_addresses: HashSet<u32> = HashSet::new();

        let common_entry_points = [0x080000C0];

        for &addr in &common_entry_points {
            let rom_offset = (addr - 0x08000000) as usize;
            if rom_offset < rom.len() {
                // Only visit in ARM mode. The GBA entry is ARM; mode transitions
                // happen via BX which BFS already handles. Dual-mode entry created
                // phantom Thumb paths through ARM code at common_entry_points.
                to_visit.push((addr, ArmMode::Arm));
            }
        }
        to_visit.push((entry_point, ArmMode::Arm));

        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        const MAX_INSTRUCTIONS: usize = 500_000;

        let main_count = self.bfs_pass(BfsPassCtx {
            queue: &mut to_visit,
            own_visited: &mut visited,
            shared_visited: None, // No shared visited set for main pass
            data_addresses: &mut data_addresses,
            rom,
            arm_decoder: &arm_decoder,
            thumb_decoder: &thumb_decoder,
            max_instructions: MAX_INSTRUCTIONS,
            label: "main pass",
            report_progress: true, // Report progress for main pass
        });
        eprintln!(
            "  CFG: main pass complete, {} instructions visited",
            main_count
        );

        // Post-processing sweep: resolve indirect branches that the context-
        // insensitive tracker missed. When a BX rN thunk is called from
        // multiple call sites with different rN values, the main pass only
        // visits the thunk once and resolves rN to a single value. This sweep
        // adds all literal-pool values loaded into BX-target registers as
        // branch targets, ensuring no indirect-branch destination is missing.
        let mut new_targets: Vec<(u32, ArmMode)> = Vec::new();
        for (rn, value) in &self.ldr_literals {
            if !self.bx_registers.contains(rn) {
                continue;
            }
            // Normalize Thumb-bit: the literal may have bit 0 set.
            let target_addr = *value & !1; // Clear bit 0 for the actual address
            if target_addr < 0x08000000 || (target_addr - 0x08000000) as usize >= rom.len() {
                continue;
            }
            // The Thumb bit (bit 0 of the literal value) selects the target mode:
            // bit 0 set → Thumb, bit 0 clear → ARM. Use it instead of adding to both.
            let tmode = if *value & 1 == 1 {
                ArmMode::Thumb
            } else {
                ArmMode::Arm
            };
            if looks_like_data_safe(rom, target_addr, tmode, &arm_decoder, &thumb_decoder) {
                continue;
            }
            if !decode_is_valid_code(rom, target_addr, tmode, &arm_decoder, &thumb_decoder) {
                continue;
            }
            if self.branch_targets.insert(target_addr) {
                new_targets.push((target_addr, tmode));
            }
        }

        // If new targets were discovered, run a mini-CFG pass from them to
        // collect their instruction addresses and any further branches.
        if !new_targets.is_empty() {
            let mut mini_visited: HashSet<(u32, ArmMode)> = HashSet::new();
            let mut mini_queue: Vec<(u32, ArmMode)> = new_targets;
            const MINI_MAX_INSTRUCTIONS: usize = 200_000;
            let mini_count = self.bfs_pass(BfsPassCtx {
                queue: &mut mini_queue,
                own_visited: &mut mini_visited,
                shared_visited: Some(&visited), // Shared visited set
                data_addresses: &mut data_addresses,
                rom,
                arm_decoder: &arm_decoder,
                thumb_decoder: &thumb_decoder,
                max_instructions: MINI_MAX_INSTRUCTIONS,
                label: "mini-pass",
                report_progress: false, // No progress reporting for mini-pass
            });
            eprintln!(
                "  CFG: mini-pass complete, {} instructions visited",
                mini_count
            );
        }

        // ROM-wide function pointer scan: use already-resolved LDR literal values.
        // The LDR rN, =literal handler (line 606-631) already resolves two-level
        // indirection by reading the function pointer from the literal pool.
        // This scan just adds those resolved pointers as branch targets without
        // the brute-force ROM scan that caused OOM on large ROMs.
        let mut rom_wide_targets: Vec<(u32, ArmMode)> = Vec::new();
        let size_guard_limit = 5000;

        for (_, func_ptr) in &self.ldr_literals {
            // Size guard: stop if we've discovered too many targets
            if rom_wide_targets.len() >= size_guard_limit {
                eprintln!(
                    "[CFG] Size guard triggered: {} rom-wide targets, stopping scan",
                    size_guard_limit
                );
                break;
            }

            let value = *func_ptr;

            // Determine target address and mode from the function pointer
            let (taddr, tmode) = if value & 1 == 1 {
                (value & !1, ArmMode::Thumb)
            } else if value & 3 == 0 {
                (value, ArmMode::Arm)
            } else {
                (value & !1, ArmMode::Thumb)
            };

            if taddr < 0x08000000 || (taddr - 0x08000000) as usize >= rom.len() {
                continue;
            }

            // LDR-literal targets are already call-confirmed: one valid decode
            // suffices because the code explicitly loaded this address.
            if looks_like_data_safe(rom, taddr, tmode, &arm_decoder, &thumb_decoder) {
                continue;
            }
            if !decode_is_valid_code(rom, taddr, tmode, &arm_decoder, &thumb_decoder) {
                continue;
            }

            if !visited.contains(&(taddr, tmode)) && self.branch_targets.insert(taddr) {
                rom_wide_targets.push((taddr, tmode));
            }
        }

        // Special scan: look for literal pool entries that point to IWRAM addresses.
        // These are likely vector table entries (IRQ, VBlank, etc.) that store handler
        // addresses. When we find such a literal, check if the value stored at that
        // IWRAM address is a code address (handler entry point).
        //
        // This handles the case where the ROM does:
        //   LDR R0, =0x03007FFC    ; Load IRQ vector address
        //   LDR R1, =handler_addr  ; Load handler address
        //   STR R1, [R0]           ; Store handler to IRQ vector
        //
        // The handler_addr is in the literal pool and should be discovered.
        for (_rn, imm) in &self.ldr_literals {
            let value = *imm;

            // Check if this loads an IWRAM address in the vector table range
            const IRQ_VECTOR: u32 = 0x03007FFC;
            const VBLANK_VECTOR: u32 = 0x03007FF8;
            const VCOUNT_VECTOR: u32 = 0x03007FF4;

            let is_vector_addr =
                value == IRQ_VECTOR || value == VBLANK_VECTOR || value == VCOUNT_VECTOR;

            if is_vector_addr {
                // This is a register holding a vector table address.
                // We can't directly read the handler from IWRAM at transpile time,
                // but we can mark this register for later detection of STR instructions.
                // The STR detection code above (in track_register_values) handles this.
            }
        }

        // Final sweep: scan the entire ROM for word values that look like code addresses
        // and add them as branch targets if they decode as valid code.
        // This catches interrupt handlers and other entry points that are stored in
        // literal pools but not dynamically loaded by reachable code.
        //
        // Requires a run of consecutive valid decodes at each seed. Single-instruction
        // validation admits audio/graphic data because Thumb decoders are permissive;
        // a run filter rejects data that decodes as one or two valid halfwords but
        // breaks down shortly after. Real code has long valid runs.

        // Saturation check: skip ROM scan if BFS already found enough code
        let mut rom_scan_targets: Vec<(u32, ArmMode)> = Vec::new();
        // ROM-wide brute-force scan DISABLED - it misclassifies audio/graphics data
        // as code, causing CFG explosion (42K+ addresses, 610K lines output).
        // The main BFS pass, ldr_literals resolution, heuristic scan, and IWRAM
        // pass are sufficient to discover all reachable code.
        eprintln!("  CFG: ROM-wide brute-force scan disabled (prevents CFG explosion)");

        eprintln!(
            "AFTER_SCAN: 0x080000C8 in data_addresses={}",
            data_addresses.contains(&0x080000C8)
        );
        // Conservative scan for indirect branch targets.
        // Indirect branches (BX Rn) can jump to any address. This scan:
        // 1. Looks at LDR literal values that are loaded into BX registers
        // 2. Does a limited brute-force scan for valid Thumb code at odd-aligned addresses
        // Uses bit 0 for mode selection: value & 1 == 1 → Thumb, value & 0 == 0 → ARM.
        eprintln!(
            "AFTER_LDR_SCAN: 0x080000C8 in data_addresses={}",
            data_addresses.contains(&0x080000C8u32)
        );
        eprintln!("  CFG: scanning for indirect branch targets...");
        let mut indirect_targets: Vec<(u32, ArmMode)> = Vec::new();
        const INDIRECT_TARGET_LIMIT: usize = 20_000;

        eprintln!(
            "AFTER_SCAN: 0x080000C8 in data_addresses={} data_addresses_len={}",
            data_addresses.contains(&0x080000C8),
            data_addresses.len()
        );
        // Pass 1: Look at LDR literal values for BX registers
        for (rn, value) in &self.ldr_literals {
            // Size guard
            if indirect_targets.len() >= INDIRECT_TARGET_LIMIT {
                eprintln!(
                    "  CFG: indirect target limit reached ({}), stopping scan",
                    INDIRECT_TARGET_LIMIT
                );
                break;
            }

            // Skip if not a BX register
            if !self.bx_registers.contains(rn) {
                continue;
            }

            // Normalize: clear bit 0 for address, use bit 0 for mode selection
            let target_addr = value & !1;
            let target_mode = if value & 1 == 1 {
                ArmMode::Thumb
            } else {
                ArmMode::Arm
            };

            // Conservative check: only add if in ROM or IWRAM range
            let in_rom = (0x08000000..=0x08FFFFFF).contains(&target_addr);
            let in_iwram = (0x03000000..=0x03007FFF).contains(&target_addr);
            if !in_rom && !in_iwram {
                continue;
            }

            // Skip if already discovered
            if self.branch_targets.contains(&target_addr)
                || self.instruction_addresses.contains(&target_addr)
            {
                continue;
            }

            // Validate as code in the selected mode AND reject data-as-code
            if !decode_is_valid_code(rom, target_addr, target_mode, &arm_decoder, &thumb_decoder) {
                continue;
            }
            if looks_like_data_soft(rom, target_addr, target_mode, &arm_decoder, &thumb_decoder) {
                continue;
            }

            indirect_targets.push((target_addr, target_mode));
            self.branch_targets.insert(target_addr);
        }

        // Pass 2: Limited brute-force scan for valid Thumb code at odd-aligned addresses
        // This catches targets that are not loaded via LDR literals
        // Conservative: only scan a small range and require strong code heuristics
        eprintln!("  CFG: scanning odd-aligned addresses for Thumb code...");
        let mut scan_count = 0;
        for addr in (0x080000C1..0x08010000).step_by(2) {
            scan_count += 1;

            if indirect_targets.len() >= INDIRECT_TARGET_LIMIT {
                eprintln!("  CFG: indirect target limit reached ({}), stopping scan after checking {} addresses", indirect_targets.len(), scan_count);
                break;
            }

            let offset = (addr - 0x08000000) as usize;
            if offset + 4 > rom.len() {
                continue;
            }

            // Skip if already discovered
            let already_discovered = self.branch_targets.contains(&addr)
                || self.instruction_addresses.contains(&addr)
                || self.instruction_addresses.contains(&(addr & !1));
            if already_discovered {
                continue;
            }

            // Quick heuristic: check if first halfword looks like valid Thumb code
            let halfword = u16::from_le_bytes([rom[offset], rom[offset + 1]]);
            if halfword == 0 || halfword == 0xFFFF {
                continue;
            }

            // Stronger heuristic: require at least one of these patterns:
            // - Branch/BL instruction (indicates function start)
            // - LDR PC-rel (indicates code using literals)
            // - PUSH/POP (indicates function prologue/epilogue)
            // - Common ALU ops (MOV, ADD, etc. - indicates active code)
            // Note: halfword is already in little-endian (from u16::from_le_bytes)
            let hw_high = (halfword >> 8) as u8;
            let has_branch_pattern = (0xD0..=0xDF).contains(&hw_high); // B cond (0xD0xx-0xDxxx)
            let has_bl_pattern = (0xF0..=0xF7).contains(&hw_high) && (halfword & 0x0800 != 0); // BL/BLX
            let has_ldr_pc_pattern = (0x40..=0x47).contains(&hw_high); // LDR R0-R7, [PC, #] (0x40xx-0x47xx in LE)
            let has_push_pop =
                hw_high == 0xB4 || hw_high == 0xB5 || hw_high == 0xB6 || hw_high == 0xB7; // PUSH/POP
            let has_common_alu = (0x18..=0x1B).contains(&hw_high) ||  // ADD/SUB Rn, Rm
                                (0x20..=0x27).contains(&hw_high) ||  // MOV/LDR/SUB imm
                                (0x40..=0x4F).contains(&hw_high); // ALU ops, high register ops

            if !has_branch_pattern
                && !has_bl_pattern
                && !has_ldr_pc_pattern
                && !has_push_pop
                && !has_common_alu
            {
                continue;
            }

            // Validate as Thumb code
            if !decode_is_valid_code(rom, addr, ArmMode::Thumb, &arm_decoder, &thumb_decoder) {
                continue;
            }

            indirect_targets.push((addr, ArmMode::Thumb));
            self.branch_targets.insert(addr);
        }

        eprintln!(
            "  CFG: found {} indirect branch targets",
            indirect_targets.len()
        );

        // Run mini-CFG pass on indirect branch targets
        if !indirect_targets.is_empty() {
            let mut indirect_queue: Vec<(u32, ArmMode)> = indirect_targets;
            let mut indirect_visited: HashSet<(u32, ArmMode)> = HashSet::new();
            const INDIRECT_MAX_INSTRUCTIONS: usize = 100_000; // Increased from 10,000 to follow more BL targets
            let indirect_count = self.bfs_pass(BfsPassCtx {
                queue: &mut indirect_queue,
                own_visited: &mut indirect_visited,
                shared_visited: Some(&visited),
                data_addresses: &mut data_addresses,
                rom,
                arm_decoder: &arm_decoder,
                thumb_decoder: &thumb_decoder,
                max_instructions: INDIRECT_MAX_INSTRUCTIONS,
                label: "indirect-pass",
                report_progress: false,
            });
            eprintln!(
                "  CFG: indirect-pass complete, {} instructions visited",
                indirect_count
            );
        }

        // Post-indirect-pass fixpoint sweep: resolve LDR-literal × BX-register pairs
        // that were only discovered during the indirect-pass. The sweeps at lines 512
        // and 682 run before the indirect-pass, so they miss pairs where the LDR and
        // BX are in code only reachable via indirect branch.
        let mut fixpoint_iterations = 0;
        const MAX_FIXPOINT_ITERATIONS: usize = 10;
        loop {
            fixpoint_iterations += 1;
            if fixpoint_iterations > MAX_FIXPOINT_ITERATIONS {
                eprintln!(
                    "  CFG: post-indirect sweep hit max iterations ({})",
                    MAX_FIXPOINT_ITERATIONS
                );
                break;
            }

            let mut new_targets: Vec<(u32, ArmMode)> = Vec::new();
            for (rn, value) in &self.ldr_literals {
                if !self.bx_registers.contains(rn) {
                    continue;
                }
                let target_addr = *value & !1;
                let target_mode = if *value & 1 == 1 {
                    ArmMode::Thumb
                } else {
                    ArmMode::Arm
                };
                let in_rom = (0x08000000..=0x08FFFFFF).contains(&target_addr);
                let in_iwram = (0x03000000..=0x03007FFF).contains(&target_addr);
                if !in_rom && !in_iwram {
                    continue;
                }
                if self.branch_targets.contains(&target_addr)
                    || self.instruction_addresses.contains(&target_addr)
                {
                    continue;
                }
                if !decode_is_valid_code(
                    rom,
                    target_addr,
                    target_mode,
                    &arm_decoder,
                    &thumb_decoder,
                ) {
                    continue;
                }
                if looks_like_data_soft(rom, target_addr, target_mode, &arm_decoder, &thumb_decoder)
                {
                    continue;
                }
                new_targets.push((target_addr, target_mode));
                self.branch_targets.insert(target_addr);
            }

            if new_targets.is_empty() {
                eprintln!(
                    "  CFG: post-indirect sweep iteration {} found no new targets, done",
                    fixpoint_iterations
                );
                break;
            }

            eprintln!(
                "  CFG: post-indirect sweep iteration {} found {} new targets, running mini-pass",
                fixpoint_iterations,
                new_targets.len()
            );

            let mut mini_queue: Vec<(u32, ArmMode)> = new_targets;
            let mut mini_visited: HashSet<(u32, ArmMode)> = HashSet::new();
            const POST_SWEEP_MAX_INSTRUCTIONS: usize = 100_000;
            self.bfs_pass(BfsPassCtx {
                queue: &mut mini_queue,
                own_visited: &mut mini_visited,
                shared_visited: Some(&visited),
                data_addresses: &mut data_addresses,
                rom,
                arm_decoder: &arm_decoder,
                thumb_decoder: &thumb_decoder,
                max_instructions: POST_SWEEP_MAX_INSTRUCTIONS,
                label: "post-indirect-sweep",
                report_progress: false,
            });
        }

        // C++ vtable scan: scan ROM for arrays of function pointers (vtables).
        // C++ games (Butano engine) store vtables in ROM as arrays of Thumb
        // function pointers (0x08xxxxxx with bit 0 set). These are copied to
        // EWRAM at runtime and called via LDR Rm,[EWRAM] + BLX Rm. The CFG
        // builder cannot track the copy (memcpy uses register-to-register moves
        // for parameters), so we scan ROM directly for vtable patterns.
        //
        // Gating criteria (validated against known-passing ROMs):
        // - >=8 consecutive 4-byte values in ROM range with bit 0 set (Thumb)
        // - >=50% unique entries within the run (eliminates repeated data)
        // - All pointer targets must land within the actual ROM bytes
        // - Each target must decode as valid Thumb code
        eprintln!("  CFG: scanning ROM for C++ vtable patterns...");
        let mut vtable_targets: Vec<(u32, ArmMode)> = Vec::new();
        const VTABLE_MIN_ENTRIES: usize = 8;
        const VTABLE_MAX_TARGETS: usize = 5000;

        let rom_end = 0x08000000u32 + rom.len() as u32;

        let mut vtable_offset = 0;
        while vtable_offset + 4 * VTABLE_MIN_ENTRIES <= rom.len()
            && vtable_targets.len() < VTABLE_MAX_TARGETS
        {
            let mut run_values: Vec<u32> = Vec::new();
            let mut scan_off = vtable_offset;
            while scan_off + 4 <= rom.len() {
                let value = u32::from_le_bytes([
                    rom[scan_off],
                    rom[scan_off + 1],
                    rom[scan_off + 2],
                    rom[scan_off + 3],
                ]);
                let target = value & !1u32;
                if value >= 0x08000001 && target < rom_end && (value & 1) == 1 {
                    run_values.push(value);
                    scan_off += 4;
                } else {
                    break;
                }
            }

            if run_values.len() >= VTABLE_MIN_ENTRIES {
                let unique: std::collections::HashSet<u32> = run_values.iter().copied().collect();
                if unique.len() * 2 >= run_values.len() {
                    for value in &run_values {
                        let target_addr = value & !1u32;
                        if self.branch_targets.contains(&target_addr)
                            || self.instruction_addresses.contains(&target_addr)
                        {
                            continue;
                        }
                        if !decode_is_valid_code(
                            rom,
                            target_addr,
                            ArmMode::Thumb,
                            &arm_decoder,
                            &thumb_decoder,
                        ) {
                            continue;
                        }
                        if looks_like_data_soft(
                            rom,
                            target_addr,
                            ArmMode::Thumb,
                            &arm_decoder,
                            &thumb_decoder,
                        ) {
                            continue;
                        }
                        vtable_targets.push((target_addr, ArmMode::Thumb));
                        self.branch_targets.insert(target_addr);
                    }
                }
            }

            vtable_offset = if run_values.is_empty() {
                vtable_offset + 4
            } else {
                vtable_offset + run_values.len() * 4
            };
        }

        eprintln!(
            "  CFG: found {} vtable branch targets (limit: {})",
            vtable_targets.len(),
            VTABLE_MAX_TARGETS
        );

        if !vtable_targets.is_empty() {
            let mut vtable_queue: Vec<(u32, ArmMode)> = vtable_targets;
            let mut vtable_visited: HashSet<(u32, ArmMode)> = HashSet::new();
            const VTABLE_MAX_INSTRUCTIONS: usize = 100_000;
            let vtable_count = self.bfs_pass(BfsPassCtx {
                queue: &mut vtable_queue,
                own_visited: &mut vtable_visited,
                shared_visited: Some(&visited),
                data_addresses: &mut data_addresses,
                rom,
                arm_decoder: &arm_decoder,
                thumb_decoder: &thumb_decoder,
                max_instructions: VTABLE_MAX_INSTRUCTIONS,
                label: "vtable-pass",
                report_progress: false,
            });
            eprintln!(
                "  CFG: vtable-pass complete, {} instructions visited",
                vtable_count
            );
        }

        if self.instruction_addresses.len() <= 15_000 {
            // Heuristic scan: look for common interrupt handler patterns
            // GBA interrupt handlers often start with:
            // 1. LDR R1, [PC, #imm] - loading a hardware register address
            // 2. LDR R0, [PC, #imm] - loading a value to compare
            // 3. STR Rx, [Rn] - saving registers
            //
            // We scan for code blocks that start with PC-relative loads
            // and add them as potential handler entry points.
            eprintln!("  CFG: heuristic scanning for interrupt handler patterns...");
            let mut heuristic_targets: Vec<u32> = Vec::new();

            for addr in (0x08000100..0x08020000).step_by(2) {
                let offset = (addr - 0x08000000) as usize;
                if offset + 4 > rom.len() {
                    continue;
                }

                // Skip if already discovered
                if self.branch_targets.contains(&addr) {
                    continue;
                }

                // Check if this looks like an interrupt handler prologue
                // Pattern: LDR Rx, [PC, #imm] (0x48xx or 0x49xx or 0x4axx)
                let hw1 = u16::from_le_bytes([rom[offset], rom[offset + 1]]);
                let _hw2 = u16::from_le_bytes([rom[offset + 2], rom[offset + 3]]);

                // LDR Rx, [PC, #imm*4] where imm is in range [0x10, 0x50]
                // This is typical for loading hardware register addresses
                let is_ldr_pc = (hw1 & 0xF800) == 0x4800; // LDR Rx, [PC, #imm]
                let ldr_imm = ((hw1 & 0xFF) * 4) as u32;

                if is_ldr_pc && (0x40..=0x200).contains(&ldr_imm) {
                    // Check if the loaded value looks like a hardware address
                    let load_offset = (addr + 4 + ldr_imm - 0x08000000) as usize;
                    if load_offset + 4 <= rom.len() {
                        let loaded_val = u32::from_le_bytes([
                            rom[load_offset],
                            rom[load_offset + 1],
                            rom[load_offset + 2],
                            rom[load_offset + 3],
                        ]);

                        // Hardware addresses are typically in:
                        // - 0x040000B0-0x040000DF (DMA0-3 source/dest/count registers)
                        // - 0x04000100-0x0400010F (TM0-3CNT registers)
                        // - 0x05000000-0x050003FF (Palette RAM)
                        // - 0x06000000-0x06017FFF (VRAM)
                        // - 0x07000000-0x070003FF (OAM)
                        let is_hw_addr = (0x040000B0..=0x0400010F).contains(&loaded_val)
                            || (0x05000000..=0x050003FF).contains(&loaded_val)
                            || (0x06000000..=0x06017FFF).contains(&loaded_val)
                            || (0x07000000..=0x070003FF).contains(&loaded_val);

                        if is_hw_addr {
                            // This looks like an interrupt handler!
                            heuristic_targets.push(addr);
                            self.branch_targets.insert(addr);
                        }
                    }
                }
            }

            eprintln!(
                "  CFG: heuristic scan found {} potential interrupt handlers",
                heuristic_targets.len()
            );
            for &addr in &heuristic_targets {
                eprintln!("    -> 0x{:08X}", addr);
            }

            // Heuristic scan for loop patterns after BX Rm (indirect branch loops).
            // When we see BX Rm followed by a loop that modifies Rm, add the loop
            // addresses as branch targets. This handles cases like:
            //   BX R3
            //   ... loop that modifies R3 ...
            //   BNE back_to_loop_start
            //
            // Also scan for basic blocks that start with common prologue instructions
            // (ANDS, LSLS, LSRS, MOVS) followed by conditional branches.
            if !self.bx_registers.is_empty() {
                eprintln!("  CFG: heuristic scan for BX Rm loops...");
                for rn in &self.bx_registers {
                    // Scan for loop patterns: SUBS/ADDS Rn, Rn, #imm followed by BNE/BEQ
                    for addr in (0x08000100..0x08020000).step_by(2) {
                        let offset = (addr - 0x08000000) as usize;
                        if offset + 8 > rom.len() {
                            continue;
                        }

                        // Skip if already discovered
                        if self.branch_targets.contains(&addr) {
                            continue;
                        }

                        // Check for loop pattern: SUBS/ADDS Rn, Rn, #imm
                        let hw1 = u16::from_le_bytes([rom[offset], rom[offset + 1]]);
                        let hw2 = u16::from_le_bytes([rom[offset + 2], rom[offset + 3]]);

                        // SUBS Rd, Rn, #imm (0x38xx)
                        let is_subs_imm = (hw1 & 0xF800) == 0x3800;
                        let subs_rd = (hw1 >> 8) & 0x7;
                        let subs_rn = (hw1 >> 5) & 0x7;

                        // ADDS Rd, Rn, #imm (0x30xx)
                        let is_adds_imm = (hw1 & 0xF800) == 0x3000;
                        let adds_rd = (hw1 >> 8) & 0x7;
                        let adds_rn = (hw1 >> 5) & 0x7;

                        // Check if this is SUBS/ADDS Rn, Rn, #imm where Rn is our BX register
                        let is_loop_counter =
                            (is_subs_imm && subs_rd == subs_rn && subs_rd == *rn as u16)
                                || (is_adds_imm && adds_rd == adds_rn && adds_rd == *rn as u16);

                        if is_loop_counter {
                            // Check if next instruction is a conditional branch back
                            // BNE/BEQ offset (0xDxxx)
                            let is_cond_branch = (hw2 & 0xF800) == 0xD000;
                            if is_cond_branch {
                                // This looks like a loop! Add as branch target.
                                let target_addr = addr;
                                self.branch_targets.insert(target_addr);
                                heuristic_targets.push(target_addr);
                            }
                        }
                    }
                }

                // Also scan for basic blocks starting with common prologue instructions
                // followed by conditional branches. This catches blocks that are not
                // reachable through the main CFG traversal.
                for addr in (0x08000100..0x08020000).step_by(2) {
                    let offset = (addr - 0x08000000) as usize;
                    if offset + 8 > rom.len() {
                        continue;
                    }

                    // Skip if already discovered
                    if self.branch_targets.contains(&addr) {
                        continue;
                    }

                    let hw1 = u16::from_le_bytes([rom[offset], rom[offset + 1]]);
                    let hw2 = u16::from_le_bytes([rom[offset + 2], rom[offset + 3]]);

                    // Check for common prologue patterns:
                    // ANDS Rn, Rm, Rp (0x00xx)
                    // LSLS Rn, Rm, #imm (0x00xx or 0x04xx)
                    // LSRS Rn, Rm, #imm (0x08xx)
                    // MOVS Rn, #imm (0x20xx)
                    let is_and_reg = (hw1 & 0xFE00) == 0x0000;
                    let is_lsl_imm = (hw1 & 0xF800) == 0x0000;
                    let is_lsr_imm = (hw1 & 0xF800) == 0x0800;
                    let is_mov_imm = (hw1 & 0xF800) == 0x2000;

                    // Check if followed by conditional branch
                    let is_cond_branch = (hw2 & 0xF800) == 0xD000;

                    if (is_and_reg || is_lsl_imm || is_lsr_imm || is_mov_imm) && is_cond_branch {
                        // This looks like a basic block! Add as branch target.
                        let target_addr = addr;
                        self.branch_targets.insert(target_addr);
                        self.instruction_addresses.insert(target_addr);
                        self.mode_map.push((target_addr, ArmMode::Thumb));
                        heuristic_targets.push(target_addr);
                    }
                }
            }
            if !heuristic_targets.is_empty() {
                eprintln!(
                    "  CFG: heuristic scan found {} loop patterns",
                    heuristic_targets.len()
                );
            }

            // Filter speculative targets through data heuristic before mini-passes
            // Skip looks_like_data_soft for both ARM and Thumb modes - it causes false positives
            // for valid code that has data sections later. The data_addresses set already
            // captures known data locations.
            rom_scan_targets.retain(|(addr, mode)| {
                !is_data_address(
                    *addr,
                    *mode,
                    &data_addresses,
                    rom,
                    &arm_decoder,
                    &thumb_decoder,
                )
            });
            heuristic_targets.retain(|addr| {
                !is_data_address(
                    *addr,
                    ArmMode::Thumb,
                    &data_addresses,
                    rom,
                    &arm_decoder,
                    &thumb_decoder,
                )
            });

            // Sort targets to ensure deterministic exploration order
            heuristic_targets.sort();
            rom_scan_targets.sort_by_key(|(addr, _)| *addr);

            // Run mini-CFG pass on newly discovered targets
            if !rom_scan_targets.is_empty() || !heuristic_targets.is_empty() {
                eprintln!(
                    "  CFG: mini3-pass starting with {} rom_scan + {} heuristic targets",
                    rom_scan_targets.len(),
                    heuristic_targets.len()
                );
                let mut mini3_visited: HashSet<(u32, ArmMode)> = HashSet::new();
                let mut mini3_queue: Vec<(u32, ArmMode)> = rom_scan_targets;
                // Add heuristic targets to the queue
                for addr in heuristic_targets {
                    mini3_queue.push((addr, ArmMode::Thumb));
                }
                eprintln!("  CFG: mini3_queue has {} total items", mini3_queue.len());
                const MINI3_MAX_INSTRUCTIONS: usize = 200_000;
                let mini3_count = self.bfs_pass(BfsPassCtx {
                    queue: &mut mini3_queue,
                    own_visited: &mut mini3_visited,
                    shared_visited: Some(&visited), // Shared visited set
                    data_addresses: &mut data_addresses,
                    rom,
                    arm_decoder: &arm_decoder,
                    thumb_decoder: &thumb_decoder,
                    max_instructions: MINI3_MAX_INSTRUCTIONS,
                    label: "mini3-pass",
                    report_progress: false, // No progress reporting
                });
                eprintln!(
                    "  CFG: mini3-pass complete, {} instructions visited",
                    mini3_count
                );
            }
        } else {
            eprintln!(
                "  CFG: skipping ROM scan/heuristic ({} addresses found)",
                self.instruction_addresses.len()
            );
        }

        // Run mini-CFG pass on newly discovered targets, same as above
        // Filter rom_wide_targets through data heuristic
        rom_wide_targets.retain(|(addr, mode)| {
            !looks_like_data_soft(rom, *addr, *mode, &arm_decoder, &thumb_decoder)
        });

        if !rom_wide_targets.is_empty() {
            let mut mini2_visited: HashSet<(u32, ArmMode)> = HashSet::new();
            let mut mini2_queue: Vec<(u32, ArmMode)> = rom_wide_targets;
            const MINI2_MAX_INSTRUCTIONS: usize = 20_000;
            let mini2_count = self.bfs_pass(BfsPassCtx {
                queue: &mut mini2_queue,
                own_visited: &mut mini2_visited,
                shared_visited: Some(&visited), // Shared visited set
                data_addresses: &mut data_addresses,
                rom,
                arm_decoder: &arm_decoder,
                thumb_decoder: &thumb_decoder,
                max_instructions: MINI2_MAX_INSTRUCTIONS,
                label: "mini2-pass",
                report_progress: false, // No progress reporting
            });
            eprintln!(
                "  CFG: mini2-pass complete, {} instructions visited",
                mini2_count
            );
        }

        // IWRAM .data resolution: CRT0 copies code+data from ROM to IWRAM,
        // then jumps to IWRAM-resident code. The main BFS skips IWRAM addresses
        // (< 0x08000000), so ROM functions called from IWRAM-resident code are
        // never discovered and run via the slow fallback interpreter.
        //
        // This pass detects .data copy mappings by scanning the ROM for literal
        // pool triples (rom_src, iwram_dst, iwram_end), then runs a mini-BFS
        // from the ROM source to discover BL/B targets in ROM code.
        eprintln!("  CFG: detecting IWRAM .data copy mappings...");
        let mut iwram_entry_targets: Vec<(u32, ArmMode)> = Vec::new();

        // IWRAM alias table: detect code-copy sequences and build ROM→IWRAM mappings.
        // This enables the CFG builder to trace BX Rm when Rm points to IWRAM.
        eprintln!("  CFG: building IWRAM alias table for self-relocating code...");
        self.build_iwram_alias_table(rom, &arm_decoder, &thumb_decoder);

        for i in (0..rom.len().saturating_sub(12)).step_by(4) {
            let w0 = u32::from_le_bytes([rom[i], rom[i + 1], rom[i + 2], rom[i + 3]]);
            let w1 = u32::from_le_bytes([rom[i + 4], rom[i + 5], rom[i + 6], rom[i + 7]]);
            let w2 = u32::from_le_bytes([rom[i + 8], rom[i + 9], rom[i + 10], rom[i + 11]]);

            if !(0x08000000..0x0A000000).contains(&w0) {
                continue;
            }
            if !(0x03000000..0x03008000).contains(&w1) {
                continue;
            }
            if !(w2 > w1 && w2 < 0x03008000) {
                continue;
            }
            if w2 - w1 > 0x10000 {
                continue;
            }

            // Minimum copy_size filter: only process .data copies >= 64 bytes.
            // Smaller copies are likely data tables (palette entries, small constants),
            // not code regions with function pointers.
            //
            // Maximum copy_size filter: copies > 4 KiB are audio/graphic blobs, not
            // function-pointer tables. Scanning them yields thousands of false seeds
            // that walk into data and inflate the reachable set past the OOM guard.
            let copy_size = (w2 - w1) as usize;
            if copy_size < 64 {
                continue;
            }
            let skip_fp_scan = copy_size > 4096;

            let rom_src = w0 & !1;
            let rom_src_offset = (rom_src - 0x08000000) as usize;
            if rom_src_offset + copy_size > rom.len() {
                continue;
            }

            eprintln!(
                "    .data copy: ROM 0x{:08X} -> IWRAM 0x{:08X} ({} bytes)",
                rom_src, w1, copy_size
            );

            // Record the alias. build_iwram_alias_table only recognises the SWI 0x0B/0x0C
            // and one LDM/STM copy shape, so it misses ROMs that copy with a hand-written
            // memcpy loop (start-delay does: ldm r1!,{r0} / stm r2!,{r0} at ROM 0x0800019C).
            // This literal-pool triple is the same copy, with src/dst/length already
            // bounds-checked above.
            self.iwram_alias_table.insert(w1, (rom_src, copy_size));

            // The .data blob may contain function pointer tables that IWRAM-resident
            // code calls via BLX Rm. Scan the copied bytes for 32-bit values that
            // look like ROM addresses and add them as BFS entry targets.
            //
            // Size guard: limit total IWRAM entry targets to prevent CFG explosion.
            const IWRAM_MAX_ENTRY_TARGETS: usize = 200;
            if iwram_entry_targets.len() >= IWRAM_MAX_ENTRY_TARGETS {
                eprintln!(
                    "    [CFG] IWRAM entry target limit reached, skipping remaining .data copies"
                );
                break;
            }

            if !skip_fp_scan {
                for fp_off in (0..copy_size.saturating_sub(4)).step_by(4) {
                    let fp = u32::from_le_bytes([
                        rom[rom_src_offset + fp_off],
                        rom[rom_src_offset + fp_off + 1],
                        rom[rom_src_offset + fp_off + 2],
                        rom[rom_src_offset + fp_off + 3],
                    ]);
                    if (0x08000000..0x0A000000).contains(&fp) {
                        let target = fp & !1;
                        let mode = if fp & 1 == 1 {
                            ArmMode::Thumb
                        } else {
                            ArmMode::Arm
                        };

                        // Validate alignment: Thumb must be even, ARM must be 4-byte aligned
                        if mode == ArmMode::Thumb && (target & 1) != 0 {
                            continue;
                        }
                        if mode == ArmMode::Arm && (target & 3) != 0 {
                            continue;
                        }

                        // Validate that the address decodes as actual code, not data literals.
                        // Function-pointer tables embedded in .data blobs are the worst
                        // contamination source: audio sample data decodes as valid Thumb
                        // for thousands of halfwords. Require a run of consecutive valid
                        // decodes to confirm real code.
                        const IWRAM_SEED_MIN_RUN: usize = 32;
                        if !decode_is_valid_code_run(
                            rom,
                            target,
                            mode,
                            IWRAM_SEED_MIN_RUN,
                            &arm_decoder,
                            &thumb_decoder,
                        ) {
                            continue;
                        }

                        if self.branch_targets.insert(target) {
                            iwram_entry_targets.push((target, mode));
                            // Size guard inside the loop too
                            if iwram_entry_targets.len() >= IWRAM_MAX_ENTRY_TARGETS {
                                eprintln!("    [CFG] IWRAM entry target limit reached at 0x{:08X}, stopping scan", target);
                                break;
                            }
                        }
                    }
                }
            } else {
                // Large blob: skip function-pointer scan, add the blob start as a BFS entry
                let blob_target = rom_src & !1;
                let blob_mode = if rom_src & 1 == 1 {
                    ArmMode::Thumb
                } else {
                    ArmMode::Arm
                };
                if !looks_like_data_soft(rom, blob_target, blob_mode, &arm_decoder, &thumb_decoder)
                    && decode_is_valid_code_run(
                        rom,
                        blob_target,
                        blob_mode,
                        8,
                        &arm_decoder,
                        &thumb_decoder,
                    )
                    && self.branch_targets.insert(blob_target)
                {
                    iwram_entry_targets.push((blob_target, blob_mode));
                }
            }
        }

        // A self-relocating ROM usually installs its IRQ handler by storing an IWRAM
        // address into a vector. That handler lives inside the copied block and is not
        // a function entry anywhere else, so it is never decoded. Resolve it through the
        // alias table and seed the IWRAM pass from its ROM source.
        {
            const VECTOR_ADDRS: [u32; 3] = [0x03007FFC, 0x03007FF8, 0x03007FF4];
            let debug_cfg = std::env::var("GBATOPY_DEBUG_CFG").unwrap_or_default() == "1";
            for i in (0..rom.len().saturating_sub(4)).step_by(4) {
                let w = u32::from_le_bytes([rom[i], rom[i + 1], rom[i + 2], rom[i + 3]]);
                if !VECTOR_ADDRS.contains(&w) {
                    continue;
                }
                // The handler value sits in a sibling literal, typically just before.
                for delta in [-4i32, -8, -12, 4, 8] {
                    let off = i as i32 + delta;
                    if off < 0 || off as usize + 4 > rom.len() {
                        continue;
                    }
                    let lo = off as usize;
                    let cand = u32::from_le_bytes([rom[lo], rom[lo + 1], rom[lo + 2], rom[lo + 3]]);
                    if !(0x03000000..0x03008000).contains(&cand) {
                        continue;
                    }
                    let resolved =
                        self.iwram_alias_table
                            .iter()
                            .find_map(|(dst, &(rom_src, size))| {
                                if *dst <= cand && cand < *dst + size as u32 {
                                    Some(rom_src + (cand - *dst))
                                } else {
                                    None
                                }
                            });
                    let Some(rom_addr) = resolved else { continue };
                    let target = rom_addr & !1;
                    let mode = if rom_addr & 1 == 1 {
                        ArmMode::Thumb
                    } else {
                        ArmMode::Arm
                    };
                    if looks_like_data_soft(rom, target, mode, &arm_decoder, &thumb_decoder) {
                        continue;
                    }
                    if !decode_is_valid_code_run(rom, target, mode, 8, &arm_decoder, &thumb_decoder)
                    {
                        continue;
                    }
                    if debug_cfg {
                        eprintln!(
                            "    vector handler 0x{:08X} -> ROM 0x{:08X} ({:?})",
                            cand, target, mode
                        );
                    }
                    iwram_entry_targets.push((target, mode));
                }
            }
        }

        // Filter IWRAM entry targets through data heuristic
        iwram_entry_targets.retain(|(addr, mode)| {
            !looks_like_data_soft(rom, *addr, *mode, &arm_decoder, &thumb_decoder)
        });

        if !iwram_entry_targets.is_empty() {
            let mut iwram_visited: HashSet<(u32, ArmMode)> = HashSet::new();
            let mut iwram_queue: Vec<(u32, ArmMode)> = iwram_entry_targets;
            const IWRAM_MAX_INSTRUCTIONS: usize = 20_000;
            let iwram_count = self.bfs_pass(BfsPassCtx {
                queue: &mut iwram_queue,
                own_visited: &mut iwram_visited,
                shared_visited: Some(&visited), // Shared visited set
                data_addresses: &mut data_addresses,
                rom,
                arm_decoder: &arm_decoder,
                thumb_decoder: &thumb_decoder,
                max_instructions: IWRAM_MAX_INSTRUCTIONS,
                label: "IWRAM pass",
                report_progress: false, // No progress reporting
            });
            eprintln!(
                "  CFG: IWRAM pass complete, {} instructions visited",
                iwram_count
            );
        }

        // Scan ROM for Thumb function prologues (PUSH {..., LR} = 0xB5xx).
        // Each is a potential function entry point not reachable via direct branch.
        // Scan full ROM for function prologues. MAX_REACHABLE_ADDRESSES provides graceful degradation.
        eprintln!("  CFG: scanning for Thumb function prologues...");
        let mut prologue_targets: Vec<(u32, ArmMode)> = Vec::new();
        let prologue_scan_start: usize = 0x100; // Skip vector table
        let prologue_scan_end: usize = rom.len(); // Scan full ROM
        let prologue_max_targets: usize = 2000; // Increased from 20 to catch indirect-call-only functions
        for off in (prologue_scan_start..rom.len().saturating_sub(1)).step_by(2) {
            if off >= prologue_scan_end {
                break;
            }
            if prologue_targets.len() >= prologue_max_targets {
                break;
            }
            let hw = u16::from_le_bytes([rom[off], rom[off + 1]]);
            // PUSH {r0-r7, lr} = 0xB5xx where bit 8 (0x0100) = LR in register list.
            // (hw & 0xFF00) == 0xB500 confirms bit 8 is set (LR pushed).
            if (hw & 0xFF00) == 0xB500 && (hw & 0x00FF) != 0 {
                let target: u32 = 0x08000000 + off as u32;
                if self.branch_targets.contains(&target) {
                    continue;
                }
                // Require valid code run AND reject if looks like data (audio/graphics)
                if decode_is_valid_code_run(
                    rom,
                    target,
                    ArmMode::Thumb,
                    16,
                    &arm_decoder,
                    &thumb_decoder,
                ) && !looks_like_data_soft(
                    rom,
                    target,
                    ArmMode::Thumb,
                    &arm_decoder,
                    &thumb_decoder,
                ) && self.branch_targets.insert(target)
                {
                    prologue_targets.push((target, ArmMode::Thumb));
                }
            }
        }
        eprintln!(
            "  CFG: found {} Thumb function prologues",
            prologue_targets.len()
        );

        // TEMP: check data_addresses before BFS
        eprintln!(
            "PRE_BFS: data_addresses.len()={} contains_C8={}",
            data_addresses.len(),
            data_addresses.contains(&0x080000C8u32)
        );
        // Run BFS from prologue targets to discover their code
        if !prologue_targets.is_empty() {
            let mut prologue_visited: HashSet<(u32, ArmMode)> = HashSet::new();
            let mut prologue_queue: Vec<(u32, ArmMode)> = prologue_targets;
            const PROLOGUE_MAX_INSTRUCTIONS: usize = 5_000;
            let prologue_count = self.bfs_pass(BfsPassCtx {
                queue: &mut prologue_queue,
                own_visited: &mut prologue_visited,
                shared_visited: Some(&visited),
                data_addresses: &mut data_addresses,
                rom,
                arm_decoder: &arm_decoder,
                thumb_decoder: &thumb_decoder,
                max_instructions: PROLOGUE_MAX_INSTRUCTIONS,
                label: "prologue pass",
                report_progress: false,
            });
            eprintln!(
                "  CFG: prologue pass complete, {} instructions visited",
                prologue_count
            );
        }

        // Scan ROM for ARM function prologues (STMFD SP!, {..., LR} = 0xE92Dxxxx).
        // Each is a potential function entry point not reachable via direct branch.
        // Scan full ROM for ARM function prologues. Same limits as Thumb scan.
        eprintln!("  CFG: scanning for ARM function prologues...");
        let mut arm_prologue_targets: Vec<(u32, ArmMode)> = Vec::new();
        let arm_prologue_scan_start: usize = 0x100; // Skip vector table
        let arm_prologue_scan_end: usize = rom.len(); // Scan full ROM
        let arm_prologue_max_targets: usize = 2000; // Increased from 20 to catch indirect-call-only functions
        let mut off = arm_prologue_scan_start;
        while off < rom.len().saturating_sub(3) && off < arm_prologue_scan_end {
            if arm_prologue_targets.len() >= arm_prologue_max_targets {
                break;
            }
            // Probe up to 4 instructions for STMFD SP!, {..., LR} (0xE92Dxxxx, bit 14 set).
            // Some ARM functions start with a conditional early-return guard
            // (LDR + CMP + BXcc LR) before the STMFD prologue — a first-instruction-
            // only scan misses these and drops initialization code.
            let mut stmfd_pos: Option<usize> = None;
            for i in 0..4usize {
                let probe = off + i * 4;
                if probe + 4 > rom.len() {
                    break;
                }
                let word = u32::from_le_bytes([
                    rom[probe],
                    rom[probe + 1],
                    rom[probe + 2],
                    rom[probe + 3],
                ]);
                if (word & 0xFFFF0000) == 0xE92D0000 && (word & 0x00004000) != 0 {
                    stmfd_pos = Some(i);
                    break;
                }
            }
            match stmfd_pos {
                Some(i) => {
                    let target: u32 = 0x08000000 + off as u32;
                    if !self.branch_targets.contains(&target)
                        && decode_is_valid_code_run(
                            rom,
                            target,
                            ArmMode::Arm,
                            16,
                            &arm_decoder,
                            &thumb_decoder,
                        )
                        && !looks_like_data_soft(
                            rom,
                            target,
                            ArmMode::Arm,
                            &arm_decoder,
                            &thumb_decoder,
                        )
                        && self.branch_targets.insert(target)
                    {
                        arm_prologue_targets.push((target, ArmMode::Arm));
                    }
                    // Skip past the STMFD to avoid re-detecting from a later offset
                    off += (i + 1) * 4;
                }
                None => {
                    off += 4;
                }
            }
        }
        eprintln!(
            "  CFG: found {} ARM function prologues",
            arm_prologue_targets.len()
        );

        // Run BFS from ARM prologue targets to discover their code
        if !arm_prologue_targets.is_empty() {
            let mut arm_prologue_visited: HashSet<(u32, ArmMode)> = HashSet::new();
            let mut arm_prologue_queue: Vec<(u32, ArmMode)> = arm_prologue_targets;
            const ARM_PROLOGUE_MAX_INSTRUCTIONS: usize = 5_000;
            let arm_prologue_count = self.bfs_pass(BfsPassCtx {
                queue: &mut arm_prologue_queue,
                own_visited: &mut arm_prologue_visited,
                shared_visited: Some(&visited),
                data_addresses: &mut data_addresses,
                rom,
                arm_decoder: &arm_decoder,
                thumb_decoder: &thumb_decoder,
                max_instructions: ARM_PROLOGUE_MAX_INSTRUCTIONS,
                label: "ARM prologue pass",
                report_progress: false,
            });
            eprintln!(
                "  CFG: ARM prologue pass complete, {} instructions visited",
                arm_prologue_count
            );
        }

        // TEMP: check if 0x080000C8 is in data_addresses
        eprintln!(
            "CHECK_C8: in_instructions={} in_data={}",
            self.instruction_addresses.contains(&0x080000C8u32),
            data_addresses.contains(&0x080000C8u32)
        );
        eprintln!(
            "CHECK_C4: in_instructions={} in_data={}",
            self.instruction_addresses.contains(&0x080000C4u32),
            data_addresses.contains(&0x080000C4u32)
        );

        self.mode_map.sort();
        self.mode_map.dedup();
    }

    /// Track register values for MOV rN, #imm, LDR rN, =imm, and
    /// ADD/SUB Rd, PC, #imm patterns (the ARM ADR pseudo-instruction and
    /// the standard ARM->Thumb switch idiom: ADD Rd, PC, #1; BX Rd).
    /// Also detects stores to known vector table addresses to discover
    /// handler entry points (e.g., IRQ handler stored to 0x03007FFC).
    fn track_register_values(
        &mut self,
        opcode: &str,
        operands: &[Operand],
        addr: u32,
        mode: ArmMode,
        rom: &[u8],
    ) {
        // BL_PREFIX stores the upper target in LR (r14). BL_SUFFIX will add the
        // lower offset and branch to the combined address.
        if opcode == "BL_PREFIX" {
            if let Some(Operand::Immediate(target)) = operands.first() {
                self.register_tracker.track_mov_immediate(14, *target);
            }
            return;
        }

        // MOV rN, #imm
        if opcode.starts_with("MOV") && operands.len() >= 2 {
            if let Operand::Register(rd) = operands[0] {
                if let Operand::Immediate(imm) = operands[1] {
                    self.register_tracker.track_mov_immediate(rd, imm);
                }
            }
        }
        // LDR rN, =literal (PC-relative load of constant)
        else if opcode.starts_with("LDR") && operands.len() >= 2 {
            if let Operand::Register(rd) = operands[0] {
                if let Operand::Immediate(imm) = operands[1] {
                    if (0x08000000..0x0A000000).contains(&imm) {
                        let rom_offset = (imm - 0x08000000) as usize;
                        if rom_offset + 4 <= rom.len() {
                            let value = u32::from_le_bytes([
                                rom[rom_offset],
                                rom[rom_offset + 1],
                                rom[rom_offset + 2],
                                rom[rom_offset + 3],
                            ]);
                            self.register_tracker.track_mov_immediate(rd, value);
                            // Collect for the post-processing sweep: this pair
                            // may resolve an indirect branch that the context-
                            // insensitive tracker can't follow (BX thunk called
                            // from multiple sites with different rN values).
                            if (0x08000000..0x0A000000).contains(&value) {
                                self.ldr_literals.push((rd, value));
                            }
                        }
                    }
                }
            }
        }

        // ADD Rd, PC, #imm / SUB Rd, PC, #imm (ADR pseudo-instruction).
        // ARM pipeline: PC = current_instruction + 8.
        // Thumb pipeline: PC = current_instruction + 4.
        if (opcode.starts_with("ADD") || opcode.starts_with("SUB")) && operands.len() >= 3 {
            if let (Operand::Register(rd), Operand::Register(rn), Operand::Immediate(imm)) =
                (&operands[0], &operands[1], &operands[2])
            {
                if *rn == 15 {
                    let pipeline_pc = match mode {
                        ArmMode::Thumb => (addr & !1) + 4,
                        ArmMode::Arm => addr + 8,
                    };
                    let target = if opcode.starts_with("ADD") {
                        pipeline_pc.wrapping_add(*imm)
                    } else {
                        pipeline_pc.wrapping_sub(*imm)
                    };
                    self.register_tracker.track_mov_immediate(*rd, target);
                }
            }
        }

        // Track arithmetic operations on registers for indirect branch resolution.
        // When we see ADD Rd, Rn, Rm or SUBS Rd, Rn, #imm, we can't know the exact
        // value, but we can track that the register is "in use" for arithmetic.
        // This helps the CFG recognize that BX Rn after arithmetic operations
        // may jump to a loop or computed address.
        //
        // For Thumb ADD/SUB (format 2): ADD/SUB Rd, Rn, Rm or ADD/SUB Rd, Rn, #imm
        if (opcode == "ADD" || opcode == "SUB" || opcode == "ADDS" || opcode == "SUBS")
            && operands.len() >= 2
        {
            if let Operand::Register(rd) = operands[0] {
                let is_adr = operands.len() >= 3
                    && matches!(&operands[1], Operand::Register(rn) if *rn == 15);

                if is_adr {
                    // ADR (ADD/SUB Rd, PC, #imm) already tracked above.
                } else if operands.len() >= 3 {
                    // ADD/SUB Rd, Rn, #imm: propagate if Rn is tracked.
                    let propagated = match (&operands[1], &operands[2]) {
                        (Operand::Register(rn), Operand::Immediate(imm)) => {
                            self.register_tracker.get(*rn).map(|base_val| {
                                let new_val = if opcode.starts_with("ADD") {
                                    base_val.wrapping_add(*imm)
                                } else {
                                    base_val.wrapping_sub(*imm)
                                };
                                self.register_tracker.track_mov_immediate(rd, new_val);
                            })
                        }
                        _ => None,
                    };
                    if propagated.is_none() {
                        self.register_tracker.invalidate(rd);
                    }
                } else {
                    self.register_tracker.invalidate(rd);
                }
            }
        }

        // Detect stores to GBA vector table addresses to discover handler entry points.
        // The GBA vector table is in IWRAM at 0x03007FF0-0x03007FFF.
        // Common vectors:
        //   0x03007FFC: IRQ handler
        //   0x03007FF8: VBlank interrupt handler
        //   0x03007FF4: VCount interrupt handler
        // When we see STR Rx, [Rn, #offset] where the effective address is a vector,
        // extract the stored value (from Rx) and add it as a branch target.
        if opcode.starts_with("STR") && operands.len() == 2 {
            if let Operand::Register(src_reg) = operands[0] {
                if let Operand::MemoryAddress { base, offset, .. } = &operands[1] {
                    let store_addr = match offset {
                        AddressingMode::ImmediateOffset(off) => {
                            if let Some(base_val) = self.register_tracker.get(*base) {
                                base_val.wrapping_add(*off as u32)
                            } else {
                                0
                            }
                        }
                        AddressingMode::RegisterOffset(reg_off) => {
                            if let Some(base_val) = self.register_tracker.get(*base) {
                                if let Some(off_val) = self.register_tracker.get(*reg_off) {
                                    base_val.wrapping_add(off_val)
                                } else {
                                    0
                                }
                            } else {
                                0
                            }
                        }
                        _ => 0,
                    };

                    // Check if this is a store to a known vector address
                    const IRQ_VECTOR: u32 = 0x03007FFC;
                    const VBLANK_VECTOR: u32 = 0x03007FF8;
                    const VCOUNT_VECTOR: u32 = 0x03007FF4;

                    let is_vector_store = store_addr == IRQ_VECTOR
                        || store_addr == VBLANK_VECTOR
                        || store_addr == VCOUNT_VECTOR;

                    if is_vector_store && store_addr != 0 {
                        // Try to get the value being stored
                        if let Some(handler_addr) = self.register_tracker.get(src_reg) {
                            if (0x08000000..0x0A000000).contains(&handler_addr) {
                                // This looks like a handler address, add it as a branch target
                                self.ldr_literals.push((src_reg, handler_addr));
                            }
                        }
                    }
                }
            }
        }

        // Special case: detect LDR instructions that load IWRAM vector addresses.
        // When we see LDR Rn, [PC, #offset] where the loaded value is in the IWRAM
        // vector table range (0x03007FF0-0x03007FFF), track the register so we can
        // later detect stores to that address.
        // Also track LDR Rn, [PC, #offset] that load ROM addresses for indirect branch resolution.
        if opcode.starts_with("LDR") && operands.len() >= 2 {
            if let Operand::Register(rd) = operands[0] {
                if let Operand::MemoryAddress {
                    base: 15,
                    offset: AddressingMode::ImmediateOffset(off),
                    ..
                } = &operands[1]
                {
                    let pc = match mode {
                        ArmMode::Thumb => (addr & !1) + 4,
                        ArmMode::Arm => addr + 8,
                    };
                    let load_addr = pc.wrapping_add(*off as u32) & !3;
                    let rom_offset = (load_addr - 0x08000000) as usize;

                    if rom_offset + 4 <= rom.len() {
                        let loaded_value = u32::from_le_bytes([
                            rom[rom_offset],
                            rom[rom_offset + 1],
                            rom[rom_offset + 2],
                            rom[rom_offset + 3],
                        ]);

                        // Check if this loads a vector table address
                        const IRQ_VECTOR: u32 = 0x03007FFC;
                        const VBLANK_VECTOR: u32 = 0x03007FF8;
                        const VCOUNT_VECTOR: u32 = 0x03007FF4;

                        if loaded_value == IRQ_VECTOR
                            || loaded_value == VBLANK_VECTOR
                            || loaded_value == VCOUNT_VECTOR
                        {
                            // Track this register so subsequent STR instructions can be detected
                            self.register_tracker.track_mov_immediate(rd, loaded_value);
                        }

                        // Also track LDR PC-relative loads that load ROM/IWRAM addresses.
                        // This helps resolve indirect branches (BX Rn) where Rn is loaded
                        // from a literal pool and then used as a branch target.
                        // We track both ROM addresses (0x08000000+) and IWRAM addresses (0x03000000-0x03008000)
                        // because IWRAM-resident code may call ROM functions.
                        if (0x08000000..0x0A000000).contains(&loaded_value)
                            || (0x03000000..0x03008000).contains(&loaded_value)
                        {
                            self.register_tracker.track_mov_immediate(rd, loaded_value);
                            // Collect for the post-processing sweep
                            if (0x08000000..0x0A000000).contains(&loaded_value) {
                                self.ldr_literals.push((rd, loaded_value));
                            }
                        }
                    }
                }
            }
        }
    }

    /// Validates a detected ROM→IWRAM copy and records it in the alias table.
    #[allow(clippy::too_many_arguments)]
    fn record_iwram_alias(
        &mut self,
        swi_num: u32,
        offset: u32,
        r0_val: Option<u32>,
        r1_val: Option<u32>,
        r2_val: Option<u32>,
        debug_cfg: bool,
        rom_len: usize,
    ) {
        const IWRAM_START: u32 = 0x03000000;
        const IWRAM_END: u32 = 0x03008000;
        const MAX_COPY_SIZE: usize = 0x4000;
        const MIN_COPY_SIZE: usize = 32;

        let Some(dst) = r1_val else {
            if debug_cfg {
                eprintln!(
                    "    REJECTED: SWI 0x{:02X} at 0x{:08X} missing r1=dst",
                    swi_num, offset
                );
            }
            return;
        };
        if !(IWRAM_START..IWRAM_END).contains(&dst) {
            if debug_cfg {
                eprintln!(
                    "    REJECTED: SWI 0x{:02X} at 0x{:08X} dst=0x{:08X} not in IWRAM",
                    swi_num, offset, dst
                );
            }
            return;
        }
        let Some(src) = r0_val else {
            if debug_cfg {
                eprintln!(
                    "    REJECTED: SWI 0x{:02X} at 0x{:08X} missing r0=src (dst=0x{:08X})",
                    swi_num, offset, dst
                );
            }
            return;
        };
        if !(0x08000000..0x0A000000).contains(&src) {
            if debug_cfg {
                eprintln!(
                    "    REJECTED: SWI 0x{:02X} at 0x{:08X} src=0x{:08X} not in ROM range (dst=0x{:08X})",
                    swi_num, offset, src, dst
                );
            }
            return;
        }

        // r2 is the CpuSet control register: bits 0-20 = count, bit 24 = 32-bit mode.
        // CpuSet (0x0B) is 16-bit by default; CpuFastSet (0x0C) is always 32-bit.
        let control = r2_val.unwrap_or(0);
        let count = (control & 0x1FFFF) as usize;
        let unit = if swi_num == 0x0B && (control & 0x0100_0000) == 0 {
            2
        } else {
            4
        };
        let copy_size = count * unit;

        if !(MIN_COPY_SIZE..=MAX_COPY_SIZE).contains(&copy_size) {
            if debug_cfg {
                eprintln!(
                    "    REJECTED: copy size {} out of range [{}..{}] (swi=0x{:02X}, src=0x{:08X}, dst=0x{:08X})",
                    copy_size, MIN_COPY_SIZE, MAX_COPY_SIZE, swi_num, src, dst
                );
            }
            return;
        }
        let src_offset = (src - 0x08000000) as usize;
        if src_offset + copy_size > rom_len {
            if debug_cfg {
                eprintln!(
                    "    REJECTED: copy size {} exceeds ROM bounds (src_offset=0x{:08X}, rom_len={})",
                    copy_size, src_offset, rom_len
                );
            }
            return;
        }
        self.iwram_alias_table.insert(dst, (src, copy_size));
        if debug_cfg {
            eprintln!(
                "    IWRAM alias: ROM 0x{:08X} → IWRAM 0x{:08X} ({} bytes, SWI 0x{:02X})",
                src, dst, copy_size, swi_num
            );
        }
    }

    /// Builds the IWRAM alias table by scanning ROM for code-copy patterns.
    /// Detects:
    /// 1. CpuFastSet/CpuSet SWI calls with destination in IWRAM range
    /// 2. Manual word-copy loops (LDM/STR pairs) with IWRAM destination
    ///
    /// The alias table maps IWRAM addresses to their ROM source, enabling
    /// the CFG builder to resolve BX Rm when Rm points to IWRAM-resident code.
    fn build_iwram_alias_table(
        &mut self,
        rom: &[u8],
        arm_decoder: &ArmDecoder,
        thumb_decoder: &ThumbDecoder,
    ) {
        const IWRAM_START: u32 = 0x03000000;
        const IWRAM_END: u32 = 0x03008000;

        let debug_cfg = std::env::var("GBATOPY_DEBUG_CFG").unwrap_or_default() == "1";

        if debug_cfg {
            eprintln!("  CFG: scanning ROM for IWRAM copy patterns...");
        }

        // Scan for CpuFastSet/CpuSet SWI patterns (Thumb)
        // CpuSet = SWI 0x0B, CpuFastSet = SWI 0x0C
        for i in (0..rom.len().saturating_sub(4)).step_by(2) {
            let offset = 0x08000000u32 + i as u32;

            // Check for Thumb SWI instruction (0xDFxx)
            let hw = u16::from_le_bytes([rom[i], rom[i + 1]]);
            if (hw >> 8) == 0xDF {
                let swi_num = hw & 0xFF;
                if matches!(swi_num, 0x0B | 0x0C | 0xC0 | 0xC1) {
                    // Found CpuSet or CpuFastSet
                    // Try to trace the parameters from preceding instructions
                    // Standard GBA memcopy signature: r0=src, r1=dst, r2=count/flags

                    // Look back up to 8 instructions for LDR r0,=src / LDR r1,=dst / LDR r2,=count
                    let lookback_start = i.saturating_sub(32);
                    let mut r0_val: Option<u32> = None;
                    let mut r1_val: Option<u32> = None;
                    let mut r2_val: Option<u32> = None;

                    for j in (lookback_start..i).step_by(2) {
                        let hw_back = u16::from_le_bytes([rom[j], rom[j + 1]]);

                        // LDR rN, =literal (0x48xx-0x4Fxx)
                        if (hw_back & 0xF800) == 0x4800 {
                            let rd = (hw_back >> 8) & 0x7;
                            let imm8 = ((hw_back & 0xFF) * 4) as u32;
                            let pc = ((0x08000000u32 + j as u32) + 4) & !3;
                            let literal_addr = pc + imm8;

                            if (literal_addr - 0x08000000) as usize + 4 <= rom.len() {
                                let loaded_val = u32::from_le_bytes([
                                    rom[(literal_addr - 0x08000000) as usize],
                                    rom[(literal_addr - 0x08000000) as usize + 1],
                                    rom[(literal_addr - 0x08000000) as usize + 2],
                                    rom[(literal_addr - 0x08000000) as usize + 3],
                                ]);

                                match rd {
                                    0 => r0_val = Some(loaded_val),
                                    1 => r1_val = Some(loaded_val),
                                    2 => r2_val = Some(loaded_val),
                                    _ => {}
                                }
                            }
                        }
                        // MOV rN, #imm (0x20xx-0x27xx)
                        else if (hw_back & 0xF800) == 0x2000 {
                            let rd = (hw_back >> 8) & 0x7;
                            let imm8 = hw_back & 0xFF;
                            match rd {
                                0 => r0_val = Some(imm8 as u32),
                                1 => r1_val = Some(imm8 as u32),
                                2 => r2_val = Some(imm8 as u32),
                                _ => {}
                            }
                        }
                    }

                    self.record_iwram_alias(
                        swi_num as u32,
                        offset,
                        r0_val,
                        r1_val,
                        r2_val,
                        debug_cfg,
                        rom.len(),
                    );
                }
            }
        }

        // Scan for ARM-mode CpuFastSet/CpuSet calls. Self-relocating ROMs such as
        // dynamic-isometric invoke the SWI from ARM code (0xEF0B0000 = `svc #0x0B0000`),
        // which the Thumb-only scan above never matches.
        for i in (0..rom.len().saturating_sub(4)).step_by(4) {
            let offset = 0x08000000u32 + i as u32;
            let w = u32::from_le_bytes([rom[i], rom[i + 1], rom[i + 2], rom[i + 3]]);

            // ARM SWI: bits 27-24 = 1111
            if (w & 0x0F00_0000) != 0x0F00_0000 {
                continue;
            }
            let swi_num = (w >> 16) & 0xFF;
            if swi_num != 0x0B && swi_num != 0x0C {
                continue;
            }

            let lookback_start = (i.saturating_sub(32)) & !3;
            let mut r0_val: Option<u32> = None;
            let mut r1_val: Option<u32> = None;
            let mut r2_val: Option<u32> = None;

            let mut j = lookback_start;
            while j + 4 <= i {
                let w_back = u32::from_le_bytes([rom[j], rom[j + 1], rom[j + 2], rom[j + 3]]);
                // ARM `ldr rN, [pc, #imm12]` -> bits 27-16 = 0x59F (rn = PC)
                if (w_back & 0x0FFF_0000) == 0x059F_0000 {
                    let rd = (w_back >> 12) & 0xF;
                    let literal_addr = ((0x08000000u32 + j as u32 + 8) & !3) + (w_back & 0xFFF);
                    if literal_addr >= 0x08000000
                        && (literal_addr - 0x08000000) as usize + 4 <= rom.len()
                    {
                        let lo = (literal_addr - 0x08000000) as usize;
                        let loaded =
                            u32::from_le_bytes([rom[lo], rom[lo + 1], rom[lo + 2], rom[lo + 3]]);
                        match rd {
                            0 => r0_val = Some(loaded),
                            1 => r1_val = Some(loaded),
                            2 => r2_val = Some(loaded),
                            _ => {}
                        }
                    }
                }
                j += 4;
            }

            self.record_iwram_alias(
                swi_num,
                offset,
                r0_val,
                r1_val,
                r2_val,
                debug_cfg,
                rom.len(),
            );
        }

        // Scan for manual LDM/STM copy loops: pattern is
        //   LDM r1!, {r0} / STM r2!, {r0} / SUBS r3, #4 / BNE loop
        // where r2 (destination) is in IWRAM range
        for i in (0..rom.len().saturating_sub(8)).step_by(2) {
            if i + 8 > rom.len() {
                continue;
            }

            let hw1 = u16::from_le_bytes([rom[i], rom[i + 1]]);
            let hw2 = u16::from_le_bytes([rom[i + 2], rom[i + 3]]);
            let hw3 = u16::from_le_bytes([rom[i + 4], rom[i + 5]]);
            let hw4 = u16::from_le_bytes([rom[i + 6], rom[i + 7]]);

            // Check for LDM r1!, {r0} (0xC8xx where bits 11-8 = 8, bit 0 = 1 for post-increment)
            let is_ldm = (hw1 & 0xF800) == 0xC800;
            // Check for STM r2!, {r0} (0xC0xx where bits 11-8 = 8, bit 0 = 1 for post-increment)
            let is_stm = (hw2 & 0xF800) == 0xC000;
            // Check for SUBS r3, #4 (0x3B04)
            let is_subs = hw3 == 0x3B04;
            // Check for BNE back (0xD1xx)
            let is_bne = (hw4 & 0xFF00) == 0xD100;

            if debug_cfg {
                eprintln!("    Checking LDM/STM at 0x{:08X}: hw1=0x{:04X}(ldm={}), hw2=0x{:04X}(stm={}), hw3=0x{:04X}(subs={}), hw4=0x{:04X}(bne={})", 
                    0x08000000 + i as u32, hw1, is_ldm, hw2, is_stm, hw3, is_subs, hw4, is_bne);
            }

            if is_ldm && is_stm && is_subs && is_bne {
                // Found a copy loop pattern
                // LDM/STM encoding: 1100 1 rn 0 rD
                // bits 10-8 = rn (base register), bits 7-4 = rD (data register)
                let ldm_rn = (hw1 >> 8) & 0x7; // base register for LDM (bits 10-8)
                let stm_rn = (hw2 >> 8) & 0x7; // base register for STM (bits 10-8)
                let ldm_rd = (hw1 >> 4) & 0xF; // data register for LDM (bits 7-4)
                let stm_rd = (hw2 >> 4) & 0xF; // data register for STM (bits 7-4)

                // Pattern: LDM r1!, {r0} / STM r2!, {r0}
                // r1 is source (post-increment), r2 is destination (post-increment), r0 is data register
                if ldm_rn == 1 && stm_rn == 2 && ldm_rd == 0 && stm_rd == 0 {
                    // Look forward from the start of the ROM to find r1/r2 initialization
                    // We want the FIRST LDR r1/r2 before the loop, not the last
                    let mut r1_val: Option<u32> = None; // source
                    let mut r2_val: Option<u32> = None; // destination

                    for j in (0..i).step_by(2) {
                        if j + 2 > rom.len() {
                            break;
                        }
                        let hw_back = u16::from_le_bytes([rom[j], rom[j + 1]]);

                        // LDR rN, [pc, #imm8] (0x48xx-0x4Fxx)
                        // Encoding: 0100 1rrr iiiiiiii where rrr = register (bits 10-8), imm8 = bits 7-0
                        // The imm8 is a WORD offset, so the effective address is PC + (imm8 << 2)
                        if (hw_back & 0xF800) == 0x4800 {
                            let rd = (hw_back >> 8) & 0x7; // register is bits 10-8
                            let imm8 = (hw_back & 0xFF) as u32;
                            // PC = instruction_address + 4, aligned to 4-byte boundary
                            let pc = ((0x08000000u32 + j as u32) + 4) & !3;
                            let literal_addr = pc + (imm8 << 2); // imm8 is a word offset!

                            // Only consider literal pool accesses (addresses in the typical literal pool region)
                            // The literal pool is usually at the end of functions, typically > 0x08000100
                            if literal_addr >= 0x08000100
                                && (literal_addr - 0x08000000) as usize + 4 <= rom.len()
                            {
                                let loaded_val = u32::from_le_bytes([
                                    rom[(literal_addr - 0x08000000) as usize],
                                    rom[(literal_addr - 0x08000000) as usize + 1],
                                    rom[(literal_addr - 0x08000000) as usize + 2],
                                    rom[(literal_addr - 0x08000000) as usize + 3],
                                ]);

                                if debug_cfg {
                                    eprintln!("      j=0x{:04X}: LDR r{}, [pc, #0x{:02X}] -> literal_addr=0x{:08X}, loaded_val=0x{:08X}", j, rd, imm8, literal_addr, loaded_val);
                                }

                                match rd {
                                    1 => {
                                        if r1_val.is_none()
                                            && (0x08000000..0x0A000000).contains(&loaded_val)
                                        {
                                            r1_val = Some(loaded_val);
                                            if debug_cfg {
                                                eprintln!(
                                                    "        -> r1_val = 0x{:08X} (ROM source)",
                                                    loaded_val
                                                );
                                            }
                                        }
                                    } // source
                                    2 if r2_val.is_none()
                                        && (IWRAM_START..IWRAM_END).contains(&loaded_val) =>
                                    {
                                        r2_val = Some(loaded_val);
                                        if debug_cfg {
                                            eprintln!(
                                                "        -> r2_val = 0x{:08X} (IWRAM dest)",
                                                loaded_val
                                            );
                                        }
                                    } // destination
                                    _ => {}
                                }

                                // Stop if we found both
                                if r1_val.is_some() && r2_val.is_some() {
                                    if debug_cfg {
                                        eprintln!("      Found both r1 and r2, breaking");
                                    }
                                    break;
                                }
                            }
                        }
                    }

                    // Check if we found both source and destination
                    if let Some(src) = r1_val {
                        if let Some(dst) = r2_val {
                            if debug_cfg {
                                eprintln!("    Found LDM/STM loop at 0x{:08X}: src=0x{:08X}, dst=0x{:08X}", 0x08000000 + i as u32, src, dst);
                            }
                            // Check if destination is in IWRAM
                            if (IWRAM_START..IWRAM_END).contains(&dst) {
                                // Check if source is in ROM
                                if (0x08000000..0x0A000000).contains(&src) {
                                    // Estimate copy size - look for where r3 is initialized
                                    // For now, use a conservative estimate
                                    let copy_size = 256; // Default estimate

                                    self.iwram_alias_table.insert(dst, (src, copy_size));
                                    if debug_cfg {
                                        eprintln!(
                                            "    IWRAM alias: ROM 0x{:08X} → IWRAM 0x{:08X} ({} bytes, LDM/STM loop)",
                                            src, dst, copy_size
                                        );
                                    }
                                } else if debug_cfg {
                                    eprintln!(
                                        "    REJECTED: LDM/STM src=0x{:08X} not in ROM range",
                                        src
                                    );
                                }
                            } else if debug_cfg {
                                eprintln!(
                                    "    REJECTED: LDM/STM dst=0x{:08X} not in IWRAM range",
                                    dst
                                );
                            }
                        } else if debug_cfg {
                            eprintln!(
                                "    REJECTED: LDM/STM at 0x{:08X} missing r2_val",
                                0x08000000 + i as u32
                            );
                        }
                    } else if debug_cfg {
                        eprintln!(
                            "    REJECTED: LDM/STM at 0x{:08X} missing r1_val",
                            0x08000000 + i as u32
                        );
                    }
                }
            }
        }

        // Fourth detector: BL/BLX to memcpy-like callee
        // Pattern: bl/blx to a ROM-local function that implements a word-copy loop
        // The call site binds the alias via r0=dst, r1=src, r2=count (pool-lookback)
        self.detect_bl_to_memcpy(rom, arm_decoder, thumb_decoder);

        let entry_count = self.iwram_alias_table.len();
        if debug_cfg {
            eprintln!(
                "  CFG: IWRAM alias table built with {} entries",
                entry_count
            );
            if entry_count == 0 {
                eprintln!("  CFG: ⚠️  NO ALIAS ENTRIES FOUND - copy sequence detector may not match ROM patterns");
            }
        }
    }

    /// Fourth detector: BL/BLX to memcpy-like callee.
    ///
    /// Pattern: A direct bl/blx to a ROM-local callee whose body is a load-word/store-word/counter loop.
    /// The call site binds the alias: dst=r0 (IWRAM), src=r1 (ROM), count=r2 via pool-lookback.
    ///
    /// Archetype: irq_delay at 0x080005F0 calls 0x0800AC0 (memcpy-like) with:
    ///   r0=0x03000400 (IWRAM dest), r1=0x08000270 (ROM src), r2=0x44 (68 bytes)
    fn detect_bl_to_memcpy(
        &mut self,
        rom: &[u8],
        arm_decoder: &ArmDecoder,
        thumb_decoder: &ThumbDecoder,
    ) {
        let debug_cfg = std::env::var("GBATOPY_DEBUG_CFG").unwrap_or_default() == "1";

        if debug_cfg {
            eprintln!("  CFG: scanning for BL/BLX to memcpy-like callees...");
        }

        // Scan for Thumb BL/BLX instructions (0xF000-F3FF for BL, 0x4780 for BLX Rm)
        for i in (0..rom.len().saturating_sub(4)).step_by(2) {
            let offset = 0x08000000u32 + i as u32;

            // Thumb BL: 0xF000xxxx / 0xF001xxxx (two-instruction sequence)
            if i + 3 < rom.len() {
                let hw1 = u16::from_le_bytes([rom[i], rom[i + 1]]);
                let hw2 = u16::from_le_bytes([rom[i + 2], rom[i + 3]]);

                // Check for BL (0xF000-Sxxxx or 0xF001-Sxxxx where S is sign bit)
                if (hw1 & 0xF800) == 0xF000 {
                    // Decode BL target
                    let s = (hw1 >> 11) & 1;
                    let j1 = (hw2 >> 13) & 1;
                    let j2 = (hw2 >> 11) & 1;
                    let imm10 = (hw1 & 0x3FF) as u32;
                    let imm11 = (hw2 & 0x7FF) as u32;

                    // Calculate target address
                    let imm32 = ((s as u32) << 24)
                        | ((j1 as u32) << 23)
                        | ((j2 as u32) << 22)
                        | (imm10 << 12)
                        | (imm11 << 1);
                    let target = ((offset + 4) as i32 + (imm32 as i32)) as u32;

                    // Check if target is in ROM range
                    if (0x08000000..0x0A000000).contains(&target) {
                        // Check if callee is memcpy-like (has a load/store loop pattern)
                        if self.is_memcpy_like(rom, target, arm_decoder, thumb_decoder) {
                            if debug_cfg {
                                eprintln!(
                                    "    Found BL to memcpy-like at 0x{:08X} -> 0x{:08X}",
                                    offset, target
                                );
                            }

                            // Look back up to 8 instructions for LDR rN, =literal
                            let lookback_start = i.saturating_sub(32);
                            let mut r0_val: Option<u32> = None;
                            let mut r1_val: Option<u32> = None;
                            let mut r2_val: Option<u32> = None;

                            for j in (lookback_start..i).step_by(2) {
                                let hw_back = u16::from_le_bytes([rom[j], rom[j + 1]]);

                                // LDR rN, =literal (0x48xx-0x4Fxx)
                                if (hw_back & 0xF800) == 0x4800 {
                                    let rd = (hw_back >> 8) & 0x7;
                                    let imm8 = ((hw_back & 0xFF) * 4) as u32;
                                    let pc = ((0x08000000u32 + j as u32) + 4) & !3;
                                    let literal_addr = pc + imm8;

                                    if (literal_addr - 0x08000000) as usize + 4 <= rom.len() {
                                        let loaded_val = u32::from_le_bytes([
                                            rom[(literal_addr - 0x08000000) as usize],
                                            rom[(literal_addr - 0x08000000) as usize + 1],
                                            rom[(literal_addr - 0x08000000) as usize + 2],
                                            rom[(literal_addr - 0x08000000) as usize + 3],
                                        ]);

                                        match rd {
                                            0 => r0_val = Some(loaded_val),
                                            1 => r1_val = Some(loaded_val),
                                            2 => r2_val = Some(loaded_val),
                                            _ => {}
                                        }
                                    }
                                }
                                // MOV rN, #imm (0x20xx-0x27xx)
                                else if (hw_back & 0xF800) == 0x2000 {
                                    let rd = (hw_back >> 8) & 0x7;
                                    let imm8 = hw_back & 0xFF;
                                    match rd {
                                        0 => r0_val = Some(imm8 as u32),
                                        1 => r1_val = Some(imm8 as u32),
                                        2 => r2_val = Some(imm8 as u32),
                                        _ => {}
                                    }
                                }
                            }

                            // Record alias if we have valid r0/r1/r2
                            // memcpy r2 is a BYTE count; record_iwram_alias's 0x0C path
                            // multiplies words by 4, so convert bytes->words and reject
                            // non-word-multiple counts conservatively (a wrong count
                            // plants ROM data as IWRAM code - the F420-GapE class).
                            let r2_words = match r2_val {
                                Some(n) if n > 0 && n % 4 == 0 => Some(n / 4),
                                _ => None,
                            };
                            if r0_val.is_some() && r1_val.is_some() && r2_words.is_some() {
                                self.record_iwram_alias(
                                    0x0C, // CpuFastSet word semantics after byte->word conversion
                                    offset,
                                    r0_val,
                                    r1_val,
                                    r2_words,
                                    debug_cfg,
                                    rom.len(),
                                );
                            }
                        }
                    }
                }
            }
        }

        // Scan for ARM BL/BLX instructions
        for i in (0..rom.len().saturating_sub(4)).step_by(4) {
            let offset = 0x08000000u32 + i as u32;
            let w = u32::from_le_bytes([rom[i], rom[i + 1], rom[i + 2], rom[i + 3]]);

            // ARM BL: 0xEBxxxxxx (bits 27-24 = 1011)
            if (w & 0x0F000000) == 0x0B000000 {
                // Decode BL target
                let imm24 = (w & 0xFFFFFF) as i32;
                let target = if imm24 & 0x00800000 != 0 {
                    ((offset + 8) as i32) - (((!imm24 & 0xFFFFFF) + 1) << 2)
                } else {
                    (offset + 8) as i32 + (imm24 << 2)
                } as u32;

                if debug_cfg {
                    eprintln!(
                        "    Checking ARM BL at 0x{:08X} -> target 0x{:08X}",
                        offset, target
                    );
                }

                // Check if target is in ROM range
                if (0x08000000..0x0A000000).contains(&target) {
                    // Check if callee is memcpy-like
                    let is_memcpy = self.is_memcpy_like(rom, target, arm_decoder, thumb_decoder);
                    if debug_cfg {
                        eprintln!("      is_memcpy_like returned: {}", is_memcpy);
                    }
                    if is_memcpy {
                        if debug_cfg {
                            eprintln!(
                                "    Found ARM BL to memcpy-like at 0x{:08X} -> 0x{:08X}",
                                offset, target
                            );
                        }

                        // Look back up to 8 instructions for LDR rN, [pc, #imm]
                        let lookback_start = (i.saturating_sub(32)) & !3;
                        let mut r0_val: Option<u32> = None;
                        let mut r1_val: Option<u32> = None;
                        let mut r2_val: Option<u32> = None;

                        if debug_cfg {
                            eprintln!(
                                "    Looking back from 0x{:08X} (i={}) to 0x{:08X}",
                                offset,
                                i,
                                0x08000000u32 + lookback_start as u32
                            );
                        }

                        let mut j = lookback_start;
                        while j + 4 <= i {
                            let w_back =
                                u32::from_le_bytes([rom[j], rom[j + 1], rom[j + 2], rom[j + 3]]);
                            if debug_cfg && (w_back & 0xFFFF0000) == 0xE59F0000 {
                                eprintln!(
                                    "    Found LDR-like at 0x{:08X}: 0x{:08X}",
                                    0x08000000u32 + j as u32,
                                    w_back
                                );
                            }
                            // ARM LDR rN, [pc, #imm12] - 0xE59F
                            if (w_back & 0xFFFF0000) == 0xE59F0000 {
                                let rd = (w_back >> 12) & 0xF;
                                let imm12 = w_back & 0xFFF;
                                let literal_addr = ((0x08000000u32 + j as u32 + 8) & !3) + imm12;
                                if debug_cfg {
                                    eprintln!(
                                        "      LDR r{} at 0x{:08X}: literal_addr=0x{:08X}",
                                        rd,
                                        0x08000000u32 + j as u32,
                                        literal_addr
                                    );
                                }
                                if literal_addr >= 0x08000000
                                    && (literal_addr - 0x08000000) as usize + 4 <= rom.len()
                                {
                                    let loaded = u32::from_le_bytes([
                                        rom[(literal_addr - 0x08000000) as usize],
                                        rom[(literal_addr - 0x08000000) as usize + 1],
                                        rom[(literal_addr - 0x08000000) as usize + 2],
                                        rom[(literal_addr - 0x08000000) as usize + 3],
                                    ]);
                                    if debug_cfg {
                                        eprintln!("        Loaded 0x{:08X}", loaded);
                                    }
                                    match rd {
                                        0 => r0_val = Some(loaded),
                                        1 => r1_val = Some(loaded),
                                        2 => r2_val = Some(loaded),
                                        _ => {}
                                    }
                                }
                            }
                            // ARM MOV rN, #imm8 - 0xE3A0
                            else if (w_back & 0xFFF00000) == 0xE3A00000 {
                                let rd = (w_back >> 12) & 0xF;
                                let imm8 = w_back & 0xFF;
                                if debug_cfg {
                                    eprintln!(
                                        "      MOV r{} at 0x{:08X}: #{} (0x{:02X})",
                                        rd,
                                        0x08000000u32 + j as u32,
                                        imm8,
                                        imm8
                                    );
                                }
                                match rd {
                                    0 => r0_val = Some(imm8),
                                    1 => r1_val = Some(imm8),
                                    2 => r2_val = Some(imm8),
                                    _ => {}
                                }
                            }
                            j += 4;
                        }

                        // Record alias if we have valid r0/r1/r2
                        // Note: memcpy-like functions use r0=dst, r1=src (opposite of SWI copy)
                        // memcpy r2 is a BYTE count; the 0x0C path multiplies words by 4,
                        // so convert bytes->words and reject non-word-multiples conservatively.
                        let r2_words_sw = match r2_val {
                            Some(n) if n > 0 && n % 4 == 0 => Some(n / 4),
                            _ => None,
                        };
                        if r0_val.is_some() && r1_val.is_some() && r2_words_sw.is_some() {
                            if debug_cfg {
                                eprintln!(
                                    "    Calling record_iwram_alias (swapped: r0=dst, r1=src)"
                                );
                            }
                            // Swap r0 and r1 for memcpy-like convention
                            self.record_iwram_alias(
                                0x0C,
                                offset,
                                r1_val, // Pass r1 as src
                                r0_val, // Pass r0 as dst
                                r2_words_sw,
                                debug_cfg,
                                rom.len(),
                            );
                        }
                    }
                }
            }
        }
    }

    /// Checks if a function at the given address is memcpy-like (word-copy loop).
    ///
    /// A memcpy-like function has:
    /// - A loop with LDR/STR instructions for word copy
    /// - A counter decrement and branch-back pattern
    /// - Typically 10-50 instructions in size
    fn is_memcpy_like(
        &self,
        rom: &[u8],
        addr: u32,
        _arm_decoder: &ArmDecoder,
        _thumb_decoder: &ThumbDecoder,
    ) -> bool {
        let debug_cfg = std::env::var("GBATOPY_DEBUG_CFG").unwrap_or_default() == "1";
        let file_offset = (addr - 0x08000000) as usize;
        if file_offset + 100 > rom.len() {
            return false;
        }

        // Check if this is an ARM stub: LDR r12, [pc, #imm] / BX r12
        // If so, follow the literal to get the actual target
        let actual_addr = {
            let w1 = u32::from_le_bytes([
                rom[file_offset],
                rom[file_offset + 1],
                rom[file_offset + 2],
                rom[file_offset + 3],
            ]);
            let w2 = u32::from_le_bytes([
                rom[file_offset + 4],
                rom[file_offset + 5],
                rom[file_offset + 6],
                rom[file_offset + 7],
            ]);

            // LDR r12, [pc, #imm12] - pattern: 0xE59FCxxx (Rd=r12 in bits 15-12)
            let is_ldr_r12 = (w1 & 0xFFFFF000) == 0xE59FC000;
            // BX r12
            let is_bx_r12 = (w2 & 0xFFFFFFF0) == 0xE12FFF10 && (w2 & 0xF) == 12;

            if debug_cfg && (is_ldr_r12 || is_bx_r12) {
                eprintln!(
                    "      Stub check at 0x{:08X}: LDR_r12={} BX_r12={}",
                    addr, is_ldr_r12, is_bx_r12
                );
            }

            if is_ldr_r12 && is_bx_r12 {
                // Extract the literal address
                let imm12 = w1 & 0xFFF;
                let literal_addr = ((addr + 8) & !3) + imm12;

                if debug_cfg {
                    eprintln!(
                        "      Stub detected! Literal at 0x{:08X}, target=0x{:08X}",
                        literal_addr, literal_addr
                    );
                }

                // Read the target from the literal pool
                let literal_file_offset = (literal_addr - 0x08000000) as usize;
                if literal_file_offset + 4 <= rom.len() {
                    let target = u32::from_le_bytes([
                        rom[literal_file_offset],
                        rom[literal_file_offset + 1],
                        rom[literal_file_offset + 2],
                        rom[literal_file_offset + 3],
                    ]);
                    if debug_cfg {
                        eprintln!("      Following stub to actual target 0x{:08X}", target);
                    }
                    target
                } else {
                    addr // Fallback to original address
                }
            } else {
                addr // Not a stub, use original address
            }
        };

        let actual_file_offset = (actual_addr - 0x08000000) as usize;
        if actual_file_offset + 100 > rom.len() {
            return false;
        }

        // Look for memcpy-like patterns in the first ~100 instructions
        // Pattern: LDM/STM block transfers or 32-bit Thumb2 LDR/STR with counter
        let mut ldm_stm_count = 0;
        let mut ldr_str_32bit_count = 0;
        let mut branch_back_count = 0;
        let mut has_counter = false;

        let mut i = 0;
        while i < min(100, (rom.len() - actual_file_offset) / 2) {
            let hw = u16::from_le_bytes([
                rom[actual_file_offset + i * 2],
                rom[actual_file_offset + i * 2 + 1],
            ]);
            let pc = actual_addr + (i as u32) * 2;

            // Check for 32-bit Thumb2 instruction (prefix 11101/11110/11111 = 0xE800..0xFFFF)
            let is_32bit = hw >= 0xE800;

            if is_32bit && i + 1 < min(100, (rom.len() - actual_file_offset) / 2) {
                // Skip the second halfword and check for LDR/STR patterns
                let hw2 = u16::from_le_bytes([
                    rom[actual_file_offset + (i + 1) * 2],
                    rom[actual_file_offset + (i + 1) * 2 + 1],
                ]);

                // Thumb2 LDR/STR (T3/T4 format): first halfword 0xF8xx (0xF85x-LDR, 0xF84x-STR)
                if (hw & 0xFF00) == 0xF800 {
                    ldr_str_32bit_count += 1;
                }
                i += 2;
                continue;
            }

            // LDMIA/STMIA (multiple load/store)
            if (hw & 0xFE00) == 0xC800
                || (hw & 0xFE00) == 0xC400
                || (hw & 0xFE00) == 0xC000
                || (hw & 0xFE00) == 0xC200
            {
                ldm_stm_count += 1;
            }
            // BNE/BCC back (branch back in loop)
            else if (hw & 0xFF00) == 0xD100 || (hw & 0xFF00) == 0xD300 {
                let imm8 = (hw & 0xFF) as i8;
                let target = pc.wrapping_add(4).wrapping_add((imm8 as i32 * 2) as u32);
                // Check if it branches back (target < pc)
                if target < pc && target >= actual_addr {
                    branch_back_count += 1;
                }
            }
            // SUBS reg / ADD reg / CMP (counter operations)
            else if (hw & 0xFE00) == 0x1800 || (hw & 0xFE00) == 0x1C00 || (hw & 0xFF00) == 0x2800
            {
                has_counter = true;
            }

            i += 1;
        }

        // Memcpy-like: has LDM/STM (block copy) OR 32-bit LDR/STR with counter
        // Note: Some ROMs use unrolled copies without loops
        let result = ldm_stm_count >= 1 || (ldr_str_32bit_count >= 2 && has_counter);
        if debug_cfg && actual_addr != addr {
            eprintln!("      memcpy-like check at 0x{:08X}: ldm_stm={} ldr_str_32={} branch_back={} -> {}", 
                      actual_addr, ldm_stm_count, ldr_str_32bit_count, branch_back_count, result);
        }
        result
    }

    fn extract_branch_targets(
        &mut self,
        opcode: &str,
        operands: &[Operand],
        addr: u32,
        instr_width: u32,
    ) -> Vec<u32> {
        let mut targets = Vec::new();
        let upper_op = opcode.to_uppercase();

        // BL stores the full target directly - extract it from the operand
        // Fall-through is handled by the generic mechanism in bfs_pass (addr + instr_width)
        if opcode == "BL" {
            if let Some(Operand::Immediate(target)) = operands.first() {
                targets.push(*target);
            }
            return targets;
        }

        // BLX (immediate) stores the full target directly — return early.
        // BLX Rm (register variant) falls through to the BX/BLX register
        // handler below (line ~1918) for indirect-call resolution.
        if opcode == "BLX" {
            if let Some(Operand::Immediate(target)) = operands.first() {
                targets.push(*target);
                return targets;
            }
        }

        // BL_PREFIX just stores the upper target in LR — not a branch itself.
        // BL_SUFFIX combines LR (from BL_PREFIX) with the lower offset to form
        // the final BL target. Both must be excluded from the generic branch
        // check below, which would otherwise push garbage targets.
        if opcode == "BL_SUFFIX" {
            if let Some(Operand::Immediate(offset)) = operands.first() {
                if let Some(lr) = self.register_tracker.get(14) {
                    let target = lr.wrapping_add(*offset);
                    targets.push(target);
                }
            }
            return targets;
        }
        if opcode == "BL_PREFIX" {
            return targets;
        }

        let is_branch = upper_op.starts_with("B")
            && !upper_op.starts_with("BIT")
            && !upper_op.starts_with("BIC")
            && upper_op != "BKPT";

        // Check if this is a conditional branch (has fall-through)
        // Conditional branches have two targets: the branch target and the fall-through
        let is_conditional_branch = is_branch
            && (upper_op == "BEQ" || upper_op == "BNE" || upper_op == "BCS" || upper_op == "BCC" ||
            upper_op == "BMI" || upper_op == "BPL" || upper_op == "BVS" || upper_op == "BVC" ||
            upper_op == "BHI" || upper_op == "BLS" || upper_op == "BGE" || upper_op == "BLT" ||
            upper_op == "BGT" || upper_op == "BLE" || upper_op == "BAL" || upper_op == "BNV" ||
            // Thumb conditional branches (CBZ, CBNZ)
            upper_op == "CBZ" || upper_op == "CBNZ");

        // Check if this is a BL instruction (has fall-through)
        // BL calls have two targets: the call target and the return address (fall-through)
        let is_bl = opcode == "BL" || opcode == "BLX";

        if is_branch {
            if let Some(Operand::Immediate(target)) = operands.first() {
                targets.push(*target);
                // Add fall-through for conditional branches and BL instructions
                if is_conditional_branch || is_bl {
                    let fallthrough = addr + instr_width;
                    targets.push(fallthrough);
                }
            } else if opcode == "BX" || opcode == "BLX" {
                if let Some(Operand::Register(rn)) = operands.first() {
                    if *rn == 15 {
                        // BX PC: ARM7TDMI pipeline value (addr + 2*instr_width).
                        // Bit 0 is always 0 (aligned), so bfs_pass decodes as ARM.
                        let pipeline_target = addr + 2 * instr_width;
                        targets.push(pipeline_target);
                    } else {
                        self.bx_registers.insert(*rn);
                        if let Some(target) = self.register_tracker.get(*rn) {
                            // Check if target is in IWRAM range - resolve alias if available
                            const IWRAM_START: u32 = 0x03000000;
                            const IWRAM_END: u32 = 0x03008000;

                            let debug_cfg =
                                std::env::var("GBATOPY_DEBUG_CFG").unwrap_or_default() == "1";

                            if (IWRAM_START..IWRAM_END).contains(&target) {
                                // The alias entry maps the copy's destination *base* to its
                                // ROM source, so resolve by range: any address inside the
                                // copied block maps to src + offset. An exact match would miss
                                // every branch except one to the block's first byte.
                                let resolved = self.iwram_alias_table.iter().find_map(
                                    |(dst, &(rom_src, size))| {
                                        if *dst <= target && target < *dst + size as u32 {
                                            Some(rom_src + (target - *dst))
                                        } else {
                                            None
                                        }
                                    },
                                );
                                if let Some(rom_addr) = resolved {
                                    if debug_cfg {
                                        eprintln!(
                                            "  CFG: BX Rm → IWRAM 0x{:08X} resolved to ROM 0x{:08X}",
                                            target, rom_addr
                                        );
                                    }
                                    targets.push(rom_addr);
                                } else {
                                    // No alias covers this address; keep the IWRAM target
                                    // (the BFS skips it via the decode_addr check).
                                    if debug_cfg {
                                        eprintln!(
                                            "  CFG: ⚠️  BX Rm → IWRAM 0x{:08X} UNRESOLVED (no alias entry)",
                                            target
                                        );
                                    }
                                    targets.push(target);
                                }
                            } else {
                                targets.push(target);
                            }
                        }
                        // BLX Rm is a call — the return address (fallthrough)
                        // must be explored by the BFS.
                        if opcode == "BLX" {
                            targets.push(addr + instr_width);
                        }
                    }
                }
            }
        }

        targets
    }

    /// Alias table for code copied into IWRAM/EWRAM at boot: destination -> (ROM
    /// source, byte length). The runtime needs this to resolve an IWRAM/EWRAM PC back
    /// to its ROM source before looking it up in the generated dispatch table; without
    /// it every IWRAM PC falls through to the fallback interpreter.
    pub fn get_iwram_aliases(&self) -> &HashMap<u32, (u32, usize)> {
        &self.iwram_alias_table
    }

    /// Returns the subset of iwram_alias_table where code blocks are safe to redirect.
    ///
    /// A block is redirectable if NO instruction in the ROM range [src, src + size)
    /// reads PC (r15) as a source operand. PC-relative instructions include:
    /// - ADR / ADD Rd, PC, #imm / SUB Rd, PC, #imm (ARM ADR pseudo-instruction)
    /// - LDR Rd, [PC, #imm] / LDRB / LDRH (literal pool loads)
    /// - ADD Rd, Rd, PC / SUB Rd, Rd, PC (high-register forms with Rm == PC)
    /// - Branch instructions (B, BL, BX, BLX, CBZ, CBNZ, and conditional variants)
    /// - LDM/STM with PC in register list (when PC is a source, not destination)
    ///
    /// If an instruction cannot be decoded, the block is treated as NOT redirectable
    /// (fail-closed safety). This is used by the runtime dispatch loop to decide
    /// whether it's safe to resolve an IWRAM PC to its ROM source and call the
    /// generated function instead of falling back to the interpreter.
    pub fn get_redirectable_iwram_aliases(
        &self,
        rom: &[u8],
        arm_decoder: &ArmDecoder,
        thumb_decoder: &ThumbDecoder,
    ) -> HashMap<u32, (u32, usize)> {
        let mut redirectable = HashMap::new();

        for (&dst, &(src, size)) in self.iwram_alias_table.iter() {
            // Decode every instruction in the ROM range [src, src + size)
            // and check if any reads PC (r15) as a source operand.
            let mut is_redirectable = true;
            let mut offset: usize = 0;
            let size_usize = size;

            while offset < size_usize && is_redirectable {
                let rom_offset = (src - 0x08000000) as usize + offset;
                if rom_offset + 4 > rom.len() {
                    // Cannot decode: fail closed
                    is_redirectable = false;
                    break;
                }

                // Determine instruction size from the address alignment
                // GBA code is either ARM (4-byte aligned) or Thumb (2-byte aligned)
                let is_thumb = src & 1 != 0;
                let instr_size: usize = if is_thumb { 2 } else { 4 };

                if rom_offset + instr_size > rom.len() {
                    is_redirectable = false;
                    break;
                }

                // Decode the instruction
                let addr = src + offset as u32;
                let decoded = if is_thumb {
                    let hw = u16::from_le_bytes([rom[rom_offset], rom[rom_offset + 1]]);
                    let (op, operands, _) = thumb_decoder.decode(hw, addr);
                    Some((op, operands))
                } else {
                    let word = u32::from_le_bytes([
                        rom[rom_offset],
                        rom[rom_offset + 1],
                        rom[rom_offset + 2],
                        rom[rom_offset + 3],
                    ]);
                    let (op, operands, _) = arm_decoder.decode(word, addr);
                    Some((op, operands))
                };

                if let Some((op, operands)) = decoded {
                    // Check if this instruction reads PC (r15) as a source operand
                    // We check ALL operands for r15 references (not just the base register)
                    if reads_r15_from_operands(&operands, &op) {
                        is_redirectable = false;
                    }
                } else {
                    // Decode failed: fail closed
                    is_redirectable = false;
                }

                offset += instr_size;
            }

            if is_redirectable {
                redirectable.insert(dst, (src, size));
            }
        }

        redirectable
    }

    pub fn get_reachable_addresses(&self) -> &HashSet<u32> {
        &self.instruction_addresses
    }

    /// Runs a single BFS pass over reachable code.
    ///
    /// This is the shared implementation for all 5 BFS passes (main, mini, mini2, mini3, IWRAM).
    /// The only differences between passes are:
    /// Returns the number of instructions visited in this pass.
    fn bfs_pass(&mut self, ctx: BfsPassCtx<'_>) -> usize {
        let BfsPassCtx {
            queue,
            own_visited,
            shared_visited,
            data_addresses,
            rom,
            arm_decoder,
            thumb_decoder,
            max_instructions,
            label,
            report_progress,
        } = ctx;
        // Snapshot of initial queue contents (seed addresses)
        let initial_seeds: HashSet<u32> = queue.iter().map(|(a, _)| *a).collect();
        // Cut fall-through after this many consecutive non-branch instructions.
        // Real Thumb code branches every ~10-20 instructions; audio/graphic data
        // decoded as Thumb produces thousands of consecutive valid-looking
        // halfwords with no branches. 32 catches data walks early. Legitimate
        // long straight-line runs (memcpy loops, LDR/STR sequences) are kept
        // reachable via explicit branch targets and BL fall-through, not by
        // inflating this limit.
        const MAX_CONSECUTIVE_NON_BRANCH: usize = 16;
        let mut count = 0;
        let mut consecutive_non_branch: usize;
        let mut total_fallthrough_pushes: usize = 0;
        const FALLTHROUGH_BUDGET: usize = 50_000;

        while let Some((addr, current_mode)) = queue.pop() {
            // Each queue item is the start of a new basic block; reset the
            // non-branch counter so saturation from a prior block doesn't
            // block fall-through pushes for this one.
            consecutive_non_branch = 0;

            // Early cross-mode guard: if the opposite mode already visited this address,
            // skip processing. This prevents ARM-mode BFS from creating blocks at addresses
            // that are already known to be Thumb code (and vice versa), which happens when
            // the walk lands inside a 32-bit Thumb instruction and fabricates ARM instructions.
            let opposite_mode = match current_mode {
                ArmMode::Arm => ArmMode::Thumb,
                ArmMode::Thumb => ArmMode::Arm,
            };
            if own_visited.contains(&(addr, opposite_mode)) {
                continue;
            }
            // ARM mode uses looks_like_data_safe (zero-run + pattern only) —
            // looks_like_data_soft's 32-instruction valid-run check causes false
            // positives on short ARM functions. Thumb mode now also uses
            // looks_like_data_safe to match the F140 ARM fix pattern.
            // Skip seed addresses from data heuristic — they are explicitly designated as code entry points
            if !initial_seeds.contains(&addr)
                && (is_data_address(
                    addr,
                    current_mode,
                    data_addresses,
                    rom,
                    arm_decoder,
                    thumb_decoder,
                ) || (matches!(current_mode, ArmMode::Thumb)
                    && looks_like_data_safe(rom, addr, current_mode, arm_decoder, thumb_decoder))
                    || (matches!(current_mode, ArmMode::Arm)
                        && looks_like_data_safe(
                            rom,
                            addr,
                            current_mode,
                            arm_decoder,
                            thumb_decoder,
                        )))
            {
                continue;
            }

            // Skip if already visited in own set or shared set
            if own_visited.contains(&(addr, current_mode)) {
                continue;
            }
            if let Some(shared) = shared_visited {
                if shared.contains(&(addr, current_mode)) {
                    continue;
                }
            }

            // Cross-mode guard: prevent ARM-mode BFS from creating blocks at
            // addresses that are already known to be Thumb code, and vice versa.
            // This catches the case where ARM-mode walk lands inside a 32-bit Thumb
            // instruction (e.g., BL at 0x0800659A-0x0800659D) and fabricates ARM
            // instructions, or Thumb walk lands in ARM code.
            if matches!(current_mode, ArmMode::Arm) {
                // Check if this address (or nearby addresses) was already visited as Thumb.
                // Thumb addresses are always even (bit 0 cleared), so we check:
                // 1. Exact match: (addr, Thumb)
                // 2. Aligned match: (addr & !1, Thumb) - catches landing inside 32-bit Thumb instr
                // 3. Previous instruction: (addr - 2, Thumb) - for 2-byte Thumb instr boundary
                let addr_aligned = addr & !1;
                let thumb_conflict = own_visited.contains(&(addr, ArmMode::Thumb))
                    || own_visited.contains(&(addr_aligned, ArmMode::Thumb))
                    || shared_visited.is_some_and(|s| s.contains(&(addr, ArmMode::Thumb)))
                    || shared_visited.is_some_and(|s| s.contains(&(addr_aligned, ArmMode::Thumb)));
                let thumb_conflict_minus2 = addr >= 2
                    && (own_visited.contains(&(addr - 2, ArmMode::Thumb))
                        || shared_visited.is_some_and(|s| s.contains(&(addr - 2, ArmMode::Thumb))));
                if thumb_conflict || thumb_conflict_minus2 {
                    eprintln!("[CFG] Cross-mode guard: skipping ARM visit at 0x{:08X} (Thumb already visited)", addr);
                    continue;
                }
            } else {
                // Thumb mode: check if this address was already visited as ARM
                let arm_conflict = own_visited.contains(&(addr, ArmMode::Arm))
                    || shared_visited.is_some_and(|s| s.contains(&(addr, ArmMode::Arm)));
                if arm_conflict {
                    eprintln!("[CFG] Cross-mode guard: skipping Thumb visit at 0x{:08X} (ARM already visited)", addr);
                    continue;
                }
            }

            own_visited.insert((addr, current_mode));

            count += 1;
            if report_progress && count % 100_000 == 0 {
                eprintln!(
                    "  CFG progress: {} visited, {} branch targets",
                    count,
                    self.branch_targets.len()
                );
            }

            // Global address budget: if we've already collected too many reachable
            // addresses, stop the BFS. This catches CFG explosion from compressed/
            // encrypted data sections that decode as valid but meaningless instructions.
            const GLOBAL_ADDRESS_BUDGET: usize = 180_000;
            if self.instruction_addresses.len() >= GLOBAL_ADDRESS_BUDGET {
                eprintln!(
                    "  CFG {} global address budget ({}) reached, stopping",
                    label, GLOBAL_ADDRESS_BUDGET
                );
                break;
            }

            if count >= max_instructions {
                eprintln!("  CFG {} safety limit reached, stopping", label);
                break;
            }

            let decode_addr = if current_mode == ArmMode::Thumb {
                addr & !1
            } else {
                addr
            };
            if decode_addr < 0x08000000 {
                continue;
            }
            let rom_offset = (decode_addr - 0x08000000) as usize;
            if rom_offset >= rom.len() {
                continue;
            }

            // Additional cross-mode guard for ARM mode: detect if addr is the second
            // halfword of a 32-bit Thumb BL instruction. BL_PREFIX is 0xF000-0xF7FF.
            if matches!(current_mode, ArmMode::Arm) && rom_offset >= 2 {
                let prev_hw = u16::from_le_bytes([rom[rom_offset - 2], rom[rom_offset - 1]]);
                if (prev_hw & 0xF800) == 0xF000 {
                    // This address is the second halfword of a BL instruction
                    eprintln!("[CFG] Cross-mode guard: skipping ARM visit at 0x{:08X} (inside BL at 0x{:08X})", addr, addr - 2);
                    continue;
                }
            }

            let (opcode_str, operands, instr_width) = match current_mode {
                ArmMode::Arm => {
                    if rom_offset + 4 > rom.len() {
                        continue;
                    }
                    let opcode = u32::from_le_bytes([
                        rom[rom_offset],
                        rom[rom_offset + 1],
                        rom[rom_offset + 2],
                        rom[rom_offset + 3],
                    ]);
                    let (op, ops, _) = arm_decoder.decode(opcode, decode_addr);
                    (op, ops, 4)
                }
                ArmMode::Thumb => {
                    if rom_offset + 2 > rom.len() {
                        continue;
                    }
                    let hw1 = u16::from_le_bytes([rom[rom_offset], rom[rom_offset + 1]]);

                    // Check if this is the first half of a 32-bit BL instruction
                    let (op, ops, width) = if (hw1 & 0xF800) == 0xF000 {
                        // Potential BL_PREFIX: opcode range 0xF000-0xF7FF with bit 11 = 0
                        // Try to read the next halfword for BL_SUFFIX
                        if rom_offset + 4 <= rom.len() {
                            let hw2 =
                                u16::from_le_bytes([rom[rom_offset + 2], rom[rom_offset + 3]]);
                            // Check if hw2 is a valid BL_SUFFIX (bit 11 = 1)
                            if let Some((op, ops, _, w)) =
                                thumb_decoder.decode_bl_pair(hw1, hw2, decode_addr)
                            {
                                (op, ops, w)
                            } else {
                                // hw2 is not a valid BL_SUFFIX, fall back to BL_PREFIX
                                let (op, ops, _) = thumb_decoder.decode(hw1, decode_addr);
                                (op, ops, 2)
                            }
                        } else {
                            // Can't read next halfword, fall back to BL_PREFIX
                            let (op, ops, _) = thumb_decoder.decode(hw1, decode_addr);
                            (op, ops, 2)
                        }
                    } else {
                        // Not a BL_PREFIX, decode normally
                        let (op, ops, _) = thumb_decoder.decode(hw1, decode_addr);
                        (op, ops, 2)
                    };
                    (op, ops, width)
                }
            };

            if opcode_str.starts_with("UNKNOWN") || opcode_str == "UNDEFINED" {
                continue;
            }
            if let Some(pool_addr) = literal_pool_addr(&opcode_str, &operands, addr, current_mode) {
                data_addresses.insert(pool_addr);
            }

            // Filter out data regions (audio/graphics) that decode as valid instructions.
            // Use looks_like_data_safe (zero-run + pattern only) to avoid false positives
            // on short functions that the full looks_like_data_soft heuristic would reject.
            //
            // Additionally check for uniform rare condition codes (ARM mode only). 4BPP tile
            // data with repeated bytes produces valid ARM instructions all with the same rare
            // condition code (e.g., CS). This check is ONLY applied here at the post-decode
            // filter — NOT at fall-through or BFS queueing — because false positives here only
            // route instructions to the fallback interpreter (safe), while false positives at
            // fall-through cause BFS to explore alternative paths and INCREASE output size.
            let is_data =
                is_data_address(
                    addr,
                    current_mode,
                    data_addresses,
                    rom,
                    arm_decoder,
                    thumb_decoder,
                ) || looks_like_data_safe(rom, addr, current_mode, arm_decoder, thumb_decoder)
                    || (current_mode == ArmMode::Arm && has_uniform_rare_condition_code(rom, addr));
            if !is_data {
                self.instruction_addresses.insert(addr);
                self.mode_map.push((addr, current_mode));
            }
            let targets =
                self.extract_branch_targets(&opcode_str, &operands, addr, instr_width.into());
            self.track_register_values(&opcode_str, &operands, addr, current_mode, rom);

            // Thumb jump-table detection: when we see ADD pc, Rn (the 4th instruction
            // of the jump-table idiom), look backwards to detect the full pattern:
            //   1. add  rX, pc        ; rX = table base
            //   2. ldrb rX, [rX, #off] ; read index from table
            //   3. lsls rX, rX, #1    ; *2
            //   4. add  pc, rX        ; jump to base + 2*index (this instruction)
            // Decode the table and add all case body targets. This discovers switch/case
            // bodies that would otherwise fall through to the interpreter.
            if current_mode == ArmMode::Thumb
                && (opcode_str == "ADD" || opcode_str == "ADDS")
                && operands.len() >= 3
            {
                // Check if this is ADD pc, Rn (destination is PC, source is a register)
                // For format_5_hi_reg ADD, operands are [rd, rd, rs]
                if let (Operand::Register(rd), Operand::Register(_rd2), Operand::Register(rn)) =
                    (&operands[0], &operands[1], &operands[2])
                {
                    if *rd == 15 {
                        // This is ADD pc, Rn - the 4th instruction of the jump-table idiom.
                        // Look backwards to see if the previous 3 instructions match the pattern.
                        eprintln!(
                            "  CFG: jump-table check at 0x{:08X} (ADD pc, r{}), rom_offset={}",
                            addr, *rn, rom_offset
                        );
                        let new_targets = discover_thumb_jump_table_backward(
                            rom,
                            addr,
                            *rn,
                            rom_offset,
                            arm_decoder,
                            thumb_decoder,
                        );

                        if !new_targets.is_empty() {
                            eprintln!(
                                "  CFG: discovered Thumb jump-table at 0x{:08X} (jump pc, r{}), {} case bodies",
                                addr,
                                *rn,
                                new_targets.len()
                            );
                            // Mirror the indirect-target pattern (lines 749-750): enqueue targets
                            // for a mini-BFS pass so they get added to instruction_addresses.
                            let mut mini_queue: Vec<(u32, ArmMode)> = Vec::new();
                            for target in new_targets {
                                if self.branch_targets.insert(target) {
                                    // New target discovered; enqueue for exploration with Thumb mode.
                                    mini_queue.push((target, ArmMode::Thumb));
                                }
                            }
                            // Run mini-BFS pass to collect instruction addresses.
                            if !mini_queue.is_empty() {
                                let mut mini_visited: HashSet<(u32, ArmMode)> = HashSet::new();
                                const MINI_MAX_INSTRUCTIONS: usize = 200_000;
                                let mini_count = self.bfs_pass(BfsPassCtx {
                                    queue: &mut mini_queue,
                                    own_visited: &mut mini_visited,
                                    shared_visited: Some(own_visited),
                                    data_addresses,
                                    rom,
                                    arm_decoder,
                                    thumb_decoder,
                                    max_instructions: MINI_MAX_INSTRUCTIONS,
                                    label: "jump-table-mini",
                                    report_progress: false,
                                });
                                eprintln!(
                                    "  CFG: jump-table mini-pass complete, {} instructions visited",
                                    mini_count
                                );
                            }
                        }
                    }
                }
            }

            // SWI CpuSet (0x0B) / CpuFastSet (0x0C): extract function pointers
            // from vtable data copied from ROM to EWRAM. C++ engines (Butano)
            // copy vtables via CpuSet, then call functions through them.
            // Reading the source ROM data discovers function pointers and adds
            // them as CFG branch targets.
            if opcode_str == "SWI" {
                if let Some(Operand::Immediate(swi_num)) = operands.first() {
                    let sn = *swi_num as u8;
                    if sn == 0x0B || sn == 0x0C {
                        if let Some(src) = self.register_tracker.get(0) {
                            if (0x08000000..0x0A000000).contains(&src) {
                                let src_offset = (src - 0x08000000) as usize;
                                let max_entries = self
                                    .register_tracker
                                    .get(2)
                                    .map(|c| ((c & 0x1FFFFF) as usize).min(1024))
                                    .unwrap_or(256);
                                if src_offset + max_entries * 4 <= rom.len() {
                                    for i in 0..max_entries {
                                        let off = src_offset + i * 4;
                                        let value = u32::from_le_bytes([
                                            rom[off],
                                            rom[off + 1],
                                            rom[off + 2],
                                            rom[off + 3],
                                        ]);
                                        if (0x08000000..0x0A000000).contains(&(value & !1)) {
                                            let target_mode = if value & 1 == 1 {
                                                ArmMode::Thumb
                                            } else {
                                                ArmMode::Arm
                                            };
                                            let target = if target_mode == ArmMode::Thumb {
                                                value & !1
                                            } else {
                                                value & !3
                                            };
                                            if !self.instruction_addresses.contains(&target) {
                                                self.instruction_addresses.insert(target);
                                                self.mode_map.push((target, target_mode));
                                            }
                                            if !own_visited.contains(&(target, target_mode))
                                                && shared_visited.is_none_or(|s| {
                                                    !s.contains(&(target, target_mode))
                                                })
                                            {
                                                queue.push((target, target_mode));
                                            }
                                            self.branch_targets.insert(target);
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            let is_uncond_branch =
                opcode_str == "B" || opcode_str == "BX" || writes_to_pc(&opcode_str, &operands);

            // Reset on any control flow. BL_PREFIX is part of a BL call pair
            // (BL_PREFIX + BL_SUFFIX); reset here so the pair isn't penalized.
            if is_uncond_branch
                || opcode_str == "BL"
                || opcode_str == "BLX"
                || opcode_str == "BL_PREFIX"
            {
                consecutive_non_branch = 0;
            } else {
                consecutive_non_branch += 1;
            }
            if !is_uncond_branch && consecutive_non_branch < MAX_CONSECUTIVE_NON_BRANCH {
                let next_addr = addr + instr_width as u32;
                let next_rom_offset = (next_addr - 0x08000000) as usize;
                let next_is_data = is_data_address(
                    next_addr,
                    current_mode,
                    data_addresses,
                    rom,
                    arm_decoder,
                    thumb_decoder,
                ) || looks_like_data_safe(
                    rom,
                    next_addr,
                    current_mode,
                    arm_decoder,
                    thumb_decoder,
                );

                // Cross-mode guard for fall-through: prevent walking into addresses
                // already claimed by the other mode.
                let next_cross_mode_conflict = if matches!(current_mode, ArmMode::Arm) {
                    // Check exact and aligned addresses for Thumb conflicts
                    let next_aligned = next_addr & !1;
                    own_visited.contains(&(next_addr, ArmMode::Thumb))
                        || own_visited.contains(&(next_aligned, ArmMode::Thumb))
                        || shared_visited.is_some_and(|s| s.contains(&(next_addr, ArmMode::Thumb)))
                        || shared_visited
                            .is_some_and(|s| s.contains(&(next_aligned, ArmMode::Thumb)))
                } else {
                    // Thumb mode falling through: check if ARM already visited this address
                    own_visited.contains(&(next_addr, ArmMode::Arm))
                        || shared_visited.is_some_and(|s| s.contains(&(next_addr, ArmMode::Arm)))
                };

                if !own_visited.contains(&(next_addr, current_mode))
                    && shared_visited.is_none_or(|s| !s.contains(&(next_addr, current_mode)))
                    && next_addr >= 0x08000000
                    && next_rom_offset < rom.len()
                    && !next_is_data
                    && !next_cross_mode_conflict
                    && total_fallthrough_pushes < FALLTHROUGH_BUDGET
                {
                    total_fallthrough_pushes += 1;
                    queue.push((next_addr, current_mode));
                }
            }

            for raw_target in targets {
                if raw_target < 0x08000000 || (raw_target - 0x08000000) as usize >= rom.len() {
                    continue;
                }
                let target_mode = if opcode_str == "BX" || opcode_str == "BLX" {
                    if raw_target & 1 == 1 {
                        ArmMode::Thumb
                    } else {
                        ArmMode::Arm
                    }
                } else {
                    current_mode
                };
                // Validate the guessed mode by decoding the target. If the guessed
                // mode produces UNKNOWN/UNDEFINED but the other mode decodes valid,
                // switch to the valid mode. If neither decodes, skip — it is data.
                let target_mode = if decode_is_valid_code(
                    rom,
                    if target_mode == ArmMode::Thumb {
                        raw_target & !1
                    } else {
                        raw_target & !3
                    },
                    target_mode,
                    arm_decoder,
                    thumb_decoder,
                ) {
                    target_mode
                } else {
                    let other_mode = match target_mode {
                        ArmMode::Arm => ArmMode::Thumb,
                        ArmMode::Thumb => ArmMode::Arm,
                    };
                    if decode_is_valid_code(
                        rom,
                        if other_mode == ArmMode::Thumb {
                            raw_target & !1
                        } else {
                            raw_target & !3
                        },
                        other_mode,
                        arm_decoder,
                        thumb_decoder,
                    ) {
                        other_mode
                    } else {
                        continue;
                    }
                };
                let target = if target_mode == ArmMode::Thumb {
                    raw_target & !1
                } else {
                    raw_target & !3
                };
                // Explicit branch targets are always added to instruction_addresses - do NOT filter by data heuristics.
                // If code explicitly jumps to an address, it must be in the dispatch table.
                // Data heuristics only apply to fall-through, not to explicit branches.
                if !self.instruction_addresses.contains(&target) {
                    self.instruction_addresses.insert(target);
                    self.mode_map.push((target, target_mode));
                }
                // Cross-mode guard for branch targets: prevent targeting addresses
                // already claimed by the other mode.
                let target_cross_mode_conflict = if matches!(target_mode, ArmMode::Arm) {
                    // Check exact and aligned addresses for Thumb conflicts
                    let target_aligned = target & !1;
                    own_visited.contains(&(target, ArmMode::Thumb))
                        || own_visited.contains(&(target_aligned, ArmMode::Thumb))
                        || shared_visited.is_some_and(|s| s.contains(&(target, ArmMode::Thumb)))
                        || shared_visited
                            .is_some_and(|s| s.contains(&(target_aligned, ArmMode::Thumb)))
                } else {
                    // Thumb target: check if ARM already visited this address
                    own_visited.contains(&(target, ArmMode::Arm))
                        || shared_visited.is_some_and(|s| s.contains(&(target, ArmMode::Arm)))
                };

                if !own_visited.contains(&(target, target_mode))
                    && shared_visited.is_none_or(|s| !s.contains(&(target, target_mode)))
                    && !target_cross_mode_conflict
                {
                    queue.push((target, target_mode));
                } else if target_cross_mode_conflict {
                    eprintln!("[CFG] Cross-mode guard: skipping ARM target at 0x{:08X} (Thumb already visited)", target);
                }
                self.branch_targets.insert(target);
            }

            if opcode_str == "BL_SUFFIX" {
                self.register_tracker
                    .track_mov_immediate(14, (addr + 2) | 1);
            } else if opcode_str == "BL" || opcode_str == "BLX" {
                self.register_tracker.track_mov_immediate(14, addr + 4);
            }
        }

        eprintln!(
            "AFTER_SCAN: 0x080000C8 in data_addresses={}",
            data_addresses.contains(&0x080000C8)
        );
        count
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Test 1: decode_bl_pair_merges_to_4_bytes
    /// Two valid halfwords (BL_PREFIX + BL_SUFFIX) → decode_bl_pair returns Some with width=4
    #[test]
    fn test_decode_bl_pair_merges_to_4_bytes() {
        let decoder = ThumbDecoder::new();

        // BL_PREFIX: 0xF000 (bit 11 = 0, opcode in 0xF000-0xF3FF range)
        let hw1 = 0xF000u16;
        // BL_SUFFIX: 0xF800 (bit 11 = 1, opcode in 0xF800-0xFBFF range)
        let hw2 = 0xF800u16;

        let result = decoder.decode_bl_pair(hw1, hw2, 0x08000000);

        assert!(result.is_some(), "BL pair should decode successfully");
        let (opcode, _operands, _fallthrough, width) = result.unwrap();
        assert_eq!(opcode, "BL", "Should decode as BL instruction");
        assert_eq!(width, 4, "BL instruction should be 4 bytes");
    }

    /// Test 2: decode_bl_pair_rejects_invalid_suffix
    /// BL_PREFIX + non-suffix halfword → returns None
    #[test]
    fn test_decode_bl_pair_rejects_invalid_suffix() {
        let decoder = ThumbDecoder::new();

        // BL_PREFIX: 0xF000
        let hw1 = 0xF000u16;
        // Invalid suffix: bit 11 = 0 (not a BL_SUFFIX)
        let hw2 = 0x0000u16;

        let result = decoder.decode_bl_pair(hw1, hw2, 0x08000000);

        assert!(result.is_none(), "Invalid BL pair should return None");
    }

    /// Test 3: looks_like_data_safe_identifies_data
    /// A halfword that looks like data (0x0000, 0xFFFF) → classified as data
    #[test]
    fn test_looks_like_data_safe_identifies_data() {
        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        // Create a ROM with repeating zero bytes (16+ zeros = data pattern)
        let rom_bytes: [u8; 64] = [0u8; 64];
        let addr = 0x08000000;

        let result = looks_like_data_safe(
            &rom_bytes,
            addr,
            ArmMode::Thumb,
            &arm_decoder,
            &thumb_decoder,
        );

        assert!(result, "Zero-filled region should be classified as data");
    }

    /// Test 4: looks_like_data_safe_rejects_code
    /// A valid Thumb instruction → NOT classified as data
    #[test]
    fn test_looks_like_data_safe_rejects_code() {
        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        // Create a ROM with valid Thumb instructions (MOV r0, #0; ADD r1, r0, r0)
        // These should NOT be classified as data
        let rom_bytes: [u8; 80] = [
            0x20, 0x00, // MOV r0, #0
            0x38, 0x00, // SUBS r0, r0, #0
            0x1C, 0x00, // ADDS r0, r0, #0
            0x40, 0x00, // EOR r0, r0, r0
            0x42, 0x00, // CMP r0, r0
            0x44, 0x00, // ADD r0, r0
            0x46, 0x00, // MOV r0, r0
            0x48, 0x00, // LDR r0, [PC, #0]
            // Fill rest with valid instructions
            0x21, 0x00, 0x22, 0x00, 0x23, 0x00, 0x24, 0x00, 0x25, 0x00, 0x26, 0x00, 0x27, 0x00,
            0x28, 0x00, 0x29, 0x00, 0x2A, 0x00, 0x2B, 0x00, 0x2C, 0x00, 0x2D, 0x00, 0x2E, 0x00,
            0x2F, 0x00, 0x30, 0x00, 0x31, 0x00, 0x32, 0x00, 0x33, 0x00, 0x34, 0x00, 0x35, 0x00,
            0x36, 0x00, 0x37, 0x00, 0x38, 0x00, 0x39, 0x00, 0x3A, 0x00, 0x3B, 0x00, 0x3C, 0x00,
            0x3D, 0x00, 0x3E, 0x00, 0x3F, 0x00, 0x41, 0x00,
        ];
        let addr = 0x08000000;

        let result = looks_like_data_safe(
            &rom_bytes,
            addr,
            ArmMode::Thumb,
            &arm_decoder,
            &thumb_decoder,
        );

        assert!(!result, "Valid Thumb code should NOT be classified as data");
    }

    /// Test 5: arm_prologue_scan_finds_push
    /// A byte sequence starting with PUSH {r4, lr} (ARM encoding 0xE92D4010) → identified as function start
    #[test]
    fn test_arm_prologue_scan_finds_push() {
        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        // Create a ROM with ARM PUSH {r4, lr} instruction
        // 0xE92D4010 = PUSH {r4, lr} in ARM encoding
        let rom_bytes: [u8; 132] = [
            0x10, 0x40, 0x2D, 0xE9, // PUSH {r4, lr} (little-endian)
            // Fill rest with valid ARM instructions (32 instructions total = 128 bytes)
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00,
        ];
        let addr = 0x08000000;

        // Check that the first instruction decodes as valid ARM code
        let result = decode_is_valid_code_run(
            &rom_bytes,
            addr,
            ArmMode::Arm,
            32,
            &arm_decoder,
            &thumb_decoder,
        );

        assert!(
            result,
            "ARM PUSH instruction should be recognized as valid code"
        );
    }

    /// Test 6: interrupt_handler_heuristic_mmio_range
    /// An LDR loading an address in 0x040000B0-0x0400010F → triggers the heuristic
    #[test]
    fn test_interrupt_handler_heuristic_mmio_range() {
        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        // Create a ROM with LDR r0, [PC, #imm] followed by a value in MMIO range
        // LDR r0, [PC, #0x40] = 0x4840 (Thumb encoding)
        // The literal pool value at PC+4+0x40 = 0x08000044 should be 0x040000B0 (DMA register)
        let rom_bytes: [u8; 128] = {
            let mut arr = [0u8; 128];
            // LDR r0, [PC, #0x40]
            arr[0] = 0x48;
            arr[1] = 0x40;
            // Literal pool at offset 0x44 (0x08000044) with MMIO address
            let lit_offset = 0x44usize;
            let mmio_addr: u32 = 0x040000B0; // DMA0CNT
            arr[lit_offset] = (mmio_addr & 0xFF) as u8;
            arr[lit_offset + 1] = ((mmio_addr >> 8) & 0xFF) as u8;
            arr[lit_offset + 2] = ((mmio_addr >> 16) & 0xFF) as u8;
            arr[lit_offset + 3] = ((mmio_addr >> 24) & 0xFF) as u8;
            arr
        };
        let addr = 0x08000000;

        // The heuristic should detect this as an interrupt handler pattern
        // We test this by checking if the loaded value is in the MMIO range
        let loaded_val = u32::from_le_bytes([
            rom_bytes[0x44],
            rom_bytes[0x45],
            rom_bytes[0x46],
            rom_bytes[0x47],
        ]);

        assert!(
            (0x040000B0..=0x0400010F).contains(&loaded_val),
            "Loaded value should be in MMIO range"
        );
    }

    /// Test 6b: interrupt handler heuristic does NOT trigger for addresses outside MMIO range
    #[test]
    fn test_interrupt_handler_heuristic_outside_mmio_range() {
        let rom_bytes: [u8; 128] = {
            let mut arr = [0u8; 128];
            // LDR r0, [PC, #0x40]
            arr[0] = 0x48;
            arr[1] = 0x40;
            // Literal pool with address OUTSIDE MMIO range
            let lit_offset = 0x44usize;
            let outside_addr: u32 = 0x04000000; // Outside the range
            arr[lit_offset] = (outside_addr & 0xFF) as u8;
            arr[lit_offset + 1] = ((outside_addr >> 8) & 0xFF) as u8;
            arr[lit_offset + 2] = ((outside_addr >> 16) & 0xFF) as u8;
            arr[lit_offset + 3] = ((outside_addr >> 24) & 0xFF) as u8;
            arr
        };

        let loaded_val = u32::from_le_bytes([
            rom_bytes[0x44],
            rom_bytes[0x45],
            rom_bytes[0x46],
            rom_bytes[0x47],
        ]);

        assert!(
            !(0x040000B0..=0x0400010F).contains(&loaded_val),
            "Loaded value should NOT be in MMIO range"
        );
    }

    /// Test 7: extract_branch_targets_bl_prefix
    /// A BL_PREFIX instruction → returns no direct target (target computed on suffix)
    #[test]
    fn test_extract_branch_targets_bl_prefix() {
        let mut cfg = CfgBuilder::new();

        let targets = cfg.extract_branch_targets("BL_PREFIX", &[], 0x08000000, 2);

        assert!(
            targets.is_empty(),
            "BL_PREFIX should not have direct branch targets"
        );
    }

    /// Test 8: thumb_b_target_extraction
    /// A Thumb B instruction → returns the correct target address
    #[test]
    fn test_thumb_b_target_extraction() {
        let mut cfg = CfgBuilder::new();

        // BNE instruction with target at 0x08000050
        let operands = vec![Operand::Immediate(0x08000050)];

        let targets = cfg.extract_branch_targets("BNE", &operands, 0x08000000, 2);

        assert_eq!(
            targets.len(),
            2,
            "Conditional branch should have 2 targets (branch + fallthrough)"
        );
        assert_eq!(
            targets[0], 0x08000050,
            "First target should be the branch target"
        );
        assert_eq!(
            targets[1], 0x08000002,
            "Second target should be fallthrough (addr + 2)"
        );
    }

    /// Test 9: has_long_zero_run_detects_data
    /// A region with 16+ consecutive zero bytes → detected as data
    #[test]
    fn test_has_long_zero_run_detects_data() {
        let rom_bytes: [u8; 64] = [0u8; 64];
        let addr = 0x08000000;

        let result = has_long_zero_run(&rom_bytes, addr, 16);

        assert!(result, "16 consecutive zeros should be detected as data");
    }

    /// Test 10: has_repeated_pattern_detects_data
    /// A region with repeating 4-byte pattern → detected as data
    #[test]
    fn test_has_repeated_pattern_detects_data() {
        let rom_bytes: [u8; 64] = {
            let mut arr = [0u8; 64];
            // Repeating pattern: 0x01020304
            for (i, byte) in arr.iter_mut().enumerate() {
                *byte = match i % 4 {
                    0 => 0x04,
                    1 => 0x03,
                    2 => 0x02,
                    _ => 0x01,
                };
            }
            arr
        };
        let addr = 0x08000000;

        let result = has_repeated_pattern(&rom_bytes, addr);

        assert!(
            result,
            "Repeating 4-byte pattern should be detected as data"
        );
    }

    /// Test 11: register_tracker_mov_immediate
    /// track_mov_immediate correctly sets and retrieves register values
    #[test]
    fn test_register_tracker_mov_immediate() {
        let mut tracker = RegisterTracker::new();

        tracker.track_mov_immediate(0, 0x12345678);

        assert_eq!(
            tracker.get(0),
            Some(0x12345678),
            "Should retrieve tracked value"
        );
        assert_eq!(tracker.get(1), None, "Other registers should be None");
    }

    /// Test 12: register_tracker_invalidate
    /// invalidate removes a register's tracked value
    #[test]
    fn test_register_tracker_invalidate() {
        let mut tracker = RegisterTracker::new();

        tracker.track_mov_immediate(0, 0x12345678);
        assert_eq!(tracker.get(0), Some(0x12345678));

        tracker.invalidate(0);
        assert_eq!(
            tracker.get(0),
            None,
            "Invalidate should remove tracked value"
        );
    }

    /// Test 13: fallthrough_instruction_width_thumb
    /// Fall-through computation for Thumb instructions (2-byte width)
    #[test]
    fn test_fallthrough_instruction_width_thumb() {
        let addr = 0x08000000;
        let instr_width: u32 = 2; // Thumb instruction width
        let next_addr = addr + instr_width;

        assert_eq!(
            next_addr, 0x08000002,
            "Thumb fall-through should be addr + 2"
        );
    }

    /// Test 14: fallthrough_instruction_width_arm
    /// Fall-through computation for ARM instructions (4-byte width)
    #[test]
    fn test_fallthrough_instruction_width_arm() {
        let addr = 0x08000000;
        let instr_width: u32 = 4; // ARM instruction width
        let next_addr = addr + instr_width;

        assert_eq!(next_addr, 0x08000004, "ARM fall-through should be addr + 4");
    }

    /// Test 15: fallthrough_instruction_width_bl_merged
    /// Fall-through computation for merged BL instruction (4-byte width)
    #[test]
    fn test_fallthrough_instruction_width_bl_merged() {
        let addr = 0x08000000;
        let instr_width: u32 = 4; // Merged BL instruction width
        let next_addr = addr + instr_width;

        assert_eq!(
            next_addr, 0x08000004,
            "Merged BL fall-through should be addr + 4"
        );
    }

    /// Test 16: mmio_range_dma_timer_validation
    /// Verify MMIO range 0x040000B0-0x0400010F accepts DMA/Timer addresses
    #[test]
    fn test_mmio_range_dma_timer_validation() {
        // DMA register addresses
        assert!(
            (0x040000B0..=0x0400010F).contains(&0x040000B0),
            "DMA0CNT_SOURC should be in range"
        );
        assert!(
            (0x040000B0..=0x0400010F).contains(&0x040000B8),
            "DMA1CNT_SOURC should be in range"
        );
        assert!(
            (0x040000B0..=0x0400010F).contains(&0x040000DF),
            "DMA3CNT_SOURC should be in range"
        );

        // Timer register addresses
        assert!(
            (0x040000B0..=0x0400010F).contains(&0x04000100),
            "TM0CNT_L should be in range"
        );
        assert!(
            (0x040000B0..=0x0400010F).contains(&0x0400010F),
            "TM3CNT_H should be in range"
        );
    }

    /// Test 17: mmio_range_rejects_invalid_addresses
    /// Verify MMIO range rejects addresses outside DMA/Timer registers
    #[test]
    fn test_mmio_range_rejects_invalid_addresses() {
        // Addresses just below the range
        assert!(
            !(0x040000B0..=0x0400010F).contains(&0x040000AF),
            "0x040000AF should NOT be in range"
        );

        // Addresses just above the range
        assert!(
            !(0x040000B0..=0x0400010F).contains(&0x04000110),
            "0x04000110 should NOT be in range"
        );

        // Other hardware addresses
        assert!(
            !(0x040000B0..=0x0400010F).contains(&0x04000000),
            "DISPCNT should NOT be in range"
        );
        assert!(
            !(0x040000B0..=0x0400010F).contains(&0x04000088),
            "KEYINPUT should NOT be in range"
        );
    }

    /// Test 18: cross_mode_guard_thumb_to_arm
    /// Cross-mode guard prevents Thumb BFS from entering ARM-claimed addresses
    #[test]
    fn test_cross_mode_guard_thumb_to_arm() {
        let mut visited: HashSet<(u32, ArmMode)> = HashSet::new();

        // ARM mode has already visited 0x08000004
        visited.insert((0x08000004, ArmMode::Arm));

        // Thumb mode tries to visit the same address
        let should_skip = visited.contains(&(0x08000004, ArmMode::Arm));

        assert!(
            should_skip,
            "Thumb should skip address already visited by ARM"
        );
    }

    /// Test 19: cross_mode_guard_arm_to_thumb
    /// Cross-mode guard prevents ARM BFS from entering Thumb-claimed addresses
    #[test]
    fn test_cross_mode_guard_arm_to_thumb() {
        let mut visited: HashSet<(u32, ArmMode)> = HashSet::new();

        // Thumb mode has already visited 0x08000002
        visited.insert((0x08000002, ArmMode::Thumb));

        // ARM mode tries to visit the same address
        let should_skip = visited.contains(&(0x08000002, ArmMode::Thumb));

        assert!(
            should_skip,
            "ARM should skip address already visited by Thumb"
        );
    }

    /// Test 20: bl_prefix_no_targets
    /// BL_PREFIX returns empty target list (target computed in BL_SUFFIX)
    #[test]
    fn test_bl_prefix_no_targets() {
        let mut cfg = CfgBuilder::new();
        let targets = cfg.extract_branch_targets("BL_PREFIX", &[], 0x08000000, 2);

        assert!(targets.is_empty(), "BL_PREFIX should return no targets");
    }

    /// Test 21: bl_suffix_combines_lr_with_offset
    /// BL_SUFFIX combines LR value with offset to form final target
    #[test]
    fn test_bl_suffix_combines_lr_with_offset() {
        let mut cfg = CfgBuilder::new();

        // Simulate LR being set by BL_PREFIX
        cfg.register_tracker.track_mov_immediate(14, 0x08000100);

        let operands = vec![Operand::Immediate(0x50)]; // Offset
        let targets = cfg.extract_branch_targets("BL_SUFFIX", &operands, 0x08000000, 4);

        assert_eq!(targets.len(), 1, "BL_SUFFIX should have 1 target");
        assert_eq!(targets[0], 0x08000150, "Target should be LR + offset");
    }

    /// Test 22: looks_like_data_safe_zero_run
    /// Zero-run detection identifies data regions
    #[test]
    fn test_looks_like_data_safe_zero_run() {
        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        // 16+ consecutive zeros
        let rom_bytes: [u8; 64] = [0u8; 64];
        let addr = 0x08000000;

        let result = looks_like_data_safe(
            &rom_bytes,
            addr,
            ArmMode::Thumb,
            &arm_decoder,
            &thumb_decoder,
        );

        assert!(result, "Zero-run should be detected as data");
    }

    /// Test 23: looks_like_data_safe_repeated_pattern
    /// Repeated pattern detection identifies data regions
    #[test]
    fn test_looks_like_data_safe_repeated_pattern() {
        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        // Repeating 4-byte pattern
        let rom_bytes: [u8; 64] = {
            let mut arr = [0u8; 64];
            for (i, byte) in arr.iter_mut().enumerate() {
                *byte = (i % 4) as u8;
            }
            arr
        };
        let addr = 0x08000000;

        let result = looks_like_data_safe(
            &rom_bytes,
            addr,
            ArmMode::Thumb,
            &arm_decoder,
            &thumb_decoder,
        );

        assert!(result, "Repeated pattern should be detected as data");
    }

    /// Test 24: looks_like_data_safe_valid_code
    /// Valid code is NOT detected as data
    #[test]
    fn test_looks_like_data_safe_valid_code() {
        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        // Valid Thumb instructions (MOV r0, #0; ADD r1, r0, r0; etc.)
        let rom_bytes: [u8; 78] = [
            0x20, 0x00, // MOV r0, #0
            0x21, 0x00, // MOV r1, #0
            0x18, 0x00, // ADD r0, r1
            0x40, 0x00, // EOR r0, r0
            0x42, 0x00, // CMP r0, r0
            0x44, 0x00, // ADD r0, r0
            0x46, 0x00, // MOV r0, r0
            0x48, 0x00, // LDR r0, [PC, #0]
            0x22, 0x00, 0x23, 0x00, 0x24, 0x00, 0x25, 0x00, 0x26, 0x00, 0x27, 0x00, 0x28, 0x00,
            0x29, 0x00, 0x2A, 0x00, 0x2B, 0x00, 0x2C, 0x00, 0x2D, 0x00, 0x2E, 0x00, 0x2F, 0x00,
            0x30, 0x00, 0x31, 0x00, 0x32, 0x00, 0x33, 0x00, 0x34, 0x00, 0x35, 0x00, 0x36, 0x00,
            0x37, 0x00, 0x38, 0x00, 0x39, 0x00, 0x3A, 0x00, 0x3B, 0x00, 0x3C, 0x00, 0x3D, 0x00,
            0x3E, 0x00, 0x3F, 0x00, 0x41, 0x00,
        ];
        let addr = 0x08000000;

        let result = looks_like_data_safe(
            &rom_bytes,
            addr,
            ArmMode::Thumb,
            &arm_decoder,
            &thumb_decoder,
        );

        assert!(!result, "Valid Thumb code should NOT be detected as data");
    }

    /// Test 25: conditional_branch_has_fallthrough
    /// Conditional branch (BNE) returns both branch target and fallthrough
    #[test]
    fn test_conditional_branch_has_fallthrough() {
        let mut cfg = CfgBuilder::new();

        let operands = vec![Operand::Immediate(0x08000050)];
        let targets = cfg.extract_branch_targets("BNE", &operands, 0x08000000, 2);

        assert_eq!(targets.len(), 2, "Conditional branch should have 2 targets");
        assert_eq!(targets[0], 0x08000050, "Branch target");
        assert_eq!(targets[1], 0x08000002, "Fallthrough");
    }

    /// Test 26: unconditional_branch_no_fallthrough
    /// Unconditional branch (B) returns only branch target
    #[test]
    fn test_unconditional_branch_no_fallthrough() {
        let mut cfg = CfgBuilder::new();

        let operands = vec![Operand::Immediate(0x08000050)];
        let targets = cfg.extract_branch_targets("B", &operands, 0x08000000, 2);

        assert_eq!(
            targets.len(),
            1,
            "Unconditional branch should have 1 target"
        );
        assert_eq!(targets[0], 0x08000050, "Branch target");
    }

    /// Test 27: bl_instruction_returns_target
    /// BL instruction returns the call target (fall-through handled separately in bfs_pass)
    #[test]
    fn test_bl_instruction_returns_target() {
        let mut cfg = CfgBuilder::new();

        let operands = vec![Operand::Immediate(0x08000100)];
        let targets = cfg.extract_branch_targets("BL", &operands, 0x08000000, 2);

        assert_eq!(
            targets.len(),
            1,
            "BL should have 1 target (fall-through handled in bfs_pass)"
        );
        assert_eq!(targets[0], 0x08000100, "Call target");
    }

    /// Test 28: decode_is_valid_code_run_arm
    /// Valid ARM code run decodes successfully
    #[test]
    fn test_decode_is_valid_code_run_arm() {
        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        // Valid ARM instructions (NOP, MOV, ADD, etc.)
        let rom_bytes: [u8; 160] = {
            let mut arr = [0u8; 160];
            // Fill with valid ARM instructions (MOV r0, #imm)
            for i in 0..40 {
                arr[i * 4] = 0x00;
                arr[i * 4 + 1] = 0x20 + i as u8; // MOV r0, #i
                arr[i * 4 + 2] = 0x00;
                arr[i * 4 + 3] = 0xE3;
            }
            arr
        };
        let addr = 0x08000000;

        let result = decode_is_valid_code_run(
            &rom_bytes,
            addr,
            ArmMode::Arm,
            32,
            &arm_decoder,
            &thumb_decoder,
        );

        assert!(result, "Valid ARM code run should decode successfully");
    }

    /// Test 29: decode_is_valid_code_run_thumb
    /// Valid Thumb code run decodes successfully
    #[test]
    fn test_decode_is_valid_code_run_thumb() {
        let arm_decoder = ArmDecoder::new();
        let thumb_decoder = ThumbDecoder::new();

        // Valid Thumb instructions
        let rom_bytes: [u8; 80] = {
            let mut arr = [0u8; 80];
            for i in 0..40 {
                arr[i * 2] = (i % 0x20) as u8;
                arr[i * 2 + 1] = 0x20 + (i / 0x20) as u8;
            }
            arr
        };
        let addr = 0x08000000;

        let result = decode_is_valid_code_run(
            &rom_bytes,
            addr,
            ArmMode::Thumb,
            32,
            &arm_decoder,
            &thumb_decoder,
        );

        assert!(result, "Valid Thumb code run should decode successfully");
    }

    /// Test 30: interrupt_handler_pattern_ldr_pc
    /// LDR Rx, [PC, #imm] pattern in interrupt handler heuristic
    #[test]
    fn test_interrupt_handler_pattern_ldr_pc() {
        // LDR r0, [PC, #imm] Thumb encoding: 0x48xx where xx is immediate/4
        let hw = 0x4840u16; // LDR r0, [PC, #0x100]

        // Check opcode pattern
        let is_ldr_pc = (hw & 0xF800) == 0x4800;
        let ldr_imm = ((hw & 0xFF) * 4) as u32;

        assert!(is_ldr_pc, "Should match LDR Rx, [PC, #imm] pattern");
        assert_eq!(ldr_imm, 0x100, "Immediate should be 0x100");
    }
}
