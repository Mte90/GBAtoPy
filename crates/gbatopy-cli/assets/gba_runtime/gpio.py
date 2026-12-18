"""
Cartridge GPIO handler for GBA toPy.

Implements the S-3511A RTC bit-banking protocol used in Pokemon Gold/Silver,
Mario Artist, and other GBA games. This is the cartridge GPIO at 0x080000C4-0x080000C8,
not the SIO MMIO at 0x04000134.

The S-3511A command set:
- Magic byte: 0x06 to begin command
- Command (bits 4-7): 0=Reset, 1=Empty, 2=Date/Time, 3=Force IRQ, 4=Control, 5=Empty, 6=Time, 7=Empty
- Reading bit (bit 7): 1=read, 0=write

Commands and byte counts (mGBA's S-3511A mapping):
- 0x60: Force reset (0 bytes)
- 0x61: Empty (0 bytes)
- 0x62: Date/Time (7 bytes)
- 0x63: Force IRQ (0 bytes)
- 0x64: Control register (1 byte)
- 0x65: Empty (0 bytes)
- 0x66: Time (3 bytes)
- 0x67: Empty (0 bytes)

The Lican test uses SIIRTC_V001 commands (0x62, 0x63, 0x64, 0x65, 0x66, 0x67),
but mGBA's S-3511A mapping treats these differently. To match mGBA's golden,
we implement the S-3511A protocol.
"""

import time
from typing import Optional


