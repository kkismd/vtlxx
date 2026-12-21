"""Independent expected machine templates, value/prefix witnesses and diagnostics."""
from pathlib import Path
import subprocess as sp
from run_subtract import HERE, VARIANTS, prev
from probes_const import CELLS, PREFIX, raw16, invoke, check, fixture, frame
from checks import witness, template as assignment


def jsr(m, name):
    return b'\x20' + m[name].to_bytes(2, 'little')


def load(m, src, half=None):
    p = m['rt_regs'] + 2*src
    return (bytes([0xa5, p, 0xa6, p+1]) if half is None
            else bytes([0xa5, p+half, 0xa2, 0])) + jsr(m, 'rt_push')


def push(m, n):
    return bytes([0xa9, n & 255, 0xa2, n >> 8]) + jsr(m, 'rt_push')


def store(m, dst):
    return bytes([0xa2, dst]) + jsr(m, 'rt_store_reg')


def template(m, dst, src, n, faster):
    if not faster:
        return load(m, src) + push(m, n) + jsr(m, 'rt_sub') + store(m, dst)
    s, d = (m['rt_regs'] + 2*x for x in (src, dst))
    return bytes([0xa5, s, 0x38, 0xe9, n & 255, 0xaa, 0xa5, s+1,
                  0xe9, n >> 8, 0x86, d, 0x85, d+1])


def peek_code(img, m, decl, stmt, code):
    start = m['cc_arena'] + 1
    code += b'\x60'
    check(img, f'{decl}&=f [ {stmt} ] ' +
          ' '.join(f'$=:({start+i})' for i in range(len(code))), code)
    return code.hex()


def test_values(d, name):
    b = name == 'subtract'
    img = d/'sim/correctness.prg'
    m = prev.labels(d/'sim/correctness.lbl')
    hook = witness(d)
    output_cells = ' '.join(f'$=:({m["rt_regs"]+i})' for i in range(52))
    rows = []
    for dst, src, form, initial, operand, result in [
        ('A', 'A', '1', 0x0100, 1, 0x00ff),
        ('Z', 'A', '1', 0x0000, 1, 0xffff),
        ('A', 'Z', '1', 0x8000, 1, 0x7fff),
        ('Z', 'Z', '-1', 0xfffe, 0xffff, 0xffff),
        ('A', 'Z', '$FFFF', 0xffff, 0xffff, 0x0000),
        ('Z', 'A', '-32768', 0x1023, 0x8000, 0x9023),
        ('A', 'A', '32767', 0x19b3, 0x7fff, 0x99b4),
        ('Z', 'Z', '.NUM', 0x9202, 0x12fe, 0x7f04),
        ('A', 'B', '0', 0xa142, 0, 0xa142),
        ('F', 'H', '1', 0x80f0, 1, 0x80ef),
    ]:
        si, di = ord(src)-65, ord(dst)-65
        decl = '.NUM := $12FE\n' if form == '.NUM' else ''
        stmt = f'{dst}={src}-{form}'
        code = peek_code(img, m, decl, stmt, template(m, di, si, operand, b))
        cells = CELLS.copy()
        cells[si] = initial
        result_cells = cells.copy()
        result_cells[di] = result
        init = ' '.join(f'{chr(65+i)}=${v:04X}' for i, v in enumerate(cells))
        for depth in (0, 14, 15, 16):
            vals = PREFIX[:depth]
            setup = ' ~='+','.join(map(str, vals)) if depth else ''
            program = f'{decl}&=f [ {stmt} ] {init}{setup} f=()'
            status = 0 if b or depth<=14 else 2
            if status:
                live = (vals+[initial]) if depth == 15 else vals
                observed = bytes([len(live)]) + raw16(live+cells)
                check(hook, program, observed, status)
            else:
                pop = ' '.join('?=~ ?=","' for _ in vals)
                observed = ''.join(f'{v},' for v in reversed(vals)).encode() + raw16(result_cells)
                check(img, program+' '+pop+' '+output_cells, observed)
            rows.append([name, stmt, f'{initial:04x}', depth, status, f'{result:04x}', code, observed.hex()])
    init = ' '.join(f'{chr(65+i)}=${v:04X}' for i, v in enumerate(CELLS))
    for stmt in ('A=B-1+2', 'A=B-1,2', 'A=B-C', 'A=BL-1', 'A=B-$'):
        i = 1 if stmt != 'A=BL-1' else 0
        lo = CELLS[1] if i else CELLS[1] & 255
        for depth in (15, 16):
            vals = PREFIX[:depth]
            live = vals+[lo] if depth == 15 else vals
            # For the input fallback, a successful left push is followed by
            # actual input and its failed push, so supply the necessary byte.
            program = f'&=f [ {stmt} ] {init} ~='+','.join(map(str, vals))+' f=()'
            observed = bytes([len(live)]) + raw16(live+CELLS)
            check(hook, program, observed, 2, trailing=b'Q')
            rows.append([name, stmt, f'{lo:04x}', depth, 2, '', 'real push', observed.hex()])
    status, untouched = invoke(hook, frame(init+' A=~'))
    # Inactive stack slots share compile-phase scratch; only depth and Cells
    # are live. Do not give an initial value to any inactive slot.
    assert status==1 and untouched[:1]==b'\x00' and untouched[33:]==raw16(CELLS)
    rows.append([name, 'A=~', '', 0, 1, '', 'real pop', (untouched[:1]+untouched[33:]).hex()])
    return rows


