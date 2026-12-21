"""#1009: use #1007's frozen build, inputs, formal observers and independent oracle."""
import csv
import hashlib
import os
from pathlib import Path
import subprocess as sp
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'stack-transfer-1006'
sys.path.insert(0, str(OLD))
import run_transfer as prior
from run_transfer import dist, old, previous, prev, state, repeat, costrom, put, sha

FIXED = '8a19a6d1d214b8eab0add1c627ab16c08b0dd764'
VARIANTS = ('base','word','byte','both')
def read(p):
    with p.open() as f: return list(csv.DictReader(f))
PINS = {(r['condition'],r['file']): r['sha256'] for r in
        read(OLD/'evidence/inputs-rom.csv') if r['variant']=='both'}
EMITTER = Path('crates/vtlxx/6502/compiler/emitter.s')

def build(name,d):
    tree,cli = prior.build('both',d)
    if name != 'base':
        sp.run(['git','apply',HERE/'compiler.patch'],cwd=tree,check=True)
        path=tree/EMITTER
        # Select just the requested experiment arms, not assembler/CLI defaults.
        flags=''.join('DIRECT_'+k.upper()+' = 1\n' for k in ('word','byte') if name in (k,'both'))
        path.write_text(flags+path.read_text())
        sp.run(['cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target'], cwd=tree,check=True)
        prev.native(cli,d,'?=42',0,'42',env=dict(os.environ,PATH=str(d/'bin')+os.pathsep+os.environ['PATH']))
    return tree,cli

def measure(name,out):
    d=out/name
    tree,cli=build(name,d)
    original,setup,supply=old.supplier(3); body=dist.game()
    assert hashlib.sha256(body.encode()).hexdigest()==prior.HASHES['C body']
    sim=d/'sim'
    with patch.object(prev.sim,'game',lambda:body),patch.object(prev.sim,'setup',setup),patch.object(prev.terrain,'ROOT',tree):
        prev.sim.verify(sim)
    for f in sim.glob('*.vtl'): assert sha(f)==PINS['sim',f.name]
    image=sim/'correctness.prg'
    (d/'compile.txt').write_text(prev.probe_compile(out/'observer/bin/sim65',image,sim)+'\n')
    for mode,key,pad,late in old.MODES:
        if name not in ('base','both') and mode!='cost': continue
        src=supply(key,pad,late);assert src.startswith(original)
        full=body+src[len(original):]; rom=d/'nes'/mode
        with patch.object(prev.nes_game,'nes_source',lambda *args:full):
            prev.nesrun.check(cli,rom,key,pad,late)
        assert sha(rom/'game.vtl')==PINS[mode,'game.vtl']
        if name=='base': assert sha(rom/'game.nes')==PINS[mode,'game.nes']
        if mode in ('cost','pad','late'): repeat(rom,{},pad)
    ls=(d/'nes/cost/observed.txt').read_text().splitlines()
    net={int(f['update']):int(f['net']) for f in map(state.fields,[l for l in ls if l.startswith('EXACT ')])}
    if name=='base': assert net=={1:55085,2:25786}
    ev=out/'evidence'
    put(ev,name+'-categories.csv','variant update category cycles',costrom(d,name,cli,body,ev,net))
    print(name,net,flush=True)

def prepare(out):
    previous.check_tools()
    for p in [OLD/'push.patch',OLD/'store.patch',prior.INTEGRATION.parent/'distance/distance.vtl']:
        assert p.read_bytes()==sp.check_output(['git','show',FIXED+':'+str(p.relative_to(prior.ROOT))],cwd=prior.ROOT)
    out.mkdir(parents=True,exist_ok=False);(out/'evidence').mkdir()
    prev.tracer(out)

if __name__=='__main__':
    assert __debug__
    out=Path(sys.argv[1]).resolve()
    parts=sys.argv[2:] or ['prepare',*VARIANTS,'report']
    for part in parts:
        if part=='prepare': prepare(out)
        elif part in VARIANTS: measure(part,out)
        elif part=='report':
            from report_load import collect
            collect(out)
        else: raise SystemExit('unknown step '+part)
