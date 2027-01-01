"""UG05 NES display: external oracle, unmodified natural ROM and isolated fixtures."""
import argparse
import csv
import json
import re
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess

from probe_ug05_game import Play
from probe_ug05_terrain import SAMPLE, oracle

HERE = Path(__file__).resolve().parent
CHR = SAMPLE / 'maze-scroll.chr'
FILES = ['terrain.ugk', 'movement.ugk', 'game.ugk', 'renderer.ugk', 'display.ugk', 'play.ugk']
CHRSHA = '70fd52b27f1f0c173a70350501c52a47e05800023c976b34ea9ef769663b3f6d'
WINS = [16]*16+[128+int(i%31==0) for i in range(16,400)]+[64+int(i%31==0) for i in range(400,427)]


def sprites(g):
    o = bytearray([255]*256)
    for i,a in enumerate([*g.actors,*g.shots]):
        x = a.x-g.camera
        if a.live and 0<=x<256:
            tile = 15 if i>=5 else a.d+(3 if i==0 else 7 if i==1 else 11)
            o[4*i:4*i+4] = bytes([(a.y-1)&255,tile,0,x])
    for i,(x,t) in enumerate(zip([16,24,32,40,48,80,104],
            [16+int(v) for v in f'{g.score:05d}']+[16+len(g.enemies()),(29,32,34)[g.phase]])):
        o[52+4*i:56+4*i] = bytes([223,t,0,x])
    return o.hex()


def display_state(g):
    """Project independent game coordinates; legacy sprites() remains the C1 oracle."""
    old = bytes.fromhex(sprites(g))
    oam = bytearray([255] * 256)
    oam[:4] = bytes([14, 15, 32, 64])
    for i in range(13):
        obj = old[i*4:i*4+4]
        if obj != bytes([255])*4:  # old Y wraps to 255 at world Y=0; the object can still be live
            oam[(i+1)*4:(i+2)*4] = bytes([(obj[0]+16) & 255, *obj[1:]])
    hud = [46 + int(v) for v in f'{g.score:05d}'] + [46 + len(g.enemies()), 56+g.phase]
    return oam.hex(), table(map(str, hud))


def table(v):
    return '{'+','.join(v)+'}'


def trace(f,mode):
    g = Play()
    pads = WINS if mode=='win' else [128]*233
    rec = []
    if mode=='sweep':
        def record():
            o,h = display_state(g)
            return table([str(g.camera),json.dumps(o),h])
        for c in [*range(481),*range(479,-1,-1)]:
            g.camera = c
            rec.append(record())
        for count in [3,4,8]:
            for i,a in enumerate(g.actors): a.x,a.y,a.live=i*16,0,1
            for i,a in enumerate(g.shots): a.x,a.y,a.live=96+i*16,0,int(i<count)
            rec.append(record())
        return rec,None
    ledger = HERE.parents[2]/'docs/validation/issue-1305'/f'{mode}.csv'
    cameras = [int(r['camera']) for r in csv.DictReader(ledger.read_text().splitlines()) if r['game']=='1']
    assert len(pads)==len(cameras)
    for i,p in enumerate(pads):
        g.pad=p
        g.tick(f)
        assert g.camera==cameras[i]
        o,h = display_state(g)
        rec.append(table([str(g.camera),json.dumps(o),h,json.dumps(g.public().hex()),json.dumps(g.extra().hex()),str(g.events)]))
    assert (g.phase,g.score)==((1,300) if mode=='win' else (2,0))
    return rec,pads


def compile_nes(cli,src,out):
    subprocess.run([cli,'compile',src,'--format','nes','--mirroring','vertical','--chr-bin',CHR,'-o',out],check=True)
    rom=out.read_bytes()
    assert rom[:16]==bytes.fromhex('4e45531a020101080000000000000000') and len(rom)==40976
    assert sha256(rom[-8192:]).hexdigest()==CHRSHA
    return rom


