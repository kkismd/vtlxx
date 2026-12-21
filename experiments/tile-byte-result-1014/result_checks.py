"""Independent fixed-map expectations, read after execution by a private adapter."""
import hashlib
import itertools
from run_result import game
from tile_checks import MAP,snapshot
from probes_const import CELLS,INIT,PREFIX,raw16,invoke,frame

DIR=((0,-1),(1,0),(0,1),(-1,0))
ROWS=MAP.read_text().splitlines()
def tile(x,y):return int(ROWS[y//16][x//16])
def index(x,y):return y//16*16+x//16
def lo(old,value):return old&0xff00|value

def probe(d,v):
    img=snapshot(d); source=game(v); initial=dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ',CELLS))
    original=[(i*59&255)+256*((i*133+9)&255) for i in range(256)]
    rows=[]
    def run(label,kind,action,expected,stack=(),p=3,store=original,after=None,rc=0):
        body=source[:source.index('\n  ]',source.index('  &='+kind+' ['))+4]
        seed=INIT+' '+' '.join(f'@={i},${x:04X}' for i,x in enumerate(store))
        pre=PREFIX[:p]
        setup='~='+','.join(map(str,pre)) if p else ''
        status,b=invoke(img,frame(body+'\n'+seed+'\n'+setup+'\n'+action))
        assert status==rc and len(b)==597,(v,label,status,b[:32])
        values=pre+list(stack)
        assert b[0]==len(values) and b[1:1+2*len(values)]==raw16(values),(v,label,values,b[:33])
        for c,n in expected.items():
            off=33+2*(ord(c)-65)
            assert int.from_bytes(b[off:off+2],'little')==n,(v,label,c,n,b[off:off+2].hex())
        dest=store if after is None else after
        assert b[85:]==bytes(z&255 for z in dest)+bytes(z>>8 for z in dest),(v,label,'storage')
        rows.append((v,label,p,rc,','.join(map(str,values)),''.join(sorted(expected)),hashlib.sha256(b[85:]).hexdigest()))
    def returned(x,y):return index(x,y) if v=='A' else tile(x,y)
    def call(x,y):return f'W={x} V={y} tile=()'
    for x,y in ((0,0),(15,15),(16,16),(239,207),(240,208),(255,223),(52,20)):
        want=dict(initial,W=x,V=y,T=returned(x,y))
        for p in (0,15 if v=='A' else 16):
            run(f'tile-{x}-{y}-prefix{p}','tile',call(x,y),want,[tile(x,y)] if v=='A' else [],p)
    if v=='A':
        run('full-first-real-index','tile',call(52,20),dict(initial,W=52,V=20),p=16,rc=2)
    else:
        # Tile itself uses no stack; a real following push still fails.
        run('full-next-real-push','tile',call(52,20)+' ~=TL',dict(initial,W=52,V=20,T=tile(52,20)),p=16,rc=2)
    for x,y,di,gx,gy in [
        (52,20,1,52,0),(52,20,1,52,100),(20,20,1,20,27),(20,20,1,20,28),(20,20,1,20,29),
        (20,52,1,36,36),(20,20,3,36,20),(4,4,1,4,4),(244,212,2,20,20),
        *[(100,116,di,100+dx*9,116+dy*9) for di,(dx,dy) in enumerate(DIR)]]:
        want=dict(initial,X=x,Y=y,D=di^2,I=gx,J=gy,N=4,O=0)
        for direction,(dx,dy) in enumerate(DIR):
            a,b=x+16*dx,y+16*dy
            if not(0<=a<256 and 0<=b<224): continue
            improves=int(abs(a-gx)+abs(b-gy)<abs(x-gx)+abs(y-gy))
            score=(1 if direction==(di^2) else improves+2) if tile(a,b) else improves
            want.update(P=lo(initial['P'],y+8*dy if dy else x+8*dx),Q=lo(initial['Q'],improves),
                        W=a,V=b,T=returned(a,b),M=direction,R=score)
            if tile(a,b) and score>want['O']:want.update(N=direction,O=score)
        if (x,y)==(52,20):assert want['N']==1
        run(f'choose-{x}-{y}-{di}-{gx}-{gy}','choose',f'X={x} Y={y} D={di} I={gx} J={gy} choose=()',want)
    # Use an independent leading-edge / full footprint model. Pick first-wall,
    # second-wall and passage examples for each direction, starting on open boxes.
    def footprint(x,y):return all(tile(x+i,y+j) for i in range(8) for j in range(8))
    found={}
    for (di,(dx,dy)),(x,y) in itertools.product(enumerate(DIR),itertools.product(range(8,242),range(8,210))):
        if all((di,out) in found for out in ('pass','first','second')):continue
        if not footprint(x,y):continue
        a,b=x+dx,y+dy
        pts=([(a,b+(7 if dy>0 else 0)),(a+7,b+(7 if dy>0 else 0))] if dy else
             [(a+(7 if dx>0 else 0),b),(a+(7 if dx>0 else 0),b+7)])
        out='first' if not tile(*pts[0]) else 'second' if not tile(*pts[1]) else 'pass'
        found.setdefault((di,out),(x,y,a,b,pts))
    assert len(found)==12
    for (di,out),(x,y,a,b,pts) in found.items():
        q=pts[0] if out=='first' else pts[1]
        want=dict(initial,D=di,X=x,Y=y,P=lo(initial['P'],a),Q=lo(initial['Q'],b),W=q[0],V=q[1],T=returned(*q))
        if out!='first':want['S']=tile(*q)
        ok=int(footprint(a,b));assert ok==(out=='pass')
        run(f'move-{di}-{out}-{x}-{y}','move',f'move={x},{y},{di}',want,[a if ok else x,b if ok else y,ok])
    for di,(x,y) in enumerate(((20,0),(248,20),(20,216),(0,20))):
        want=dict(initial,D=di,X=x,Y=y,P=lo(initial['P'],x),Q=lo(initial['Q'],y))
        run(f'move-{di}-skip','move',f'move={x},{y},{di}',want,[x,y,0])
    # fire launches from player corner+4. Live flags and storage are known,
    # so hit finds no active enemy; do not assert dead procedure-local scratch.
    for x,y in ((20,20),(0,0),(248,216)):
        store=[0]*256;store[1]=x+256*y;store[8]=257
        dest=store.copy()
        if tile(x+4,y+4):
            dest[6]=(x+4)+256*(y+4);dest[13]=257;dest[24]=1
        want={k:n for k,n in initial.items() if k not in 'JXYGWVTABLPQRS'}
        want.update(K=5,V=y+4,T=returned(x+4,y+4),X=lo(initial['X'],x+4),Y=lo(initial['Y'],y+4),G=7 if tile(x+4,y+4) else 0)
        run(f'fire-{x}-{y}','fire','K=5 fire=()',want,store=store,after=dest)
    for x,y,di in ((20,20,1),(31,35,1),(30,35,1),(255,30,1),(0,30,3),(30,223,2),(30,0,0)):
        store=[0]*256;store[6]=x+256*y;store[13]=di+256
        dest=store.copy();a,b=x,y;dx,dy=DIR[di];point=None;g=initial['G']
        for _ in range(2):
            a+=dx;b+=dy
            if not(0<=a<256 and 0<=b<224):dest[13]=di;break
            point=(a,b)
            if not tile(a,b):dest[13]=di;g=0;break
            dest[6]=a+256*b;g=7
        want={k:n for k,n in initial.items() if k not in 'XYDNGWVTABLPQRS'}
        want.update(K=5,G=g,V=point[1] if point else initial['V'],T=returned(*point) if point else initial['T'])
        run(f'advance-{x}-{y}-{di}','advance','K=5 advance=()',want,store=store,after=dest)
    # Active bullet / absent player short-circuit: tile cannot change T.
    for mark in ('active','no-player'):
        store=[0]*256
        if mark=='active':store[13]=0x100
        w=dict(initial,K=5,W=269 if mark=='active' else 8)
        if mark!='active':w['J']=0
        run('fire-skip-'+mark,'fire','K=5 fire=()',w,store=store)
    # Both callers invoke the original hit/impact protocol on a passing tile.
    for owner in ('fire','advance'):
        store=[0]*256
        store[1]=0x1414;store[8]=0x101
        store[3]=0x1818;store[10]=0x103;store[20]=123
        if owner=='advance':
            store[6]=0x1817;store[13]=0x101
        after=store.copy();after[6]=0x1818;after[13]=1;after[10]=3
        after[24]=5 if owner=='fire' else 4;after[20]+=100
        run(owner+'-impact',owner,'K=5 '+owner+'=()',dict(K=5,V=24,T=returned(24,24),G=2),store=store,after=after)
    return rows
