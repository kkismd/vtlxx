"""#1019: frozen C3+load both, one 12-byte constant assignment experiment."""
from pathlib import Path
import os
import subprocess as sp
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / 'stack-transfer-load-1006'
sys.path.insert(0, str(PREVIOUS))
import run_load
from run_load import prev, old, read, sha, put

VARIANTS = ('base', 'const')
FIXED = 'd815d8f54385468129a03bbace5cb14e9675421a'
PINS = {(r['condition'], r['file']): r['sha256'] for r in
        read(PREVIOUS / 'evidence/inputs-rom.csv') if r['variant'] == 'both'}
base_build = run_load.build

def build(variant, cli_dir):
    tree, cli = base_build('both', cli_dir)
    if variant == 'const':
        sp.run(['git', 'apply', HERE / 'compiler.patch'], cwd=tree, check=True)
        sp.run(['cargo', 'build', '--locked', '--bin', 'vtlxx6502',
                '--target-dir', tree / 'target'], cwd=tree, check=True)
        prev.native(cli, cli_dir, '?=42', 0, '42', env=dict(os.environ, PATH=str(cli_dir / 'bin') + os.pathsep + os.environ['PATH']))
    return tree, cli

def measure(variant, out):
    d = out / variant
    if not d.exists():
        run_load.prepare(d)
    with patch.object(run_load, 'build', lambda _, p: build(variant, p)):
        run_load.measure('both', d)
    child = d / 'both'
    for mode, *_ in old.MODES:
        p = child / 'nes' / mode
        assert sha(p / 'game.vtl') == PINS[mode, 'game.vtl']
        if variant == 'base':
            assert sha(p / 'game.nes') == PINS[mode, 'game.nes']
    assert len(old.MODES) == 18

if __name__ == '__main__':
    out = Path(sys.argv[1]).resolve()
    for path in ('compiler.patch', 'evidence/inputs-rom.csv'):
        f = PREVIOUS / path
        assert f.read_bytes() == sp.check_output(
            ['git', 'show', FIXED + ':' + str(f.relative_to(HERE.parents[1]))],
            cwd=HERE.parents[1])
    out.mkdir(exist_ok=True)
    for phase in (sys.argv[2:] or [*VARIANTS, 'report']):
        if phase in VARIANTS:
            measure(phase, out)
        elif phase == 'report':
            from report_const import collect
            collect(out)
        else:
            raise SystemExit('invalid phase: ' + phase)
