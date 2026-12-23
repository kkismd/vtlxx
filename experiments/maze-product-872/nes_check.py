from pathlib import Path
import hashlib,json,os,re,shutil,subprocess,sys
from inputs import ROOT,HERE
sys.path.insert(0,str(ROOT/'crates/vtlxx/tests/common'))
from nes_runner import run

def capture_link(out):
    # Decorate the CLI's exact ld65 invocation with a map; keep its original
    # labels and binary. The wrapper does not change the link inputs.
    real = shutil.which("ld65")
    if real is None:
        raise RuntimeError("ld65 must be on PATH")
    wrappers = out / "bin"
    wrappers.mkdir()
    linker = wrappers / "ld65"
    linker.write_text(
        "#!/usr/bin/env python3\n"
        "from pathlib import Path\n"
        "import shutil, subprocess, sys\n"
        "args = sys.argv[1:]\n"
        f"directory = Path({str(out)!r})\n"
        f"status = subprocess.call([{real!r}, *args, '-m', str(directory/'cross.map')])\n"
        "if status == 0:\n"
        "    for flag, name in (('-Ln', 'cross.lbl'), ('-o', 'cross.bin')):\n"
        "        if flag in args: shutil.copyfile(args[args.index(flag)+1], directory/name)\n"
        "sys.exit(status)\n"
    )
    linker.chmod(0o755)
    return dict(os.environ, PATH=str(wrappers) + os.pathsep + os.environ["PATH"])


def build(cli,out,src):
    out.mkdir(parents=True)
    rom=out/'game.nes'
    chr=ROOT/'crates/vtlxx/tests/fixtures/nes/formal.chr'
    subprocess.run([cli,src,'--target','nes-nrom','--chr',chr,'--mirroring','horizontal',
                    '--nmi','notify','--cycle-limit','100000000','-o',rom],
                   check=True,env=capture_link(out),stdout=subprocess.DEVNULL)
    labels={n:int(a,16) for a,n in re.findall(r'^al (\w+) \.(\S+)$',(out/'cross.lbl').read_text(),re.M)}
    seg=(out/'cross.map').read_text().split('Segment list:')[1].split('Exports list')[0]
    end=int(re.search(r'^TARGET_BSS\s+\w+\s+(\w+)',seg,re.M)[1],16)
    assert 0x300<=labels['rt_storage']<=end<0x610<0x612<0x800
    img=rom.read_bytes(); assert len(img)==40976 and img[16+32768:]==chr.read_bytes()
    prg=img[16:16+32768]
    def byte(a): return prg[a-0x8000]
    def word(a): return byte(a)+256*byte(a+1)
    nmi,reset,irq=[word(i) for i in (0xfffa,0xfffc,0xfffe)]
    assert [nmi,reset,irq]==[labels[n] for n in ('nes_nmi_registered','nes_reset','nes_irq')]
    assert labels['rt_stack_lo']==labels['rt_depth']+1 and labels['rt_stack_hi']==labels['rt_depth']+17
    assert labels['rt_storage']+511<=end
    assert byte(labels['nes_driver_operand']-1)==byte(labels['nes_nmi_operand']-1)==0x20
    driver=word(labels['nes_driver_operand']); nb=word(labels['nes_nmi_operand'])
    # Bound the registered NMI by the next named handler in this link;
    # RTI is the final instruction. No fixed prologue, handler length or cycle count.
    rti=labels['nes_nmi_unregistered']-1
    assert nmi<=rti<irq and byte(rti)==0x40
    # Cross-check actual linker bytes against the packaged target with only its two operand patches.
    ts=int(re.search(r'^TARGET_CODE\s+(\w+)',seg,re.M)[1],16)
    te=int(re.search(r'^TARGET_RODATA\s+\w+\s+(\w+)',seg,re.M)[1],16)+1
    target=bytearray((out/'cross.bin').read_bytes()[-(te-ts):])
    for key,val in [('nes_driver_operand',driver),('nes_nmi_operand',nb)]:
        off=labels[key]-ts; target[off:off+2]=val.to_bytes(2,'little')
    assert ts==0x8000 and target==prg[:te-ts]
    # Generated driver calls the executable chunks in source order. Each
    # procedure follows the previous chunk's terminating RTS. The first
    # chunk jumps over the two embedded tables. Follow the jumps in the ROM.
    chunks=[]; i=driver
    while byte(i)==0x20:
        chunks.append(word(i+1)); i+=3
    assert byte(i)==0x60
    names=re.findall(r'^\s*&=([a-z]+)(?:,8)?\s+\[',src.read_text(),re.M)
    assert len(chunks)==len(names)+1 and all(byte(a)==0x60 for a in chunks[1:-1])
    t=chunks[0]
    for size in (224,256):
        assert byte(t)==0x4c and word(t+1)==t+3+size
        t=word(t+1)
    assert byte(t)==0x60
    entries=dict(zip(names,[t+1,*[a+1 for a in chunks[1:-1]]]))
    stops=dict(zip(names,chunks[1:]))
    assert entries['notify']==nb
    def call(owner,child):
        a,b=entries[owner],stops[owner]
        needle=bytes([0x20])+entries[child].to_bytes(2,'little')
        block=prg[a-0x8000:b-0x8000]
        assert block.count(needle)==1,(owner,child)
        return a+block.index(needle)
    sections={n:call('game',n) for n in ['player','actors','sight','shots','contacts']}
    gamecall=call('turn','game')
    meta=dict(sha=hashlib.sha256(img).hexdigest(),driver=driver,reset=reset,nmi=nmi,
              irq=irq,rti=rti,entries=entries,stops=stops,storage=labels['rt_storage'],
              valueDepth=labels['rt_depth'],sections=sections,gamecall=gamecall,
              arena=chunks[0],driverEnd=i+1,segments=seg,
              nmiOperand=labels['nes_nmi_operand'],driverOperand=labels['nes_driver_operand'])
    (out/'addresses.json').write_text(json.dumps(meta,indent=2)+'\n')
    return meta

