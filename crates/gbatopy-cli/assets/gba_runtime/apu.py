"""GBA APU (Audio Processing Unit) - Optimized Implementation"""

import pygame
from collections import deque
import array
import threading
import queue as queue_module
import struct

# Optional Numba JIT support
try:
    from numba import njit
    numba_available = True
except ImportError:
    numba_available = False
    def njit(f=None, **kwargs):
        return f if f else lambda x: x


class SquareWaveChannel:
    """Square wave sound channel (CH1/CH2)"""

    DUTY_PATTERNS = [
        0b00000001,  # 12.5%
        0b00000011,  # 25%
        0b00001111,  # 50%
        0b11111111,  # 75%
    ]

    def __init__(self):
        self.enabled = False
        self.volume = 0
        self.frequency = 0
        self.duty_cycle = 0
        self.envelope_volume = 0
        self.envelope_steps = 0
        self.envelope_increase = False
        self.length = 0
        self.length_enable = False
        self.length_counter = 0
        self.envelope_counter = 0
        self.envelope_volume_current = 0
        self.sweep_shift = 0
        self.sweep_decrease = False
        self.sweep_steps = 0
        self.sweep_counter = 0
        self.timer = 0
        self.timer_period = 0
        self.output_bit = 0

    def step(self, sample_rate: int) -> int:
        """Generate one sample. Returns volume level (0-15)."""
        if not self.enabled:
            return 0

        # Length counter
        if self.length_enable and self.length > 0:
            self.length_counter += 1
            if self.length_counter >= (256 - self.length):
                self.enabled = False
                return 0

        # Envelope
        if self.envelope_steps > 0:
            self.envelope_counter += 1
            if self.envelope_counter >= self.envelope_steps:
                self.envelope_counter = 0
                if self.envelope_increase:
                    self.envelope_volume_current = min(15, self.envelope_volume_current + 1)
                else:
                    self.envelope_volume_current = max(0, self.envelope_volume_current - 1)
                if self.envelope_volume_current == 0:
                    self.enabled = False
                    return 0
        else:
            self.envelope_volume_current = self.envelope_volume

        # Timer/frequency
        if self.frequency > 0:
            self.timer_period = 2048 - self.frequency
        else:
            self.timer_period = 2048

        self.timer += 1
        if self.timer >= self.timer_period:
            self.timer = 0
            self.output_bit = 1 - self.output_bit

            # Sweep
            if self.sweep_steps > 0:
                self.sweep_counter -= 1
                if self.sweep_counter <= 0:
                    self.sweep_counter = self.sweep_steps
                    if self.sweep_decrease:
                        self.frequency -= self.frequency >> self.sweep_shift
                    else:
                        self.frequency += self.frequency >> self.sweep_shift
                    if self.frequency > 2047:
                        self.enabled = False
                        return 0

        return self.output_bit * self.envelope_volume_current

    def trigger(self):
        """Trigger the channel (key on)"""
        self.timer = 0
        self.output_bit = 0
        self.envelope_counter = 0
        self.envelope_volume_current = self.envelope_volume
        self.length_counter = 0
        self.sweep_counter = self.sweep_steps
        self.enabled = True


class WaveChannel:
    """Wave playback channel (CH3)"""

    def __init__(self):
        self.enabled = False
        self.volume = 0
        self.frequency = 0
        self.wave_ram = [0] * 32
        self.wave_bank = 0
        self.length = 0
        self.length_enable = False
        self.length_counter = 0
        self.timer = 0
        self.timer_period = 0
        self.counter = 0
        self.format_8bit = False

    def step(self, sample_rate: int, wave_ram: list, wave_bank: int) -> int:
        """Generate one sample."""
        if not self.enabled:
            return 0

        # Length counter
        if self.length_enable and self.length > 0:
            self.length_counter += 1
            if self.length_counter >= 256:
                self.enabled = False
                return 0

        # Frequency timer
        if self.frequency > 0:
            self.timer_period = 2048 - self.frequency
        else:
            self.timer_period = 2048

        self.timer += 1
        if self.timer >= self.timer_period:
            self.timer = 0
            self.counter += 1

        # Read from wave RAM — select bank based on wave_bank register
        nibble_index = self.counter % 64
        byte_index = nibble_index // 2
        wave_value = wave_ram[wave_bank][byte_index % 32]

        if nibble_index % 2 == 0:
            sample = wave_value & 0x0F
        else:
            sample = (wave_value >> 4) & 0x0F

        # Apply volume
        if self.volume == 0:
            return 0
        elif self.volume == 1:
            return sample
        elif self.volume == 2:
            return sample // 2
        else:  # volume == 3
            return sample // 4

    def trigger(self):
        """Trigger the channel"""
        self.timer = 0
        self.counter = 0
        self.length_counter = 0
        self.enabled = True


