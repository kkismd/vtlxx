"""Optional independent compiler-side measurements (#1309); see README."""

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
# which the later call-assignment subset will consume.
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
