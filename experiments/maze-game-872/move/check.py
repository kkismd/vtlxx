#!/usr/bin/env python3
"""Check the independent 8x8 footprint oracle, then the formal #942 sim65 path."""
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TERRAIN = HERE.parent / "terrain"
sys.path.insert(0, str(TERRAIN))
from terrain import sim65_cli


def common_source():
    return subprocess.check_output(
        [sys.executable, str(TERRAIN / "terrain.py"), "--source", "C"], text=True)


def cases():
    return [tuple(map(int, line.split())) for line in
            (HERE / "expected.txt").read_text().splitlines() if not line.startswith("#")]


def check_oracle(rows):
    # No VTLXX, tile indices or candidate function here: cover the whole footprint.
    grid = (TERRAIN / "maze.txt").read_text().splitlines()
    floor = {(x, y) for r, row in enumerate(grid) for c, value in enumerate(row)
             if value == "1" for y in range(16*r, 16*r+16) for x in range(16*c, 16*c+16)}
    def legal(x, y):
        return all((x+i, y+j) in floor for i in range(8) for j in range(8))
    assert len(rows) == 16
    for x, y, d, a, b, s in rows:
        dx, dy = ((0,-1), (1,0), (0,1), (-1,0))[d]
        assert legal(x, y), (x,y)
        candidate = x+dx, y+dy
        want = (*candidate, 1) if legal(*candidate) else (x,y,0)
        assert (a,b,s) == want, (x,y,d,want)
    for prev, nxt in zip(rows[11:], rows[12:]):
        assert prev[3:5] == nxt[:2]


def output(*expressions):
    return ' ?="," '.join("?=" + e for e in expressions) + " ?=()\n"


def execute(out, name, source, expected, image):
    # sim65_cli is the #941 build of the normal production frontend/runtime.
    data = source.encode("ascii")
    (out / (name + ".vtl")).write_bytes(data)
    result = subprocess.run(["sim65", "-x", "200000000", str(image)],
                            input=struct.pack("<H", len(data))+data, capture_output=True)
    (out / (name + ".stdout")).write_bytes(result.stdout)
    result.check_returncode()
    actual = result.stdout.decode("ascii").splitlines()
    assert actual == expected, (name, actual, expected)


def check(out):
    out.mkdir(parents=True, exist_ok=True)
    rows = cases()
    check_oracle(rows)
    terrain = common_source()
    move = (HERE / "move.vtl").read_text()
    owner = (HERE / "owner.vtl").read_text()
    image, depth = sim65_cli(out)
    # Compile one source per single scenario; the last five steps share one state.
    for i, steps in enumerate([[r] for r in rows[:11]] + [rows[11:]]):
        x, y = steps[0][:2]
        source = (terrain + move + owner + f"@=.POSX,{x} @=.POSY,{y}\n"
                  "I=7 J=9 @=.OTHER,$2345\n")
        expected = []
        for x, y, d, a, b, s in steps:
            source += (f"@=.DIR,{d}\n~=$1234\n"
                       "move=@(.POSX),@(.POSY),@(.DIR)\n")
            # PEEK pushes its address before observing rt_depth: 5 means 4.
            source += output(f":({depth})", "@(.POSX)", "@(.POSY)", "@(.DIR)",
                             "I", "J", "@(.OTHER)")
            expected.append(f"5,{x},{y},{d},7,9,9029")
            source += "accept=()\n"
            source += output("B", "C", "R", "@(.POSX)", "@(.POSY)", "@(.DIR)",
                             "I", "J", "@(.OTHER)", f":({depth})", "~", f":({depth})")
            expected.append(f"{a},{b},{s},{a},{b},{d},7,9,9029,2,4660,1")
        execute(out, f"case-{i+1:02}", source, expected, image)
    # Separate count-only verification build. Rename the callee definition,
    # not its body or any call site. K is disjoint and is not used for costing.
    instrumented = terrain.replace("&=tile [", "&=inner [")
    assert instrumented != terrain
    counted = instrumented + "&=tile [ K=K+1 inner=() ]\n" + move
    expected = []
    for x,y,expected_count in ((24,20,2),(24,41,1),(24,25,2)):
        counted += f"K=0 move={x},{y},1 R=~ C=~ B=~\n" + output("K","B","C","R")
        a,b,s = next(r[3:] for r in rows if r[:3] == (x,y,1))
        expected.append(f"{expected_count},{a},{b},{s}")
    execute(out, "visits", counted, expected, image)
    print("11 single + 5 chained steps: legal starts, signed coordinates, before/after owner, "
          "results, prefix/depth and sentinels OK; counted visits 2/1/2")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