def lua(x):
    if isinstance(x,bool): return 'true' if x else 'false'
    if isinstance(x,dict): return '{'+','.join(f'["{k}"]={lua(v)}' for k,v in x.items())+'}'
    if isinstance(x,list): return '{'+','.join(map(lua,x))+'}'
    return str(x)
def check(cli,out,src,mode):
    m=build(cli,out,src)
    key,physical,late=(mode[k] for k in ('key','physical','late'))
    img=(out/'game.nes').read_bytes()[16:32784]
    a,b=[m[k]['step'] for k in ['entries','stops']]
    dest=m['entries']['choose']
    jsr=b'\x20'+dest.to_bytes(2,'little')
    assert img[a-32768:b-32768].count(jsr)==1
    head=dict(RESET=m['reset'],DRIVER=m['driver'],IRQ=m['irq'],NMI=m['nmi'],RTI=m['rti'],
              entry=m['entries'],stop=m['stops'],storage=m['storage'],depth=m['valueDepth'],
              gamecall=m['gamecall'],sections=m['sections'],physical=physical,delayed=late,
              loadCheck=key=='load',synthetic=key=='death',chooseReturn=a+img[a-32768:b-32768].index(jsr)+3,
              want=mode['want'])
    script=out/'check.lua'
    script.write_text('\n'.join(f'{k}={lua(v)}' for k,v in head.items())+'\n'+(HERE/'observe.lua').read_text())
    logs=run(os.environ['MESEN_AGENT'],out/'game.nes',script,90,marker='VTLXX_MAZE_GAME_COMPLETE',
             input_spec='0:right@1-89' if physical else None,timeout=60)
    shutil.copyfile(logs/'stdout.jsonl',out/'stdout.jsonl')
    log=next(e['text'] for e in map(json.loads,(out/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    (out/'trace.txt').write_text(log+'\n')
    return m,log
