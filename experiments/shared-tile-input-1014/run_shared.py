"""Measure the private caller contract with #1033's B as the frozen A."""
from pathlib import Path
import subprocess as sp
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'actor-step-1014'))
import run_step as step
from run_step import ROOT, old, prev, load, static, read, sha, digest, state, put

BASE = 'abc3a330cfe252944ecd52b388bac6fc4d98827d'
PINS = {r['condition']: r for r in read(step.HERE/'evidence/roms.csv') if r['variant']=='B'}
SIM = {r['case']: r for r in read(step.HERE/'evidence/sim.csv') if r['variant']=='B'}

def change(s):
    def owner(name, edits):
        nonlocal s
        left, tail = s.split('  &='+name+' [')
        body, tail = tail.split('\n  ]',1)
        for old_text, new_text, count in edits:
            assert body.count(old_text)==count,(name,old_text)
            body=body.replace(old_text,new_text)
        s=left+'  &='+name+' ['+body+'\n  ]'+tail
    owner('tile',[('\n    V=~\n    W=~','',1)])
    clear='WH=0 VH=0 '
    forms=[('PL,QL','WL=PL VL=QL ',2),('WL,QL','VL=QL ',2),
           ('WL,VL','',2),('PL,VL','WL=PL ',2)]
    owner('move',[('tile='+args,setup+clear+'tile=()',n) for args,setup,n in forms])
    owner('option',[('R=~ M=~ tile=()','tile=()',1)])
    owner('choose',[('option='+('XL,WL' if i%2==0 else 'WL,YL')+f',{i},QL',
                     ('VL=WL WL=XL ' if i%2==0 else 'VL=YL ')+clear+
                     f'M={i} RL=QL RH=0 option=()',1) for i in range(4)])
    for name in ('fire','advance'):
        owner(name,[('tile=XL,YL G=~','WL=XL VL=YL '+clear+'tile=() G=~',1)])
    return s.replace('; option (px py direction reduces --).','; option ( -- ); W/V/M/R inputs.').replace(
        'tile consumes the two remaining arguments;', 'tile reads W/V and returns one flag;')

def game(v):
    a=step.game('B')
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
    if v=='A':assert net=={1:32246,2:13592}
    load.costrom(d,v,cli,body,par/'evidence',net)
    print(v,net,flush=True)

if __name__=='__main__':
    assert __debug__
    for f in (step.HERE/'run_step.py',step.HERE/'evidence/roms.csv',step.HERE/'evidence/sim.csv',step.SRC,static.HERE/'compiler.patch'):
        assert f.read_bytes()==sp.check_output(['git','show',BASE+':'+str(f.relative_to(ROOT))],cwd=ROOT)
    out=Path(sys.argv[1]).resolve();out.mkdir(exist_ok=True)
    for phase in sys.argv[2:] or ['A','B','report']:
        if phase in ('A','B'):measure(out,phase)
        elif phase=='report':
            from report_shared import collect
            collect(out)
        else:raise ValueError(phase)
