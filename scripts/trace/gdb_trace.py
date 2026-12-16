#!/usr/bin/env python3
"""Frame-0 instruction trace for mGBA via its GDB stub (Remote Serial Protocol).

The Lua trace route cannot observe frame-0 initialization: the ``frame`` callback
fires only at the end of frame 0 and the ``reset`` callback does not fire on startup
in the shipped build. mGBA's GDB stub (``mgba -g ROM``) halts the core at reset
(PC=0x00000000, the BIOS reset vector) before ROM code runs, so a client can read
registers and single-step from the very first instruction.

This script speaks the GDB Remote Serial Protocol directly over TCP, so it does not
need the ``gdb`` binary to be installed.

Output format is byte-compatible with ``scripts/trace/instr_trace.lua`` and the
transpiler's ``--pc-trace`` output, so ``scripts/verify/compare_traces.py`` consumes
it unchanged::

    PC=0xXXXXXXXX R0=XXXXXXXX R1=XXXXXXXX R2=XXXXXXXX R3=XXXXXXXX R8=XXXXXXXX
    R9=XXXXXXXX R10=XXXXXXXX R12=XXXXXXXX LR=XXXXXXXX SP=XXXXXXXX mode=0xX i=X t=X

Because the stub answers one stepping round-trip at a time, single-stepping is slow
(~25 steps/s); use ``--steps`` to bound it. To inspect a specific point, use
``--break ADDR`` (hardware breakpoint + continue, fast) and optionally ``--peek ADDR``.

Examples::

    # Trace the first 400 instructions of frame 0 from reset
    scripts/trace/gdb_trace.py --rom test_roms/roms/dynamic-isometric.gba \\
        --out /tmp/mgba_trace.txt --steps 400

    # Run to a ROM address and read an IWRAM/EWRAM byte when it is reached
    scripts/trace/gdb_trace.py --rom rom.gba --break 0x080054E8 \\
        --peek 0x020001C0

    # Stop at the store that writes EWRAM 0x020000DC (data-write watchpoint)
    scripts/trace/gdb_trace.py --rom rom.gba --watch 0x020000DC
"""

import argparse
import os
import socket
import struct
import subprocess
import sys
import time

LINE_FMT = (
    "PC=0x%08X R0=%08X R1=%08X R2=%08X R3=%08X R4=%08X R5=%08X R6=%08X R7=%08X "
    "R8=%08X R9=%08X R10=%08X R12=%08X LR=%08X SP=%08X mode=0x%x i=%d t=%d\n"
)


class RSP:
    """Minimal GDB Remote Serial Protocol client for mGBA's stub."""

    def __init__(self, sock, timeout=15.0):
        self.sock = sock
        self.sock.settimeout(timeout)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    @staticmethod
    def _checksum(payload: str) -> int:
        return sum(payload.encode()) & 0xFF

    def send(self, payload: str) -> None:
        frame = "$" + payload + "#%02x" % self._checksum(payload)
        self.sock.sendall(frame.encode())

    def recv(self) -> str:
        """Read one ``$...#xx`` packet, ack it, and return the payload."""
        while True:
            c = self.sock.recv(1)
            if not c:
                raise EOFError("mGBA closed the connection")
            if c in (b"+", b"-"):
                continue
            if c == b"$":
                break
        payload = b""
        while True:
            c = self.sock.recv(1)
            if c == b"#":
                break
            payload += c
        self.sock.recv(2)  # trailing checksum
        self.sock.sendall(b"+")
        return payload.decode()

    def command(self, payload: str) -> str:
        self.send(payload)
        return self.recv()

    def read_gprs(self):
        """Return (r0..r14, pc, cpsr) from the 'g' packet.

        mGBA encodes each register little-endian; the PC is already adjusted to the
        address of the instruction that is about to retire (mGBA's ``_readPC``).
        """
        raw = self.command("g")
        if len(raw) < 136:
            raise RuntimeError("short 'g' reply: %r" % raw)
        groups = [struct.unpack("<I", bytes.fromhex(raw[i:i + 8]))[0]
                  for i in range(0, 136, 8)]
        return groups

    def read_memory(self, addr: int, length: int) -> bytes:
        out = b""
        while length > 0:
            chunk = min(length, 512)
            raw = self.command("m%x,%x" % (addr, chunk))
            out += bytes.fromhex(raw)
            addr += chunk
            length -= chunk
        return out

    def step(self):
        self.command("s")

    def arm_breakpoint(self, addr: int, kind: int = 1):
        # kind 0/1 = hardware/software execution breakpoint
        self.command("Z%d,%x,4" % (kind, addr))

    def arm_watchpoint(self, addr: int, length: int = 4):
        # Z2 = write watchpoint. mGBA ignores the length field and watches the
        # single byte at ``addr`` (``maxAddress = address + 1``); the field is
        # kept for GDB RSP compatibility.
        self.command("Z2,%x,%d" % (addr, length))

    def continue_(self):
        self.send("c")


