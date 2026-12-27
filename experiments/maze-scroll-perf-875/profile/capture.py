"""Capture four primary G3 ticks and two coverage witnesses. All generated files live outside the checkout."""
import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
G3 = ROOT/'experiments/maze-scroll-1156/integrated'
sys.dont_write_bytecode = True
sys.path.insert(0, str(G3))
import verify as g

EXPECTED = '0a79ca19ed139fed1446994c0f3cf03f2d0422573419698f3698452beca793b5'
TICKS = {'journey': [193, 229, 360, 32, 195], 'peak': [2]}

def marked(src):
    """Never executed. A disjoint 4-byte store delimits each source token.
    Check the ENTIRE generated program after erasing these stores and undoing
    address relocation. A mismatch fails closed rather than approximating PCs.
    """
    lines, sites = [], []
    proc, depth = None, 0
    for no, line in enumerate(src.splitlines(), 1):
        code, sep, comment = line.partition(';')
        def tok(m):
            nonlocal proc, depth
            s=m[0]
            if s.startswith('&='):
                assert not proc and not depth
                proc=s[2:].split(',')[0]
            elif proc:
                if s == '[':
                    depth+=1
                else:
                    assert depth, s
                    owner=proc
                    if s==']':
                        depth-=1
                        if not depth:
                            proc=None
                    # Inserting before a label does not label the new store.
                    sites.append([owner,no,s])
                    return 'XL=231 '+s
            return s
        lines.append(re.sub(r'\S+',tok,code)+sep+comment)
    assert proc is None
    return '\n'.join(lines)+'\n', sites

def mapping(base, marked_product, sites):
    # Both normal and fixed bodies emit LDA #231; STA XL.
    mark=bytes([0xa9,231,0x85,base['labs']['rt_regs']+2*23])
    orig=base['data']; reg=marked_product['data']
    assert mark not in orig and reg.count(mark)==len(sites),(reg.count(mark),len(sites))
    parts=reg.split(mark); cut=len(parts[0]); delta=0
    redirect={}; positions=[]
    for site,part in zip(sites,parts[1:]):
        positions.append([g.BASE+cut,*site])
        for j in range(4):redirect[g.BASE+cut+delta+j]=g.BASE+cut
        delta+=4
        for j in range(len(part)):redirect[g.BASE+cut+delta+j]=g.BASE+cut+j
        cut+=len(part)
    stripped=b''.join(parts)
    assert len(stripped)==len(orig),(len(stripped),len(orig))
    # Three static arrays precede the first procedure. From its entry onward,
    # all bytes are generated instructions (no disassembling static data).
    assert stripped[:len(parts[0])]==orig[:len(parts[0])]
    i=len(parts[0])
    while i<len(orig):
        op=orig[i]; n=width(op)
        a,b=orig[i:i+n],stripped[i:i+n]
        if a!=b:
            assert op in (0x20,0x4c) and b[0]==op,(hex(g.BASE+i),a.hex(),b.hex())
            dst=int.from_bytes(b[1:],'little')
            assert redirect.get(dst,dst)==int.from_bytes(a[1:],'little'),(hex(i+g.BASE),a.hex(),b.hex())
        i+=n
    assert i==len(orig)
    return positions

# Only opcodes emitted in G3's executable arena. No generic CPU decoder.
GROUPS = {
  1:'0A:ASL 18:CLC 2A:ROL 38:SEC 4A:LSR 60:RTS 6A:ROR 88:DEY 8A:TXA 98:TYA A8:TAY AA:TAX CA:DEX E8:INX',
  2:'05:ORA 09:ORA 10:BPL 25:AND 29:AND 30:BMI 45:EOR 49:EOR 65:ADC 69:ADC 84:STY 85:STA 86:STX 90:BCC A0:LDY A2:LDX A4:LDY A5:LDA A6:LDX A9:LDA B0:BCS B5:LDA C0:CPY C5:CMP C6:DEC C9:CMP D0:BNE E0:CPX E5:SBC E6:INC E9:SBC F0:BEQ 95:STA 75:ADC F5:SBC 16:ASL 36:ROL 56:LSR 76:ROR',
  3:'20:JSR 4C:JMP 6D:ADC 8D:STA 99:STA 9D:STA AC:LDY AD:LDA AE:LDX B9:LDA BD:LDA ED:SBC',
}
OPS={int(t[:2],16):(n,t[3:]) for n,v in GROUPS.items() for t in v.split()}
def width(op):return OPS[op][0]

