"""Replay #1111 from the pinned #1107 artifacts (no old compiler or generator)."""
from pathlib import Path
import argparse
import difflib
import json
import os
import re
import subprocess as sp
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parent
ROOT = OLD.parents[1]
BASE = '680943644ab37748bee499849395cf50c9dae88c'
PRODUCT = '2fd6dc69d65581f6a7c0acaae8eff98e6dc92d43'
sys.dont_write_bytecode = True
sys.path.insert(0, str(OLD))
from nes_check import capture_link, lua, run
from inputs import sha

PINS = {'game.vtl': '85f4bcc9f744527841a119c32ae81b6cc2a0628ff113d629c155833717ff54ae',
        'tails.json': '10b455a71222e42e3e190172f119ec7b3f1b97441c49366f0e1df69418790c0a',
        'oracle.json': '361f705185039c0f90cdd09dc98f3f9b2061242b604da5dcc2118edb62a107e4'}

def dump(path, obj):
    path.write_text(json.dumps(obj, sort_keys=True, indent=1) + '\n')

def read_pin(name):
    data = (OLD/'evidence'/name).read_bytes()
    assert sha(data) == PINS[name], name
    return data

def chr_image():
    # tile 0 blank; tile 1 blue staggered bricks with bright mortar;
    # tile 2 a dark passage with a small single-colour floor speck.
    return bytes(16) + bytes.fromhex('FF 88 88 88 FF 22 22 22 FF 00 00 00 FF 00 00 00 '
                                     '00 00 00 10 00 00 00 00 00 00 00 00 00 00 00 00') + bytes(8192-48)

def compose(body, tail, physical):
    old_enable = '&=enable,8 [ :=$2000,128 ]'
    assert tail.count(old_enable) == 1
    t = tail.replace(old_enable, (HERE/'background.vtl').read_text().rstrip())
    # turn is the last procedure. Install the map before ANY old fixture setup.
    t, n = re.subn(r'(^&=turn \[ [^\n]+ \]\n)', r'\1bginit=()\n', t, flags=re.M)
    assert n == 1 and t.count('\nenable=()\n') == 1
    if physical:
        assert t.endswith('*=1 [ sample=() turn=P ]\n')
    else:
        t += 'bgidle=()\n'
    return body + t.encode('ascii'), t

