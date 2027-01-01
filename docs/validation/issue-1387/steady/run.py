"""Compare two official ROMs at one real PPU frame boundary. No ROM patches."""
import argparse, copy, csv, hashlib, json, re, subprocess, sys
from pathlib import Path
from py65.devices.mpu6502 import MPU
from py65.disassembler import Disassembler

here = Path(__file__).resolve().parent
root = here.parents[3]
tests = root / "crates/ugk/tests"
sys.path.insert(0, str(tests))
from probe_ug05_game import Play, Shot
from probe_ug05_terrain import oracle
from probe_ug05_display import sprites

p = argparse.ArgumentParser(__doc__)
for k in ("c1", "c", "agent", "ref", "out"):
    p.add_argument(k, type=Path)
a = p.parse_args()
reference = a.ref.read_bytes()
assert hashlib.sha256(reference).hexdigest() == '18f0b4c8d66915ff04534432b3c5474ddf544df203831c631eadedab807fbbed'
floor = oracle(reference)
rows = [''.join('1' if (x,y) in floor else '0' for x in range(46)) for y in range(14)]
a.out.mkdir(exist_ok=True)
def lua(x):
    return '{'+','.join(map(lua,x))+'}' if isinstance(x, list) else json.dumps(x)
def row(g, cand):
    o = bytes.fromhex(sprites(g))
    h = [46+int(v) for v in f'{g.score:05d}']+[46+len(g.enemies()),56+g.phase]
    if cand:
        new = bytearray([255]*256)
        new[:4] = bytes([14,15,32,64])
        for i in range(13):
            s = o[4*i:4*i+4]
            if s != bytes([255])*4:
                new[4*i+4:4*i+8] = bytes([(s[0]+16)&255,*s[1:]])
        o = bytes(new)
    return [g.camera,o.hex(),h,g.public().hex(),g.extra().hex()]
results=[]
epoch=None
for mode in ('right','peak'):
    before = Play(pad=136,oldpad=136)
    if mode == 'right':
        for i,d in ((0,1),(4,0)):
            v=before.actors[i]; v.x,v.y,v.d,v.live,v.rem=660,84,d,1,0
        before.camera=480
    else:
        v=before.actors[0];v.x,v.y,v.d,v.live,v.rem=251,180,1,1,0
        before.queued,before.moving,before.prev=4,1,1
        for i,x in enumerate((24,48,72,96,320,352,384,416)):
            before.shots[i]=Shot(x,180,1,1)
    after=copy.deepcopy(before);after.pad=128;after.tick(floor)
    assert after.camera == (480 if mode=='right' else 128)
    for label,rom,sha in [('C1',a.c1,'c41713d52d076989097e9faafdd2cdd4a49eddae8ef534329d33527289c9810d'),('C',a.c,'368cd17c12c48c5ec40c6793607e085052cde41c6924e32a56156da9c684ee1c')]:
        raw=rom.read_bytes();assert hashlib.sha256(raw).hexdigest()==sha
        prg=raw[16:32784];pat=bytes.fromhex('ad87038d240320')
        assert prg.count(pat)==1
        tickpc=0x8000+prg.index(pat)+6
        cpu=MPU();cpu.memory[0x8000:]=prg;d=Disassembler(cpu)
        pc=cpu.WordAt(tickpc+1);calls=[]
        while pc<0xfffa:
            if cpu.memory[pc]==0x60 and calls and calls[-1]+3==pc:break
            if cpu.memory[pc]==0x20:calls.append(pc)
            pc+=d.instruction_at(pc)[0]
        assert len(calls)==8
        c=label=='C'
        pref=dict(rows=rows,expectedChr=raw[-8192:].hex(),cand=c,mode=mode,before=row(before,c),after=row(after,c),tickpc=tickpc,projpc=calls[-1])
        oracle_src=here.parent/'display/oracle.lua' if c else tests/'ug05_video.lua'
        dest=a.out/f'{mode}-{label}';dest.mkdir();(dest/'home').mkdir()
        (dest/'run.lua').write_text('\n'.join(k+'='+lua(v) for k,v in pref.items())+'\n'+oracle_src.read_text()+'\n'+(here/'steady.lua').read_text())
        run=subprocess.run([a.agent,rom,'--frames','75','--home',dest/'home','--lua',dest/'run.lua','--lua-timeout','120','--timeout','180'],capture_output=True,timeout=200)
        (dest/'log.jsonl').write_bytes(run.stdout)
        logs=[json.loads(x) for x in run.stdout.splitlines()]
        entry=next(q for q in logs if q.get('event')=='lua_log')
        print(label,mode,entry['text'][-1800:],flush=True)
        assert not run.returncode and not entry['error_count'] and 'DONE ' in entry['text']
        anchor=re.search(r'^EPOCH (\d+:\d+:\d+) cycle=(\d+)',entry['text'],re.M).groups()
        if epoch is None: epoch=anchor
        assert anchor==epoch and anchor[0]=='60:240:0',anchor
        metrics=re.search(r'^DONE (.+)$',entry['text'],re.M)[1].split(',')
        results.append([label,*metrics])
fields='variant case epoch_frame interval_from_epoch wall_from_epoch sample_frame interval_from_sample release_nmis sample_to_tick world game camera foreground foreground_nmi lag_holds last_ppu rti margin split_v_dot ticks samples total_publications'.split()
assert all(len(row)==len(fields) for row in results)
with (a.out/'results.csv').open('w') as f:
    writer=csv.writer(f,lineterminator='\n');writer.writerow(fields);writer.writerows(results)
