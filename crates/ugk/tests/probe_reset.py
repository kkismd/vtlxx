"""#1337: instruction-boundary probes of official NROM, not a full NES emulator.

Run: python3 tests/probe_reset.py /absolute/path/to/ugk6502 (py65==1.2.0).
"""
import sys
from pathlib import Path

from py65.devices.mpu6502 import MPU
from probe_nmi import at, mutate, product, regs, word

SOURCE = b"""word pos;
byte delta;
byte count;
mmio read status=$2002;
mmio write ctrl=$2000;
mmio write mask=$2001;
nmi entry handler(clobber A,X,Y) {
    byte local;
    X=$b5;
    local=X;
    count++;
    Y=$61;
    using A { A=$ce; }
}
proc worker(clobber A,X,Y) {
    byte local;
    X=$35;
    Y=$6a;
    local=X;
    pos=pos<+>delta;
    call wait_frame;
    call wait_frame;
}
proc middle(clobber A,X,Y) { call worker; }
proc main(clobber A,X,Y) {
    pos=$12ff;
    delta=1;
    count=0;
    using A { A=status; }
    ctrl=$80;
    mask=$18;
    call middle;
}
entry main;
"""
ABSENT = b'proc main(clobber A){call wait_frame;}entry main;'
HEADER = bytes.fromhex('4e45531a020101080000000000000000')
CTRL, MASK, STATUS, DMC, CHANNELS, FRAME = 0x2000, 0x2001, 0x2002, 0x4010, 0x4015, 0x4017
EARLY = [(CTRL, 0), (MASK, 0)]
APU_OFF = [(FRAME, 0x40), (DMC, 0), (CHANNELS, 0)]
STOP = EARLY + [(DMC, 0), (CHANNELS, 0), (FRAME, 0x40)]
# Addresses of the hand-checked byte patterns in this fixture, not ld65 symbols.
START, MAIN, BODY, W, HALT, IRQ = 0x8100, 0x8231, 0x8200, 0x8150, 0x811a, 0x811d
POS, DELTA, COUNT, NL, FL = 0x300, 0x302, 0x303, 0x304, 0x305
CALL1, CALL2, AFTER, ADC = 0x8226, 0x8229, 0x822c, 0x8221
BUSY, READY = 0, 1
PREFIX = bytes.fromhex(
    'a200 8e0020 8e0120 78 d8 a2ff 9a a940 8d1740 a900 8d1040 8d1540 '
    '8500 8501 2c0220 2c0220 10fb 2c0220 10fb 8d0020 8d0120 4c0081'
)


def check(value, why):
    if not value:
        raise AssertionError(why)


class Bus:
    """Only architectural accesses. VBlank edges are supplied by the test."""
    def __init__(self, prg, seed):
        self.ram = bytearray(65536)
        self.ram[:0x800] = bytes(1 + (i * 37 + seed) % 255 for i in range(0x800))
        self.ram[0x8000:] = prg
        self.mmio = {CTRL: 0x80, MASK: 0x18, FRAME: 0, DMC: 0x80, CHANNELS: 0x10}
        self.latch = True
        self.writable = True
        self.log = []
        self.writes = []

    def __getitem__(self, addr):
        if addr == STATUS:
            result = 0x80 if self.latch else 0
            self.log.append(('r', addr, result))
            self.latch = False
            return result
        return self.ram[addr]

    def __setitem__(self, addr, value):
        self.writes.append((addr, value))
        if addr in self.mmio:
            self.log.append(('w', addr, value))
            if self.writable or addr not in (CTRL, MASK):
                self.mmio[addr] = value
        else:
            check(addr < 0x800, 'unexpected memory write')
            self.ram[addr] = value

    def edge(self, warmed=False):
        check(not self.latch, 'not a distinct VBlank')
        self.latch = True
        self.writable |= warmed


