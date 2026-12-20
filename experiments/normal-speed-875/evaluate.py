#!/usr/bin/env python3
"""#955 only: link and test the same 6502 frontend with either arithmetic object."""
import argparse
import csv
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TERRAIN = ROOT / "experiments/maze-game-872/terrain"
sys.dont_write_bytecode = True
sys.path.insert(0, str(TERRAIN))
from terrain import tile_source
from measure import SOURCES  # #941 production module list, in its original order

COMP = ROOT / "crates/vtlxx/6502"
FIX = ROOT / "crates/vtlxx/tests/fixtures/sim65"
OPS = ("add", "sub", "and", "or", "xor")
EMPTY = "&=unused [\n]\n"
UNITS = {
    "add": [(0xff, 1, 0x100), (0x7fff, 1, 0x8000), (0xffff, 1, 0)],
    "sub": [(0x100, 1, 0xff), (0, 1, 0xffff), (0x8000, 1, 0x7fff)],
    "and": [(0xa55a, 0x3cf0, 0x2450)],
    "or": [(0xa55a, 0x3cf0, 0xbdfa)],
    "xor": [(0xa55a, 0x3cf0, 0x99aa)],
}
# Statements are top-level chunks after the unused procedure (no setup VTL).
STMTS = [("A=A+1", "A", 0x0100), ("N=N-1", "N", 0xff),
         ("A=B&255", "A", 0x5a), ("P=@L(1+L)", "P", 42)]
FIXTURES = {"runtime_shared_arithmetic": b"K",
            "runtime_arithmetic": b"-32768,32767,-32768,-2,-2,-1,1,-32768,0",
            "runtime_stack_16": b"15,14,13,12,11,10,9,8,7,6,5,4,3,2,1,0"}


def output(args, **kw):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, **kw).stdout


def word(data, k=0):
    return int.from_bytes(data[k:k+2], "little")


def build(out, arithmetic, cfg):
    def assemble(src, stem):
        obj = out / (stem + ".o")
        output(["ca65", "-g", "--list-bytes", "64", "-t", "sim6502", src,
                "-l", out / (stem + ".lst"), "-o", obj])
        return obj

    core = [assemble(arithmetic if s == "runtime/arithmetic.s" else COMP / s,
                     Path(s).stem) for s in SOURCES]
    def link(src):
        stem = src.stem
        image = out / (stem + ".prg")
        output(["ld65", "-C", cfg, "-Ln", out / (stem + ".lbl"), "-m",
                out / (stem + ".map"), "-o", image, assemble(src, stem), *core, "sim6502.lib"])
        return image

    for name, expected in FIXTURES.items():
        assert output(["sim65", "-x", "200000000", link(FIX / (name+".s"))]) == expected
    image = link(HERE / "runner.s")
    labels = {s[1:]: int(a, 16) for _, a, s in (line.split()
              for line in (out / "runner.lbl").read_text().splitlines())}
    # Keep the relevant linked bytes in addition to the relocatable listings.
    binary = image.read_bytes()
    assert binary[:5] == b"sim65"
    load = word(binary, 8)
    entries = ("rt_add", "rt_sub", "rt_mul", "rt_and", "rt_or", "rt_xor",
               "cell_add", "cell_sub", "cell_mul", "rt_div")
    layout = [(out/"runner.map").read_text().split("Segment list:")[1].split("Exports list")[0].strip()]
    for label, after in zip(entries, entries[1:]):
        pc, end = labels[label], labels[after]
        body = binary[12+pc-load:12+end-load]
        assert len(body) == end-pc
        layout.append(f"{label:10s} ${pc:04x} {len(body):3d} B {body.hex()}")
    for label in ("rt_stack","rt_depth","rt_need_two","rt_commit_binary","rt_underflow",
                  "cc_arena","invoke", "add_call", "sub_call", "and_call", "or_call", "xor_call"):
        layout.append(f"{label:17s} ${labels[label]:04x}")
    (out/"layout.txt").write_text("\n".join(layout)+"\n")
    return image, labels


