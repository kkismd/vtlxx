"""Test the official CLI images on py65; synthesize VBlank and controller only."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU
from oracle import effect_at, music_at, score

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "examples/switchback/switchback.ugk"
WAIT, HALT = 0x8154, 0x811a  # runtime.s fresh flag loop and stopped loop
STRIKES = (32, 1534, 1604)
STOP = [(0x4010, 0), (0x4015, 0), (0x4017, 0x40)]
BOOT = [(0x4017, 0x40), (0x4010, 0), (0x4015, 0), (0x4000, 0x30),
        (0x4004, 0x30), (0x400c, 0x30), (0x4008, 0x80), (0x4001, 8),
        (0x4005, 8), (0x4015, 15), (0x400f, 8)]


class Bus(list):
    def __init__(self, prg):
        super().__init__(bytes(32768) + prg)
        self.writes = []
        self.pad = self.shift = 0

    def __getitem__(self, addr):
        if addr == 0x2002:
            return 0x80  # RESET's VBlank observations; this probe is not a PPU.
        if addr == 0x4016:
            bit = self.shift & 1
            self.shift >>= 1
            return bit
        return super().__getitem__(addr)

    def __setitem__(self, addr, value):
        if addr == 0x4016:
            if value == 1:
                self.shift = self.pad
        elif 0x4000 <= addr <= 0x4017:
            self.writes.append((addr, value))
        super().__setitem__(addr, value)


def reach(cpu, addr, advance=False):
    for i in range(500):
        if cpu.pc == addr and (not advance or i):
            return
        cpu.step()
    raise AssertionError(f"failed to reach ${addr:04x} from ${cpu.pc:04x}")


def boot(cpu):
    cpu.reset()  # PC=None at construction selects the product RESET vector
    cpu.memory.writes.clear()
    reach(cpu, WAIT)
    assert cpu.memory.writes == BOOT


class Mismatch(Exception):
    pass


def check_writes(kind, tick, got, expected):
    if got != expected:
        raise Mismatch(kind, tick, got, expected)


def run(cpu, voices, length, effects=False, stop=False):
    bus = cpu.memory
    entry = bus[0x813b] | bus[0x813c] << 8
    boot_addr = bus[0x8101] | bus[0x8102] << 8
    assert bus[boot_addr - 1] == 0x60 and bus[0x814e] == 0x40  # RTS and RTI, inclusive
    costs = []
    for tick in range(1, length + 1):
        start = stop and tick == length
        button = effects and (32 <= tick <= 41 or 1534 <= tick <= 1540 or tick == 1604)
        bus.pad = int(button) | (8 if start else 0)
        bus.writes.clear()
        cpu.nmi()
        vector_cycle = cpu.processorCycles
        reach(cpu, entry)
        entry_cycle = cpu.processorCycles
        reach(cpu, boot_addr - 1)
        cpu.step()
        tick_cost = cpu.processorCycles - entry_cycle
        reach(cpu, WAIT)
        costs.append((tick_cost, cpu.processorCycles - vector_cycle))
        check_writes("music", tick, bus.writes, music_at(voices, tick))
        bus.writes.clear()
        assert bus[1] == 1
        reach(cpu, HALT if start else WAIT, advance=True)
        check_writes("foreground", tick, bus.writes,
                     effect_at(tick, STRIKES if effects else ()) + (STOP if start else []))
        if start:
            assert bus[0x2000] == 0 and bus[0x4015] == 0
            bus.writes.clear()
            for _ in range(20):
                cpu.step()
            assert cpu.pc == HALT and not bus.writes
        else:
            assert bus[1] == 0
    return costs


def compile_to(cli, src, fmt, out):
    subprocess.run([cli, "compile", src, "--format", fmt, "-o", out], check=True)
    return out.read_bytes()


def main():
    cli = Path(sys.argv[1]).resolve()
    voices = score()
    with TemporaryDirectory() as tmp:
        out = Path(tmp)
        prg = compile_to(cli, SOURCE, "prg", out / "switchback.prg")
        nes = compile_to(cli, SOURCE, "nes", out / "switchback.nes")
        assert sha256(prg).hexdigest() == "247dd143efc0c996b453144c8cad1371ae55efb691627e7789145093b7a03ba5"
        assert sha256(nes).hexdigest() == "b963551e3edd3490908e4ac541f0d885b4190e3734b1c201f77294fdab52d218"
        assert nes == bytes.fromhex("4e45531a020101080000000000000000") + prg + bytes(8192)
        def machine(image):
            cpu = MPU(memory=Bus(image), pc=None)
            # py65 1.2.0 lists DEC abs ($ce) as 3 cycles; NMOS 6502 takes 6.
            # Local copy: do not change py65 globally or alter CPU/bus behavior.
            cpu.cycletime = list(cpu.cycletime)
            assert cpu.cycletime[0xce] in (3, 6)
            cpu.cycletime[0xce] = 6
            boot(cpu)
            return cpu
        silent_pad = run(machine(prg), voices, 3098)
        with_fx = run(machine(prg), voices, 3098, effects=True)
        assert silent_pad == with_fx
        assert [(min(c), max(c)) for c in zip(*with_fx)] == [(109, 371), (193, 455)]
        cpu = machine(prg)
        run(cpu, voices, 55, effects=True, stop=True)
        boot(cpu)  # same RAM, no cold clear; music and SFX state must be reinitialized
        run(cpu, voices, 82)
        (out / "trio-data.ugk").write_bytes(SOURCE.with_name("trio-data.ugk").read_bytes())
        for old, new, kind, tick in (
            ("pw = pspan[X];", "pw = pspan[X]; pw++;", "music", 13),
            ("  pw--;", "  phh = 0;\n  pw--;", "music", 1),
            ("sv = $78; fx = 6;", "sv = $78; fx = 6; channels = $0d;", "foreground", 32),
        ):
            text = SOURCE.read_text()
            assert text.count(old) == 1
            src = out / "negative.ugk"
            src.write_text(text.replace(old, new))
            bad = compile_to(cli, src, "prg", out / "negative.prg")
            try:
                run(machine(bad), voices, tick, effects=True)
            except Mismatch as err:
                assert err.args[:2] == (kind, tick), err
            else:
                raise AssertionError(f"missed {kind} negative at tick {tick}")
    print("Switchback: 6333 normal NMIs; 3 faulty ROMs detected; tick 109–371 / NMI 193–455 cycles.")


if __name__ == "__main__":
    main()