def observe(cli,agent,src,mode,f,run,frames=None,negative=None,copyrom=None):
    run.mkdir();(run/'home').mkdir()
    rom=run/'game.nes'
    if copyrom:
        shutil.copyfile(copyrom,rom);data=rom.read_bytes()
    else:
        data=compile_nes(cli,src,rom)
    prg=data[16:32784];main=int.from_bytes(prg[0x101:0x103],'little')
    # The foreground call immediately after pad = buttons is game_tick.
    pat=bytes.fromhex('ad 87 03 8d 24 03 20')
    if mode!='sweep':
        sites=[i+6+0x8000 for i in range(main-0x8000,len(prg)) if prg.startswith(pat,i)]
        assert len(sites)==2
    else:
        # The fixture writes marker = 2 after the six waits, then ready = 1.
        # Use the generated STA operand; do not silently bind the old RAM slot
        # when the input sampler's locals change the fixture's allocation.
        matches=list(re.finditer(rb'\xa9\x02\x8d(..)\xa9\x01\x8d\x86\x03',prg[0x200:],re.DOTALL))
        assert len(matches)==1, 'unique sweep completion marker'
        marker=int.from_bytes(matches[0].group(1),'little')
        assert 0x300<=marker<0x800 and marker!=0x386
    script=run/'observe.lua';rec,pads=trace(f,mode)
    rows=[''.join('1' if (x,y) in f else '0' for x in range(46)) for y in range(14)]
    k=({'win':[1,247,248,249,375,376,377,424,425,427],'loss':[233],'sweep':[481,962,963,964]})[mode]
    prefix='\n'.join(['rows='+table(map(json.dumps,rows)), 'records='+table(rec),
        'initial='+json.dumps(display_state(Play())[0]), 'initialHud='+display_state(Play())[1], 'guardtile=45', 'label='+json.dumps(mode),
        'natural='+('false' if mode=='sweep' else 'true'),
        'pads='+(table(map(str,pads)) if pads else 'nil'),
        'tickpc='+str(sites[-1] if mode!='sweep' else 0),
        'marker='+('nil' if mode!='sweep' else str(marker)),
        'selected={'+','.join(f'[{i}]=true' for i in k)+'}',
        'occupation='+('nil' if mode!='sweep' else '{[962]=8,[963]=9,[964]=20}')])
    script.write_text(prefix+'\n'+(HERE/'ug05_top_video.lua').read_text()+'\n'+(HERE/'ug05_display.lua').read_text())
    cmd=[agent,rom,'--home',run/'home','--frames',str(frames or len(rec)+35),
        '--lua',script,'--lua-timeout','120','--timeout','600','--screenshot',run/'screen.png']
    proc=subprocess.run(cmd,capture_output=True,timeout=615)
    (run/'stdout.jsonl').write_bytes(proc.stdout)
    (run/'stderr.log').write_bytes(proc.stderr)
    events=[json.loads(line) for line in proc.stdout.splitlines() if line]
    log=next(e for e in events if e.get('event')=='lua_log')
    if negative:
        assert log['error_count'] and negative in log['text'],(negative,log['text'][-1800:])
        print(run.name,'rejected:',negative,flush=True)
    else:
        assert not proc.returncode and events[-1]['ok'] and not log['error_count'] and 'PASS ' in log['text'],log['text'][-1800:]
        print(log['text'].split('PASS ')[-1].strip(),sha256(data).hexdigest(),flush=True)


def main():
    p=argparse.ArgumentParser(__doc__)
    for name in ['cli','agent','reference','out']: p.add_argument(name,type=Path)
    p.add_argument('--mode',choices=['win','loss','sweep','negatives','all'],default='all')
    a=p.parse_args();cli,agent,ref,out=(v.resolve() for v in (a.cli,a.agent,a.reference,a.out))
    out.mkdir(exist_ok=True);f=oracle(ref.read_bytes())
    sources=out/'src';sources.mkdir(exist_ok=True)
    for s in FILES: shutil.copyfile(SAMPLE/s,sources/s)
    shutil.copyfile(HERE/'ug05-sweep.ugk',sources/'sweep.ugk')
    for mode in ['win','loss','sweep']:
        if a.mode in [mode,'all']: observe(cli,agent,sources/('sweep.ugk' if mode=='sweep' else 'play.ugk'),mode,f,out/mode)
    if a.mode in ['all','win']:
        padrom=out/'win/game.nes'
        r=subprocess.run([agent,padrom,'--home',out/'win/home','--frames','275',
            '--lua',HERE/'ug05-pad.lua','--timeout','100'],capture_output=True,timeout=115)
        logs=[json.loads(line) for line in r.stdout.splitlines() if line]
        log=next(e for e in logs if e.get('event')=='lua_log')
        assert not r.returncode and logs[-1]['ok'] and not log['error_count'] and 'PASS 256 pad samples' in log['text']
        print('PASS all 256 complete controller samples',flush=True)
    if a.mode not in ['all','negatives']: return
    file=sources/'renderer.ugk';base=file.read_text()
    for tag,old,new,reason in [
        ('missing-stripe','if stripe == 1 {','if stripe == 2 {','CIRAM tile'),
        ('wrong-NT','scroll_ctrl = hi(camera_x);','scroll_ctrl = 0;','nametable/coarse scroll'),
        ('hidden-wrap','if sx > 255 { visible = 0; }','if sx > 65535 { visible = 0; }','shadow OAM'),
        ('HUD-on-wrong-row','addr = $20; addr = $22;', 'addr = $20; addr = $02;', 'CIRAM tile'),
        ('input-order','bits = bits >> 1;','bits = bits << 1;','pad bit order'),
        ('unpublished-DMA','if ready == 1 {','if ready == 0 {','unpublished DMA')]:
        assert base.count(old)==(2 if tag=='HUD-on-wrong-row' else 1)
        file.write_text(base.replace(old,new))
        observe(cli,agent,sources/'play.ugk','win',f,out/tag,frames=409 if tag=='wrong-NT' else 265 if tag=='missing-stripe' else 18,negative=reason)
    # The delayed fixture must not expose even a completely drawn but uncommitted payload.
    file.write_text(base)
    fixture=sources/'sweep.ugk'
    fixture.write_text(fixture.read_text().replace('marker = 1;', 'marker = 1; ready = 1;'))
    observe(cli,agent,fixture,'sweep',f,out/'early-ready',frames=155,negative='premature publication')


if __name__=='__main__': main()