class NoiseChannel:
    """Noise channel (CH4)"""

    def __init__(self):
        self.enabled = False
        self.volume = 0
        self.envelope_volume = 0
        self.envelope_steps = 0
        self.envelope_increase = False
        self.length = 0
        self.length_enable = False
        self.length_counter = 0
        self.lfsr = 0x7FFF
        self.width_7bit = False
        self.clock_shift = 0
        self.clock_divider = 0
        self.envelope_counter = 0
        self.envelope_volume_current = 0
        self.timer = 0
        self.timer_period = 0
        self.output_bit = 0

    def step(self, sample_rate: int) -> int:
        """Generate one sample."""
        if not self.enabled:
            return 0

        # Length counter
        if self.length_enable and self.length > 0:
            self.length_counter += 1
            if self.length_counter >= (256 - self.length):
                self.enabled = False
                return 0

        # Envelope
        if self.envelope_steps > 0:
            self.envelope_counter += 1
            if self.envelope_counter >= self.envelope_steps:
                self.envelope_counter = 0
                if self.envelope_increase:
                    self.envelope_volume_current = min(15, self.envelope_volume_current + 1)
                else:
                    self.envelope_volume_current = max(0, self.envelope_volume_current - 1)
                if self.envelope_volume_current == 0:
                    self.enabled = False
                    return 0
        else:
            self.envelope_volume_current = self.envelope_volume

        # Timer
        divisor = max(1, self.clock_divider)
        self.timer_period = (1 << self.clock_shift) * divisor
        if self.timer_period == 0:
            self.timer_period = 1

        self.timer += 1
        if self.timer >= self.timer_period:
            self.timer = 0

            # LFSR step
            if self.width_7bit:
                bit0 = self.lfsr & 1
                bit1 = (self.lfsr >> 1) & 1
                new_bit = bit0 ^ bit1
                self.lfsr = (self.lfsr >> 1) | (new_bit << 6)
                self.lfsr &= 0x7F
            else:
                bit0 = self.lfsr & 1
                bit14 = (self.lfsr >> 14) & 1
                new_bit = bit0 ^ bit14
                self.lfsr = (self.lfsr >> 1) | (new_bit << 14)

            self.output_bit = self.lfsr & 1

        return self.output_bit * self.envelope_volume_current

    def trigger(self):
        """Trigger the channel"""
        self.lfsr = 0x7FFF
        self.timer = 0
        self.output_bit = 0
        self.envelope_counter = 0
        self.envelope_volume_current = self.envelope_volume
        self.length_counter = 0
        self.enabled = True


