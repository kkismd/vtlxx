"""Reuse upstream fixtures including the dedicated store-underflow state probe (case 6)."""
from pathlib import Path
import subprocess as sp

def check_probes(tree,d):
    root=tree/'crates/vtlxx'
    inc=root/'tests/fixtures/sim65'
    cases=[('runtime_stack_16',0,0,','.join(map(str,range(15,-1,-1)))),
           ('runtime_overflow',0,2,''),('runtime_probe',2,2,'K'),
           ('runtime_probe',6,1,'K'),('full',1,0,'K'),('full',2,1,'K')]
    rows=[]
    for fixture,case,status,want in cases:
        tmp=d/'probe'/f'{fixture}-{case}'; tmp.mkdir(parents=True)
        src=(inc if fixture!='full' else Path(__file__).resolve().parent)/(fixture+'.s')
        modules=['target/zp_layout','runtime/state','runtime/primitives','runtime/arithmetic','target/sim65_adapter']
        obj=[]
        for i,file in enumerate([src,*[root/'6502'/(m+'.s') for m in modules]]):
            opt=['-D',f'TEST_CASE={case}'] if case and i==0 else []
            if case and i==2: opt=['-D','RT_TEST_PROBE']
            if case and i==5: opt=['-D','ENTROPY16_TEST']
            target=tmp/f'{i}.o';obj.append(target)
            sp.run(['ca65','-t','sim6502','-I',inc,*opt,file,'-o',target],check=True)
        image=tmp/'probe.prg'
        sp.run(['ld65','-t','sim6502','-o',image,*obj,'sim6502.lib'],check=True)
        obs=sp.run(['sim65','-x','2000000',image],capture_output=True)
        assert (obs.returncode,obs.stdout.decode())==(status,want),(fixture,case,obs)
        rows.append(f'{fixture} {case} status={status} stdout={want!r}')
    (d/'probes.txt').write_text('\n'.join(rows)+'\n')
