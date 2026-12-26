"""Inputs and independent expected snapshots, generated before Mesen starts."""
from model import *

OPS=("sync","tick","player","actor","nearest","hit","sight","overlap","shots","advance","contacts","resolve")
NAMES=("tile","move","option","choose","step","nearest","actor","hit","impact","fire","advance","tryfire","shots","restart","decide","player","actors","sight","overlap","resolve","contacts","game")


def cases(fixed=False):
    rows=[]
    def add(tag,op,s,params=None,out=None,inject=True):
        params=params or {}
        before=s.copy(); out=out or {}
        if op=="sync":s.clear();s.update(spawn(params["pad"]))
        elif op=="tick":tick(s,params["pad"])
        elif op=="player":player(s)
        elif op=="actor":ai(s,params["K"])
        elif op=="nearest":
            k=nearest(s,params["A"],params["B"]);out={"E":k}
            if k!=7:out.update(I=s[k+1],J=s[k+48])
        elif op=="hit":out={"G":hit(s,params["X"],params["Y"])}
        elif op=="sight":out={"S":int(sight(s))}
        elif op=="overlap":out={"S":int(overlap(s,params["J"],params["P"],params["Q"]))}
        elif op=="shots":shots(s,params["F"],params["E"])
        elif op=="advance":advance(s,params["K"])
        elif op=="contacts":contacts(s)
        elif op=="resolve":resolve(s,params["G"],params["F"])
        rows.append([tag,OPS.index(op)+1,params,before if inject else {},s.copy(),out])

    # Identical legal local arrangements; no sight across different map cells.
    for label,r,full in [('four_centers',0,False),('mid',8,False),('eight_shots',8,True)]:
        s=spawn()
        for k,x in enumerate([20,84,132,164,196]):actor(s,k,x+(8 if r and k else 0),20,1,rem=r if k else 0)
        if full:
            for k in range(8):shot(s,k,26+k*12,26,1)
        s[25]=260
        add('local_'+label,'tick',s,{'pad':128})
    if fixed:return rows
    local_rows, rows = rows, []
    s=spawn()
    add('native_boot_held_A','sync',s,{'pad':1},inject=False)
    # First travel up the narrow column; turn right, queue up before a closed junction,
    # release, reverse and cancel later. Each capture is through physical $4016.
    for i,p in enumerate([1,17]+[16]*15+[128]+[0]*2+[16]+[0]*68+[64,128,0,129,129,0,129]+[0]*8):
        add('native_%03d'%i,'tick',s,{'pad':p},inject=False)
    add('native_restart','sync',s,{'pad':129},inject=False)
    add('native_after_restart','tick',s,{'pad':129},inject=False)
    rows.extend(local_rows)
    for seam in (256,512):
        for d in (1,3):
            for op in ('player','actor','advance','tick'):
                s=spawn();x=seam-1 if d==1 else seam
                if op=='player' or op=='tick':
                    actor(s,0,x,180,d);s[25]=260;s[21]=128 if d==1 else 64
                if op=='actor':actor(s,3,x,180,d,rem=8)
                if op=='advance':shot(s,7,x,180,d)
                par={'K':3} if op=='actor' else {'K':7} if op=='advance' else {'pad':s[21]} if op=='tick' else {}
                add(f'seam_{op}_{x}_{d}',op,s,par)
    # Long forward and reverse are explicitly restricted player-only,
    # not natural full-game traversal. Keep every other state untouched.
    s=spawn();actor(s,0,20,180,1);s[21]=128
    for i in range(720):
        if i==0:s[21]=128
        add('route_right_%03d'%i,'player',s,inject=i==0)
    s[21]=64
    for i in range(720):
        add('route_left_%03d'%i,'player',s,inject=i==0)
    # Two short reserved-heading traces: moving east through a closed northern
    # junction, cancel by returning to east; at the right wall continue with
    # A (firing follows the real heading), then reverse immediately.
    s=spawn();actor(s,0,36,180,1);s[25]=260;s[26]=1
    for i,pad in enumerate((16,128,0)):
        s[21]=pad
        add('cancel_direction_'+str(i),'player',s)
    s=spawn();actor(s,0,744,180,1);s[25]=260;s[26]=1
    for i,pad in enumerate((128,0,64,0)):
        s[21]=pad
        add('wall_reversal_'+str(i),'player',s)
    # Poison all owned cells before restart, except captured pad high bytes,
    # which are scene-owned zero-extended values.
    s=dict.fromkeys(OWN,0xbeef);s[21]=s[22]=239
    add('poison_restart','sync',s,{'pad':9})
    for k,(coords,lives) in enumerate([([20,516,740],[1,1,1]),([244,276,740],[1,1,1]),([260,276,740],[0,1,1]),([20,516,740],[0,0,0])]):
        s=spawn()
        for j,x in enumerate(coords):actor(s,j+2,x,180,3,lives[j])
        add('target_'+str(k),'nearest',s,{'A':260,'B':180})
    for x,y in ((260,180),(267,187),(268,180),(260,188),(259,180),(260,179),(516,180)):
        s=spawn();actor(s,2,260,180,3);actor(s,3,260,180,3)
        add(f'point_{x}_{y}','hit',s,{'X':x,'Y':y})
        actor(s,0,x,y,1)
        add(f'contact_{x}_{y}','overlap',s,{'P':260,'Q':180,'J':0})
    for d,x,y in [(1,516,180),(3,20,180),(0,260,20),(2,260,196),(0,516,20),(1,20,180),(1,260,180),(1,372,84)]:
        s=spawn();actor(s,1,260,180,d);actor(s,2,x,y,3)
        for k in (3,4):s[8+k]&=255
        # Last configuration deliberately spans walls, but sights along a row.
        if (x,y)==(372,84):actor(s,1,20,84,1)
        add(f'sight_{d}_{x}_{y}','sight',s)
    for i,(x,y,d) in enumerate([(0,180,3),(767,180,1),(20,0,0),(20,223,2),(16,180,3),(17,180,3),(260,180,1)]):
        s=spawn();s[8]&=255;shot(s,0,x,y,d)
        add('advance_'+str(i),'advance',s,{'K':0})
    for tag,used,req,live in [('both_full',list(range(8)),(1,1),1),('only_ally',[0,1,2,3],(1,1),1),('only_player',[4,5,6,7],(1,1),1),('reuse',[0,2,4,6],(1,1),1),('dead_owner',[0,4],(1,1),0)]:
        s=spawn()
        for k in used:shot(s,k,36+k*10,180,1)
        actor(s,0,20,180,1,live);actor(s,1,228,180,1,live)
        add(tag,'shots',s,{'F':req[0],'E':req[1]})
    s=spawn();actor(s,0,256,180,1);actor(s,1,256,180,1);actor(s,2,260,180,1)
    add('duplicate_immediate','shots',s,{'F':1,'E':1})
    s=spawn();actor(s,2,260,180,1);shot(s,2,258,180,1);shot(s,3,258,180,1)
    add('duplicate_advance','shots',s,{'F':0,'E':0})
    for label in ('dead_and_ally','win','both_flags'):
        s=spawn()
        if label=='dead_and_ally':actor(s,0,260,180,1);actor(s,1,260,180,1);actor(s,2,260,180,3)
        if label=='win':
            for k in (2,3,4):s[8+k]&=255
        add(label,'resolve' if label=='both_flags' else 'contacts',s,{'G':1,'F':1} if label=='both_flags' else {})
        add(label+'_freeze','tick',s,{'pad':255},inject=False)
        add(label+'_restart','sync',s,{'pad':255},inject=False)
    return rows
