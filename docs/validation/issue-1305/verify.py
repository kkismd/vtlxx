"""G4c product ROM oracle. Usage: verify.py EE778D7_CHECKOUT CLI NEW_OUTPUT MODE."""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

here=Path(__file__).resolve().parent
root=here.parents[2]
archive,cli,out=(Path(s).resolve() for s in sys.argv[1:4])
mode=sys.argv[4]
assert mode in ("win","loss","peak","right","hold")
assert subprocess.check_output(["git","-C",archive,"rev-parse","HEAD"],text=True).strip()=="ee778d7cccb27154140a8dc79bae83db88ec8b9a"
subprocess.run(["git","-C",archive,"diff","--quiet","HEAD","--","experiments","crates/vtlxx/tests/common","crates/vtlxx/examples/nes/maze"],check=True)
out.mkdir(parents=True,exist_ok=False)
sys.dont_write_bytecode=True
sys.path[:0]=[str(archive/"experiments/maze-scroll-1156/game"),str(here.parent/"issue-1304"),str(archive/"experiments/maze-scroll-perf-875/hit-x-first"),str(root/"crates/vtlxx/tests/common")]
import model
from build import build
import product
from nes_runner import execute
g=product.g
sample=root/"crates/vtlxx/examples/nes/maze-scroll"
src=sample/"maze-scroll.vtl"
s=src.read_text()
mutant=os.environ.get("G4C_MUTANT")
if mutant=="dummy-read":s=s.replace("textbyte=() IL=IL+1",":=$2007,TL IL=IL+1")
elif mutant=="no-edge":s=s.replace("@L=.PREV,PL","@L=.PREV,0")
elif mutant=="half-clear":s=s.replace("*=JL<64 [ zeroline=()","*=JL<32 [ zeroline=()")
elif mutant=="stale-oam":s=s.replace("clearnts=() hideall=()","clearnts=()")
elif mutant=="stale-scroll":s=s.replace(":=$2000,$80 :=$2005,0 :=$2005,0 :=$2001,$0A",":=$2000,$81 :=$2005,0 :=$2005,0 :=$2001,$0A")
elif mutant:raise ValueError(mutant)
# Separate artificial driver: use six fresh waits after staging before the
# actual publish routine. No extra procedure or modified shipping code.
if mode=="hold":
    assert s.count("EL=@L(.EVENT)&52 %=EL [ hudprep=() ] publish=()")==1
    s=s.replace("EL=@L(.EVENT)&52 %=EL [ hudprep=() ] publish=()","EL=@L(.EVENT)&52 %=EL [ hudprep=() ] Z=0 *=Z<6 [ fresh=() Z=Z+1 ] publish=()")
prefix,driver=s.split("apuinit=() enable=()\n")
assert driver.strip()=="*=1 [ text=0 play=() text=@(.PHASE) ]"
def linked(tag,code):
    return build(out/tag,cli,code.replace(";@chr maze-scroll.chr",";@chr maze.chr"),root,archive,g)
p=linked("product",s)
binary=out/"production.nes"
if mutant or mode=="hold":binary.write_bytes(p["rom"].read_bytes())
else:
    subprocess.run([cli,src,"-o",binary],check=True)
    assert p["rom"].read_bytes()==binary.read_bytes()
names=re.findall(r"^\s*&=(\w+)(?:,8)?\s*\[",prefix,re.M)
meta=linked("map",prefix+"\n"+" ".join(n+"=()" for n in names)+"\n")
width=3*len(names);data=meta["data"]
notify_offset=16+p["labs"]["nes_nmi_operand"]-0x8000
notify=int.from_bytes(binary.read_bytes()[notify_offset:notify_offset+2],"little")
j=3*names.index("notify")
end,=[i for i in range(len(data)-width) if data[i:i+width:3]==bytes([32])*len(names)
      and data[i+width]==96 and int.from_bytes(data[i+j+1:i+j+3],"little")==notify]
calls=data[end:end+width]
pc={n:int.from_bytes(calls[3*i+1:3*i+3],"little") for i,n in enumerate(names)}
assert meta["data"][:end]==p["data"][:end] and len(set(pc.values()))==len(names)
L=g.layout(p,pc)
if mode=="hold":
    normal=out/"untouched.nes"
    subprocess.run([cli,src,"-o",normal],check=True)
    raw=normal.read_bytes()[16+g.BASE-0x8000:16+32768-6]
    # Everything before tick, including game/stage/publish, is the same.
    cut=pc["tick"]-g.BASE
    assert raw[:cut]==p["data"][:cut]
    assert hashlib.sha256(normal.read_bytes()).hexdigest()=="1e6d4b61fe2e64c6893e7a3459660c6c4461897b4401c349acca9969b16da1a9"
