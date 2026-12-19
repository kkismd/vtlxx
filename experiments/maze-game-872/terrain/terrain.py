#!/usr/bin/env python3
"""Render reusable VTLXX terrain source and verify it via the formal sim65 CLI."""

import argparse
from pathlib import Path
import struct
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MODES = ("A", "B", "C")
INDEX = {"A": "((V/16)*16)+(W/16)", "B": ".YROW(V)+.XCOL(W)",
         "C": "(V&240)+.XCOL(W)"}


def declaration(name, rows):
    body = "\n".join("    " + " ".join(map(str, row)) for row in rows)
    return f"  .{name} := [\n{body}\n  ]\n"


def table(name, values):
    return declaration(name, [values[i:i+16] for i in range(0, len(values), 16)])


def tile_source(mode):
    """Static declarations plus a normal tile procedure, with no caller."""
    maze = (HERE / "maze.txt").read_text().splitlines()
    source = declaration("MAZE", maze)
    if mode == "B":
        source += table("YROW", [(y // 16) * 16 for y in range(224)])
    if mode in ("B", "C"):
        source += table("XCOL", [x // 16 for x in range(256)])
    return source + f"""
  &=tile [
    V=~
    W=~
    %=W<0 [ #=1 ]
    %=W>=256 [ #=1 ]
    %=V<0 [ #=1 ]
    %=V>=224 [ #=1 ]
    T={INDEX[mode]}
    ~=.MAZE(T)
    #=()
  ^=1
    ~=0
  ]
"""


def fixed_points():
    rows = (HERE / "expected.txt").read_text().splitlines()
    return [tuple(map(int, row.split())) for row in rows if not row.startswith("#")]


def check_oracle(points):
    # Independent of the candidate index expressions and table generation.
    maze = (HERE / "maze.txt").read_text().splitlines()
    assert len(maze) == 14 and all(len(row) == 16 for row in maze)
    assert all(set(row) <= {"0", "1"} and row[0] == row[-1] == "0" for row in maze)
    assert set(maze[0] + maze[-1]) == {"0"}
    assert len(points) == 56
    for x, y, expected in points:
        got = 0
        for y0, row in zip(range(0, 224, 16), maze):
            for x0, byte in zip(range(0, 256, 16), row):
                if x in range(x0, x0+16) and y in range(y0, y0+16):
                    got = int(byte)
        if got != expected:
            raise AssertionError((x, y, got, expected))


def sim65_cli(out):
    # Same normal sim65 target/runtime modules as the existing Micro TREK fixture;
    # include compiler/session.s (now required). No source or runtime patches.
    modules = ("target/sim65_cli", "frontend/basic", "frontend/source",
               "compiler/session", "compiler/arena", "compiler/emitter",
               "compiler/owner", "compiler/binding", "target/zp_layout",
               "runtime/state", "runtime/primitives", "runtime/arithmetic",
               "target/sim65_adapter")
    objects = []
    for i, module in enumerate(modules):
        obj = out / f"correctness-{i}.o"
        subprocess.run(["ca65", "-g", "-t", "sim6502",
                        str(ROOT / "crates/vtlxx/6502" / f"{module}.s"),
                        "-o", str(obj)], check=True)
        objects.append(str(obj))
    image = out / "correctness.prg"
    labels = out / "correctness.lbl"
    subprocess.run(["ld65", "-t", "sim6502", "-Ln", str(labels),
                    "-m", str(out / "correctness.map"), "-o", str(image),
                    *objects, "sim6502.lib"], check=True)
    depth = next(int(line.split()[1], 16) for line in labels.read_text().splitlines()
                 if line.endswith(" .rt_depth"))
    assert 0 <= depth < 256
    return image, depth


def correctness(out):
    points = fixed_points()
    check_oracle(points)
    image, depth = sim65_cli(out)
    evidence = out / "correctness.txt"
    for mode in MODES:
        source = tile_source(mode)
        expected = []
        for x, y, bit in points:
            source += f"  tile={x},{y}\n  ?=~\n  ?=()\n"
            expected.append(str(bit))
        # PEEK replaces its address operand. The probe thus observes one Cell
        # more than the depth immediately before the probe.
        for x, result in ((20, 1), (-1, 0)):
            source += f"""
  I=7
  J=9
  @=0,$2345
  ~=$1234
  tile={x},20
  R=~
  ?=R ?=","
  ?=:({depth}) ?=","
  ?=~ ?=","
  ?=:({depth}) ?=","
  ?=I ?=","
  ?=J ?=","
  ?=@(0)
  ?=()
"""
            expected.append(f"{result},2,4660,1,7,9,9029")
        data = source.encode("ascii")
        (out / f"correctness-{mode}.vtl").write_bytes(data)
        stdout = subprocess.run(["sim65", "-x", "200000000", str(image)],
                                input=struct.pack("<H", len(data)) + data,
                                check=True, capture_output=True).stdout
        (out / f"correctness-{mode}.stdout").write_bytes(stdout)
        actual = stdout.decode("ascii").splitlines()
        if actual != expected:
            raise AssertionError((mode, actual, expected))
    report = (f"independent rectangle oracle verified: {len(points)} points\n"
              f"rt_depth=${depth:02x}; probe includes its own address operand\n"
              "A/B/C: 56 point calls and 2 prefix/retention/depth calls each passed\n"
              "retention output fields: result,depth+1,prefix,depth_after_prefix+1,I,J,storage[0]\n"
              "normal=1,2,4660,1,7,9,9029; out_of_bounds=0,2,4660,1,7,9,9029\n")
    evidence.write_text(report)
    print(report, end="")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=MODES)
    parser.add_argument("--check", type=Path, metavar="OUT")
    args = parser.parse_args()
    if args.source is not None and args.check is None:
        print(tile_source(args.source), end="")
    elif args.check is not None and args.source is None:
        args.check.mkdir(parents=True, exist_ok=True)
        correctness(args.check)
    else:
        parser.error("choose exactly one of --source or --check")
