#!/usr/bin/env python3
"""#878 run/skip measurement, with checked JSR operand substitution."""
import csv
import pathlib
import re
import struct
import subprocess
import sys

out = pathlib.Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
base = pathlib.Path('crates/vtlxx/6502')
sources = [pathlib.Path('docs/experiments/issue-922/cycle_runner.s')]
sources += [base / p for p in ('target/zp_layout.s', 'frontend/basic.s', 'frontend/source.s',
    'compiler/session.s', 'compiler/arena.s', 'compiler/emitter.s', 'compiler/owner.s',
    'compiler/binding.s')]
sources += [pathlib.Path('docs/experiments/issue-890/state.s')]
sources += [base / p for p in ('runtime/primitives.s', 'runtime/arithmetic.s', 'target/sim65_adapter.s')]
objects = []
for i, source in enumerate(sources):
    obj = out / f'{i}.o'
    subprocess.run(['ca65', '-t', 'sim6502', str(source), '-o', str(obj)], check=True)
    objects.append(str(obj))
image = out / 'measure.prg'
labels = out / 'measure.lbl'
subprocess.run(['ld65', '-t', 'sim6502', '-Ln', str(labels), '-m', str(out / 'measure.map'),
                '-o', str(image), *objects, 'sim6502.lib'], check=True)
symbols = {}
for line in labels.read_text().splitlines():
    parts = line.split()
    if len(parts) >= 3:
        symbols[parts[2].lstrip('.')] = int(parts[1], 16)

cases = [
 ('B=@L(I)', 'B=@(I)&255', 'B=@(I)', [1]),
 ('B=@H(I)', 'B=((@(I)&$FF00)/256)&255', 'B=@(I)', [2]),
 ('@L=I,1', '@=I,(@(I)&$FF00)|1', '@=I,1', [3]),
 ('@H=I,1', '@=I,(@(I)&255)|$0100', '@=I,1', [4]),
 ('@L=I,@L(I)+1', '@=I,(@(I)&$FF00)|((@(I)+1)&255)', '@=I,@(I)+1', [1,3]),
 ('@H=I,@L(I)', '@=I,(@(I)&255)*257', '@=I,@(I)', [1,4]),
 ('@L=I,(@L(I)+1)/2', '@=I,(@(I)&$FF00)|(((@(I)&255)+1)/2)', '@=I,(@(I)+1)/2', [1,3]),
]

def run(source, case, mode, patches=()):
    data = source.encode('ascii')
    frame = struct.pack('<H', len(data)) + data
    frame += b''.join(bytes(p) for p in patches) + bytes([255, case, mode])
    p = subprocess.run(['sim65', '-c', '-x', '200000000', str(image)], input=frame, capture_output=True)
    match = re.search(rb'(\d+) cycles', p.stderr + p.stdout)
    chunk = re.sub(rb'\d+ cycles\s*$', b'', p.stdout)
    if p.returncode or not match or not chunk.endswith(b'\x60'):
        raise RuntimeError((source, case, mode, p.returncode, p.stdout, p.stderr))
    return int(match.group(1)), chunk

def calls(chunk):
    # The compiler's ordinary statement templates are immediate LDA/LDX,
    # JSR and trailing RTS. Reject any unexpected instruction.
    pos = 0
    found = []
    while pos < len(chunk):
        op = chunk[pos]
        if op in (0xa9, 0xa2): size = 2
        elif op == 0x20:
            size = 3
            found.append((pos, chunk[pos+1] | chunk[pos+2] << 8))
        elif op == 0x60 and pos == len(chunk)-1: size = 1
        else: raise ValueError((pos, chunk.hex(), hex(op)))
        pos += size
    return found

def peak(chunk):
    # Relative to the lower sentinel, count Cells, not machine stack bytes.
    effects = {'rt_load_reg': 1, 'rt_push': 1, 'rt_store_reg': -1,
               'rt_load_storage': 0, 'experiment_load_low': 0, 'experiment_load_high': 0,
               'rt_store_storage': -2, 'experiment_store_low': -2, 'experiment_store_high': -2,
               'rt_add': -1, 'rt_and': -1, 'rt_or': -1, 'rt_mul': -1, 'rt_div': -1}
    by_address = {symbols[name]: effect for name, effect in effects.items()}
    depth = high = 0
    for _, addr in calls(chunk):
        depth += by_address[addr]
        assert depth >= 0
        high = max(high, depth)
    assert depth == 0
    return high

results = []
for case, (label, old, new, selectors) in enumerate(cases):
    es, ec = run('', case, 0)
    er, ec2 = run('', case, 1)
    assert ec == ec2 == b'\x60'
    cal = er-es
    for kind, source in [('old', old), ('candidate', new)]:
        _, original = run(source, case, 0)
        callsites = calls(original)
        storage = [(offset, addr) for offset, addr in callsites if addr in
                   (symbols['rt_load_storage'], symbols['rt_store_storage'])]
        patches = []
        if kind == 'candidate':
            assert len(storage) == len(selectors), (label, storage, selectors)
            for (offset, addr), selector in zip(storage, selectors):
                assert addr == symbols['rt_load_storage' if selector <= 2 else 'rt_store_storage']
                patches.append((offset, selector))
        _, checked = run(source, case, 2, patches)
        skip, a = run(source, case, 0, patches)
        execute, b = run(source, case, 1, patches)
        assert checked == a == b
        expected = bytearray(original)
        for offset, selector in patches:
            name = ('experiment_load_low', 'experiment_load_high', 'experiment_store_low', 'experiment_store_high')[selector-1]
            expected[offset+1:offset+3] = struct.pack('<H', symbols[name])
        assert b == expected
        results.append((label, kind, source, len(b)-1, peak(b), skip, execute, es, er, cal,
                        execute-skip-cal, b.hex(), str(patches)))
with (out / 'results.csv').open('w', newline='') as f:
    writer = csv.writer(f, lineterminator='\n')
    writer.writerow(('operation','form','source','bytes','stack_peak_above_sentinel','skip','run','empty_skip','empty_run','calibration','cycles','hex_with_rts','patches'))
    writer.writerows(results)
for row in results: print(row)

# Positive high-byte extraction complements the negative $ABCD case.
old = cases[1][1]
candidate = cases[1][2]
run(old, 7, 2)
_, unpatched = run(candidate, 7, 0)
[(offset, address)] = [(o, a) for o, a in calls(unpatched) if a == symbols['rt_load_storage']]
run(candidate, 7, 2, [(offset, 2)])
print('positive high-byte correctness: passed')