class Machine:
    def __init__(self, prg, seed=83):
        self.bus = Bus(prg, seed)
        self.c = MPU(memory=self.bus, pc=None)
        self.c.a, self.c.x, self.c.y = 0xc9, 0x69, 0x25

    def step(self):
        self.c.step()

    def reach(self, pc, limit=120):
        for _ in range(limit):
            if self.c.pc == pc:
                return
            self.step()
        raise AssertionError(f'did not reach ${pc:04x}')

    def post_reset(self, sp, flags):
        # Beginning after CPU reset acceptance (vector fetch, not its bus sequence).
        self.c.pc = self.c.WordAt(0xfffc)
        self.c.sp, self.c.p = sp, flags | self.c.INTERRUPT
        check(self.c.pc == 0x8000, 'RESET vector')


def layout(prg, present):
    check(at(prg, 0x8000, 256) == PREFIX + bytes(256-len(PREFIX)), 'RESET page')
    check(at(prg, 0x8159, 0xa7) == bytes(0xa7), 'reserved runtime page')
    assert word(prg, 0xfffc) == 0x8000 and word(prg, 0xfffe) == IRQ
    assert word(prg, 0xfffa) == (0x8120 if present else 0x814e)
    assert word(prg, 0x8101) == (MAIN if present else BODY)
    assert word(prg, 0x813b) == (BODY if present else 0x814f)
    if present:
        assert at(prg, ADC-6, 8) == bytes.fromhex('8d0003 ad0103 6900')
        assert at(prg, CALL1, 7) == bytes.fromhex('20508120508160')


def guarded(m, reset_page):
    # Execute through RTI, observing every stack write, including wrap to $01ff.
    c, b = m.c, m.bus
    before = regs(c)
    sp = c.sp
    begin = c.processorCycles
    start = len(b.writes)
    busy = b[BUSY]
    depth = 4 if busy else 5
    check(busy or reset_page, 'not an inhibited event')
    c.nmi()
    m.reach(before[-2])
    check(regs(c) == before, 'guard context')
    writes = [a for a, _ in b.writes[start:]]
    check(writes == [0x100 | ((sp-i) & 255) for i in range(depth)], 'guard stack or side effects')
    check(b[0x100 | sp] == before[-2] >> 8, 'hardware saved PCH')
    return c.processorCycles - begin


def boot(m, entry=MAIN, inject=None):
    """Two low-to-high edges *after* a stale read. No wall-clock model."""
    b, c = m.bus, m.c
    ram = bytes(b.ram[:0x800])
    initial_ctrl = b.mmio[CTRL], b.mmio[MASK]
    was_writable = b.writable
    start = len(b.writes)
    t = len(b.log)
    fired = False

    def point():
        nonlocal fired
        if c.pc == inject and not fired:
            guarded(m, True)
            fired = True
        m.step()

    # At start the stale latch can be either high or low after CPU-only reset.
    stale = 128 if b.latch else 0
    for _ in range(23):
        if c.pc == 0x8021:
            break
        point()
    check(c.pc == 0x8021 and not b.latch, 'discard stale flag before warmup')
    check(b.mmio[CTRL] == (0 if was_writable else initial_ctrl[0]) and
          b.mmio[MASK] == (0 if was_writable else initial_ctrl[1]), 'early PPU disable')
    assert b[BUSY] == b[READY] == 0 and c.sp == 255 and c.p & 0xc == 4
    for _ in range(4):
        point()
    check(c.pc == 0x8021, 'first wait requires edge')
    b.edge()
    point()
    point()
    check(c.pc == 0x8026, 'fresh first edge consumed')
    for _ in range(10):  # negative control: one edge alone never enters user code here
        point()
    check(c.pc == 0x8026, 'missing second edge wait')
    b.edge(warmed=True)
    for _ in range(16):
        if c.pc == entry:
            break
        point()
    check(c.pc == entry and c.sp == 0xfd and (c.p & 0x0c) == 4, 'user entry context')
    check(inject is None or fired, 'unused phase')
    expected = ([('w', a, v) for a, v in EARLY + APU_OFF] +
                [('r', STATUS, v) for v in [stale, 0, 0, 128, 0, 0, 0, 0, 0, 128]] +
                [('w', a, v) for a, v in EARLY])
    check(b.log[t:] == expected, 'startup bus order')
    pairs = [(a, v) for a, v in b.writes[start:] if not (0x100 <= a < 0x200)]
    check(pairs == EARLY + APU_OFF + [(BUSY, 0), (READY, 0)] + EARLY,
          'startup wrote outside contract or out of order')
    check(bytes(b.ram[2:256]) == ram[2:256] and bytes(b.ram[512:0x800]) == ram[512:],
          'user RAM/OAM changed before entry')
    assert b.mmio == dict(EARLY + APU_OFF)


