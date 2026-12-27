"""Extract both arithmetic statements from each product, run their actual
linked NMOS 6502 bytes, including old calls and returns (no outer RTS)."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp

from py65.devices.mpu6502 import MPU

BODY = '&=p [ Z=A+Z A=Z-A ]'


def labels(path):
    return {k:int(v,16) for v,k in re.findall(r'^al (\w+) \.(\S+)$',path.read_text(),re.M)}


def products(cli,res,play,d):
    d.mkdir()
    real=shutil.which('ld65')
    wrapper=d/'ld65'
    wrapper.write_text('#!/usr/bin/env python3\nimport sys,shutil,subprocess as s\na=sys.argv[1:]\n'+
        f'l={str(d/"actual.lbl")!r}\ns.run([{real!r},*a,*([] if "-Ln" in a else ["-Ln",l])],check=True)\n'+
        f'if "-Ln" in a: shutil.copyfile(a[a.index("-Ln")+1],l)\nshutil.copyfile(a[a.index("-o")+1],{str(d/"actual.bin")!r})\n')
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
        p=l['cc_arena']
        return compile_run(BODY+' '+' '.join('$=:($%04X)'%i for i in range(p,p+56)))
    raw(BODY)
    l=labels(d/'actual.lbl');body=dump(l,raw)
    yield 'raw',l,body,0x200,(d/'actual.bin').read_bytes()
    image=d/'sim.bin'
    sp.run([real,'-t','sim6502','-o',image,'-Ln',d/'sim.lbl',
            *(res/f'sim6502{i}.o' for i in range(13)),'sim6502.lib'],check=True)
    blob=image.read_bytes()
    assert blob==(res/'sim6502.bin').read_bytes() and blob[:5]==b'sim65'
    l=labels(d/'sim.lbl')
    yield 'sim6502',l,dump(l,sim),int.from_bytes(blob[8:10],'little'),blob[12:]
    src.write_text(BODY);rom=d/'probe.nes'
    sp.run([cli,src,'--target','nes-nrom','--chr',play/'maze.chr','-o',rom],env=env,check=True,stdout=sp.DEVNULL)
    l=labels(d/'actual.lbl');prg=rom.read_bytes()[16:32784]
    yield 'nes',l,prg[l['cc_arena']-0x8000:][:56],0x8000,prg


def evaluate(name,l,body,load,image,old):
    a=l['rt_regs'];z=a+50
    entry=l['cc_arena']
    def jsr(k): return b'\x20'+l[k].to_bytes(2,'little')
    def template(sub):
        left,right,dest=(z,a,a) if sub else (a,z,z)
        if old:
            def push(r): return bytes([0xa5,r,0xa6,r+1])+jsr('rt_push')
            return push(left)+push(right)+jsr('rt_sub' if sub else 'rt_add')+bytes([0xa2,(dest-a)//2])+jsr('rt_store_reg')
        op=0xe5 if sub else 0x65
        return bytes([0x38 if sub else 0x18,0xa5,left,op,right,0x85,dest,0xa5,left+1,op,right+1,0x85,dest+1])
    add,sub=template(False),template(True)
    i=body.index(add+sub+b'\x60'); start=entry+i
    def run(subtract, x,y,mutate=False):
        code=sub if subtract else add
        offset=start+(len(add) if subtract else 0)
        cpu=MPU(pc=offset);m=cpu.memory;m[load:load+len(image)]=image;m[entry:entry+len(body)]=body
        def write(r,val):m[r],m[r+1]=val&255,val>>8
        def read(r):return m[r]+256*m[r+1]
        write(a,x);write(z,y)
        end=offset+len(code)
        if mutate:  # Inject CLC between low store and high load; high byte must be wrong on carry/no-borrow.
            mutation=code[:7]+b'\x18'+code[7:]
            m[offset:offset+len(mutation)]=mutation;end+=1
        for _ in range(1000):
            if cpu.pc==end:break
            cpu.step()
        assert cpu.pc==end and cpu.sp==255 and m[l['rt_depth']]==0
        return read(a if subtract else z),cpu.processorCycles
    costs={}
    for k,minus,code in [('add',False,add),('sub',True,sub)]:
        measured=set()
        for x,y in [(1,255),(1,0xffff),(1,256),(1,0),(0x7fff,0x8000),(0xa17e,0x2581)]:
            result,cycles=run(minus,x,y)
            assert result==((y-x if minus else x+y)&65535),(name,k,x,y,result)
            measured.add(cycles)
        costs[k]=dict(code=code.hex(),cycles=sorted(measured))
    if not old:
        for minus,x,y in [(False,1,255),(True,1,257)]:
            v,_=run(minus,x,y,True)
            assert v != ((y-x if minus else x+y)&65535)
            costs['sub' if minus else 'add']['lost_carry_result']=v
    return dict(registers=a,entry=start,**costs)

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    for key in ('old_cli','new_cli','old_resources','new_resources','play','directory'):
        p.add_argument(key,type=Path)
    old,new,rb,rn,play,d=map(Path.resolve,vars(p.parse_args()).values())
    d.mkdir()
    result={}
    for mode,cli,res in [('baseline',old,rb),('candidate',new,rn)]:
        result[mode]={name:evaluate(name,l,body,load,image,mode=='baseline') for name,l,body,load,image in
                      products(cli,res,play,d/mode)}
    print(json.dumps(result,indent=1))
