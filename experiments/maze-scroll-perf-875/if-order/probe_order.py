"""Read and execute actual compiler-generated branches from three product links."""
import argparse
import importlib.util
import json
from pathlib import Path

from py65.devices.mpu6502 import MPU
from measure_order import HERE, expected, operands

spec = importlib.util.spec_from_file_location("linked_products", HERE.parent / "word-arithmetic/product_probe.py")
linked = importlib.util.module_from_spec(spec)
spec.loader.exec_module(linked)


def exercise(labs, arena, load, image, token, old):
    left, op, right = operands(token)
    reg = lambda c: labs['rt_regs'] + 2*(ord(c)-65)
    entry = labs['cc_arena']
    prefix = expected(token,labs,0,old)[:-2]
    i = arena.index(prefix)
    start = entry+i
    fall = start+len(prefix)+2
    jump = fall+4  # CL=1 is LDA #1; STA CL
    seq = expected(token,labs,jump,old)
    assert arena[i:i+len(seq)+5] == seq + bytes([0xa9,1,0x85,reg('C'),0x60])
    def run(left_value, right_value, mut):
        cpu = MPU(pc=start)
        m = cpu.memory
        m[load:load+len(image)] = image
        m[entry:entry+len(arena)] = arena
        if mut == 'strict':
            m[start+12] ^= 0x20
        elif mut == 'overflow':
            m[start+11] = 0
        elif mut == 'borrow':
            m[start+6] = 0xc5  # CMP high: loses incoming low-byte borrow
        def store(regid,val):
            val &= 65535
            m[regid],m[regid+1] = val&255,val>>8
        store(reg(left),left_value)
        if not right.isdecimal():
            store(reg(right),right_value)
        for _ in range(2000):
            if cpu.pc in (fall,jump):
                break
            cpu.step()
        assert cpu.pc in (fall,jump) and cpu.sp==255 and m[labs['rt_depth']]==0
        return cpu.pc==fall, cpu.processorCycles
    cases = [-32768,-32767,-257,-256,-1,0,1,254,255,256,257,32766,32767]
    cycles = {'true':set(),'false':set()}
    misses = {}
    for x in cases:
        for y in ([int(right)] if right.isdecimal() else cases):
            want = x>y if op=='>' else x<=y
            got,cy = run(x,y,None)
            assert got==want,(token,x,y,got)
            cycles[str(want).lower()].add(cy)
            if not old:
                for mut in ('strict','overflow','borrow'):
                    misses[mut] = misses.get(mut,0) + (run(x,y,mut)[0]!=want)
    if not right.isdecimal() and not old:
        assert all(misses.values())
    return dict(pc=start,code=seq.hex(),cycles={k:sorted(v) for k,v in cycles.items()},
                mutation_disagreements=misses)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for k in ('old_cli','new_cli','old_resources','new_resources','play','directory'):
        p.add_argument(k,type=Path)
    old,new,rb,rn,play,d = map(Path.resolve,vars(p.parse_args()).values())
    d.mkdir()
    res = {}
    for key,cli,resources in [('baseline',old,rb),('candidate',new,rn)]:
        res[key] = {}
        for i,token in enumerate(('%=A>Z','%=Z<=A','%=A>255','%=Z<=32767')):
            linked.BODY = '&=p [ '+token+' [ CL=1 ] ]'
            res[key][token] = {name:exercise(labs,arena,load,img,token,key=='baseline')
                               for name,labs,arena,load,img in
                               linked.products(cli,resources,play,d/(key+str(i)))}
    print(json.dumps(res,indent=1))
