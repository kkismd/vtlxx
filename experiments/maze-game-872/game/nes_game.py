"""Emit normal/physical or deterministic formal NES ROM and preserve actual link."""
import hashlib,json,re,subprocess
from build_game import game,setup,HERE
from game_cases import CASES
from nes import capture_link,FIXTURES
def nes_source(key,physical=False,late=False):
    initial,steps=CASES['load' if key=='boot' else key]
    delay='I=0 *=I<400 [ I=I+1 ]' if late else ''
    turn='&=turn [ begin=() game=() done=() '+delay+' sync=() ]\n'
    body=('*=1 [ sample=() turn=P ]' if physical else
          '\n'.join(f'turn={pad}' for pad,*_ in steps))
    before=('resolve=1,1\n:=$0612,$5A\n' if key=='death' else '')
    init='restart=()\n' if key=='boot' else setup(*initial)
    return (game()+(HERE/'nes.vtl').read_text()+'\n'+turn+
            before+init+'enable=()\n'+body+'\n')
def build(cli,out,key,physical=False,late=False):
    out.mkdir(parents=True)
    src=out/'game.vtl'; rom=out/'game.nes'
    src.write_text(nes_source(key,physical,late))
    chr=FIXTURES/'fixtures/nes/formal.chr'
    subprocess.run([cli,src,'--target','nes-nrom','--chr',chr,'--mirroring','horizontal',
                    '--nmi','notify','--cycle-limit','100000000','-o',rom],
                   check=True,env=capture_link(out))
    labels={n:int(a,16) for a,n in re.findall(r'^al (\w+) \.(\S+)$',(out/'cross.lbl').read_text(),re.M)}
    seg=(out/'cross.map').read_text().split('Segment list:')[1].split('Exports list')[0]
    end=int(re.search(r'^TARGET_BSS\s+\w+\s+(\w+)',seg,re.M)[1],16)
    assert 0x300<=labels['rt_rng_state']-512<=end<0x610<0x612<0x800
    img=rom.read_bytes(); assert len(img)==40976 and img[16+32768:]==chr.read_bytes()
    prg=img[16:16+32768]
    def byte(a): return prg[a-0x8000]
    def word(a): return byte(a)+256*byte(a+1)
    nmi,reset,irq=[word(i) for i in (0xfffa,0xfffc,0xfffe)]
    assert [nmi,reset,irq]==[labels[n] for n in ('nes_nmi_registered','nes_reset','nes_irq')]
    assert byte(labels['nes_driver_operand']-1)==byte(labels['nes_nmi_operand']-1)==0x20
    driver=word(labels['nes_driver_operand']); nb=word(labels['nes_nmi_operand'])
    assert prg[nb-0x8000:nb-0x8000+6]==bytes.fromhex('a9018d100660')
    assert prg[nmi-0x8000:nmi-0x8000+6]==bytes.fromhex('488a48984820')
    rti=nmi+13; assert byte(rti)==0x40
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
    assert prg[entries['sync']-0x8000:stops['sync']-0x8000]==bytes.fromhex(
        'a9008d1006ad1006aa2901f0f88aa9c38d110660')
    def call(owner,child):
        a,b=entries[owner],stops[owner]
        needle=bytes([0x20])+entries[child].to_bytes(2,'little')
        block=prg[a-0x8000:b-0x8000]
        assert block.count(needle)==1,(owner,child)
        return a+block.index(needle)
    sections={n:call('game',n) for n in ['player','actors','sight','shots','contacts']}
    gamecall=call('turn','game')
    meta=dict(sha=hashlib.sha256(img).hexdigest(),driver=driver,reset=reset,nmi=nmi,
              irq=irq,rti=rti,entries=entries,stops=stops,storage=labels['rt_rng_state']-512,
              valueDepth=labels['rt_depth'],sections=sections,gamecall=gamecall,
              arena=chunks[0],driverEnd=i+1,segments=seg,
              nmiOperand=labels['nes_nmi_operand'],driverOperand=labels['nes_driver_operand'])
    (out/'addresses.json').write_text(json.dumps(meta,indent=2)+'\n')
    return meta
