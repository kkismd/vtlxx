"""#1316: independent NMOS execution and data accesses for official CLI PRGs.
Usage: python3 tests/probe_widths.py compiler.bin path/to/ugk6502
"""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU
from probe_compiler import compile_image

image, cli = Path(sys.argv[1]).read_bytes(), sys.argv[2]
decl = ('const last=255;const literal=$12ab;const four=4;'
        'zp word z;byte pad[255];word w;byte a[8];oam sprites;rom pal={13,84,231,7};')
# z=$02/$03, w=$03ff/$0400, a=$0401, sprites=$0200, ROM payload=$8200.
Z, W, A, OAM, ROM = 2, 0x3ff, 0x401, 0x200, 0x8200
X, Y = 1, 2
builds = 0
runs = 0


def build(stmt, contract='clobber A,X,Y'):
    global builds
    source = f'{decl}proc p({contract}){{{stmt}}}entry p;'
    with TemporaryDirectory() as tmp:
        src, out = Path(tmp)/'widths.ugk', Path(tmp)/'widths.prg'
        src.write_text(source)
        subprocess.run([cli, 'compile', str(src), '--format', 'prg', '-o', str(out)], check=True)
        p = out.read_bytes()
    assert len(p) == 32768 and p[0x200:0x204] == bytes((13,84,231,7))
    builds += 1
    return source, p


class Bus(list):
    # Architectural data accesses, not cycle-exact NMOS RMW dummy writes.
    def __getitem__(self, key):
        val = super().__getitem__(key)
        if isinstance(key, int) and (key < 0x100 or 0x200 <= key < 0x800 or ROM <= key < ROM+4):
            self.log.append(('R', key, val))
        return val

    def __setitem__(self, key, val):
        super().__setitem__(key, val)
        if isinstance(key, int) and not 0x100 <= key < 0x200:
            self.log.append(('W', key, val))


def execute(prg, values, carry):
    global runs
    m = Bus([0x57]*65536)
    m.log = []
    m[0x8000:] = prg
    for k, v in values.items():
        m[k] = v
    m.log.clear()
    cpu = MPU(memory=m, pc=0x8100)
    cpu.sp, cpu.a, cpu.x, cpu.y, cpu.p = 255, 0x6b, X, Y, carry
    while cpu.pc != 0x8103:
        cpu.step()
        assert cpu.processorCycles < 500
    assert cpu.sp == 255
    runs += 1
    return m.log, (cpu.a,cpu.x,cpu.y), cpu.processorCycles


def R(addr,val): return ('R',addr,val)
def Wrt(addr,val): return ('W',addr,val)


# Nil source address = immediate or register (no target memory read).
for operand, addr, value in [
    ('0',None,0), ('last',None,255), ('X',None,X), ('Y',None,Y),
    ('a[1]',A+1,188), ('a[Y]',A+Y,177), ('sprites[3]',OAM+3,144),
    ('sprites[X]',OAM+X,199), ('pal[2]',ROM+2,231), ('pal[Y]',ROM+Y,231)
]:
    _, p = build(f'w=widen({operand});')
    initial = {W:255,W+1:0x98}
    if addr is not None and addr < ROM: initial[addr] = value
    log, regs, _ = execute(p, initial, 1)
    assert log == ([R(addr,value)] if addr is not None else []) + [Wrt(W,value),Wrt(W+1,0)]
    assert regs[1:] == (X,Y)

for fun, offset, val in [('lo',0,0xab), ('hi',1,0x12)]:
    for src, exp in [('w',val), ('literal',val), ('0',0), ('65535',255)]:
        for dst, reg in [('X',1), ('Y',2), ('A',0), ('a[X]',None), ('sprites[Y]',None)]:
            stmt = f'{dst}={fun}({src});'
            if dst == 'A': stmt = 'using A{'+stmt+'}'
            _, p = build(stmt, 'clobber '+('A' if reg is None else dst))
            start = {W:0xab,W+1:0x12}
            log, regs, _ = execute(p,start,0)
            oracle = [R(W+offset,val)] if src=='w' else []
            ref = [0x6b,X,Y]
            if reg is None:
                oracle.append(Wrt(A+X if dst=='a[X]' else OAM+Y, exp))
                assert regs[1:] == (X,Y)
            else:
                ref[reg] = exp
                assert list(regs) == ref
            assert log == oracle
            if (fun,src,dst)==('hi','w','X'):
                # Same legal LDX absolute, substitute the other byte.
                wrong = p.replace(bytes.fromhex('ae0004'),bytes.fromhex('aeff03'),1)
                assert execute(wrong,start,0)[:2] != (oracle,regs)

def operand_info(name,n):
    # value / optional low address / optional high address
    return {
        'w': (n,W,W+1), 'z': (n,Z,Z+1),
        'X':(X,None,None),'Y':(Y,None,None),
        'pal[X]':(84,ROM+X,None),'a[Y]':(216,A+Y,None),
        '1':(1,None,None),'last':(255,None,None),
    }[name]


