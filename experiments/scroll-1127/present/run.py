"""Build with the formal CLI, keep link/map, then observe the actual packaged ROM."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys

sys.dont_write_bytecode=True
from evidence import export
from fixture import HERE,ROOT,compose,chr_image,route
sys.path.insert(0,str(ROOT/'crates/vtlxx/tests/common'))
from nes_runner import run

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,v): p.write_text(json.dumps(v,indent=2)+'\n')
def lua(v):
    if isinstance(v,dict): return '{'+','.join('["'+k+'"]='+lua(x) for k,x in v.items())+'}'
    if isinstance(v,list): return '{'+','.join(map(lua,v))+'}'
    if isinstance(v,str): return json.dumps(v)
    return str(v)

def build(out, cli, mode):
    linker=out/'ld65'
    linker.write_text('#!/usr/bin/env python3\nimport shutil,subprocess,sys\nfrom pathlib import Path\n'
                      f'o=Path({str(out)!r}); a=sys.argv[1:]\n'
                      f"subprocess.run([{shutil.which('ld65')!r},*a,'-m',str(o/'cross.map')],check=True)\n"
                      "for f,n in [('-o','cross.bin'),('-Ln','cross.lbl')]: shutil.copyfile(a[a.index(f)+1],o/n)\n")
    linker.chmod(0o755)
    src,rom,chrfile=(out/n for n in ('scroll.vtl','scroll.nes','scroll.chr'))
    src.write_bytes(compose(mode));chrfile.write_bytes(chr_image())
    sp.run([cli,src,'--target','nes-nrom','--mirroring','vertical','--prg','32','--nmi','notify',
            '--chr',chrfile,'--cycle-limit','200000000','-o',rom],check=True,
           env=dict(os.environ,PATH=str(out)+os.pathsep+os.environ['PATH']))
    d=rom.read_bytes(); assert len(d)==40976 and d[:8]==b'NES\x1a\x02\x01\x01\0' and d[-8192:]==chrfile.read_bytes()
    prg=d[16:32784]; b=lambda a:prg[a-32768]; word=lambda a:b(a)+(b(a+1)<<8)
    labs={k:int(a,16) for a,k in re.findall(r'^al (\w+) \.(\S+)$',(out/'cross.lbl').read_text(),re.M)}
    seg=(out/'cross.map').read_text().split('Segment list:')[1].split('Exports list')[0]
    segments={k:[int(v,16) for v in (a,b,c)] for k,a,b,c in re.findall(r'^(\w+)\s+(\w{6})\s+(\w{6})\s+(\w{6})\s+',seg,re.M)}
    driver=word(labs['nes_driver_operand']); t=driver; chunks=[]
    while b(t)==32: chunks.append(word(t+1));t+=3
    assert b(t)==96 and all(v==255 for v in prg[t+1-32768:0x7ffa])
    pc=chunks[0]
    while b(pc)==76: pc=word(pc+1)
    assert b(pc)==96 and all(b(a)==96 for a in chunks[1:-1])
    names=re.findall(r'^&=([a-z]+)(?:,8)?\s+\[',src.read_text(),re.M)
    entry=dict(zip(names,[pc+1,*[a+1 for a in chunks[1:-1]]],strict=True))
    stop=dict(zip(names,chunks[1:],strict=True))
    assert word(labs['nes_nmi_operand'])==entry['notify'] and word(0xfffa)==labs['nes_nmi_registered']
    assert word(0xfffc)==labs['nes_reset'] and chunks[0]==segments['ARENA'][0]
    linked=bytearray((out/'cross.bin').read_bytes()[-(segments['TARGET_RODATA'][1]-32768+1):])
    for f in ('nes_driver_operand','nes_nmi_operand'):
        p=labs[f]-32768;linked[p:p+2]=prg[p:p+2]
    assert prg[:len(linked)]==linked
    def body(name): return prg[entry[name]-32768:stop[name]-32768]
    assert body('notify')==bytes.fromhex('ad4006 2910 09ef 8d0240 ad4006 2908 4908 09b0 8d0040 ad4006 18 6901 8d4006 a901 8d1006 60')
    assert body('apuinit')==bytes.fromhex('a9b0 8d0040 a908 8d0140 a9ef 8d0240 a900 8d4006 a901 8d1540 a900 8d0340 60')
    assert segments['TARGET_BSS'][1] < 0x610
    def pcs(f,hexcode):
        code=bytes.fromhex(hexcode); a=entry[f];s=prg[a-32768:stop[f]-32768]
        assert s.count(code)==1,(f,hexcode)
        return a+s.index(code)
    pres=['first','plain','whole','partial','finish']
    m=dict(entry=entry,stop=stop,segments=segments,end=t+1,driver=driver,arena_bytes=t+1-chunks[0],
           spbase=labs['rt_regs'],depth=labs['rt_depth'],nmi=word(0xfffa),rti=labs['nes_nmi_unregistered']-1,
           reset=word(0xfffc),wait=[pcs(f,'ad1006aa2901f0f88a') for f in pres],
           dma=[pcs(f,'8d1440') for f in pres],publish=[pcs(f,'8d1106') for f in pres])
    dump(out/'layout.json',m)
    dump(out/'digests.json',{p.name:sha(p) for p in [src,rom,chrfile,out/'cross.bin',cli,Path(os.environ['MESEN_AGENT'])]})
    return m

def main(out,cli,mode):
    out.mkdir(parents=True,exist_ok=False)
    m=build(out,cli,mode)
    script=out/'check.lua'
    script.write_text('local L='+lua(m)+'\nlocal steps='+lua(route(mode))+'\nlocal mode='+lua(mode)+'\n'+'\n'.join((HERE/f).read_text() for f in ('world.lua','observe.lua','display.lua')))
    directory=run(os.environ['MESEN_AGENT'],out/'scroll.nes',script,len(route(mode))+75,
                  marker='SCROLL_PRESENT_OK',screenshot=True,timeout=300)
    events=[json.loads(x) for x in (directory/'stdout.jsonl').read_text().splitlines()]
    trace=next(e['text'] for e in events if e['event']=='lua_log')
    (out/'results.log').write_text(trace+'\n')
    shutil.copyfile(directory/'screen.png',out/('scroll-camera-'+('000' if mode=='round' else '512')+'.png'))
    export(out,mode)
    print((out/'summary.txt').read_text())

if __name__=='__main__':
    main(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),sys.argv[3])

