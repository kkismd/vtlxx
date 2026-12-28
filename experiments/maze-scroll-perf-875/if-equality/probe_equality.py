"""Run bytes obtained from each of the three official links. Rebase only the
candidate fixture's false address in extra page-edge checks, never a G3 ROM."""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from py65.devices.mpu6502 import MPU
from measure_equality import HERE, expected, operands

sys.path.insert(0,str(HERE.parent/'if-order'))
from probe_order import linked


def exercise(labs, arena, load, image, token, old):
    left, op, rhs = operands(token)
    reg = lambda c: labs['rt_regs'] + 2*(ord(c)-65)
    eq = op == '=='
    imm = rhs.isdecimal()
    prefix = expected(token,labs,0,old)[:-2]
    pc0 = labs['cc_arena'] + arena.index(prefix)
    size = len(prefix)+2
    seq = expected(token,labs,pc0+size+4,old)
    pos=pc0-labs['cc_arena']
    assert arena[pos:pos+size+5] == seq + bytes([0xa9,1,0x85,reg('C'),0x60])
    pristine = MPU().memory
    pristine[load:load+len(image)]=image
    pristine[labs['cc_arena']:labs['cc_arena']+len(arena)]=arena
    misses=Counter()
    cycles=defaultdict(set)
    pages=Counter()
    for pc in ([pc0] if old else [pc0,0x40f3,0x40f4,0x4100]):
        # Capture actual product placement separately from deliberate page edges.
        for x in (0,1,0xfe,0xff,0x100,0x101,511,766,767,0x7fff,0x8000,0xff00,0xffff):
            for y in ([int(rhs)] if imm else (0,1,255,256,511,766,767,0x7fff,0x8000,0xff00,0xffff)):
                lo_diff=(x&255)!=(y&255)
                hi_diff=x>>8!=y>>8
                true=(x==y)==eq
                path='low_mismatch' if lo_diff else ('high_mismatch' if hi_diff else 'equal')
                for fault in (['none'] if old or pc!=pc0 else ['none','ignore_low','ignore_high','invert_high']):
                    code=bytearray(seq)
                    body,dest=pc+size,pc+size+4
                    code[-2:]=dest.to_bytes(2,'little')
                    if fault=='ignore_low':
                        code[5]=0  # low mismatch also continues to high compare
                    elif fault=='ignore_high':
                        code[7],code[9]=code[1],code[3]
                    elif fault=='invert_high':
                        code[10]^=0x20
                    cpu=MPU(memory=pristine.copy(),pc=pc)
                    m=cpu.memory
                    m[pc:body]=code
                    for r,v in ([(left,x)] if imm else [(left,x),(rhs,y)]):
                        i=reg(r)
                        m[i:i+2]=v.to_bytes(2,'little')
                    for _ in range(1000):
                        if cpu.pc in (body,dest):
                            break
                        cpu.step()
                    assert cpu.pc in (body,dest) and cpu.sp==255 and m[labs['rt_depth']]==0
                    right_result=(cpu.pc==body)==true
                    if fault!='none':
                        misses[fault]+=not right_result
                        continue
                    assert right_result,(token,pc,x,y)
                    if pc==pc0:
                        cycles[path].add(cpu.processorCycles)
                    if old:
                        continue
                    cross=(lo_diff and (pc+6)//256 != (pc+(12 if eq else 15))//256)
                    high_cross=(not lo_diff and true and (pc+12)//256!=(pc+15)//256)
                    if cross or high_cross:
                        pages['low' if cross else 'high']+=1
                    base=((11,17,15) if eq else (8,15,17))[0 if lo_diff else (1 if hi_diff else 2)]
                    assert cpu.processorCycles==base+(not imm)*(1 if lo_diff else 2)+cross+high_cross
    if not old:
        assert len(misses)==3 and all(misses.values()) and set(pages)=={'low','high'}
    return dict(pc=pc0,code=seq.hex(),cycles={k:sorted(v) for k,v in cycles.items()},
                page_crossing_cases=dict(pages),mutation_disagreements=dict(misses))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('old_cli','new_cli','old_resources','new_resources','play','directory'):
        p.add_argument(k,type=Path)
    old,new,rb,rn,play,d=map(Path.resolve,vars(p.parse_args()).values())
    d.mkdir()
    result={}
    for key,cli,res in [('baseline',old,rb),('candidate',new,rn)]:
        group=result[key]={}
        for i,t in enumerate(('%=A==Z','%=Z!=A','%=X==767','%=X!=767')):
            linked.BODY='&=p [ '+t+' [ CL=1 ] ]'
            group[t]={name:exercise(labs,arena,load,image,t,key=='baseline')
                      for name,labs,arena,load,image in linked.products(cli,res,play,d/(key+str(i)))}
    print(json.dumps(result,indent=1))
