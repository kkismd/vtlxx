"""Rebuild the published C1 patch, then the C2 extension. Never patch a product ref."""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
BYTE=HERE.parent/"byte"
sys.path.insert(0,str(BYTE))
from machine import digest, link, segments, symbols, timeline
from backend import template, verify as check_backend
from check_cli import check as check_cli

BASE="07491c238248e9ef3e085e358178c409f34af7d3"
C1_MERGE="256a9b0a1c77a457af65f43a552831691af10377"
C1_PATCH="98e2684ab75f90b84187bcead102712660b6f75825e40de11b9434c42a3f7da9"


def traced(tree,linked,name,body,prefix,expected,peak,op=None,n=0,pad=0,seed=False,bus=False,empty=False,mutate=False):
    from nes_runner import run,RunFailure
    d=linked/name;d.mkdir()
    before=(f".PD:=[{' '.join(['7']*pad)}] " if pad else "")+".SH:=4 "
    init=("~="+",".join(f"${v:04X}" for v in prefix)+" ") if prefix else ""
    src=d/"input.vtl";source=before+"&=p [ "+body+" ] A=$5A33 B=$81A7 C=$7055 "+init+"p=()"
    src.write_text(source)
    rom=d/"target.nes"
    sp.run([tree/"target/debug/vtlxx6502",src,"--target","nes-nrom","--chr",
            tree/"crates/vtlxx/tests/fixtures/nes/formal.chr","--mirroring","horizontal","-o",rom],
           check=True,capture_output=True)
    s=symbols(linked,"cross");arena=s["cc_arena"];raw=rom.read_bytes()
    # Optional leading table is a three-byte JMP plus payload; first empty driver is RTS.
    pos=(3+pad if pad else 0)
    body_start=pos+1
    metrics={}
    for mode in ("raw","cross"):
        metrics[mode],gen=timeline(linked,mode,source)
        assert gen[pos]==0x60
        if n:
            code=template(symbols(linked,mode),op,n)
            at=gen.index(code,body_start);assert gen.count(code)==1
            # A source with an actual lhs pushes it before the shift: do not
            # include that generated code or the eventual store in unit cost.
            if seed: assert at==body_start
        if mode=="cross":
            assert raw[16+arena-0x8000:16+arena-0x8000+len(gen)]==gen
    if n:
        after=at+len(code)
        end=after+(0 if seed else 5)  # LDX #index; JSR rt_store_reg for whole A
    else:
        end=body_start+{"oldcopy":8,"oldword":22,"oldbyte":8}[name]
    assert gen[end]==0x60
    guard=arena+at if n else 0
    crossed=n and ((guard+4)>>8!=(guard+7)>>8)
    cycles=(6+12*n+int(bool(crossed))) if n else 0
    h=dict(entry=arena+body_start,last=arena+end,shift=guard,after=(arena+after if n else 0),
           cycles=cycles,expected=expected,peak=peak,seed=seed,bus=bus,empty=empty,
           depth=s["rt_depth"],lo=s["rt_stack_lo"],hi=s["rt_stack_hi"],regs=s["rt_regs"],under=s["rt_underflow"])
    lua=d/"check.lua"
    lua.write_text("local H={"+",".join(f"{k}={str(v).lower()}" for k,v in h.items())+
                   ",prefix={"+",".join(map(str,prefix))+"}}\n"+(HERE/"observe.lua").read_text())
    def execute(image):
        result=run(os.environ["MESEN_AGENT"],image,lua,8,marker="SHIFT1142_OK")
        events=map(json.loads,(result/"stdout.jsonl").read_text().splitlines())
        return next(line for e in events if e["event"]=="lua_log" for line in e["text"].splitlines()
                    if line.startswith("WORD_METRIC"))
    log=execute(rom)
    row=dict(source_sha256=digest(src),rom_sha256=digest(rom),body_B=end-body_start,
             code_hex=gen[body_start:end].hex(),guard_cross=bool(crossed),target_log=log,compile=metrics)
    if mutate:
        # ROR lo-1,X -> ROR hi-1,X: same size, same cycles, incorrect carry propagation.
        bad=bytearray(raw);offset=16+guard-0x8000+10
        assert op==1 and raw[offset]==s["rt_stack_lo"]-1
        bad[offset]=s["rt_stack_hi"]-1;badrom=d/"wrong-plane.nes";badrom.write_bytes(bad)
        try:execute(badrom)
        except RunFailure as exc:assert exc.kind=="verification" and "shifted top" in str(exc),exc
        else:raise AssertionError("wrong-plane control escaped")
        row["negative"]="wrong rotate plane caught by shifted top"
    return row


