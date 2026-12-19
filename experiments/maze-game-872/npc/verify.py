"""#943: fixed oracle, formal 6502 state traces, then separate count-only runs."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MOVE = HERE.parent / "move"
TERRAIN = HERE.parent / "terrain"
sys.path.insert(0, str(TERRAIN))
from terrain import declaration, sim65_cli, tile_source
sys.path.insert(0, str(MOVE))
from check import execute, output

MODES = ("control", "segment")
DIRS = ((0,-1),(1,0),(0,1),(-1,0))


def rows():
    return [line.split() for line in (HERE/"expected.txt").read_text().splitlines()
            if line and not line.startswith("#")]


def grid(isolated=False):
    g = (TERRAIN/"maze.txt").read_text().splitlines()
    if isolated:  # only the two naturally open neighbors must change
        for r,c in ((1,2),(2,1)):
            g[r] = g[r][:c]+"0"+g[r][c+1:]
    return g


def check_oracle():
    normal = grid()
    assert len(normal)==14 and all(len(row)==16 for row in normal)
    max_degree = max(sum(normal[r+dy][c+dx]=="1" for dx,dy in DIRS)
                     for r in range(1,13) for c in range(1,15) if normal[r][c]=="1")
    assert max_degree == 3
    for x,y,d,gx,gy,bits,selection in rows():
        x,y,d,gx,gy = map(int,(x,y,d,gx,gy))
        g = grid(bits=="0000")
        r,c = (y-4)//16,(x-4)//16
        assert g[r][c]=="1" and (16*c+4,16*r+4)==(x,y)
        assert ''.join(g[r+dy][c+dx] for dx,dy in DIRS)==bits
        legal = [i for i,b in enumerate(bits) if b=="1"]
        pool = [i for i in legal if i!=(d+2)%4] or legal
        dist = abs(x-gx)+abs(y-gy)
        reducing = [i for i in pool if
                    abs(x+16*DIRS[i][0]-gx)+abs(y+16*DIRS[i][1]-gy)<dist]
        assert min(reducing or pool, default=4)==int(selection)


def source(mode, *, isolated=False, counted=False):
    t = tile_source("C")
    if isolated:
        old = declaration("MAZE", grid())
        assert t.startswith(old)
        t = declaration("MAZE", grid(True)) + t[len(old):]
    step = (HERE/"step.vtl").read_text()
    if mode == "control":
        start = step.index("    ; BEGIN confirmed 1px step")
        end = step.index("    ; END confirmed 1px step", start)
        step = step[:start] + (HERE/"control.vtl").read_text() + step[end:]
    body = t + (MOVE/"move.vtl").read_text() + (HERE/"choose.vtl").read_text() + step
    if counted:
        for name, cell in (("tile","K"),("choose","L"),("move","U")):
            entry = f"&={name} ["
            assert body.count(entry)==1
            body = body.replace(entry, entry+f" {cell}={cell}+1")
    return body


def csvline(*seq):
    return ','.join(map(str,seq))


def check(out):
    out.mkdir(parents=True, exist_ok=True)
    check_oracle()
    image,depth = sim65_cli(out)
    owner = (HERE/"owner.vtl").read_text()
    fields = ["@(.POSX)","@(.POSY)","@(.DIR)","@(.REM)"]
    for mode in MODES:
        for counted in (False,True):
            for idx, row in enumerate(rows()):
                sx,sy,d,gx,gy = map(int,row[:5])
                chosen = int(row[-1]); isolated = chosen==4
                # Independent expectations, not simulation of the two algorithms.
                if idx==0:
                    traces = [
                        ("out", [(20+k,20,1,16-k,1) for k in range(1,17)], 0),
                        ("back", [(20+k,20,1,16-k,1) for k in range(1,6)] +
                         [(25-j,20,3,5-j,1) for j in range(1,6)], 6)]
                elif isolated:
                    traces = [("stop", [(sx,sy,d,0,0)], 0)]
                else:
                    dx,dy = DIRS[chosen]
                    traces = [("first", [(sx+dx,sy+dy,chosen,15,1)], 0)]
                for tag, states, reverse_at in traces:
                    s = source(mode,isolated=isolated,counted=counted)+owner
                    s += (f"@=.POSX,{sx} @=.POSY,{sy} @=.DIR,{d} @=.REM,0\n"
                          f"@=.OTHER,$2345 Z=7\n~=$1234 choose={sx},{sy},{d},{gx},{gy}\n")
                    s += output("~","~",f":({depth})")
                    exp = [csvline(chosen,4660,1)]
                    # Same canonical storage across the whole trajectory; Z/nonowner
                    # sentinel, visibility immediately before accept and depth after.
                    s += "L=0 K=0 U=0 @=.TURN,0\n^=100\n@=.TURN,@(.TURN)+1\n"
                    s += ("~=$1234\nstep=" + ','.join(fields) +
                          f",{gx},{gy},@(.TURN)=={reverse_at}\n")
                    s += output(f":({depth})",*fields,"Z","@(.OTHER)")
                    s += "accept=()\n" + output("A","B","C","H","G",*fields,
                                                "Z","@(.OTHER)",f":({depth})","~",f":({depth})")
                    if counted:
                        s += output("L","K","U") + "L=0 K=0 U=0\n"
                    s += f"%=@(.TURN)<{len(states)} [ #=100 ]\n"
                    old = (sx,sy,d,0)
                    for k,st in enumerate(states,1):
                        exp += [csvline(7,*old,7,9029),
                                csvline(*st,*st[:4],7,9029,2,4660,1)]
                        if counted:
                            selects = int(k==1)
                            moves = int(mode=="control" and not isolated)
                            exp.append(csvline(selects,4*selects+2*moves,moves))
                        old = st[:4]
                    execute(out,f"{mode}-{idx}-{tag}-{'counts' if counted else 'plain'}",s,exp,image)
    print("fixed selections, stop, dead end, degree-3, midpoint, every step on both traces,"
          " pre/post-owner, prefix, sentinels and separate per-step call counts: OK")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
