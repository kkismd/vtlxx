"""Check all packed state, score and guard Cells around every individual update."""
import csv
import struct
import subprocess
from collections import Counter
from pathlib import Path
import sys
from fixtures import CASES,scenario
from build_source import source,setup,execute,output,sim65_cli
def physical(state,guard=0x5aa5):
    rows,score=state
    cells=[guard]*35
    for k,(x,y,d,a,r) in enumerate(rows):
        cells[1+k]=256*y+x
        cells[8+k]=256*a+d
        if r is not None: cells[15+k]=r
    cells[20]=score
    return cells

# Manually counted control-flow expectations for the first update, separate
# from the independent physical states. tile, attempted steps, hit calls,
# examined enemy flags, active boxes, active-bullet XYZ reads, logical stores.
COUNTS={
 'idle':(0,0,0,0,0,0,0), 'pass-one':(2,2,2,6,6,1,2),
 'sustain':(4,4,4,12,12,2,4), 'wall-first':(1,1,0,0,0,1,1),
 'wall-second':(2,2,1,3,0,1,2), 'outside':(1,1,0,0,0,1,1),
 'hit-first':(1,1,1,1,1,1,4),'hit-second':(2,2,2,4,2,1,5),
 'spawn':(3,2,3,9,0,1,6),'spawn-hit':(1,0,1,1,1,0,5),
 'low-slot':(2,2,2,4,3,1,5),'same-enemy':(4,4,4,10,2,2,7),
 'negative-x':(1,1,0,0,0,1,1),
 'spawn-wall':(1,0,0,0,0,0,0),'spawn-outside':(1,0,0,0,0,0,0),
}
def verify(out):
    out.mkdir(parents=True,exist_ok=True)
    image,depth=sim65_cli(out)
    for name in CASES:
        states,requests=scenario(name)
        code=source()+'K=0\n^=100\n@=K,$5AA5 K=K+1 %=K<35 [ #=100 ]\n'+setup(states[0])
        checks=[]
        for n,state in enumerate(states):
            if n:
                x,y=requests[n-1]
                code+=f'~=$1234 shots={x},{y}\n'+output(f':({depth})','~',f':({depth})')
                checks.append('2,4660,1')
            label=101+n
            code+=f'K=0\n^={label}\n'+output('@(K)')+f'K=K+1 %=K<35 [ #={label} ]\n'
            checks.extend(str(v if v<32768 else v-65536) for v in physical(state))
        execute(out,name,code,checks,image)
    with (out/'counts.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(('case','tile','step','scan','candidate','box','bullet_xy_dir','writes'))
        for name,want in COUNTS.items():
            states,requests=scenario(name)
            x,y=requests[0]
            src=(source(True)+setup(states[0])+f'shots={x},{y}\n').encode('ascii')
            p=subprocess.run(['sim65','-x','200000000',str(image)],input=struct.pack('<H',len(src))+src,
                             capture_output=True,check=True)
            (out/(name+'-trace.txt')).write_bytes(p.stdout)
            events=p.stdout.decode().splitlines()
            points=[s[6:] for s in events if s.startswith('point:')]
            assert len(points)==want[0]
            # Final XY alone cannot tell a signed out-of-bounds point from
            # a truncation to the opposite (also blocked) outer wall.
            fixed={'outside':['256,24'],'negative-x':['-1,24'],'spawn-outside':['258,24'],
                   'wall-first':['240,24'],'wall-second':['239,24','240,24'],
                   'spawn':['36,24','37,24','38,24'],'hit-first':['40,24']}
            if name in fixed: assert points==fixed[name],(name,points)
            c=Counter(s for s in events if not s.startswith('point:'))
            assert not(c.keys()-{'tile','step','scan','candidate','box','bullet-xy-dir','write','writes3','writes2'}),c
            actual=tuple(c[k] for k in ('tile','step','scan','candidate','box','bullet-xy-dir'))+(c['write']+3*c['writes3']+2*c['writes2'],)
            assert actual==want,(name,actual,want)
            w.writerow((name,*actual))
    print(f'{len(CASES)} independent scenarios, {sum(len(v[1]) for v in CASES.values())} updates, {len(COUNTS)} path counts: OK')
if __name__=='__main__': verify(Path(sys.argv[1]).resolve())
