#!/usr/bin/env python3
import csv, pathlib, re, struct, subprocess, sys
out=pathlib.Path(sys.argv[1]); out.mkdir(parents=True,exist_ok=True)
base=pathlib.Path('crates/vtlxx/6502')
state=out/'base-state.s'
state.write_bytes(subprocess.check_output(['git','show','22ebed3b926cb910323fea31e96e822c3b404246:crates/vtlxx/6502/runtime/state.s']))
rest=['target/zp_layout.s','frontend/basic.s','frontend/source.s','compiler/session.s','compiler/arena.s','compiler/emitter.s','compiler/owner.s','compiler/binding.s','runtime/state.s','runtime/primitives.s','runtime/arithmetic.s','target/sim65_adapter.s']
rows=[]
for variant in ('base','split'):
    sources=[pathlib.Path('docs/experiments/issue-878/cycle_runner.s')]+[state if p=='runtime/state.s' and variant=='base' else base/p for p in rest]
    objs=[]
    for i,src in enumerate(sources):
        obj=out/f'{variant}{i}.o'; subprocess.run(['ca65','-t','sim6502',str(src),'-o',str(obj)],check=True); objs.append(str(obj))
    image=out/f'{variant}.prg'
    subprocess.run(['ld65','-t','sim6502','-m',str(out/f'{variant}.map'),'-Ln',str(out/f'{variant}.lbl'),'-o',str(image),*objs,'sim6502.lib'],check=True)
    def run(source,index,flag,operation=0):
        b=source.encode(); frame=struct.pack('<H',len(b))+b+bytes((index,flag,operation))
        p=subprocess.run(['sim65','-c','-x','200000000',str(image)],input=frame,capture_output=True)
        m=re.search(rb'(\d+) cycles',p.stderr+p.stdout); chunk=re.sub(rb'\d+ cycles\n$',b'',p.stdout)
        assert p.returncode==0 and m and chunk.endswith(b'\x60'),(p.returncode,p.stdout,p.stderr)
        return int(m[1]),chunk
    s,a=run('',0,0); t,b=run('',0,1); assert a==b==b'\x60'; cal=t-s
    for idx in (0,1,127,128,255):
        for op,src in enumerate(('B=@(I)','@=I,A','@=I,@(I)+1')):
            _,checked=run(src,idx,2,op)
            s,a=run(src,idx,0); t,b=run(src,idx,1); assert a==b
            assert checked==a
            rows.append((variant,idx,src,len(a)-1,t-s-cal,s,t,cal,a.hex()))
with (out/'results.csv').open('w',newline='') as f:
    w=csv.writer(f); w.writerow(('variant','index','source','bytes','cycles','skip','run','calibration','chunk_hex')); w.writerows(rows)
for row in rows: print(*row,sep='\t')
