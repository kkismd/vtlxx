"""Build one common update; shells differ only by setup, input, sync and probes."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
EXP=HERE.parent
sys.path.insert(0,str(EXP/'slots'))
from source import source,storage,initialize
# Real restart layout, deliberately not imported from the fixture oracle.
SPAWN=[(20,20,1,1,0),(84,20,1,1,0),(148,20,3,1,0),(228,20,3,1,0),
       (20,52,0,1,0),(0,0,0,0,None),(0,0,0,0,None)]
def game():
    common=source('packed').split('; update (request --')[0]
    sh=(EXP/'shots/owner.vtl').read_text()
    # Mark actual events at #945's accepted spawn / kill sites, including
    # shots which hit immediately, not just requests or final ACTIVE changes.
    for at,probe in [('@=.POSX+K,X @=.POSY+K,Y @=.DIR','@=.EVENT,@(.EVENT)|(K-4)'),
                     ('@=.LIVE+G,0','@=.EVENT,@(.EVENT)|4')]:
        assert sh.count(at)==1
        sh=sh.replace(at,probe+' '+at)
    return (common+'.SCORE := 20\n.PAD := 21\n.PREV := 22\n.PHASE := 23\n.EVENT := 24\n'
            +storage('packed',sh)+'\n&=restart [\n'+initialize('packed',SPAWN)
            +'@=.SCORE,0 @=.PHASE,0\n]\n'+storage('packed',(HERE/'owner.vtl').read_text())+'\n')
def setup(rows, score, phase, prev):
    return initialize('packed',rows)+f'@=.SCORE,{score} @=.PHASE,{phase} @=.PREV,{prev} @=.PAD,{prev} @=.EVENT,0\n'
def cells(rows,score,phase,event,pad):
    return [0,*[x+y*256 for x,y,d,a,r in rows],*[d+a*256 for x,y,d,a,r in rows],
            *[r for x,y,d,a,r in rows[:5]],score,pad,pad,phase,event]

