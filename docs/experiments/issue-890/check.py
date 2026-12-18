"""Build and run the isolated helper and existing storage checks on sim65."""
from pathlib import Path
import subprocess
import sys

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
root = Path('crates/vtlxx/6502')
sources = [Path('docs/experiments/issue-890/state.s'),
           root / 'target/zp_layout.s', root / 'runtime/primitives.s',
           root / 'runtime/arithmetic.s', root / 'target/sim65_adapter.s']
objects = []
for number, source in enumerate(sources):
    obj = out / f'{number}.o'
    subprocess.run(['ca65', '-t', 'sim6502', '-I',
                    'docs/experiments/issue-890', str(source), '-o', str(obj)], check=True)
    objects.append(str(obj))
for name, fixture, definition, expected in [
    ('normal', 'docs/experiments/issue-890/check.s', 'CASE=0', 0),
    ('read-underflow', 'docs/experiments/issue-890/check.s', 'CASE=1', 1),
    ('write-underflow', 'docs/experiments/issue-890/check.s', 'CASE=2', 1),
    ('existing-storage', 'crates/vtlxx/tests/fixtures/sim65/runtime_storage.s', 'CASE=0', 0),
]:
    obj = out / f'{name}.o'
    image = out / f'{name}.prg'
    subprocess.run(['ca65', '-t', 'sim6502', '-D', definition, '-I',
                    'crates/vtlxx/tests/fixtures/sim65', fixture, '-o', str(obj)], check=True)
    subprocess.run(['ld65', '-t', 'sim6502', '-o', str(image),
                    str(obj), *objects, 'sim6502.lib'], check=True)
    result = subprocess.run(['sim65', '-x', '2000000', str(image)], capture_output=True)
    if result.returncode != expected or result.stdout or result.stderr:
        raise RuntimeError((name, expected, result.returncode, result.stdout, result.stderr))
    print(f'{name}: status {result.returncode} (expected {expected})')