class FIFO:
    """Direct Sound FIFO buffer
    
    Hardware FIFO is 8 SAMPLES of 32-bit words.
    mGBA: audio.c:292-341 GBAAudioSampleFIFO — stores 32-bit samples.
    """

    def __init__(self):
        # Hardware FIFO holds 8 32-bit words (32 bytes), not 8 bytes
        self.data = deque(maxlen=8)
        self._timer = 0
        self._timer_period = 1  # Drains at sample_rate Hz (meters hardware timer)
        self.enabled = False
        self.volume_left = 0
        self.volume_right = 0
        self._dma = None  # Reference to DMA controller for FIFO trigger
        # Byte consumption tracker: how many 16-bit samples consumed from current 32-bit word
        # 0 = first 16-bit sample, 1 = second 16-bit sample, 2 = word complete
        self._sample_count = 0
        self._current_word = None
        # Pending 16-bit sample waiting to be paired into a 32-bit word
        self._pending_sample = None

    def write(self, value: int):
        """(Legacy interface — see write_word.)"""
        self.write_word(value)

    def write_word(self, value: int):
        """Write to the FIFO: the full 32-bit word = FOUR 8-bit samples (GBATEK §18.5).
        
        The dispatch may deliver the ROM's FIFO write as one 32-bit value or as
        byte-wise writes (the address range 0x040000A0-A3): the byte path
        accumulates little-endian until the word completes, then the word enters
        the queue as ONE unit. The samples are consumed by step() in the
        little-endian byte order.
        """
        if not hasattr(self, '_byte_acc'):
            self._byte_acc = 0
            self._byte_n = 0
        if value > 0xFF:
            # A 16/32-bit delivery: the word enters the queue directly
            self.data.append(value & 0xFFFFFFFF)
        else:
            # A byte-wise delivery: accumulate little-endian until the word completes
            self._byte_acc |= (value & 0xFF) << (self._byte_n * 8)
            self._byte_n += 1
            if self._byte_n >= 4:
                self.data.append(self._byte_acc)
                self._byte_acc = 0
                self._byte_n = 0

    def attach_dma(self, dma):
        """Attach DMA controller for FIFO empty trigger."""
        self._dma = dma

    def read(self) -> int:
        """Read a 32-bit word from FIFO and trigger DMA if FIFO becomes empty.
        
        mGBA reference: GBAAudioSampleFIFO (audio.c:292-317) refills when room>4,
        i.e., when len(self.data) < 4 (fire below 4 samples remaining).
        
        Returns the full 32-bit word.
        """
        if self.data:
            value = self.data.popleft()
            # Refill when FIFO has < 4 samples (mGBA cadence: audio.c:292-317)
            if len(self.data) < 4 and self._dma is not None:
                if self is self._dma._apu.fifo_a:
                    self._dma.fifo_a_empty_fire()
                elif self is self._dma._apu.fifo_b:
                    self._dma.fifo_b_empty_fire()
            return value
        return 0x80808080  # Silence (128-centered 16-bit word)

    def step(self, sample_rate: int) -> int:
        """Generate one 8-bit sample from the FIFO (the GBATEK truth).
        
        Hardware (GBATEK §18.5): the sound FIFO stores 32-bit words, each
        containing FOUR 8-bit samples (the DACs are 8-bit, one MONO channel
        per FIFO — A and B are separate). The word's bytes are consumed in
        little-endian order: byte 0 (the first sample), then 1, 2, 3;
        the word pops from the queue after the 4th byte.
        
        F732 (B): level-based refill — fire when len(self.data) < 4,
        even on the EMPTY queue. This ensures the DMA refills the FIFO
        on the mixer thread, not inside the MMIO write path.
        
        Returns the sample centered at 0 (the byte minus 128: range -128..127).
        """
        if not self.enabled:
            return 0  # Silence

        # F732 (B): level-based fire — refill when < 4 samples remain.
        # This fires even when the queue is EMPTY, triggering the DMA to
        # refill with new data. The fire's own guards (enabled/pending)
        # prevent double-firing.
        if len(self.data) < 4 and self._dma is not None:
            if self is self._dma._apu.fifo_a:
                self._dma.fifo_a_empty_fire()
            elif self is self._dma._apu.fifo_b:
                self._dma.fifo_b_empty_fire()

        self._timer += 1
        if self._timer >= self._timer_period:
            self._timer = 0
            
            # Need a new word? (4 samples per word)
            if self._sample_count >= 4:
                if self.data:
                    self._current_word = self.data.popleft()
                    self._sample_count = 0
                else:
                    self._current_word = 0x80808080  # Silence word (128-centered bytes)
                    self._sample_count = 0
            elif self._current_word is None and self.data:
                # Initialize _current_word from the first data item
                self._current_word = self.data.popleft()
                self._sample_count = 0
            
            # Return the next 8-bit sample: the byte at _sample_count (little-endian order)
            if self._sample_count < 4 and self._current_word is not None:
                sample = (self._current_word >> (self._sample_count * 8)) & 0xFF
                self._sample_count += 1
                return sample - 128  # center at 0

            # Fallback: return 0 (silence)
            return 0


