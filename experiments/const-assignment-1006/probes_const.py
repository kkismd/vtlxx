"""Formal sim65 frontend/native templates, no benchmark probe instrumentation."""
from pathlib import Path
import subprocess as sp
from run_const import HERE, prev, put

CELLS = [0x3421 + 0x102 * i for i in range(26)]
PREFIX = [0x1203 + 0x107 * i for i in range(16)]
INIT = ' '.join(f'{chr(65+i)}=${v:04X}' for i, v in enumerate(CELLS))

def raw16(values):
    return b''.join(v.to_bytes(2, 'little') for v in values)

def frame(src, missing=0, trailing=b''):
    b = src.encode('ascii')
    return (len(b) + missing).to_bytes(2, 'little') + b + trailing

def invoke(img, payload=b''):
    r = sp.run(['sim65', '-x', '200000000', img], input=payload, capture_output=True)
    return r.returncode, r.stdout

def check(img, src, expected=b'', status=0, **kw):
    actual = invoke(img, frame(src, **kw))
    assert actual == (status, expected), (len(src), src[-100:], actual, status, expected)

def seq(m, i, value, direct):
    call = lambda name: b'\x20' + m[name].to_bytes(2, 'little')
    lo, hi = value.to_bytes(2, 'little')
    if not direct:
        return bytes([0xa9, lo, 0xa2, hi]) + call('rt_push') + bytes([0xa2, i]) + call('rt_store_reg')
    zp = m['rt_regs'] + 2 * i
    return call('rt_const_store_guard') + bytes([0xa9, lo, 0x85, zp, 0xa9, hi, 0x8d, zp+1, 0])

def fixture(d, name, source, rest=None):
    q = d / 'probes'
    q.mkdir(exist_ok=True)
    obj, img, lbl = (q / f'{name}.{ext}' for ext in ('o', 'prg', 'lbl'))
    sp.run(['ca65', '-t', 'sim6502', source, '-o', obj], check=True)
    if rest is None:
        rest = [d/'sim'/f'correctness-{i}.o' for i in range(1, 13)]
    sp.run(['ld65', '-t', 'sim6502', '-Ln', lbl, '-o', img, obj, *rest, 'sim6502.lib'], check=True)
    return img, prev.labels(lbl)

def source_probes(d, direct):
    q = d/'sim'
    img = q/'correctness.prg'
    m = prev.labels(q/'correctness.lbl')
    start = m['cc_arena'] + 1
    rows = []
    for left, i in (('A', 0), ('Z', 25)):
        for form, val in [('0', 0), ('32767', 32767), ('-32768', 32768),
                          ('-1', 65535), ('$0', 0), ('$ABCD', 0xabcd), ('$FFFF', 65535),
                          ('.NUM', 0x1234), ('1', 1)]:
            decl = '.NUM := $1234\n' if form.startswith('.') else ''
            definition = decl + f'&=f [ {left}={form} ] '
            code = seq(m, i, val, direct) + b'\x60'
            peek = ' '.join(f'$=:({start+j})' for j in range(len(code)))
            check(img, definition + peek, code)
            raw = ' '.join(f'$=:({m["rt_regs"]+j})' for j in range(52))
            expected = CELLS.copy()
            expected[i] = val
            for n in (0, 15):
                args = ''
                if n:
                    args = ' ~=' + ','.join(map(str, PREFIX[:n]))
                consume = ' '.join('?=~ ?=","' for _ in range(n))
                text = ''.join(f'{v},' for v in reversed(PREFIX[:n])).encode()
                check(img, f'{definition} {INIT}{args} f=() {consume} {raw}', text + raw16(expected))
                rows.append([left,form,n,0,val,code.hex()])
    cases = [
        ('A=1,2 ?=A ?=~', b'21'), ('A=1+2 ?=A', b'3'),
        ('.NUM := 40\nA=.NUM+2 ?=A', b'42'), ('A=(1) ?=A', b'1'),
        ('A=(1 ) ?=A', b'', 130), ('A=~', b'', 1),
        ('A=$ ?=A', b'81', 0, b'Q'), ("A='Q' ?=A", b'81'),
        ('A=$1234 AL=1 ?=A', b'4609'),
        ('%=1 [ A=7 ] ?=A', b'7'), ('A=7\t?=A', b'7'),
        ('A=7\r?=A', b'7'), ('A=7; ignored\n?=A', b'7'),
        ('A=7', b''), ('Z=$ABCD', b''), ('.NUM := 7\nA=.NUM', b''),
        ('.NUM := 4\nA=.NUM\n&=f [ B=.NUM ]\n?=A f=() ?=B', b'44'),
        ('.DATA := [ 42 ]\nA=.DATA(0) ?=A', b'42'),
        ('B=9 A=B ?=A', b'9'), ('B=9 A=B+1 ?=A', b'10'),
        ('A=1 ?=2', b'2'), ('?=1+2', b'3'),
    ]
    for src, expected, *args in cases:
        status = args[0] if args else 0
        trailing = args[1] if len(args) > 1 else b''
        check(img, src, expected, status, trailing=trailing)
    # Independently inspect the ordinary code even when its final result
    # could accidentally mask a changed probe path. The same expected
    # template is used in A and B; link operands come from that build.
    push=lambda v: seq(m,0,v,False)[:7]
    store=seq(m,0,0,False)[7:]
    call=lambda n: b'\x20'+m[n].to_bytes(2,'little')
    fallback=[]
    for decl, stmt, code in (
        ('', 'A=1+2', push(1)+push(2)+call('rt_add')+store),
        ('', 'A=1,2', push(1)+push(2)+store),
        ('', 'A=(1)', push(1)+store),
        ('', 'A=~', store),
        ('', 'A=$', call('rt_read_char')+store),
        ('', "A='Q'", push(81)+store),
        ('.NUM := 40\n', 'A=.NUM+2', push(40)+push(2)+call('rt_add')+store),
    ):
        code+=b'\x60'
        peek=' '.join(f'$=:({start+j})' for j in range(len(code)))
        check(img, f'{decl}&=f [ {stmt} ] '+peek, code)
        fallback.append((stmt,code.hex()))
    return rows, cases, fallback