def format_line(regs) -> str:
    pc = regs[15]
    cpsr = regs[16]
    mode = cpsr & 0x1F
    i = 1 if (cpsr & 0x80) else 0
    t = 1 if (cpsr & 0x20) else 0
    return LINE_FMT % (pc, regs[0], regs[1], regs[2], regs[3], regs[4], regs[5],
                       regs[6], regs[7], regs[8], regs[9], regs[10], regs[12],
                       regs[14], regs[13], mode, i, t)


def connect_stub(host, port, deadline, timeout):
    """Retry until the stub accepts, and return that one live socket.

    The client must keep the first successful connection: mGBA's stub serves a
    single client and shuts the stub down when it disconnects, so probing with a
    throwaway connect would end the session.
    """
    last = None
    while time.time() < deadline:
        try:
            sock = socket.create_connection((host, port), timeout=timeout)
            return RSP(sock, timeout=timeout)
        except OSError as exc:
            last = exc
            time.sleep(0.2)
    raise RuntimeError("GDB stub did not accept on %s:%d (%s)" % (host, port, last))


def launch_emulator(project_root, mgba, rom, port):
    # mGBA's -g/--gdb takes no port argument (mgba/src/feature/commandline.c:44,
    # no_argument) — the stub always binds 2345. Refuse a non-default request loudly
    # instead of silently binding the caller to the wrong port (silent-wait failure).
    if port != 2345:
        raise ValueError(
            "mGBA's GDB stub only binds port 2345 (the -g flag takes no port argument); "
            "refusing --port %d — use the default or pass --no-launch with your own "
            "stub instance" % port)
    env = dict(os.environ)
    env["SDL_VIDEODRIVER"] = "offscreen"
    env["SDL_AUDIODRIVER"] = "dummy"
    libdir = os.path.join(project_root, "mgba", "build")
    env["LD_LIBRARY_PATH"] = "%s:%s:%s" % (
        libdir, os.path.join(libdir, "sdl"), env.get("LD_LIBRARY_PATH", ""))
    # mGBA never exits on its own; the client drives and terminates it.
    proc = subprocess.Popen([mgba, "-g", rom], env=env, cwd=project_root,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    return proc


def run(args):
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    mgba = args.mgba or os.path.join(project_root, "mgba", "build", "sdl", "mgba")
    rom = args.rom
    if not os.path.isabs(rom):
        rom = os.path.join(project_root, rom)

    proc = None
    try:
        if not args.no_launch:
            if not os.path.exists(mgba):
                print("ERROR: mGBA binary not found at %s" % mgba, file=sys.stderr)
                return 2
            proc = launch_emulator(project_root, mgba, rom, args.port)
        try:
            rsp = connect_stub("127.0.0.1", args.port, time.time() + 10, args.timeout)
        except RuntimeError as exc:
            print("ERROR: %s" % exc, file=sys.stderr)
            return 2
        print(rsp.command("?"), flush=True)  # stop reason

        if args.watch_addr is not None:
            rsp.arm_watchpoint(args.watch_addr, args.watch_len)
            hits = args.watch_count or 1
            for hit in range(1, hits + 1):
                rsp.continue_()
                try:
                    stop = rsp.recv()
                except (socket.timeout, TimeoutError):
                    print("watchpoint 0x%08X NOT hit within %.0fs (hit %d/%d)" %
                          (args.watch_addr, args.timeout, hit, hits), file=sys.stderr)
                    return 1
                regs = rsp.read_gprs()
                print("watch hit %d/%d: stop: %s PC=0x%08X" %
                      (hit, hits, stop, regs[15]), flush=True)
                print("R0=0x%08X R1=0x%08X R2=0x%08X R3=0x%08X" % (regs[0], regs[1], regs[2], regs[3]), flush=True)
                print("R4=0x%08X R5=0x%08X R6=0x%08X R7=0x%08X" % (regs[4], regs[5], regs[6], regs[7]), flush=True)
                print("R8=0x%08X R9=0x%08X R10=0x%08X R11=0x%08X" % (regs[8], regs[9], regs[10], regs[11]), flush=True)
                print("R12=0x%08X SP=0x%08X LR=0x%08X PC=0x%08X" % (regs[12], regs[13], regs[14], regs[15]), flush=True)
                cpsr = regs[16]
                n = 1 if (cpsr & 0x80000000) else 0
                z = 1 if (cpsr & 0x40000000) else 0
                c = 1 if (cpsr & 0x20000000) else 0
                v = 1 if (cpsr & 0x10000000) else 0
                print("CPSR=0x%08X N=%d Z=%d C=%d V=%d" % (cpsr, n, z, c, v), flush=True)
                if args.peek is not None:
                    for addr in args.peek:
                        val = rsp.read_memory(addr, args.peek_len)
                        print("byte@0x%08X = 0x%s" % (addr, val.hex()), flush=True)
            return 0

        if args.break_addr is not None:
            rsp.arm_breakpoint(args.break_addr)
            # Hit the breakpoint N times (default: 1)
            hit_count = args.break_count or 1
            for hit in range(1, hit_count + 1):
                rsp.continue_()
                try:
                    stop = rsp.recv()
                except (socket.timeout, TimeoutError):
                    print("NOT reached 0x%08X within %.0fs (hit %d)" %
                          (args.break_addr, args.timeout, hit), file=sys.stderr)
                    return 1
                regs = rsp.read_gprs()
                if hit < hit_count:
                    print("hit %d/%d: stop: %s PC=0x%08X" % (hit, hit_count, stop, regs[15]), flush=True)
                else:
                    print("hit %d/%d: stop: %s PC=0x%08X" % (hit, hit_count, stop, regs[15]), flush=True)
                    # Print full register state at final hit
                    print("R0=0x%08X R1=0x%08X R2=0x%08X R3=0x%08X" % (regs[0], regs[1], regs[2], regs[3]), flush=True)
                    print("R4=0x%08X R5=0x%08X R6=0x%08X R7=0x%08X" % (regs[4], regs[5], regs[6], regs[7]), flush=True)
                    print("R8=0x%08X R9=0x%08X R10=0x%08X R11=0x%08X" % (regs[8], regs[9], regs[10], regs[11]), flush=True)
                    print("R12=0x%08X SP=0x%08X LR=0x%08X PC=0x%08X" % (regs[12], regs[13], regs[14], regs[15]), flush=True)
                    cpsr = regs[16]
                    n = 1 if (cpsr & 0x80000000) else 0
                    z = 1 if (cpsr & 0x40000000) else 0
                    c = 1 if (cpsr & 0x20000000) else 0
                    v = 1 if (cpsr & 0x10000000) else 0
                    print("CPSR=0x%08X N=%d Z=%d C=%d V=%d" % (cpsr, n, z, c, v), flush=True)
                    # Step N instructions after final breakpoint hit if requested
                    if args.step_after is not None:
                        print("stepping %d instructions from 0x%08X..." % (args.step_after, regs[15]), flush=True)
                        start_time = time.time()
                        for i in range(args.step_after):
                            rsp.step()
                            if (i + 1) % 10 == 0:
                                elapsed = time.time() - start_time
                                print("  step %d/%d (%.1f steps/s)" % (i + 1, args.step_after, (i + 1) / elapsed if elapsed > 0 else 0), flush=True)
                        regs = rsp.read_gprs()
                        print("after %d steps: PC=0x%08X" % (args.step_after, regs[15]), flush=True)
            
            if args.peek is not None:
                for addr in args.peek:
                    val = rsp.read_memory(addr, args.peek_len)
                    print("byte@0x%08X = 0x%s" % (addr, val.hex()), flush=True)
            return 0

        first = []
        with open(args.out, "w") as f:
            for n in range(args.steps):
                regs = rsp.read_gprs()
                f.write(format_line(regs))
                if n < 5:
                    first.append(regs[15])
                rsp.step()
                if (n + 1) % 500 == 0:
                    f.flush()
        print("wrote %d instructions to %s" % (args.steps, args.out), flush=True)
        print("first PCs: " + " ".join("0x%08X" % p for p in first), flush=True)
        return 0
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rom", required=True, help="Path to the .gba ROM")
    p.add_argument("--out", default="/tmp/mgba_gdb_trace.txt",
                   help="Trace output file (default: /tmp/mgba_gdb_trace.txt)")
    p.add_argument("--steps", type=int, default=1000,
                   help="Max instructions to single-step from reset (default: 1000)")
    p.add_argument("--break", dest="break_addr", type=lambda s: int(s, 0),
                   default=None,
                   help="Run to this address via hardware breakpoint instead of stepping")
    p.add_argument("--watch", dest="watch_addr", type=lambda s: int(s, 0),
                   default=None,
                   help="Arm a write watchpoint (Z2) on this address and report the "
                        "PC/registers at each store (data-write breakpoint)")
    p.add_argument("--watch-count", type=int, default=None,
                   help="With --watch, stop after this many writes (default: 1)")
    p.add_argument("--watch-len", type=int, default=4,
                   help="With --watch, the RSP length field (default: 4; mGBA watches 1 byte)")
    p.add_argument("--break-count", type=int, default=None,
                   help="With --break, stop after hitting this many times (default: 1)")
    p.add_argument("--step-after", type=int, default=None,
                   help="With --break, step N instructions after hitting breakpoint")
    p.add_argument("--peek", action="append", type=lambda s: int(s, 0), default=None,
                   help="With --break, read memory at this address (repeatable)")
    p.add_argument("--peek-len", type=int, default=1,
                   help="Bytes to read per --peek address (default: 1)")
    p.add_argument("--port", type=int, default=2345, help="GDB stub port (default: 2345)")
    p.add_argument("--mgba", default=None, help="Path to the mGBA binary")
    p.add_argument("--timeout", type=float, default=60.0,
                   help="Socket / run-to-break timeout in seconds (default: 60)")
    p.add_argument("--no-launch", action="store_true",
                   help="Connect to an already-running stub (do not launch mGBA)")
    args = p.parse_args()
    sys.exit(run(args))


if __name__ == "__main__":
    main()
