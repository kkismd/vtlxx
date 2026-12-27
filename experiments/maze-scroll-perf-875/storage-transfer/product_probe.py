"""Run templates extracted from three product links. Raw/sim emit their own
compiled bytes; NES returns the final ROM. CPU: py65 1.2.0."""
import argparse, json, os, re, shutil
import subprocess as sp
from pathlib import Path
from py65.devices.mpu6502 import MPU

BODY='&=p [ A=@(AL) @=AH,A ]'
def labels(path):
    return {k:int(v,16) for v,k in re.findall(r'^al (\w+) \.(\S+)$',path.read_text(),re.M)}

def run(cli,res,play,d):
    d.mkdir()
    real=shutil.which('ld65')
    wrapper=d/'ld65'
    wrapper.write_text('#!/usr/bin/env python3\nimport subprocess as s,sys,shutil\na=sys.argv[1:]\n'+
        f'out={str(d/"link.lbl")!r}\ns.run([{real!r},*a,* ([] if "-Ln" in a else ["-Ln",out])],check=True)\nif "-Ln" in a:shutil.copyfile(a[a.index("-Ln")+1],out)\n' )
    wrapper.chmod(0o755)
    env=dict(os.environ,PATH=str(d)+os.pathsep+os.environ['PATH'])
    src=d/'probe.vtl'
    def raw(source):
        src.write_text(source)
        return sp.check_output([cli,src,'--seed','1'],env=env)
    def sim(source):
        b=source.encode()
        return sp.check_output(['sim65',res/'sim6502.bin'],input=len(b).to_bytes(2,'little')+b)
    def dump(l,compile_run):
        a=l['cc_arena']
        return compile_run(BODY+' '+' '.join('$=:($%04X)'%i for i in range(a,a+48)))
    result={}
    for name in ('raw','sim6502','nes'):
        if name=='raw':
            raw(BODY);l=labels(d/'link.lbl');data=dump(l,raw)
        elif name=='sim6502':
            image=d/'sim6502.bin'
            sp.run([real,'-t','sim6502','-o',image,'-Ln',d/'sim.lbl',
                *(res/f'sim6502{i}.o' for i in range(13)),'sim6502.lib'],check=True)
            assert image.read_bytes()==(res/'sim6502.bin').read_bytes()
            l=labels(d/'sim.lbl');data=dump(l,sim)
        else:
            src.write_text(BODY)
            rom=d/'probe.nes'
            sp.run([cli,src,'--target','nes-nrom','--chr',play/'maze.chr','-o',rom],env=env,check=True,stdout=sp.DEVNULL)
            l=labels(d/'link.lbl');data=rom.read_bytes()[16+l['cc_arena']-0x8000:][:48]
        r,s=l['rt_regs'],l['rt_storage']
        lo=s.to_bytes(2,'little');hi=(s+256).to_bytes(2,'little')
        read=bytes([0xa4,r,0xb9,*lo,0x85,r,0xb9,*hi,0x85,r+1])
        write=bytes([0xa4,r+1,0xa5,r,0x99,*lo,0xa5,r+1,0x99,*hi])
        off=data.index(read+write+b'\x60')
        read,write=data[off:off+12],data[off+12:off+24]
        def execute(code,idx,writing=False):
            cpu=MPU(pc=0x4000);m=cpu.memory
            m[0x4000:0x4000+len(code)]=code
            m[r],m[r+1]=(126,idx) if writing else (idx,0xab)
            for i in range(256):
                m[s+i]=126;m[s+256+i]=77
            m[s+256+idx]=1
            while cpu.pc<0x4000+len(code):cpu.step()
            assert cpu.pc==0x4000+len(code)
            return cpu.processorCycles,(m[r],m[r+1]),(m[s+idx],m[s+256+idx])
        costs={}
        for idx in (0,2,255):
            rc,cell,_=execute(read,idx);wc,_,value=execute(write,idx,True)
            assert cell==(126,1) and value==(126,idx)
            assert rc==17+2*int((s&255)+idx>255) and wc==19
            costs[str(idx)]=[rc,wc]
        assert execute(read[:7]+read[:2]+read[7:],2)[1]==(126,77)
        assert execute(read[:9]+read[4:5]+read[10:],2)[1]==(126,126)
        result[name]=dict(storage=s,registers=r,entry=l['cc_arena']+off,
            read=read.hex(),write=write.hex(),cycles=costs)
    print(json.dumps(result,indent=1))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('cli','resource','play','directory'):p.add_argument(k,type=Path)
    run(*(x.resolve() for x in vars(p.parse_args()).values()))
