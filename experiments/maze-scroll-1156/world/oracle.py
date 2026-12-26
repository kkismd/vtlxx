"""Row-major world and independent geometric reference. No generated bank lookups."""
from collections import Counter, deque
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROWS = (HERE / "terrain.txt").read_text().split()
DIRS = ((0, -1), (1, 0), (0, 1), (-1, 0))


def terrain(x, y):
    return int(0 <= x < 768 and 0 <= y < 224 and ROWS[y // 16][x // 16] == "1")


def check_map():
    assert len(ROWS) == 14 and all(len(r) == 48 and set(r) <= {"0", "1"} for r in ROWS)
    # The normalized 14 ASCII lines including final LF, as published in ADR #1176.
    assert hashlib.sha256(("\n".join(ROWS)+"\n").encode("ascii")).hexdigest() == (
        "1f11d8363675568ecceedc132daf895417dba4af6301cc3bdf631351aae3f1f0")
    floor = {(x, y) for y, r in enumerate(ROWS) for x, v in enumerate(r) if v == "1"}
    assert len(floor) == 318 and all(0 < x < 47 and 0 < y < 13 for x, y in floor)
    seen = set()
    todo = deque([next(iter(floor))])
    degrees = Counter()
    while todo:
        x, y = todo.popleft()
        if (x, y) in seen:
            continue
        seen.add((x, y))
        adjacent = {(x + dx, y + dy) for dx, dy in DIRS} & floor
        degrees[len(adjacent)] += 1
        todo.extend(adjacent - seen)
    assert seen == floor and degrees == {1: 18, 2: 222, 3: 66, 4: 12}
    for c in (15, 31):
        assert [y for y in range(14) if {(c, y), (c+1, y)} <= floor] == [1, 5, 11]


def movement(x, y, d):
    dx, dy = DIRS[d]
    a, b = x+dx, y+dy
    if not (0 <= a <= 760 and 0 <= b <= 216):
        return x, y, 0
    # Enumerate the entire entering edge rather than implementing two-corner probing.
    if dx:
        edge = [(a + (7 if dx > 0 else 0), b+j) for j in range(8)]
    else:
        edge = [(a+j, b + (7 if dy > 0 else 0)) for j in range(8)]
    return (a, b, 1) if all(terrain(i, j) for i, j in edge) else (x, y, 0)


def choice(x, y, d, i, j):
    options = []
    for n, (dx, dy) in enumerate(DIRS):
        a, b = x + dx*16, y + dy*16
        if terrain(a, b):
            approaching = abs(a-i)+abs(b-j) < abs(x-i)+abs(y-j)
            options.append((1 if n == (d+2)%4 else 2+approaching, -n))
    return -max(options)[1] if options else 4


def single(a, b, c, h, i, j, reverse):
    if not h:
        n = choice(a, b, c, i, j)
        if n == 4:
            return a, b, c, h, 0
        r = 15
    elif reverse:
        n, r = (c+2)%4, 15-h
    else:
        n, r = c, h-1
    dx, dy = DIRS[n]
    return a+dx, b+dy, n, r, 1


def cases(fixed=False):
    # op/input/output. Named controls pair identical local cases on both ROMs.
    result = []
    def add(tag, op, before, after):
        result.append((tag, op, before, after))
    def tile(tag,x,y):
        add(tag,1,dict(W=x,V=y),dict(W=x,V=y,T=terrain(x,y)))
    def move(tag,x,y,d):
        a,b,s = movement(x,y,d)
        add(tag,2,dict(X=x,Y=y,D=d),dict(X=a,Y=b,S=s))
    def choose(tag,x,y,d,i,j):
        n = choice(x,y,d,i,j)
        add(tag,3,dict(X=x,Y=y,D=d,I=i,J=j),dict(X=x,Y=y,D=d^2,I=i,J=j,N=n))
    def step(tag,a,b,c,h,i,j,g):
        aa,bb,cc,hh,gg=single(a,b,c,h,i,j,g)
        add(tag,4,dict(A=a,B=b,C=c,H=h,I=i,J=j,G=g),
            dict(A=aa,B=bb,C=cc,H=hh,G=gg,I=i,J=j))
    tile("local_tile",20,20)
    move("local_move",20,20,1)
    choose("local_choose",84,20,1,84,60)
    step("local_center",84,20,1,0,84,60,0)
    step("local_mid",85,20,1,15,84,60,0)
    if fixed:
        return result
    for x in (4,260,516,244,500,756):
        tile(f"bank_{x}",x,20)
    for x,y in ((0,20),(767,20),(768,20),(65535,20),(20,223),(20,224),(20,255),
                (20,256),(20,65535),(65535,65535)):
        tile(f"edge_{x}_{y}",x,y)
    for cut in (256,512):
        for row in range(14):
            for x in (cut-1,cut):
                tile(f"seam_tile_{x}_{row}",x,row*16+4)
        for row in (1,5,11,4):
            for x,d in ((cut-1,1),(cut,3)):
                move(f"seam_move_{x}_{row}_{d}",x,row*16+4,d)
    for d in range(4):
        move(f"open_{d}",20,20,d)
    for x,y,d in ((0,20,3),(760,20,1),(20,0,0),(20,216,2),
                  (16,20,3),(20,16,0),(36,24,2),(24,36,1),
                  (29,24,2),(24,29,1),(30,32,0),(32,30,3)):
        move(f"block_{x}_{y}_{d}",x,y,d)
    # At x=260,180 both horizontal neighbors are open. Test same/reversed low
    # bytes, strict midpoint, direction scoring, and later equal candidate.
    for x,y in ((260,180),(516,180),(244,180),(500,180),(84,20),(4,4)):
        for d in (0,1,3):
            for i in (4,260,516,x-8,x+8,x+9):
                choose(f"choose_{x}_{y}_{d}_{i}",x,y,d,max(0,i),y+32)
    choose("strict_up_midpoint",20,52,0,32,44)
    choose("strict_down_midpoint",20,20,1,8,28)
    for a,b,c,h,i,j,g in ((260,180,0,0,4,180,0),(500,180,1,0,516,180,1),
            (4,4,0,0,20,20,0),(255,180,1,4,20,180,0),(256,180,1,15,20,180,1),
            (511,180,1,1,20,180,0),(512,180,3,1,20,180,0),(84,21,2,15,20,20,1),
            (84,19,0,1,20,20,1)):
        step(f"step_{a}_{b}_{c}_{h}_{g}",a,b,c,h,i,j,g)
    add("continuous_walk",5,{},dict(X=20,Y=180,S=1,L=1456))
    return result