def sample(image, labels, src, op, initial, mode, fatal=False):
    data = src.encode("ascii")
    frame = (struct.pack("<H", len(data)) + data + bytes([op, len(initial)])
             + b"".join(struct.pack("<H", n) for n in initial) + bytes([mode]))
    p = subprocess.run(["sim65", "-c", "-x", "200000000", image],
                       input=frame, capture_output=True)
    assert p.returncode == (1 if fatal else 0), (p.returncode, p.stderr, p.stdout[-90:])
    arena = labels["cc_arena"]
    driver = word(p.stdout) - arena
    assert 0 < driver < 24576
    code = p.stdout[2:2+driver+7]
    assert code[driver::3] == bytes([0x20, 0x20, 0x60]) and word(code, driver+1) == arena
    caller = word(code, driver+4) - arena
    assert 0 <= caller < driver and code[driver-1] == 0x60
    tail = p.stdout[2+len(code):]
    # Binary payload length is determined by the protocol, not a regex.
    n = 0
    if mode == 2 and not fatal:
        assert tail[:1] == b"K" and tail[1] <= 16, tail[:12]
        n = 2 + 2*tail[1] + 52
    cycles = re.fullmatch(rb"(\d+) cycles\s*", tail[n:] + p.stderr)
    assert cycles, (tail[n:], p.stderr)
    return int(cycles[1]), code, caller, driver, tail[:n]


def normalize(code, caller, driver, labels, is_tile):
    # Compare all arena bytes, masking ONLY relocated generated JSR operands
    # after decoding at opcode boundaries & checking the actual callee symbol.
    # #941 C has two static tables before the prelude RTS.
    start = 486 if is_tile else 0
    names = {v: k for k, v in labels.items() if k.startswith("rt_")}
    arena = labels["cc_arena"]
    result, calls = bytearray(code), []
    pc = start
    while pc < len(code):
        op = code[pc]
        if op == 0x20:
            addr = word(code, pc+1)
            target = (f"arena+{addr-arena}" if arena <= addr < arena+len(code)
                      else names[addr])
            calls.append((pc, target))
            result[pc+1:pc+3] = b"\0\0"
            pc += 3
        else:
            pc += {0x60:1, 0xa2:2, 0xa9:2, 0x85:2, 0xd0:2, 0x4c:3}[op]
    assert pc == len(code) and caller < driver
    return bytes(result), calls


def tests(image, labels, variant, truth, rows, callers, reloc):
    def case(name, src, op, initial, expected, reg=None, timed=False, tile=False):
        _, code, caller, driver, actual = sample(image, labels, src, op, initial, 2)
        cells = list(struct.unpack_from(f"<{actual[1]}H", actual, 2))
        assert cells == expected, (name, cells, expected)
        value = "-"
        if reg:
            key, expect = reg
            value = word(actual, 2+len(expected)*2+2*(ord(key)-ord("A")))
            assert value == expect, (name, key, value, expect)
        truth.append((variant, name, fmt_stack(initial), fmt_stack(expected), fmt_stack(cells),
                      f"{reg[0]}={reg[1]}" if reg else "-", value, 0))
        if timed:
            skip, a, *_ = sample(image, labels, src, op, initial, 0)
            run, b, *_ = sample(image, labels, src, op, initial, 1)
            assert a == b == code
            cal = empty_run-empty_skip
            rows.append((variant, name, skip, run, empty_skip, empty_run, cal, run-skip-cal))
            if not op:
                normalized = normalize(code, caller, driver, labels, tile)
                if variant == "A":
                    reloc[name] = normalized
                else:
                    assert normalized == reloc[name], name
                calls = " ".join(f"+{offset}:{s}" for offset,s in normalized[1])
                callers.append((variant, name, f"{labels['cc_arena']:04x}", caller, driver,
                                code[caller:driver].hex(), code[487:caller].hex() if tile else "-",
                                calls))
    e0, text, c, d, _ = sample(image, labels, EMPTY, 0, [], 0)
    e1, again, *_ = sample(image, labels, EMPTY, 0, [], 1)
    assert text == again and text[c:d] == b"\x60"
    empty_run, empty_skip = e1, e0
    for i, op in enumerate(OPS, 1):
        for n, (a, b, result) in enumerate(UNITS[op]):
            case(f"{op}-{n}", EMPTY, i, [a,b], [result], timed=(n==0))
        # Every entry: exercise the same guard in this linked expansion.
        for stack in ([], [0xcafe]):
            sample(image, labels, EMPTY, i, stack, 2, fatal=True)
            truth.append((variant, op+"-underflow", fmt_stack(stack), "-", "-", "-", "-", 1))
    prefix = [0x9100+0x101*i for i in range(14)]
    case("full-stack", EMPTY, 2, prefix+[0,1], prefix+[0xffff])
    case("prefix", EMPTY, 3, [0x1357,0xa55a,0x3cf0], [0x1357,0x2450])
    for stmt, reg, val in STMTS:
        case(stmt, EMPTY+stmt+"\n", 0, [], [], (reg,val), timed=True)
    case("tile-C(20,20)", tile_source("C")+"\ntile=20,20\nR=~\n",
         0, [], [], ("R",1), timed=True, tile=True)


