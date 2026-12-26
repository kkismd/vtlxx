"""Compile the real driver with the formal CLI. Use a separate unreachable
directory of JSRs to find its generated routines, verifying their bytes before
applying the addresses to a ROM without metadata. Run read-only bus observers.
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess as sp
import sys
from pathlib import Path

sys.dont_write_bytecode=True
from source import HERE, ROOT, NAMES, compose, unique
# The render oracle has no G3 dependency; its source module is loaded by name.
sys.path.insert(0,str(HERE.parent/'render'))
del sys.modules['source']
spec=importlib.util.spec_from_file_location("g2check",HERE.parent/'render/check.py')
g2=importlib.util.module_from_spec(spec);spec.loader.exec_module(g2)
from model import actor, shot, spawn, tick
from nes_runner import run, RunFailure

BASE=g2.BASE
FIELDS="tag x L dirty frame wall game player actors sight shots contacts effect camera prepare oam hud wait nmi dma transfer scroll commit delay driver residual".split()
sha=g2.sha
dump=g2.dump
FRAMES={'natural':800,'journey':1600,'fixture':1650,'peak':150,'height':100,'collision':120}

def build(d,cli,source):
    d.mkdir(parents=True,exist_ok=True)
    src=d/'integrated.vtl';src.write_text(source)
    chrdata=(g2.ROOT/g2.FIXED_CHR).read_bytes()
    assert sha(chrdata)=="7c04a93f2e5b592c20ce3bf403e88515ae2d6d2fb3476666be476d274513e3d5"
    (d/'maze.chr').write_bytes(chrdata)
    # Keep the exact formal product link's layout and labels.
    ld=Path(shutil.which('ld65')).resolve()
    wrapper=d/'ld65'
    wrapper.write_text("#!/usr/bin/env python3\nimport sys,subprocess,shutil\nfrom pathlib import Path\n"+
        f"a=sys.argv[1:];o=Path({str(d)!r})\nsubprocess.run([{str(ld)!r},*a,'-m',str(o/'cross.map')],check=True)\n"+
        "shutil.copyfile(a[a.index('-Ln')+1],o/'cross.lbl')\n")
    wrapper.chmod(0o755)
    rom=d/'integrated.nes'
    sp.run([cli,src,'-o',rom],check=True,timeout=180,env=dict(os.environ,PATH=str(d)+os.pathsep+os.environ['PATH']))
    binary=rom.read_bytes()
    assert len(binary)==40976 and binary[:8]==b'NES\x1a\x02\x01\x01\0' and binary[-8192:]==chrdata
    seg=(d/'cross.map').read_text().split('Segment list:')[1].split('Exports list')[0]
    segments={k:[int(v,16) for v in (a,b,c)] for k,a,b,c in re.findall(r'^(\w+)\s+(\w{6})\s+(\w{6})\s+(\w{6})\s+',seg,re.M)}
    assert segments['ARENA']==[BASE,0xfff9,24576] and segments['TARGET_BSS'][:2]==[0x300,0x50e] and segments['ZEROPAGE'][2]==108
    labels={k:int(v,16) for v,k in re.findall(r'^al (\w+) \.(\S+)$',(d/'cross.lbl').read_text(),re.M)}
    data=binary[16+BASE-0x8000:16+32768-6].rstrip(b'\xff')
    assert data[-1]==0x60
    info=dict(arena_bytes=len(data),source_bytes=len(src.read_bytes()),procedures=len(re.findall(r'^\s*&=\w+(?:,8)?\s+\[',source,re.M)),
       static_columns=len(re.findall(r'^\s*\.\w+\s*:=\s*\[',source,re.M)),
       integer_names=len(re.findall(r'^\s*\.\w+\s*:=\s*(?!\s*\[)\S',source,re.M)),
       source_sha256=sha(src.read_bytes()),rom_sha256=sha(binary),chr_sha256=sha(chrdata),segments=segments)
    assert info['source_bytes']<=65535 and info['procedures']<=64 and info['integer_names']+info['static_columns']<=128 and len(data)<=24576
    return dict(d=d,rom=rom,data=data,labs=labels,info=info)

def directory(product):
    data=product['data'];width=len(NAMES)*3;candidates=[]
    for i in range(len(data)-width):
        if data[i:i+width:3]==b'\x20'*len(NAMES) and data[i+width]==0x60:
            pcs=[int.from_bytes(data[j+1:j+3],'little') for j in range(i,i+width,3)]
            if len(set(pcs))==len(pcs) and all(BASE<=pc<BASE+i for pc in pcs):
                candidates.append(pcs)
    addr=product['labs']['nes_nmi_operand']-0x8000+16
    notify=int.from_bytes(product['rom'].read_bytes()[addr:addr+2],'little')
    pcs,=[v for v in candidates if v[NAMES.index('notify')]==notify]
    return dict(zip(NAMES,pcs,strict=True))

def layout(product,entry):
    labs=product['labs'];data=product['data']
    rom=product['rom'].read_bytes()
    word=lambda a:int.from_bytes(rom[16+a-0x8000:18+a-0x8000],'little')
    assert word(labs['nes_nmi_operand'])==entry['notify'] and word(0xfffa)==labs['nes_nmi_registered']
    sites=sorted({BASE+i+3 for i in range(len(data)-2) if data[i]==0x20 and int.from_bytes(data[i+1:i+3],'little') in entry.values()})
    return dict(entry=entry,returns=sites,depth=labs['rt_depth'],spbase=labs['rt_regs'],nmi=word(0xfffa),rti=labs['nes_nmi_unregistered']-1)

def oracle(mode):
    if mode not in ('peak','height','collision'): return g2.natural_oracle(mode)
    pad=129 if mode=='collision' else 128
    s=spawn(pad);before=[dict(pad=pad,state=s.copy())]
    if mode=='collision':
        s[20]=12345;s[22]=128
        actor(s,1,20,196,3,rem=8);actor(s,2,20,196,1,rem=8);actor(s,3,20,196,1,rem=8)
    elif mode=='height':
        shot(s,0,100,223,1)
    else:
        actor(s,0,251,180,1)
        s[25]=260;s[26]=1
        for i,x in enumerate((24,48,72,96,320,352,384,416)):shot(s,i,x,180,1)
    before.append(dict(pad=pad,before=s.copy(),state=s.copy()))
    if mode=='collision':
        old=s.copy();tick(s,pad);assert s[24]==29 and s[23]==2 and s[20]==12445
        before.append(dict(pad=pad,before=old,state=s.copy()))
    elif mode=='peak':
        old=s.copy();tick(s,128)
        assert s[1]==252 and [s[i] for i in range(16,20)]==[15]*4 and s[24]==0
        assert all(s[i+32]==old[i+32]+2 and s[i+40]==257 for i in range(8))
        before.append(dict(pad=128,before=old,state=s.copy()))
    return before

def observe(d,product,entry,mode,expected=None):
    d.mkdir(parents=True,exist_ok=True)
    L=layout(product,entry)
    states=oracle(mode)
    script=d/'observe.lua'
    script.write_text('\n'.join('local '+k+'='+g2.lua(v) for k,v in [('L',L),('mode',mode),('rows',g2.ROWS),('natural',states),('OWN',g2.OWN)])+'\n'+(HERE/'observe.lua').read_text())
    try:
        logs=run(Path(os.environ['MESEN_AGENT']).resolve(),product['rom'],script,FRAMES[mode] if not expected else 120,
          marker=g2.MARKER,screenshot=not expected,timeout=360)
    except RunFailure as e:
        if expected and e.kind=='verification' and re.search(expected,str(e)):
            return {'rejected':re.search(expected,str(e)).group(),'kind':e.kind}
        raise
    assert not expected, 'mutation accepted: '+str(expected)
    log=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    (d/'results.log').write_text(log+'\n')
    shutil.copyfile(logs/'screen.png',d/'screen.png')
    rows=[]
    for line in log.splitlines():
        if not line.startswith('ROW '):continue
        v=line[4:].split(',');assert len(v)==len(FIELDS)
        row={k:(w if k=='tag' else int(w)) for k,w in zip(FIELDS,v)}
        assert sum(row[k] for k in FIELDS[6:-1])==row['wall']
        rows.append(row)
    assert len(rows)==(1030 if mode=='fixture' else len(states)),(mode,len(rows))
    with (d/'publications.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
    return dict(publications=len(rows),observations=[t for t in log.splitlines() if t.startswith(('G3 ','STATE ','RESULT ','RESOURCE ','SAMPLE ','PIXEL ','INIT '))])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out',required=True,type=Path);p.add_argument('--cli',type=Path,default=ROOT/'target/debug/vtlxx6502')
    p.add_argument('--modes',nargs='+',choices=tuple(FRAMES),default=list(FRAMES))
    p.add_argument('--measure',action='store_true');p.add_argument('--negative',action='store_true')
    a=p.parse_args();cli=a.cli.resolve();out=a.out.resolve()
    info={'static':g2.static_checks(),'build':{},'runs':{},'mutations':{}}
    def product(mode,source=None):
        b=build(out/mode,cli,compose(mode) if source is None else source)
        info['build'][mode]=b['info']
        if a.measure and mode=='play':
            b['info']['compile_cycles']=g2.compile_cost(cli,b['d']/'integrated.vtl',b['rom'])
        dump(out/'results.json',info);return b
    meta=product('metadata');base=product('play')
    e=directory(meta)
    # Last production routine idle has a fixed busy poll + RTS. Thus the
    # reachable procedure bytes up through idle are unchanged by metadata.
    m=meta['data'];tail=e['idle']-BASE;end=m.index(b'\x60',tail)+1
    assert m[:end]==base['data'][:end] and end<=len(base['data'])
    normal={k:v for k,v in e.items() if k not in ('probe','delay')}
    for mode in a.modes:
        prod=base if mode in ('natural','journey') else product(mode)
        info['runs'][mode]=observe(out/('run-'+mode),prod,normal if prod is base else directory(prod),mode)
        dump(out/'results.json',info)
        print(mode,info['runs'][mode]['observations'][-2:],flush=True)
    if a.negative:
        changes=[
          ('moving-hud',':=$0237,16',':=$0237,KL+16','OAM shadow 55','peak'),
          ('shot-slot',':=$0234,231',':=$0230,231','OAM shadow 48','fixture'),
          ('stale','&=fresh,8 [ :=$0610,0 *=$0610,1,1 ]','&=fresh,8 [ *=$0610,1,1 :=$0610,0 ]','not fresh NMI','fixture'),
          ('swapped-digits',':=$0235,AL',':=$0235,EL','OAM shadow 53','collision'),
          ('wrong-priority','WL=EL&$10 %=WL','WL=EL&$10 %=WL==0','effect priority/data','collision'),
          ('terminal-retrigger','&=idle,8 [ *=$0610,2,1 ]','&=idle,8 [ :=$4006,64 *=$0610,2,1 ]','terminal DMA/APU/controller write','collision'),
          ('silent-write','WL=EL&$02 %=WL [ AL=$60 BL=$28 trigger=() #=() ]','WL=EL&$02 %=WL [ AL=$60 BL=$28 trigger=() #=() ] trigger=()','effect write count','natural')]
        for name,old,new,expect,mode in changes:
            src=compose('metadata' if mode=='natural' else mode)
            prod=product('mutant-'+name,unique(src,old,new))
            info['mutations'][name]=observe(out/('negative-'+name),prod,directory(prod),mode,expect)
            dump(out/'results.json',info)
if __name__=='__main__':main()
