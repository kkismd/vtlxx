"""#1336: independent NMOS target/NMI observation and compiler terminal checks.

Run from crates/ugk with py65:
    python3 tests/probe_nmi.py compiler.bin /absolute/path/to/ugk6502
An optional third argument is the pre-#1336 compiler.bin for a same-source
comparison on the UG02/03 examples. Synthetic interrupts, not PPU timing proof.
"""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU
from probe_compiler import compile_image

SOURCE = b"""
byte fg_result;
byte irq_result;
proc leaf(out X) {
    byte tmp;
    X=$34;
    tmp=X;
}
nmi proc nleaf(out Y;clobber A,X) {
    byte tmp;
    Y=$72;
    tmp=Y;
    X=$96;
    using A { A=$d1; }
}
nmi proc nmid(clobber A,X,Y) { using Y { irq_result=nleaf(); } }
nmi entry irq(clobber A,X,Y) { call nmid; }
proc worker(clobber A,X,Y) {
    using X { fg_result=leaf(); }
    X=$46;
    Y=$5b;
    using A { A=$93; }
    call wait_frame;
}
proc main(clobber A,X,Y) { call worker; }
entry main;
"""

# Hand-calculated layout (not read back from compiler symbols):
# two globals then one private scalar in each of two different domains.
LEAF, NLEAF, NMID, IRQ, WORKER, MAIN, END = (
    0x8200, 0x8206, 0x8210, 0x8217, 0x821b, 0x822b, 0x822f
)
WRAPPER, IRQ_STOP, RTI, RTS, WAIT = 0x8120, 0x811d, 0x814e, 0x814f, 0x8150
WAIT_SITE = 0x8227
CODE = bytes.fromhex(
    'a234 8e0203 60 '                     # ordinary leaf, tmp=$0302
    'a072 8c0303 a296 a9d1 60 '            # NMI leaf, tmp=$0303
    '200682 8c0103 60 '                   # NMI limited assignment
    '201082 60 '                          # NMI entry returns with RTS
    '200082 8e0003 a246 a05b a993 205081 60 '
    '201b82 60'
)
RUNTIME = bytes.fromhex(
    '202b82 a901 8500 a900 8d0020 8d0120 8d1040 8d1540 a940 8d1740 '
    '4c1a81 4c1d81 '
    '48 a500 d028 8a 48 ba e8e8e8e8e8 bd0001 c980 f017 a901 8500 '
    '98 48 201782 a901 8501 68 a8 68 aa a900 8500 f002 68 aa 68 40 60 '
    'a900 8501 a501 f0fc 60'
)


def at(prg, addr, length):
    return prg[addr - 0x8000:addr - 0x8000 + length]


def word(prg, addr):
    return int.from_bytes(at(prg, addr, 2), 'little')


def product(cli, source, fmt):
    with TemporaryDirectory() as folder:
        src, dest = Path(folder) / 'src.ugk', Path(folder) / 'output'
        src.write_bytes(source)
        subprocess.run([cli, 'compile', str(src), '--format', fmt,
                        '-o', str(dest)], check=True)
        return dest.read_bytes()


def layout(prg, compiler_mem, image):
    assert len(CODE) == END - LEAF and len(RUNTIME) == 89
    assert len(prg) == 32768 and bytes(compiler_mem[0x8000:]) == prg
    assert compiler_mem[0x3f03] == 1
    assert bytes(compiler_mem[0x3f06:0x3f0c]) == bytes.fromhex('2f82 2b82 1782')
    assert at(prg, LEAF, len(CODE)) == CODE
    assert at(prg, 0x8100, len(RUNTIME)) == RUNTIME
    assert word(prg, 0xfffa) == WRAPPER
    assert word(prg, 0xfffc) == 0x8000
    assert word(prg, 0xfffe) == IRQ_STOP
    assert at(prg, 0x8000, 52) == image[-141:-89]
    # Except the two compiler-patched call operands, runtime equals template.
    linked = bytearray(image[-89:])
    linked[1:3] = MAIN.to_bytes(2, 'little')
    linked[0x3b:0x3d] = IRQ.to_bytes(2, 'little')
    assert RUNTIME == linked
    assert not any(at(prg, 0x8034, 0xcc))
    assert not any(at(prg, 0x8159, 0xa7))
    assert not any(at(prg, END, 0xfffa - END))


class Trace(list):
    def __init__(self, prg, paint):
        super().__init__([paint] * 65536)
        self[0x8000:] = prg
        self[:2] = [0, 0]  # RESET contract; begin at startup instead of testing PPU reset.
        self.writes = []

    def __setitem__(self, key, value):
        if isinstance(key, int):
            assert key in (0, 1) or 0x100 <= key < 0x200 or 0x300 <= key < 0x304, hex(key)
            if not 0x100 <= key < 0x200:
                self.writes.append((key, value))
        super().__setitem__(key, value)


def regs(cpu):
    # Distinguish all real processor status bits; py65 synthesizes B/unused on
    # stack push/pull, so compare the architectural value modulo those bits.
    return cpu.a, cpu.x, cpu.y, cpu.p & 0xcf, cpu.pc, cpu.sp


