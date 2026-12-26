#!/usr/bin/env python3
"""Compile with the formal NES CLI; verify the actual linked/packaged ROM in Mesen."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

sys.dont_write_bytecode = True
from source import compose, NAMES

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXED = "caad3d7d8d4c28bfa2215e613f5587b0f17682f8"
FIXED_CHR = "crates/vtlxx/examples/nes/maze/maze.chr"
sys.path.insert(0, str(HERE.parent / "game"))
from model import spawn, tick, OWN
sys.path.insert(0, str(ROOT / "crates/vtlxx/tests/common"))
from nes_runner import run, RunFailure

ROWS = (HERE.parent / "world/terrain.txt").read_text().splitlines()
MARKER = "VTLXX_RENDER_COMPLETE"
BASE = 0x9FFA
LIMIT = 240


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def lua(value):
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, dict):
        return "{" + ",".join("[" + lua(k) + "]=" + lua(v) for k, v in value.items()) + "}"
    return "{" + ",".join(map(lua, value)) + "}"


def camera(x):
    return min(512, max(0, x - 124))


def resident(x):
    return min(16, max(0, (x // 16) - 7))


def visible(x):
    return set(range(x // 16, (x + 255) // 16 + 1))


def static_checks():
    assert len(ROWS) == 14 and all(len(row) == 48 and set(row) <= {"0", "1"} for row in ROWS)
    transitions = changes = 0
    for x in range(513):
        for y in (x - 1, x, x + 1):
            if not 0 <= y <= 512:
                continue
            transitions += 1
            a, b = resident(x), resident(y)
            assert visible(x) <= set(range(a, a + 32))
            assert visible(y) <= set(range(b, b + 32))
            assert abs(b - a) <= 1
            if a == b:
                continue
            changes += 1
            outgoing = a if a < b else a + 31
            incoming = b + 31 if a < b else b
            assert incoming % 32 == outgoing % 32
            assert not ({incoming, outgoing} & (visible(x) | visible(y)))
    distinct = {str(c): [r for r in range(len(ROWS)) if ROWS[r][c] != ROWS[r][c+32]]
                for c in range(16)}
    assert distinct["0"] == distinct["15"] == [1, 5, 11]
    assert sum(bool(x) for x in distinct.values()) == 2
    return {"adjacent_transitions": transitions, "replacements": changes,
            "different_rows_by_pair": distinct}


def natural_oracle(mode="natural"):
    sustained = mode == "journey"
    initial_pad = 16 if sustained else 128
    s = spawn(initial_pad)
    states = [{"pad":initial_pad, "state":s.copy()}]
    for i in range(640 if sustained else LIMIT):
        if s[23]:
            break
        pad = (16 if i < 16 else 128 | (i % 31 == 0)) if sustained else 128
        tick(s, pad)
        states.append({"pad":pad, "state":s.copy()})
    assert s[23], "pad route did not reach a terminal state"
    if sustained:
        assert s[23]==1 and s[20]==300 and camera(s[1])==419
    return states


def build(out, cli, mode, source=None, *, measure=False):
    out.mkdir(parents=True, exist_ok=False)
    source = compose("natural" if mode=="journey" else mode) if source is None else source
    src, rom = out / "render.vtl", out / "render.nes"
    src.write_text(source)
    chrdata = sp.check_output(["git", "show", FIXED + ":" + FIXED_CHR], cwd=ROOT)
    assert len(chrdata) == 8192
    chrmatch, = re.findall(r"^;@chr\s+(\S+)\s*$", source, re.M)
    chrfile = out / chrmatch
    assert chrfile.parent == out and not chrfile.exists()
    chrfile.write_bytes(chrdata)
    # Identical ld65 command except the map request. Retain the cross image and
    # labels the product itself consumes, not a differently assembled target.
    original = shutil.which("ld65")
    assert original, "ld65 missing"
    original = str(Path(original).resolve())
    linker = out / "ld65"
    linker.write_text(
        "#!/usr/bin/env python3\n"
        "import shutil,subprocess,sys\nfrom pathlib import Path\n"
        f"o=Path({str(out)!r}); a=sys.argv[1:]\n"
        f"subprocess.run([{original!r},*a,'-m',str(o/'cross.map')],check=True)\n"
        "for f,n in [('-o','cross.bin'),('-Ln','cross.lbl')]: shutil.copyfile(a[a.index(f)+1],o/n)\n"
    )
    linker.chmod(0o755)
    env = dict(os.environ, PATH=str(out) + os.pathsep + os.environ['PATH'])
    cmd = [str(cli), str(src), "-o", str(rom)]
    # Primary build is the user's normal CLI entry point; no cycle cap.
    sp.run(cmd, check=True, env=env, timeout=180)
    d = rom.read_bytes()
    assert len(d) == 40976 and d[:8] == b"NES\x1a\x02\x01\x01\0", "NROM-256 vertical geometry"
    assert d[-8192:] == chrdata, "fixed CHR mismatch"
    prg = d[16:32784]
    def b(a):
        assert 0x8000 <= a <= 0xffff, hex(a)
        return prg[a - 0x8000]
    def word(a):
        return b(a) + b(a + 1) * 256
    def bytes_at(a, end):
        return prg[a - 0x8000:end - 0x8000]
    labs = {k: int(a, 16) for a, k in re.findall(r"^al (\w+) \.(\S+)$", (out / "cross.lbl").read_text(), re.M)}
    seg = (out / "cross.map").read_text().split("Segment list:")[1].split("Exports list")[0]
    segments = {k: [int(v, 16) for v in (a, b0, c)]
                for k, a, b0, c in re.findall(r"^(\w+)\s+(\w{6})\s+(\w{6})\s+(\w{6})\s+", seg, re.M)}
    assert segments["ARENA"] == [BASE, 0xfff9, 24576]
    assert segments["ZEROPAGE"][1] < 0x100
    assert segments["TARGET_BSS"][0] == 0x300 and segments["TARGET_BSS"][1] == 0x50e
    assert 0x50e < 0x610 < 0x660 <= 0x67d < 0x680 <= 0x69d < 0x6d0 < 0x6df <= 0x7ff

    # Validate generated product driver and the actual linked target/vector
    # image. Driver JSR chunks terminate with RTS; all unallocated arena is FF.
    driver = word(labs["nes_driver_operand"])
    assert BASE <= driver < 0xfffa
    t, chunks = driver, []
    while b(t) == 0x20:
        chunks.append(word(t + 1))
        t += 3
    assert chunks and b(t) == 0x60 and all(v == 255 for v in bytes_at(t + 1, 0xfffa))
    assert chunks[0] == BASE
    assert word(0xfffc) == labs["nes_reset"]
    assert word(0xfffa) == labs["nes_nmi_registered"]
    linked = bytearray((out / "cross.bin").read_bytes()[-(segments["TARGET_RODATA"][1] - 0x8000 + 1):])
    for f in ("nes_driver_operand", "nes_nmi_operand"):
        p = labs[f] - 0x8000
        linked[p:p+2] = prg[p:p+2]
    assert prg[:len(linked)] == linked, "linked target vs packaged PRG mismatch"

    # A dedicated unreachable entries() body has a distinct run of direct JSRs
    # in NAMES order (each target is earlier than the metadata body). Never
    # infer a routine from a label in host compiler source.
    names = list(NAMES)
    marker_width = 3 * len(names)
    candidates = []
    if mode != "play":
        for off in range(BASE, driver - marker_width):
            if b(off) != 0x20 or b(off + marker_width) != 0x60:
                continue
            if bytes_at(off, off + marker_width)[::3] != b"\x20" * len(names):
                continue
            entries = [word(off + 3*i + 1) for i in range(len(names))]
            if len(set(entries)) == len(entries) and all(BASE <= p < off for p in entries):
                candidates.append((off, entries))
        table, pcs = candidates[0] if len(candidates) == 1 else (None, [])
        assert table is not None, f"unreachable entries table missing/ambiguous ({len(candidates)})"
        entry = dict(zip(names, pcs, strict=True))
        order = sorted(pcs + [table])
        stop = {name: order[order.index(pc) + 1] for name, pc in entry.items()}
        assert word(labs["nes_nmi_operand"]) == entry["notify"]
        assert bytes_at(entry["notify"], entry["notify"] + 6) == bytes.fromhex("a9018d100660")
        returns = sorted({p + 3 for p in range(BASE, t-1)
                          if b(p) == 0x20 and word(p+1) in set(pcs) and not table <= p < table+marker_width})
        def find_pc(name, code):
            target = bytes.fromhex(code)
            body = bytes_at(entry[name], stop[name])
            assert body.count(target) == 1, (name, code)
            return entry[name] + body.index(target)
        wait = [find_pc("fresh", "ad1006")] if "fresh" in entry else []
        dma = [find_pc("dma", "8d1440")] if "dma" in entry else []
    else:
        entry, stop, returns, wait, dma = {}, {}, [], [], []
        nmi = word(labs["nes_nmi_operand"])
        assert bytes_at(nmi, nmi+6) == bytes.fromhex("a9018d100660")

    layout = dict(entry=entry, stop=stop, returns=returns, segments=segments,
                  end=t+1, driver=driver, arena_bytes=t+1-BASE, spbase=labs["rt_regs"],
                  depth=labs["rt_depth"], nmi=word(0xfffa),
                  rti=labs["nes_nmi_unregistered"]-1, reset=word(0xfffc),
                  wait=wait, dma=dma)
    dump(out / "layout.json", layout)
    resources = {
        "arena_bytes": layout["arena_bytes"],
        "source_bytes": len(src.read_bytes()),
        "integer_names": len(re.findall(r"^\s*\.\w+\s*:=\s*(?!\s*\[)\S",source,re.M)),
        "static_columns": len(re.findall(r"^\s*\.\w+\s*:=\s*\[",source,re.M)),
        "procedures": len(re.findall(r"^\s*&=\w+(?:,8)?\s+\[",source,re.M)),
        "source_sha256": sha(src.read_bytes()),
        "rom_sha256": sha(d),
        "chr_sha256": sha(chrdata),
        "cross_sha256": sha((out / "cross.bin").read_bytes()),
        "cli_sha256": sha(Path(cli).read_bytes()),
        "segments": segments,
    }
    assert resources["source_bytes"] <= 65535 and resources["integer_names"] + resources["static_columns"] <= 128
    assert resources["procedures"] <= 64 and resources["arena_bytes"] <= 24576
    if measure:
        resources["compile_cycles"] = compile_cost(cli, src, rom)
    dump(out / "digests.json", resources)
    return layout, resources


def compile_cost(cli, src, rom):
    """Adjacent failing/succeeding explicit limits; no product default change."""
    expected = rom.read_bytes()
    dest = src.parent / "limit-probe.nes"
    def succeeds(limit):
        assert not dest.exists()
        p = sp.run([str(cli), str(src), "-o", str(dest), "--cycle-limit", str(limit)],
                   capture_output=True, timeout=180)
        if p.returncode:
            assert b"compile cycle limit at" in p.stderr and not dest.exists(), p.stderr
            return False
        assert dest.read_bytes() == expected
        dest.unlink()
        return True
    lo, hi = 0, 1_000_000
    while not succeeds(hi):
        lo, hi = hi, hi * 2
    while hi-lo > 1:
        mid = (lo+hi)//2
        if succeeds(mid):
            hi = mid
        else:
            lo = mid
    return lo


CSV_FIELDS = ("tag", "x", "L", "dirty", "frame", "wall", "game", "camera",
              "prepare", "oam", "wait", "nmi", "dma", "transfer", "scroll",
              "commit", "delay", "driver", "residual")


def trace(out, lines, mode):
    rows = []
    for line in lines:
        if line.startswith("ROW "):
            fields = line.removeprefix("ROW ").split(",")
            assert len(fields) == len(CSV_FIELDS), line
            rows.append(dict(zip(CSV_FIELDS, fields)))
    expected_rows = {"natural":len(natural_oracle()),"journey":len(natural_oracle("journey")),"fixture":1030}[mode]
    assert len(rows)==expected_rows, f"{mode}: incomplete publication trace {len(rows)}/{expected_rows}"
    if rows:
        with (out / "publications.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    return {"publication_rows":len(rows),
            "observations":[line for line in lines if line.startswith(("RESULT ","RESOURCE ","INIT ","SAMPLE ","PIXEL "))]}


def observe(out, mode, layout, *, expect=None, frames=None):
    natural = natural_oracle(mode)
    script = out/"observe.lua"
    script.write_text("\n".join("local "+k+"="+lua(value) for k,value in
        [("L",layout),("mode",mode),("rows",ROWS),("natural",natural),("OWN",OWN)]) +
        "\n" + (HERE/"observe.lua").read_text())
    if frames is None:
        # The game still executes one publication per logical update, even
        # if slow updates span multiple video frames. The completion marker is
        # mandatory; these are only external finite test budgets.
        frames = {"natural":650, "journey":1300, "fixture":1500}[mode]
        if expect:
            frames = 500 if "dirty publication" in expect else 80
    try:
        logs = run(Path(os.environ["MESEN_AGENT"]).resolve(), out/"render.nes", script,
                   frames=frames, marker=MARKER, screenshot=not expect, timeout=360)
    except RunFailure as e:
        if expect and e.kind == "verification" and re.search(expect, str(e)):
            shutil.copyfile(e.directory/"stdout.jsonl",out/"negative.jsonl")
            return {"rejected":re.search(expect,str(e)).group(),"kind":e.kind}
        raise
    if expect:
        raise AssertionError("negative ROM accepted, expected " + expect)
    events = [json.loads(line) for line in (logs/"stdout.jsonl").read_text().splitlines()]
    log = next(e["text"] for e in events if e["event"]=="lua_log")
    (out/"results.log").write_text(log+"\n")
    shutil.copyfile(logs/"screen.png",out/"screen.png")
    return {**trace(out,log.splitlines(),mode),
            "agent_executable_sha256":sha(Path(os.environ["MESEN_AGENT"]).resolve().read_bytes())}


def mutants():
    # Source-specific mutations below deliberately preserve most behavior; only
    # the intended independent observer diagnostic can count as rejection.
    source = compose("fixture")
    mutations = [
        ("skip-equal-column", "%=CH [ stripes=() transfer=() ]",
         "%=CH [ %=K!=256 [ stripes=() transfer=() ] ]",
         r"dirty publication missing transfer"),
        ("truncated-sprite-diff", "X=@(BL)-K %=X<0",
         "X=@(BL)-K XH=0 %=X<0", r"OAM shadow"),
        ("stale-notify", "&=fresh,8 [ :=$0610,0 *=$0610,1,1 ]",
         "&=fresh,8 [ *=$0610,1,1 :=$0610,0 ]", r"not fresh NMI"),
    ]
    for name, good, bad, expect in mutations:
        assert source.count(good)==1, (name, "negative source mismatch")
        yield name, "fixture", source.replace(good,bad), expect


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cli", type=Path, default=ROOT/"target/debug/vtlxx6502")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--mode", choices=("natural","journey","fixture","play","all"), default="all")
    ap.add_argument("--measure", action="store_true", help="probe adjacent compile limits")
    ap.add_argument("--negative", action="store_true")
    ap.add_argument("--frames", type=int, help="override finite emulator budget for diagnostics")
    ap.add_argument("--build-only", action="store_true", help="formal compile and link checks only")
    args = ap.parse_args()
    out = (args.out or Path(tempfile.mkdtemp(prefix="render1179-"))).resolve()
    out.mkdir(parents=True, exist_ok=True)
    cli = args.cli.resolve()
    result = {"static":static_checks()}
    for mode in ("play","natural","journey","fixture") if args.mode=="all" else (args.mode,):
        d=out/mode
        layout, info = build(d,cli,mode,measure=args.measure)
        if mode!="play" and not args.build_only:
            info.update(observe(d,mode,layout,frames=args.frames))
        result[mode]=info
        print(json.dumps({mode:info},indent=2),flush=True)
        dump(out/"results.json",result)
    if args.negative and not args.build_only:
        for name,mode,source,expect in mutants():
            d=out/name
            layout,info=build(d,cli,mode,source)
            result[name]={**info,**observe(d,mode,layout,expect=expect,frames=args.frames)}
            print(json.dumps({name:result[name]},indent=2),flush=True)
            dump(out/"results.json",result)


if __name__=="__main__":
    main()
