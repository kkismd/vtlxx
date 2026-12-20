"""Reduce generated stock outputs; no expected gameplay derived from the other variant."""
import csv
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path
from collections import Counter
from measure_final import HERE,previous,prev,old,state,dist,sha,h
from residual import costrom,put

def save(d,name,lines):
    (d/name).write_text('\n'.join(lines)+'\n')

def collect(out):
    ev=out/'evidence';ev.mkdir()
    base=out/'C3'; cli=base/'tree/target/debug/vtlxx6502'
    tools=['Python '+platform.python_version(),'base '+old.BASE,'cc65 upstream V2.19','Mesen Agent v0.1.0']
    host=[f'{sha(cli)}  vtlxx6502 (host debug ELF)']
    for exe,flag in [('rustc','--version'),('cargo','--version'),('ca65','-V'),('ld65','-V'),('sim65','-V')]:
        tools.append(subprocess.check_output([exe,flag],stderr=subprocess.STDOUT,text=True).strip())
        # Rustup shims aren't tool binaries; retain the actual toolchain executable.
        path=Path(subprocess.check_output(['rustup','which',exe],text=True).strip() if exe in ('rustc','cargo') else shutil.which(exe))
        host.append(f'{sha(path)}  {exe}')
    host.append(f'{sha(Path(sys.executable))}  python3')
    exe=Path(os.environ['MESEN_AGENT'])
    for f in [*state.PATCHES,state.COMPARE/'direct/compiler.patch']:
        ident=f'{sha(f)}  {f.relative_to(previous.ROOT)}'
        assert ident in (dist.HERE/'evidence/identity.txt').read_text().splitlines()
        tools.append(ident)
    for f in [exe,exe.with_name('MesenCore.so'),Path(os.environ['MESEN_ARCHIVE'])]:
        tools.append(f'{sha(f)}  {f.name}')
    for p in ('raw.bin','nes/cross.bin','sim/correctness.prg'):
        ident=f'{sha(base/p)}  C3/{p}'
        assert ident in (dist.HERE/'evidence/identity.txt').read_text().splitlines()
        tools.append(ident)
    save(ev,'compiler.txt',tools);save(out,'host.txt',host)
    hashes=[]; trace=[]; sims=[]; resources=[]; timing=[]; category=[];segments=[]
    row=lambda l,key:[state.fields(x) for x in l if x.startswith(key+' ')]
    for name,body,ref in [('S4',previous.s4(),{1:181167,2:105423}),('C',dist.game(),{1:61764,2:29104})]:
        d=out/name; sim=d/'sim';n=d/'nes';net={}
        hashes.append(f'{h(body.encode())}  {name} body')
        assert len(list(n.glob('*/game.nes')))==18
        for f in sorted([*sim.rglob('*.vtl'),*n.glob('*/game.vtl'),*n.glob('*/game.nes'),sim/'correctness.prg',n/'cost/cross.bin']):
            hashes.append(f'{sha(f)}  {f.relative_to(out)}')
        for f in sorted(sim.rglob('*.stdout')):sims.extend([str(f.relative_to(out)),f.read_text().rstrip()])
        for mode,key,pad,late in old.MODES:
            dr=n/mode
            ls=(dr/'trace.txt').read_text().splitlines()
            trace.extend([name+' '+mode,next(l for l in (dr/'check.lua').read_text().splitlines() if l.startswith('want=')),
                          *[l for l in ls if l.startswith(('RESET ','NMI ','RTI ','PAD ','CLEAR ','HANDOFF ','synthetic ','VTLXX_'))]])
            if mode not in ('cost','pad','late'):continue
            ls=(dr/'observed.txt').read_text().splitlines()
            trace.extend([name+' '+mode+' timing',*[l for l in ls if l.startswith(('BEFORE ','EXACT ','WAIT '))]])
            H,X,W=[row(ls,k) for k in ('HANDOFF','EXACT','WAIT')]
            assert all(len(q)==2 for q in (H,X,W))
            for t,(v,x,w) in enumerate(zip(H,X,W),1):
                nt=int(x['net']);assert nt==int(x['wall'])-int(x['nmi'])==int(v['bodyCPU'])
                assert int(w['freshNMI'])==1 and (not late or int(w['delayNMI'])>=2)
                assert [int(v[k]) for k in ('choose','tile','hit')]==([4,22,4] if t==1 else [0,6,4])
                parts=[int(v[k]) for k in ('player','actors','sight','shots','contacts')]
                assert 0<=int(v['chooseCPU'])<=parts[1] and sum(parts)<=nt
                timing.append([name,mode,t,nt,*parts,nt-sum(parts),v['chooseCPU'],x['wall'],x['nmi'],x['count'],v['sample'],w['doneClearWall'],w['delayNMI'],w['clearPublishWall'],w['freshNMI'],v['frame'],v['minSP'],v['maxDepth']])
                if mode=='cost':net[t]=nt
        assert net==ref
        m=json.loads((n/'cost/addresses.json').read_text())
        (ev/f'{name}-addresses.json').write_text(json.dumps(m,indent=1,sort_keys=True)+'\n')
        sizes={k:m['stops'][k]-a for k,a in m['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        size=sum(sizes.values())-shell; driver=m['driverEnd']-m['driver'];used=m['driverEnd']-m['arena']
        cp=(d/'compile.txt').read_text().split();assert cp[4]=='WINDOW'
        resources.append([name,len(body),size,shell,driver,480,used-size-shell-driver-480,used,24576,*cp[:4],cp[5]])
        for label,mp in [('native',base/'raw.map'),('nes',n/'cost/cross.map')]:
            s=mp.read_text().split('Segment list:')[1].split('Exports list')[0]
            for k,a,b,sz in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',s,re.M):
                segments.append([name,label,k,a,b,int(sz,16)])
        category+=costrom(d,name,cli,body,ev,net)
    assert [r[1:] for r in segments if r[0]=='S4']==[r[1:] for r in segments if r[0]=='C']
    put(ev,'timing.csv','variant fixture update net player actors sight shots contacts game_rest choose_in_actors wall nmi nmis sample done_clear delay_nmis clear_publish fresh_nmi frame min_SP max_depth',timing)
    put(ev,'resources.csv','variant source_bytes game_bytes shell_bytes driver_bytes table_bytes other_arena arena_used arena_reserved compile_input_sha compile_bytes compile_jsr compile_return compile_cycles',resources)
    put(ev,'segments.csv','variant map name start end bytes',segments)
    put(ev,'categories.csv','variant update category cycles',category)
    subt=[]
    for name in ('S4','C'):
        counter=Counter()
        with (ev/f'{name}-attribution.csv').open() as f:
            for r in csv.DictReader(f):
                if r['category']=='other':counter[int(r['update']),r['detail']]+=int(r['cycles'])
        for (t,k),cycles in sorted(counter.items()):subt.append([name,t,k,cycles])
    put(ev,'other.csv','variant update category cycles',subt)
    save(ev,'hashes.txt',hashes);save(ev,'sim.txt',sims);save(ev,'nes.txt',trace)
    print('OK: stock sim65 and 36 NES runs; both cost partitions reconcile',flush=True)

if __name__=='__main__':collect(Path(sys.argv[1]).resolve())
