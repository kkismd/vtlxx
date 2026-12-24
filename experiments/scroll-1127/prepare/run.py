"""Build the formal NES ROM, retain its actual link map, run 8 E1 cases. New OUT required."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMMON = ROOT / "crates/vtlxx/tests/common"
sys.path.insert(0, str(COMMON))
sys.dont_write_bytecode = True
from nes_runner import run

FILES = ("tables.vtl", "prepare.vtl", "fixture.vtl")
MARKER = "E1_SCROLL_PREPARE_OK"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(out, cli):
    # Unmodified CLI invokes this linker. Add only a map; preserve the exact image/labels.
    real = shutil.which("ld65")
    if not real:
        raise RuntimeError("ld65 unavailable")
    linker = out / "ld65"
    linker.write_text("#!/usr/bin/env python3\nfrom pathlib import Path\nimport shutil, subprocess, sys\n"
                      f"o=Path({str(out)!r}); a=sys.argv[1:]\n"
                      f"subprocess.run([{real!r}, *a, '-m', str(o/'cross.map')], check=True)\n"
                      "for f,n in [('-o','cross.bin'),('-Ln','cross.lbl')]: shutil.copyfile(a[a.index(f)+1],o/n)\n")
    linker.chmod(0o755)
    source = out / "fixture.vtl"
    source.write_bytes(b"".join((HERE / f).read_bytes() for f in FILES))
    rom = out / "fixture.nes"
    chrfile = ROOT / "crates/vtlxx/tests/fixtures/nes/formal.chr"
    sp.run([cli, source, "--target", "nes-nrom", "--chr", chrfile, "--prg", "32",
            "--mirroring", "vertical", "--cycle-limit", "30000000", "-o", rom],
           check=True, env=dict(os.environ, PATH=str(out)+os.pathsep+os.environ["PATH"]))
    data = rom.read_bytes()
    assert data[:7] == b"NES\x1a\x02\x01\x01" and len(data) == 40976 and data[32784:] == chrfile.read_bytes()
    return data[16:32784], source, rom, chrfile


def layout(out, prg, src):
    def byte(a):
        assert 0x8000 <= a <= 0xffff
        return prg[a-0x8000]
    def word(a):
        return byte(a) + 256*byte(a+1)
    labs = {k:int(a,16) for a,k in re.findall(r"^al (\w+) \.(\S+)$",(out/"cross.lbl").read_text(),re.M)}
    seg = (out/"cross.map").read_text().split("Segment list:")[1].split("Exports list")[0]
    segments = {n:[int(t,16) for t in (a,b,c)] for n,a,b,c in
                re.findall(r"^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+",seg,re.M)}
    assert segments["TARGET_BSS"][1] < 0x0610 and segments["ZEROPAGE"][1] < 0x100
    assert word(0xfffa)==labs["nes_nmi_unregistered"] and word(0xfffc)==labs["nes_reset"]
    # Match the packaged target (only the driver's JSR is patched).
    driver = word(labs["nes_driver_operand"])
    target_size = segments["TARGET_RODATA"][1] - 0x8000 + 1
    linked = bytearray((out/"cross.bin").read_bytes()[-target_size:])
    off = labs["nes_driver_operand"]-0x8000
    linked[off:off+2]=driver.to_bytes(2,"little")
    assert prg[:target_size] == linked
    chunks = []
    end = driver
    while byte(end)==0x20:
        chunks.append(word(end+1))
        end += 3
    assert byte(end)==0x60 and all(v==255 for v in prg[end+1-0x8000:0x7ffa])
    names=re.findall(r"^&=([a-z]+)(?:,8)?\s+\[",src.read_text(),re.M)
    assert len(chunks)==len(names)+1 and all(byte(a)==0x60 for a in chunks[1:-1])
    pc=chunks[0]
    assert pc==labs["cc_arena"]==segments["ARENA"][0]
    tables={}
    for n,data in re.findall(r"^\.(\w+) := \[([^\]]*)\]",(HERE/"tables.vtl").read_text(),re.M):
        raw = bytes(int(v[1:],16) if v.startswith("$") else int(v) for v in data.split())
        assert byte(pc)==0x4c and word(pc+1)==pc+3+len(raw)
        tables[n]=[pc+3,len(raw)]
        assert prg[pc+3-0x8000:word(pc+1)-0x8000] == raw
        pc=word(pc+1)
    assert byte(pc)==0x60
    start=dict(zip(names,[pc+1,*[a+1 for a in chunks[1:-1]]],strict=True))
    stop=dict(zip(names,chunks[1:],strict=True))
    # Last procedure is followed by the fixture driver's initializers, not an empty chunk.
    # Match only the four immediate JSRs at the known fixture procedure entry.
    def call(pc,name):
        assert byte(pc)==0x20 and word(pc+1)==start[name]
        return pc
    outer=call(start["case"]+6,"prepare")
    for j,n in enumerate(("terrain","attrs","headers")): call(start["prepare"]+3*j,n)
    assert byte(start["prepare"]+9)==0x60
    return dict(entries=start,ends=stop,tables=tables,outer=outer,driver=driver,end=end+1,
                arena=chunks[0],segments=segments,ram={n:labs[n] for n in
                ("rt_regs","rt_depth","rt_stack_lo","rt_stack_hi","rt_storage")})


def lua(value):
    if isinstance(value,dict):
        return "{"+",".join('["'+k+'"]='+lua(v) for k,v in value.items())+"}"
    if isinstance(value,list):
        return "{"+",".join(map(lua,value))+"}"
    return str(value)


def main(out, cli):
    out.mkdir(parents=True,exist_ok=False)
    prg, src, rom, chrfile = build(out,cli)
    meta=layout(out,prg,src)
    (out/"layout.json").write_text(json.dumps(meta,indent=2)+"\n")
    script=out/"check.lua"
    script.write_text("local L="+lua(meta)+"\n"+(HERE/"observe.lua").read_text())
    mesen=Path(os.environ["MESEN_AGENT"]).resolve()
    directory=run(mesen,rom,script,10,marker=MARKER,timeout=30)
    events=[json.loads(x) for x in (directory/"stdout.jsonl").read_text().splitlines()]
    log=next(x["text"] for x in events if x["event"]=="lua_log")
    lines=[s for s in log.splitlines() if s.startswith(("CASE ","PAGE ",MARKER))]
    assert sum(s.startswith("CASE ") for s in lines)==8 and sum(s.startswith("PAGE ") for s in lines)==8
    (out/"results.log").write_text("\n".join(lines)+"\n")
    digests={f:sha(HERE/f) for f in FILES}
    digests.update({k:sha(p) for k,p in {"formal_source":src,"rom":rom,"chr":chrfile,
                    "cli_build_local":cli,"cross_link":out/"cross.bin","mesen":mesen}.items()})
    (out/"digests.json").write_text(json.dumps(digests,indent=2)+"\n")
    print("\n".join(lines))


if __name__=="__main__":
    if len(sys.argv)!=3: raise SystemExit("usage: python3 run.py NEW_OUTPUT_DIR PATH_TO_VTLXX6502")
    main(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