def main():
    p=argparse.ArgumentParser()
    for key in ("c1","c2","out"):p.add_argument(key,type=lambda a:Path(a).resolve())
    args=p.parse_args();args.out.mkdir()
    assert digest(BYTE/"compiler.patch")==C1_PATCH
    sys.path.insert(0,str(args.c2/"crates/vtlxx/tests/common"))
    report={"base":BASE,"c1_merge":C1_MERGE,"c1_patch_sha256":C1_PATCH,
            "c2_patch_sha256":digest(HERE/"compiler.patch"),"variants":{},
            "tools":{n:digest(shutil.which(n)) for n in ("ca65","ld65","sim65")}}
    report["tools"].update(mesen=digest(os.environ["MESEN_AGENT"]),py65=importlib.metadata.version("py65"),
                           rust=sp.check_output(["rustc","-V"],text=True).strip())
    prefix=[0x1357,0xa6e1];full=[0x1180+i*0x101 for i in range(15)]+[0x81a7]
    for key,tree in (("C1",args.c1),("C2",args.c2)):
        # Validate the checkout against pinned content, not an untrusted
        # candidate binary. Use temporary git index to compose the exact tree.
        env=dict(os.environ,GIT_INDEX_FILE=str(args.out/(key+".index")))
        def gi(*a,**kw):return sp.check_output(["git","-C",tree,*a],env=env,**kw)
        gi("read-tree",BASE)
        gi("apply","--cached",BYTE/"compiler.patch")
        if key=="C2":gi("apply","--cached",HERE/"compiler.patch")
        assert not gi("diff","--name-only","--","crates","docs"),"checkout differs from composed index"
        out=args.out/key;link(tree,out)
        sp.run(["cargo","build","--workspace","--locked","--target-dir",tree/"target"],cwd=tree,check=True)
        rows={}
        def case(name,body,pref,result,peak,**kw):
            rows[name]=traced(tree,out,name,body,pref,result,peak,**kw)
        case("oldcopy","A=B",prefix,0x81a7,2)
        case("oldword","A=B+1",prefix,0x81a8,4)
        case("oldbyte","AL=BL>>4",prefix,0x5a0a,2)
        if key=="C2":
            for name,n,op,pad,vals in [("right4cross",4,1,0,full),("right4",4,1,3,full),
                                       ("left1",1,0,0,[0x81a7]),("right8",8,1,3,[0xffa5]),
                                       ("left15",15,0,3,[0x8001]),("right15",15,1,3,[0x8000])]:
                count=".SH" if n==4 else ("$F" if n==15 else str(n))
                val=vals[-1];result=(val//2**n if op else val*2**n%65536)
                case(name,"~=~"+(">>" if op else "<<")+count,vals,result,len(vals),
                     n=n,op=op,pad=pad,seed=True,mutate=name=="right4")
            case("word","A=B>>4",prefix,0x081a,3,n=4,op=1)
            case("mmio","A=:($4016)>>1",prefix,0,3,n=1,op=1,bus=True)
            case("empty","~=~<<1",[],0,0,n=1,op=0,seed=True,empty=True)
            assert rows["right4cross"]["guard_cross"] and not rows["right4"]["guard_cross"]
            report["backend"]=check_backend(out)
            report["cli"]=check_cli(out,tree/"target/debug/vtlxx6502")
        report["variants"][key]={"roms":rows,"products":{m:{"sha256":digest(out/f"{m}.bin"),
            "bytes":(out/f"{m}.bin").stat().st_size,"segments":segments(out,m)}
            for m in ("raw","sim","cross")}}
    for name in ("oldcopy","oldword","oldbyte"):
        assert report["variants"]["C1"]["roms"][name]["rom_sha256"]==report["variants"]["C2"]["roms"][name]["rom_sha256"]
    (args.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("PASS:",args.out/"report.json")

if __name__=="__main__":main()