def fallback(d, name):
    img = d/'sim/correctness.prg'
    m = prev.labels(d/'sim/correctness.lbl')
    sub, add, inp = [jsr(m, label) for label in ('rt_sub', 'rt_add', 'rt_read_char')]
    left, one, two, finish = load(m, 1), push(m, 1), push(m, 2), store(m, 0)
    rows = []
    for stmt, rhs in [
        ('A=B-1+2', left+one+sub+two+add+finish),
        ('A=B-1,2', left+one+sub+two+finish),
        ('A=B-C', left+load(m, 2)+sub+finish),
        ('A=BL-1', load(m, 1, 0)+one+sub+finish),
        ('A=B-$', left+inp+sub+finish),
        ('A=B-.NUM+1', left+push(m, 42)+sub+one+add+finish),
        ("A=B-'Q'", left+push(m, 81)+sub+finish),
        ('A=(B-1)', left+one+sub+finish),
        ('A=B-(1)', left+one+sub+finish),
        ('A=B+1', left+one+add+finish),
        ('A=1', assignment(m, 0, 1, False, True)),
        ('A=B', assignment(m, 0, 1, True, True)),
    ]:
        decl = '.NUM := 42\n' if '.NUM' in stmt else ''
        rows.append([name, stmt, peek_code(img, m, decl, stmt, rhs)])
    for source, answer, trailing in [
        ('B=9 A=B-1+2 ?=A', b'10', b''),
        ('B=9 A=B-1,2 ?=A ?=~', b'28', b''),
        ('B=9 C=2 A=B-C ?=A', b'7', b''),
        ('B=$ABCD A=BL-1 ?=A', b'204', b''),
        ('B=100 A=B-$ ?=A', b'19', b'Q'),
        ('.DATA := [ 42 ]\nB=100 A=B-.DATA(0) ?=A', b'58', b''),
        ('B=9 A=B-1; comment\n?=A', b'8', b''),
        ('B=9 A=B-1\t?=A', b'8', b''),
        ('B=9 A=B-1\r?=A', b'8', b''),
        ('B=9 A=B-1\n?=A', b'8', b''),
        ('B=9 A=B-1', b'', b''),
    ]:
        check(img, source, answer, trailing=trailing)
    return rows


def fill(left):
    """Pad with actual A/B-invariant 4B, 7B, and 3B templates."""
    for y in range(4):
        for z in range(4):
            x, rem = divmod(24576-left-7*y-3*z, 4)
            if x >= 0 and not rem:
                return 'AL=1\n'*x + '~=1\n'*y + '~=!\n'*z
    raise AssertionError(left)


