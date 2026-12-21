"""#1039: an experimental byte seed, with the unmodified #1037 B game."""
from pathlib import Path
import os, sys, subprocess as sp
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'shared-choose-1014'))
import run_choose as prior
from run_choose import ROOT,old,prev,load,static,read,sha,digest,state,put
BASE='15864fb800da402ed4df32676875cbb87871a674'
PINS={r['condition']:r for r in read(prior.HERE/'evidence/roms.csv') if r['variant']=='B'}
SIM={r['case']:r for r in read(prior.HERE/'evidence/sim.csv') if r['variant']=='B'}
def game(v):return prior.game('B')

def build(v,d):
    tree,cli=static.build('inline',d)
    if v=='B':
        sp.run(['git','apply',HERE/'compiler.patch'],cwd=tree,check=True)
        sp.run(['cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target'],cwd=tree,check=True)
        prev.native(cli,d,'?=42',0,'42',env=dict(os.environ,PATH=str(d/'bin')+os.pathsep+os.environ['PATH']))
    return tree,cli

def measure(out,v):
    par=out/v; load.prepare(par)
    d=par/'both'; tree,cli=build(v,d)
    body=game(v); original,setup,supply=old.supplier(3)
    sim=d/'sim'
    with patch.object(prev.sim,'game',lambda:body),patch.object(prev.sim,'setup',setup),patch.object(prev.terrain,'ROOT',tree):
        prev.sim.verify(sim)
    assert {f.stem for f in sim.glob('*.vtl')}==SIM.keys() and len(SIM)==15
    for name,pin in SIM.items():
        src=(sim/(name+'.vtl')).read_text('ascii');assert src.startswith(body)
        assert digest(game('A')+src[len(body):])==pin['source_sha']
        assert sha(sim/(name+'.stdout'))==pin['stdout_sha']
    (d/'compile.txt').write_text(prev.probe_compile(par/'observer/bin/sim65',sim/'correctness.prg',sim)+'\n')
    assert len(PINS)==len(old.MODES)==18
    for mode,key,pad,late in old.MODES:
        src=supply(key,pad,late);assert src.startswith(original)
        tail=src[len(original):]
        assert digest(game('A')+tail)==PINS[mode]['source_sha']
        full=body+tail;n=d/'nes'/mode
        with patch.object(prev.nes_game,'nes_source',lambda *args:full):
            prev.nesrun.check(cli,n,key,pad,late)
        assert (n/'game.vtl').read_bytes()==full.encode()
        if v=='A':assert sha(n/'game.nes')==PINS[mode]['rom_sha'],mode
        if mode in ('cost','pad','late'):load.repeat(n,{},pad)
    lines=(d/'nes/cost/observed.txt').read_text().splitlines()
    net={int(e['update']):int(e['net']) for e in map(state.fields,[l for l in lines if l.startswith('EXACT ')])}
    if v=='A':assert net=={1:22192,2:12386}
    load.costrom(d,v,cli,body,par/'evidence',net)
    print(v,net,flush=True)

if __name__=='__main__':
    assert __debug__
    for f in (prior.HERE/'run_choose.py',prior.HERE/'evidence/roms.csv',prior.HERE/'evidence/sim.csv',static.HERE/'compiler.patch'):
        assert f.read_bytes()==sp.check_output(['git','show',BASE+':'+str(f.relative_to(ROOT))],cwd=ROOT)
    out=Path(sys.argv[1]).resolve();out.mkdir(exist_ok=True)
    for v in sys.argv[2:] or ['A','B','report']:
        if v in ('A','B'):measure(out,v)
        elif v=='report':
            from report_seed import collect
            collect(out)
        else:raise ValueError(v)
