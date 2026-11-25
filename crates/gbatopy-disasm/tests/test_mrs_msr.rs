use gbatopy_disasm::arm::ArmDecoder;
use gbatopy_disasm::Operand;

#[test]
fn test_mrs_r0_cpsr() {
    let decoder = ArmDecoder::new();
    // MRS r0, cpsr: cond=1110, bits27-23=00010, bit22=0 (cpsr), bits21-20=00,
    // bits19-16=1111, bits15-12=0000 (Rd), bits11-0=0000
    let word = 0xE10F0000;
    let (opcode, operands, sets_flags) = decoder.decode(word, 0);

    assert_eq!(opcode, "MRS");
    assert!(!sets_flags);
    assert_eq!(operands.len(), 2);
}

#[test]
fn test_mrs_r8_cpsr_irq_delay_rom() {
    let decoder = ArmDecoder::new();
    // MRS r8, cpsr at ROM 0x08000624 in irq_delay.gba: word 0xE10F8000, Rd=8.
    // Regression: the old guard required Rd == 0 and decoded this word as
    // `TST pc, r0`, leaving R8 = 0 where hardware loads it with the CPSR.
    let word = 0xE10F8000;
    let (opcode, operands, sets_flags) = decoder.decode(word, 0x08000624);

    assert_eq!(opcode, "MRS");
    assert!(!sets_flags);
    assert_eq!(operands.len(), 2);
    assert!(matches!(operands[0], Operand::Register(8)));
}

#[test]
fn test_mrs_r12_spsr() {
    let decoder = ArmDecoder::new();
    // MRS r12, spsr: bit22=1 (spsr), Rd=12
    let word = 0xE14FC000;
    let (opcode, operands, _) = decoder.decode(word, 0);

    assert_eq!(opcode, "MRS");
    assert_eq!(operands.len(), 2);
    assert!(matches!(operands[0], Operand::Register(12)));
}