def write_json(p,obj):
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=1)+'\n')

def prepare(out,cli):
    play=g.compose('play')
    assert g.sha(play.encode())=='667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b'
    def build(name,src):return g.build(out/name,cli,src)
    normal=build('play',play);assert normal['info']['rom_sha256']==EXPECTED
    meta=build('metadata',g.compose('metadata')); peak=build('peak',g.compose('peak'))
    entries=g.directory(meta); idle=entries['idle']-g.BASE
    # Do not search for an RTS-valued immediate inside the wait loop.
    wait=bytes.fromhex('ad1006aa2902f0f88a60')
    end=idle+len(wait)
    assert meta['data'][idle:end]==wait
    assert normal['data'][:end]==meta['data'][:end]==peak['data'][:end]
    assert all(g.directory(peak)[k]==v for k,v in entries.items())
    src,sites=marked(play); other=build('map-only',src)
    sites=mapping(normal,other,sites)
    write_json(out/'map.json',sites)
    return normal,peak,entries,sites

def observe(out,prod,entries,sites,mode):
    L=g.layout(prod,entries)
    hitx,=[a for a,proc,line,s in sites if proc=='hit' and s=='WL=LL+.ACTOR_X']
    script=(G3/'observe.lua').read_text()
    ext=(HERE/'capture.lua').read_text()
    def sub(s,old,new):
        assert s.count(old)==1, old
        return s.replace(old,new)
    script=sub(script,'local records={}',ext+'\nlocal records={}')
    script=sub(script,'origin=cyc();last=origin;', 'origin=cyc();profStart(tag,origin);last=origin;')
    script=sub(script,"local t=cyc();switch('driver',t)","local t=cyc();profFinish(t);switch('driver',t)")
    script=sub(script,"emu.log('VTLXX_RENDER_COMPLETE')","profLog();emu.log('VTLXX_RENDER_COMPLETE')")
    states=g.oracle(mode)
    env=dict(L=L,mode=mode,rows=g.g2.ROWS,natural=states,OWN=g.g2.OWN,
             selected={'tick'+str(n):True for n in TICKS[mode]},hitX=hitx)
    d=out/('capture-'+mode);d.mkdir()
    lua=d/'observe.lua'
    lua.write_text('\n'.join('local '+k+'='+g.g2.lua(v) for k,v in env.items())+'\n'+script)
    logs=g.run(Path(os.environ['MESEN_AGENT']).resolve(),prod['rom'],lua,g.FRAMES[mode],marker=g.g2.MARKER,timeout=600)
    log=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    (d/'trace.txt').write_text(log)
    saved=list(csv.DictReader((G3/'evidence'/f'{mode}.csv').open()))
    rows=[s[4:].split(',') for s in log.splitlines() if s.startswith('ROW ')]
    assert rows==[[row[f] for f in g.FIELDS] for row in saved], 'actual G3 publication mismatch'
    print(mode,len(rows),'publications match',flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',required=True,type=Path)
    p.add_argument('--cli',type=Path,default=ROOT/'target/debug/vtlxx6502')
    a=p.parse_args();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    normal,peak,e,sites=prepare(out,a.cli.resolve())
    for mode in ('peak','journey'):
        prod=normal if mode=='journey' else peak
        entries={k:v for k,v in e.items() if prod is peak or k not in ('probe','delay')}
        observe(out,prod,entries,sites,mode)
if __name__=='__main__':main()
