"""Use the fixed #1026 subtract compiler and its complete official workload."""
import os, sys, subprocess as sp
from pathlib import Path
from unittest.mock import patch
HERE = Path(__file__).resolve().parent
PREV = HERE.parent / 'simple-subtract-1022'
sys.path.insert(0, str(PREV))
import run_subtract as prior
from run_subtract import run_load, prev, old, read, sha, put
BASE = '915d27a514bab022ef6253f16a1b87470f86166e'
VARIANTS = ('base','inline')
PINS = {r['condition']: (r['source_sha'], r['rom_sha'])
        for r in read(PREV/'evidence/roms.csv') if r['variant']=='subtract'}

def build(variant, d):
    tree, cli = prior.build('subtract', d)
    if variant=='inline':
        sp.run(['git','apply',HERE/'compiler.patch'],cwd=tree,check=True)
        sp.run(['cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target'],cwd=tree,check=True)
        prev.native(cli,d,'?=42',0,'42',env=dict(os.environ,PATH=str(d/'bin')+os.pathsep+os.environ['PATH']))
    return tree, cli

def measure(variant,out):
    d=out/variant
    run_load.prepare(d)
    with patch.object(run_load,'build',lambda _,p:build(variant,p)):
        run_load.measure('both',d)
    for mode,*_ in old.MODES:
        n=d/'both/nes'/mode
        assert sha(n/'game.vtl')==PINS[mode][0]
        if variant=='base': assert sha(n/'game.nes')==PINS[mode][1],mode

if __name__=='__main__':
    assert __debug__
    for p in (PREV/'run_subtract.py',PREV/'compiler.patch',PREV/'evidence/roms.csv',HERE.parent/'byte-first-875/distance/distance.vtl'):
        assert p.read_bytes()==sp.check_output(['git','show',BASE+':'+str(p.relative_to(HERE.parents[1]))],cwd=HERE.parents[1])
    out=Path(sys.argv[1]).resolve();out.mkdir(exist_ok=True)
    for phase in sys.argv[2:] or [*VARIANTS,'report']:
        if phase in VARIANTS: measure(phase,out)
        elif phase=='report':
            from static_report import collect
            collect(out)
        else: raise ValueError(phase)
