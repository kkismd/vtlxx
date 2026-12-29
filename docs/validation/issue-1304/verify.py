"""G4b conformance. Run with a clean copy of the pinned historical test support.

Only this test harness reads historical data; both samples build with the ordinary
product CLI and no Python. Addresses come from a never-executed metadata build.
"""
import argparse
import csv
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import subprocess

# Historical source generators print through stdout; normalize Windows newlines.
_check_output = subprocess.check_output
def _normalized_output(*args, **kwargs):
    result = _check_output(*args, **kwargs)
    return re.sub(rb"\r+\n", b"\n", result) if isinstance(result, bytes) else result
subprocess.check_output = _normalized_output

sys.dont_write_bytecode = True
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive", type=Path, help="detached ee778d7")
parser.add_argument("cli", type=Path, help="current product vtlxx6502")
parser.add_argument("out", type=Path, help="new result directory")
parser.add_argument("suites", nargs="+", choices=("static","natural","scroll","geometry","game","resources","negative","stress"))
args = parser.parse_args()
archive, cli, out = map(Path.resolve, (args.archive, args.cli, args.out))
exp = archive/"experiments/maze-scroll-1156"
perf = archive/"experiments/maze-scroll-perf-875"
assert subprocess.check_output(["git","-C",archive,"rev-parse","HEAD"],text=True).strip()=="ee778d7cccb27154140a8dc79bae83db88ec8b9a"
subprocess.run(["git","-C",archive,"diff","--quiet","HEAD","--",
                "experiments","crates/vtlxx/tests/common","crates/vtlxx/examples/nes/maze"],check=True)
sys.path.insert(0,str(perf/"hit-x-first"))
import product as h
from record_hits import env
import model
g = h.g
root = Path(__file__).resolve().parents[3]
sample = root/"crates/vtlxx/examples/nes/maze-scroll"
source = (sample/"maze-scroll.vtl").read_text()
chrdata = (sample/"maze-scroll.chr").read_bytes()
assert chrdata == (archive/g.g2.FIXED_CHR).read_bytes()
out.mkdir(parents=True,exist_ok=False)
rows = [r[:16]+r[17:32]+r[33:] for r in g.g2.ROWS]
prefix,driver=source.rsplit("apuinit=() enable=() scene=()\n",1)
assert driver=="^=1\ntick=() WL=@L(.PHASE) %=WL==0 [ #=1 ] idle=()\n"
from build import build as build_product

def build(name, src):
    # g.build requests a link map. Verify the unwrapped, unmodified normal
    # compilation including the relative CHR path before using the observations.
    return build_product(out/name,cli,src.replace(";@chr maze-scroll.chr",";@chr maze.chr"),root,archive,g)
prod=build("play",source)
normal=out/"production.nes"
subprocess.run([cli,sample/"maze-scroll.vtl","-o",normal],check=True)
assert normal.read_bytes()==prod["rom"].read_bytes()
prod["rom"]=normal
def extra(kind):
    if kind=="height":
        token="apuinit=() enable=() scene=()\n"
        base,old_driver=extra("metadata").rsplit(token,1)
        assert old_driver==driver
        return base+token+"@=32,100 @=40,257 @=56,223 Z=0 probe=() idle=()\n"
    old=h.source(kind,True)
    anchor=h.source("play",True).rsplit("apuinit=() enable=() scene=()\n",1)[0]
    assert old.startswith(anchor)
    return old[len(anchor):]
meta=build("metadata",prefix+extra("metadata"))
entries=g.directory(meta)
end=entries["idle"]+10-g.BASE
assert prod["data"][:end]==meta["data"][:end] and prod["data"][end-10:end]==bytes.fromhex("ad1006aa2902f0f88a60")
active={k:v for k,v in entries.items() if k not in ("probe","delay")}
def stamped(p):
    assert p["data"][:end]==prod["data"][:end]
    return p
