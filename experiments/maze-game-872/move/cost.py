#!/usr/bin/env python3
"""Measure only literal args + move + result pops, using the two-definition adaptation of #941."""
import csv
from pathlib import Path
import re
import subprocess
import sys

from check import HERE, TERRAIN, check, common_source
sys.path.insert(0, str(TERRAIN))
from measure import COMPILER, SOURCES, run, word


def build_driver(out):
    objs = []
    for i, src in enumerate([HERE / "driver.s", *(COMPILER / path for path in SOURCES)]):
        obj = out / f"{i}.o"
        subprocess.run(["ca65", "-g", "-t", "sim6502", str(src), "-o", str(obj)], check=True)
        objs.append(str(obj))
    image = out / "measure.prg"
    labels = out / "measure.lbl"
    subprocess.run(["ld65", "-t", "sim6502", "-Ln", str(labels), "-m", str(out / "measure.map"),
                    "-o", str(image), *objs, "sim6502.lib"], check=True)
    arena = next(int(line.split()[1], 16) for line in labels.read_text().splitlines()
                 if line.split()[-1] == ".cc_arena")
    return image, arena


def unpack(raw, cycle_match, arena, result=None):
    driver = word(raw, 0) - arena
    assert 0 < driver < 24576
    data = raw[2:2+driver+10]
    tail = raw[2+len(data):]
    if result is not None:
        assert tail[:3] == bytes(result)
        tail = tail[3:]
    if cycle_match is None:
        cycle_match = re.fullmatch(rb"(\d+) cycles\s*", tail)
    else:
        assert not tail
    assert cycle_match
    assert data[driver] == data[driver+3] == data[driver+6] == 0x20 and data[driver+9:] == b"\x60"
    assert word(data, driver+1) == arena
    empty_chunk = word(data, driver+4) - arena
    caller = word(data, driver+7) - arena
    # Jumps over the two tables, then the prelude RTS and the tile procedure.
    pos = 0
    for n in (224, 256):
        assert data[pos] == 0x4c and word(data, pos+1) == arena+pos+3+n
        pos += 3+n
    assert data[pos] == 0x60
    tile = pos+1
    # The literal-argument caller contains a single intra-arena JSR: move.
    p = caller
    targets = []
    while p < driver-1:
        op = data[p]
        if op == 0x20:
            target = word(data, p+1)
            if arena <= target < arena+driver:
                targets.append(target-arena)
            p += 3
        else:
            assert op in (0xa2,0xa9), hex(op)
            p += 2
    move = empty_chunk+1
    assert (targets == [] if caller == driver-1 else targets == [move])
    assert data[empty_chunk] == 0x60
    assert tile < move < caller < driver and p == driver-1
    assert all(data[i-1] == 0x60 for i in (empty_chunk, caller, driver))
    return data, tile, move, caller, driver, int(cycle_match.group(1))


def cost(out):
    # Refuse to produce costs until the independent oracle/6502 verification passes.
    check(out / "check")
    image, arena = build_driver(out)
    fixed = common_source() + (HERE / "move.vtl").read_text()
    empty = fixed
    def empty_count(mode):
        return unpack(*run(image, empty, mode), arena)[-1]
    empty_skip, empty_run = empty_count(0), empty_count(1)
    with (out / "cost.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow("path x y dir calls skip run empty_skip empty_run cycles arena tile move caller driver tile_B move_B caller_B".split())
        for name,y,result,calls in (("cross",20,1,2),("first_wall",41,0,1),("second_wall",25,0,2)):
            source = fixed + f"move=24,{y},1 R=~ C=~ B=~\n"
            (out / (name+".vtl")).write_text(source)
            def sample(mode, expected=None):
                return unpack(*run(image, source, mode), arena, expected)
            # Mode 2 seeds B/C/R with an invalid value, then verifies all three results + final depth.
            verified = sample(2, (24+result, y, result))
            skip, actual = sample(0), sample(1)
            assert verified[:-1] == skip[:-1] == actual[:-1]
            data,t,m,c,d,cycles = actual
            (out / (name+".arena")).write_bytes(data)
            net = cycles - skip[-1] - (empty_run - empty_skip)
            w.writerow((name,24,y,1,calls,skip[-1],cycles,empty_skip,empty_run,net,
                        *(f"{arena + off:04x}" for off in (0,t,m,c,d)),m-t-1,c-m,d-c))
            print(f"{name}: {net} cycles; tile {m-t-1} B, move {c-m} B, caller {d-c} B")


if __name__ == "__main__":
    cost(Path(sys.argv[1]).resolve())