def normal(m, nest=False):
    c, b = m.c, m.bus
    before, start, t = regs(c), c.processorCycles, len(b.writes)
    old, ready, fg = b[COUNT], b[READY], b[FL]
    c.nmi()
    m.reach(BODY)
    check(b[BUSY] == 1 and b[READY] == ready, 'early publication at entry')
    m.reach(BODY + 12)  # handler's own RTS, not wrapper RTI
    check((c.a, c.x, c.y) == (0xce, 0xb5, 0x61), 'handler clobbers')
    check(b[COUNT] == (old+1) % 256 and b[NL] == 0xb5 and b[FL] == fg, 'domain locals/body')
    guarded_cycles = guarded(m, False) if nest else 0
    m.step()  # body RTS
    check(not any(a == READY for a, _ in b.writes[t:]), 'published before body return')
    m.reach(before[-2])
    check(regs(c) == before, 'normal RTI lost registers/flags/PC/SP')
    writes = [(a,v) for a,v in b.writes[t:] if not 0x100 <= a < 0x200]
    check(writes == [(BUSY, 1), (NL, 0xb5), (COUNT, (old+1)%256), (READY, 1), (BUSY, 0)],
          'body/notify order or duplicate')
    return c.processorCycles - start - guarded_cycles, guarded_cycles


def ready_machine(prg, warm=False):
    m = Machine(prg)
    m.bus.writable = warm
    m.post_reset(0x02, 0xad)
    boot(m)
    return m


def carry(prg, low, nest):
    m = ready_machine(prg)
    c, b = m.c, m.bus
    t = len(b.log)
    m.reach(0x8245)  # source has now explicitly initialized globals
    check(bytes(b.ram[POS:COUNT+1]) == bytes.fromhex('ff120100'), 'explicit initialization')
    b.ram[POS] = low  # select same-width no-carry control
    m.reach(ADC)
    check(b.log[t:] == [('r', STATUS, 0), ('w', CTRL, 128), ('w', MASK, 24)],
          'user status/enable order')
    check(bool(c.p & 1) == (low == 255) and b[FL] == 0x35, 'foreground carry/local')
    check(c.sp == 0xf9 and (c.a,c.x,c.y) == (0x12,0x35,0x6a), 'foreground ABI')
    cycles = normal(m, nest)
    m.reach(CALL1)
    check(b[POS] + 256*b[POS+1] == 0x1201 + low, 'word add across interrupt')
    return m, cycles


def waits(m):
    c, b = m.c, m.bus
    m.reach(W+2)  # before clear store
    normal(m)
    m.step()
    check(b[READY] == 0, 'wait did not discard stale notification')
    # Separate empty read and branch with an actual accepted interrupt.
    m.step()
    assert c.pc == W+6 and c.a == 0 and c.sp == 0xf7
    normal(m)
    m.step()
    check(c.pc == W+4, 'empty read lost Z during RTI')
    normal(m)  # now two completed notifications before the first wait returns
    m.reach(CALL2)
    check(c.sp == 0xf9 and (c.x,c.y) == (0x35,0x6a), 'first wait return')
    begin = c.processorCycles
    m.reach(W+4)
    check(b[READY] == 0, 'second wait reused coalesced notify')
    first = c.processorCycles-begin
    for _ in range(12):
        m.step()
    check(c.pc == W+4 and c.a == 0, 'empty wait')
    empty = (c.processorCycles-begin-first)//6
    normal(m)
    begin = c.processorCycles
    m.reach(AFTER)
    check(c.sp == 0xf9 and (c.x,c.y) == (0x35,0x6a), 'second wait return')
    return first, empty, c.processorCycles-begin


