"""One integration A/B: #1020 unchanged versus the two #1022 assignment forms."""
from pathlib import Path
import os
import sys
import subprocess as sp
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
PREV=HERE.parent/'const-assignment-1006'
sys.path.insert(0,str(PREV))
import run_const as prior
from run_const import run_load, prev, old, read, sha, put
FIXED='87b1a6e05dc69d8663ed9bbc75db6b880ca5af61'
VARIANTS=('base','direct')
PINS={(r['condition'],r['file']):r['sha256'] for r in read(PREV/'evidence/inputs-rom.csv') if r['variant']=='const'}
def build(variant,d):
    tree,cli=prior.build('const',d)
    if variant=='direct':
        sp.run(['git','apply',HERE/'compiler.patch'],cwd=tree,check=True)
        sp.run(['cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target'],cwd=tree,check=True)
        prev.native(cli,d,'?=42',0,'42',env=dict(os.environ,PATH=str(d/'bin')+os.pathsep+os.environ['PATH']))
    return tree,cli
def measure(variant,out):
    d=out/variant
    run_load.prepare(d)
    with patch.object(run_load,'build',lambda _,p:build(variant,p)):
        run_load.measure('both',d)
    for mode,*_ in old.MODES:
        dir=d/'both/nes'/mode
        assert sha(dir/'game.vtl')==PINS[mode,'game.vtl']
        if variant=='base':assert sha(dir/'game.nes')==PINS[mode,'game.nes']
if __name__=='__main__':
    assert __debug__
    for f in ('run_const.py','compiler.patch','evidence/inputs-rom.csv'):
        path=PREV/f
        assert path.read_bytes()==sp.check_output(['git','show',FIXED+':'+str(path.relative_to(HERE.parents[1]))],cwd=HERE.parents[1])
    out=Path(sys.argv[1]).resolve()
    out.mkdir(exist_ok=True)
    for phase in (sys.argv[2:] or [*VARIANTS,'report']):
        if phase in VARIANTS:measure(phase,out)
        elif phase=='report':
            from report_direct import collect
            collect(out)
        else:raise ValueError(phase)
