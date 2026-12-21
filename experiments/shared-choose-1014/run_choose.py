"""#1036 isolated step/choose transfer. Use #1035 B, including its source rewrites."""
from pathlib import Path
import subprocess as sp
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'shared-tile-input-1014'))
import run_shared as shared
from run_shared import ROOT,old,prev,load,static,read,sha,digest,state,put

BASE='2ad48bfa5b7c35fdfe439d419b1c113f61ef917a'
PINS={r['condition']:r for r in read(shared.HERE/'evidence/roms.csv') if r['variant']=='B'}
SIM={r['case']:r for r in read(shared.HERE/'evidence/sim.csv') if r['variant']=='B'}

def change(s):
    def edit(s,start,end,edits):
        pre,b=s.split(start);b,post=b.split(end,1)
        for a,c in edits:
            assert b.count(a)==1,a
            b=b.replace(a,c)
        return pre+start+b+end+post
    s=edit(s,'; choose (','; step (',[
        ('x y dir gx gy -- selected).',' -- ); zero-extended X/Y/D/I/J in, selected direction in N.'),
        ('Direct X,Y,D,I,J,N,O,PL,QL,WL;', 'Reads X/Y/I/J, updates D/N/O/PL/QL/WL;'),
        ('    J=~ I=~ D=~ Y=~ X=~\n',''),('    ~=N\n','')])
    return edit(s,'; step (','; Independent-Cell',[('choose=AL,BL,CL,IL,JL E=~',
        'XL=AL YL=BL DL=CL XH=0 YH=0 DH=0 choose=() E=N')])

def game(v):
    a=shared.game('B')
    return a if v=='A' else change(a)

def measure(out,v):
    par=out/v; load.prepare(par)
    d=par/'both'; tree,cli=static.build('inline',d)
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
    if v=='A':assert net=={1:24661,2:12390}
    load.costrom(d,v,cli,body,par/'evidence',net)
    print(v,net,flush=True)

if __name__=='__main__':
    assert __debug__
    for f in (shared.HERE/'run_shared.py',shared.HERE/'evidence/roms.csv',shared.HERE/'evidence/sim.csv',shared.step.SRC,static.HERE/'compiler.patch'):
        assert f.read_bytes()==sp.check_output(['git','show',BASE+':'+str(f.relative_to(ROOT))],cwd=ROOT)
    out=Path(sys.argv[1]).resolve();out.mkdir(exist_ok=True)
    for phase in sys.argv[2:] or ['A','B','report']:
        if phase in ('A','B'):measure(out,phase)
        elif phase=='report':
            from report_choose import collect
            collect(out)
        else:raise ValueError(phase)
