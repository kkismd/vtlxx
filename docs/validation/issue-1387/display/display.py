"""Independent E-top sweeps and #1377 same-show peak. Run after B safety gate."""
from pathlib import Path
from hashlib import sha256
import argparse, csv, json, re, shutil, subprocess, sys, zipfile
from copy import deepcopy

here=Path(__file__).resolve().parent
B=here.parent; W=B.parent
import os
repo=Path(os.environ['REPO']); sources=repo/'crates/ugk/examples/maze-scroll'
C1=Path(os.environ['C1_TREE'])
sys.path.insert(0,str(C1/'crates/ugk/tests'))
from probe_ug05_game import Play, Shot
from probe_ug05_terrain import oracle
from py65.devices.mpu6502 import MPU
from py65.disassembler import Disassembler
from PIL import Image
import os
import ast

ref=(B/'baseline/reference.vtl').read_bytes()
floor=oracle(ref)
rows=[''.join('1' if (x,y) in floor else '0' for x in range(46)) for y in range(14)]
old=(C1/'crates/ugk/examples/maze-scroll/maze-scroll.chr').read_bytes()
new=(sources/'maze-scroll.chr').read_bytes()
assert sha256(old).hexdigest()=='7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5'
expected=bytearray(old)
def guard(t):
    p=bytearray(old[t*16:(t+1)*16]);p[7]=255;p[15]=0
    return p
for i,t in enumerate([0,*range(16,26),29,32,34],45):expected[i*16:(i+1)*16]=guard(t)
assert new==expected,'CHR copy or guard mismatch'
def hud(g):return [46+int(v) for v in f'{g.score:05d}']+[46+len(g.enemies()),56+g.phase]
def sprites(g):
    o=bytearray([255]*256);o[:4]=bytes([14,15,32,64])
    for i,a in enumerate([*g.actors,*g.shots],1):
        x=a.x-g.camera
        if a.live and 0<=x<256:
            tile=15 if i>=6 else a.d+(3 if i==1 else 7 if i==2 else 11)
            o[i*4:i*4+4]=bytes([(a.y+15)&255,tile,0,x])
    return o.hex()
def row(g,cam=None):
    q=deepcopy(g)
    if cam is not None:q.camera=cam
    # The same-show peak's injected camera is intentionally still zero.
    return [q.camera,sprites(q),hud(q),g.public().hex(),g.extra().hex()]
def lua(v):
    return '{'+','.join(lua(i) for i in v)+'}' if isinstance(v,list) else json.dumps(v)
def run(agent,rom,run,script,frames):
    run.mkdir();(run/'home').mkdir();(run/'snaps').mkdir()
    pre={'rows':rows,'expectedChr':expected.hex(),'tracefile':str(run/'bus.csv'),'snaps':str(run/'snaps')}
    (run/'observe.lua').write_text('\n'.join(k+'='+lua(v) for k,v in pre.items())+'\n'+(here/'oracle.lua').read_text()+'\n'+script)
    p=subprocess.run([agent,rom,'--home',run/'home','--frames',str(frames),'--lua',run/'observe.lua','--lua-allow-io','--lua-timeout','120','--timeout','600','--screenshot',run/'last.png'],capture_output=True,timeout=610)
    (run/'stdout.jsonl').write_bytes(p.stdout);(run/'stderr.log').write_bytes(p.stderr)
    logs=[json.loads(x) for x in p.stdout.splitlines()]
    entry=next(e for e in logs if e['event']=='lua_log')
    print(entry['text'],flush=True)
    assert not p.returncode and logs[-1]['ok'] and not entry['error_count'],entry
    for fn in (run/'snaps').glob('*.rgb'):
        b=fn.read_bytes();assert len(b)==61440*3
        im=Image.frombytes('RGB',(256,240),b);im.save(fn.with_suffix('.png'))
        im.crop((0,8,256,232)).save(fn.with_name(fn.stem+'-crop.png'))
    return entry['text']
