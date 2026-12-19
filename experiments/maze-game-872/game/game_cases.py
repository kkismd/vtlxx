"""Fixed snapshots written before implementation. No game code generates them.
Rows (x,y,direction,live,remaining); snapshots also include score, phase,
event mask and both pad cells. Missing slots remain byte-for-byte unchanged.
Pad bits in serial order: A=1, B=2, Select=4, Start=8, U/D/L/R=16/32/64/128.
Events: player/ally accepted shot=1/2, kill=4, ally hit=8, death=16, win=32.
"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'slots'))
from expected import CENTER,FIRST,SECOND
def bullet(x, y, d=1, live=1): return (x,y,d,live,None)
def patched(rows, changes):
    r=list(rows)
    for i,v in changes.items(): r[i]=v
    return r
INIT=list(CENTER[:5])+[bullet(0,0,0,0),bullet(0,0,0,0)]
# Quiet enemy in a certified segment: x=141.. on its way to 132.
QUIET=patched(INIT,{1:(84,20,1,0,0),2:(141,20,3,1,9),
                     3:(228,20,3,0,0),4:(20,52,0,0,0)})
def enemy(x): return (x,20,3,1,x-132)
def qstep(p, extra=None):
    return {0:p,2:enemy(140),**(extra or {})}
# step=(pad,changed rows,score,phase,event). initial=(rows,score,phase,prev).
CASES={}
def case(key,rows,steps,score=37,phase=0,prev=0):
    CASES[key]=((rows,score,phase,prev),steps)
for key,initial,pad,player in [
    ('cancel',(20,20,1,1,0),192,(20,20,1,1,0)),
    ('heading-right',(20,20,1,1,0),160,(21,20,1,1,0)),
    ('heading-down',(20,20,2,1,0),160,(20,21,2,1,0)),
    ('horizontal-default',(20,20,0,1,0),160,(21,20,1,1,0)),
    ('outside-turn',(21,20,1,1,0),32,(21,20,1,1,0)),
    ('reverse',(21,20,1,1,0),64,(20,20,3,1,0))]:
    case(key,patched(QUIET,{0:initial}),[(pad,qstep(player),37,0,0)])
# Shooter at x=232..239 is legal. Shot spawns at 236; on update 2 it hits wall 240.
# Its slot is free on the third held frame: the distinct event detects wrong refire.
case('edges',patched(QUIET,{0:(232,20,1,1,0)}),[
    (1,{2:enemy(140),5:bullet(238,24)},37,0,1),
    (1,{2:enemy(139),5:bullet(239,24,1,0)},37,0,0),
    (1,{2:enemy(138)},37,0,0),(0,{2:enemy(137)},37,0,0),
    (1,{2:enemy(136),5:bullet(238,24)},37,0,1)])
NEAR=patched(QUIET,{0:(35,20,1,1,0),2:(41,20,3,1,5)})
case('last-hit',patched(NEAR,{5:bullet(38,24)}),[
     (0,{2:(40,20,3,0,4),5:bullet(40,24,1,0)},137,1,36)])
case('death',NEAR,[(0,{0:(35,20,1,0,0),2:(40,20,3,1,4)},37,2,16)])
case('edge-touch',patched(NEAR,{0:(32,20,1,1,0)}),[
    (0,{2:(40,20,3,1,4)},37,0,0)])
# Ally moves left onto enemy's box, facing away: no fire.
case('ally-hit',patched(NEAR,{0:QUIET[0],1:(35,20,3,1,15)}),
    [(0,{1:(34,20,3,0,14),2:(40,20,3,1,4)},37,0,8)])
# Ally moves right, sees enemy after actor update, then fires and advances.
case('ally-fire',patched(QUIET,{1:(85,20,1,1,15)}),
     [(0,{1:(86,20,1,1,14),2:enemy(140),6:bullet(92,24)},37,0,2)])
case('restart',patched(NEAR,{5:bullet(38,24)}),[
    (8,{},37,2,0),(0,{},37,2,0),
    (9,dict(enumerate(INIT)),0,0,0),
    (1,{**dict(enumerate(FIRST[1:5],1)),6:bullet(91,24)},0,0,2)],
    phase=2,prev=8)
# y=24 is the long legal corridor; both bullets pass all three live enemies.
# Same starting state as slots/CENTER except bullet rows. Pad right twice.
# First/second: move=1/1, actor=4/4, choose=4/0, nearest=1/0,
# step=4/4, tile=22/6 (18/2 character probes + 4 bullet probes),
# fire attempts=1/1 (ally, blocked by full slot), advance=2/2, hit=4/4.
case('load',patched(INIT,{5:bullet(40,24),6:bullet(100,24)}),[
    (128,{**dict(enumerate(FIRST[:5])),5:bullet(42,24),6:bullet(102,24)},37,0,0),
    (128,{**dict(enumerate(SECOND[:5])),5:bullet(44,24),6:bullet(104,24)},37,0,0)])
def snapshots(key):
    (rows,_,_,_),steps=CASES[key]
    for pad,changes,score,phase,events in steps:
        rows=patched(rows,changes)
        yield rows,score,phase,events,pad


# Same independent #944 positions as 'load', but actual fresh game, empty shots,
# score 0. Ally fires on update 1 and slot 6 remains occupied on update 2.
def boot_snapshots():
    return [(list(rows[:5])+[INIT[5],bullet(x,24)],0,0,ev,128)
            for rows,x,ev in ((FIRST,91,2),(SECOND,93,0))]
