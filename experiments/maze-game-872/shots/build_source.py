"""Reuse the #944 field renderer/initializer, but no character owner or move."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'slots'))
from source import BASE,FIELDS,storage,initialize,tile_source,output,execute
from terrain import sim65_cli
from fixtures import scenario

def source(count=False):
    constants=''.join(f'  .{f} := {i}\n' for f,i in zip(FIELDS,BASE['packed']))
    code=(HERE/'owner.vtl').read_text()
    if count:
        # Each event is on the actual path, immediately before the indicated
        # operation (one token per logical read/write, not CPU bus traffic).
        for fragment,event in [
            ('&=hit [','scan'),('%=@(.LIVE+L)','candidate'),
            ('P=@(.POSX+L)','box'),('tile=X,Y','tile'),
            ('%=D&1 [ %=D==1','step'),('X=@(.POSX+K)','bullet-xy-dir'),
            ('@=.LIVE+G,0 @=.SCORE','writes2'),
            ('@=.POSX+K,X @=.POSY+K,Y @=.DIR','writes3'),
            ('@=.LIVE+K,0','write'),('@=.LIVE+K,1','write'),('@=.POSX+K,X ]','write'),
            ('@=.POSY+K,Y ]','write')]:
            assert fragment in code,fragment
            log=('?="point:" '+output('X','Y') if event=='tile' else '')+'?="'+event+'" ?=() '
            if fragment=='&=hit [': code=code.replace(fragment,fragment+' '+log)
            else: code=code.replace(fragment,log+fragment)
    return constants+'  .SCORE := 20\n'+tile_source('C')+storage('packed',code)

def setup(state):
    rows,score=state
    return initialize('packed',rows)+f'@=.SCORE,{score}\n'

if __name__=='__main__':
    states,requests=scenario(sys.argv[1])
    print(source()+setup(states[0])+''.join(f'shots={x},{y}\n' for x,y in requests))
