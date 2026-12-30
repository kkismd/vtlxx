"""#1315: final CLI PRG vs independent NMOS6502. Trace data-bus order and check mutations."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU
from probe_compiler import compile_image

image, cli = Path(sys.argv[1]).read_bytes(), sys.argv[2]
decl = 'const end=255;zp word z[127];byte pad[255];word t[256];word dest;'
# z: $02/$81; t: $03ff/$04ff; dest: $05ff/$0600; local one[1]: $0601/$0602.
def build(body):
    source = decl + 'proc p(clobber A){word one[1];' + body + '}entry p;'
    mem = compile_image(image, source.encode('ascii'), 1)
    with TemporaryDirectory() as tmp:
        src, out = Path(tmp)/'test.ugk', Path(tmp)/'test.prg'
        src.write_text(source)
        subprocess.run([cli, 'compile', str(src), '--format', 'prg', '-o', str(out)], check=True)
        prg = out.read_bytes()
    assert len(prg) == 32768 and prg == bytes(mem[0x8000:])
    return prg, int.from_bytes(bytes(mem[0x3f06:0x3f08]), 'little') - 0x8200


class Traced(list):
    def __getitem__(self, i):
        v = super().__getitem__(i)
        if isinstance(i, int) and i < 0x8000 and not 0x100 <= i < 0x200:
            self.log.append(('R', i, v))
        return v

    def __setitem__(self, i, v):
        super().__setitem__(i, v)
        if isinstance(i, int) and not 0x100 <= i < 0x200:
            self.log.append(('W', i, v))


def run(prg, initial, x, y, flags):
    m = Traced([0x97] * 65536)
    m.log = []
    m[:0x800] = initial
    m[0x8000:] = prg
    cpu = MPU(memory=m, pc=0x8100)
    cpu.sp, cpu.a, cpu.x, cpu.y, cpu.p = 255, 0x5e, x, y, flags
    while cpu.pc != 0x8103:
        cpu.step()
        assert cpu.processorCycles < 300
    assert (cpu.x, cpu.y, cpu.sp) == (x, y, 255)
    return m.log, cpu.processorCycles


def changed(prg, old, new):
    a, b = bytes.fromhex(old), bytes.fromhex(new)
    assert prg.count(a, 0x200, 0x7ffa) == 1
    n = prg.index(a, 0x200)
    # Straight-line target only: insert the erroneous instruction in unused PRG
    # capacity, keeping the six vector bytes at their original addresses.
    extra = len(b) - len(a)
    return prg[:n] + b + prg[n+len(a):0x7ffa-extra] + prg[0x7ffa:]


arithmetic, size = build('t[Y]=t[X]+z[Y];z[X]=t[Y]-z[X];dest=t[Y];t[end]=dest;one[0]=dest;')
# Concrete encodings distinguish real ZP,X from absolute,Y and full 16-bit plane carry.
hexcode = ('bdff03 18 790200 99ff03 bdff04 798100 99ff04 '
           'b9ff03 38 f502 9502 b9ff04 f581 9581 '
           'b9ff03 8dff05 b9ff04 8d0006 '
           'adff05 8dfe04 ad0006 8dfe05 adff05 8d0106 ad0006 8d0206 60')
assert arithmetic[0x200:0x200+size] == bytes.fromhex(hexcode)

def check_arithmetic(prg, x, y, carry):
    ram = [(j*73+19) % 256 for j in range(2048)]
    # Deliberately give the first addition a low carry with both entry C values.
    ram[0x3ff+x], ram[0x4ff+x], ram[2+y], ram[129+y] = 0xff,0x6f,1,0x24
    actual, cycles = run(prg, ram, x, y, carry)
    log = []

    def load(addr):
        log.append(('R', addr, ram[addr]))
        return ram[addr]

    def store(addr, value):
        ram[addr] = value
        log.append(('W', addr, value))

    # Evaluate the full mathematical result, then form its per-plane bus oracle.
    def alu(dst, lhs, rhs, sign):
        l = ram[lhs[0]] + 256*ram[lhs[1]]
        r = ram[rhs[0]] + 256*ram[rhs[1]]
        v = (l + sign*r) % 65536
        for n in (0,1):
            load(lhs[n]); load(rhs[n]); store(dst[n], (v >> (8*n)) & 255)

    def copy(dst, src):
        for n in (0,1):
            store(dst[n], load(src[n]))

    def t(i): return (0x3ff+i, 0x4ff+i)
    def z(i): return (2+i,129+i)
    alu(t(y),t(x),z(y),1)
    alu(z(x),t(y),z(x),-1)
    copy((0x5ff,0x600),t(y))
    copy(t(255),(0x5ff,0x600))
    copy((0x601,0x602),(0x5ff,0x600))
    return actual == log, cycles

for x,y in [(0,0),(1,126),(126,0)]:
    for c in [0,1]:
        ok, cycles = check_arithmetic(arithmetic,x,y,c)
        assert ok
    print(f'word data path: {size} B incl RTS, X/Y={x}/{y}: {cycles} cycles incl startup JSR and RTS')
for old,new in [
    ('bdff04798100','bdff03798100'),  # wrong plane
    ('18','38'),                     # low starts with the wrong carry
    ('bdff04798100','bdff0418798100'), # high carry incorrectly reinitialized
    ('8d0006','8d0005'),             # high scalar page carry lost
    ('b9ff0338','bdff0338'),         # uses X instead of Y
    ('bdff04798100','bd0004798100'), # treat the high plane as adjacent to the low
]:
    assert not check_arithmetic(changed(arithmetic,old,new),1,126,1)[0], old

# Different-opcode-size pairs and word operands supplied by either RAM or K.
for expr, left, right in [
    ('t[X]<z[Y]',(0x400,0x500),(4,131)),
    ('z[X]<t[Y]',(3,130),(0x401,0x501)),
    ('z[0]<$8000',(2,129),0x8000),
    ('$8000<t[end]',0x8000,(0x4fe,0x5fe)),
    ('t[X]<dest',(0x400,0x500),(0x5ff,0x600)),
]:
    prg, size = build('if '+expr+'{one[0]=1;}')
    def cmp_case(prg, lv, rv):
        ram = [0x79]*2048
        for addr,v in [(left,lv),(right,rv)]:
            if isinstance(addr,tuple):
                ram[addr[0]],ram[addr[1]] = v & 255,v >> 8
        log = []
        def read(i):
            for addr in [left,right]:
                if isinstance(addr,tuple):
                    log.append(('R',addr[i],ram[addr[i]]))
        read(1)
        if lv >> 8 == rv >> 8:
            read(0)
        if lv < rv:
            log.extend([('W',0x601,1),('W',0x602,0)])
        for c in [0,0xc1]:
            actual,_ = run(prg,ram,1,2,c)
            if actual != log:
                return False
        return True
    for a,b in [(0x7fff,0x8000),(0x8001,0x8000),(0x8000,0x8000),(0x8000,0x7fff)]:
        assert cmp_case(prg,left if isinstance(left,int) else a,right if isinstance(right,int) else b)
    if isinstance(left,tuple) and isinstance(right,tuple):
        skip = prg.index(b'\xd0',0x200,0x200+size)
        assert 4 <= prg[skip+1] <= 6
        always_low = prg[:skip+1] + bytes([0]) + prg[skip+2:]
        assert not cmp_case(always_low,0x7fff,0x8000)
print('All observed data accesses matched; six arithmetic mutations and high-compare skip mutations distinguished.')
