"""#1314: run a real CLI product on a separate NMOS 6502; explicit target data oracle."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU
from probe_compiler import compile_image

image, cli = Path(sys.argv[1]).read_bytes(), sys.argv[2]
# The second table starts at $82ff, so even index 1 carries into the next page.
data = bytes((73 * i + 19) & 255 for i in range(256))
source = ('rom pad="' + 'z'*255 + '";const end=255;rom table={'
          + ','.join(map(str, data)) + '};zp byte z;byte dest;oam o;'
          + 'proc p(clobber A,X,Y){z=table[X];dest=table[end];o[3]=table[Y];'
            'X=table[X];Y=table[Y];o[4]=X;o[5]=Y;}entry p;')
memory = compile_image(image, source.encode('ascii'), 1)
with TemporaryDirectory() as tmp:
    src, out = Path(tmp)/'test.ugk', Path(tmp)/'result.prg'
    src.write_text(source)
    subprocess.run([cli, 'compile', str(src), '--format', 'prg', '-o', str(out)], check=True)
    product = out.read_bytes()
assert len(product) == 32768 and product == bytes(memory[0x8000:])
code = bytes.fromhex('bdff828502 adfe838d0003 b9ff828d0302 bdff82aa b9ff82a8 8e0402 8c0502 60')
entry = 0x83ff
assert product[0x200:0x2ff] == b'z'*255
assert product[0x2ff:0x3ff] == data
assert product[0x3ff:0x3ff+len(code)] == code
assert bytes(memory[0x3f06:0x3f0a]) == (entry+len(code)).to_bytes(2,'little') + entry.to_bytes(2,'little')

class Traced(list):
    def __setitem__(self, i, v):
        super().__setitem__(i, v)
        if isinstance(i, int) and not 0x100 <= i < 0x200:
            self.writes.append((i, v))

def run(prg, x, y):
    mem = Traced([0xcd]*65536)
    mem.writes = []
    mem[0x8000:] = prg
    cpu = MPU(memory=mem, pc=0x8100)
    cpu.sp, cpu.a, cpu.x, cpu.y = 255, 0xa7, x, y
    while cpu.pc != 0x8103:
        cpu.step()
        assert cpu.processorCycles < 300
    assert cpu.sp == 255 and bytes(mem[0x8000:]) == prg
    return mem.writes, (cpu.x,cpu.y), cpu.processorCycles

def expected(x,y):
    return ([(2,data[x]),(0x300,data[255]),(0x203,data[y]),(0x204,data[x]),(0x205,data[y])],
            (data[x],data[y]))

for x,y in [(0,0),(1,255),(255,1)]:
    writes,regs,cycles = run(product,x,y)
    assert (writes,regs) == expected(x,y)
    print(f'old X/Y={x}/{y}: payload 511 B + code {len(code)} B; startup JSR through RTS {cycles} cycles.')

# Corrupt the fixed-address carry, old-index load order, and absolute index choice.
for old,new in [('adfe83','adfe82'),('bdff82aa','aabdff82'),('b9ff828d0302','bdff828d0302')]:
    bad = bytearray(product)
    n = bad.index(bytes.fromhex(old), entry-0x8000)
    bad[n:n+len(old)//2] = bytes.fromhex(new)
    assert run(bad,1,255)[:2] != expected(1,255), old
print('Three corrupted PRGs distinguished; no target ROM writes.')
