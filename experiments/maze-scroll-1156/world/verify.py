#!/usr/bin/env python3
"""Build the unmodified product CLI's ROMs; validate geometry, execution and costs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from oracle import HERE, ROWS, cases, check_map

ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "crates/vtlxx/tests/common"))
from nes_runner import run, RunFailure

NAMES = ("tile", "move", "option", "choose", "step")
BASE = 0x9ffa
MARKER = "VTLXX_WORLD_COMPLETE"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def banks():
    return [bytes(int(ROWS[y][b*16+x]) if y<14 else 0 for x in range(16) for y in range(16))
            for b in range(3)]


def tables():
    chunks = []
    for name, bank in zip(("WEST","MIDDLE","EAST"), banks()):
        cols = ["  "+" ".join(map(str,bank[i:i+16])) for i in range(0,256,16)]
        chunks.append("."+name+" := [\n"+"\n".join(cols)+"\n]")
    return "\n".join(chunks)+"\n"


def lua(x):
    if isinstance(x,str):
        return json.dumps(x)
    if isinstance(x,int):
        return str(x)
    if isinstance(x,dict):
        return "{"+",".join("["+lua(k)+"]="+lua(v) for k,v in x.items())+"}"
    return "{"+",".join(lua(v) for v in x)+"}"


def arena(rom):
    assert len(rom)==40976 and rom[:7]==b"NES\x1a\x02\x01\x01" and not any(rom[32784:])
    a=rom[16+BASE-0x8000:32784-6].rstrip(b"\xff")
    assert a[-1]==0x60
    return a


def compile_source(cli,d,source):
    d.mkdir()
    src=d/"world.vtl"
    src.write_text(";@target nes-nrom\n;@chr blank.chr\n;@mirroring vertical\n"+source)
    (d/"blank.chr").write_bytes(bytes(8192))
    rom=d/"world.nes"
    def build(limit=None):
        out=rom if limit is None else d/f"probe-{limit}.nes"
        cmd=[cli,src,"-o",out]+([] if limit is None else ["--cycle-limit",str(limit)])
        p=subprocess.run(cmd,capture_output=True,timeout=90)
        if p.returncode:
            if limit is not None and b"compile cycle limit at" in p.stderr:
                return False
            raise ValueError(p.stderr.decode())
        if limit is not None:
            assert out.read_bytes()==rom.read_bytes()
            out.unlink()
        return True
    build()
    return rom,build


def compile_cost(build):
    lo,hi=0,1_000_000
    while not build(hi):
        lo,hi=hi,hi*2
    while hi-lo>1:
        mid=(hi+lo)//2
        if build(mid): hi=mid
        else: lo=mid
    return lo


def run_rom(cli,out,name,text,fixed,measure,negative=None):
    d=out/name
    rom,build=compile_source(cli,d,text+(HERE/"fixture.vtl").read_text())
    data=arena(rom.read_bytes())
    # Five adjacent JSRs to distinct earlier arena addresses and a return.
    matches=[]
    for off in range(len(data)-15):
        if data[max(0,off-7):off]==bytes.fromhex("a9b48d00066060") and data[off:off+15:3]==b"\x20"*5 and data[off+15]==0x60:
            pcs=[int.from_bytes(data[off+i+1:off+i+3],"little") for i in range(0,15,3)]
            if all(BASE<=p<BASE+off for p in pcs) and len(set(pcs))==5:
                matches.append(pcs)
    pcs,=matches
    sites=sorted({BASE+i+3 for p in pcs for i in range(len(data)-2)
                  if data[i:i+3]==bytes([0x20,p%256,p//256])})
    payloads=[]
    if not fixed:
        for b,bank in enumerate(banks()):
            assert data.count(bank)==1, "missing/nonunique bank"
            start=data.index(bank); payloads.append(BASE+start)
            # Inverse check over emitted product bytes, independent of packing loop.
            for i,v in enumerate(data[start:start+256]):
                x,y=b*16+i//16,i%16
                assert v==(int(ROWS[y][x]) if y<len(ROWS) else 0)
    tests=cases(fixed)
    script=d/"observe.lua"
    script.write_text("\n".join(f"local {k}={lua(v)}" for k,v in
        [("CASES",tests),("ENTRIES",dict(zip(pcs,NAMES))),("RETURNS",sites),
         ("BANKS",payloads)])+"\n"+(HERE/"observe.lua").read_text())
    try:
        directory=run(Path(os.environ["MESEN_AGENT"]).resolve(),rom,script,
                      360,marker=MARKER,timeout=90)
    except RunFailure as err:
        if negative and err.kind=="verification" and re.search(negative,str(err)):
            print(name,"REJECTED:",str(err).split("logs:")[0][-500:],flush=True)
            return
        raise
    if negative:
        raise AssertionError("mutation accepted: "+name)
    logs=[json.loads(line) for line in (directory/"stdout.jsonl").read_text().splitlines()]
    log=next(e["text"] for e in logs if e["event"]=="lua_log")
    # Mesen includes a script banner; retain only measurements.
    info={"fixture_source_sha256":sha((d/"world.vtl").read_bytes()),
          "rom_sha256":sha(rom.read_bytes()),"arena_bytes":len(data),
          "case_count":len(tests),"kernel_entries":dict(zip(NAMES,pcs)),
          "measurements":[s for s in log.splitlines() if s.startswith(("TOTAL ","LOCAL ","RESOURCE ","COUNT "))]}
    if measure:
        info["compile_cycles"]=compile_cost(build)
        core,core_build=compile_source(cli,out/(name+"-core"),text)
        info["core_only_arena_bytes"]=len(arena(core.read_bytes()))
        info["core_only_compile_cycles"]=compile_cost(core_build)
        info["core_only_rom_sha256"]=sha(core.read_bytes())
    print(json.dumps({name:info},indent=2),flush=True)
    return info


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--cli",type=Path,default=ROOT/"target/debug/vtlxx6502")
    ap.add_argument("--out",type=Path)
    ap.add_argument("--tables",action="store_true",help="emit the reusable VTLXX declarations")
    ap.add_argument("--measure",action="store_true",help="measure adjacent compilation limits")
    ap.add_argument("--negative",action="store_true")
    args=ap.parse_args()
    check_map()
    if args.tables:
        print(tables(),end="")
        return
    out=args.out or Path(tempfile.mkdtemp(prefix="world1177-"))
    out.mkdir(exist_ok=True)
    # Extract only the fixed kernel from this locked branch's pristine reference sample.
    old=(ROOT/"crates/vtlxx/examples/nes/maze/maze.vtl").read_text()
    old=old[old.index("  .MAZE :="):old.index("; Actor slots:")]
    new=tables()+(HERE/"kernel.vtl").read_text()+"\n"
    results={}
    for name,kernel,fixed in [("fixed",old,True),("world",new,False)]:
        results[name]=run_rom(args.cli.resolve(),out,name,kernel,fixed,args.measure)
    if args.negative:
        for n,old,new_part,pattern in [
                ("wrong-bank","TL=.MIDDLE(TL)","TL=.WEST(TL)",r"bank_260: T got 0 expected 1"),
                ("lost-carry","P=P\x2b1 W=P+7","PL=PL+1 W=P+7",r"seam_move_255_1_1: [XS] got"),
                ("publish-failure","~=X,Y,0","~=P,Q,0",r"(seam_move_|open_|block_).*: [XY] got")]:
            assert new.count(old)==1
            run_rom(args.cli.resolve(),out,n,new.replace(old,new_part),False,False,pattern)
    (out/"results.json").write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    main()
