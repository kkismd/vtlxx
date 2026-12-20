"""#1000: identical C3, initialization, stimulus, oracle and observer; change just the game."""
import csv
import json
import platform
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'coordinates'))
import measure_coords as coords
import measure_state as state
from measure_state import previous, prev, old, repeat, sha
from bounds import bounds
from distance_cases import stage_checks

BASE = 'f3b24161769ce75f9971fbebabd19b8f35da90e9c7331beada8600f552a95a2b'
BASE_ROM = 'f96b82d320381d423af7ebdd2d0c78b35cdcd859f6a47c0e2d9fa5888224a834'

def game():
    return (HERE/'distance.vtl').read_text(encoding='ascii')

def run(out):
    previous.check_tools()
    assert sha(coords.HERE/'coords.vtl') == BASE
    out.mkdir(parents=True, exist_ok=False)
    ev = out/'evidence'
    ev.mkdir()
    tree,_,_,cli = previous.build(out/'C3',True)
    s3,setup,nes = old.supplier(3)
    baseline_input = nes('load',False,False)
    assert baseline_input.startswith(s3)
    ids = ['Python '+platform.python_version(), 'C2 base '+old.BASE]
    import os, subprocess
    for exe, flag in [('ca65','-V'),('ld65','-V'),('sim65','-V'),('cargo','--version')]:
        ids.append(subprocess.check_output([exe,flag],stderr=subprocess.STDOUT,text=True).strip())
    for path in [*state.PATCHES,state.COMPARE/'direct/compiler.patch']:
        ids.append(f'{sha(path)}  {path.relative_to(previous.ROOT)}')
    agent = Path(os.environ['MESEN_AGENT'])
    for path in (agent,agent.with_name('MesenCore.so'),Path(os.environ['MESEN_ARCHIVE'])):
        ids.append(f'{sha(path)}  {path.name}')
    for path in ('C3/raw.bin','C3/nes/cross.bin','C3/sim/correctness.prg'):
        ids.append(f'{sha(out/path)}  {path}')
    times,obs,simout = [],[],[]
    for name, body in [('coords',coords.game()),('distance',game())]:
        sim,cost = out/name/'sim',out/name/'cost'
        with patch.object(prev.sim,'game',lambda:body),patch.object(prev.sim,'setup',setup),patch.object(prev.terrain,'ROOT',tree):
            prev.sim.verify(sim)
        im = sim/'correctness.prg'
        depth = prev.labels(im.with_suffix('.lbl'))['rt_depth']
        state.poison_checks(sim,body,setup,im,depth)
        bounds(sim,body,im,depth,'coords')  # Retain #999 probes on both copies.
        stage_checks(sim,body,im,depth,name=='distance')
        for f in sorted(sim.glob('*.stdout')):
            simout += [name+'/'+f.stem,f.read_text().rstrip()]
        for f in sorted(sim.glob('*.vtl')):
            ids.append(f'{sha(f)}  {f.relative_to(out)}')
        src = body+baseline_input[len(s3):]
        with patch.object(prev.nes_game,'nes_source',lambda *args:src):
            prev.nesrun.check(cli,cost,'load',False,False)
        assert (cost/'game.vtl').read_text()==src
        lines = repeat(cost,{},False)
        m = json.loads((cost/'addresses.json').read_text())
        sizes = {k:m['stops'][k]-v for k,v in m['entries'].items()}
        shell = sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        hand = [state.fields(l) for l in lines if l.startswith('HANDOFF ')]
        exact = [state.fields(l) for l in lines if l.startswith('EXACT ')]
        assert len(exact)==len(hand)==2
        for t,(x,v) in enumerate(zip(exact,hand),1):
            net = int(x['net'])
            assert int(x['update'])==t and net==int(x['wall'])-int(x['nmi'])==int(v['bodyCPU'])
            assert [int(v[k]) for k in ('choose','tile','hit')]==([4,22,4] if t==1 else [0,6,4])
            if name=='coords':
                assert net==(81530 if t==1 else 43989) and sha(cost/'game.nes')==BASE_ROM
            times.append((name,t,net,x['wall'],x['nmi'],x['count'],v['sample'],v['frame'],v['minSP'],v['maxDepth'],
                          v['choose'],v['tile'],v['hit'],len(body.encode()),sum(sizes.values())-shell,shell,
                          m['driverEnd']-m['driver'],480,m['driverEnd']-m['arena'],24576))
        ids += [f'{sha((coords.HERE/"coords.vtl") if name=="coords" else (HERE/"distance.vtl"))}  {name} body',
                *[f'{sha(f)}  {f.relative_to(out)}' for f in (cost/'game.vtl',cost/'game.nes',cost/'cross.bin')]]
        obs += [name,*[l for l in lines if l.startswith(('BEFORE ','EXACT ','HANDOFF ','WAIT ','VTLXX_'))]]
        (ev/f'{name}-addresses.json').write_text(json.dumps(m,sort_keys=True,indent=1)+'\n')
    with (ev/'cost.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow((state.HERE/'evidence/cost.csv').read_text().splitlines()[0].split(','))
        w.writerows(times)
    for fname,rows in [('identity',ids),('trace',obs),('sim',simout)]:
        (ev/(fname+'.txt')).write_text('\n'.join(rows)+'\n')

if __name__=='__main__':
    run(Path(sys.argv[1]).resolve())