def diagnostics(d, name):
    img, _ = fixture(d, 'negative', d/'tree/crates/vtlxx/tests/fixtures/sim65/negative_compile_probe.s')
    b = name == 'subtract'
    data = []
    for left in (6,7,13,14,15,16,17,21,22,23,31):
        for label, rhs, missed, want in [
            ('left-before-decimal-read', '1', 1, 33 if left<7 else 65),
            ('left-before-hex-read', '$1', 1, 33 if left<7 else 65),
            ('cached-named-transport', '.NUM', 1, 33 if left<17 else 65),
            ('unknown-name', '.BAD', 1, 33 if left<7 else 66),
            ('integer-used-as-data', '.NUM(1)', 0, 33 if left<7 else 66),
            ('cut-right-before-dispatch', '', 1, 33 if left<7 else 65),
            ('cut-after-negative-sign', '-', 1, 33 if left<7 else 67),
            ('syntax-after-load', '?', 0, 33 if left<7 else 66),
            ('literal-out-of-range', '32768', 0, 33 if left<7 else 67),
            ('invalid-close-after-arithmetic', '1]', 0, 33 if left<17 else 66),
            ('invalid-composite-after-arithmetic', '1+?', 0, 33 if left<17 else 66),
            ('true-template-before-invalid-next', '1\n?', 0,
             33 if left < (14 if b else 22) else 66),
        ]:
            p = '.NUM := 42\n' + fill(left) + 'A=B-' + rhs
            check(img, p, status=want, missing=missed)
            data.append([name, label, left, len(p), missed, want])
    return data


def tails(d, name):
    b = name == 'subtract'
    rows = []
    for active,left in [(0,23), *[(1,i) for i in (6,7,13,14,15,16,17,21,22,23)]]:
        exe = d/'probes'/f'tail-{active}-{left}'
        obj, lbl = (Path(str(exe)+suffix) for suffix in ('.o','.lbl'))
        sp.run(['ca65','-t','sim6502','-D',f'FAST={int(b)}','-D',f'ACTIVE={active}',
                '-D',f'LEFT={left}',HERE/'tail.s','-o',obj],check=True)
        sp.run(['ld65','-t','sim6502','-Ln',lbl,'-o',exe,obj,
                *[d/'sim'/f'correctness-{i}.o' for i in range(1,13)],'sim6502.lib'],check=True)
        m = prev.labels(lbl)
        fast = b and left>=14
        code = template(m,25,1,1,fast)
        need = len(code)+1
        why = 3 if not active else int(left<need)
        intervals = (14,) if fast else (7,14,17,22)
        n = max([0]+[i for i in intervals if left>=i]) if active else 0
        tail = bytearray(b'\xed'*24)
        tail[24-left:24-left+n] = code[:n]
        if not why:
            tail[24-left+n] = 0x60
        want = (132 if why else 0, bytes([why,int(not why)])+tail)
        got = invoke(exe)
        assert got == want, (name,active,left,got,want)
        rows.append([name,active,left,got[0],why,int(not why),n,tail.hex()])
    return rows


def rust(out):
    root=HERE.parents[1]; tgt=out/'rust-target'; q=out/'rust-input.vtl'
    sp.run(['cargo','build','--locked','--bin','vtlxx','--target-dir',tgt],cwd=root,check=True)
    rows=[]
    for src, want, underflow in [
        ('B=$0100 A=B-1 ?=A', b'255', False),
        ('A=0 A=A-1 ?=A', b'-1', False),
        ('Z=$8000 Z=Z-1 ?=Z', b'32767', False),
        ('.NUM := $12FE\n~=17,29 Z=$9202 A=Z-.NUM ?=A ?="," ?=~ ?="," ?=~', b'32516,29,17', False),
        ('~=17,29 B=$7FFF Z=B--1 ?=Z ?="," ?=~ ?="," ?=~', b'-32768,29,17', False),
        ('A=~', b'', True),
    ]:
        q.write_text(src)
        p=sp.run([tgt/'debug/vtlxx',q],stdin=sp.DEVNULL,capture_output=True)
        assert p.stdout==want and ((p.returncode!=0 and b'Underflow' in p.stderr) if underflow else p.returncode==0),(src,p)
        for v in VARIANTS:
            check(out/v/'both/sim/correctness.prg',src,want,1 if underflow else 0)
        rows.append([src.replace('\n','\\n'),p.returncode,p.stdout.decode(),p.stderr.decode().strip()])
    return rows
