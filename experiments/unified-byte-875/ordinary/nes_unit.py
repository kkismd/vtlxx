"""Cross-compile actual ROMs and observe CPU-side accesses; no bus override."""
import json,os,re,subprocess,sys
from hashlib import sha256
from pathlib import Path
from native import labels
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'experiments/maze-game-872/terrain'))
from nes import capture_link,run,FIXTURES

def unit(cli,out,variant):
    common='A=$12FF AL=AL+1 B=AH :=$0612,AL :=$0613,B :=$0614,$5A'
    # Two identical RHSs, in ordinary and fixed owners. The wrong read
    # count/order can give the same final sum, so also observe the bus reads.
    shared='ZH=:($0610,BL)+:($0610)+:($0610)'
    raw=(f'&=one [ {shared} ] &=two,8 [ {shared} ] '
         'B=$4501 Z=$2345 :=$0610,3 :=$0611,$FC '
         ':=$0615,1 one=() :=$0615,2 Z=$7845 two=() :=$0615,3 :=$0614,$5A')
    logs=[]
    for name,s in [('common',common)]+([('raw',raw)] if variant=='C1' else []):
        d=out/name; d.mkdir()
        src=d/'unit.vtl'; rom=d/'unit.nes'; lua=d/'check.lua'; src.write_text(s)
        subprocess.run([cli,src,'--target','nes-nrom','--chr',FIXTURES/'fixtures/nes/formal.chr',
                        '--mirroring','horizontal','-o',rom],check=True,env=capture_link(d))
        m=labels(d/'cross.lbl'); img=rom.read_bytes(); assert len(img)==40976
        prg=img[16:32784]
        def word(a): return int.from_bytes(prg[a-32768:a-32768+2],'little')
        reset=word(0xfffc); driver=word(m['nes_driver_operand'])
        assert reset==m['nes_reset']
        end=re.search(r'^TARGET_BSS\s+\w+\s+(\w+)',(d/'cross.map').read_text(),re.M)
        assert end and int(end[1],16)<0x610
        prefix=f'reset={reset}; driver={driver}; reg={m["rt_regs"]}; depth={m["rt_depth"]}; raw={str(name=="raw").lower()}\n'
        lua.write_text(prefix+(HERE/'unit.lua').read_text())
        run(os.environ['MESEN_AGENT'],rom,lua,20,marker='UNIT963',timeout=35)
        logs.append(f'{name}: ROM {sha256(img).hexdigest()} RESET={reset:04x} driver={driver:04x} '
                    +('result 1200,0012 writes 00,12,5a' if name=='common' else 'reads 611,610,610 twice; Z=0245, B=4501; marker 5a'))
        if name=='raw':
            # Each owner follows the RTS of the preceding empty chunk.
            a=word(driver+1)+1; b=word(driver+4)+1
            want=bytes([0xa4,m['rt_regs']+2,0xb9,0x10,0x06,0x18,0x6d,0x10,0x06,
                        0x18,0x6d,0x10,0x06,0x85,m['rt_regs']+51,0x60])
            assert prg[a-32768:a-32768+len(want)]==prg[b-32768:b-32768+len(want)]==want
            logs.append(f'ordinary {a:04x} / fixed {b:04x} identical generated code: '+want.hex(' '))
    return logs
