"""#1041: inline the verified tile statements at exactly one source occurrence."""
from pathlib import Path
from unittest.mock import patch
import re, sys, subprocess as sp
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'tile-byte-result-1014'))
import run_result as result
from run_result import ROOT,seed,prev,old,load,read,sha,state,put
BASE='eb0086b8748fd564de36437a9466d6d7b48fab39'
PINS={r['condition']:r for r in read(result.HERE/'evidence/roms.csv') if r['variant']=='B'}
SIM={r['case']:r for r in read(result.HERE/'evidence/sim.csv') if r['variant']=='B'}

def change(s):
    defs=list(re.finditer(r'(?m)^  &=tile \[\n    ([^\n]+)\n  \]$',s))
    assert len(defs)==1
    body=defs[0][1];assert body==result.TILE_BODY
    opts=list(re.finditer(r'(?ms)^  &=option \[\n(.*?)^  \]$',s));assert len(opts)==1
    option=opts[0][1];oldcall='    tile=()\n'
    assert option.count(oldcall)==1 and option.startswith(oldcall+'    %=TL [')
    p=opts[0].start(1)+option.index(oldcall)+4
    b=s[:p]+body+s[p+len('tile=()'):]
    assert [o for o,_,_ in result.inventory(b)[1]]==['move']*8+['fire','advance']
    return b

def game(v):
    a=result.game('B')
    return a if v=='A' else change(a)

def build(v,d):return result.build('B',d)

def measure(out,v):
    par=out/v;load.prepare(par);d=par/'both'
    tree,cli=build(v,d);body=game(v);original,setup,supply=old.supplier(3);sim=d/'sim'
    with patch.object(prev.sim,'game',lambda:body),patch.object(prev.sim,'setup',setup),patch.object(prev.terrain,'ROOT',tree):
        prev.sim.verify(sim)
    assert {f.stem for f in sim.glob('*.vtl')}==SIM.keys() and len(SIM)==15
    for name,pin in SIM.items():
        src=(sim/(name+'.vtl')).read_text('ascii');assert src.startswith(body)
        assert seed.digest(game('A')+src[len(body):])==pin['source_sha']
        assert sha(sim/(name+'.stdout'))==pin['stdout_sha']
    (d/'compile.txt').write_text(prev.probe_compile(par/'observer/bin/sim65',sim/'correctness.prg',sim)+'\n')
    # Only the literal count of physical subroutine entries changes in the observer.
    obs=d/'observer-src';obs.mkdir();template=(prev.nesrun.HERE/'observe.lua').read_text()
    token='tile=first and 22 or 6';assert template.count(token)==1
    (obs/'observe.lua').write_text(template if v=='A' else template.replace(token,'tile=6'))
    assert len(PINS)==len(old.MODES)==18
    for mode,key,pad,late in old.MODES:
        src=supply(key,pad,late);assert src.startswith(original)
        tail=src[len(original):];assert seed.digest(game('A')+tail)==PINS[mode]['source_sha']
        full=body+tail;n=d/'nes'/mode
        with patch.object(prev.nes_game,'nes_source',lambda *args:full),patch.object(prev.nesrun,'HERE',obs):
            prev.nesrun.check(cli,n,key,pad,late)
        assert (n/'game.vtl').read_bytes()==full.encode()
        if v=='A':assert sha(n/'game.nes')==PINS[mode]['rom_sha']
        if mode in ('cost','pad','late'):load.repeat(n,{},pad)
    lines=(d/'nes/cost/observed.txt').read_text().splitlines()
    net={int(e['update']):int(e['net']) for e in map(state.fields,[l for l in lines if l.startswith('EXACT ')])}
    if v=='A':assert net=={1:16530,2:10868}
    load.costrom(d,v,cli,body,par/'evidence',net)
    print(v,net,flush=True)

if __name__=='__main__':
    assert __debug__
    for f in [result.HERE/'run_result.py',result.HERE/'evidence/roms.csv',result.HERE/'evidence/sim.csv',seed.HERE/'compiler.patch']:
        assert f.read_bytes()==sp.check_output(['git','show',BASE+':'+str(f.relative_to(ROOT))],cwd=ROOT)
    out=Path(sys.argv[1]).resolve();out.mkdir(exist_ok=True)
    for phase in sys.argv[2:] or ['A','B','report']:
        if phase in ('A','B'):measure(out,phase)
        elif phase=='report':
            from report_inline import collect
            collect(out)
        else:raise ValueError(phase)
