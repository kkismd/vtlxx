"""#998: two game bodies, one fixed compiler, identical #990 shells and oracles."""
import csv
import hashlib
import json
import platform
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
EXP = HERE.parents[1]
sys.path.insert(0, str(EXP/'compare-875/integration'))
import measure_conditions_game as previous
from measure_conditions_game import prev, old, repeat, sha, PATCHES, EXP as COMPARE
from game_cases import INIT, CASES, snapshots
from check import output, execute

BASE_ROM = 'e4f48efd84c207be70545b09e67ced6fad94496b1d162ad7f764ab8d33e1c562'


def game():
    """Only the game body. Append unchanged #978 setup / #959 NES shell."""
    return (HERE/'state.vtl').read_text(encoding='ascii')


def poison_checks(out, body, setup, image, depth):
    # Independent constants, not produced by either compiled program.
    # Ally at (84,20); enemies (148,20),(228,20),(20,52): 64,144,96.
    # Right is a legal non-reverse improving step. Either missing upper clear
    # makes distances exceed the initial 512, so the ally would not move.
    prefix = '~=$1234\n'
    guard = (f':({depth})', '~', f':({depth})')
    cases = [
        ('ally', setup(INIT,37,0,0),
         'K=1 A=$4200 B=$4600 I=$9900 J=$8900 C=$9300 H=$9700 P=$8400 Q=$8700 W=$AA55 actor=()',
         ('@(2)','@(9)','@(16)','K'), (20*256+85,257,15,1)),
        # Player at (20,20), right spawn at (24,24); slot5 initially free.
        # Preserve the earlier event bit and packed live/direction. Observe J
        # in this path: a stale upper byte can alias the same storage slot.
        ('fire', setup(INIT,37,0,0)+'@=.EVENT,2\n',
         'K=5 J=$9900 W=$AA55 fire=()',
         ('@(6)','@(13)','@(.EVENT)','@(.SCORE)','K','J'), (24*256+24,257,3,37,5,0)),
        # Tile leaves W holding nonzero x=24, not the vertical direction mask.
        # A down shot in this open tile advances twice on Y, never on X.
        ('down-shot', setup(INIT,37,0,0)+'@L=6,24 @H=6,24 @L=13,2 @H=13,1\n',
         'K=5 D=$9700 W=$AA55 advance=()',
         ('@(6)','@(13)','@(.EVENT)','@(.SCORE)','K'), (26*256+24,258,0,37,5)),
    ]
    # Use the specified last-enemy geometry, but 255 points initially.
    # A kill and clear in this update add 100 and accumulate masks 4 | 32.
    (rows,_,phase,last),_=CASES['last-hit']
    state=list(next(snapshots('last-hit'))); state[1]=355
    cases.append(('score',setup(rows,255,phase,last),'game=0',
                  tuple(f'@({i})' for i in range(25)), tuple(prev.sim.cells(*state))))
    for key,init,action,expr,values in cases:
        execute(out,'local-'+key,body+init+prefix+action+'\n'+output(*expr,*guard),
                [','.join(map(str,(*values,2,4660,1)))],image)


def fields(line):
    return dict(field.split('=',1) for field in line.split() if '=' in field)