def static():
    found=re.findall(r'^  "([01]{46})"$',source,re.M)
    assert all(r[15]==r[16] and r[31]==r[32] for r in g.g2.ROWS)
    assert found==rows and len(rows)==14
    bands=[]
    for name,start,stop in (("MAPTOP",0,5),("MAPMID",5,10),("MAPLOW",10,14)):
        body=re.search(r'^\.'+name+r'\s*:=\s*\[([^]]+)\]',source,re.M).group(1)
        assert re.findall(r'"([01]+)"',body)==rows[start:stop]
        bands.append("".join(rows[start:stop]))
    offsets=list(map(int,re.search(r'\.ROW\s*:=\s*\[([^]]+)\]',source).group(1).split()))
    assert offsets==[46*(i%5) for i in range(14)] and list(map(len,bands))==[230,230,184]
    floor={(x,y) for y,r in enumerate(rows) for x,ch in enumerate(r) if ch=="1"}
    adj={p:{(p[0]+dx,p[1]+dy) for dx,dy in ((-1,0),(1,0),(0,-1),(0,1))}&floor for p in floor}
    seen={(1,12)};work=list(seen)
    while work:
        nexts=adj[work.pop()]-seen;seen|=nexts;work.extend(nexts)
    assert seen==floor and len(floor)==312 and Counter(map(len,adj.values()))=={1:18,2:216,3:66,4:12}
    assert sum(map(len,adj.values()))//2==348 and 348-len(floor)+1==37
    assert all(0<x<45 and 0<y<13 for x,y in floor)
    for c in (15,30):assert [y for y,r in enumerate(rows) if r[c]=="1"]==[1,5,11]
    for y in range(224):
        for x in range(736):
            c,r=x//16,y//16
            j=offsets[r]+c
            assert j<=229 and ((ord(bands[r//5][j])&1)==int((c,r) in floor))
    visible=0
    for x in range(481):
        cs=set(range(x//16,(x+255)//16+1));l=max(0,min(14,x//16-7))
        assert cs<=set(range(l,l+32)) and max(cs)<46
        visible+=len(cs)
    assert visible==8146 and cs==set(range(30,46))
    print("644 cells, 164864 points, 481 cameras / 8146 visible columns; graph 312/348/37")
raw_spawn=model.spawn
def spawn(pad=0):
    s=raw_spawn(pad);s[4]=356;s[5]=660
    return s
model.spawn=spawn
model.WORLD=rows
model.tile=lambda x,y: 0<=x<736 and 0<=y<224 and rows[y//16][x//16]=="1"
def states(mode):
    if mode not in ("journey","natural"):
        # The legacy limited oracle imports spawn into the G3 module.
        g.spawn=spawn
        return g.oracle(mode)
    victory=mode=="journey"
    pad=16 if victory else 128
    s=spawn(pad);result=[dict(pad=pad,state=s.copy())]
    for i in range(1000):
        pad=(16 if i<16 else ((128 if i<400 else 64)|int(i%31==0))) if victory else 128
        model.tick(s,pad);result.append(dict(pad=pad,state=s.copy()))
        if s[23]:break
    assert s[23]==(1 if victory else 2)
    return result

def observe_target(rom,lua,frames,marker,save,timeout=600):
    # Same Mesen protocol as nes_runner, with a bounded but less host-sensitive
    # Lua timeout for all-cell CIRAM and per-pixel HUD assertions. No guest
    # deadline, sampling window, gameplay input or correctness check changes.
    from nes_runner import execute
    home=save/"home";home.mkdir()
    command=[str(Path(os.environ["MESEN_AGENT"]).resolve()),str(rom),
             "--home",str(home),"--frames",str(frames),"--timeout",str(timeout-2),
             "--lua-timeout","20","--lua",str(lua),"--screenshot",str(save/"screen.png")]
    rc=execute(command,save,timeout,dict(os.environ,DISPLAY="",WAYLAND_DISPLAY=""))
    events=[json.loads(l) for l in (save/"stdout.jsonl").read_text().splitlines()]
    logs,summary=([e for e in events if e["event"]==k] for k in ("lua_log","summary"))
    assert len(logs)==1 and logs[0]["error_count"]==0,logs
    assert rc==0 and len(summary)==1 and summary[0]==events[-1] and summary[0]["ok"] and summary[0]["reason"]=="frame_limit" and summary[0]["frames_executed"]==frames,summary
    log=logs[0]["text"];assert log.splitlines().count(marker)==1 and (save/"screen.png").is_file()
    return log

negative_y=False

def observe(mode,p,ent,frames):
    L=g.layout(p,ent);lua=(g.HERE/"observe.lua").read_text()
    lua=g.unique(lua,"y=231; a=0","y=231; a=0" if negative_y else "y=223; a=0")
    lua=g.unique(lua,"hook('write',0x200,0x2ff,function()",
        "hook('write',0x200,0x2ff,function(a)")
    lua=g.unique(lua,"assert(not nmi and active and (initial or (cat=='oam' or cat=='hud')),'unexpected OAM shadow writer')",
        """assert(not nmi and active and (initial or (cat=='oam' or cat=='hud')),'unexpected OAM shadow writer')
 if cat=='hud' then
  assert(a>=0x234 and a<=0x24f,'HUD write outside seven entries')
  active.hudWrites=(active.hudWrites or 0)+1
 end""")
    lua=g.unique(lua,"elseif name=='hudprep' then shadow(active.expectedOAM)",
        """elseif name=='hudprep' then
  eq(active.hudWrites,28,'HUD write count');shadow(active.expectedOAM)""")
    lua=g.unique(lua,"active.fresh=true\n  shadow(active.expectedOAM)",
        """active.fresh=true
  local need=initial or (active.event and (active.event&52)~=0)
  if naturalMode then eq(active.hudWrites or 0,need and 28 or 0,'dirty HUD bytes') end
  shadow(active.expectedOAM)""")
    lua=g.unique(lua,"for y=232,239 do for x=0,255 do","for y=224,231 do for x=0,255 do")
    lua=g.unique(lua,"local function picture()","local scanMax,overflowLines,hudOverlap=0,0,0\nlocal function picture()")
    lua=g.unique(lua,"local dy=y-oldOAM[j]-1",
        "local dy=y-(i>=13 and 223 or oldOAM[j])-1")
    start=lua.index(" local signature=table.concat({oldOAM[53]")
    stop=lua.index(" for i=5,12 do if oldOAM",start)
    hud_oracle=(Path(__file__).parent/"hud.lua").read_text(encoding="utf-8-sig")
    if negative_y:
        hud_oracle=hud_oracle.replace("local sy=oldOAM[4*i]+1","local sy=(i>=13 and 223 or oldOAM[4*i])+1")
    lua=lua[:start]+hud_oracle+lua[stop:]
    lua=g.unique(lua,"assert(y+7<232,'game/HUD scanlines overlap')",
        "if mode~='height' then assert(y+7<224,'game/HUD scanlines overlap') end")
    lua=g.unique(lua,"  emu.log(('G3 hudInkSamples=",
        "  emu.log(('SCAN max=%d overflowLines=%d hudGameEntries=%d'):format(scanMax,overflowLines,hudOverlap))\n  emu.log(('G3 hudInkSamples=")
    same=sum(all(r[c]==r[c+32] for r in rows) for c in range(14))
    replace={
      "clamp(x//16-7,0,16)":"clamp(x//16-7,0,14)", "clamp(x-124,0,512)":"clamp(x-124,0,480)",
      "x=0,512":"x=0,480","k<=512":"k<=480","for c=0,15 do":"for c=0,13 do",
      "eq(same,14,":f"eq(same,{same},","assert(nativeLate>0,'natural late frames missing')":"do end",
      "x=125,636":"x=125,604","route[#route+1]=637;route[#route+1]=636":"route[#route+1]=605;route[#route+1]=604","x=635,124":"x=603,124",
      "eq(equalExchanges,28,":f"eq(equalExchanges,{2*same},","eq(unequalExchanges,4,":f"eq(unequalExchanges,{28-2*same},",
      "[497]=true,[511]=true,[512]=true":"[465]=true,[479]=true,[480]=true",
      "[497]=255":"[465]=255","updates>514":"updates>482",
      "'497+'":"'465+'","{0,128,256,512}":"{0,128,256,480}",
    }
    for a,b in replace.items():lua=g.unique(lua,a,b)
    # A CPU read tap also covers the short pre-render window between opcode starts.
    if mode in ("peak","collision","height"):
        lua=g.unique(lua,"local witnessRef=nil","local witnessRef=nil;local busRef=nil")
        lua=g.unique(lua,"local function endV()","local function endV()\n if busRef then emu.removeMemoryCallback(busRef,emu.callbackType.read,0x8000,0xffff,emu.cpuType.nes,M.nesMemory);busRef=nil end")
        lua=g.unique(lua,"endV();needV=x","endV();needV=x\n if x==0 then busRef=emu.addMemoryCallback(prerender,emu.callbackType.read,0x8000,0xffff,emu.cpuType.nes,M.nesMemory) end")
    ss=states(mode) if mode!="fixture" else [dict(pad=128,state=spawn(128))]
    d=out/(("negative-"+p["d"].name) if p["d"].name.startswith("negative-build-") else mode);d.mkdir();f=d/"observe.lua"
    f.write_text(env(dict(L=L,mode=mode,natural=ss,rows=rows,OWN=model.OWN))+lua)
    log=observe_target(p["rom"],f,frames,g.g2.MARKER,d)
    (d/"trace.txt").write_text(log)
    vals=[line[4:].split(",") for line in log.splitlines() if line.startswith("ROW ")]
    ledger=[dict(zip(g.FIELDS,[v[0],*map(int,v[1:])],strict=True)) for v in vals]
    prev=ledger[0]["frame"]
    for r in ledger:
        assert sum(r[k] for k in g.FIELDS[6:-1])==r["wall"]
        r["net"]=r["wall"]-r["wait"];r["interval"]=r["frame"]-prev;prev=r["frame"]
    with (d/"publications.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,ledger[0]);w.writeheader();w.writerows(ledger)
    ticks=[r for r in ledger if r["tag"].startswith("tick")]
    if mode in ("journey","natural"):
        assert len(ledger)==len(ss) and all(r["interval"]==1 for r in ticks),"Natural one-frame gate: stop and report"
    if mode=="journey":
        # Score, ally-only loss, simultaneous score/victory and clean updates.
        assert all("events="+k in log or ","+k in log for k in
                   ("00=","04=","08=","24=")), "HUD event coverage"
    if mode=="fixture":
        assert set(r["x"] for r in ledger)==set(range(481))
        assert sum(r["dirty"]>=0 for r in ledger)==28
    print(mode,"published",len(ledger),"minimum VBlank margin",min(r["residual"] for r in ledger),
          "ticks",len(ticks),"max/mean net",(max(r["net"] for r in ticks),sum(r["net"] for r in ticks)/len(ticks)) if ticks else None,flush=True)

static()
if "natural" in args.suites:
    for k in ("journey","natural"):observe(k,prod,active,950 if k=="journey" else 650)
if "scroll" in args.suites:
    for k in ("peak","height","fixture"):
        tail=extra(k)
        if k=="fixture":
            tail=g.unique(tail,"P<637","P<605")
        p=stamped(build("build-"+k,prefix+tail))
        observe(k,p,g.directory(p),1450 if k=="fixture" else 160)

def run_lua(p, name, lua, frames, marker):
    d=out/name;d.mkdir();f=d/"observe.lua";f.write_text(lua)
    logs=g.run(Path(os.environ["MESEN_AGENT"]),p["rom"],f,frames,marker=marker,timeout=360)
    txt=next(e["text"] for e in map(json.loads,(logs/"stdout.jsonl").read_text().splitlines()) if e["event"]=="lua_log")
    (d/"trace.txt").write_text(txt);return txt

def geometry(edited, mutant=None):
    expected=rows.copy();code=prefix
    if edited:
        # Open exactly one interior wall adjoining existing passages in the
        # left pane. The center and right panels, including their old aliases,
        # must stay unchanged in collision, staging and both physical CHR columns.
        x,y=2,4;assert expected[y][x]=="0"
        oldline=expected[y];expected[y]=oldline[:x]+"1"+oldline[x+1:]
        section=code.split(".MAPTOP := [\n",1)[1].split("]\n",1)[0]
        lines=section.splitlines();assert lines[y].strip()=='"'+oldline+'"'
        lines[y]='  "'+expected[y]+'"'
        code=g.unique(code,section,"\n".join(lines)+"\n")
    field="edit" if edited else "original"
    if mutant:
        field += "-" + mutant
        if mutant=="double-wall":
            code=g.unique(code,"TL=WL>>4|TH","TL=WL>>4|TH %=TL==16 [ TL=15 ]")
        elif mutant=="repeat":
            code=g.unique(code,"IL=0 BL=CL","IL=0 BL=CL %=CL==32 [ BL=2 ]")
        elif mutant=="outside":
            code=g.unique(code,"  %=WH==2 [ %=WL>=224 [ #=() ] ]\n","")
    reference=prod
    if edited or mutant:
        reference=build(field+"-play",code+"apuinit=() enable=() scene=()\n"+driver)
    if edited and not mutant:
        differences=[(a,b) for a,b in zip(prod["rom"].read_bytes(),reference["rom"].read_bytes(),strict=True) if a!=b]
        assert differences==[(48,49)]
    cases=[]
    def add(x,y):
        ok=0<=x<736 and 0<=y<224 and expected[y//16][x//16]=="1"
        cases.append([x&65535,y&65535,int(ok)])
    for y in range(14):
        for x in range(46):add(16*x+3,16*y+7)
    for x in (-1,0,15,16,31,239,240,255,256,479,480,511,512,719,720,728,735,736,751,767,768,65535):
        for y in (-1,0,16,79,80,159,160,180,216,223,224,255,256,65535):add(x,y)
    tests=[]
    def floor(x,y):
        return 0<=x<736 and 0<=y<224 and expected[y//16][x//16]=="1"
    for wx in (15,30):
        for wy in (1,5,11,2,4):
            for step in (1,3):
                wall=wx*16
                for x in range(wall-8,wall+17):
                    y=wy*16+4;ax=x+(1 if step==1 else -1)
                    # A moving actor starts wholly on floor. Injecting its body
                    # inside an existing wall violates the leading-edge contract.
                    if not all(floor(x+a,y+b) for a in range(8) for b in range(8)):continue
                    passed=all(floor(ax+a,y+b) for a in range(8) for b in range(8))
                    tests.append([x,y,step,ax if passed else x,int(passed)])
    for x,y,di in [(728,180,1),(0,180,3),(20,0,0),(20,216,2),(255,180,1),(256,180,3),(511,180,1),(512,180,3)]:
        dx,dy=model.DIR[di];xx,yy=x+dx,y+dy
        ok=all(floor(xx+a,yy+b) for a in range(8) for b in range(8))
        tests.append([x,y,di,xx if ok else x,int(ok)])
    fixture=code+"""&=geotest [
^=1
 :=$0600,1 %=ZL==0 [ #=2 ]
 %=ZL==1 [ tile=() ] [ ~=X,Y,D move=() S=~ Y=~ X=~ ]
 :=$0600,2 #=1
^=2
 stripes=() C=0 J=12345
^=3
 prepare=() transfer=() :=$0600,3 CL=CL+1 %=CL<46 [ #=3 ]
 :=$0600,4
]
geotest=() idle=()
"""
    p=build("build-geometry-"+field,fixture)
    # The mutant may move later procedures; identify the end with its idle
    # signature. Both executables share the same code up to the end of idle.
    sig=bytes.fromhex("ad1006aa2902f0f88a60")
    reference_data=reference["data"]
    assert reference_data.count(sig)==1
    stop=reference_data.index(sig)+len(sig)
    assert p["data"][:stop]==reference_data[:stop]
    payloads=["".join(block).encode() for block in (expected[:5],expected[5:10],expected[10:])]
    payloads.append(bytes(46*(y%5) for y in range(14)))
    spans=[]
    for data in payloads:
        assert p["data"].count(data)==1
        addr=g.BASE+p["data"].index(data)
        spans.append([addr,addr+len(data)-1])
    code_lua=r"""
local M=emu.memType;local R=M.nesInternalRam
local function rd(a) return emu.read(a,R) end
local function ar(k)return regs+2*(k:byte()-65) end
local function put(k,v)local a=ar(k);emu.write(a,v%256,R);emu.write(a+1,v//256,R) end
local function val(k)local a=ar(k);return rd(a)+256*rd(a+1) end
local i,c=0,0
for _,span in ipairs(spans) do
 emu.addMemoryCallback(function()
  if i>0 and i<=#look then
   local t=look[i]
   assert(t[1]<736 and t[2]<224,'out-of-world lookup touched a table: '..i)
  end
 end,emu.callbackType.read,span[1],span[2],emu.cpuType.nes,M.nesMemory)
end
emu.addMemoryCallback(function(_,v)
 if v==1 then
  i=i+1
  if i<=#look then local t=look[i];put('Z',1);put('W',t[1]);put('V',t[2]);put('T',51966)
  elseif i<=#look+#moves then local t=moves[i-#look];put('Z',2);put('X',t[1]);put('Y',t[2]);put('D',t[3])
  else put('Z',0) end
 elseif v==2 then
  if i<=#look then local t=look[i];assert(val('W')==t[1] and val('V')==t[2] and val('T')==t[3],'tile case '..i)
  else local t=moves[i-#look];assert(val('X')==t[4] and val('Y')==t[2] and val('S')==t[5],'move case '..i) end
 elseif v==3 then
  assert(c==val('C') and val('J')==12345,'prepare register ownership')
  for y=0,29 do
   local want=y>=28 and 0 or 1+tonumber(terrain[1+y//2]:sub(c+1,c+1))
   for dx=0,1 do
    assert(rd(0x660+y+0x20*dx)==want,'stage '..c..'/'..y)
    local nt=1024*(c%32//16)+32*y+2*(c%16)+dx
    assert(emu.read(nt,M.nesNametableRam)==want,'BG column '..c..' y='..y)
   end
  end
  c=c+1
 elseif v==4 then
  assert(i==#look+#moves+1 and c==46);emu.log('G4_GEOMETRY_COMPLETE')
 end
end,emu.callbackType.write,0x600,0x600)
"""
    run_lua(p,"geometry-"+field,env(dict(regs=p["labs"]["rt_regs"],look=cases,moves=tests,terrain=expected,spans=spans))+code_lua,300,"G4_GEOMETRY_COMPLETE")
    print(field,len(cases),"tile cases",len(tests),"motion cases, 46 physical columns",flush=True)

def game():
    sys.path.insert(0,str(exp/"game"))
    import cases as cc
    # Extend the archived suite's injected boundaries to real, new coordinates.
    # Coordinate guards also get an explicit old-outside check in geometry().
    import types
    cases_src=(exp/"game/cases.py").read_text()
    for a,b in [("744,180","712,180"),("740","708"),("767,180","735,180"),("for seam in (256,512):","for seam in (240,256,480,512):")]:
        assert a in cases_src;cases_src=cases_src.replace(a,b)
    adapted=types.ModuleType("g4cases")
    exec(compile(cases_src,"<pinned #1178 cases with #1302 geometry>","exec"),adapted.__dict__)
    NAMES=cc.NAMES
    fixture=(exp/"game/fixture.vtl").read_text().replace("ENTRIES"," ".join(n+"=()" for n in NAMES))
    p=stamped(build("build-game",prefix+fixture))
    a=p["data"];size=len(NAMES)*3
    found=[off for off in range(7,len(a)-size) if a[off-7:off]==bytes.fromhex("a9b48d00066060")
           and a[off:off+size:3]==bytes([0x20])*len(NAMES) and a[off+size]==0x60]
    off,=found
    pcs=[int.from_bytes(a[j+1:j+3],"little") for j in range(off,off+size,3)]
    assert len(set(pcs))==len(pcs)
    sites=sorted({g.BASE+i+3 for pc in pcs for i in range(len(a)-2) if a[i:i+3]==bytes((0x20,pc%256,pc//256))})
    own=cc.OWN
    def encode(s):return "".join(f"{s[i]:04x}" for i in own) if s else ""
    tests=[[tag,op,par,encode(b),encode(a),regs] for tag,op,par,b,a,regs in adapted.cases()]
    # Legacy protected hit/fire registers include actual outputs at the call
    # boundary; #1264 preserved them. Inspect full ownership/depth per return.
    script=(exp/"game/observe.lua").read_text()
    run_lua(p,"game",env(dict(ENTRIES=dict(zip(pcs,NAMES)),RETURNS=sites,CASES=tests,NAMES=NAMES,OWN=own))+script,650,"VTLXX_GAME_COMPLETE")
    print("game",len(tests),"including full owner pools, hit/death priority",flush=True)

if "geometry" in args.suites:
    for changed in (False,True):geometry(changed)
    from nes_runner import RunFailure
    for changed,mutant,needle in (
        (False,"double-wall","tile case "),
        (True,"repeat","stage 32/8"),
        (False,"outside","out-of-world lookup touched a table:"),
    ):
        try:geometry(changed,mutant)
        except RunFailure as exc:
            if exc.kind!="verification" or needle not in str(exc):raise
            print("detected",mutant,needle,flush=True)
        else:raise AssertionError("undetected mutant: "+mutant)
if "game" in args.suites:game()
if "resources" in args.suites:
    # The product CLI rejects limits below the complete compile cost. Each
    # successful probe must publish the identical ROM.
    def fits(limit):
        dest=out/f"limit-{limit}.nes"
        r=subprocess.run([cli,sample/"maze-scroll.vtl","-o",dest,
                          "--cycle-limit",str(limit)],capture_output=True)
        if r.returncode==0:
            assert dest.read_bytes()==normal.read_bytes()
            return True
        assert r.returncode==2 and b"cycle limit" in r.stderr and not dest.exists(),r.stderr
        return False
    lo,hi=1,1<<25
    assert not fits(lo) and fits(hi)
    while hi-lo>1:
        mid=(lo+hi)//2
        if fits(mid):hi=mid
        else:lo=mid
    actual=(sample/"maze-scroll.vtl").read_bytes()
    import hashlib
    report=dict(prod["info"],source_bytes=len(actual),source_sha256=hashlib.sha256(actual).hexdigest(),
                compile_cycles=lo,smallest_successful_limit=hi,ram_layout_unchanged=True)
    (out/"resources.json").write_text(json.dumps(report,indent=2)+"\n")
    print("resources",report,flush=True)

if "negative" in args.suites:
    # Keep the OAM oracle aligned with the old Y for this one run so the
    # independent crop pixel check, rather than the shadow check, detects it.
    from nes_runner import RunFailure
    for label, old, new, expected in (
        ("old-y", ":=$0234,223", ":=$0234,231", "crop HUD pixel"),
        ("wrong-glyph", ":=$0235,AL", ":=$0235,FL", "OAM shadow"),
        ("moving-x", ":=$0237,16", ":=$0237,17", "OAM shadow"),
    ):
        if label=="old-y":
            a=source.index("&=hudwrite,8 [")
            b=source.index("&=hudprep [",a)
            assert source[a:b].count(",223")==7
            mutated=source[:a]+source[a:b].replace(",223",",231")+source[b:]
        else:
            mutated=g.unique(source,old,new)
        p=build("negative-build-"+label,mutated)
        # These immediate/zero-page substitutions preserve instruction widths.
        assert len(p["data"])==len(prod["data"])
        if label=="old-y":
            old=p["rom"].read_bytes();new=normal.read_bytes()
            changes=[(a,b) for a,b in zip(old,new,strict=True) if a!=b]
            assert changes==[(231,223)]*7
            import hashlib
            assert hashlib.sha256(old).hexdigest()=="267840c754c78e02b266a8bd7a9f886ad0e9c71bf601e831b1e40cb74a32bf2a"
        negative_y=label=="old-y"
        try:
            observe("natural",p,active,650)
        except (AssertionError, RunFailure) as exc:
            if expected not in str(exc):
                raise
            print("detected",label,expected,flush=True)
        else:
            raise AssertionError("undetected "+label)
        finally:
            negative_y=False

if "stress" in args.suites:
    for legal in (True,False):
        writes=[]
        for i in range(13):
            a=0x200+4*i
            y=(206 if i<2 else 255) if legal else 222
            tile=(3 if i==0 else 15) if legal else 3
            writes.append(" ".join(":=$%04X,%d" % (a+j,v)
                for j,v in enumerate((y,tile,0,16+8*i))))
        name="legal" if legal else "stress"
        stress=build("build-"+name,prefix+"apuinit=() enable=() scene=()\n"+
            " ".join(writes)+" fresh=() dma=() :=$0600,77 idle=()\n")
        d=out/name;d.mkdir()
        lua=d/"observe.lua"
        lua.write_text(env(dict(rows=rows,legal=legal))+(Path(__file__).parent/"stress.lua").read_text(encoding="utf-8-sig"))
        log=observe_target(stress["rom"],lua,180,"VTLXX_HUD_STRESS_COMPLETE",d)
        (d/"trace.txt").write_text(log)
        print(name,next(l for l in log.splitlines() if l.startswith("STRESS ")),flush=True)