def linked(cli, case, src, chrpath):
    rom = case/'game.nes'
    sp.run([cli, src, '--target','nes-nrom','--chr',chrpath,'--mirroring','horizontal',
            '--nmi','notify','--cycle-limit','100000000','-o',rom], check=True,
           env=capture_link(case), stdout=sp.DEVNULL)
    img = rom.read_bytes()
    assert len(img)==40976 and img[:8]==b'NES\x1a\x02\x01\x00\x00' and img[-8192:]==chr_image()
    prg = img[16:32784]
    byte = lambda a: prg[a-0x8000]
    def word(a): return byte(a) | byte(a+1)<<8
    labels={n:int(a,16) for a,n in re.findall(r'^al (\w+) \.(\S+)$',(case/'cross.lbl').read_text(),re.M)}
    seg=(case/'cross.map').read_text().split('Segment list:')[1].split('Exports list')[0]
    segments={k:[int(a,16),int(b,16),int(n,16)] for k,a,b,n in
              re.findall(r'^(\w+)\s+(\w+)\s+(\w+)\s+([0-9A-F]{6})\s+',seg,re.M)}
    nmi,reset,irq=[word(a) for a in (0xfffa,0xfffc,0xfffe)]
    assert [nmi,reset,irq]==[labels[n] for n in ('nes_nmi_registered','nes_reset','nes_irq')]
    assert labels['rt_depth']+1==labels['rt_stack_lo'] and labels['rt_depth']+17==labels['rt_stack_hi']
    assert 0x300<=labels['rt_storage']<=labels['rt_storage']+511<=segments['TARGET_BSS'][1]<0x610
    assert byte(labels['nes_driver_operand']-1)==byte(labels['nes_nmi_operand']-1)==0x20
    driver=word(labels['nes_driver_operand']); nb=word(labels['nes_nmi_operand'])
    rti=labels['nes_nmi_unregistered']-1
    assert nmi<=rti<irq and byte(rti)==0x40
    # Verify CLI packaging against its independently captured actual product link.
    ts=segments['TARGET_CODE'][0]; te=segments['TARGET_RODATA'][1]+1
    target=bytearray((case/'cross.bin').read_bytes()[-(te-ts):])
    for k,v in [('nes_driver_operand',driver),('nes_nmi_operand',nb)]:
        offset=labels[k]-ts; target[offset:offset+2]=v.to_bytes(2,'little')
    assert ts==0x8000 and target==prg[:te-ts]
    chunks=[]; pc=driver
    while byte(pc)==0x20:
        chunks.append(word(pc+1)); pc+=3
    names=re.findall(r'^\s*&=([a-z]+)(?:,8)?\s+\[', src.read_text(), re.M)
    assert byte(pc)==0x60 and len(names)==len(set(names))==len(chunks)-1
    assert all(byte(a)==0x60 for a in chunks[1:-1])
    t=chunks[0]
    for size in (224,256):
        assert byte(t)==0x4c and word(t+1)==t+3+size
        t=word(t+1)
    assert byte(t)==0x60
    entry=dict(zip(names,[t+1,*[a+1 for a in chunks[1:-1]]],strict=True))
    stop=dict(zip(names,chunks[1:],strict=True))
    def find(owner, needle):
        a,b=entry[owner],stop[owner]
        block=prg[a-0x8000:b-0x8000]
        assert block.count(needle)==1, (owner, needle.hex())
        return a+block.index(needle)
    def call(owner, child): return find(owner,b'\x20'+entry[child].to_bytes(2,'little'))
    # The wait loop is LDA abs; TAX; AND #1; BEQ start; TXA. CLR and
    # publish are outside this window. Derive both boundaries from actual code.
    waitcode=bytes.fromhex('AD 10 06 AA 29 01 F0 F8 8A')
    waitpc=find('sync',waitcode)
    assert entry['notify']==nb and chunks[0]==segments['ARENA'][0]
    head=dict(RESET=reset,DRIVER=driver,IRQ=irq,NMI=nmi,RTI=rti,entry=entry,stop=stop,
              storage=labels['rt_storage'],depth=labels['rt_depth'],gamecall=call('turn','game'),
              sections={k:call('game',k) for k in ('player','actors','sight','shots','contacts')},
              chooseReturn=call('step','choose')+3,waitPC=waitpc,waitEnd=waitpc+len(waitcode),
              delayStart=call('turn','done')+3,delayEnd=call('turn','sync'))
    sizes={k:stop[k]-a for k,a in entry.items()}
    usage=pc+1-chunks[0]
    return head, dict(entry=entry,stop=stop,segments=segments,sizes=sizes,arena_used=usage,
                      arena_free=segments['ARENA'][2]-usage,driver_bytes=pc+1-driver,static_bytes=480,
                      nmi=nmi,reset=reset,irq=irq,driver=driver,nmi_body=nb,
                      driver_operand=labels['nes_driver_operand'],nmi_operand=labels['nes_nmi_operand'],
                      storage=labels['rt_storage'],value_depth=labels['rt_depth'],
                      cross_bytes=(case/'cross.bin').stat().st_size,cross_sha=sha((case/'cross.bin').read_bytes()))