def compile_sweep(cli):
    d=here/'fixture';d.mkdir(exist_ok=True)
    for f in ['terrain.ugk','movement.ugk','game.ugk','renderer.ugk','display.ugk']:
        shutil.copyfile(sources/f,d/f)
    shutil.copyfile(here/'sweep.ugk',d/'sweep.ugk')
    rom=d/'sweep.nes'
    subprocess.run([cli,'compile',d/'sweep.ugk','--format','nes','--mirroring','vertical','--chr-bin',sources/'maze-scroll.chr','-o',rom],check=True)
    raw=rom.read_bytes();assert len(raw)==40976 and raw[-8192:]==expected
    pat=rb'\xa9\x02\x8d(..)\xa9\x01\x8d\x86\x03'
    matches=list(re.finditer(pat,raw[16+0x200:32784],re.DOTALL))
    assert len(matches)==1, 'unique sweep marker'
    marker=int.from_bytes(matches[0].group(1),'little')
    return rom,marker
def sweep(cli,agent):
    rom,marker=compile_sweep(cli)
    g=Play();initial=row(g);rec=[]
    for c in [*range(481),*range(479,-1,-1)]:
        g.camera=c;rec.append(row(g))
    for cnt in [3,4,8]:
        for i,a in enumerate(g.actors): a.x,a.y,a.live=i*16,0,1
        for i,a in enumerate(g.shots): a.x,a.y,a.live=96+i*16,0,int(i<cnt)
        rec.append(row(g))
    prefix='\n'.join(['initial='+lua(initial),'records='+lua(rec),'marker='+str(marker),'selected={'+','.join(f'[{i}]=true' for i in [1,128,129,130,256,257,258,481,704,705,706,832,833,834,961,962,963,964])+'}'])
    text=run(agent,rom,here/'sweep',prefix+'\n'+(here/'run_sweep.lua').read_text(),1035)
    assert 'SWEEP_PASS' in text
def peak(agent,rom):
    # Replay frozen previous experimental oracles from #1374; derive independently
    # again using repository's independently archived model and compare all state bytes.
    saved=json.loads((here/'frozen-peak.json').read_text())
    assert saved['rows']==rows
    initial=Play(pad=136,oldpad=136)
    before=deepcopy(initial)
    a=before.actors[0];a.x,a.y,a.d=251,180,1
    before.queued,before.moving,before.prev=4,1,1
    for i,x in enumerate((24,48,72,96,320,352,384,416)):before.shots[i]=Shot(x,180,1,1)
    after=deepcopy(before);after.pad=128;after.tick(floor)
    rec={'initial':row(initial),'injected':row(before,0),'result':row(after)}
    for k,r in rec.items(): assert [r[0],r[3],r[4]]==[saved[k][0],saved[k][2],saved[k][3]],(k,r[3:],saved[k][2:4])
    assert after.camera==128
    prg=rom.read_bytes()[16:32784]
    main=int.from_bytes(prg[257:259],'little')-0x8000
    pat=bytes.fromhex('ad87038d240320')
    assert prg.count(pat,main)==1
    tickpc=0x8000+prg.index(pat,main)+6
    tick=int.from_bytes(prg[tickpc-0x8000+1:tickpc-0x8000+3],'little')
    cpu=MPU();cpu.memory[0x8000:]=prg;dec=Disassembler(cpu)
    pc=tick;calls=[]
    while True:
        length,_=dec.instruction_at(pc)
        if cpu.memory[pc]==0x60 and calls and calls[-1]+3==pc:break
        if cpu.memory[pc]==0x20:calls.append(pc)
        pc+=length;assert pc<0xfffa
    assert len(calls)==8
    rec.update(tickpc=tickpc,projpc=calls[-1])
    text=run(agent,rom,here/'peak','\n'.join(k+'='+lua(v) for k,v in rec.items())+'\n'+(here/'stress.lua').read_text(),90)
    assert 'STRESS_PASS' in text
    fields='mode ordinal pad camera window interval wall world game project fg nmi_lastppu nmi_rti vblank nmi_cycles_during_fg frames_from_tick_start cycles_tick_start_to_lastppu rti_since_sample sample_to_ready'.split()
    rr=re.search(r'^ROW (.+)$',text,re.M).group(1).split(',')
    assert len(rr)==len(fields)
    with (here/'peak/peak.csv').open('w') as f:csv.writer(f).writerows([fields,rr])
    assert rr[5]=='1',('1f goal exceeded',rr)
if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__)
    p.add_argument('mode',choices=('sweep','peak'))
    p.add_argument('cli',type=Path);p.add_argument('agent',type=Path);p.add_argument('--rom',type=Path)
    a=p.parse_args()
    if a.mode=='sweep':sweep(a.cli.resolve(),a.agent.resolve())
    else:peak(a.agent.resolve(),a.rom.resolve())
