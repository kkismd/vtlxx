"""Resident image maps and the exact NES compile boundary. No runtime timeout
or limit is added to the product; each probe uses a fresh output name."""
import argparse
import hashlib
import json
import shutil
import re
import subprocess as sp
from pathlib import Path

def compile_stack(checkout, play, output, cycles):
    # The observer changes host code ONLY in a temporary workspace copy. It
    # reads emulated registers, never modifies guest memory/CPU or target ROM.
    w=output/'compiler-probe';w.mkdir()
    for f in ('Cargo.toml','Cargo.lock'):shutil.copyfile(checkout/f,w/f)
    shutil.copytree(checkout/'crates/vtlxx', w/'crates/vtlxx')
    src=w/'crates/vtlxx/src/bin/vtlxx6502_host/nes.rs';prefix,tail=src.read_text().split('fn compile_observed(',1)
    code,suffix=tail.split('#[cfg(test)]',1)
    for anchor,new in [('    let mut input = HostInput::memory(framed);','    let mut min_s = 255u8;'),
        ('        let pc = cpu.registers.program_counter;','        min_s=min_s.min(cpu.registers.stack_pointer.0);')]:
        assert code.count(anchor)==1
        code=code.replace(anchor,new+'\n'+anchor)
    hook='        } else if pc == image.metadata.halt {'
    assert code.count(hook)==1
    src.write_text(prefix+'fn compile_observed('+code.replace(hook,hook+'\n            eprintln!("OBS {} {}", min_s, cpu.cycles);')+'#[cfg(test)]'+suffix)
    sp.run(['cargo','build','--locked','--bin','vtlxx6502'],cwd=w,check=True)
    dest=w/'measured.nes'
    r=sp.run([w/'target/debug/vtlxx6502',play/'integrated.vtl','-o',dest],capture_output=True,check=True)
    m=re.fullmatch(rb'OBS (\d+) (\d+)\n',r.stderr)
    assert m and int(m[2])==cycles and dest.read_bytes()==(play/'integrated.nes').read_bytes(),r
    return int(m[1])

def resources(checkout, cli, play, output):
    output.mkdir(parents=True,exist_ok=False)
    asm=checkout/'crates/vtlxx/6502'
    sources=['target/sim65_cli.s','frontend/basic.s','frontend/source.s','compiler/session.s','compiler/arena.s',
             'compiler/emitter.s','compiler/owner.s','compiler/binding.s','target/zp_layout.s',
             'runtime/state.s','runtime/primitives.s','runtime/arithmetic.s']
    result={}
    for name in ('raw','sim6502'):
        raw=name=='raw';objects=[]
        for i,s in enumerate(sources+['target/'+('mos6502_adapter.s' if raw else 'sim65_adapter.s')]):
            o=output/f'{name}{i}.o'
            options=['-D','VTLXX_RAW'] if raw else ['-t','sim6502']
            sp.run(['ca65',*options,str(asm/s),'-o',str(o)],check=True)
            objects.append(str(o))
        options=['-C',str(asm/'target/mos6502.cfg'),'-D','VTLXX_LOAD=0x0200','-D','VTLXX_SERVICE=0xffef'] if raw else ['-t','sim6502']
        image=output/(name+'.bin');m=output/(name+'.map')
        sp.run(['ld65',*options,'-o',str(image),'-m',str(m),*objects,*([] if raw else ['sim6502.lib'])],check=True)
        seg=m.read_text().split('Segment list:')[1].split('Exports list')[0]
        result[name]=dict(bytes=image.stat().st_size,sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
            segments={k:int(c,16) for k,c in re.findall(r'^(\w+)\s+\w{6}\s+\w{6}\s+(\w{6})\s+',seg,re.M)})
    expect=(play/'integrated.nes').read_bytes()
    def fits(limit):
        dest=output/f'probe-{limit}.nes'
        r=sp.run([cli,play/'integrated.vtl','-o',dest,'--cycle-limit',str(limit)],capture_output=True,timeout=180)
        if not r.returncode:
            assert dest.read_bytes()==expect
            return True
        assert r.returncode==2 and b'cycle limit' in r.stderr and not dest.exists(),r
        return False
    lo,hi=1,1<<25
    assert not fits(lo) and fits(hi)
    while hi-lo>1:
        middle=(lo+hi)//2
        if fits(middle):hi=middle
        else:lo=middle
    result['nes_compile_cycles']=lo
    result['smallest_successful_limit']=hi
    result['nes_compile_min_s']=compile_stack(checkout,play,output,lo)
    (output/'resources.json').write_text(json.dumps(result,indent=1)+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ['checkout','cli','play','output']:p.add_argument(k,type=Path)
    a=p.parse_args();resources(*(v.resolve() for v in vars(a).values()))
