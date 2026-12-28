"""Check stack-affecting instructions and outgoing calls/exits in the changed
routines of the actual raw product, using a byte-identical debug-symbol link."""
import argparse
from collections import Counter
from pathlib import Path
import subprocess as sp

from py65.devices.mpu6502 import MPU
from py65.disassembler import Disassembler
from probe_order import linked


def audit(checkout,res,out):
    asm = checkout/'crates/vtlxx/6502'
    out.mkdir()
    objects = [res/f'raw{i}.o' for i in range(13)]
    for i,path in ((1,'frontend/basic.s'),(5,'compiler/emitter.s')):
        obj = out/f'raw{i}.o'
        sp.run(['ca65','-g','-D','VTLXX_RAW',asm/path,'-o',obj],check=True)
        objects[i] = obj
    img,syms = out/'raw.bin',out/'raw.lbl'
    sp.run(['ld65','-C',asm/'target/mos6502.cfg','-D','VTLXX_LOAD=0x0200',
            '-D','VTLXX_SERVICE=0xffef','-o',img,'-Ln',syms,*objects],check=True)
    data = img.read_bytes()
    assert data==(res/'raw.bin').read_bytes()
    labs = linked.labels(syms)
    cpu = MPU()
    cpu.memory[0x200:0x200+len(data)] = data
    dis = Disassembler(cpu)
    outcomes = {}
    for begin,end in [('signed_if','flush_if_left'),('cc_signed_branch','cc_jz_placeholder')]:
        pc = labs[begin]
        result = Counter()
        while pc<labs[end]:
            width,instruction = dis.instruction_at(pc)
            op = instruction.split()[0]
            if op in ('PHA','PHP','PLA','PLP','TSX','TXS','JSR','JMP'):
                if op in ('JSR','JMP'):
                    dest = cpu.memory[pc+1]+256*cpu.memory[pc+2]
                    if op=='JSR' or not labs[begin]<=dest<labs[end]:
                        names = sorted(k for k,v in labs.items() if v==dest and not k.startswith(('@','__')))
                        assert names,(pc,dest)
                        result[op+' '+names[0]] += 1
                else:
                    result[op] += 1
            pc += width
        assert pc==labs[end]
        outcomes[begin] = result
    return outcomes


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('old_checkout','new_checkout','old_resources','new_resources','directory'):
        p.add_argument(k,type=Path)
    bo,bn,ro,rn,d = map(Path.resolve,vars(p.parse_args()).values())
    d.mkdir()
    old,new = audit(bo,ro,d/'old'),audit(bn,rn,d/'new')
    assert old==new
    for routine,edges in new.items():
        print(routine,sorted(edges.items()))
