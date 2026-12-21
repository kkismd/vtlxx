"""Host lattice oracle and private sim65 post-halt observer, outside measured ROMs."""
import hashlib
import re
import subprocess as sp
from run_tile import HERE, SRC, change
from probes_const import PREFIX,CELLS,INIT,raw16,frame,invoke

MAP=HERE.parent/'maze-game-872/terrain/maze.txt'
def tables():
    s=SRC.read_text()
    return tuple(bytes(map(int,re.search(r'\.'+name+r'\s*:=\s*\[([^\]]+)\]',s)[1].split())) for name in ('XCOL','MAZE'))

def sweep():
    xs,maze=tables()
    rows=MAP.read_text().splitlines()
    assert len(xs)==256 and len(maze)==224 and len(rows)==14 and all(len(r)==16 and set(r)<=set('01') for r in rows)
    counts=[0,0]
    for x in range(256):
        assert xs[x]==x//16
        for y in range(224):
            u=(y&240)+xs[x]; v=(y&240)|xs[x]
            assert u==v==16*(y//16)+(x//16)
            oracle=int(rows[y//16][x//16]); assert maze[u]==maze[v]==oracle
            counts[oracle]+=1
    assert counts==[33536,23808]
    return [len(xs),len(maze),sum(counts),*counts]

def snapshot(d):
    # Input/compiler/runtime unchanged. Intercept the existing process exit,
    # after normal or fatal execution, to read state without VTL-level pops.
    q=d/'probes';q.mkdir(exist_ok=True)
    asm=(d/'tree/crates/vtlxx/6502/target/sim65_adapter.s').read_text()
    stop='halt:\n    jmp exit'
    assert asm.count(stop)==1
    dump="""
.importzp rt_depth,rt_stack,rt_regs
.import rt_storage
halt:
    pha
    lda rt_depth
    jsr serial_out
.repeat 32,I
    lda rt_stack+I
    jsr serial_out
.endrepeat
.repeat 52,I
    lda rt_regs+I
    jsr serial_out
.endrepeat
.repeat 2,J
    ldx #0
:   txa
    pha
    lda rt_storage+256*J,x
    jsr serial_out
    pla
    tax
    inx
    bne :-
.endrepeat
    pla
    jmp exit"""
    p=q/'observer.s';p.write_text(asm.replace(stop,dump))
    obj=q/'observer.o';img=q/'observer.prg'
    sp.run(['ca65','-t','sim6502',p,'-o',obj],check=True)
    sp.run(['ld65','-t','sim6502','-o',img,*[d/'sim'/f'correctness-{i}.o' for i in range(12)],obj,'sim6502.lib'],check=True)
    return img

def probe(d,v):
    img=snapshot(d)
    body=SRC.read_text(); body=body if v=='A' else change(body)
    unit=body[:body.index('  ]',body.index('&=tile ['))+3]+'\n'
    vals=[((i*59)&255)+256*((i*133+9)&255) for i in range(256)]
    backing=bytes(a&255 for a in vals)+bytes(a>>8 for a in vals)
    init=unit+INIT+' '+' '.join(f'@={i},${a:04X}' for i,a in enumerate(vals))
    rows=MAP.read_text().splitlines()
    cases=[(p,[x,y]) for p in (0,14) for x,y in ((0,0),(15,15),(16,16),(239,207),(240,208),(255,223),(16,223),(238,208),(15,207))]
    cases += [(p,[x,y]) for p in (0,14) for x,y in ((256,51),(65535,0x1234),(7,224),(255,255),(16,0x0110),(255,0xffdf),(239,0xffe0))]
    cases += [(0,[]),(0,[0x4567]),(15,[20,20]),(16,[20,20])]
    out=[]
    for p,args in cases:
        prefix=PREFIX[:p]; live=prefix.copy(); cells=CELLS.copy()
        call='tile='+(','.join(f'${x:04X}' for x in args) if args else '()')
        seed=' ~='+','.join(map(str,prefix)) if p else ''
        status=0
        for value in args:
            if len(live)==16:
                status=2;break
            live.append(value)
        if not status:
            if not live:status=1
            else:
                y=cells[21]=live.pop()
                if not live:status=1
                else:
                    x=cells[22]=live.pop()
                    if x>255:
                        status=7
                        if v=='A': live.append(y&240)
                        live.append(x)
                    else:
                        t=cells[19]=16*((y&255)//16)+x//16
                        if t>=224:status=7;live.append(t)
                        else:live.append(int(rows[(y&255)//16][x//16]))
        rc,buf=invoke(img,frame(init+seed+' '+call))
        assert rc==status and len(buf)==597,(v,p,args,rc,status,len(buf),buf[:16])
        want=bytes([len(live)])+raw16(live)+raw16(cells)+backing
        got=buf[:1+len(live)*2]+buf[33:]
        assert got==want,(v,p,args,got[:35].hex(),want[:35].hex(),buf[33:85].hex(),raw16(cells).hex())
        out.append([v,p,' '.join(f'{x:04x}' for x in args),status,' '.join(f'{x:04x}' for x in live),
                    *(f'{cells[k]:04x}' for k in (22,21,19)),hashlib.sha256(got).hexdigest()])
    return out
