"""Generate a formal game ROM test from independent fixed C1 oracle and callbacks.
Usage: build_observer.py ROM MODE OUT [--run]
Runs observer only, never modifies the candidate ROM/state.
"""
import os,csv,json,hashlib,subprocess,sys,re
from pathlib import Path
from PIL import Image
HERE=Path(__file__).resolve().parent
ROOT=Path(os.environ['C1_TREE'])
TEST=ROOT/'crates/ugk/tests'
SOURCE=HERE.parent/'baseline/reference.vtl'
VALID=ROOT/'docs/validation'
sys.path.insert(0,str(TEST))
from probe_ug05_display import oracle,WINS,sprites,table
from probe_ug05_game import Play
rompath=Path(sys.argv[1]).resolve()
mode=sys.argv[2]
out=Path(sys.argv[3]).resolve()
out.mkdir(parents=True,exist_ok=True)
(out/'home').mkdir(exist_ok=True)
assert mode in ('win','loss')
rom=rompath.read_bytes()
assert len(rom)==40976 and rom[:16]==bytes.fromhex('4e45531a020101080000000000000000')
ref=SOURCE.read_bytes()
assert hashlib.sha256(ref).hexdigest()=='18f0b4c8d66915ff04534432b3c5474ddf544df203831c631eadedab807fbbed'
chr=rom[-8192:]
baseline_chr=(ROOT/'crates/ugk/examples/maze-scroll/maze-scroll.chr').read_bytes()
assert chr[:45*16]==baseline_chr[:45*16]
def duplicate(t):
    p=bytearray(baseline_chr[16*t:16*t+16]);p[7]=255;p[15]=0
    hits=[i for i in range(45,256) if chr[16*i:16*i+16]==p]
    assert len(hits)==1,(t,hits)
    return hits[0]
tilemap={t:duplicate(t) for t in (0,*range(16,26),29,32,34)}
floor=oracle(ref)
rows=[''.join('1' if (x,y) in floor else '0' for x in range(46)) for y in range(14)]
pads=list(WINS) if mode=='win' else [128]*233
pads[4]|=8;pads[-1]|=8
seed=24 if mode=='win' else 136
replay=[129,129,128,129,16,128]
def expected(seed,pads):
    g=Play(pad=seed,oldpad=seed)
    def row():
        old=bytes.fromhex(sprites(g))
        o=bytearray([255]*256)
        o[:4]=bytes([14,15,32,64])
        for i in range(13):
            p=old[4*i:4*i+4]
            if p[0]!=255: o[4*(i+1):4*(i+2)]=bytes([(p[0]+16)&255,*p[1:]])
        hud=[tilemap[old[53+4*i]] for i in range(7)]
        return table([str(g.camera),json.dumps(o.hex()),json.dumps(g.public().hex()),json.dumps(g.extra().hex()),str(g.events),table(map(str,hud))])
    result=[row()]
    for p in pads:g.pad=p;g.tick(floor);result.append(row())
    return result
words=ref.split(b'.WORDS := [',1)[1].split(b']',1)[0].decode().split('255')
prg=rom[16:32784]
pat=bytes.fromhex('ad87038d240320')
assert prg.count(pat)==1, 'pad/buttons memory changed'
tickpc=0x8000+prg.index(pat)+6
cam_signature=bytes.fromhex('20f29020ad8c60')
assert prg.count(cam_signature)==1,'world code changed'
callcam=0x8000+prg.index(cam_signature)+3
prefix=dict(rows=table(map(json.dumps,rows)),mode=json.dumps(mode),forcedRight='false',pads=table(map(str,pads)),replaypads=table(map(str,replay)),startseed=seed,rec=table(expected(seed,pads)),again=table(expected(137,replay)),tickpc=tickpc,cameracall=callcam,words=table([table(s.split()) for s in words if s.strip()]),guardtile=tilemap[0])
prefixtext='\n'.join(f'{k}={v}' for k,v in prefix.items())+'\nlocal ledger=assert(io.open('+json.dumps(str(out/'ledger.log'))+',"w")); local elog=emu.log; emu.log=function(s) ledger:write(s,"\\n"); ledger:flush(); if s:sub(1,5)=="PASS " then elog(s) end end'
base=(HERE/'oracle.lua').read_text()
lua=(HERE/'observer.lua').read_text()
(out/'run.lua').write_text(prefixtext+'\n'+base+lua)
if '--run' not in sys.argv: print(out/'run.lua');sys.exit()
mesen=Path(os.environ['MESEN'])
cmd=[mesen,rompath,'--home',out/'home','--frames',str(65 if '--short' in sys.argv else len(pads)+130),'--lua',out/'run.lua','--lua-allow-io','--lua-timeout','180','--timeout','480']
proc=subprocess.run(cmd,capture_output=True,timeout=490)
(out/'log.jsonl').write_bytes(proc.stdout)
(out/'stderr.log').write_bytes(proc.stderr)
lines=[json.loads(s) for s in proc.stdout.splitlines() if s]
log=next(e for e in lines if e.get('event')=='lua_log')
logs=(out/'ledger.log').read_text().splitlines()
if log['error_count']: logs+=log['text'].splitlines()
(out/'observed.log').write_text('\n'.join(s for s in logs if not s.startswith('PIC '))+'\n')
keys='scene,tick,pad,camera,window,frame_delta,wall_last_ppu,world,game_with_cam,camera_part,fg,nmi_last_ppu,nmi_rti,vblank,nmi_during_game,prev,ppu_frame,ppu_line,ppu_dot,sample_on,sample_off,sample_last,sample_dot,sample_line,sample_frame,consume,ready_time,spent_sample,sample_to_tick,call_to_ready,on_frame,on_line,on_dot,off_frame,off_line,off_dot,game_jsr,game_ret,ready_cleared,notified,nmi_entry,last_ppu_time,rti_end'.split(',')
rs=[s[4:].split(',') for s in logs if s.startswith('OBS ')]
with (out/'observations.csv').open('w',newline='') as f:
    assert all(len(row)==len(keys) for row in rs)
    w=csv.writer(f,lineterminator='\n');w.writerow(keys);w.writerows(rs)
for line in logs:
    if not line.startswith('PIC '):continue
    _,name,rle=line.split()
    raw=b''.join(bytes.fromhex(('000000','002a88','64b0ff','fffeff')[int(c)])*int(i) for c,i in (s.split(':') for s in rle.split(';')))
    img=Image.frombytes('RGB',(256,240),raw)
    if name in ('title','returned','clear','over'):
        original=VALID/'issue-1305'/f"{'title' if name=='returned' else name}-full.png"
        assert Image.open(original).convert('RGB').tobytes()==raw,name
    img.save(out/f'{name}-full.png');img.crop((0,8,256,232)).save(out/f'{name}-crop.png')
assert proc.returncode==0 and lines[-1]['ok'] and log['error_count']==0 and any(s.startswith('PASS') for s in logs),[s for s in logs if not s.startswith('PIC ')][-12:]
assert len(rs)==len(pads)+6
for scene,seq in ((2,pads),(5,replay)):assert [int(r[2]) for r in rs if int(r[0])==scene]==seq
print(' '.join(s for s in logs if s.startswith(('BLANK ','PASS'))))
