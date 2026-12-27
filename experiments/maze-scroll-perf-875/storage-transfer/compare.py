"""Compare all unmarked G3 instructions. Only JMP/JSR operands naming the
same relocated arena location are permitted to change in non-target sites."""
import json
import re
import sys
from pathlib import Path
from measure_transfers import c,g,kind

def artifacts(path):
    src=(path/'play/integrated.vtl').read_text()
    _,tokens=c.marked(src)
    def read(mode):
        d=path/mode
        rom=(d/'integrated.nes').read_bytes()
        return dict(data=rom[16+g.BASE-0x8000:16+32768-6].rstrip(b'\xff'),
             labs={k:int(v,16) for v,k in re.findall(r'^al (\w+) \.(\S+)$',(d/'cross.lbl').read_text(),re.M)})
    prod=read('play')
    positions=c.mapping(prod,read('map-only'),tokens)
    offsets=[(pc-g.BASE,proc,line,tok) for pc,proc,line,tok in positions]
    return prod['data'],offsets+[(len(prod['data']),'',0,'')]

def compare(old,new):
    c.OPS[0x50]=(2,'BVC')
    a,aa=artifacts(old);b,bb=artifacts(new)
    assert len(aa)==len(bb)
    assert a[:aa[0][0]]==b[:bb[0][0]]
    reloc={i:i for i in range(aa[0][0])}
    targets=identical=adjustments=0
    for i,((p,*site),(q,*ss)) in enumerate(zip(aa,bb,strict=True)):
        assert site==ss
        reloc[p]=q
        if i+1==len(aa):break
        if kind(site[-1]):
            targets+=1
        else:
            n=aa[i+1][0]-p
            assert n==bb[i+1][0]-q,site
            reloc.update((p+j,q+j) for j in range(n))
    for i,((p,*site),(q,*_)) in enumerate(zip(aa[:-1],bb[:-1],strict=True)):
        if kind(site[-1]):continue
        while p<aa[i+1][0]:
            op=a[p];n=c.width(op)
            if a[p:p+n]!=b[q:q+n]:
                assert b[q]==op and op in (0x20,0x4c),(site,hex(p),a[p:p+n].hex(),b[q:q+n].hex())
                dst=int.from_bytes(a[p+1:p+3],'little')-g.BASE
                assert int.from_bytes(b[q+1:q+3],'little')==g.BASE+reloc[dst]
                adjustments+=1
            else:identical+=1
            p+=n;q+=n
    assert targets==10
    print(json.dumps(dict(eligible=targets,identical_instructions=identical,relocated_jumps_calls=adjustments)))
if __name__=='__main__':
    compare(*map(Path,sys.argv[1:]))