def run(prg, paint=0xa5):
    mem = Trace(prg, paint)
    cpu = MPU(memory=mem, pc=0x8100)
    cpu.a, cpu.x, cpu.y, cpu.sp = 0xc7, 0x11, 0x29, 0xff
    low = cpu.sp

    def step():
        nonlocal low
        cpu.step()
        low = min(low, cpu.sp)
        assert cpu.processorCycles < 5000, 'target did not return'

    def reach(pc):
        for _ in range(100):
            if cpu.pc == pc:
                return
            step()
        raise AssertionError(f'did not reach {pc:04x}')

    reach(WAIT_SITE)
    assert (cpu.a, cpu.x, cpu.y, cpu.sp) == (0x93, 0x46, 0x5b, 0xfb)
    assert mem[0x300:0x304] == [0x34, paint, 0x34, paint]
    # NMI is injected mid-way in a live foreground call; force the carry,
    # decimal and interrupt-disable bits known independently of prior code.
    cpu.p = (cpu.p | 0x05) & ~0x08

    def interrupt(nested):
        nonlocal low
        expected = regs(cpu)
        start = cpu.processorCycles
        before = len(mem.writes)
        assert mem[1] == 0 and mem[0] == 0
        cpu.nmi()
        assert cpu.pc == WRAPPER
        low = min(low, cpu.sp)
        reach(NLEAF)
        assert mem[1] == 0 and mem[0] == 1
        assert cpu.sp == expected[-1] - 12
        if nested:
            # A limited busy-guard observation at the deepest representative
            # call point; this is not the exhaustive #1337 phase proof.
            nested_regs = regs(cpu)
            nested_start = cpu.processorCycles
            cpu.nmi()
            reach(nested_regs[-2])
            assert regs(cpu) == nested_regs
            assert mem[0] == 1 and mem[1] == 0
            nested_cycles = cpu.processorCycles - nested_start
        else:
            nested_cycles = 0
        reach(IRQ + 3)  # body has performed work but not returned to wrapper
        assert mem[0x301] == 0x72 and mem[0x303] == 0x72
        assert mem[1] == 0, 'published before body returned'
        reach(expected[-2])
        assert regs(cpu) == expected, 'foreground registers, status, PC or SP lost'
        assert mem[0] == 0 and mem[1] == 1
        assert mem.writes[before:] == [(0, 1), (0x303, 0x72), (0x301, 0x72),
                                       (1, 1), (0, 0)]
        return cpu.processorCycles - start, nested_cycles

    first = interrupt(True)
    assert mem[0x302] == 0x34 and mem[0x303] == 0x72
    start = cpu.processorCycles
    step()  # foreground JSR runtime wait_frame
    assert cpu.pc == WAIT
    step()  # LDA #0
    step()  # STA frame_ready
    assert cpu.pc == WAIT + 4 and mem[1] == 0, 'stale ready not discarded'
    for _ in range(24):
        step()
    assert cpu.pc == WAIT + 4 and mem[1] == 0, 'wait returned without NMI'
    assert (cpu.x, cpu.y, cpu.sp) == (0x46, 0x5b, 0xf9)
    second = interrupt(False)
    reach(WAIT_SITE + 3)
    wait_cycles = cpu.processorCycles - start
    assert (cpu.a, cpu.x, cpu.y, cpu.sp) == (1, 0x46, 0x5b, 0xfb)
    reach(0x8103)
    assert cpu.sp == 0xff and mem[0x300:0x304] == [0x34, 0x72, 0x34, 0x72]
    assert bytes(mem[0x8000:]) == prg
    # Foreground SP=$fb; NMI+3 live JSRs use 12 B, busy NMI 4 B more.
    assert low == 0xeb
    return first, second, wait_cycles, low


def mutate(prg, addr, replacement):
    data = bytearray(prg)
    off = addr - 0x8000
    data[off:off + len(replacement)] = replacement
    return bytes(data)


def reject(prg):
    try:
        run(prg)
    except AssertionError:
        return
    raise AssertionError('mutated PRG passed independent execution')


def absent_wait(cli, image):
    source = b'proc main(clobber A){call wait_frame;}entry main;'
    prg = product(cli, source, 'prg')
    mem = compile_image(image, source, 1)
    assert bytes(mem[0x3f0a:0x3f0c]) == b'\0\0'
    assert bytes(mem[0x8000:]) == prg
    assert word(prg, 0xfffa) == RTI and word(prg, 0x813b) == RTS
    ram = Trace(prg, 0x5a)
    ram[1] = 1  # stale notification must not release the next call
    cpu = MPU(memory=ram, pc=0x8100)
    cpu.sp = 0xff
    for _ in range(105):
        cpu.step()
    assert cpu.pc in (WAIT + 4, WAIT + 6) and cpu.sp == 0xfb and ram[1] == 0
    print('No registered NMI: 105 instructions observed, no return after fresh clear.')


