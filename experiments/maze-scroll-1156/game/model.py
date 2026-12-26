"""Geometry/state oracle: ordinary integers, row-major terrain, not compiler data."""
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORLD = (HERE.parent / "world/terrain.txt").read_text().splitlines()
DIR = ((0,-1),(1,0),(0,1),(-1,0))
ACT = [1,8,15,48]
SHOT = [32,40,56]
OWN = sorted({b+i for b in ACT for i in range(5)} | {b+i for b in SHOT for i in range(8)} | set(range(20,27)))


def spawn(pad=0):
    s=dict.fromkeys(OWN,0)
    for i,(x,y,d) in enumerate(((20,196,1),(228,196,1),(148,84,3),(372,84,3),(692,84,0))):
        actor(s,i,x,y,d)
    s.update({21:pad,22:pad,25:4,26:4})
    return s


def actor(s,k,x,y,d,live=1,rem=0):
    s.update({1+k:x,48+k:y,8+k:d+256*live,15+k:rem})


def shot(s,k,x,y,d,live=1):
    s.update({32+k:x,56+k:y,40+k:d+256*live})


def tile(x,y):
    return 0 <= x < 768 and 0 <= y < 224 and WORLD[y//16][x//16]=="1"


def player(s):
    pad=s[21]; heading=s[8]&255
    h={128:1,64:3}.get(pad&192,4)
    v={16:0,32:2}.get(pad&48,4)
    choice=v if v==heading else h if h!=4 else v
    queued=s[25]&255; moving=s[25]>>8
    if choice!=s[26]:
        s[26]=choice
        if choice!=4: queued=4 if choice==heading and moving else choice
    x,y=s[1],s[48]
    for d in ([queued] if queued!=4 else [])+([heading] if moving and queued!=heading else []):
        dx,dy=DIR[d]
        if d!=heading and (d-heading)%2:
            if (x%16,y%16)!=(4,4) or not tile(x+dx*16,y+dy*16): continue
        a,b=x+dx,y+dy
        if all(tile(a+i,b+j) for i in (0,7) for j in (0,7)):
            s[1],s[48],s[8]=a,b,(s[8]&0xff00)+d
            moving=1
            if d==queued: queued=4
            break
    s[25]=queued+moving*256


def enemies(s):
    return [k for k in range(2,5) if s[8+k]>>8]


def nearest(s,x,y):
    return min(enemies(s),key=lambda k:abs(s[k+1]-x)+abs(s[k+48]-y),default=7)


def ai(s,k):
    if not s[8+k]>>8: return
    x,y,d,r=s[1+k],s[48+k],s[8+k]&255,s[15+k]
    if not r:
        t=nearest(s,x,y) if k==1 else 0
        if t==7:return
        gx,gy=s[t+1],s[t+48]
        candidates=[]
        for n,(u,v) in enumerate(DIR):
            xx,yy=x+16*u,y+16*v
            if tile(xx,yy):
                towards=abs(xx-gx)+abs(yy-gy)<abs(x-gx)+abs(y-gy)
                candidates.append((1 if n==(d+2)%4 else 2+int(towards),-n))
        if not candidates:return
        d=-max(candidates)[1]; r=16
    u,v=DIR[d]
    actor(s,k,x+u,y+v,d,rem=r-1)


def hit(s,x,y):
    return next((k for k in enemies(s) if s[k+1]<=x<s[k+1]+8 and s[k+48]<=y<s[k+48]+8),7)


def impact(s,k):
    s[k+8]&=255; s[20]+=100; s[24]|=4


def sight(s):
    if not s[9]>>8:return False
    x,y,d=s[2],s[49],s[9]&255
    u,v=DIR[d]
    return any((s[k+1]-x)*v==(s[k+48]-y)*u and (s[k+1]-x)*u+(s[k+48]-y)*v>0 for k in enemies(s))


def fire(s,owner):
    if not s[8+owner]>>8:return
    start=4*owner
    k=next((k for k in range(start,start+4) if not s[k+40]>>8),None)
    if k is None:return
    x,y,d=s[1+owner]+4,s[48+owner]+4,s[8+owner]&255
    if not tile(x,y):return
    s[24]|=1<<owner
    e=hit(s,x,y); shot(s,k,x,y,d,int(e==7))
    if e!=7:impact(s,e)


def advance(s,k):
    if not s[40+k]>>8:return
    d=s[40+k]&255; dx,dy=DIR[d]
    for _ in range(2):
        x,y=s[k+32]+dx,s[k+56]+dy
        if not tile(x,y):
            s[k+40]=d;break
        s[k+32],s[k+56]=x,y
        e=hit(s,x,y)
        if e!=7:
            s[k+40]=d;impact(s,e);break


def shots(s,p,a):
    if p:fire(s,0)
    if a:fire(s,1)
    for k in range(8):advance(s,k)


def overlap(s,k,x,y):
    return abs(s[k+1]-x)<8 and abs(s[k+48]-y)<8


def resolve(s,dead,win):
    if dead:s[8]&=255;s[23]=2;s[24]|=16
    elif win:s[23]=1;s[24]|=32


def contacts(s):
    dead=False
    for k in enemies(s):
        x,y=s[k+1],s[k+48]
        dead|=overlap(s,0,x,y)
        if s[9]>>8 and overlap(s,1,x,y):s[9]&=255;s[24]|=8
    resolve(s,dead,not enemies(s))


def tick(s,pad):
    if s[23]:return
    fire_edge=pad&~s[22]&1
    s[21]=s[22]=pad;s[24]=0
    player(s)
    for k in range(1,5):ai(s,k)
    shots(s,fire_edge,sight(s))
    contacts(s)