def run(out):
    previous.check_tools()
    out.mkdir(parents=True,exist_ok=False)
    ev=out/'evidence'; ev.mkdir()
    tree,_,_,cli=previous.build(out/'C3',True)
    original,setup,nes=old.supplier(3)
    s4=previous.s4()
    assert s4.encode()==(HERE/'S4.vtl').read_bytes()
    assert sha(HERE/'S4.vtl')==previous.S4
    nes_input=nes('load',False,False)
    assert nes_input.startswith(original)
    headings=('stage','update','net','wall','nmi','nmi_count','sample','frame',
              'min_sp_hex','peak_cells','choose','tile','hit','source_bytes','game_bytes',
              'shell_bytes','driver_bytes','table_bytes','arena_used','arena_reserved')
    times=[]; simout=[]; obs=[]; ids=[platform.python_version()]
    for tool,flag in [('ca65','-V'),('ld65','-V'),('sim65','-V'),('cargo','--version')]:
        ids.append(subprocess.check_output([tool,flag],stderr=subprocess.STDOUT,text=True).strip())
    ids+=['C2 base '+old.BASE,*[f'{sha(p)}  {p.relative_to(previous.ROOT)}'
                                for p in [*PATCHES,COMPARE/'direct/compiler.patch']]]
    ids += [f'{sha(out/p)}  {p}' for p in ('C3/raw.bin','C3/nes/cross.bin','C3/sim/correctness.prg')]
    import os
    exe=Path(os.environ['MESEN_AGENT'])
    for f in [Path(os.environ['MESEN_ARCHIVE']),exe,exe.with_name('MesenCore.so')]:
        ids.append(f'{sha(f)}  {f.name}')
    for name,body in [('S4',s4),('state',game())]:
        d=out/name; sim=d/'sim'; cost=d/'cost'
        with patch.object(prev.sim,'game',lambda: body),patch.object(prev.sim,'setup',setup),patch.object(prev.terrain,'ROOT',tree):
            prev.sim.verify(sim)
        im=sim/'correctness.prg'; depth=prev.labels(im.with_suffix('.lbl'))['rt_depth']
        poison_checks(sim,body,setup,im,depth)
        for f in sorted(sim.glob('*.stdout')):
            simout += [name+'/'+f.stem,f.read_text().rstrip()]
        for f in sorted(sim.glob('*.vtl')):
            assert f.read_text().startswith(body)
            ids.append(f'{sha(f)}  {f.relative_to(out)}')
        src=body+nes_input[len(original):]
        with patch.object(prev.nes_game,'nes_source',lambda *args:src):
            prev.nesrun.check(cli,cost,'load',False,False)
        assert (cost/'game.vtl').read_text()==src
        lines=repeat(cost,{},False)
        m=json.loads((cost/'addresses.json').read_text())
        sizes={k:m['stops'][k]-addr for k,addr in m['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        used=m['driverEnd']-m['arena'];gamebytes=sum(sizes.values())-shell
        h=list(map(fields,[l for l in lines if l.startswith('HANDOFF ')]))
        xs=list(map(fields,[l for l in lines if l.startswith('EXACT ')]))
        assert len(xs)==len(h)==2
        for t,(x,v) in enumerate(zip(xs,h),1):
            net=int(x['net']);assert net==int(x['wall'])-int(x['nmi'])==int(v['bodyCPU'])
            assert int(x['update'])==t and [int(v[k]) for k in ('choose','tile','hit')]==([4,22,4] if t==1 else [0,6,4])
            if name=='S4':
                assert net==(181167 if t==1 else 105423)
                assert sha(cost/'game.nes')==BASE_ROM
            times.append((name,t,net,x['wall'],x['nmi'],x['count'],v['sample'],v['frame'],v['minSP'],
                          v['maxDepth'],v['choose'],v['tile'],v['hit'],len(body.encode()),gamebytes,
                          shell,m['driverEnd']-m['driver'],480,used,24576))
        ids+= [f'{hashlib.sha256(body.encode()).hexdigest()}  {name} body',
               *[f'{sha(p)}  {p.relative_to(out)}' for p in [cost/'game.vtl',cost/'game.nes',cost/'cross.bin']]]
        obs += [name,*[l for l in lines if l.startswith(('BEFORE ','EXACT ','HANDOFF ','WAIT ','VTLXX_'))]]
        (ev/f'{name}-addresses.json').write_text(json.dumps(m,sort_keys=True,indent=1)+'\n')
    with (ev/'cost.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(headings);w.writerows(times)
    for fn,data in [('identity',ids),('sim',simout),('trace',obs)]:
        (ev/(fn+'.txt')).write_text('\n'.join(data)+'\n')

if __name__=='__main__':
    run(Path(sys.argv[1]).resolve())
