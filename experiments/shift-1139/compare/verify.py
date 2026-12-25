"""Rebuild and trace only the four approved variants, from isolated product trees."""
import argparse
import csv
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BYTE, WORD = HERE.parent/"byte", HERE.parent/"word"
sys.path[:0] = [str(BYTE), str(WORD)]
from machine import digest, link, segments, symbols, timeline
from backend import template
from fixtures import CONVERT, DIV16, PAGE16, oracle, proof, source

BASE = "07491c238248e9ef3e085e358178c409f34af7d3"
PATCHES = [(BYTE/"compiler.patch", "98e2684ab75f90b84187bcead102712660b6f75825e40de11b9434c42a3f7da9"),
           (WORD/"compiler.patch", "102bdb7377a5a81c3e3faaca2ebd81491e157c424ffbf5b228592498dbc102ac")]
PRIOR = "79153f64e81e77baadc961b22fc37504ba6d2456"
FIELDS = "K N body_cycles conversion_cycles clamp_cycles inner_cycles hw_stack_bytes peak_depth table_page_crosses taken_code_page_crosses div_iterations div_subtractions".split()


def git(tree,*args,env=None):
    return sp.check_output(["git","-C",tree,*args],env=env)


def boundary(gen,start):
    # Traverse instruction lengths, not a byte search for $60 inside an operand.
    from py65.devices.mpu6502 import MPU
    from py65.disassembler import Disassembler
    cpu=MPU();cpu.memory[:len(gen)]=gen
    dis=Disassembler(cpu)
    end=start
    while end<len(gen) and gen[end]!=0x60:
        n,_=dis.instruction_at(end)
        assert n and cpu.disassemble[gen[end]][0]!="???"
        end+=n
    assert end<len(gen)
    return end