def stop(m):
    c, b = m.c, m.bus
    m.reach(0x8103)
    normal(m)
    m.step()
    normal(m)
    m.step()
    check(c.pc == 0x8107 and b[BUSY] == 1, 'stop acceptance')
    t = len(b.log)
    for _ in range(12):
        if c.pc == HALT:
            break
        guarded(m, False)
        m.step()
    check(c.pc == HALT, 'missing stop loop')
    check(b.log[t:] == [('w',a,v) for a,v in STOP], 'stop bus order')
    for _ in range(4):
        guarded(m, False)
        state = regs(c)
        cycles = c.processorCycles
        c.irq()
        check(regs(c) == state and cycles == c.processorCycles, 'masked IRQ accepted')
        m.step()
        check(c.pc == HALT and c.sp == 255 and c.p & 4 and b[BUSY] == 1, 'unstable stop')



def prefix(prg):
    for s in range(256):
        # Hardware saves PCH at S, then PCL/P, then wrapper saves A/X.
        assert 0x100 | (((s - 5) % 256 + 5) % 256) == 0x100 + s
    phases = (0x8000, 0x8002, 0x8005, 0x8008, 0x800c, 0x800d, 0x801a,
              0x801c, 0x801e, 0x8021, 0x8026, 0x802b, 0x802e, 0x8031)
    cases = 0
    for s in (255, 0, 1, 2, 3, 4, 0x91):
        for busy in (0, 0xe3):
            for pc in phases:
                m = Machine(prg, seed=(s + busy) % 255)
                m.post_reset(s, 0xeb)
                m.bus.ram[0:2] = bytes([busy, 1])
                m.bus.writable = False
                boot(m, inject=pc)
                cases += 1
    report = []
    for busy in (0, 0xe3):
        m = Machine(prg)
        m.post_reset(2, 0xeb)
        m.bus.ram[BUSY] = busy
        report.append(guarded(m, True))
    return cases, report


def restart(prg):
    for phase in ('foreground', 'wait', 'handler', 'halt'):
        m = ready_machine(prg, True)
        c, b = m.c, m.bus
        m.reach(ADC)
        if phase == 'wait':
            m.reach(W+4)
        if phase == 'handler':
            c.nmi()
            m.reach(BODY+10)
        if phase == 'halt':
            for _ in range(2):
                m.reach(W+4)
                normal(m)
                m.reach(CALL2 if _ == 0 else HALT)
        check(b[BUSY] == (1 if phase in ('halt','handler') else 0), 'restart precondition')
        # HALT already disabled PPU. A suppressed, previously accepted edge is
        # injected as a stress input, not attributed to a newly generated edge.
        check(b.mmio[CTRL] == (0 if phase == 'halt' else 128), 'old PPU')
        b.ram[READY] = 1
        old = dict(b.mmio)
        b.latch = phase != 'wait'
        oldram = bytes(b.ram[:0x800])
        m.post_reset((c.sp-3) & 255, c.p)
        check(b.mmio == old and bytes(b.ram[:0x800]) == oldram, 'CPU-only reset altered devices')
        boot(m, inject=0x8008)
        m.reach(ADC)
        check((b[COUNT], b[FL], b.mmio[CTRL]) == (0,0x35,128), 'restarted entry')


def immediate(prg):
    m = ready_machine(prg)
    c, b = m.c, m.bus
    m.reach(W+4)  # next instruction immediately after the clear store
    normal(m)
    m.reach(CALL2)
    assert c.sp == 0xf9 and b[COUNT] == 1


def disabled(cli):
    # Registered handler, but user never enables PPU NMI. Two distinct PPU
    # edges occur after the wait; without bit 7 no CPU interrupt is raised.
    source = SOURCE.replace(b'ctrl=$80;', b'ctrl=$00;')
    m = ready_machine(product(cli, source, 'nes')[16:32784])
    m.reach(W+4)
    for _ in range(2):
        m.bus.edge()
        if m.bus.mmio[CTRL] & 128:
            m.c.nmi()
        for _ in range(40):
            m.step()
        m.bus.latch = False  # end of the synthetic PPU VBlank
    assert m.c.pc == W+4 and m.c.sp == 0xf7 and m.bus[READY] == m.bus[COUNT] == 0


