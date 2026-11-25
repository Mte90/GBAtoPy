//! ARM/Thumb disassembler smoke test fuzz target
//!
//! This fuzz target generates random 4-byte sequences and attempts to decode
//! them as ARM instructions. The goal is to verify the disassembler doesn't
//! panic or crash on arbitrary input.
//!
//! Usage:
//!   cargo fuzz run smoke_test -- -runs=1000
//!
//! To run indefinitely (until Ctrl+C):
//!   cargo fuzz run smoke_test

#![no_main]

use gbatopy_disasm::Disassembler;
use libfuzzer_sys::fuzz_target;

// Fuzz target: decode random 4-byte sequences as ARM instructions
//
// This exercises the ARM decoder with arbitrary bit patterns to ensure
// it handles invalid/unexpected input gracefully without panicking.
fuzz_target!(|data: &[u8]| {
    // Need at least 4 bytes for an ARM instruction
    if data.len() < 4 {
        return;
    }
    
    // Take first 4 bytes as the instruction
    let rom_data = &data[..4];
    let base_address = 0x08000000;
    
    // Create a new disassembler for each fuzz iteration
    let mut disasm = Disassembler::new();
    
    // Attempt to disassemble - this should never panic
    let instructions = disasm.disassemble(rom_data, base_address);
    
    // Verify we got at least one instruction (even if it's UNKNOWN)
    // The important thing is that we didn't crash
    assert!(!instructions.is_empty() || rom_data.len() < 4);
    
    // Additional check: verify the instruction has valid fields
    for inst in &instructions {
        // Opcode should be a valid string (not empty or malformed)
        assert!(!inst.opcode.is_empty());
        
        // Address should be within expected range
        assert!(inst.address >= base_address);
        
        // Operands should be parseable (no assertion needed, just existence)
        let _operand_count = inst.operands.len();
    }
});
