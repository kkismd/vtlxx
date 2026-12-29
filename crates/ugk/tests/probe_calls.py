"""Optional independent compiler/target measurements (#1309/#1311); see README."""

from pathlib import Path
import sys
from py65.devices.mpu6502 import MPU


class Ports(list):
    def __init__(self, image, source):
        super().__init__([0] * 65536)
        self[0x4000:0x4000 + len(image)] = image
        self[0x3F00:0x3F02] = len(source).to_bytes(2, 'little')
        self.source = iter(source)

    def __getitem__(self, addr):
        if addr == 0x3F02:
            return next(self.source)
        return super().__getitem__(addr)


def compile_image(image, source, status):
    mem = Ports(image, source)
    cpu = MPU(memory=mem, pc=0x4000)
    low = 255
    while not mem[0x3F03]:
        cpu.step()
        low = min(low, cpu.sp)
        assert cpu.processorCycles < 100_000_000
    assert mem[0x3F03] == status
    print(f'{len(source)} source B: status={status:02x}, compiler cycles={cpu.processorCycles}, '
          f'min SP=${low:02X} ({255-low} B)')
    return mem


image = Path(sys.argv[1]).read_bytes()
compile_image(image, Path('examples/ug02.ugk').read_bytes(), 1)
# Direct call has no input shuffles. Verify the saved input order itself,
# used by limited call assignments.
mem = compile_image(image, b'proc xy(in X,Y;out X;clobber A,Y){}'
                    b'proc yx(in Y,X;out X;clobber A,Y){using X{call xy;}}'
                    b'proc s(clobber A,X,Y){using X{call yx;}}entry s;', 1)
record = 0x0240
for name, args, result, clobber, depth in [(b'xy', 6, 2, 5, 0),
                                            (b'yx', 0x86, 2, 5, 1),
                                            (b's', 0, 0, 7, 2)]:
    n = mem[record]
    assert bytes(mem[record + 4:record + 4 + n]) == name
    record += 4 + n
    assert mem[record:record+4] == [args, result, clobber, depth]
    record += 4
compile_image(image, b'proc pre(){}proc s(in X;out A){}entry pre;', 4)
compile_image(image, b'byte mm;proc p(){' + b'using Y{' * 5177 +
              b'while X<mm{' + b'}' * 5179 + b'entry p;', 1)

# #1311: independently run the actual output of the product CLI. Inputs and
# intermediates differ, the callee overwrites the old destination, and writes
# to the shared slot are observed (not just its final value).
if len(sys.argv) > 2:
    import subprocess
    from tempfile import TemporaryDirectory

    source = (b'byte n;const k=$d2;proc decoy(out X){X--;}'
              b'proc f(in Y,X;out Y){n=X;Y--;}'
              b'proc p(clobber X,Y){using X,Y{n=f(n,k);}}entry p;')
    mem = compile_image(image, source, 1)
    compile_image(image, source.replace(b'f(n,k)', b'f(Y,Y)'), 4)
    with TemporaryDirectory() as work:
        path = Path(work)
        (path/'src.ugk').write_bytes(source)
        subprocess.run([sys.argv[2], 'compile', str(path/'src.ugk'), '--format',
                        'prg', '-o', str(path/'out.prg')], check=True)
        prg = (path/'out.prg').read_bytes()
    assert prg == bytes(mem[0x8000:])

    class Target(list):
        def __setitem__(self, addr, value):
            if addr == 0x300:
                self.writes.append(value)
            super().__setitem__(addr, value)

    def target(code):
        ram = Target([0]*65536)
        ram[0x8000:] = code
        ram.writes = []
        ram[0x300] = 0x73
        ram.writes.clear()
        cpu = MPU(memory=ram, pc=0x8100)
        cpu.sp, cpu.a, cpu.x, cpu.y = 255, 0x9a, 0x42, 0x92
        low = 255
        for _ in range(40):
            cpu.step()
            low = min(low, cpu.sp)
            if cpu.pc == 0x8103:
                break
        assert cpu.pc == 0x8103 and cpu.sp == 255
        return (ram.writes, cpu.a, cpu.x, cpu.y, low, cpu.processorCycles)

    # 2 B decoy, 5 B f (STX n; DEY; RTS), then 12 B p (including its RTS).
    head = 0x207
    caller = bytes.fromhex('ac0003 a2d2 200282 8c0003 60')
    assert prg[head:head+len(caller)] == caller
    outcome = target(prg)
    print('target writes/A/X/Y/minSP/cycles (including startup JSR, main RTS):', outcome)
    assert outcome == ([0xd2, 0x72], 0x9a, 0xd2, 0x72, 251, 40)
    for wrong in [ # wrong actual-register order; pre-store; wrong JSR target
        'ae0003 a0d2 200282 8c0003 60', 'ac0003 a2d2 8c0003 200282 60',
        'ac0003 a2d2 200082 8c0003 60'
    ]:
        copy = bytearray(prg)
        copy[head:head+len(caller)] = bytes.fromhex(wrong)
        assert target(copy)[:4] != outcome[:4]
