"""Compare the pinned #1025 compiler against the isolated F-form patch."""
from pathlib import Path
import os
import sys
import subprocess as sp
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / 'direct-assignment-1022'
sys.path.insert(0, str(PREV))
import run_direct as prior
from run_direct import run_load, prev, old, read, sha, put

FIXED = '1f1027460cc642bcc5de034ad92c9dc6b5eec948'
VARIANTS = ('base', 'subtract')
PINS = {r['condition']: (r['source_sha'], r['rom_sha'])
        for r in read(PREV / 'evidence/roms.csv') if r['variant'] == 'direct'}


def build(variant, d):
    tree, cli = prior.build('direct', d)
    if variant == 'subtract':
        sp.run(['git', 'apply', HERE / 'compiler.patch'], cwd=tree, check=True)
        sp.run(['cargo', 'build', '--locked', '--bin', 'vtlxx6502',
                '--target-dir', tree / 'target'], cwd=tree, check=True)
        prev.native(cli, d, '?=42', 0, '42',
                    env=dict(os.environ, PATH=str(d / 'bin') + os.pathsep + os.environ['PATH']))
    return tree, cli


def measure(variant, out):
    d = out / variant
    run_load.prepare(d)
    with patch.object(run_load, 'build', lambda _, p: build(variant, p)):
        run_load.measure('both', d)
    for mode, *_ in old.MODES:
        n = d / 'both/nes' / mode
        assert sha(n / 'game.vtl') == PINS[mode][0]
        if variant == 'base':
            assert sha(n / 'game.nes') == PINS[mode][1], mode


if __name__ == '__main__':
    assert __debug__
    root = HERE.parents[1]
    for path in (PREV/'run_direct.py', PREV/'compiler.patch', PREV/'evidence/roms.csv',
                 HERE.parent/'byte-first-875/distance/distance.vtl'):
        assert path.read_bytes() == sp.check_output(
            ['git', 'show', FIXED + ':' + str(path.relative_to(root))], cwd=root), path
    out = Path(sys.argv[1]).resolve()
    out.mkdir(exist_ok=True)
    for phase in sys.argv[2:] or [*VARIANTS, 'report']:
        if phase in VARIANTS:
            measure(phase, out)
        elif phase == 'report':
            from report_subtract import collect
            collect(out)
            from check_frontend import stock_suite
            stock_suite(out)
        else:
            raise ValueError(phase)