def add_oracle(left,right,n,dest):
    l,lo,lh = operand_info(left,n)
    r,ro,rh = operand_info(right,n)
    s = (l+r) & 65535
    return (([R(lo,l & 255)] if lo is not None else [])
            + ([R(ro,r & 255)] if ro is not None else [])
            + [Wrt(dest,s & 255)]
            + ([R(lh,l >> 8)] if lh is not None else [])
            + ([R(rh,r >> 8)] if rh is not None else [])
            + [Wrt(dest+1,s >> 8)])


for left,right,dest in [('last','last','w'),('w','a[Y]','w'),('a[Y]','w','w'),
                         ('pal[X]','a[Y]','z'),('z','1','z'),('1','z','w'),
                         ('X','w','w'),('Y','pal[X]','w')]:
    _, p = build(f'{dest}={left}<+>{right};')
    for n in [760,0xff,0xffff]:
        initial = {W:n & 255,W+1:n >> 8,Z:n & 255,Z+1:n >> 8,A+Y:216}
        oracle = add_oracle(left,right,n,W if dest=='w' else Z)
        for c in [0,1]:
            log,regs,_ = execute(p,initial,c)
            assert log == oracle and regs[1:] == (X,Y), (left,right,n,log)
        if (left,right,n)==('w','a[Y]',0xff):
            off = p.index(bytes.fromhex('ad000469008d0004'))
            # Same layout/lookahead: replace ADC #0 with CLC;NOP, losing low carry.
            bad = p[:off+3] + bytes.fromhex('18ea') + p[off+5:]
            assert execute(bad,initial,1)[0] != oracle
            # ADC abs,Y re-reads the rhs byte instead of ADC #0.
            bad = p[:off+3] + bytes.fromhex('790104') + p[off+5:0x7ff9] + p[0x7ffa:]
            assert execute(bad,initial,0)[0] != oracle

def shift_oracle(n,count,left,src,dst):
    log = []
    if src != dst:
        for i,v in [(0,n & 255),(1,n >> 8)]:
            log.extend([R(src+i,v),Wrt(dst+i,v)])
    for _ in range(count):
        old = n
        n = ((n << 1) if left else (n >> 1)) & 65535
        for i in ([0,1] if left else [1,0]):
            log.extend([R(dst+i,(old >> (8*i)) & 255),Wrt(dst+i,(n >> (8*i)) & 255)])
    return log


for left in [False,True]:
    for count in [1,4,8,15]:
        for src,dst in [('z','z'),('w','w'),('z','w'),('w','z')]:
            expr = f'{dst}={src}{"<<" if left else ">>"}{"four" if count==4 else count};'
            source,p = build(expr)
            sa,da = {'z':Z,'w':W}[src], {'z':Z,'w':W}[dst]
            for n in [0,0xff,0x100,0x8001,0xffff]:
                initial = {sa:n&255,sa+1:n>>8}
                oracle = shift_oracle(n,count,left,sa,da)
                for c in [0,1]:
                    log,regs,cycles = execute(p,initial,c)
                    assert log == oracle and regs[1:] == (X,Y), (expr,n,log)
            if count==4 and src==dst=='z' and not left:
                # Record real compiler high-water mark and final code in the same layout.
                m = compile_image(image,source.encode(),1)
                assert bytes(m[0x8000:]) == p
                end = int.from_bytes(bytes(m[0x3f06:0x3f08]), 'little')
                size = end - 0x8204
                assert size==17 and cycles==52
                print(f'{expr}: {size} B incl RTS; {cycles} cycles incl JSR/RTS')
            if count==1 and src==dst:
                pat = (bytes.fromhex('46 03 66 02') if not left else bytes.fromhex('06 02 26 03')) if dst=='z' else (
                    bytes.fromhex('4e 00 04 6e ff 03') if not left else bytes.fromhex('0e ff 03 2e 00 04'))
                assert p[0x204:0x205+len(pat)] == pat+b'\x60'
                k = len(pat)//2
                swapped = p[:0x204]+pat[k:]+pat[:k]+p[0x204+len(pat):]
                initial = {sa:1,sa+1:0x81}
                expected = shift_oracle(0x8101,1,left,sa,da)
                assert execute(swapped,initial,1)[0] != expected
                # A redundant self-copy can preserve the result, but not the access trace.
                copy = (bytes.fromhex('a5028502a5038503') if dst=='z'
                        else bytes.fromhex('adff038dff03ad00048d0004'))
                redundant = p[:0x204]+copy+p[0x204:0x7ffa-len(copy)]+p[0x7ffa:]
                assert execute(redundant,initial,0)[0] != expected

# Same source and CLI output, independently run both the compiler image and
# the resulting target. Sizes here include the procedure RTS but not table data.
for stmt in ['w=widen(pal[Y]);','X=hi(w);','w=a[Y]<+>w;','w=w<+>a[Y];','w=z>>four;']:
    src,p = build(stmt)
    state = compile_image(image,src.encode(),1)
    assert bytes(state[0x8000:]) == p
    end = int.from_bytes(bytes(state[0x3f06:0x3f08]), 'little')
    _,_,cy = execute(p,{W:248,W+1:2,A+Y:216},1)
    print(f'{stmt}: {end-0x8204} B incl RTS, {cy} cycles incl JSR/RTS')
print(f'{builds} official CLI PRGs; {runs} independent NMOS executions including negative controls.')
