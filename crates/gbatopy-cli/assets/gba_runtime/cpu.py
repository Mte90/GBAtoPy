"""GBA CPU (ARM7TDMI) implementation"""

from typing import Any, Literal
from bios import BIOS

_CONDITION = (
    # Each entry: (flag_key_bitmask, invert) for simple flags, or a 16-entry tuple for compound
    # Index 0-14: condition code, 15: flag key (z<<3|c<<2|n<<1|v)
    #  0:EQ  (=Z)
    tuple(1 if bool(k >> 3 & 1) else 0 for k in range(16)),
    #  1:NE (!Z)
    tuple(1 if not bool(k >> 3 & 1) else 0 for k in range(16)),
    #  2:CS  (=C)
    tuple(1 if bool(k >> 2 & 1) else 0 for k in range(16)),
    #  3:CC (!C)
    tuple(1 if not bool(k >> 2 & 1) else 0 for k in range(16)),
    #  4:MI  (=N)
    tuple(1 if bool(k >> 1 & 1) else 0 for k in range(16)),
    #  5:PL (!N)
    tuple(1 if not bool(k >> 1 & 1) else 0 for k in range(16)),
    #  6:VS  (=V)
    tuple(1 if bool(k & 1) else 0 for k in range(16)),
    #  7:VC (!V)
    tuple(1 if not bool(k & 1) else 0 for k in range(16)),
    #  8:HI (C & !Z)
    tuple(1 if bool(k >> 2 & 1) and not bool(k >> 3 & 1) else 0 for k in range(16)),
    #  9:LS (!C | Z)
    tuple(1 if (not bool(k >> 2 & 1)) or bool(k >> 3 & 1) else 0 for k in range(16)),
    # 10:GE (N == V)
    tuple(1 if bool(k >> 1 & 1) == bool(k & 1) else 0 for k in range(16)),
    # 11:LT (N != V)
    tuple(1 if bool(k >> 1 & 1) != bool(k & 1) else 0 for k in range(16)),
    # 12:GT (!Z & N==V)
    tuple(1 if (not bool(k >> 3 & 1)) and (bool(k >> 1 & 1) == bool(k & 1)) else 0 for k in range(16)),
    # 13:LE (Z | N!=V)
    tuple(1 if bool(k >> 3 & 1) or (bool(k >> 1 & 1) != bool(k & 1)) else 0 for k in range(16)),
    # 14:AL (always true)
    tuple(1 for _ in range(16)),
    # 15:NV (never true)
    tuple(0 for _ in range(16)),
)
class CPU:
    """ARM7TDMI CPU emulator state"""

    # Register names
    SP = 13  # Stack Pointer
    LR = 14  # Link Register
    PC = 15  # Program Counter

    # CPSR flag positions
    FLAG_N = 31  # Negative/Less than
    FLAG_Z = 30  # Zero
    FLAG_C = 29  # Carry/Borrow
    FLAG_V = 28  # Overflow
    FLAG_T = 5  # Thumb mode

    def __init__(self, memory=None):
        """Initialize CPU state"""
        self.registers: list[int] = [0] * 16
        self.memory = memory

        # CPSR flags as individual booleans
        self.flag_n: bool = False  # Negative
        self.flag_z: bool = False  # Zero
        self.flag_c: bool = False  # Carry
        self.flag_v: bool = False  # Overflow
        self.thumb_mode: bool = False  # T bit - Thumb mode
        self.mode: int = 0x1F  # Current mode (default: System mode)

        # Banked SP/LR for each mode
        # User (0x10) and System (0x1F) share the same register bank
        _user_sys_bank = {'sp': 0, 'lr': 0}
        self.banked_sp_lr = {
            0x10: _user_sys_bank,  # User
            0x1F: _user_sys_bank,  # System
            0x11: {'sp': 0, 'lr': 0, 'r8': 0, 'r9': 0, 'r10': 0, 'r11': 0, 'r12': 0},  # FIQ
            0x12: {'sp': 0, 'lr': 0},  # IRQ
            0x13: {'sp': 0, 'lr': 0},  # SVC
            0x17: {'sp': 0, 'lr': 0},  # ABT
            0x1B: {'sp': 0, 'lr': 0},  # UND
        }

        # Cycle counter for interrupt-driven execution
        self.cycle_count: int = 0
        self.instruction_cycles: int = 1  # Default: 1 cycle per instruction (simplified)

        # Halt state for SWI-based interrupt waiting
        self._halted: bool = False
        self._halt_reason: str | None = None
        
        # BIOS for SWI handlers
        self.bios = BIOS(memory) if memory else None

    def reset(self, entry_point: int) -> None:
        """
        Reset CPU to initial state

        Args:
            entry_point: Initial PC value (typically 0x08000000 for GBA)
        """
        # Clear all registers
        for i in range(16):
            self.registers[i] = 0

        # Set stack pointer to IWRAM top (GBA convention)
        self.registers[self.SP] = 0x03007F00

        # Set PC to entry point
        self.registers[self.PC] = entry_point & 0xFFFFFFFF

        # Clear all CPSR flags
        self.flag_n = False
        self.flag_z = False
        self.flag_c = False
        self.flag_v = False
        self.thumb_mode = False
        self.mode = 0x1F  # System mode
        # Reset banked registers
        for bank in self.banked_sp_lr.values():
            bank['sp'] = 0
            bank['lr'] = 0
            if 'r8' in bank:
                bank['r8'] = 0
                bank['r9'] = 0
                bank['r10'] = 0
                bank['r11'] = 0
                bank['r12'] = 0

    def _switch_mode(self, new_mode: int):
        """Swap banked SP/LR (and r8-r12 for FIQ) on mode change."""
        old_mode = self.mode
        if new_mode == old_mode:
            return

        # Save outgoing mode's banked registers
        if old_mode in self.banked_sp_lr:
            bank = self.banked_sp_lr[old_mode]
            bank['sp'] = self.registers[13]
            bank['lr'] = self.registers[14]
            if old_mode == 0x11:  # FIQ banks r8-r12
                bank['r8'] = self.registers[8]
                bank['r9'] = self.registers[9]
                bank['r10'] = self.registers[10]
                bank['r11'] = self.registers[11]
                bank['r12'] = self.registers[12]

        # Load incoming mode's banked registers
        if new_mode in self.banked_sp_lr:
            bank = self.banked_sp_lr[new_mode]
            self.registers[13] = bank['sp']
            self.registers[14] = bank['lr']
            if new_mode == 0x11:  # FIQ banks r8-r12
                self.registers[8] = bank['r8']
                self.registers[9] = bank['r9']
                self.registers[10] = bank['r10']
                self.registers[11] = bank['r11']
                self.registers[12] = bank['r12']

        self.mode = new_mode

    def get_register(self, index: int) -> int:
        """
        Get value of register

        Args:
            index: Register index (0-15)

        Returns:
            32-bit register value
        """
        if 0 <= index <= 15:
            return self.registers[index]
        raise ValueError(f"Invalid register index: {index}")

    def set_register(self, index: int, value: int) -> None:
        """
        Set value of register

        Args:
            index: Register index (0-15)
            value: Value to set (will be masked to 32 bits)
        """
        if 0 <= index <= 15:
            self.registers[index] = value & 0xFFFFFFFF
        else:
            raise ValueError(f"Invalid register index: {index}")

    def get_cpsr_flag(self, flag: Literal["N", "Z", "C", "V"]) -> bool:
        """
        Get CPSR flag value

        Args:
            flag: Flag name (N, Z, C, or V)

        Returns:
            Flag boolean value
        """
        flag = flag.upper()
        if flag == "N":
            return self.flag_n
        elif flag == "Z":
            return self.flag_z
        elif flag == "C":
            return self.flag_c
        elif flag == "V":
            return self.flag_v
        else:
            raise ValueError(f"Invalid CPSR flag: {flag}. Must be N, Z, C, or V")

    def set_cpsr_flag(self, flag: Literal["N", "Z", "C", "V"], value: bool) -> None:
        """
        Set CPSR flag value

        Args:
            flag: Flag name (N, Z, C, or V)
            value: Boolean value to set
        """
        flag = flag.upper()
        if flag == "N":
            self.flag_n = bool(value)
        elif flag == "Z":
            self.flag_z = bool(value)
        elif flag == "C":
            self.flag_c = bool(value)
        elif flag == "V":
            self.flag_v = bool(value)
        else:
            raise ValueError(f"Invalid CPSR flag: {flag}. Must be N, Z, C, or V")

    # (flag, op): flag="z"|"c"|"n"|"v"|True|False, op=None|"not"|"&"|"|"
    CONDITIONS = [
        ("z", None), ("z", "not"), ("c", None), ("c", "not"),
        ("n", None), ("n", "not"), ("v", None), ("v", "not"),
        ("c", "&"), ("c", "|"), ("n", None), ("n", "not"),
        ("z", "not"), ("z", None), (True, None), (False, None),
    ]

    def check_condition(self, cond: int) -> bool:
        """Check if ARM condition is satisfied (cond: 0-15) — O(1) lookup"""
        if cond < 0 or cond > 15:
            raise ValueError(f"Invalid condition code: {cond}. Must be 0-15")
        entry = self.CONDITIONS[cond]
        src, op = entry
        if src is True or src is False:
            return src
        flag = getattr(self, f"flag_{src}")
        if op is None:
            return flag
        if op == "not":
            return not flag
        if op == "&":
            return flag and not self.flag_z
        if op == "|":
            return not flag or self.flag_z
        if op == "eq":
            return self.flag_n == self.flag_v
        if op == "ne":
            return self.flag_n != self.flag_v
        if op == "gt":
            return not self.flag_z and self.flag_n == self.flag_v
        if op == "le":
            return self.flag_z or self.flag_n != self.flag_v
        return False

    def step(self) -> int:
        """Execute one ARM or Thumb instruction"""
        if not self.memory:
            return 1

        # Fetch instruction
        pc = self.registers[self.PC]
        if self.thumb_mode:
            # Thumb mode (16-bit)
            opcode = self.memory.read_u16(pc & 0xFFFFFFFE)
            self.registers[self.PC] = (pc + 2) & 0xFFFFFFFF
            self._execute_thumb(opcode)
            return 1
        else:
            # ARM mode (32-bit)
            opcode = self.memory.read_u32(pc & 0xFFFFFFFC)
            self.registers[self.PC] = (pc + 4) & 0xFFFFFFFF
            self._execute_arm(opcode)
            return 1

    def _execute_arm(self, opcode: int) -> bool:
        """Execute one ARM instruction. Returns False to halt."""
        if opcode == 0 or opcode == 0xE1200070:
            return True

        cond = (opcode >> 28) & 0xF
        if not self.check_condition(cond):
            return True

        # B/BL (bits 27-25 = 101)
        if (opcode & 0x0E000000) == 0x0A000000:
            offset = opcode & 0xFFFFFF
            if offset & 0x800000:
                offset = -((~offset + 1) & 0xFFFFFF)
            target = self.registers[self.PC] + 4 + (offset << 2)
            if opcode & 0x01000000:
                self.registers[self.LR] = self.registers[self.PC]
            self.registers[self.PC] = target & 0xFFFFFFFF
            return True

        # BX (bits 27-4 = 0001 0010 1111 1111 1111 0001)
        if (opcode & 0x0FFFFFF0) == 0x012FFF10:
            target = self.registers[opcode & 0xF]
            self.thumb_mode = bool(target & 1)
            self.registers[self.PC] = target & 0xFFFFFFFE
            return True

        # SWI (bits 27-24 = 1111)
        if (opcode >> 24) & 0xF == 0xF:
            return self._arm_swi(opcode)

        # Block transfer LDM/STM (bits 27-25 = 100)
        if (opcode >> 25) & 0x7 == 4:
            return self._arm_block_transfer(opcode)

        # Multiply (bits 27-22 = 000000, bits 7-4 = 1001)
        if (opcode & 0x0FC000F0) == 0x00000090:
            return self._arm_multiply(opcode)

        # MRS Rd, CPSR
        if (opcode & 0x0FFF0FFF) == 0x010F0000:
            rd = (opcode >> 12) & 0xF
            cpsr_val = 0
            if self.flag_n:
                cpsr_val |= 0x80000000
            if self.flag_z:
                cpsr_val |= 0x40000000
            if self.flag_c:
                cpsr_val |= 0x20000000
            if self.flag_v:
                cpsr_val |= 0x10000000
            if self.thumb_mode:
                cpsr_val |= 0x20
            self.registers[rd] = cpsr_val
            return True

        # MRS Rd, SPSR
        if (opcode & 0x0FFF0FFF) == 0x014F0000:
            rd = (opcode >> 12) & 0xF
            self.registers[rd] = 0
            return True

        # MSR CPSR, Rm
        if (opcode & 0x0FB0FFF0) == 0x0120F000:
            rm = opcode & 0xF
            val = self.registers[rm]
            # Extract mode bits (4:0) and check if mode changed
            new_mode = val & 0x1F
            if new_mode != self.mode:
                self._switch_mode(new_mode)
            # Update T and I bits (fast-interrupt disable not tracked)
            self.thumb_mode = bool((val >> 5) & 1)
            # Update flag bits if S bit is set
            if opcode & 0x00080000:
                self.flag_n = bool(val & 0x80000000)
                self.flag_z = bool(val & 0x40000000)
                self.flag_c = bool(val & 0x20000000)
                self.flag_v = bool(val & 0x10000000)
            return True

        # MSR SPSR, Rm
        if (opcode & 0x0FB0FFF0) == 0x0160F000:
            return True

        # Half-word load/store (bits 27-25 = 000, bits 7-4 in {B,D,F})
        if (opcode >> 25) & 0x7 == 0 and (opcode >> 4) & 0xF in (0xB, 0xD, 0xF):
            return self._arm_halfword_transfer(opcode)

        # Data processing: bits 27-26 = 00
        if (opcode >> 26) & 3 == 0:
            return self._arm_data_processing(opcode)

        # Load/Store
        if (opcode >> 26) & 0x3 == 1:
            return self._arm_load_store(opcode)

        return True

    def _arm_data_processing(self, opcode: int) -> bool:
        """Execute ARM data processing instruction"""
        rn = (opcode >> 16) & 0xF
        rd = (opcode >> 12) & 0xF
        imm = (opcode >> 25) & 1

        # Get operands
        # Handle register shift (bit 4 = 1 means register shift)
        if imm:
            operand2 = opcode & 0xFF
            rotate = ((opcode >> 8) & 0xF) * 2
            operand2 = ((operand2 >> rotate) | (operand2 << (32 - rotate))) & 0xFFFFFFFF
        elif (opcode >> 4) & 1:  # Register shift
            rm = opcode & 0xF
            rs = (opcode >> 8) & 0xF  # Shift amount register
            shift_imm = self.registers[rs] & 0xFF
            operand2 = self.registers[rm]
            shift_type = (opcode >> 5) & 3
            if shift_imm:
                if shift_type == 0:  # LSL
                    operand2 = 0 if shift_imm >= 32 else (operand2 << shift_imm) & 0xFFFFFFFF
                elif shift_type == 1:  # LSR
                    operand2 = 0 if shift_imm >= 32 else operand2 >> shift_imm
                elif shift_type == 2:  # ASR
                    if shift_imm >= 32:
                        operand2 = 0xFFFFFFFF if (operand2 & 0x80000000) else 0
                    else:
                        operand2 = (operand2 >> shift_imm) | (
                            (operand2 & 0x80000000) * (0xFFFFFFFF >> (32 - shift_imm))
                        )
                elif shift_type == 3:  # ROR
                    effective = shift_imm & 0x1F
                    if effective:
                        operand2 = (
                            (operand2 >> effective) | (operand2 << (32 - effective))
                        ) & 0xFFFFFFFF
        else:
            rm = opcode & 0xF
            operand2 = self.registers[rm]
            shift_type = (opcode >> 5) & 3
            shift_imm = (opcode >> 7) & 0x1F
            if shift_imm:
                if shift_type == 0:  # LSL
                    operand2 = (operand2 << shift_imm) & 0xFFFFFFFF
                elif shift_type == 1:  # LSR
                    operand2 = operand2 >> shift_imm
                elif shift_type == 2:  # ASR
                    operand2 = (operand2 >> shift_imm) | (
                        (operand2 & 0x80000000) * (0xFFFFFFFF >> (32 - shift_imm))
                    )
                elif shift_type == 3:  # ROR
                    operand2 = (
                        (operand2 >> shift_imm) | (operand2 << (32 - shift_imm))
                    ) & 0xFFFFFFFF
            else:
                # shift_imm == 0 has special ARM semantics
                if shift_type == 1:  # LSR #0 means LSR #32
                    operand2 = 0
                elif shift_type == 2:  # ASR #0 means ASR #32
                    operand2 = 0xFFFFFFFF if (operand2 & 0x80000000) else 0
                elif shift_type == 3:  # ROR #0 means RRX (rotate through carry by 1)
                    carry = 1 if self.flag_c else 0
                    operand2 = ((carry << 31) | (operand2 >> 1)) & 0xFFFFFFFF

        op = (opcode >> 21) & 0xF
        s = (opcode >> 20) & 1

        if rn == 15:
            operand1 = self.registers[self.PC] + 4
        else:
            operand1 = self.registers[rn]

        result = 0
        update_flags = s == 1 and rd != 15

        # Opcode mapping
        if op == 0:  # AND
            result = operand1 & operand2
            self.registers[rd] = result
        elif op == 1:  # EOR
            result = operand1 ^ operand2
            self.registers[rd] = result
        elif op == 2:  # SUB
            result = (operand1 - operand2) & 0xFFFFFFFF
            self.registers[rd] = result
            if update_flags:
                self.flag_c = operand1 >= operand2
        elif op == 3:  # RSB
            result = (operand2 - operand1) & 0xFFFFFFFF
            self.registers[rd] = result
        elif op == 4:  # ADD
            result = (operand1 + operand2) & 0xFFFFFFFF
            self.registers[rd] = result
            if update_flags:
                self.flag_c = result < operand1
        elif op == 5:  # ADC
            c = 1 if self.flag_c else 0
            result = (operand1 + operand2 + c) & 0xFFFFFFFF
            self.registers[rd] = result
        elif op == 6:  # SBC
            c = 1 if self.flag_c else 0
            result = (operand1 - operand2 - (1 - c) + 0x100000000) & 0xFFFFFFFF
            self.registers[rd] = result
        elif op == 7:  # RSC
            c = 1 if self.flag_c else 0
            result = (operand2 - operand1 - (1 - c) + 0x100000000) & 0xFFFFFFFF
            self.registers[rd] = result
        elif op == 8:  # TST
            result = operand1 & operand2
            update_flags = True
        elif op == 9:  # TEQ
            result = operand1 ^ operand2
            update_flags = True
        elif op == 10:  # CMP
            result = (operand1 - operand2) & 0xFFFFFFFF
            update_flags = True
            if update_flags:
                self.flag_c = operand1 >= operand2
        elif op == 11:  # CMN
            result = (operand1 + operand2) & 0xFFFFFFFF
            update_flags = True
        elif op == 12:  # ORR
            result = operand1 | operand2
            self.registers[rd] = result
        elif op == 13:  # MOV
            result = operand2
            self.registers[rd] = result
        elif op == 14:  # BIC
            result = operand1 & ~operand2
            self.registers[rd] = result
        elif op == 15:  # MVN
            result = (~operand2) & 0xFFFFFFFF
            self.registers[rd] = result

        if update_flags:
            self.flag_n = bool(result & 0x80000000)
            self.flag_z = result == 0

        return True

    def _arm_load_store(self, opcode: int) -> bool:
        """Execute ARM load/store instruction"""
        rd = (opcode >> 12) & 0xF
        rn = (opcode >> 16) & 0xF
        imm = (opcode >> 25) & 1
        load = (opcode >> 20) & 1
        byte = (opcode >> 22) & 1

        # I-bit (bit 25): 0 = immediate offset, 1 = register offset
        if not imm:
            offset = opcode & 0xFFF
        elif (opcode >> 4) & 1:  # Register shift (bit 4 = 1)
            rm = opcode & 0xF
            offset = self.registers[rm]
        elif (opcode & 0xF) == 0:  # Rm = R0
            offset = self.registers[0]
        else:
            rm = opcode & 0xF
            offset = self.registers[rm]

        if rn == 15:
            addr = (self.registers[self.PC] + 4) & 0xFFFFFFFF
        else:
            addr = self.registers[rn]

        # Pre/post indexing
        add = (opcode >> 23) & 1
        write_back = (opcode >> 21) & 1

        if add:
            addr = (addr + offset) & 0xFFFFFFFF
        else:
            addr = (addr - offset) & 0xFFFFFFFF

        if load:
            if byte:
                val = self.memory.read_u8(addr)
            else:
                val = self.memory.read_u32(addr)
            if rd == self.PC:
                self.thumb_mode = bool(val & 1)
                self.registers[rd] = val & 0xFFFFFFFE
            else:
                self.registers[rd] = val
        else:
            val = self.registers[rd]
            if byte:
                self.memory.write_u8(addr, val & 0xFF)
            else:
                self.memory.write_u32(addr, val)

        if write_back:
            base = (self.registers[self.PC] + 4) if rn == 15 else self.registers[rn]
            if add:
                self.registers[rn] = (base + offset) & 0xFFFFFFFF
            else:
                self.registers[rn] = (base - offset) & 0xFFFFFFFF

        return True

    def _arm_multiply(self, opcode: int) -> bool:
        """Execute ARM multiply instruction"""
        rd = (opcode >> 16) & 0xF
        rn = (opcode >> 12) & 0xF
        rs = (opcode >> 8) & 0xF
        rm = opcode & 0xF
        s = (opcode >> 20) & 1

        result = (self.registers[rm] * self.registers[rs]) & 0xFFFFFFFF

        if rn != 0:
            result = (result + self.registers[rn]) & 0xFFFFFFFF
            self.registers[rn] = result

        self.registers[rd] = result

        if s:
            self.flag_n = bool(result & 0x80000000)
            self.flag_z = result == 0

        return True

    def _arm_block_transfer(self, opcode: int) -> bool:
        """Execute ARM block transfer (LDM/STM)"""
        rn = (opcode >> 16) & 0xF
        register_list = opcode & 0xFFFF
        load = (opcode >> 20) & 1
        write_back = (opcode >> 21) & 1
        pre = (opcode >> 24) & 1
        add = (opcode >> 23) & 1
        base = self.registers[rn]

        count = bin(register_list).count('1')

        if add:
            addr = base + (4 if pre else 0)
        else:
            addr = base - (count * 4) + (0 if pre else 4)

        if load:
            for i in range(16):
                if register_list & (1 << i):
                    val = self.memory.read_u32(addr & 0xFFFFFFFF)
                    if i == self.PC:
                        self.thumb_mode = bool(val & 1)
                        self.registers[i] = val & 0xFFFFFFFE
                    else:
                        self.registers[i] = val
                    addr += 4
            if write_back and not (register_list & (1 << rn)):
                if add:
                    self.registers[rn] = (base + count * 4) & 0xFFFFFFFF
                else:
                    self.registers[rn] = (base - count * 4) & 0xFFFFFFFF
        else:
            for i in range(16):
                if register_list & (1 << i):
                    val = self.registers[i] + (8 if i == 15 else 0)
                    self.memory.write_u32(addr & 0xFFFFFFFF, val & 0xFFFFFFFF)
                    addr += 4
            if write_back:
                if add:
                    self.registers[rn] = (base + count * 4) & 0xFFFFFFFF
                else:
                    self.registers[rn] = (base - count * 4) & 0xFFFFFFFF

        return True

    def _arm_swi(self, opcode: int) -> bool:
        """Execute ARM SWI instruction - delegates to full SWI handler"""
        self._swi_exception_entry()
        swi_num = (opcode >> 16) & 0xFF
        self._swi_handler(swi_num)
        return True

    def _swi_handler(self, num: int):
        """Handle BIOS SWI calls.
        
        GBA SWI numbers (from bios.h):
        0x00: SoftReset
        0x01: RegisterRamReset
        0x02: Halt
        0x03: Stop
        0x04: IntrWait
        0x05: VBlankIntrWait
        0x06: Div
        0x07: DivArm
        0x08: Sqrt
        0x09: ArcTan
        0x0A: ArcTan2
        0x0B: CpuSet
        0x0C: CpuFastSet
        0x0E: BgAffineSet
        0x0F: ObjAffineSet
        0x11: LZ77UnCompWram
        0x12: LZ77UnCompVram
        """
        if num == 0x00:  # SoftReset
            for i in range(13):
                self.registers[i] = 0
            self.registers[13] = 0x03007F00
            self.registers[15] = 0x08000000
        elif num == 0x01:  # RegisterRamReset
            flags = self.registers[0]
            # Per mGBA bios.c:38: DISPCNT = 0x0080 (forced blank) unconditionally
            self.memory.write_u16(0x04000000, 0x0080)
            if flags & 0x01:
                for addr in range(0x02000000, 0x02040000, 4):
                    self.memory.write_u32(addr, 0)
            if flags & 0x02:
                for addr in range(0x03000000, 0x03008000 - 0x200, 4):
                    self.memory.write_u32(addr, 0)
            if flags & 0x04:
                for addr in range(0x05000000, 0x05000400, 2):
                    self.memory.write_u16(addr, 0)
            if flags & 0x08:
                for addr in range(0x06000000, 0x06018000, 2):
                    self.memory.write_u16(addr, 0)
            if flags & 0x10:
                for addr in range(0x07000000, 0x07000400, 2):
                    self.memory.write_u16(addr, 0)
            if flags & 0x20:
                self.memory.write_u16(0x04000128, 0)
                self.memory.write_u16(0x04000134, 0x8000)
                self.memory.write_u16(0x0400012A, 0)
                self.memory.write_u16(0x04000140, 0)
                self.memory.write_u32(0x04000150, 0)
                self.memory.write_u32(0x04000154, 0)
            if flags & 0x40:
                self.memory.write_u16(0x04000060, 0)
                self.memory.write_u16(0x04000062, 0)
                self.memory.write_u16(0x04000064, 0)
                self.memory.write_u16(0x04000068, 0)
                self.memory.write_u16(0x0400006C, 0)
                self.memory.write_u16(0x04000070, 0)
                self.memory.write_u16(0x04000072, 0)
                self.memory.write_u16(0x04000074, 0)
                self.memory.write_u16(0x04000078, 0)
                self.memory.write_u16(0x0400007C, 0)
                self.memory.write_u16(0x04000080, 0)
                self.memory.write_u16(0x04000082, 0)
                self.memory.write_u16(0x04000084, 0)
                self.memory.write_u16(0x04000088, 0x0200)
            if flags & 0x80:
                self.memory.write_u16(0x04000004, 0)
                self.memory.write_u16(0x04000006, 0)
                self.memory.write_u16(0x04000008, 0)
                self.memory.write_u16(0x0400000A, 0)
                self.memory.write_u16(0x0400000C, 0)
                self.memory.write_u16(0x0400000E, 0)
                self.memory.write_u16(0x04000010, 0)
                self.memory.write_u16(0x04000012, 0)
                self.memory.write_u16(0x04000014, 0)
                self.memory.write_u16(0x04000016, 0)
                self.memory.write_u16(0x04000018, 0)
                self.memory.write_u16(0x0400001A, 0)
                self.memory.write_u16(0x0400001C, 0)
                self.memory.write_u16(0x0400001E, 0)
                self.memory.write_u16(0x04000020, 0x0100)
                self.memory.write_u16(0x04000022, 0)
                self.memory.write_u16(0x04000024, 0)
                self.memory.write_u16(0x04000026, 0x0100)
                self.memory.write_u32(0x04000028, 0)
                self.memory.write_u32(0x0400002C, 0)
                self.memory.write_u16(0x04000030, 0x0100)
                self.memory.write_u16(0x04000032, 0)
                self.memory.write_u16(0x04000034, 0)
                self.memory.write_u16(0x04000036, 0x0100)
                self.memory.write_u32(0x04000038, 0)
                self.memory.write_u32(0x0400003C, 0)
                self.memory.write_u16(0x04000040, 0)
                self.memory.write_u16(0x04000042, 0)
                self.memory.write_u16(0x04000044, 0)
                self.memory.write_u16(0x04000046, 0)
                self.memory.write_u16(0x04000048, 0)
                self.memory.write_u16(0x0400004A, 0)
                self.memory.write_u16(0x0400004C, 0)
                self.memory.write_u16(0x04000050, 0)
                self.memory.write_u16(0x04000052, 0)
                self.memory.write_u16(0x04000054, 0)
                for base in [0x040000B0, 0x040000BC, 0x040000C8, 0x040000D4]:
                    self.memory.write_u16(base + 0, 0)
                    self.memory.write_u16(base + 2, 0)
                    self.memory.write_u16(base + 4, 0)
                    self.memory.write_u16(base + 6, 0)
                    self.memory.write_u16(base + 8, 0)
                    self.memory.write_u16(base + 10, 0)
                for base in [0x04000100, 0x04000104, 0x04000108, 0x0400010C]:
                    self.memory.write_u16(base, 0)
                    self.memory.write_u16(base + 2, 0)
                self.memory.write_u16(0x04000208, 0)
                self.memory.write_u16(0x04000202, 0xFFFF)
                self.memory.write_u16(0x04000204, 0)
                self.memory.write_u16(0x04000200, 0)
        elif num == 0x02:  # Halt
            self._halted = True
            self._halt_reason = "any"
        elif num == 0x03:  # Stop — halt CPU until interrupt (over-approximation of hardware behavior)
            self._halted = True
            self._halt_reason = "any"
        elif num == 0x04:  # IntrWait
            _wait_flag = self.registers[0] & 0xFF
            _ic = getattr(getattr(self, 'memory', None), '_interrupts', None)
            if _wait_flag & 0x01 and _ic is not None:
                _flag_mask = self.registers[1] & 0xFFFF
                _pending = _ic.if_reg & _flag_mask
                if _pending:
                    _ic.if_reg &= ~_pending
                    self.registers[0] = 1
                    if hasattr(self, 'cpsr'):
                        self.cpsr |= (1 << 30)
                    return
            self._halted = True
            self._halt_reason = "any"
        elif num == 0x05:  # VBlankIntrWait
            # Per HLE BIOS: set IME=1, clear IF.0, halt. IE.0/DISPSTAT.3 managed by game ROM.
            if hasattr(self, 'memory') and hasattr(self.memory, '_interrupts') and self.memory._interrupts is not None:
                ic = self.memory._interrupts
                ic.ime_reg |= 0x0001
                self.memory.io[0x208] = ic.ime_reg & 0xFF
                self.memory.io[0x209] = (ic.ime_reg >> 8) & 0xFF
                ic.if_reg &= ~0x0001
                ic._enabled_mask = ic.ie_reg
            self._halted = True
            self._halt_reason = "vblank"
        elif num == 0x06:  # Div
            if hasattr(self, 'bios') and self.bios is not None:
                result = self.bios.swi_div(self.registers[0], self.registers[1])
                remainder = self.registers[0] % self.registers[1] if self.registers[1] != 0 else 0
                self.registers[0] = result & 0xFFFFFFFF
                self.registers[1] = remainder & 0xFFFFFFFF
        elif num == 0x07:  # DivArm (unsigned division)
            if hasattr(self, 'bios') and self.bios is not None:
                dividend = self.registers[0] & 0xFFFFFFFF
                divisor = self.registers[1] & 0xFFFFFFFF
                if divisor == 0:
                    self.registers[0] = 0
                else:
                    result = dividend // divisor
                    self.registers[0] = result & 0xFFFFFFFF
        elif num == 0x08:  # Sqrt
            if hasattr(self, 'bios') and self.bios is not None:
                result = self.bios.swi_sqrt(self.registers[0])
                self.registers[0] = result & 0xFFFFFFFF
        elif num == 0x09:  # ArcTan
            if hasattr(self, 'bios') and self.bios is not None:
                result = self.bios.swi_arctan(self.registers[0])
                self.registers[0] = result & 0xFFFF
        elif num == 0x0A:  # ArcTan2
            if hasattr(self, 'bios') and self.bios is not None:
                result = self.bios.swi_arctan2(self.registers[0], self.registers[1])
                self.registers[0] = result & 0xFFFF
        elif num == 0x0B:  # CpuSet
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_cpuset(self.registers[0], self.registers[1], self.registers[2], self.registers[2])
                self.registers[3] = 0x170  # Match official BIOS clobbered r3
                _cs_fill = bool(self.registers[2] & 0x01000000)
                _cs_32bit = bool(self.registers[2] & 0x04000000)
                _cs_count = self.registers[2] & 0x001FFFFF
                if _cs_32bit:
                    if _cs_fill:
                        self.registers[0] = (self.registers[0] + 4) & 0xFFFFFFFF
                    else:
                        self.registers[0] = (self.registers[0] + _cs_count * 4) & 0xFFFFFFFF
                    self.registers[1] = (self.registers[1] + _cs_count * 4) & 0xFFFFFFFF
        elif num == 0x0C:  # CpuFastSet - CRITICAL: initializes IWRAM
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_cpufastset(self.registers[0], self.registers[1], self.registers[2], self.registers[2])
                _cfs_fill = bool(self.registers[2] & 0x01000000)
                _cfs_count = self.registers[2] & 0x001FFFFF
                if _cfs_fill:
                    self.registers[1] = (self.registers[1] + _cfs_count * 4) & 0xFFFFFFFF
                else:
                    self.registers[0] = (self.registers[0] + _cfs_count * 4) & 0xFFFFFFFF
                    self.registers[1] = (self.registers[1] + _cfs_count * 4) & 0xFFFFFFFF
        elif num == 0x0D:  # GetBiosChecksum - returns 0xBAAE187B in R0
            self.registers[0] = 0xBAAE187B
        elif num == 0x0E:  # BgAffineSet
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_bg_affine_set(self.registers[0], self.registers[1], self.registers[2], self.registers[3])
        elif num == 0x0F:  # ObjAffineSet
            if hasattr(self, 'bios') and self.bios is not None:
                data = self.registers[0]
                param_table = self.registers[1]
                num_objects = self.registers[2]
                increment = self.registers[3]
                for i in range(num_objects):
                    offset = i * increment
                    self.bios.swi_obj_affine_set(
                        param_table + offset,
                        self.memory.read_u16(data + offset * 2),
                        self.memory.read_u16(data + offset * 2 + 2),
                        self.memory.read_u16(data + offset * 2 + 4)
                    )
        elif num == 0x11:  # LZ77UnCompWram
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_lz77_uncomp(self.registers[0], self.registers[1])
        elif num == 0x12:  # LZ77UnCompVram
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_lz77_uncomp(self.registers[0], self.registers[1])
        elif num == 0x10:  # BitUnPack
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_bit_unpack(self.registers[0], self.registers[1], self.registers[2])
        elif num == 0x13:  # HuffmanUnComp
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_huff_uncomp(self.registers[0], self.registers[1])
        elif num == 0x14:  # RLUnCompWram
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_rl_uncomp(self.registers[0], self.registers[1])
        elif num == 0x15:  # RLUnCompVram
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_rl_uncomp(self.registers[0], self.registers[1])
        elif num == 0x16:  # Diff8bitUnFilterWram
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_diff_unfilter(self.registers[0], self.registers[1], is_16bit=False)
        elif num == 0x17:  # Diff8bitUnFilterVram
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_diff_unfilter(self.registers[0], self.registers[1], is_16bit=False)
        elif num == 0x18:  # Diff16bitUnFilter
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_diff_unfilter(self.registers[0], self.registers[1], is_16bit=True)
        elif num == 0x19:  # SoundBias
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_sound_bias(self.registers[0], self.registers[1])
        elif num == 0x1A:  # SoundDriverInit
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_sound_driver_init(self.registers[0])
        elif num == 0x1B:  # SoundDriverMode
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_sound_driver_mode(self.registers[0])
        elif num == 0x1C:  # SoundDriverMain
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_sound_driver_main()
        elif num == 0x1D:  # SoundDriverVSync
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_sound_driver_vsync()
        elif num == 0x1E:  # SoundChannelClear
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_sound_channel_clear()
        elif num == 0x1F:  # MidiKey2Freq
            if hasattr(self, 'bios') and self.bios is not None:
                self.registers[0] = self.bios.swi_midi_key_to_freq(
                    self.registers[0], self.registers[1]
                )
        elif num == 0x28:  # SoundDriverVSyncOff
            if hasattr(self, 'bios') and self.bios is not None:
                self.bios.swi_sound_driver_vsync_off()
        # Unknown SWI: no-op (graceful handling)

    def _arm_halfword_transfer(self, opcode: int) -> bool:
        """Execute ARM half-word/signed load/store (LDRH, STRH, LDRSB, LDRSH)"""
        rd = (opcode >> 12) & 0xF
        rn = (opcode >> 16) & 0xF
        load = (opcode >> 20) & 1
        write_back = (opcode >> 21) & 1
        pre = (opcode >> 24) & 1
        add = (opcode >> 23) & 1
        op = (opcode >> 5) & 0x3

        if (opcode >> 22) & 1:
            offset = ((opcode >> 8) & 0xF) << 4 | (opcode & 0xF)
        else:
            rm = opcode & 0xF
            offset = self.registers[rm]

        if rn == 15:
            addr = (self.registers[self.PC] + 4) & 0xFFFFFFFF
        else:
            addr = self.registers[rn]
        if pre:
            addr = (addr + offset) if add else (addr - offset)
            addr &= 0xFFFFFFFF

        if load:
            if op == 1:
                self.registers[rd] = self.memory.read_u16(addr)
            elif op == 2:
                val = self.memory.read_u8(addr)
                if val & 0x80:
                    val |= 0xFFFFFF00
                self.registers[rd] = val
            elif op == 3:
                val = self.memory.read_u16(addr)
                if val & 0x8000:
                    val |= 0xFFFF0000
                self.registers[rd] = val
        else:
            if op == 1:
                self.memory.write_u16(addr, self.registers[rd] & 0xFFFF)

        if write_back or not pre:
            base = (self.registers[self.PC] + 4) if rn == 15 else self.registers[rn]
            if add:
                self.registers[rn] = (base + offset) & 0xFFFFFFFF
            else:
                self.registers[rn] = (base - offset) & 0xFFFFFFFF

        return True

    def _execute_thumb(self, opcode: int) -> bool:
        """Execute one Thumb instruction"""
        # Check condition for branch
        if (opcode & 0xF000) == 0xD000:
            cond = (opcode >> 8) & 0xF
            if not self.check_condition(cond):
                return True
            offset = opcode & 0xFF
            if offset & 0x80:
                offset = -((~offset + 1) & 0xFF)
            self.registers[self.PC] = (self.registers[self.PC] + (offset << 1)) & 0xFFFFFFFF
            return True

        # Unconditional branch
        if (opcode & 0xF800) == 0xE000:
            offset = opcode & 0x7FF
            if offset & 0x400:
                offset = -((~offset + 1) & 0x7FF)
            self.registers[self.PC] = (self.registers[self.PC] + (offset << 1)) & 0xFFFFFFFF
            return True

        # BL/BLX (high word) - 32-bit branch with link
        # High halfword: 0xF000-0xF7FF (bits 15:11 = 11110, bit 11 = 0)
        if (opcode & 0xF800) == 0xF000:
            # Fetch low halfword
            low = self.memory.read_u16(self.registers[self.PC] & 0xFFFFFFFE)
            # Advance PC past low halfword
            self.registers[self.PC] = (self.registers[self.PC] + 2) & 0xFFFFFFFF
            
            # Extract offset components
            offset_high = opcode & 0x7FF  # bits 10:0 from high halfword
            offset_low = low & 0x7FF      # bits 10:0 from low halfword
            
            # Combine: offset = (offset_high << 12) | (offset_low << 1)
            offset = (offset_high << 12) | (offset_low << 1)
            
            # Sign-extend from bit 22 (the S bit)
            # In Python, we need to handle this carefully for 32-bit arithmetic
            if offset & (1 << 22):
                # Negative: set bits 31:23 to 1 (matching Rust: !0u32 << 23 = 0xFF800000)
                offset = offset | 0xFF800000
            else:
                # Positive: ensure bits 31:23 are 0
                offset = offset & 0x7FFFFF
            
            # Set LR = return address (PC after this 4-byte instruction)
            self.registers[14] = self.registers[self.PC]
            
            # Calculate target = PC + signed_offset
            # PC is already at instruction_address + 4
            target = (self.registers[self.PC] + offset) & 0xFFFFFFFF
            
            # Determine BL vs BLX from bit 12 of low halfword
            is_blx = not ((low >> 12) & 1)
            
            if is_blx:
                # BLX: clear bit 0 of target, exit Thumb mode
                self.registers[self.PC] = target & 0xFFFFFFFC
                self.thumb_mode = False
            else:
                # BL: stay in Thumb mode
                self.registers[self.PC] = target
            
            return True

        # BL/BLX low halfword - already consumed by the high halfword handler above
        # Low halfword: 0xF800-0xFFFF (bits 15:11 = 11111)
        if (opcode & 0xF800) == 0xF800:
            # This should only happen if the low halfword is fetched standalone
            # which shouldn't occur in normal execution. Return True to skip it.
            return True

        # MOV immediate
        if (opcode & 0xF800) == 0x2000:
            rd = (opcode >> 8) & 0x7
            imm = opcode & 0xFF
            self.registers[rd] = imm
            return True

        # ADD register
        if (opcode & 0xFC00) == 0x1800:
            rd = (opcode >> 6) & 0x7
            rn = (opcode >> 3) & 0x7
            rm = opcode & 0x7
            self.registers[rd] = (self.registers[rn] + self.registers[rm]) & 0xFFFFFFFF
            return True

        # SUB immediate
        if (opcode & 0xFC00) == 0x1C00:
            rd = (opcode >> 6) & 0x7
            rn = (opcode >> 3) & 0x7
            imm = opcode & 0x7
            self.registers[rd] = (self.registers[rn] - imm) & 0xFFFFFFFF
            return True

        # LDR
        if (opcode & 0xF800) == 0x6800:
            rd = (opcode >> 8) & 0x7
            rn = (opcode >> 3) & 0x7
            offset = (opcode & 0x7) * 4
            addr = (self.registers[rn] + offset) & 0xFFFFFFFF
            self.registers[rd] = self.memory.read_u32(addr)
            return True

        # STR
        if (opcode & 0xF800) == 0x6000:
            rd = (opcode >> 8) & 0x7
            rn = (opcode >> 3) & 0x7
            offset = (opcode & 0x7) * 4
            addr = (self.registers[rn] + offset) & 0xFFFFFFFF
            self.memory.write_u32(addr, self.registers[rd])
            return True

        # CMP
        if (opcode & 0xF800) == 0x2800:
            rd = (opcode >> 8) & 0x7
            imm = opcode & 0xFF
            result = (self.registers[rd] - imm) & 0xFFFFFFFF
            self.flag_z = result == 0
            self.flag_n = bool(result & 0x80000000)
            return True

        # BX
        if (opcode & 0xFF00) == 0x4700:
            rm = (opcode >> 3) & 0xF
            target = self.registers[rm]
            self.thumb_mode = bool(target & 1)
            self.registers[self.PC] = target & 0xFFFFFFFE
            return True

        return True



