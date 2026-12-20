"""Independent bounded fixtures; probe-only replacements are never in the cost ROM."""
from pathlib import Path
from measure_state import output, execute

def bounds(out,body,img,depth,stage):
    # Original formal game, fixed maze. Read-only single-call sequences.
    # Each row checks prefix/depth after the returns have been consumed.
    def batch(label,src,rows):
        text,expected=src,[]
        for action,expr,want in rows:
            text+='~=$1234\n'+action+'\n'+output(*expr,f':({depth})','~',f':({depth})')
            expected.append(','.join(str(n if n<32768 else n-65536) for n in (*want,2,4660,1)))
        execute(out,'bounds-'+label,text,expected,img)
    rows=[]
    for x,y,want in [(0,0,0),(255,223,0),(16,16,1),(15,16,0)]:
        rows.append((f'tile={x},{y} Z=~',['Z'],[want]))
    # Reuse frozen #942 footprint-checked cases (including first/second wall).
    moves=Path(__file__).resolve().parents[2]/'maze-game-872/move/expected.txt'
    for l in moves.read_text().splitlines():
        if not l or l.startswith('#'): continue
        x,y,d,px,py,s=map(int,l.split())
        rows.append((f'move={x},{y},{d} Z=~ B=~ A=~',['A','B','Z'],[px,py,s]))
    for x,y,d,i,j,want in [(20,20,1,20,27,1),(20,20,1,20,28,1),(20,20,1,20,29,2),
                            (20,52,1,36,36,0),(20,20,3,36,20,2),(4,4,1,4,4,4)]:
        rows.append((f'choose={x},{y},{d},{i},{j} Z=~',['Z'],[want]))
    for args,want in [((20,20,1,0,36,36,0),(21,20,1,15,1)),
                      ((24,20,1,12,36,36,0),(25,20,1,11,1)),
                      ((25,20,1,11,36,36,1),(24,20,3,4,1)),
                      ((4,4,3,0,4,4,0),(4,4,3,0,0))]:
        rows.append(('step='+','.join(map(str,args))+' G=~ H=~ C=~ B=~ A=~',['A','B','C','H','G'],want))
    # fire (20,20)+4 is already in #998. Last open pixel before a wall:
    # (30,35)->(31,35) succeeds then (32,35) is wall; no second publication.
    for x,y,d,ex,ey in [(255,30,1,255,30),(0,30,3,0,30),(30,223,2,30,223),(30,0,0,30,0),
                         (31,35,1,31,35),(30,35,1,31,35)]:
        rows.append((f'@L=6,{x} @H=6,{y} @L=13,{d} @H=13,1 K=5 advance=()',
                    ['@(6)','@(13)','K'],[ey*256+ex,d,5]))
    batch('game',body,rows)

    if stage!='coords': return
    # Separate numerical range/order probe. Record the full incoming Cells
    # and deliberately clobber W/V after use, as a caller cannot retain them.
    start=body.index('  &=tile ['); end=body.index('\n  ]',start)+4
    stub='''  &=tile [
    V=~ W=~
    @=100+@(90),W @=110+@(90),V @=90,@(90)+1
    T=@(90) W=$FFFE V=$FFFD ~=@(120+T)
  ]'''
    instrumented=body[:start]+stub+body[end:]
    def observes(action,expr,values,points,responses):
        init='@=90,0 '+ ' '.join(f'@={121+i},{v}' for i,v in enumerate(responses))
        # Check count and order; stale entries past the count are irrelevant.
        for j,(x,y) in enumerate(points):
            expr.extend([f'@({100+j})',f'@({110+j})']);values.extend([x,y])
        return init+'\n'+action,expr+['@(90)'],values+[len(points)]
    rows=[]
    # Screen-edge boxes may be walls in the fixed maze; these are local
    # numeric probes for the ABI preconditions, not reachable game states.
    for x,y,d,pts,ex,ey in [(248,0,0,[],248,0),(248,216,1,[],248,216),
                             (248,216,2,[],248,216),(0,216,3,[],0,216),
                             (248,1,0,[(248,0),(255,0)],248,0),
                             (247,216,1,[(255,216),(255,223)],248,216),
                             (248,215,2,[(248,223),(255,223)],248,216),
                             (1,216,3,[(0,216),(0,223)],0,216)]:
        rows.append(observes(f'move={x},{y},{d} Z=~ B=~ A=~',['A','B','Z'],[ex,ey,int(bool(pts))],pts,[1,1]))
    for resp in ([0,1],[1,0]):
        rows.append(observes('move=247,216,1 Z=~ B=~ A=~',['A','B','Z'],[247,216,0],
                             [(255,216),(255,223)][:1+resp[0]],resp))
    for x,y in [(15,15),(16,16),(239,207),(240,208)]:
        pts=[(x+dx,y+dy) for dx,dy in [(0,-16),(16,0),(0,16),(-16,0)] if 0<=x+dx<=255 and 0<=y+dy<=223]
        rows.append(observes(f'choose={x},{y},1,0,0 Z=~',['Z'],[4],pts,[0]*4))
    for x,y,d in [(255,30,1),(0,30,3),(30,223,2),(30,0,0)]:
        rows.append(observes(f'@L=6,{x} @H=6,{y} @L=13,{d} @H=13,1 K=5 advance=()',
                             ['@(6)','@(13)'],[y*256+x,d],[],[1]))
    rows.append(observes('@L=1,248 @H=1,216 @H=8,1 @H=13,0 K=5 fire=()',[],[],[(252,220)],[0]))
    batch('probe',instrumented,rows)

    # Extract the private option boolean in a non-cost copy. The independent
    # model compares full Manhattan distances; no byte midpoint formula is reused.
    site='R=~ M=~ tile=()'
    assert instrumented.count(site)==1
    scored=instrumented.replace(site,'R=~ M=~ @=140+M,R tile=()')
    rows=[]
    for dx,dy in [(0,-1),(1,0),(0,1),(-1,0)]:
        for delta in (7,8,9):
            i,j=100+dx*delta,100+dy*delta
            points=[(100,84),(116,100),(100,116),(84,100)]
            closer=[int(abs(i-a)+abs(j-b)<delta) for a,b in points]
            rows.append(observes(f'choose=100,100,1,{i},{j} Z=~',
                                 [f'@({140+k})' for k in range(4)],closer,points,[0]*4))
    batch('midpoints',scored,rows)
