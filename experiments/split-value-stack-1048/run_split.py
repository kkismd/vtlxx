"""Experimental split of the private value stack; no changes to the game."""
import os, subprocess as sp, sys
from pathlib import Path
from unittest.mock import patch
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'tile-option-inline-1014'))
import run_inline as base
from run_inline import ROOT, old, prev, load, read, sha, put, state
PIN='57bbe717a9c9665568229c5057ebed8de7a4d6ba'
PINS={r['condition']:r for r in read(base.HERE/'evidence/roms.csv') if r['variant']=='B'}
SIM={r['case']:r for r in read(base.HERE/'evidence/sim.csv') if r['variant']=='B'}

def build(v,d):
    tree,cli=base.build('B',d)
    if v=='B':
        sp.run(['git','apply',HERE/'compiler.patch'],cwd=tree,check=True)
        sp.run(['cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target'],cwd=tree,check=True)
        prev.native(cli,d,'?=42',0,'42',env=dict(os.environ,PATH=str(d/'bin')+os.pathsep+os.environ['PATH']))
    return tree,cli

def measure(out,v):
    par=out/v
    load.prepare(par)
    d=par/'both';tree,cli=build(v,d);body=base.game('B')
    orig,setup,supply=old.supplier(3);sim=d/'sim'
    with patch.object(prev.sim,'game',lambda:body),patch.object(prev.sim,'setup',setup),patch.object(prev.terrain,'ROOT',tree):
        prev.sim.verify(sim)
    assert {f.stem for f in sim.glob('*.vtl')}==SIM.keys() and len(SIM)==15
    for name,pin in SIM.items():
        assert sha(sim/(name+'.vtl'))==pin['source_sha']
        assert sha(sim/(name+'.stdout'))==pin['stdout_sha']
    (d/'compile.txt').write_text(prev.probe_compile(par/'observer/bin/sim65',sim/'correctness.prg',sim)+'\n')
    obs=d/'observer-src';obs.mkdir()
    text=(prev.nesrun.HERE/'observe.lua').read_text()
    assert text.count('tile=first and 22 or 6')==1
    (obs/'observe.lua').write_text(text.replace('tile=first and 22 or 6','tile=6'))
    assert len(PINS)==len(old.MODES)==18
    for mode,key,pad,late in old.MODES:
        src=supply(key,pad,late);assert src.startswith(orig)
        full=body+src[len(orig):];n=d/'nes'/mode
        with patch.object(prev.nes_game,'nes_source',lambda *args:full),patch.object(prev.nesrun,'HERE',obs):
            prev.nesrun.check(cli,n,key,pad,late)
        assert sha(n/'game.vtl')==PINS[mode]['source_sha']
        if v=='A':assert sha(n/'game.nes')==PINS[mode]['rom_sha']
        if mode in ('cost','pad','late'):load.repeat(n,{},pad)
    lines=(d/'nes/cost/observed.txt').read_text().splitlines()
    net={int(e['update']):int(e['net']) for e in map(state.fields,[l for l in lines if l.startswith('EXACT ')])}
    if v=='A':assert net=={1:16338,2:10868}
    attribution(d,v,net)
    print(v,net,flush=True)

def attribution(d,v,net):
    import site_windows
    from contextlib import nullcontext
    ctx=nullcontext()
    if v=='B':
        # The old private condition probe inspects live operands in RAM.
        # Only change its physical decoder; preserve every predicate/oracle.
        q=d/'observer-src'
        s=(site_windows.EXP/'condition.lua').read_text()
        before='local p=depth+1+(rd(depth)-1-i)*2\n return rd(p)+256*rd(p+1)'
        assert s.count(before)==1
        (q/'condition.lua').write_text(s.replace(before,'local p=depth+rd(depth)-i\n return rd(p)+256*rd(p+16)'))
        ctx=patch.object(site_windows,'EXP',q)
    with ctx:load.costrom(d,v,d/'tree/target/debug/vtlxx6502',base.game('B'),d.parent/'evidence',net)

if __name__=='__main__':
    assert __debug__
    for f in [base.HERE/'run_inline.py',base.HERE/'evidence/roms.csv',base.HERE/'evidence/sim.csv']:
        assert f.read_bytes()==sp.check_output(['git','show',PIN+':'+str(f.relative_to(ROOT))],cwd=ROOT)
    out=Path(sys.argv[1]).resolve();out.mkdir(exist_ok=True)
    for phase in sys.argv[2:] or ['A','B','report']:
        if phase in ('A','B'):measure(out,phase)
        elif phase=='report':
            from split_report import collect
            collect(out)
        else:raise ValueError(phase)
