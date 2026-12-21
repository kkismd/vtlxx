"""Isolated post-execution observer; expectation from fixed map and game rules."""
import hashlib
from run_choose import game
from step_checks import isolated
from tile_checks import MAP,snapshot
from probes_const import CELLS,INIT,PREFIX,raw16,invoke,frame

DIR=((0,-1),(1,0),(0,1),(-1,0))
ROWS=MAP.read_text().splitlines()
SEED=dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ',CELLS))
STORE=bytes(i*59&255 for i in range(256))+bytes((i*133+9)&255 for i in range(256))
STORE_INIT=' '.join(f'@={i},${STORE[i]+256*STORE[256+i]:04X}' for i in range(256))
def low(w,b):return (w&0xff00)|b

def expected(x,y,di,i,j,blocked,seed):
    w=dict(seed,X=x,Y=y,D=di^2,I=i,J=j,N=4,O=0)
    for direction,(dx,dy) in enumerate(DIR):
        a,b=x+16*dx,y+16*dy
        if not (0<=a<256 and 0<=b<224):continue
        cell=b//16*16+a//16
        ok=int(ROWS[b//16][a//16]) and cell not in blocked
        improves=int(abs(a-i)+abs(b-j)<abs(x-i)+abs(y-j))
        score=(1 if direction==(di^2) else improves+2) if ok else improves
        w.update(P=low(w['P'],y+8*dy if dy else x+8*dx),Q=low(w['Q'],improves),
                 W=a,V=b,T=cell,M=direction,R=score)
        if ok and score>w['O']:w.update(N=direction,O=score)
    return w

def probe(d,v):
    img=snapshot(d);source=game(v).split('.SCORE :=')[0]
    rows=[]
    def run(label,body,setup,action,p,want,result=(),rc=0,omit=()):
        pre=PREFIX[:p]
        src=body+'\n'+INIT+' '+STORE_INIT+' '+setup+'\n'
        if p:src+='~='+','.join(map(str,pre))+'\n'
        status,b=invoke(img,frame(src+action));live=pre+list(result)
        assert status==rc and len(b)==597,(v,label,status,len(b))
        assert b[0]==len(live) and b[1:1+len(live)*2]==raw16(live),(label,b[:33],live)
        for c,value in want.items():
            if c in omit:continue
            at=33+2*(ord(c)-65)
            observed=int.from_bytes(b[at:at+2],'little')
            assert observed==value,(v,label,c,hex(observed),hex(value))
        assert b[85:]==STORE,(label,'storage')
        rows.append([v,label,p,rc,','.join(map(str,live)),''.join(sorted(set(want)-set(omit))),hashlib.sha256(STORE).hexdigest()])
    def assign(cells,vals):return ' '.join(f'{c}={n}' for c,n in zip(cells,vals,strict=True))
    def direct(x,y,di,i,j):
        if v=='A':return '',f'choose={x},{y},{di},{i},{j}'
        return assign('XYDIJ',(x,y,di,i,j)),'choose=()'
    cases=[
      ('tie',20,20,1,36,36),('reverse',20,20,3,36,20),
      ('low',4,4,1,4,4),('high',244,212,2,20,20),
      ('vertical-up',52,20,1,52,0),('vertical-down',52,20,1,52,100),
      ('mid-minus',20,20,1,20,27),('mid',20,20,1,20,28),('mid-plus',20,20,1,20,29),
      ('isolated',20,20,1,36,36),
      ('up',20,36,0,20,20),('right',20,20,1,36,20),('down',20,20,2,20,36),('left',36,20,3,20,20)]
    chosen=set()
    for label,x,y,di,i,j in cases:
        body=isolated(source) if label=='isolated' else source
        blocked={18,33} if label=='isolated' else set()
        w=expected(x,y,di,i,j,blocked,SEED); n=w['N'];chosen.add(n)
        if label=='isolated':assert n==4
        if label.startswith('vertical'):assert n==1
        setup,call=direct(x,y,di,i,j)
        for p in (0,3):
            run('choose-'+label+'-'+str(p),body,setup,call,p,w,(n,) if v=='A' else ())
        # Step starts with poison in X/Y/D and N/E high bytes. Assert all
        # 26 full Cells, including returned E and N, and unchanged storage.
        seed=dict(SEED,A=x,B=y,C=di,H=0,I=i,J=j,G=1)
        w=expected(x,y,di,i,j,blocked,seed)
        w['E']=n
        if n==4:w['G']=0
        else:
            dx,dy=DIR[n]
            w.update(A=x+dx,B=y+dy,C=n,H=15,G=1,F=15,
                     P=low(w['P'],x+dx),Q=low(w['Q'],y+dy))
        for p in (0,5):
            run('step-'+label+'-'+str(p),body,assign('ABCHIJG',(x,y,di,0,i,j,1)),'step=()',p,w)
    assert chosen==set(range(5)),chosen
    # H nonzero: numbers below give different data from every poisoned
    # choose work Cell. Test both normal progression and mid-segment reverse.
    for label,x,h,g,dirout,rem,a in [('continue',24,12,0,1,11,25),('reverse',25,11,1,3,4,24)]:
        w=dict(SEED,A=a,B=20,C=dirout,H=rem,I=36,J=36,G=1,E=dirout,F=rem,
               P=low(SEED['P'],a),Q=low(SEED['Q'],20))
        for p in (0,3,8):run('segment-'+label+'-'+str(p),source,assign('ABCHIJG',(x,20,1,h,36,36,g)),'step=()',p,w)
    args=(20,20,1,36,36);setup,call=direct(*args)
    if v=='A':
        # Four old real arguments fit; the fifth does not, before entry.
        run('fifth-input-overflow',source,setup,call,12,SEED,args[:4],2)
    else:
        w=expected(*args,set(),SEED)
        run('residual-prefix15',source,setup,call,15,w)
        # N/O initialized, first option receives up (20,4), W index has
        # no space; neither T nor any preceding prefix Cell is overwritten.
        w=dict(SEED,X=20,Y=20,D=3,I=36,J=36,N=4,O=0,P=low(SEED['P'],12),
               Q=low(SEED['Q'],0),W=20,V=4,M=0,R=0)
        run('residual-first-index-overflow',source,setup,call,16,w,rc=2)
    return rows