rows=[r[:16]+r[17:32]+r[33:] for r in model.WORLD]
model.tile=lambda x,y:0<=x<736 and 0<=y<224 and rows[y//16][x//16]=='1'
def spawn(pad):
    d=model.spawn(pad);d[4]=356;d[5]=660;return d
def steps(pad,inputs,limit=900):
    d=spawn(pad);seq=[dict(pad=pad,state=d.copy())]
    for i in range(limit):
        btn=inputs(i);model.tick(d,btn);seq.append(dict(pad=btn,state=d.copy()))
        if d[23]:break
    return seq
win=mode=="win";initial=8+(16 if win else 128)
def inputs(i):
    return ((16 if i<16 else ((128 if i<400 else 64)|int(i%31==0))) if win else 128) | (8 if i in (4,426 if win else 232) else 0)
regular=steps(initial,inputs)
assert len(regular)==(428 if win else 234) and regular[-1]["state"][23]==(1 if win else 2)
if mode in ("peak","right","hold"):
    d=spawn(initial)
    if mode in ("peak","hold"):
        model.actor(d,0,251,180,1);d[25]=260;d[26]=1
        for i,x in enumerate((24,48,72,96,320,352,384,416)):model.shot(d,i,x,180,1)
    else:model.actor(d,0,660,84,1);model.actor(d,4,660,84,0)
    before=d.copy();model.tick(d,128)
    regular=[regular[0],dict(pad=128,state=d,before=before)]
    if mode=="right":regular[0]=dict(pad=initial,state=before.copy())
replay=steps(137,lambda i:[129,129,128,129,16,128][i],6)
config=dict(L=L,rows=rows,seq=regular,replay=replay,mode=mode)
script=out/"trace.lua"
script.write_text("\n".join("local "+k+"="+g.g2.lua(v) for k,v in config.items())+"\n"+(here/"trace.lua").read_text())
frames=len(regular)+150
cmd=[os.environ["MESEN_AGENT"],str(binary),"--frames",str(frames),"--timeout","598","--lua-timeout","60","--home",str(out/"home"),"--lua",str(script)]
rc=execute(cmd,out,600,dict(os.environ,DISPLAY="",WAYLAND_DISPLAY=""))
events=[json.loads(v) for v in (out/"stdout.jsonl").read_text().splitlines()]
log,=[v for v in events if v["event"]=="lua_log"]
(out/"trace.txt").write_text(log["text"])
if mutant:
    expected={"dummy-read":"unexpected PPUDATA read","no-edge":"storage 22","half-clear":"clear order","stale-oam":"shadow OAM","stale-scroll":"nametable/scroll"}[mutant]
    assert not events[-1].get("ok") and log["error_count"]>0 and expected in log["text"],log["text"][-800:]
    print("detected",mutant,expected);sys.exit(0)
assert rc==0 and events[-1]["reason"]=="frame_limit" and events[-1]["ok"] and events[-1]["frames_executed"]==frames and log["error_count"]==0 and log["text"].splitlines().count("G4C_COMPLETE")==1,log["text"][-500:]
lines=log["text"].splitlines()
def png(path,w,h,raw):
    def chunk(key,buf):return struct.pack(">I",len(buf))+key+buf+struct.pack(">I",zlib.crc32(key+buf))
    buf=b"".join(b"\0"+raw[i:i+3*w] for i in range(0,len(raw),3*w))
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",w,h,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(buf,9))+chunk(b"IEND",b""))
for line in lines:
    if not line.startswith("PIX "):continue
    _,name,encoded=line.split()
    rgb=b"".join(bytes.fromhex(r)*int(n) for n,r in re.findall(r"(\d+):([0-9a-f]{6}),",encoded))
    assert len(rgb)==256*240*3
    png(out/(name+"-full.png"),256,240,rgb);png(out/(name+"-crop.png"),256,224,rgb[8*768:-8*768])
ledger=[list(map(int,l[4:].split(","))) for l in lines if l.startswith("ROW ")]
with (out/"updates.csv").open("w",newline="") as f:
    w=csv.writer(f,lineterminator="\n");w.writerow(("game","tick","camera","window","interval","wall","wait","net","VBlank"));w.writerows(ledger)
print(mode,*(l for l in lines if l.startswith(("SCENE ","RESOURCES ","G4C_"))),sep="\n")
metrics=[r for r in ledger if r[0]==1]
print(len(metrics),"updates; peak/mean net",max(r[-2] for r in metrics),sum(r[-2] for r in metrics)/len(metrics),"minimum VBlank",min(r[-1] for r in metrics))
info=dict(p["info"])
if mode=="hold" or mutant:
    info.update(fixture=mode if not mutant else mutant)
else:
    info.update(source_bytes=src.stat().st_size,source_sha256=hashlib.sha256(src.read_bytes()).hexdigest())
if os.environ.get("G4C_RESOURCES")=="1":
    old=out/"baseline";old.mkdir()
    oldsrc=old/"maze-scroll.vtl"
    oldsrc.write_bytes(subprocess.check_output(["git","show","b5f5155d69733b8215d0c8d3f0729f0de031db30:crates/vtlxx/examples/nes/maze-scroll/maze-scroll.vtl"],cwd=root))
    (old/"maze-scroll.chr").write_bytes((sample/"maze-scroll.chr").read_bytes())
    oldrom=old/"baseline.nes";subprocess.run([cli,oldsrc,"-o",oldrom],check=True)
    assert hashlib.sha256(oldrom.read_bytes()).hexdigest()=="2bbb1ccd3c86171e86068cc42774355fae1af6013e10358750d9f0f119d7e0ac"
    def fits(n):
        target=out/"limited.nes"
        r=subprocess.run([cli,src,"-o",target,"--cycle-limit",str(n)],capture_output=True)
        if r.returncode==0:assert target.read_bytes()==binary.read_bytes();target.unlink();return True
        assert r.returncode==2 and b"cycle limit" in r.stderr and not target.exists(),r.stderr
        return False
    lo,hi=1,1<<25
    assert not fits(lo) and fits(hi)
    while hi-lo>1:
        mid=(hi+lo)//2
        if fits(mid):hi=mid
        else:lo=mid
    info.update(compile_cycles=lo,smallest_successful_limit=hi)
(out/"resources.json").write_text(json.dumps(info,indent=2)+"\n")