def measure(tree,linked,method,handoff,output):
    from nes_runner import run,RunFailure
    s=symbols(linked,"cross");arena=s["cc_arena"]
    src=output/"source.vtl";rom=output/"target.nes";output.mkdir()
    prog,cases=source(method,handoff);src.write_text(prog)
    cli=tree/"target/debug/vtlxx6502";chrfile=tree/"crates/vtlxx/tests/fixtures/nes/formal.chr"
    sp.run([cli,src,"--target","nes-nrom","--chr",chrfile,"--mirroring","horizontal","-o",rom],
           check=True,capture_output=True)
    metrics={}
    for mode in ["raw","cross"]:
        metrics[mode],gen=timeline(linked,mode,prog)
    raw=rom.read_bytes();off=16+arena-0x8000
    assert len(raw)==40976 and raw[off:off+len(gen)]==gen
    entry=1;table_addrs=[]
    if method=="T":
        tab=0
        for payload in [DIV16,PAGE16]:
            assert gen[tab]==0x4c and gen[tab+3:tab+3+len(payload)]==bytes(payload)
            table_addrs.append(arena+tab+3)
            tab+=3+len(payload)
            assert struct.unpack_from("<H",gen,tab-len(payload)-2)[0]==arena+tab
        entry+=tab
    assert gen[entry-1]==0x60
    last=boundary(gen,entry)
    # Compile the identical leading source without its clamp to locate the
    # first clamp instruction; the measured image is unmodified.
    prefix=prog.split("&=calc")[0]+"&=calc [ "+CONVERT[method]+" ] calc=()"
    _,part=timeline(linked,"cross",prefix)
    cut=boundary(part,entry)
    assert gen[:cut]==part[:cut] and entry<cut<last
    conv=gen[entry:cut];unitlen=0
    if method=="D0":
        unit=b"\x20"+struct.pack("<H",s["rt_div"]);idx=conv.index(unit);unitlen=3
    elif method=="W":
        unit=template(s,1,4);idx=conv.index(unit);unitlen=len(unit)
    else:
        # First two assignments form the two reads or two shifts; last two
        # merge bytes and clear NH, explicitly part of the conversion cost.
        idx=0;unitlen=len(conv)-10
        assert conv[-4:]==bytes([0xa9,0,0x85,s["rt_regs"]+2*13+1])
    cfg=dict(entry=arena+entry,last=arena+last,cut=arena+cut,op=arena+entry+idx,
             opend=arena+entry+idx+unitlen,tab=method=="T",scratch=method in ("B","T"),
             regs=s["rt_regs"],depth=s["rt_depth"],lo=s["rt_stack_lo"],hi=s["rt_stack_hi"])
    if method=="D0":
        # Locate the unique actual ASL work_q and SBC work_d in the divide
        # routine. Only executions inside rt_div count, not static estimates.
        q,d=s["work_q"],s["work_d"]
        def absop(op,a):return bytes([op])+struct.pack("<H",a)
        lo=16+s["rt_div"]-0x8000
        end=lo+512
        def location(code):
            assert raw[lo:end].count(code)==1
            return raw.index(code,lo,end)-16+0x8000
        cfg.update(bit=location(absop(0x0e,q)+absop(0x2e,q+1)),
                   subtract=location(bytes([0x38])+absop(0xad,d+2)+absop(0xed,d)+absop(0x8d,d+2))+4)
    if handoff:
        assert gen[last+1]==0x60
        cfg.update(use=arena+last+2,usedone=arena+boundary(gen,last+2))
    lua=output/"observe.lua"
    cfgtext="local H={"+",".join(f"{k}={str(v).lower()}" for k,v in cfg.items())+",cases={"+",".join(
        "{%d,%d,%d,%d}"%(k,y,l,oracle(k)) for k,y,l in cases)+"}}\n"
    lua.write_text(cfgtext+(HERE/"observe.lua").read_text())
    def execute(img):
        d=run(os.environ["MESEN_AGENT"],img,lua,9,marker="CAM1143_OK")
        return next(e["text"] for e in map(json.loads,(d/"stdout.jsonl").read_text().splitlines())
                    if e["event"]=="lua_log").splitlines()
    log=execute(rom)
    rows=[list(map(int,line.split()[1:])) for line in log if line.startswith("ROW ")]
    uses=[list(map(int,line.split()[1:])) for line in log if line.startswith("USE ")]
    assert [r[0] for r in rows]==[c[0] for c in cases]
    assert len(uses)==(len(cases) if handoff else 0)
    for k,n,total,cv,cl,inner,hw,depth,crossed,bp,bits,subs in rows:
        assert cv+cl==total and inner>0 and inner<=cv and n==oracle(k)
        assert (bits,subs)==((16,(k//16).bit_count()) if method=="D0" else (0,0))
    rpt=dict(source_sha256=digest(src),rom_sha256=digest(rom),chr_sha256=digest(chrfile),compile=metrics,
             entry=cfg['entry'],clamp_entry=cfg['cut'],last_rts=cfg['last'],
             inner=[cfg['op'],cfg['opend']],table_payload_addresses=table_addrs,
             body_B=last-entry,conversion_B=cut-entry,code_hex=gen[entry:last].hex(),
             other_arena_B=len(gen)-(last-entry)-(266 if method=="T" else 0))
    if method=="B" and not handoff:
        bad=bytearray(raw);assert raw[off+cut-2:off+cut]==bytes([0x85,s["rt_regs"]+27])
        bad[off+cut-1]-=1  # STA NH -> STA NL, unchanged length and cycles
        badrom=output/"wrong-byte.nes";badrom.write_bytes(bad)
        try:execute(badrom)
        except RunFailure as e:assert e.kind=="verification" and "full-width N" in str(e),e
        else:raise AssertionError("negative control not detected")
        rpt["negative_control"]="STA NH to STA NL: full-width N mismatch"
    return rpt,rows,uses


def main():
    p=argparse.ArgumentParser()
    for arg in ['c0','c1','c2','out']:p.add_argument(arg,type=lambda s:Path(s).resolve())
    a=p.parse_args();a.out.mkdir();proof()
    sys.path.insert(0,str(a.c0/"crates/vtlxx/tests/common"))
    for patch,sha in PATCHES: assert digest(patch)==sha
    path="experiments/scroll-1127/present/"
    driver=git(a.c0,"show",PRIOR+":"+path+"driver.vtl")
    assert b"N=(K/16)-7 %=N<0 [ N=0 ] %=N>32 [ N=32 ]" in driver
    report=dict(product=BASE,predecessor="6a0e2239978334eaaf32cc2fb81231c059cf00d4",
                byte_patch=PATCHES[0][1],word_patch=PATCHES[1][1],
                scroll_commit=PRIOR,scroll_driver_sha256=hashlib.sha256(driver).hexdigest(),
                static_domain=769,tools={n:digest(shutil.which(n)) for n in ["ca65","ld65","sim65"]},
                links={},runs={})
    report['tools'].update(mesen=digest(os.environ["MESEN_AGENT"]),
                           mesen_core=digest(Path(os.environ["MESEN_AGENT"]).with_name("MesenCore.so")),py65=importlib.metadata.version("py65"),
                           rust=sp.check_output(["rustc","-V"],text=True).strip())
    allrows=[];hand=[];current={}
    for i,(name,tree,methods) in enumerate([("C0",a.c0,["D0","T"]),("C1",a.c1,["B"]),("C2",a.c2,["W","D0","T"])]):
        env=dict(os.environ,GIT_INDEX_FILE=str(a.out/(name+".index")))
        assert git(tree,"rev-parse","HEAD").decode().strip()==BASE
        git(tree,"read-tree",BASE,env=env)
        for patch,sha in PATCHES[:i]:git(tree,"apply","--cached",patch,env=env)
        assert not git(tree,"diff","--name-only",env=env)
        d=a.out/name;link(tree,d)
        report['links'][name]={m:{"sha256":digest(d/f"{m}.bin"),"bytes":(d/f"{m}.bin").stat().st_size,
                                      "segments":segments(d,m)} for m in ["raw","sim","cross"]}
        sp.run(["cargo","build","--workspace","--locked","--target-dir",tree/"target"],cwd=tree,check=True)
        for method in methods:
            for handoff in [False,True]:
                if handoff and name=="C2" and method in ("D0","T"):continue
                tag=name+"-"+method+("-use" if handoff else "")
                r,rows,u=measure(tree,d,method,handoff,d/tag)
                report['runs'][tag]=r
                if not handoff:
                    if method in current:
                        oldtag,oldrows=current[method]
                        old=report['runs'][oldtag]
                        assert r['source_sha256']==old['source_sha256'] and r['rom_sha256']==old['rom_sha256']
                        assert rows==oldrows
                    else:current[method]=(tag,rows)
                allrows.extend([[tag,*row] for row in rows]);hand.extend([[tag,*row] for row in u])
    for filename,header,rows in [('measurements.csv',['case',*FIELDS],allrows),
        ('handoff.csv',['case','K','Y','L','N','CL'],hand)]:
        with (a.out/filename).open("w",newline="") as f:
            w=csv.writer(f,lineterminator="\n");w.writerow(header);w.writerows(rows)
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("PASS",len(report['runs']), "ROMs;",len(allrows),"calls;",len(hand),"handoffs; 1 negative control")

if __name__=="__main__":main()
