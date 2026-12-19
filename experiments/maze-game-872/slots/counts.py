"""A separate print-only build. Event strings describe the accesses in the
following straight-line fragment (lower case read; upper case write).
Instrument actual dispatch, branches and procedure entries, not the timed image.
"""
from collections import Counter
import struct
import subprocess

from expected import CENTER,FIRST,IDLE
from source import initialize,source,storage


def echo(events):
    return f'?="{events}" ?=()\n'


def counted(mode):
    body = source(mode)
    def replace(old,new):
        nonlocal body
        old,new = storage(mode,old),storage(mode,new)
        assert body.count(old)==1,old
        body = body.replace(old,new)
    for proc in ('tile','choose','move','step','nearest'):
        entry = '&='+proc+' ['
        replace(entry,entry+'\n'+echo(proc))
    # Each event is emitted on the path that actually evaluates the access.
    for old,events in [
        ('%=@(.LIVE+L)', 'a'),
        ('P=@(.POSX+L) Q=@(.POSY+L)', 'xy'),
        ('A=@(.POSX+K) B=@(.POSY+K) C=@(.DIR+K) H=@(.REM+K)', 'xydr'),
        ('I=@(.POSX) J=@(.POSY)', 'xy'),
        ('@=.POSX+K,A @=.POSY+K,B @=.DIR+K,C @=.REM+K,H','XYDR'),
        ('move=@(.POSX+K),@(.POSY+K),Z','xy'),
        ('@=.POSX+K,A @=.POSY+K,B @=.DIR+K,Z','XYD')]:
        replace(old,echo(events)+old)
    replace('Z=~ K=0','Z=~ K=0\n'+echo('a'))
    replace('    ]\n    K=1','    ] [ '+echo('skip')+' ]\n    K=1')
    replace('%=@(.LIVE+K) [ actor=() ]',
            echo('a')+'%=@(.LIVE+K) [ actor=() ] [ '+echo('skip')+' ]')
    return body


def check_counts(mode,out,image):
    inactive = [(x,y,d,0,r) for x,y,d,a,r in IDLE]
    items = []
    for tag,rows,d,reads,writes,calls in (
            ('center',CENTER,1,(11,11,4,8,4),(5,5,5,0,4),(1,4,4,18,1,0)),
            ('inside',FIRST,1,(5,5,4,5,4),(5,5,5,0,4),(1,4,0,2,0,0)),
            ('wall-skip',IDLE,0,(2,2,1,8,1),(0,0,0,0,0),(1,0,0,1,1,3)),
            ('all-skip',inactive,0,(0,0,0,5,0),(0,0,0,0,0),(0,0,0,0,0,5))):
        # Print trace first, then count groups without reproducing the owner.
        src = counted(mode) + initialize(mode,rows) + f'update={d}\n'
        data = src.encode('ascii')
        run = subprocess.run(['sim65','-x','200000000',str(image)],
                             input=struct.pack('<H',len(data))+data,capture_output=True,check=True)
        tagpath = out/f'{mode}-{tag}-counts'
        tagpath.with_suffix('.vtl').write_bytes(data)
        tagpath.with_suffix('.stdout').write_bytes(run.stdout)
        c = Counter()
        routines = ('move','step','choose','tile','nearest','skip')
        for event in run.stdout.decode('ascii').splitlines():
            if event in routines: c[event]+=1
            else:
                assert event and set(event)<=set('xydarXYDAR'),event
                c.update(event)
        actual = tuple(c[k] for k in ('x','y','d','a','r','X','Y','D','A','R',*routines))
        assert actual==(*reads,*writes,*calls),(mode,tag,actual)
        items.append(','.join(map(str,(mode,tag,*actual))))
    return items
