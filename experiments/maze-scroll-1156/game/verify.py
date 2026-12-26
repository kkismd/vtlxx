#!/usr/bin/env python3
"""Product compiler -> finite NES ROM -> real serial controller + checked RAM."""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from cases import NAMES, OWN, HERE, cases

WORLD=HERE.parent/"world"
ROOT=HERE.parents[2]
sys.path.insert(0,str(WORLD))
spec=importlib.util.spec_from_file_location("terrain_verify",WORLD/"verify.py")
w=importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
FIXED=(ROOT/"crates/vtlxx/examples/nes/maze/maze.vtl").read_text()
PAD=FIXED[FIXED.index("&=sample,8"):FIXED.index("; Called once per game update")]
OLD=FIXED[FIXED.index("; Actor IDs"):FIXED.index("; #856 Pulse")]
MARKER="VTLXX_GAME_COMPLETE"


def core():
    tables=subprocess.check_output([sys.executable,WORLD/"verify.py","--tables"]).decode()
    return tables+(WORLD/"kernel.vtl").read_text()+"\n"+(HERE/"game.vtl").read_text()+"\n"


def rows(fixed):
    own=sorted(set(OWN)-set(range(48,53))-set(range(56,64))) if fixed else OWN
    def encode(s):
        if not s:return ""
        s=s.copy()
        if fixed:
            for i in range(5):s[1+i]+=256*s[48+i]
            for i in range(8):s[32+i]+=256*s[56+i]
        return "".join(f"{s[i]:04x}" for i in own)
    return own,[[tag,op,p,encode(before),encode(after),regs] for tag,op,p,before,after,regs in cases(fixed)]


def check(cli,out,name,fragment,fixed=False,measure=False,negative=None):
    d=out/name
    driver=PAD+(HERE/"fixture.vtl").read_text().replace("ENTRIES"," ".join(n+"=()" for n in NAMES))
    rom,build=w.compile_source(cli,d,fragment+driver)
    data=w.arena(rom.read_bytes())
    found=[]
    for off in range(len(data)-3*len(NAMES)-1):
        end=off+3*len(NAMES)
        if data[max(0,off-7):off]!=bytes.fromhex("a9b48d00066060") or data[off:end:3]!=b"\x20"*len(NAMES) or data[end]!=0x60:continue
        found.append([int.from_bytes(data[i+1:i+3],"little") for i in range(off,end,3)])
    pcs,=found
    assert len(set(pcs))==len(NAMES) and all(w.BASE<=p<w.BASE+len(data) for p in pcs)
    sites=sorted({w.BASE+i+3 for p in pcs for i in range(len(data)-2) if data[i:i+3]==bytes([0x20,p%256,p//256])})
    own,tests=rows(fixed)
    if negative:
        # Keep the discriminating fixture first; never mistake a timeout for rejection.
        tests=[c for c in tests if c[0]==negative[0]]
        assert len(tests)==1 and tests[0][3]
    script=d/"observe.lua"
    constants={"ENTRIES":dict(zip(pcs,NAMES)),"RETURNS":sites,"CASES":tests,"NAMES":NAMES,"OWN":own}
    script.write_text("\n".join("local "+k+"="+w.lua(v) for k,v in constants.items())+"\n"+(HERE/"observe.lua").read_text())
    try:
        logs=w.run(Path(os.environ["MESEN_AGENT"]).resolve(),rom,script,500 if not fixed and not negative else 60,
                   marker=MARKER,timeout=120)
    except w.RunFailure as e:
        if negative and e.kind=="verification" and re.search(negative[1],str(e)):
            print(name,"rejected:",re.search(negative[1],str(e)).group());return
        raise
    assert not negative,"wrong implementation passed: "+name
    events=[json.loads(l) for l in (logs/"stdout.jsonl").read_text().splitlines()]
    lines=next(e["text"] for e in events if e["event"]=="lua_log").splitlines()
    res={"case_count":len(tests),"fixture_sha256":w.sha((d/"world.vtl").read_bytes()),
         "rom_sha256":w.sha(rom.read_bytes()),"chr_sha256":w.sha(rom.read_bytes()[-8192:]),"arena_bytes":len(data),
         "core_procedures":len(re.findall(r"^\s*&=",fragment,re.M)),"integer_names":len(re.findall(r"^\s*\.\w+\s*:=\s*(?!\s*\[)\S",fragment,re.M)),
         "static_columns":len(re.findall(r"^\s*\.\w+\s*:=\s*\[",fragment,re.M)),
         "measurements":[l for l in lines if l.startswith(("COST ","RESOURCE ","NATURAL "))]}
    if measure:
        r,b=w.compile_source(cli,out/(name+"-core"),fragment)
        res.update(compile_cycles=w.compile_cost(build),core_arena_bytes=len(w.arena(r.read_bytes())),
                   core_compile_cycles=w.compile_cost(b),core_sha256=w.sha((r.parent/"world.vtl").read_bytes()),core_rom_sha256=w.sha(r.read_bytes()))
    print(json.dumps({name:res},indent=2),flush=True);return res


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--cli",type=Path,default=ROOT/"target/debug/vtlxx6502")
    ap.add_argument("--out",type=Path,default=None)
    ap.add_argument("--source",action="store_true",help="emit reusable fragment without driver or metadata")
    ap.add_argument("--measure",action="store_true")
    ap.add_argument("--negative",action="store_true")
    args=ap.parse_args()
    source=core()
    if args.source:print(source,end="");return
    cli=args.cli.resolve();out=args.out or Path(tempfile.mkdtemp(prefix="game1178-"));out.mkdir(exist_ok=True)
    result={"fixed":check(cli,out,"fixed",OLD,True,args.measure),"world":check(cli,out,"world",source,False,args.measure)}
    if args.negative:
        for name,good,bad,tag,expect in (
            ("low-target","R=P-A ] [ R=A-P","RH=0 RL=PL-AL ] [ RH=0 RL=AL-PL","target_0",r"target_0: E got \d+ expected 2"),
            ("low-hit","R=X-P %=R<8","R=X-P %=RL<8","point_516_180",r"point_516_180: G got 2 expected 7"),
            ("cross-pool","K=.PLAYER_SHOT0 E=.ALLY_SHOT0","K=.PLAYER_SHOT0 E=.SHOT_COUNT","only_ally",r"only_ally: storage \d+ got \d+ expected \d+"),
        ):
            assert source.count(good)==1
            check(cli,out,name,source.replace(good,bad),negative=(tag,expect))
    (out/"results.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":main()
