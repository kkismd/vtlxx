"""Run against clean C0 and an independently patched C1. See README for invocation."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess as sp
import sys

sys.dont_write_bytecode=True
from cases import verify as check_cli
from machine import backend, digest, link, segments, symbols, timeline

BASE="07491c238248e9ef3e085e358178c409f34af7d3"
HERE=Path(__file__).resolve().parent
CORE="crates/vtlxx/6502/"


def formal(tree,linked,cli,name,body,code,cycles,expected,negative=False):
    from nes_runner import run,RunFailure
    d=linked/name; d.mkdir()
    source=(".SH:=4 &=unit"+(",8" if name=="bus" else "")+" [ "+body+" ] "+
            "I=1 J=3 A=$5A33 B=$C697 K=$02AF N=$FE38 T=$7D14 "+
            "~=$1357,$BEEF unit=() :=$0610,$55")
    src=d/"input.vtl";src.write_text(source)
    rom=d/"unit.nes"
    sp.run([cli,src,"--target","nes-nrom","--chr",tree/"crates/vtlxx/tests/fixtures/nes/formal.chr",
            "--mirroring","horizontal","-o",rom],check=True,capture_output=True)
    raw=rom.read_bytes()
    assert len(raw)==40976
    sym=symbols(linked,"cross")
    arena=sym["cc_arena"]
    a=arena+1  # first empty driver chunk (RTS), then first procedure
    metrics={}
    for mode in ("raw","cross"):
        metrics[mode],generated=timeline(linked,mode,source)
        if mode=="cross":
            assert raw[16+arena-0x8000:16+arena-0x8000+len(generated)]==generated
            assert generated[:len(code)+2]==b"\x60"+code+b"\x60",(name,generated[:len(code)+2].hex(),code.hex())
    cfg={"regs":sym["rt_regs"],"depth":sym["rt_depth"],"lo":sym["rt_stack_lo"],
         "hi":sym["rt_stack_hi"],"start":a,"last":a+len(code),"cycles":cycles,"expect":expected,
         "bus":name=="bus","q":name=="quotient","n":int(name[5:]) if name.startswith("shift") else 0}
    lua=d/"check.lua";lua.write_text("local H={"+",".join(k+"="+(str(v).lower()) for k,v in cfg.items())+"}\n"+
                                     (HERE/"observe.lua").read_text())
    logdir=run(os.environ["MESEN_AGENT"],rom,lua,8,marker="SHIFT1141_OK")
    log=next(json.loads(l)["text"] for l in (logdir/"stdout.jsonl").read_text().splitlines()
             if json.loads(l)["event"]=="lua_log")
    row={"source_sha256":digest(src),"rom_sha256":digest(rom),"body_bytes":len(code),
         "code_hex":code.hex(),"target_log":next(l for l in log.splitlines() if l.startswith("SHIFT_METRIC")),
         "compile":metrics}
    if negative:
        broken=bytearray(raw);pos=16+a-0x8000+2
        assert broken[pos]==0x4a
        broken[pos]=0x0a  # same byte count and timing, wrong result on $97
        bad=d/"wrong-direction.nes";bad.write_bytes(broken)
        try:run(os.environ["MESEN_AGENT"],bad,lua,8,marker="SHIFT1141_OK")
        except RunFailure as exc:
            assert exc.kind=="verification" and "shift result" in str(exc),exc
        else:raise AssertionError("wrong-direction mutation escaped")
        row["negative"]="detected wrong direction: shift result"
    return row


def git(tree,*args):
    return sp.check_output(["git","-C",tree,*args])


def main():
    p=argparse.ArgumentParser()
    for arg in ("base","candidate","out"):p.add_argument(arg,type=lambda s:Path(s).resolve())
    args=p.parse_args();out=args.out;out.mkdir()
    assert git(args.base,"rev-parse","HEAD").decode().strip()==BASE
    assert git(args.candidate,"rev-parse","HEAD").decode().strip()==BASE
    assert not git(args.base,"diff","HEAD","--","crates","docs")
    patch=HERE/"compiler.patch"
    assert git(args.candidate,"diff","HEAD","--","crates","docs")==patch.read_bytes()
    sys.path.insert(0,str(args.base/"crates/vtlxx/tests/common"))
    report={"base":BASE,"patch_sha256":digest(patch),"variants":{},"tools":{}}
    for n,cmd in (("rust",["rustc","--version"]),("cc65",["ca65","--version"])):
        report["tools"][n]=sp.check_output(cmd,stderr=sp.STDOUT,text=True).strip()
    import importlib.metadata,shutil
    report["tools"]["py65"]=importlib.metadata.version("py65")
    for n,path in (("ca65",shutil.which("ca65")),("ld65",shutil.which("ld65")),
                   ("sim65",shutil.which("sim65")),("mesen",os.environ["MESEN_AGENT"])):
        report["tools"][n+"_sha256"]=digest(path)
    for ver,tree in (("C0",args.base),("C1",args.candidate)):
        d=out/ver;link(tree,d)
        sp.run(["cargo","build","--workspace","--locked","--target-dir",tree/"target"],cwd=tree,check=True)
        cli=tree/"target/debug/vtlxx6502"
        s=symbols(d,"cross");reg=lambda c:s["rt_regs"]+2*(ord(c)-65)
        R=lambda *xs:bytes(xs)
        def loadstore(dst,src,shift=b""):return R(0xa5,src)+shift+R(0x85,dst)
        ra,rb,rk,rn,rt,ri,rj=map(reg,"ABKNTIJ")
        cases=[("old","AL=BL",loadstore(ra,rb),6,0x97)]
        if ver=="C1":
            for n,operation,opcode in ((1,"<<",10),(4,">>",74),(7,"<<",10)):
                cases.append((f"shift{n}",f"AL=BL{operation}{n}",loadstore(ra,rb,R(opcode)*n),
                              6+2*n,(0x97<<n)&255 if opcode==10 else 0x97>>n))
            cases.extend([
             ("quotient","NL=KL>>4 TL=KH<<4 NL=NL|TL NH=0",
              loadstore(rn,rk,R(74)*4)+loadstore(rt,rk+1,R(10)*4)+
              R(0xa5,rn,0x05,rt,0x85,rn,0xa9,0,0x85,rn+1),42,0),
             ("bus",":=($2000,JL),:($4015,IL)>>.SH :=$2003,~ AL=~",
              R(0xa4,ri,0xb9,0x15,0x40)+R(74)*4+
              R(0xa4,rj,0x99,0,0x20,0x8d,0x03,0x20,0x85,ra),30,0)])
        rows={n:formal(tree,d,cli,n,b,c,t,v,n=="shift4") for n,b,c,t,v in cases}
        report["variants"][ver]={"products":{m:{"file_bytes":(d/f"{m}.bin").stat().st_size,
                  "sha256":digest(d/f"{m}.bin"),"segments":segments(d,m)} for m in ("raw","sim","cross")},
                  "roms":rows}
        if ver=="C1":
            report["backend"]=backend(d)
            report["cli"]=check_cli(d,cli)
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print("PASS:",out/"report.json")
if __name__=="__main__":main()
