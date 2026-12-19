"""#944: independent row-by-row snapshots through the normal sim65 CLI."""
from pathlib import Path
import sys

from expected import (CENTER,FIRST,SECOND,TIE,TIE_END,FRESH,FRESH_END,IDLE,
                      CONTINUE,CONTINUE_END)
from source import BASE,ROOT,execute,initialize,output,source,storage
from terrain import sim65_cli
from counts import check_counts


def direct_map():
    # Directly enumerate the occupied pixels on the committed fixed map.
    rows = (ROOT/'terrain/maze.txt').read_text().splitlines()
    used = set()
    for x,y,_,_,_ in CENTER[:5]:
        box = {(x+i,y+j) for i in range(8) for j in range(8)}
        assert not (box & used)
        assert all(rows[b//16][a//16]=='1' for a,b in box)
        used.update(box)
    assert len(used)==5*64


def verify(out):
    direct_map()
    out.mkdir(parents=True,exist_ok=True)
    image,depth = sim65_cli(out)
    counts = ['mode,path,rx,ry,rd,ra,rr,wx,wy,wd,wa,wr,move,step,choose,tile,nearest,skip']
    for mode in BASE:
        for tag,initial,updates in (
                ('center',CENTER,[(1,FIRST),(1,SECOND)]),
                ('tie',TIE,[(1,TIE_END)]),
                ('fresh',FRESH,[(2,FRESH_END)]),
                ('noenemy-wall',IDLE,[(0,IDLE)]),
                ('continue-noenemy',CONTINUE,[(0,CONTINUE_END)])):
            code = source(mode)
            # Poison every physical Cell used by either layout and its guards;
            # probes below use numeric physical indices, not owner expressions.
            code += 'K=0\n^=100\n@=K,$5AA5 K=K+1 %=K<35 [ #=100 ]\n'
            code += initialize(mode,initial)
            checks = []
            def snapshot(rows):
                cells = [0x5AA5]*35
                for k,(x,y,d,a,r) in enumerate(rows):
                    if mode=='cell':
                        for base,val in zip((1,8,15,22),(x,y,d,a)):
                            cells[base+k] = val
                        if r is not None: cells[29+k] = r
                    else:
                        cells[1+k] = x+256*y
                        cells[8+k] = d+256*a
                        if r is not None: cells[15+k] = r
                checks.extend(str(v if v<32768 else v-65536) for v in cells)
                return ('K=0\n^='+str(101+len(checks))+'\n'+output('@(K)')+
                        'K=K+1 %=K<35 [ #='+str(101+len(checks))+' ]\n')
            code += snapshot(initial)
            for d,state in updates:
                code += f'~=$1234 update={d}\n' + output(f':({depth})','~',f':({depth})')
                checks.append('2,4660,1')
                code += snapshot(state)
            execute(out,mode+'-'+tag,code,checks,image)

        # This trace distinguishes tie, inactive nearer enemy, enemy movement
        # AFTER ally lock, slot traversal, and the actual arguments to step.
        code = source(mode,True)+initialize(mode,TIE)+'update=1\n'
        execute(out,mode+'-trace',code,
                ['0','1','2','3','4','2,20,20','1,20,20','2','2,37,20',
                 '3','3,37,20','4'],image)

        counts.extend(check_counts(mode,out,image))
        if mode=='packed':
            code = source(mode)+initialize(mode,CENTER)
            checks = []
            for fld,val,index,word in [('POSX',243,4,20*256+243),
                                       ('POSY',119,4,119*256+243),
                                       ('DIR',2,11,256+2),('LIVE',0,11,2)]:
                code += storage(mode,f'@=.{fld}+3,{val}\n') + output(f'@({index})')
                checks.append(str(word))
            execute(out,'packed-byte-writes',code,checks,image)
    (out/'counts.csv').write_text('\n'.join(counts)+'\n')
    print('Physical storage before/after, all seven slots, guard/unused space, prefix/depth,')
    print('target/dispatch trace and four independent packed-byte writes: OK')


if __name__=='__main__':
    verify(Path(sys.argv[1]).resolve())