def absent(prg):
    m = Machine(prg)
    m.post_reset(0xf2, 0x2b)
    boot(m, entry=BODY)
    m.reach(W+4)
    check(m.bus.mmio[CTRL] == 0, 'unregistered source enabled NMI')
    c = m.c
    old = regs(c)
    c.nmi()  # synthetic edge to the RTI stub, not from disabled PPU
    assert c.pc == 0x814e
    m.step()
    assert regs(c) == old and m.bus[READY] == 0
    for _ in range(80):
        m.step()
    check(c.pc == W+4 and c.sp == 0xfb and m.bus[READY] == 0, 'absent wait')
    # IRQ and BRK are out of profile; verify vector trap separately.
    for kind in ('IRQ','BRK'):
        out = Machine(prg)
        out.c.pc = 0x600  # zero opcode planted outside the ROM
        out.bus.ram[0x600] = 0
        out.c.p &= ~out.c.INTERRUPT
        out.c.irq() if kind == 'IRQ' else out.step()
        for _ in range(5):
            assert out.c.pc == IRQ and IRQ != HALT
            out.step()


def exercise(prg):
    # This function never does a static byte comparison. Use the same behavioral
    # assertions on the altered ROM and the original.
    m, times = carry(prg, 255, True)
    wait_cycles = waits(m)
    stop(m)
    return times, wait_cycles


def negatives(prg):
    def early(p):
        m = Machine(p)
        m.post_reset(0x02, 0x8c)
        boot(m)

    def wrap(p):
        m = Machine(p)
        m.bus.ram[BUSY] = 0
        m.post_reset(2, 0xaf)
        guarded(m, True)

    def premature(p):
        m = ready_machine(p)
        m.reach(ADC)
        normal(m)

    # Each expected reason names the runtime observation. A decoder mismatch
    # or an unrelated fixture failure must not make a negative control pass.
    for addr, repl, run, why in [
            (0x8003, b'\x01', early, 'early PPU disable'),
            (0x802c, b'\x01', early, 'startup bus order'),
            (0x801e, b'\xea'*3, early, 'discard stale flag before warmup'),
            (0x8029, b'\xea'*2, early, 'missing second edge wait'),
            (0x812c, b'\xea', wrap, 'guard stack or side effects'),
            (0x8123, b'\xea'*2, exercise, 'guard context'),
            (0x8144, b'\xea', exercise, 'normal RTI lost registers/flags/PC/SP'),
            (0x8138, bytes.fromhex('8501'), premature, 'early publication at entry'),
            (0x813f, b'\xea'*2, exercise, 'body/notify order or duplicate'),
            (0x8152, b'\xea'*2, exercise, 'wait did not discard stale notification'),
            (0x8105, b'\xea'*2, exercise, 'stop acceptance')]:
        try:
            run(mutate(prg, addr, repl))
        except AssertionError as err:
            check(str(err) == why, f'${addr:04x} failed for unrelated reason: {err}')
        else:
            raise AssertionError(f'undetected mutation ${addr:04x}')


def main():
    cli = str(Path(sys.argv[1]).resolve())
    for source, present in ((ABSENT, False), (SOURCE, True)):
        raw = product(cli, source, 'prg')
        rom = product(cli, source, 'nes')
        assert len(raw) == 32768 and rom == HEADER + raw + bytes(8192)
        prg = rom[16:32784]
        layout(prg, present)
        if not present:
            absent(prg)
            continue
        cases, guards = prefix(prg)
        restart(prg)
        immediate(prg)
        disabled(cli)
        normal_cycles, wait_cycles = exercise(prg)
        carry(prg, 0xf8, False)
        # Cold power-on and simultaneous reset use the same write mask, but
        # simultaneous reset starts with previously used RAM. Do not clear it.
        m = ready_machine(prg)
        m.reach(ADC)
        m.bus.writable = False
        m.bus.mmio[CTRL] = m.bus.mmio[MASK] = 0
        m.bus.latch = False
        m.post_reset(0x43, 0x26)
        boot(m)
        negatives(prg)
        print(f'{cases} prefix phase/stack/busy cases; 256 modular PCH indices; '
              f'4 retained-device reset contexts; 11 rejected behavioral mutants.')
        print(f'cycles: reset-page/busy={guards}, normal(with body)/nested={normal_cycles}, '
              f'wait JSR+clear/empty poll/success+RTS={wait_cycles}.')


if __name__ == '__main__':
    main()