class APU:
    """GBA Audio Processing Unit"""

    SAMPLE_RATE = 44100

    def __init__(self):
        self.ch1 = SquareWaveChannel()
        self.ch2 = SquareWaveChannel()
        self.ch3 = WaveChannel()
        self.ch4 = NoiseChannel()
        self.fifo_a = FIFO()
        self.fifo_b = FIFO()
        self.wave_ram = [[0] * 32, [0] * 32]
        self.wave_bank = 0
        self.master_volume_left = 0
        self.master_volume_right = 0
        self.ch1_enabled = False
        self.ch2_enabled = False
        self.ch3_enabled = False
        self.ch4_enabled = False
        self.fifo_a_enabled = False
        self.fifo_b_enabled = False
        self.master_enable = False  # SOUNDCNT_X bit 7 — audio off until ROM writes 0x80 to 0x04000084
        self.soundcnt_h = 0  # SOUNDCNT_H masked value (bits 4-7, 11, 15 cleared per mGBA io.c:366-368)
        
        # Continuous audio playback with thread-safe queue
        self._audio_channel = None
        self._buffer_size = 4096  # Samples per buffer (93ms at 44100Hz) - larger for stability
        self._sound_queue = queue_module.Queue(maxsize=3)  # Buffer 3 sounds ahead
        self._audio_thread = None
        self._stop_event = threading.Event()
        self._audio_started = False
        self._last_audio_state = False  # Track previous audio state

    def start(self):
        """Start audio playback"""
        if not pygame.mixer.get_init():
            # Use larger buffer for smoother playback
            pygame.mixer.init(frequency=self.SAMPLE_RATE, size=-8, channels=2, buffer=2048)


    def stop(self):
        """Stop audio playback"""
        self._stop_event.set()
        
        # Wait for audio thread to finish
        if self._audio_thread is not None:
            self._audio_thread.join(timeout=1.0)
            self._audio_thread = None
        
        # Clear the queue
        while not self._sound_queue.empty():
            try:
                self._sound_queue.get_nowait()
            except queue_module.Empty:
                break
        
        # Stop mixer
        try:
            pygame.mixer.stop()
        except pygame.error:
            pass
        
        self._audio_started = False
        self._audio_channel = None

    def read_register(self, addr: int) -> int:
        """Handle MMIO reads from sound registers.

        GBATEK: Most sound registers are write-only and return 0 on read.
        Exception: SOUNDCNT_X (0x04000084) bits 0-3 return channel active status.
        
        For SOUNDCNT_H (0x04000082), return the masked stored value.
        For byte reads (0x04000083), return the appropriate byte.

        Reference: mGBA apu.cpp::read - returns 0 for write-only regs,
        channel bits for SOUNDCNT_X.
        """
        if addr == 0x04000082:
            # SOUNDCNT_H: return the masked stored value (mGBA-correct)
            return self.soundcnt_h
        elif addr == 0x04000083:
            # SOUNDCNT_H high byte (for byte reads)
            return (self.soundcnt_h >> 8) & 0xFF
        elif addr == 0x04000084:
            # SOUNDCNT_X: bits 0-3 are channel active status (read-only)
            # bits 4-6 are reserved, bit 7 is master enable (writable)
            val = 0
            if self.ch1.enabled:
                val |= 0x01
            if self.ch2.enabled:
                val |= 0x02
            if self.ch3.enabled:
                val |= 0x04
            if self.ch4.enabled:
                val |= 0x08
            if self.master_enable:
                val |= 0x80
            return val
        # All other sound registers are write-only, return 0
        return 0

    def write_register(self, addr: int, value: int):
        """Handle MMIO writes to sound registers"""
        if addr == 0x04000060:
            self.ch1.sweep_shift = (value >> 4) & 0x07
            self.ch1.sweep_decrease = bool(value & 0x08)
            self.ch1.sweep_steps = value & 0x07
        elif addr == 0x04000062:
            self.ch1.duty_cycle = (value >> 6) & 0x03
            self.ch1.length = value & 0x3F
        elif addr == 0x04000064:
            self.ch1.frequency = value & 0x7FF
            self.ch1.envelope_volume = (value >> 12) & 0x0F
            self.ch1.envelope_steps = (value >> 8) & 0x07
            self.ch1.envelope_increase = bool(value & 0x0800)
            if value & 0x8000:
                self.ch1.trigger()
        elif addr == 0x04000068:
            self.ch2.duty_cycle = (value >> 6) & 0x03
            self.ch2.length = value & 0x3F
        elif addr == 0x0400006A:
            self.ch2.envelope_volume = (value >> 12) & 0x0F
            self.ch2.envelope_steps = (value >> 8) & 0x07
            self.ch2.envelope_increase = bool(value & 0x0800)
        elif addr == 0x0400006C:
            self.ch2.frequency = value & 0x7FF
            if value & 0x8000:
                self.ch2.trigger()
        elif addr == 0x04000070:
            self.ch3.wave_bank = (value >> 5) & 0x01
            self.wave_bank = self.ch3.wave_bank
            self.ch3.enabled = bool(value & 0x80)
        elif addr == 0x04000072:
            self.ch3.length = value & 0xFF
        elif addr == 0x04000074:
            volume_shift = (value >> 8) & 0x03
            self.ch3.volume = 0 if volume_shift == 0 else (1 if volume_shift == 1 else (2 if volume_shift == 2 else 3))
            self.ch3.format_8bit = bool(value & 0x0400)
            self.ch3.frequency = value & 0x3FF
            if value & 0x8000:
                self.ch3.trigger()
        elif addr == 0x04000078:
            self.ch4.length = value & 0x3F
        elif addr == 0x0400007A:
            self.ch4.envelope_volume = (value >> 12) & 0x0F
            self.ch4.envelope_steps = (value >> 8) & 0x07
            self.ch4.envelope_increase = bool(value & 0x0800)
        elif addr == 0x0400007C:
            self.ch4.clock_shift = (value >> 4) & 0x0F
            self.ch4.clock_divider = value & 0x07
            self.ch4.width_7bit = bool(value & 0x08)
            if value & 0x8000:
                self.ch4.trigger()
        elif addr == 0x04000080:
            # SOUNDCNT_L: master volume (bits 0-2 right, 4-6 left) + channel output enables (bits 8-15)
            self.master_volume_right = value & 0x07
            self.master_volume_left = (value >> 4) & 0x07
            # Channel output enables: bit 8=ch1-R, 9=ch1-L, 10=ch2-R, 11=ch2-L, 12=ch3-R, 13=ch3-L, 14=ch4-R, 15=ch4-L
            # Enable channel if EITHER left or right output is enabled
            self.ch1_enabled = bool(value & 0x0180)  # bits 8-9
            self.ch2_enabled = bool(value & 0x0C00)  # bits 10-11
            self.ch3_enabled = bool(value & 0x3000)  # bits 12-13
            self.ch4_enabled = bool(value & 0xC000)  # bits 14-15
        elif addr == 0x04000082:
            # SOUNDCNT_H: FIFO A/B control
            # mGBA io.c:366-368 masks SOUNDCNT_H writes with 0x770F, clearing:
            #   - bits 4-7: unused
            #   - bit 11: FIFO A reset (write-only action bit)
            #   - bit 15: FIFO B reset (write-only action bit)
            # Stored value = value & 0x770F; read-back returns the masked value.
            value &= 0x770F
            self.soundcnt_h = value
            
            # bits 0-1: ch1/2 output ratio (ignored, we mix directly)
            # bits 2-3: FIFO A/B ratio (ignored, we mix directly)
            # bits 8,9: FIFO A pan (left, right), bits 10: FIFO A timer select
            # bits 12,13: FIFO B pan (left, right), bits 14: FIFO B timer select
            # mGBA audio.h:43-53: bit8=ChARight, bit9=ChALeft, bit12=ChBRight,
            # bit13=ChBLeft — a channel panned to one side still plays through
            # that side, so the enable term is EITHER pan bit (0x9A00 sets
            # ChALeft only: bit8=0 must not disable FIFO A).
            self.fifo_a_enabled = (value & 0x0300) != 0
            self.fifo_b_enabled = (value & 0x3000) != 0
            # Also set FIFO object enabled for internal FIFO state tracking
            self.fifo_a.enabled = self.fifo_a_enabled
            self.fifo_b.enabled = self.fifo_b_enabled
            # FIFO pan: bits 9 (A right), 13 (B right) - left is always enabled when bit 8/12 is set
            # For now, set max volume for both channels (pan is ignored)
            if self.fifo_a_enabled:
                self.fifo_a.volume_left = 7
                self.fifo_a.volume_right = 7
            if self.fifo_b_enabled:
                self.fifo_b.volume_left = 7
                self.fifo_b.volume_right = 7
        elif addr == 0x04000084:
            # SOUNDCNT_X: master enable (bit 7) + channel active status (bits 0-3, read-only)
            self.master_enable = bool(value & 0x80)
        elif 0x040000A0 <= addr <= 0x040000A3:
            # FIFO A: the full 32-bit word enters the queue as ONE unit (GBATEK §18.5:
            # four 8-bit samples per word; the dispatch may deliver byte/16/32-bit
            # writes — the FIFO accumulates the bytes until the word completes)
            self.fifo_a.write_word(value)
        elif 0x040000A4 <= addr <= 0x040000A7:
            self.fifo_b.write_word(value)
        elif 0x04000090 <= addr <= 0x0400009F:
            offset = addr - 0x04000090
            self.wave_ram[self.wave_bank][offset % 32] = value & 0xFF

    def get_sample(self) -> tuple:
        """Return mixed stereo sample (left, right) in 128-centered 8-bit unsigned."""
        # Master enable gate — hardware accurate: audio off until ROM writes 0x80 to SOUNDCNT_X
        if not self.master_enable:
            return (128, 128)  # Silence in 128-centered convention
        # Mix channels
        left = 0
        right = 0

        if self.ch1_enabled:
            sample = self.ch1.step(self.SAMPLE_RATE)
            left += sample * self.master_volume_left
            right += sample * self.master_volume_right

        if self.ch2_enabled:
            sample = self.ch2.step(self.SAMPLE_RATE)
            left += sample * self.master_volume_left
            right += sample * self.master_volume_right

        if self.ch3_enabled:
            sample = self.ch3.step(self.SAMPLE_RATE, self.wave_ram, self.wave_bank)
            left += sample * self.master_volume_left
            right += sample * self.master_volume_right

        if self.ch4_enabled:
            sample = self.ch4.step(self.SAMPLE_RATE)
            left += sample * self.master_volume_left
            right += sample * self.master_volume_right

        if self.fifo_a_enabled:
            sample = self.fifo_a.step(self.SAMPLE_RATE)
            left += sample * self.fifo_a.volume_left
            right += sample * self.fifo_a.volume_right

        if self.fifo_b_enabled:
            sample = self.fifo_b.step(self.SAMPLE_RATE)
            left += sample * self.fifo_b.volume_left
            right += sample * self.fifo_b.volume_right

        # Normalize to 128-centered 8-bit unsigned range [0, 255]
        # Convention: byte 128 = silence (zero amplitude)
        # Signed range [-128, +127] shifted by +128 -> unsigned [0, 255]
        left_signed = min(127, max(-128, left // 7))
        right_signed = min(127, max(-128, right // 7))
        left = left_signed + 128
        right = right_signed + 128

        return (left, right)

    def _generate_samples(self, count: int) -> bytes:
        """Generate 'count' stereo samples and return as bytes."""
        samples = array.array('B')
        for _ in range(count):
            left, right = self.get_sample()
            samples.append(left)
            samples.append(right)
        return samples.tobytes()

    def _audio_worker(self):
        """Background thread that continuously generates and queues audio buffers."""
        while not self._stop_event.is_set():
            try:
                # Generate audio samples
                samples = self._generate_samples(self._buffer_size)
                sound = pygame.mixer.Sound(buffer=samples)
                
                # Queue the sound (blocks if queue is full)
                self._sound_queue.put(sound, timeout=0.1)
            except queue_module.Full:
                # Queue is full, skip this buffer
                continue
            except (pygame.error, ValueError, OverflowError):
                continue

    def update(self):
        """Update audio playback with continuous thread-based buffering."""
        if not pygame.mixer.get_init():
            return

        # Check if any audio is enabled
        audio_enabled = (self.ch1_enabled or self.ch2_enabled or
                        self.ch3_enabled or self.ch4_enabled or
                        self.fifo_a_enabled or self.fifo_b_enabled)
        
        # Stop audio if nothing is enabled
        if not audio_enabled:
            if self._last_audio_state:
                self.stop()
                self._last_audio_state = False
            return

        # Initialize audio channel on first use
        if not self._audio_started:
            try:
                if pygame.mixer.get_num_channels() < 2:
                    pygame.mixer.set_num_channels(2)
                self._audio_channel = pygame.mixer.Channel(1)
                
                # Start the audio worker thread
                self._stop_event.clear()
                self._audio_thread = threading.Thread(target=self._audio_worker, daemon=True)
                self._audio_thread.start()
                
                self._audio_started = True
                self._last_audio_state = True
            except pygame.error:
                return

        # Play sounds from the queue
        try:
            # Check if channel is busy
            if not self._audio_channel.get_busy():
                # Try to get next sound from queue (non-blocking)
                try:
                    next_sound = self._sound_queue.get_nowait()
                    self._audio_channel.play(next_sound)
                except queue_module.Empty:
                    # No sound ready yet, will be filled by worker thread
                    pass
        except pygame.error:
            pass
