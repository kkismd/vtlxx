"""Compare the *shipping* UGK ROM with #1305's observed sample stream and #1362's independent oracle.

Usage: new-natural.py UGK_CLI MESEN /path/to/old/maze-scroll.vtl OUTPUT win|loss
Keep the archived #1362 assertions; add observer-only callbacks, never patch a ROM.
"""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TEST = HERE.parents[2] / "crates/ugk/tests"
sys.path.insert(0,str(TEST))
from probe_ug05_display import SAMPLE, WINS, compile_nes, oracle, sprites, table
from probe_ug05_game import Play
from PIL import Image

cli, mesen, source, out = map(lambda p: Path(p).resolve(),sys.argv[1:5])
mode = sys.argv[5]
assert mode in ("win","loss")
out.mkdir(parents=True,exist_ok=False)
(out/"home").mkdir()
rom = compile_nes(cli,SAMPLE/"maze.ugk",out/"maze.nes")
assert hashlib.sha256(rom).hexdigest() == "73174157ac86c94d71cbb74ef83d9c2488e49700c725cd3e34231f738f48e446"
ref = source.read_bytes()
assert hashlib.sha256(ref).hexdigest() == "18f0b4c8d66915ff04534432b3c5474ddf544df203831c631eadedab807fbbed"
floor = oracle(ref)
rows = ["".join("1" if (x,y) in floor else "0" for x in range(46)) for y in range(14)]
pads = list(WINS) if mode=="win" else [128]*233
pads[4] |= 8
pads[-1] |= 8
seed = 24 if mode=="win" else 136
replay = [129,129,128,129,16,128]
def expected(seed, pads):
    game = Play(pad=seed,oldpad=seed)
    def row():
        return table([str(game.camera),json.dumps(sprites(game)),json.dumps(game.public().hex()),
                      json.dumps(game.extra().hex()),str(game.events)])
    result = [row()]
    for pad in pads:
        game.pad = pad
        game.tick(floor)
        result.append(row())
    return result
words = ref.split(b".WORDS := [",1)[1].split(b"]",1)[0].decode().split("255")
prg = rom[16:32784]
p = bytes.fromhex("ad87038d240320")
assert prg.count(p)==1
tickpc = 0x8000+prg.index(p)+6
def jsr(pc):
    z=pc-0x8000
    assert prg[z]==0x20
    return int.from_bytes(prg[z+1:z+3],"little")
gamepc=jsr(tickpc)
# The last two calls of game_tick are contacts and project_camera, then RTS.
cam_signature=bytes.fromhex("20f29020ad8c60")
assert prg.count(cam_signature)==1
callcam=0x8000+prg.index(cam_signature)+3
assert gamepc<callcam<gamepc+256 and jsr(callcam)==0x8cad
prefix = dict(rows=table(map(json.dumps,rows)),mode=json.dumps(mode),forcedRight="false",
              pads=table(map(str,pads)),replaypads=table(map(str,replay)),startseed=seed,
              rec=table(expected(seed,pads)),again=table(expected(137,replay)),tickpc=tickpc,
              cameracall=callcam,words=table([table(s.split()) for s in words if s.strip()]))
def one(text, key, replacement):
    assert text.count(key)==1, key
    return text.replace(key,replacement)
lua=(TEST/"ug05_scenes.lua").read_text()
lua=one(lua,"if polls<4 then return 8 elseif polls<6 then return 0 else return 9 end",
        "if polls<3 then return 8 elseif polls==3 then return 247 elseif polls<6 then return 0 "
        "else return scene==1 and startseed or scene==4 and 137 or 8 end")
lua=one(lua,"lastpad==9", "lastpad==(scene==1 and startseed or scene==4 and 137 or 8)")
lua=one(lua,"local natural,second={},{}","local natural,second={},{}\n"+(HERE/"new-hooks.lua").read_text())
lua=one(lua,"jsr=now() end)", "jsr=now();bench_jsr() end)")
lua=one(lua,"cost=now()-jsr end)", "cost=now()-jsr;bench_rts() end)")
lua=one(lua,"if consumed then\n  local int", "if consumed then\n  bench_row()\n  local int")
lua=one(lua,"scene=scene+1;polls=0", "bench_show(scene+1);scene=scene+1;polls=0")
lua=one(lua,"lastBlank=now();blankWrites=0", "lastBlank=now();bench_blank();blankWrites=0")
# Lua closures in new-hooks use the scene counters but not local functions declared below them.
script=out/"run.lua"
script.write_text("\n".join(f"{k}={v}" for k,v in prefix.items())+"\n"+(TEST/"ug05_video.lua").read_text()+lua)
cmd=[mesen,out/"maze.nes","--home",out/"home","--frames",str(len(pads)+100),"--lua",script,"--lua-timeout","60","--timeout","480"]
proc=subprocess.run(cmd,capture_output=True,timeout=490)
(out/"log.jsonl").write_bytes(proc.stdout)
events=[json.loads(s) for s in proc.stdout.splitlines() if s]
log=next(e for e in events if e.get("event")=="lua_log")
text=log["text"].splitlines()
(out/"observed.log").write_text("\n".join(s for s in text if not s.startswith("PIC "))+"\n")
assert proc.returncode==0 and events[-1]["ok"] and log["error_count"]==0 and any(s.startswith("PASS") for s in text), [s for s in text if not s.startswith("PIC ")][-12:]
keys="scene,tick,pad,camera,window,frame_delta,wall_last_ppu,world,game_with_cam,camera_part,fg,nmi_last_ppu,nmi_rti,vblank,nmi_during_game,prev,ppu_frame,ppu_line,ppu_dot".split(",")
rs=[s[4:].split(",") for s in text if s.startswith("OBS ")]
assert len(rs)==len(pads)+6
with (out/"observations.csv").open("w",newline="") as f:
    w=csv.writer(f,lineterminator="\n");w.writerow(keys);w.writerows(rs)
for scene, seq in ((2,pads),(5,replay)):
    assert [int(r[2]) for r in rs if int(r[0])==scene]==seq
for line in text:
    if not line.startswith("PIC "): continue
    _,name,rle=line.split()
    raw=b"".join(bytes.fromhex(("000000","002a88","64b0ff","fffeff")[int(c)])*int(i)
                 for c,i in (s.split(":") for s in rle.split(";")))
    img=Image.frombytes("RGB",(256,240),raw)
    if name in ("title","returned","clear","over"):
        original=HERE.parent/"issue-1305"/(("title" if name=="returned" else name)+"-full.png")
        assert Image.open(original).convert("RGB").tobytes()==raw, name
    img.save(out/f"{name}-full.png"); img.crop((0,8,256,232)).save(out/f"{name}-crop.png")
print(" ".join(s for s in text if s.startswith(("BLANK ","PASS"))))