def fmt_stack(stack):
    return ",".join(f"{x:04x}" for x in stack) or "-"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path, help="fresh scratch directory, outside the repository")
    out = p.parse_args().out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    # Share #928's unmodified formal raw/NES link script. The temporary overlay
    # is identical to the production tree except the one patched source.
    overlay = out / "overlay/crates/vtlxx/6502"
    shutil.copytree(COMP, overlay)
    arith = Path("runtime/arithmetic.s")
    (overlay / arith).write_bytes(output(["patch", "-s", "-o", "-", COMP / arith, HERE / "direct.patch"]))
    maps = output([sys.executable, ROOT/"docs/experiments/issue-928/link.py", out/"formal",
                   ROOT, out/"overlay"])
    (out/"formal-maps.txt").write_bytes(maps)
    cc65 = Path(os.environ.get("CC65_HOME") or output(["cl65","--print-target-path"]).decode().strip()+"/..")
    cfg = (cc65/"cfg/sim6502.cfg").read_text()
    # Fix arena/table addresses in both samples so static pointers/JMPs match
    # byte for byte. No adjustment to zero page, arithmetic or generated code.
    assert cfg.count("type = bss, define") == 1
    cfg_file = out/"paired.cfg"
    cfg_file.write_text(cfg.replace("type = bss, define", "type = bss, start = $4000, define"))
    data = ([], [], [], {})
    for variant, root in (("A", COMP), ("B", overlay)):
        path = out/variant
        path.mkdir()
        image, labels = build(path, root/arith, cfg_file)
        tests(image, labels, variant, *data)
    # The shared leaves have no references to moved code. Compare their linked
    # bytes as well as executing the existing no-initialization fixture.
    def leaves(path):
        return [line.split()[-1] for line in path.read_text().splitlines()
                if line.startswith(("cell_add ", "cell_sub ", "cell_mul "))]
    shared = leaves(out/"A/layout.txt")
    assert len(shared) == 3 and shared == leaves(out/"B/layout.txt")
    for filename, cols, vals in zip(("oracle","cycles","generated"), (
        "variant case input_cells expected_cells actual_cells expected_register actual_decimal status",
        "variant case skip run empty_skip empty_run calibration cycles",
        "variant case arena caller_offset driver_offset caller_hex tile_hex calls"), data[:3]):
        with (out/(filename+".csv")).open("w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(cols.split())
            w.writerows(vals)
    print("A/B: 9 helper vectors, 2 prefixes, 10 fatal, 4 statements, 1 tile, 3 existing fixtures each")
    print("10 timed paths each; all 5 generated arenas equal apart from checked JSR relocations")


if __name__ == "__main__":
    main()
