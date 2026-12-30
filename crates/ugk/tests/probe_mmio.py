"""#1317: independent NMOS CPU, exact port data accesses for the official PRG.
No PPU/APU controller simulation, DMC, DMA, interrupts or bus-cycle emulation.
"""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU
from probe_compiler import compile_image

image, cli = Path(sys.argv[1]).read_bytes(), sys.argv[2]
decl = ('mmio readwrite joy=$4016;mmio read joy2=$4017;mmio write frame=$4017;'
        'mmio write addr=$2006;mmio readwrite data=$2007;mmio read status=$2002;')
# Ordinary valid dynamic RAM/ROM addresses straddle pages. In each case the
# intermediate uncorrected-high address remains in the base RAM/PRG page.
mem = ('zp byte z[4];byte gap[255];byte m[4];oam o;'
       'rom pad="' + 'a'*255 + '";rom tbl={175,93,38,206};')
body = ('joy=1;joy=0;X=joy;Y=joy;z[X]=joy;m[Y]=joy;'
        'using A{A=joy;A=joy;frame=A;A=joy;A=joy;}'
        'addr=36;addr=189;data=z[X];data=m[Y];data=tbl[Y];'
        'o[Y]=status;data=o[Y];data=z[3];data=m[1];data=tbl[0];'
        'frame=X;frame=Y;using A{A=joy2;frame=A;}')
source = f'{decl}{mem}proc p(clobber A,X,Y){{{body}}}entry p;'
expected_code = bytes.fromhex(
    'a901 8d1640 a900 8d1640 ae1640 ac1640 ad1640 9502 ad1640 99ff03 '
    'ad1640 ad1640 8d1740 ad1640 ad1640 '
    'a924 8d0620 a9bd 8d0620 b502 8d0720 b9ff03 8d0720 b9ff82 8d0720 '
    'ad0220 990002 b90002 8d0720 a505 8d0720 ad0004 8d0720 adff82 8d0720 '
    '8e1740 8c1740 ad1740 8d1740 60')
entry = 0x8303
with TemporaryDirectory() as tmp:
    src, out = Path(tmp)/'io.ugk', Path(tmp)/'io.prg'
    src.write_text(source)
    subprocess.run([cli, 'compile', str(src), '--format', 'prg', '-o', str(out)], check=True)
    product = out.read_bytes()
compiler = compile_image(image, source.encode('ascii'), 1)
assert len(product) == 32768 and product == bytes(compiler[0x8000:])
assert product[entry-0x8000:entry-0x8000+len(expected_code)] == expected_code
assert compiler[0x3f06:0x3f0a] == list((entry+len(expected_code)).to_bytes(2,'little')
                                        + entry.to_bytes(2,'little'))

class Ports(list):
    """Independent read oracle and write log, deliberately not a port value store."""
    def __getitem__(self, key):
        if isinstance(key, int) and 0x2000 <= key <= 0x401f:
            pos = self.read_counts.get(key, 0)
            self.read_counts[key] = pos+1
            seq = self.inputs.get(key, ())
            value = seq[pos] if pos < len(seq) else 0x77
            self.events.append(('R', key, value))
            return value
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        if isinstance(key, int):
            if 0x2000 <= key <= 0x401f:
                self.events.append(('W', key, value))
                return
            if not 0x100 <= key < 0x200:
                self.ram_writes.append((key,value))
        super().__setitem__(key,value)

def run(prg, x, y):
    b = Ports([0x5c]*65536)
    b[0x8000:] = prg
    b.events, b.ram_writes, b.read_counts = [], [], {}
    b.inputs = {0x4016:(x,y,0x43,0xa8,0x29,0x8e,0x91,0x4b),0x4017:(0x93,),0x2002:(0x83,)}
    cpu = MPU(memory=b,pc=0x8100)
    cpu.sp,cpu.a,cpu.x,cpu.y = 255,0xf3,2,1
    while cpu.pc != 0x8103:
        cpu.step()
        assert cpu.processorCycles < 500
    assert cpu.sp == 255
    return (b.events,b.ram_writes,(cpu.a,cpu.x,cpu.y)),cpu.processorCycles

def oracle(x, y):
    J,F,S,A,D = 0x4016,0x4017,0x2002,0x2006,0x2007
    events=[('W',J,1),('W',J,0)]
    events += [('R',J,v) for v in (x,y,0x43,0xa8,0x29,0x8e)]
    events += [('W',F,0x8e),('R',J,0x91),('R',J,0x4b),('W',A,36),('W',A,189)]
    events += [('W',D,v) for v in (0x43,0xa8,(175,93,38,206)[y])]
    events += [('R',S,0x83)]
    events += [('W',D,v) for v in (0x83,0x43 if x==3 else 0x5c,
                                      0xa8 if y==1 else 0x5c,175)]
    events += [('W',F,x),('W',F,y),('R',F,0x93),('W',F,0x93)]
    return events,[(2+x,0x43),(0x3ff+y,0xa8),(0x200+y,0x83)],(0x93,x,y)

for x,y in [(0,0),(1,2),(3,1)]:
    observed, cycles = run(product,x,y)
    assert observed == oracle(x,y)
    print(f'X/Y={x}/{y}, {len(expected_code)} procedure B, '
          f'{len(observed[0])} port accesses, startup JSR through final RTS {cycles} cycles.')

# Exercise the oracle on altered machine code, without the opcode assertion.
# Lost overwritten read; swapped latch writes; duplicated read instead of store;
# wrong direction; port RMW; indexed port; ordinary page-cross load lost its index.
for old,new in [
    ('ad1640ad1640','ad0003ad1640'),
    ('a9248d0620a9bd','a9bd8d0620a924'),
    ('8d1740ad1640','ad1640ad1640'),('ad17408d1740','8d17408d1740'),
    ('ad0220','ee0220'),('ad0220','bd0220'),('b9ff82','adff82'),
]:
    old,new=bytes.fromhex(old),bytes.fromhex(new)
    at=product.index(old,entry-0x8000)
    mutant=bytearray(product)
    mutant[at:at+len(old)] = new
    assert run(mutant,1,2)[0] != oracle(1,2), old.hex()
print('Seven mutated PRGs distinguished by the ordered bus/value/register oracle.')