class GpioRtc:
    """Cartridge GPIO handler implementing the S-3511A RTC bit-banking protocol.
    
    State machine matching mGBA's gpio.c:159-228 (_rtcReadPins).
    """
    
    # Pin definitions (bits 0-3 of DATA register)
    PIN_SCK = 0x01  # SCK (clock) - bit 0
    PIN_SIO = 0x02  # SIO (bidirectional data) - bit 1
    PIN_CS = 0x04   # CS (chip select) - bit 2
    PIN_UNUSED = 0x08  # Unused - bit 3
    
    # RTC command constants
    RTC_MAGIC = 0x06
    RTC_COMMAND_SHIFT = 4
    RTC_READING_BIT = 7
    
    # S-3511A command mapping (mGBA's mapping)
    RTC_COMMANDS = {
        0: "Force reset",      # 0 bytes
        1: "Empty",            # 0 bytes
        2: "Date/Time",        # 7 bytes
        3: "Force IRQ",        # 0 bytes
        4: "Control register", # 1 byte
        5: "Empty",            # 0 bytes
        6: "Time",             # 3 bytes
        7: "Empty",            # 0 bytes
    }
    
    def __init__(self, memory, epoch: int = 1700000000):
        """Initialize GpioRtc.
        
        Args:
            memory: Memory object for handler registration
            epoch: Fixed Unix timestamp for deterministic time output.
                   Default: 1700000000 (November 14, 2023, 22:13:20 UTC)
        """
        self.epoch = epoch
        self.memory = memory
        
        # GPIO state (matching mGBA's GBACartridgeHardware)
        self.pin_state = 0  # 4 bits: 0=SCK, 1=SIO, 2=CS, 3=unused
        self.direction = 0  # 4 bits: 1=output, 0=input
        self.read_write = 0 # 1 bit: 1=read, 0=write
        
        # RTC state machine (matching mGBA's GBARTC)
        self.rtc = {
            'bytes_remaining': 0,
            'bits_read': 0,
            'bits': 0,
            'command_active': False,
            'sck_edge': True,
            'sio_output': True,
            'command': 0,
            'control': 0x40,
            'time': [0] * 7,  # year, month, day, weekday, hour, minute, second (BCD)
            'last_latch': 0,
            'offset': 0,
        }
        
        # Register handlers with memory
        self._register_handlers()
    
    def _register_handlers(self):
        """Register GPIO handlers with memory."""
        # Register read handlers
        self.memory.register_mmio_read(0x080000C4, self._read_gpio_data)
        self.memory.register_mmio_read(0x080000C6, self._read_gpio_direction)
        self.memory.register_mmio_read(0x080000C8, self._read_gpio_control)
        
        # Register write handlers
        self.memory.register_mmio_write(0x080000C4, self._write_gpio_data)
        self.memory.register_mmio_write(0x080000C6, self._write_gpio_direction)
        self.memory.register_mmio_write(0x080000C8, self._write_gpio_control)
    
    def read(self, addr: int) -> int:
        """Read from GPIO register."""
        if addr == 0x080000C4:  # DATA
            return self.pin_state
        elif addr == 0x080000C6:  # DIRECTION
            return self.direction
        elif addr == 0x080000C8:  # CONTROL
            return self.read_write
        return 0
    
    def write(self, addr: int, value: int):
        """Write to GPIO register."""
        if addr == 0x080000C4:  # DATA
            self._write_gpio_data(value)
        elif addr == 0x080000C6:  # DIRECTION
            self._write_gpio_direction(value)
        elif addr == 0x080000C8:  # CONTROL
            self._write_gpio_control(value)
    
    def _read_gpio_data(self, addr: int) -> int:
        """Read GPIO DATA register."""
        return self.pin_state
    
    def _read_gpio_direction(self, addr: int) -> int:
        """Read GPIO DIRECTION register."""
        return self.direction
    
    def _read_gpio_control(self, addr: int) -> int:
        """Read GPIO CONTROL register."""
        return self.read_write
    
    def _write_gpio_data(self, value: int):
        """Write to GPIO DATA register."""
        self._write_gpio_register('pin_state', value & 0xF, 0x080000C4)
        # If we're writing SIO/SCK, process the bit-bank
        self._process_gpio_write()
    
    def _write_gpio_direction(self, value: int):
        """Write to GPIO DIRECTION register."""
        self._write_gpio_register('direction', value & 0xF, 0x080000C6)
        # Update pin state based on direction
        self._update_pin_state_from_direction()
    
    def _write_gpio_control(self, value: int):
        """Write to GPIO CONTROL register."""
        self.read_write = value & 0x1
    
    def _write_gpio_register(self, reg_name: str, value: int, addr: int):
        """Write to a GPIO register."""
        setattr(self, reg_name, value)
    
    def _update_pin_state_from_direction(self):
        """Update pin state based on direction (matching mGBA's VBA bug compat)."""
        # In write-only mode (read_write=0), direction doesn't matter
        # In read-write mode, pins are outputs when direction bit is set
        if self.read_write:
            # Clear pins that were inputs
            self.pin_state &= ~self.direction
            # Set pins that are now outputs to their current state (latch)
            # We don't have a latch here, so we keep the current pin_state
        else:
            # Write-only mode: clear all direction bits from pin_state
            self.pin_state &= ~self.direction
    
    def _process_gpio_write(self):
        """Process a GPIO write for bit-banking."""
        # Check if we're writing to SCK or SIO (bits 0 or 1)
        # This is a simplified version - the actual mGBA state machine is in _rtcReadPins
        
        # If CS is high and we're writing, we might be starting a command
        if not self.rtc['command_active'] and (self.pin_state & self.PIN_CS):
            # CS high - we're writing a command byte
            # Build the command byte from writes to SIO
            cmd = 0
            for i in range(8):
                # Check if this is the rising edge of SCK
                if (self.pin_state & self.PIN_SCK):
                    # Rising edge - we have a bit
                    cmd |= ((self.pin_state & self.PIN_SIO) >> 1) << (7 - i)
                    # Check if we've collected all 8 bits
                    if i == 7:
                        # Complete command byte
                        self._process_command_byte(cmd)
                        break
    
    def _process_command_byte(self, command: int):
        """Process a complete command byte."""
        # Check magic byte
        if (command & 0x0F) != self.RTC_MAGIC:
            # Invalid magic - reset state
            self.rtc['command_active'] = False
            self.rtc['bits'] = 0
            return
        
        # Extract command and reading bit
        cmd = (command >> self.RTC_COMMAND_SHIFT) & 0x07
        reading = bool(command & (1 << self.RTC_READING_BIT))
        
        self.rtc['command'] = cmd
        self.rtc['command_active'] = True
        self.rtc['bytes_remaining'] = self._get_command_byte_count(cmd)
        
        # Update time if needed (Date/Time or Time commands)
        if cmd in (2, 6):  # Date/Time or Time
            self._update_clock()
    
    def _get_command_byte_count(self, cmd: int) -> int:
        """Get the byte count for a command."""
        return self.RTC_COMMANDS[cmd]
    
    def _update_clock(self):
        """Update RTC time based on the fixed epoch."""
        t = self.epoch
        
        # Convert epoch to BCD time (matching mGBA's _rtcBCD and localtime_r)
        import struct
        import calendar
        
        # Use calendar.timegm to convert epoch to struct_time
        dt = calendar.timegm(struct.timegm(time.gmtime(t)))
        
        # Actually, let's use datetime for clarity
        from datetime import datetime
        dt = datetime.utcfromtimestamp(t)
        
        # Convert to BCD
        self.rtc['time'][0] = self._int_to_bcd(dt.year - 2000)
        self.rtc['time'][1] = self._int_to_bcd(dt.month)
        self.rtc['time'][2] = self._int_to_bcd(dt.day)
        self.rtc['time'][3] = self._int_to_bcd(dt.weekday() + 1)  # 1-7 (Sunday=1)
        
        hour = dt.hour
        if self.rtc['control'] & 0x40:  # 24-hour mode
            self.rtc['time'][4] = self._int_to_bcd(hour)
        else:
            self.rtc['time'][4] = self._int_to_bcd(hour % 12)
        
        self.rtc['time'][5] = self._int_to_bcd(dt.minute)
        self.rtc['time'][6] = self._int_to_bcd(dt.second)
    
    def _int_to_bcd(self, value: int) -> int:
        """Convert integer to BCD format."""
        tens = value // 10
        ones = value % 10
        return (tens << 4) | ones
    
    def _bcd_to_int(self, bcd: int) -> int:
        """Convert BCD to integer."""
        tens = (bcd >> 4) & 0x0F
        ones = bcd & 0x0F
        return tens * 10 + ones
    
    def _rtcOutput(self) -> int:
        """Get the RTC output bit (SO pin)."""
        output_byte = 0xFF
        cmd = self.rtc['command'] & 0x07
        
        if cmd == 4:  # Control register
            output_byte = self.rtc['control']
        elif cmd in (2, 6):  # Date/Time or Time
            # Get the appropriate byte from time array
            idx = 7 - self.rtc['bytes_remaining']
            if 0 <= idx < 7:
                output_byte = self.rtc['time'][idx]
        
        output = (output_byte >> self.rtc['bits_read']) & 1
        return output
    
    def _rtcReadPins(self):
        """Update pin state based on RTC state machine (matching mGBA's _rtcReadPins)."""
        # This is the core state machine from mGBA's gpio.c:159-228
        
        # Output SIO pin based on RTC state
        self._outputPins()
        
        # CS rising edge (CS=1) starts/aborts RTC transfer
        if not (self.pin_state & self.PIN_CS):
            # CS low - normal operation
            if not self.rtc['command_active']:
                # Not in a command - shift input bits into command byte
                if not (self.pin_state & self.PIN_SIO):
                    self.rtc['bits'] &= ~(1 << self.rtc['bits_read'])
                    self.rtc['bits'] |= ((self.pin_state & self.PIN_SIO) >> 1) << self.rtc['bits_read']
                
                # On SCK rising edge, collect bits
                if not self.rtc['sck_edge'] and (self.pin_state & self.PIN_SCK):
                    self.rtc['bits_read'] += 1
                    if self.rtc['bits_read'] == 8:
                        self._process_command_byte(self.rtc['bits'])
            else:
                # In a command - check if it's a read command
                reading = bool(self.rtc['command'] & (1 << self.RTC_READING_BIT))
                
                if not reading:
                    # Write command - hold SIO high, shift input
                    if not (self.pin_state & self.PIN_SIO):
                        self.rtc['bits'] &= ~(1 << self.rtc['bits_read'])
                        self.rtc['bits'] |= ((self.pin_state & self.PIN_SIO) >> 1) << self.rtc['bits_read']
                    
                    # On SCK rising edge
                    if not self.rtc['sck_edge'] and (self.pin_state & self.PIN_SCK):
                        if (((self.rtc['bits'] >> self.rtc['bits_read']) & 1) ^ ((self.pin_state & self.PIN_SIO) >> 1)):
                            self.rtc['bits'] &= ~(1 << self.rtc['bits_read'])
                        
                        self.rtc['bits_read'] += 1
                        if self.rtc['bits_read'] == 8:
                            self._process_write_byte()
                else:
                    # Read command - output data on SIO
                    if self.rtc['sck_edge'] and not (self.pin_state & self.PIN_SIO):
                        self.rtc['sio_output'] = self._rtcOutput()
                        self.rtc['bits_read'] += 1
                        if self.rtc['bits_read'] == 8:
                            self.rtc['bytes_remaining'] -= 1
                            if self.rtc['bytes_remaining'] <= 0:
                                self.rtc['bytes_remaining'] = self._get_command_byte_count(self.rtc['command'] & 0x07)
                            self.rtc['bits_read'] = 0
                    self._outputPins()
        
        # Update SCK edge
        self.rtc['sck_edge'] = bool(self.pin_state & self.PIN_SIO)
    
    def _outputPins(self):
        """Output SIO pin based on RTC state."""
        self.pin_state &= self.direction
        if self.rtc['command_active']:
            reading = bool(self.rtc['command'] & (1 << self.RTC_READING_BIT))
            if reading and self.rtc['sck_edge']:
                self.pin_state |= (self.rtc['sio_output'] << 1)
            else:
                self.pin_state |= self.PIN_SIO  # Hold SIO high
        else:
            self.pin_state |= self.PIN_SIO  # Hold SIO high
    
    def _process_write_byte(self):
        """Process a write byte for a write command."""
        # For now, this is a no-op - we don't implement write commands
        self.rtc['bits'] = 0
        self.rtc['bits_read'] = 0
        self.rtc['bytes_remaining'] -= 1
        if self.rtc['bytes_remaining'] <= 0:
            self.rtc['bytes_remaining'] = self._get_command_byte_count(self.rtc['command'] & 0x07)
