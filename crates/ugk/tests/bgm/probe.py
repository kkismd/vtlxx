"""Fast CI regression: product PRG and synthesized NMIs (not PPU/APU simulation)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys

from py65.devices.mpu6502 import MPU
from oracle import demo, fixture, expected
from run import SAMPLE, boundary, validate

HEADER = bytes.fromhex("4e45531a020101080000000000000000")
WAIT = 0x8154  # wait_frame polls the fresh-notification flag here.


class Bus(list):
    def __init__(self, prg):
        super().__init__(bytes(0x8000) + prg)
        self.apu = []

    def __setitem__(self, addr, value):
        super().__setitem__(addr, value)
        if 0x4000 <= addr <= 0x4017:
            self.apu.append(f"{addr:04x}:{value:02x}")


def compile_pair(cli, src, out):
    for fmt in ("prg", "nes"):
        subprocess.run([cli, "compile", src, "--format", fmt, "-o", out / fmt], check=True)
    prg = (out / "prg").read_bytes()
    assert len(prg) == 32768 and (out / "nes").read_bytes() == HEADER + prg + bytes(8192)
    return prg


def reach(cpu, pc, at_least_one=False):
    for i in range(200):
        if cpu.pc == pc and (i or not at_least_one):
            return
        cpu.step()
    raise AssertionError(f"target did not reach ${pc:04x}")


def play(prg, score, ticks, bad_tick=None):
    # Startup after RESET's hardware setup: 2 runtime ZP bytes cleared and SP=$ff.
    bus = Bus(prg)
    cpu = MPU(memory=bus, pc=0x8100)
    cpu.sp = 0xFF
    reach(cpu, WAIT)
    assert bus.apu == ["4000:b0", "4001:08", "4015:01"]
    for tick in range(1, ticks + 1):
        bus.apu.clear()
        cpu.nmi()  # py65 takes the vector from the actual product PRG.
        reach(cpu, WAIT)
        want = expected(score, tick)[1]
        if ",".join(bus.apu) != want:
            assert tick == bad_tick, (tick, bus.apu, want)
            return
        assert bus[1] == 1
        reach(cpu, WAIT, at_least_one=True)  # foreground consumes the notification
        assert bus[1] == 0
    assert bad_tick is None, f"missed negative control at {bad_tick}"


def main():
    cli = Path(sys.argv[1]).resolve()
    with TemporaryDirectory() as tmp:
        out = Path(tmp)
        validate(SAMPLE.read_text(encoding="utf-8"))
        play(compile_pair(cli, SAMPLE, out), demo, 788)
        src = out / "boundary.ugk"
        src.write_text(boundary(), encoding="utf-8")
        play(compile_pair(cli, src, out), fixture, 922)
        # A legal source that forgets the rest mute; it first differs at tick 37.
        old = "    volume = $b0;\n    if Y != $ff {"
        text = SAMPLE.read_text(encoding="utf-8")
        assert text.count(old) == 1
        src.write_text(
            text.replace(old, "    if Y != $ff {\n      volume = $b0;"), encoding="utf-8"
        )
        play(compile_pair(cli, src, out), demo, 37, bad_tick=37)
    print("Pulse 1: 788 demo + 922 boundary NMIs passed; missing rest mute detected at tick 37.")


if __name__ == "__main__":
    main()
