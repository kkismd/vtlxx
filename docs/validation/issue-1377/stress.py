"""Run the saved #1305 artificial cases against the unchanged UGK product ROM.

Usage: python3 stress.py /path/to/official-maze.nes /path/to/mesen-agent /path/to/ee778d7-checkout /new/output [peak|right]
"""
import os
import copy
import csv
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[2]
rom, agent, archive, dest = (Path(p).resolve() for p in sys.argv[1:5])
mode=sys.argv[5] if len(sys.argv)>5 else 'peak'
assert mode in ('peak','right')
assert subprocess.check_output(['git','-C',archive,'rev-parse','HEAD'],text=True).strip() == 'ee778d7cccb27154140a8dc79bae83db88ec8b9a'
subprocess.run(['git','-C',archive,'diff','--quiet','HEAD','--','experiments/maze-scroll-1156'],check=True)
sys.path[:0] = [str(root/'crates/ugk/tests'),str(archive/'experiments/maze-scroll-1156/game')]
from probe_ug05_game import Play
from probe_ug05_display import sprites
from probe_ug05_terrain import oracle
import model

reference = Path(os.environ['REF']).read_bytes()
floor = oracle(reference)
rows = [r[:16]+r[17:32]+r[33:] for r in model.WORLD]
assert floor == {(x,y) for y,r in enumerate(rows) for x,v in enumerate(r) if v=='1'}
model.tile = lambda x,y: 0<=x<736 and 0<=y<224 and rows[y//16][x//16]=='1'
def project(s):
    return max(0,min(480,s[1]-124))
def row(s,camera=None):
    g = Play()
    for i,a in enumerate(g.actors):
        a.x,a.y,a.d,a.live,a.rem=s[1+i],s[48+i],s[8+i]&255,s[8+i]>>8,s[15+i]
    for i,b in enumerate(g.shots):
        b.x,b.y,b.d,b.live=s[32+i],s[56+i],s[40+i]&255,s[40+i]>>8
    g.score,g.phase,g.events,g.pad,g.oldpad=s[20],s[23],s[24],s[21],s[22]
    g.queued,g.moving,g.prev=s[25]&255,s[25]>>8,s[26]
    g.camera=project(s) if camera is None else camera
    return [g.camera,sprites(g),g.public().hex(),g.extra().hex(),g.events]
start=model.spawn(136);start[4]=356;start[5]=660
before=copy.deepcopy(start)
if mode=='peak':
    model.actor(before,0,251,180,1);before[25]=260;before[26]=1
    for i,x in enumerate((24,48,72,96,320,352,384,416)): model.shot(before,i,x,180,1)
else:
    model.actor(before,0,660,84,1);model.actor(before,4,660,84,0)
after=copy.deepcopy(before);model.tick(after,128)
assert project(after)==(128 if mode=="peak" else 480)
if mode=="right": assert after[23]==2
replay=model.spawn(137);replay[4]=356;replay[5]=660
replaypads=[129,129,128,129,16,128]
replayRows=[row(replay)]
for pad in replaypads:
    model.tick(replay,pad);replayRows.append(row(replay))
binary=rom.read_bytes()
assert len(binary)==40976 and hashlib.sha256(binary).hexdigest()=='c41713d52d076989097e9faafdd2cdd4a49eddae8ef534329d33527289c9810d'
prg=binary[16:32784]
main=int.from_bytes(prg[257:259],'little')-0x8000
pat=bytes.fromhex('ad87038d240320')
assert prg.count(pat,main)==1
tickpc=0x8000+prg.index(pat,main)+6
tick=int.from_bytes(prg[tickpc-0x8000+1:tickpc-0x8000+3],'little')
# The next procedure begins immediately after game_tick, and the last three-byte call is project_camera.
from py65.devices.mpu6502 import MPU
from py65.disassembler import Disassembler
cpu=MPU();cpu.memory[0x8000:]=prg;dec=Disassembler(cpu)
pc=tick;calls=[]
while True:
    n,cmd=dec.instruction_at(pc)
    # game_tick has early RTS for phase!=0; stop at RTS immediately following a JSR.
    if cpu.memory[pc]==0x60 and calls and calls[-1]+3==pc:break
    if cpu.memory[pc]==0x20:calls.append(pc)
    pc+=n
    assert pc<0xfffa,'missing game_tick terminal RTS'
assert len(calls)==8,(hex(tick),[hex(x) for x in calls])
projpc=calls[-1]
def lua(v):
    return '{'+','.join(lua(i) for i in v)+'}' if isinstance(v,list) else json.dumps(v)
show_sig=bytes.fromhex('a9008d0340a21e20')
assert prg.count(show_sig)==1
exit_show=0x8000+prg.index(show_sig)+10
prefix='\n'.join(k+'='+lua(v) for k,v in dict(mode=mode,rows=rows,initial=row(start),injected=row(before,0 if mode=="peak" else 480),
                 result=row(after),replaypads=replaypads,replayRows=replayRows,tickpc=tickpc,projpc=projpc,exit_show=exit_show).items())
dest.mkdir();(dest/'home').mkdir()
(dest/'run.lua').write_text(prefix+'\n'+(root/'crates/ugk/tests/ug05_video.lua').read_text()+'\n'+(here/'stress.lua').read_text())
p=subprocess.run([agent,rom,'--home',dest/'home','--frames','90','--lua',dest/'run.lua','--lua-timeout','30','--timeout','90'],capture_output=True,timeout=95)
(dest/'log.jsonl').write_bytes(p.stdout)
events=[json.loads(s) for s in p.stdout.splitlines()]
log=next(e for e in events if e['event']=='lua_log');text=log['text']
assert p.returncode==0 and not log['error_count'] and 'STRESS_PASS' in text, text[-1000:]
print(text)
fields='mode ordinal pad camera window interval wall world game project fg nmi_lastppu nmi_rti vblank nmi_cycles_during_fg frames_from_tick_start cycles_tick_start_to_lastppu frames_from_last_pre_tick_nmi cycles_last_pre_tick_nmi_to_lastppu sample_to_ready'.split()
line=re.search(r'^ROW (.+)$',text,re.M).group(1).split(',')
assert len(line)==len(fields)
with (dest/f'stress-{mode}.csv').open('w',newline='') as f:
    w=csv.writer(f,lineterminator='\n');w.writerow(fields);w.writerow(line)
