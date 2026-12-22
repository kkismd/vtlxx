"""Run existing independent frontend/game oracles with only a private RAM decoder changed."""
import subprocess as sp
from unittest.mock import patch
from contextlib import ExitStack
from run_split import prev
import static_checks as static, seed_checks as seed, inline_checks as inline
import result_checks as result
from probes_const import invoke

def canonical(raw):
    assert len(raw)>=33
    return raw[:1]+bytes(x for pair in zip(raw[1:17],raw[17:33],strict=True) for x in pair)+raw[33:]

def private(d,v):
    # Only the raw snapshot fixture emits a 32-byte physical stack area.
    # Never rearrange bytes from a normal user-visible stream/output.
    class Adapter:
        def __init__(self,probe_names):self.names=probe_names
        def __call__(self,image,request=b''):
            rc,b=invoke(image,request)
            if v=='B' and image.name in self.names and b:b=canonical(b)
            return rc,b
    with ExitStack() as stack:
        for mod,names in [(static,{'snapshot.prg'}),(seed,{'snapshot.prg'}),(inline,{'observer.prg'}),(result,{'observer.prg'})]:
            stack.enter_context(patch.object(mod,'invoke',Adapter(names)))
        game=inline.probe(d,'B')
        assert len(game)==64
        indices,syntax=static.exercise(d,'inline')
        seeds,seed_syntax=seed.exercise(d)
    tails=seed.tails(d)
    return game,indices,syntax,seeds,seed_syntax,tails

def index_code(m,length,base,split):
    if not split or not 1<=length<=256:
        return static.expected(m,length,base,True)
    zp=m['zp_phase'];word=lambda k:k.to_bytes(2,'little')
    j=lambda s:b'\x4c'+word(m[s])
    return (bytes([0xa6,zp,0xd0,3])+j('rt_underflow')+
            bytes([0xca,0xb5,zp+17,0xf0,3])+j('rt_static_bounds')+bytes([0xb4,zp+1])+
            (bytes([0xc0,length,0x90,3])+j('rt_static_bounds') if length<256 else b'')+
            b'\xb9'+word(base)+bytes([0x95,zp+1]))

def index_tails(d,v):
    rows=[];q=d/'probes';q.mkdir(exist_ok=True)
    source=(static.HERE/'backend.s').read_text()
    # Use layout-specific private initializer, separate from expected machine code.
    if v=='B':
        assert source.count('sta rt_stack+1\n')==1
        source=source.replace('sta rt_stack+1\n','sta rt_stack+16\n')
    asm=q/'index-backend.s';asm.write_text(source)
    for length in (0,1,224,256,257):
        n=(29 if v=='B' else 32) if 0<length<256 else (22 if v=='B' else 25) if length==256 else 19
        for active,left,run,depth,ix in [
            (1,n-1,0,0,0),(1,n,0,0,0),(0,n+1,0,0,0),
            *[(1,n+1,1,depth,ix) for depth,ix in [(0,0),(1,0),(1,max(0,length-1)),(1,length),(1,0x101),(1,0xffff)]]]:
            cfg=dict(LEN=length,LEFT=left,ACTIVE=active,RUN=run,DEPTH=depth,IX=ix,BASE_OFF=0x4023)
            exe=q/'index-tail';obj=q/'index-tail.o';lbl=q/'index-tail.lbl'
            sp.run(['ca65','-t','sim6502',*[a for k,val in cfg.items() for a in ('-D',f'{k}={val}')],asm,'-o',obj],check=True)
            sp.run(['ld65','-t','sim6502','-Ln',lbl,'-o',exe,obj,*[d/'sim'/f'correctness-{i}.o' for i in range(1,13)],'sim6502.lib'],check=True)
            m=prev.labels(lbl);pat=index_code(m,length,m['cc_arena']+0x4023,v=='B')
            assert len(pat)==n
            why=3 if not active else int(left<n+1)
            expected=bytearray([0xed]*40)
            if active and left>=n:
                expected[40-left:40-left+n]=pat
                if left>n:expected[-1]=0x60
            status=132 if why else 1 if not depth else 7 if ix>=length else 0
            want=bytes([why,int(not why)])+expected+(b'\x5a' if run and status==0 else b'')
            assert invoke(exe)==(status,want),(cfg,invoke(exe),status,want)
            rows.append((v,length,active,left,run,depth,ix,status,why,int(not why),pat.hex()))
    return rows
