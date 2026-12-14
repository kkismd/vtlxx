#!/usr/bin/env python3
"""Measure formal 6502 statements with #877's same-image run/skip method."""
import csv
import pathlib
import re
import struct
import subprocess
import sys

out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else '/tmp/vtlxx-883')
out.mkdir(parents=True, exist_ok=True)
base = pathlib.Path('crates/vtlxx/6502')
sources = [pathlib.Path('docs/experiments/issue-883/cycle_runner.s')] + [base / p for p in [
    'target/zp_layout.s', 'frontend/basic.s', 'frontend/source.s',
    'compiler/session.s', 'compiler/arena.s', 'compiler/emitter.s',
    'compiler/owner.s', 'compiler/binding.s', 'runtime/state.s',
    'runtime/primitives.s', 'runtime/arithmetic.s', 'target/sim65_adapter.s']]
objects = []
for i, src in enumerate(sources):
    obj = out / f'{i}.o'
    subprocess.run(['ca65', '-t', 'sim6502', str(src), '-o', str(obj)], check=True)
    objects.append(str(obj))
image = out / 'measure.prg'
subprocess.run(['ld65', '-t', 'sim6502', '-m', str(out / 'measure.map'), '-o', str(image), *objects, 'sim6502.lib'], check=True)
rows = [
    ('B=AL', 'B=A&$00FF', 'B=AL', '$1234', '0', '4660,52,4951'),
    ('B=AH', 'B=((A&$FF00)/256)&255', 'B=AH', '$ABCD', '0', '-21555,171,4951'),
    ('AL=1', 'A=(A&$FF00)|1', 'AL=1', '$1234', '0', '4609,0,4951'),
    ('AH=1', 'A=(A&$00FF)|$0100', 'AH=1', '$1234', '0', '308,0,4951'),
    ('AL=BL', 'A=(A&$FF00)|(B&$00FF)', 'AL=BL', '$1234', '$ABCD', '4813,-21555,4951'),
    ('AH=AL', 'A=(A&$00FF)*257', 'AH=AL', '$1234', '0', '13364,0,4951'),
    ('AL=AL+1', 'A=(A&$FF00)|((A+1)&$00FF)', 'AL=AL+1', '$12FF', '0', '4608,0,4951'),
]
def measure(source, case, flag, stem):
    encoded = source.encode('ascii')
    frame = struct.pack('<H', len(encoded)) + encoded + bytes([case, flag])
    run = subprocess.run(['sim65', '-c', '-x', '200000000', str(image)], input=frame, capture_output=True)
    (out / f'{stem}.stdout').write_bytes(run.stdout)
    (out / f'{stem}.stderr').write_bytes(run.stderr)
    (out / f'{stem}.status').write_text(f'{run.returncode}\n')
    match = re.search(rb'(\d+) cycles', run.stderr + run.stdout)
    dumped = re.sub(rb'\d+ cycles\n$', b'', run.stdout)
    if run.returncode or not match or not dumped.endswith(b'\x60'):
        raise RuntimeError((stem, run.returncode, run.stdout, run.stderr))
    return int(match.group(1)), dumped

skip, empty = measure('', 0, 0, 'empty-skip')
run, empty2 = measure('', 0, 1, 'empty-run')
assert empty == empty2 == b'\x60'
calibration = run - skip
results = []
for i, (label, old, new, a, b, expected) in enumerate(rows):
    for kind, source in [('old', old), ('new', new)]:
        # Separate observation run: identical statement, initial cells and sentinel.
        others = ''.join(f' {chr(67+j)}={100+j}' for j in range(24))
        observe = ''.join(f' ?="," ?={chr(67+j)}' for j in range(24))
        check_source = f'A={a} B={b}{others} ~=4951 {source} ?=A ?="," ?=B{observe} ?="," ?=~'
        expected_all = expected.rsplit(',', 1)[0] + ''.join(f',{100+j}' for j in range(24)) + ',4951'
        path = out / f'{i}-{kind}.vtl'
        path.write_text(check_source)
        check = subprocess.run(['target/debug/vtlxx6502', str(path), '--seed', '0'], capture_output=True)
        (out / f'{i}-{kind}-check.stdout').write_bytes(check.stdout)
        (out / f'{i}-{kind}-check.stderr').write_bytes(check.stderr)
        (out / f'{i}-{kind}-check.status').write_text(f'{check.returncode}\n')
        assert check.returncode == 0 and check.stdout.decode() == expected_all, (label, kind, check)
        s, sb = measure(source, i, 0, f'{i}-{kind}-skip')
        t, tb = measure(source, i, 1, f'{i}-{kind}-run')
        assert sb == tb
        results.append([label, kind, source, len(tb)-1, t-s-calibration, s, t, tb.hex()])
with (out / 'results.csv').open('w', newline='') as f:
    w = csv.writer(f); w.writerow(['operation','form','source','body_bytes','body_cycles','skip_total','run_total','chunk_hex']); w.writerows(results)
print(f'empty skip={skip} run={run} calibration={calibration}')
for row in results: print(row)
print('evidence:', out)