class RegisterDump:
    """Utility for dumping and comparing CPU register state."""

    def __init__(self, cpu: "CPU"):
        self.cpu = cpu
        self.dump_dir = None

    def set_dump_directory(self, directory: str):
        """Set the output directory for dump files."""
        self.dump_dir = directory

    def dump_registers(self, frame: int = None) -> dict:
        """
        Dump CPU registers to a dictionary.

        Returns:
            dict containing register values
        """
        return self.cpu.dump_registers(frame)

    def save_register_dump(self, dump: dict, filename: str = None) -> str:
        """
        Save register dump to JSON file.

        Args:
            dump: Register dump dictionary
            filename: Optional filename (without extension)

        Returns:
            Path to saved file
        """
        import json
        import os

        if self.dump_dir is None:
            raise ValueError("No dump directory set.")

        if filename is None:
            filename = f"registers_{dump.get('timestamp', 'unknown')}"

        os.makedirs(self.dump_dir, exist_ok=True)

        filepath = os.path.join(self.dump_dir, f"{filename}.json")
        with open(filepath, "w") as f:
            json.dump(dump, f, indent=2)

        return filepath

    def compare_registers(self, regs1: dict, regs2: dict) -> dict:
        """
        Compare two register dumps.

        Args:
            regs1: First register dump
            regs2: Second register dump

        Returns:
            dict with comparison results
        """
        differences = []

        if "registers" in regs1 and "registers" in regs2:
            for i in range(len(regs1["registers"])):
                if regs1["registers"][i] != regs2["registers"][i]:
                    differences.append({
                        "register": f"R{i}",
                        "value1": regs1["registers"][i],
                        "value2": regs2["registers"][i],
                    })

        if "cpsr_flags" in regs1 and "cpsr_flags" in regs2:
            for flag in ["N", "Z", "C", "V", "T"]:
                val1 = regs1["cpsr_flags"].get(flag, False)
                val2 = regs2["cpsr_flags"].get(flag, False)
                if val1 != val2:
                    differences.append({
                        "register": f"CPSR.{flag}",
                        "value1": val1,
                        "value2": val2,
                    })

        return {
            "differences_found": len(differences),
            "differences": differences,
        }

    def save_diff_report(self, comparison: dict, filename: str = None) -> str:
        """
        Save register comparison report to text file.

        Args:
            comparison: Result of compare_registers()
            filename: Optional filename (without extension)
        """
        import os
        if self.dump_dir is None:
            raise ValueError("No dump directory set.")

        if filename is None:
            filename = "register_comparison"

        filepath = os.path.join(self.dump_dir, f"{filename}.txt")
        with open(filepath, "w") as f:
            f.write("Register Comparison Report\n")
            f.write("=" * 60 + "\n\n")
            f.write(f"Differences found: {comparison['differences_found']}\n\n")

            if comparison["differences"]:
                f.write("Differences:\n")
                f.write("-" * 60 + "\n")
                for diff in comparison["differences"]:
                    f.write(f"\n{diff['register']}:\n")
                    f.write(f"  - Value 1: {diff['value1']}\n")
                    f.write(f"  - Value 2: {diff['value2']}\n")
            else:
                f.write("\nNo differences found.\n")

        return filepath