def chain(fg, irq):
    def make(prefix, depth, tag):
        decl = [f'{tag}proc {prefix}0(){{}}']
        for i in range(1, depth + 1):
            last = i == depth and tag
            form = 'nmi entry' if last else tag + 'proc'
            decl.append(f'{form} {prefix}{i}(){{call {prefix}{i-1};}}')
        if tag and depth == 0:
            return ['nmi entry n0(){}']
        return decl
    lines = make('f', fg, '') + make('n', irq, 'nmi ')
    return (''.join(lines) + f'entry f{fg};').encode()


def execute_boundary(prg):
    # Selected foreground depth 60, NMI depth 61. Interrupt the deepest live
    # normal call and inject one nested interrupt at the deepest NMI leaf.
    # 2 + 2*60 + 6 + 2 + 2*61 + 4 = 256 bytes, including startup and busy path.
    class StackTrace(Trace):
        def __init__(self, code):
            super().__init__(code, 0x5a)
            self.stack = set()

        def __setitem__(self, key, value):
            if isinstance(key, int) and 0x100 <= key < 0x200:
                self.stack.add(key)
            super().__setitem__(key, value)

    mem = StackTrace(prg)
    cpu = MPU(memory=mem, pc=0x8100)
    cpu.a, cpu.x, cpu.y, cpu.sp, cpu.p = 0xd3, 0x26, 0x9e, 0xff, 0xa5

    def reach(pc):
        for _ in range(400):
            if cpu.pc == pc:
                return
            cpu.step()
        raise AssertionError(f'boundary did not reach {pc:04x}')

    reach(0x8200)  # first, empty foreground leaf
    foreground = regs(cpu)
    assert cpu.sp == 0x85 and len(mem.stack) == 122
    cpu.nmi()
    reach(0x82f1)  # first, empty NMI leaf (241 B of foreground code before it)
    nested = regs(cpu)
    assert cpu.sp == 3 and len(mem.stack) == 252 and mem[0] == 1 and mem[1] == 0
    cpu.nmi()
    assert cpu.sp == 0
    cpu.step()  # busy wrapper's PHA occupies $0100 as the final stack byte
    assert cpu.sp == 0xff and mem.stack == set(range(0x100, 0x200))
    reach(nested[-2])
    assert regs(cpu) == nested and mem[0] == 1 and mem[1] == 0
    reach(foreground[-2])
    assert regs(cpu) == foreground and mem[0] == 0 and mem[1] == 1
    reach(0x8103)
    assert cpu.sp == 0xff and bytes(mem[0x8000:]) == prg
    print('Selected mixed 121 depth: actual writes to all 256 stack bytes; '
          'foreground and NMI PC/P/register/SP restored at this injected phase.')


def boundary(image):
    # Missing the busy nested 4 bytes would falsely admit sum 122.
    memory = compile_image(image, chain(60, 61), 1)
    execute_boundary(bytes(memory[0x8000:]))
    compile_image(image, chain(60, 62), 9)
    compile_image(image, chain(128, 128), 9)
    print('Combined static depth: 121 accepted; 122 and saturated pair rejected.')


def main():
    image, cli = Path(sys.argv[1]).read_bytes(), str(Path(sys.argv[2]).resolve())
    memory = compile_image(image, SOURCE, 1)
    prg = product(cli, SOURCE, 'prg')
    layout(prg, memory, image)
    rom = product(cli, SOURCE, 'nes')
    assert len(rom) == 40976
    assert rom[:16] == bytes.fromhex('4e45531a020101080000000000000000')
    assert rom[16:32784] == prg and rom[32784:] == bytes(8192)
    for paint in (0xa5, 0x5a):
        first, second, wait_cycles, low = run(prg, paint)
        print(f'paint=${paint:02X}: NMI (with nested, nested alone)={first} cycles; '
              f'NMI during wait={second[0]} cycles; '
              f'wait interval including JSR/poll/NMI/RTS={wait_cycles} cycles; '
              f'min SP=${low:02X}')
    # Each altered PRG goes through target execution, not just byte comparison.
    reject(mutate(prg, 0xfffa, RTI.to_bytes(2, 'little')))
    reject(mutate(prg, 0x813b, NMID.to_bytes(2, 'little')))
    reject(mutate(prg, IRQ + 3, b'\x40'))  # emit RTI instead of body RTS
    reject(mutate(prg, 0x8144, b'\xea'))  # remove foreground TAX restore
    print('Four runtime mutants rejected by independent execution.')
    absent_wait(cli, image)
    boundary(image)
    if len(sys.argv) > 3:
        before = Path(sys.argv[3]).read_bytes()
        print(f'Compiler image {len(before)} -> {len(image)} B; RESET/runtime unchanged.')
        assert before[-141:] == image[-141:]
        for name in ('ug02', 'ug03'):
            source = Path(f'examples/{name}.ugk').read_bytes()
            old = compile_image(before, source, 1)
            new = compile_image(image, source, 1)
            assert bytes(old[0x8000:]) == bytes(new[0x8000:]) == product(cli, source, 'prg')


if __name__ == '__main__':
    main()