def fatal_probes(d):
    q = d/'probes'
    q.mkdir(exist_ok=True)
    stub = q/'hook.s'
    stub.write_text('.export rt_test_probe\n.importzp rt_depth, rt_stack, rt_regs\n.import serial_out\n'
                    '.segment "CODE"\nrt_test_probe:\n lda rt_depth\n jsr serial_out\n'
                    '.repeat 32,I\n lda rt_stack+I\n jsr serial_out\n.endrepeat\n'
                    '.repeat 52,I\n lda rt_regs+I\n jsr serial_out\n.endrepeat\n rts\n')
    state = d/'tree/crates/vtlxx/6502/runtime/state.s'
    obj = q/'state.o'
    sp.run(['ca65', '-t', 'sim6502', '-D', 'RT_TEST_PROBE', state, '-o', obj], check=True)
    rest = [d/'sim'/f'correctness-{i}.o' if i != 9 else obj for i in range(13)]
    img, _ = fixture(d, 'hook', stub, rest=rest)
    expected = bytes([16]) + raw16(PREFIX + CELLS)
    rows = []
    for stmt in ('A=1', 'Z=$1234', 'Z=.NUM'):
        src = f'.NUM := $5643\n&=f [ {stmt} ] {INIT} ~=' + ','.join(map(str, PREFIX)) + ' f=()'
        check(img, src, expected, 2)
        rows.append([stmt,2,expected.hex()])
    return rows

def diagnostic_probes(d):
    img, _ = fixture(d, 'negative', d/'tree/crates/vtlxx/tests/fixtures/sim65/negative_compile_probe.s')
    full = 'A=1\n' * 2048
    named = '.NUM := 42\n'
    cases = [
        ('syntax', 'A=()', 0, 66), ('non-boundary', '%=1 [ A=1]', 0, 66),
        ('positive-range', 'A=32768', 0, 67), ('negative-range', 'Z=-32769', 0, 67),
        ('hex-range', 'Z=$01234', 0, 67), ('named-index', named+'A=.NUM(0)', 0, 66),
        ('ordinary-byte-range', 'AH=$1234', 0, 67), ('incomplete-minus', 'A=-', 1, 67),
        ('decimal-transport', 'A=1', 1, 65), ('hex-transport', 'A=$F', 1, 65),
        ('named-after-cache-transport', named+'A=.NUM', 1, 65),
        ('named-unresolved-before-transport', 'A=.BAD', 1, 66),
        ('arena-before-syntax', full+'A=1+?', 0, 33),
        ('arena-before-named-transport', named+full+'A=.NUM', 1, 33),
        ('decimal-transport-before-arena', full+'A=1', 1, 65),
        ('hex-transport-before-arena', full+'A=$F', 1, 65),
    ]
    rows = []
    for case, src, missing, status in cases:
        check(img, src, status=status, missing=missing)
        rows.append([case, len(src), missing, status])
    return rows

def tail_probes(d,direct):
    q = d/'probes'
    q.mkdir(exist_ok=True)
    rows = []
    for active,left,reason in [(0,13,3),(1,6,1),(1,7,1),(1,11,1),(1,12,1),(1,13,0)]:
        if not direct and not active:
            continue  # old low-level cc_push_const does not take the frontend owner obligation
        obj,img,lbl = (q/f'tail-{active}-{left}.{ext}' for ext in ('o','prg','lbl'))
        defs = [x for k,v in [('DIRECT',direct),('ACTIVE',active),('LEFT',left)] for x in ('-D',f'{k}={int(v)}')]
        sp.run(['ca65','-t','sim6502',*defs,HERE/'tail.s','-o',obj],check=True)
        sp.run(['ld65','-t','sim6502','-Ln',lbl,'-o',img,obj,*[d/'sim'/f'correctness-{i}.o' for i in range(1,13)],'sim6502.lib'],check=True)
        code = seq(prev.labels(lbl),25,0xa53c,direct)
        raw = bytearray(b'\xed'*16)
        written = 12 if active and left>=12 else 7 if active and not direct and left>=7 else 0
        if written:
            raw[16-left:16-left+written] = code[:written]
        if not reason:
            raw[-1] = 0x60
        # cc_is_bound uses carry. On failure publication is forbidden regardless of partial writes.
        expect = bytes([reason, int(not reason)]) + raw
        status = 132 if reason else 0
        observed = invoke(img)
        assert observed == (status,expect),(active,left,observed,expect)
        rows.append([active,left,status,reason,int(not reason),raw.hex()])
    return rows
