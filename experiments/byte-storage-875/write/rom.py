"""Inspect actual linked bytes, then run unit ROM from RESET in Mesen."""
import os,subprocess as sp
from verify import labels,segments,sha,capture_link,FIXTURES,run_nes
from pathlib import Path

def unit(cli,d,new):
    n=d/'nes';n.mkdir();src=n/'unit.vtl';rom=n/'unit.nes'
    specs=[('a','@L=0,$56'),('b','@H=255,AH'),('c','@L=BH,$92'),('q','@H=BL,AL')]
    source=' '.join('&='+name+(',8' if new and name in ('b','q') else '')+' [ '+body+' ]' for name,body in specs)
    source+=' @=0,$1234 @=255,$BE39 A=$AB78 B=$FF00 a=() b=() c=() q=() :=$0610,@L(0) :=$0611,@H(0) :=$0612,@L(255) :=$0613,@H(255) :=$0614,$5A'
    src.write_text(source)
    sp.run([cli,src,'--target','nes-nrom','--chr',FIXTURES/'fixtures/nes/formal.chr','--mirroring','horizontal','-o',rom],
           env=capture_link(n),check=True)
    m=labels(n/'cross.lbl');img=rom.read_bytes()
    def read(a,size):
        assert 0x8000<=a<=65536-size
        return img[16+a-32768:16+a-32768+size]
    def word(a):return int.from_bytes(read(a,2),'little')
    driver=word(m['nes_driver_operand']);p=m['rt_storage'];reg=m['rt_regs']
    lo,hi,_=segments(n/'cross.map')['TARGET_BSS']
    assert len(img)==40976 and img.startswith(b'NES\x1a') and lo<=p<=p+511<=hi<0x610
    assert word(0xfffc)==m['nes_reset']
    lines=[f'NES source={sha(src)} ROM={sha(rom)} reset={m["nes_reset"]:04x} driver={driver:04x} storage={p:04x}..{p+511:04x} regs={reg:02x}']
    expects=[bytes([169,86,141,p&255,p>>8]),bytes([165,reg+1,141,(p+511)&255,(p+511)>>8]),
             bytes([164,reg+3,169,146,153,p&255,p>>8]),bytes([164,reg+2,165,reg,153,p&255,(p+256)>>8])]
    for i,(name,body) in enumerate(specs):
        assert read(driver+3*i,1)==b'\x20'
        start=word(driver+3*i+1)+1;assert read(start-1,1)==b'\x60'
        # The next driver entry points immediately after the preceding owner.
        end=word(driver+3*(i+1)+1)
        code=read(start,end-start)
        assert code[-1]==96
        if new:assert code[:-1]==expects[i],(code,expects[i])
        lines.append(f'{body} NES owner={start:04x} bytes={code.hex()}')
    assert os.environ.get('MESEN_AGENT'),'unit execution requires pinned Mesen'
    lua=n/'unit.lua';lua.write_text(f'reset={m["nes_reset"]}; driver={driver}; halt={m["halt"]}; plane={p}\n'+(Path(__file__).with_name('unit.lua')).read_text())
    run_nes(os.environ['MESEN_AGENT'],rom,lua,12,marker='UNIT974',timeout=30)
    return lines+['Mesen v0.1.0: RESET/driver, 4 ordered byte outputs + marker, final split-plane values at normal halt']

