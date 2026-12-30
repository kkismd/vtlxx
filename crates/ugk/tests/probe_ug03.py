"""#1318: run the actual UG03 sample on an NMOS 6502 with synthetic ports.
From crates/ugk: python3 tests/probe_ug03.py compiler.bin path/to/ugk6502
"""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU
from probe_compiler import Ports, compile_image


class WorkMeter(Ports):
    """Distinct shared-work bytes written, not simultaneous live bytes."""
    def __init__(self, image, source):
        self.used = set()
        super().__init__(image, source)

    def __setitem__(self, key, value):
        if isinstance(key, int) and 0x0240 <= key < 0x3f00:
            self.used.add(key)
        super().__setitem__(key, value)


# Hand oracle: ally (228,196), other actors (148,84), (356,84), (660,84).
# |dx|=80,128,432; |dy|=112. Slot 2 wins but slot 4's high byte must be 2.
GAPS = (192, 240, 544)
PORTS = [('W', 0x4016, 1), ('W', 0x4016, 0), ('R', 0x4016, 0xa1),
         ('R', 0x4016, 0xb2), ('W', 0x2007, 2), ('W', 0x2007, 0xc0),
         ('W', 0x2007, 0)]
# start of main, init_actor, measure and slot in this measured product layout
MAIN, INIT, MEASURE, SLOT = 0x832a, 0x8209, 0x826c, 0x8269
CALLS = [MAIN, INIT, INIT, INIT, MEASURE, SLOT, MEASURE, MEASURE]


class Target(list):
    def __init__(self, prg, paint):
        super().__init__([paint] * 65536)
        self[0x8000:] = prg
        self.events = []
        self.reads = iter((0xa1, 0xb2))

    def __getitem__(self, key):
        if isinstance(key, int) and 0x2000 <= key < 0x4020:
            value = next(self.reads) if key == 0x4016 else 0xff
            self.events.append(('R', key, value))
            return value
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        if isinstance(key, int):
            if 0x2000 <= key < 0x4020:
                self.events.append(('W', key, value))
                return
            # Only declared RAM and six JSR stack bytes are writable here.
            assert key in (2, 3) or 0x1fa <= key < 0x200 or 0x300 <= key < 0x31c, hex(key)
        super().__setitem__(key, value)


def run(prg, paint):
    b = Target(prg, paint)
    cpu = MPU(memory=b, pc=0x8100)
    cpu.sp, cpu.a, cpu.x, cpu.y = 255, paint, paint, paint
    calls, frames, lowest = [], [], 255
    while cpu.pc != 0x8103:
        pc, sp = cpu.pc, cpu.sp
        opcode = b[pc]
        cpu.step()
        if opcode == 0x20:
            assert cpu.sp == sp - 2
            calls.append(cpu.pc)
            frames.append((pc + 3, sp))
        elif opcode == 0x60:
            assert frames.pop() == (cpu.pc, cpu.sp)
        lowest = min(lowest, cpu.sp)
        assert cpu.processorCycles < 10000
    assert not frames and lowest == 0xf9 and cpu.sp == 0xff
    assert bytes(b[0x8000:]) == prg and b[:2] == [paint] * 2
    assert b[0x200:0x300] == [paint] * 256
    return b, (cpu.a, cpu.x, cpu.y), calls, cpu.processorCycles


def distances(b):
    return tuple(lo + 256*hi for lo, hi in zip(b[0x309:0x30c], b[0x30c:0x30f]))


def verify(result):
    b, regs, calls, cycles = result
    assert calls == CALLS
    assert tuple(b[0x300:0x309]) == (148, 100, 148, 0, 1, 2, 84, 84, 84)
    assert distances(b) == GAPS and b[2:4] == [0xc0, 0]
    assert b[0x30f:0x313] == [1, 2, 3, 2]  # visits and chosen slot
    # init_actor.tmp still holds 660, not the other procedure's tmp=544.
    assert b[0x313:0x31c] == [148, 2, 32, 2, 148, 2, 84, 112, 3]
    assert b.events == PORTS and regs == (0, 0xb2, 2)
    return cycles


def altered(prg, before, after):
    old, new = bytes.fromhex(before), bytes.fromhex(after)
    assert len(old) == len(new) and prg[0x209:0x378].count(old) == 1
    at = prg.index(old, 0x209, 0x378)
    return prg[:at] + new + prg[at+len(old):]


def reject(prg):
    result = run(prg, 0xa5)
    try:
        verify(result)
    except AssertionError:
        return result
    raise AssertionError("the product oracle accepted an altered PRG")


def main():
    source = Path('examples/ug03.ugk')
    image, cli = Path(sys.argv[1]).read_bytes(), sys.argv[2]
    with TemporaryDirectory() as tmp:
        out = Path(tmp) / 'ug03.prg'
        subprocess.run([cli, 'compile', str(source), '--format', 'prg', '-o', str(out)], check=True)
        prg = out.read_bytes()
    m = compile_image(image, source.read_bytes(), 1, WorkMeter)
    assert len(prg) == 32768 and prg == bytes(m[0x8000:])
    assert m[0x3f06:0x3f0a] == [0x78, 0x83, 0x2a, 0x83]  # exclusive end, entry
    assert prg[0x200:0x209] == bytes((148, 100, 148, 0, 1, 2, 84, 84, 84))
    for paint in (0xa5, 0x5a):
        cycles = verify(run(prg, paint))
        print(f'paint=${paint:02X}: distances={GAPS}, slot=2, 7 port accesses, '
              f'min SP=$F9, startup JSR through entry RTS {cycles} cycles')
    print(f'compiler: {len(m.used)} distinct shared-work bytes written; '
          'target: 9 ROM data B + 367 procedure B, user RAM 28 B + ZP 2 B')

    # Same-size mutations on copies of the real PRG. Check the *specific*
    # wrong observation even when the chosen actor or final X happens to agree.
    low_only = altered(prg, 'c503 d005 ad1503 c502', 'c503 eaea ad1503 c502')
    b, *_ = reject(low_only)
    assert b[0x312] == 4 and distances(b) == GAPS

    no_carry = altered(prg, 'ad1603 6900 8d1603', 'ad1603 eaea 8d1603')
    b, *_ = reject(no_carry)
    assert b[0x312] == 2 and distances(b) == (192, 240, 288)

    lost_read = altered(prg, 'ae1640 ae1640', 'eaeaea ae1640')
    b, regs, *_ = reject(lost_read)
    assert b[0x312] == 2 and b.events == PORTS[:3] + PORTS[4:] and regs[1] == 0xa1
    print('Three altered PRGs distinguished: byte-only comparison, lost carry, lost MMIO read.')


if __name__ == '__main__':
    main()