def main(out, only):
    assert __debug__, 'Do not run checks with python -O'
    out.mkdir(parents=True,exist_ok=False)
    # Fixed product tree; leave all previous experimental artifacts untouched.
    sp.run(['git','diff','--exit-code',PRODUCT,'--','.',':(exclude)experiments'],cwd=ROOT,check=True)
    sp.run(['git','diff','--exit-code',BASE,'--','.',':(exclude)'+str(HERE.relative_to(ROOT))],cwd=ROOT,check=True)
    body=read_pin('game.vtl'); tails=json.loads(read_pin('tails.json'))['nes']
    modes=json.loads(read_pin('oracle.json'))['nes']
    assert set(tails)==set(modes) and len(modes)==18 and sum(len(v['want']) for v in modes.values())==30
    maze=list(map(int,re.search(rb'\.MAZE := \[([^\]]+)\]',body)[1].split()))
    assert len(maze)==224 and maze.count(0)==131 and maze.count(1)==93
    chrpath=out/'maze.chr'; chrpath.write_bytes(chr_image())
    sp.run(['cargo','build','--workspace','--locked'],cwd=ROOT,check=True)
    cli=Path(os.environ.get('CARGO_TARGET_DIR',ROOT/'target')).resolve()/'debug/vtlxx6502'
    dump(out/'local-cli.json',{'sha256':sha(cli.read_bytes()),'rustc':sp.check_output(['rustc','--version'],text=True).strip()})
    proofs=out/'evidence';proofs.mkdir(); rows={}; times=[]; traces=[]
    for name,mode in modes.items():
        if only and name!=only: continue
        case=out/name;case.mkdir()
        data,tail=compose(body,tails[name],mode['physical'])
        src=case/'game.vtl';src.write_bytes(data)
        assert src.read_bytes()[:len(body)]==body
        (case/'tail.diff').write_text(''.join(difflib.unified_diff(tails[name].splitlines(True),tail.splitlines(True),
                                                        fromfile='1107.tail',tofile='1111.tail',n=0)))
        head,res=linked(cli,case,src,chrpath)
        head.update(want=mode['want'], physical=mode['physical'],delayed=mode['late'],
                    loadCheck=mode['key']=='load',synthetic=mode['key']=='death',maze=maze)
        script=case/'check.lua'
        script.write_text('\n'.join(f'{k}={lua(v)}' for k,v in head.items())+'\n'+
                          (OLD/'observe.lua').read_text()+'\n'+(HERE/'bg-check.lua').read_text())
        logs=run(os.environ['MESEN_AGENT'],case/'game.nes',script,150,screenshot=name=='cost',
                 marker='VTLXX_BG_COMPLETE', input_spec='0:right@1-149' if mode['physical'] else None,timeout=90)
        if name=='cost':
            (out/'screen.png').write_bytes((logs/'screen.png').read_bytes())
        log=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
        (case/'trace.txt').write_text(log+'\n')
        assert log.splitlines().count('VTLXX_MAZE_GAME_COMPLETE')==1
        lines=[l for l in log.splitlines() if l.startswith(('BG','SYNC ','HANDOFF ','CLEAR ','PAD ','NMI ','RTI ','synthetic ','JSR '))]
        assert sum(l.startswith('BGFRAME ') for l in lines)==len(mode['want'])
        rows[name]={'updates':len(mode['want']),'source':sha(data),'rom':sha((case/'game.nes').read_bytes()),
                    'tail_diff':sha((case/'tail.diff').read_bytes())}
        if name in ('cost','late','pad','boot','death'):
            traces+=['['+name+']',*lines]
        if name in ('cost','late','pad'):
            for line in lines:
                if line.startswith('BGFRAME '):
                    times.append({'mode':name,**{k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',line)}})
        if name=='cost':
            dump(proofs/'resources.json',res)
            (proofs/'cost-tail.diff').write_bytes((case/'tail.diff').read_bytes())
        print(name,len(mode['want']),'updates OK',flush=True)
    assert len(rows)==(1 if only else 18)
    dump(proofs/'roms.json',rows);dump(proofs/'timing.json',times)
    (proofs/'representative.log').write_text('\n'.join(traces)+'\n')
    print('Results:',proofs)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path,help='new scratch output directory')
    p.add_argument('--case',help='run just one named case for debugging')
    a=p.parse_args();main(a.output.resolve(),a.case)
