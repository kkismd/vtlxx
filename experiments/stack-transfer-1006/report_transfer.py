"""Narrow #1007 reports on the four measured ROMs, not a new profiler."""
import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
import platform
import re
import subprocess as sp
import sys

HERE=Path(__file__).resolve().parent
# Use a unique runner import: older experiments also contain a measure.py.
from run_transfer import VARIANTS, INTEGRATION, ROOT, FIXED, old, prev, put, sha, state

def read(p):
    with p.open() as f: return list(csv.DictReader(f))

def check_helpers(name, folder):
    """Match complete linked machine code including real operands then price its normal path."""
    sym=prev.labels(folder/'cross.lbl')
    rom=(folder/'game.nes').read_bytes()
    def op(start,end):
        return rom[16+sym[start]-0x8000:16+sym[end]-0x8000]
    def word(x): return int(x).to_bytes(2,'little').hex()
    def zp(x): return bytes([x]).hex()
    dep=sym['rt_depth']; s=sym['rt_stack']; r=sym['rt_regs']; index=dep+91
    assert max(s+32,r+51,index)<=255 # indexed reads below don't cross
    newpush=name in ('push','both'); newstore=name in ('store','both')
    def check(raw,expected): assert raw==bytes.fromhex(expected),(name,raw.hex(),expected)
    p=op('rt_push','rt_pop_condition')
    check(p, 'a4'+zp(dep)+'c01090034c'+word(sym['rt_overflow'])+
          ('48980aa88a' if newpush else '488a48980aa868')+'99'+word(s+1)+'6899'+word(s)+'e6'+zp(dep)+'60')
    o=op('rt_store_reg','rt_load_reg_byte')
    check(o,('8a0aaaa5'+zp(dep)+'d0034c'+word(sym['rt_underflow']) if newstore else
             '86'+zp(index)+'20'+word(sym['rt_need_one'])+'a5'+zp(index)+'0aaaa5'+zp(dep))+
          '38e9010aa8b9'+word(s)+'95'+zp(r)+'b9'+word(s+1)+'95'+zp(r+1)+'c6'+zp(dep)+'60')
    need=op('rt_need_one','rt_need_two')
    check(need,'a5'+zp(dep)+'d0034c'+word(sym['rt_underflow'])+'60')
    for which,end,code in [('rt_load_reg','rt_store_reg','8a0aaab5'+zp(r)+'48b5'+zp(r+1)+'aa684c'),
                           ('rt_load_reg_byte','rt_load_storage','b5'+zp(r)+'a2004c')]:
        check(op(which,end),code+word(sym['rt_push']))
    # Taken guard jumps over absolute JMP; branch starts at offset 4/5/2.
    def cross(pc):return ((pc+2)>>8)!=((pc+5)>>8)
    guardp=sym['rt_push']+4
    guards=sym['rt_store_reg']+5 if newstore else sym['rt_need_one']+2
    # Both counts include the outer JSR (6); exclude argument setup.
    cycP=6+3+2+3+int(cross(guardp))+3+2+2+2+2+5+4+5+5+6+(0 if newpush else 7)
    tail=2+2+2+2+4+4+4+4+5+6
    cycS=6+(2+2+2+3+3 if newstore else 3+6+3+3+6+3+2+2+3)+int(cross(guards))+tail
    return [(name,'push',hex(sym['rt_push']),p.hex(),len(p),hex(guardp),int(cross(guardp)),cycP,1 if newpush else 2),
            (name,'store',hex(sym['rt_store_reg']),o.hex(),len(o),hex(guards),int(cross(guards)),cycS,0 if newstore else 2)]

def check_arena(base, candidate, m):
    # Check the entire emitted arena, including code not visited by the two updates.
    # Every differing byte must belong to a JSR/JMP operand for the same linked
    # runtime symbol. Everything else (including both tables and direct code) matches.
    def linked(d):
        sy=prev.labels(d/'cross.lbl')
        return ((d/'game.nes').read_bytes()[16:32784],{a:n for n,a in sy.items() if n.startswith('rt_')})
    b,bs=linked(base);c,cs=linked(candidate)
    lo=m['arena']-32768; hi=m['driverEnd']-32768
    changed={a for a in range(lo,hi) if b[a]!=c[a]};resolved=set();calls=0
    for pc in range(lo,hi-2):
        if b[pc]!=c[pc] or b[pc] not in (0x20,0x4c): continue
        w1=int.from_bytes(b[pc+1:pc+3],'little'); w2=int.from_bytes(c[pc+1:pc+3],'little')
        if w1!=w2 and w1 in bs and bs[w1]==cs.get(w2):
            calls+=1
            resolved.update({pc+1,pc+2}&changed)
    assert resolved==changed,(len(changed),sorted(changed-resolved))
    return calls,len(changed)

def collect(out):
    ev=out/'evidence'
    timing=[];segments=[]; resources=[]; hashes=[];probes=[];logs=[];helpers=[];comp=[]
    dyn={}; savings=[];pcdiff=[]; files=[]; toolids=[]
    for name in VARIANTS:
        d=out/name; n=d/'nes';cost=n/'cost';sim=d/'sim'
        path=ev/(name+'-attribution.csv')
        dyn[name]={(int(r['update']),r['pc']):r for r in read(path)}
        checks=check_helpers(name,cost);helpers+=checks
        tt={v[1]:v[-2] for v in checks}
        for row in dyn[name].values():
            fn=row['runtime']
            if fn in ('rt_push','rt_store_reg','rt_load_reg','rt_load_reg_byte'):
                # load timings include their tail JMP rt_push; don't charge a second JSR.
                unit={'rt_push':tt['push'],'rt_store_reg':tt['store'],'rt_load_reg':tt['push']+26,
                      'rt_load_reg_byte':tt['push']+9}[fn]
                assert int(row['cycles'])==unit*int(row['visits']),(name,row,unit)
        listm=[m for m,*_ in old.MODES if name in ('base','both') or m=='cost']
        assert sorted(f.name for f in n.iterdir())==sorted(listm)
        for m in listm:
            dr=n/m
            for p in [dr/'game.vtl',dr/'game.nes']:
                files.append([name,m,p.name,len(p.read_bytes()),sha(p)])
            ls=(dr/'trace.txt').read_text().splitlines()
            logs.extend([name+' '+m, next(l for l in (dr/'check.lua').read_text().splitlines() if l.startswith('want=')),
                         *[l for l in ls if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]])
            if m not in ('cost','pad','late'):continue
            obs=(dr/'observed.txt').read_text().splitlines()
            pick=lambda key:[state.fields(l) for l in obs if l.startswith(key+' ')]
            x,w,h=[pick(key) for key in ('EXACT','WAIT','HANDOFF')]
            assert len(x)==len(w)==len(h)==2
            for turn,(a,b,c) in enumerate(zip(x,w,h),1):
                net=int(a['net'])
                assert net==int(a['wall'])-int(a['nmi'])==int(c['bodyCPU'])
                assert int(b['freshNMI'])==1 and (m!='late' or int(b['delayNMI'])>=2)
                timing.append([name,m,turn,a['wall'],a['nmi'],a['count'],net,c['minSP'],c['maxDepth'],b['doneClearWall'],b['delayNMI'],b['clearPublishWall'],b['freshNMI']])
        probes += [name]+(d/'probes.txt').read_text().splitlines()
        for file in sorted(sim.glob('*.vtl')):
            files.append([name,'sim',file.name,file.stat().st_size,sha(file)])
        for p in sorted(sim.glob('*.stdout')):
            hashes.extend([name+' '+p.name,p.read_text().rstrip()])
        assert len(list(sim.glob('*.stdout')))==15
        m=json.loads((cost/'addresses.json').read_text())
        sizes={k:m['stops'][k]-v for k,v in m['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        body=sum(sizes.values())-shell; used=m['driverEnd']-m['arena']
        assert (body,used,shell,m['driverEnd']-m['driver'])==(3721,4898,191,88)
        cp=(d/'compile.txt').read_text().split()
        assert cp[4]=='WINDOW'
        comp.append([name,*cp[:4],cp[5],sha(sim/'load.stdout')])
        maps={}
        for label,path in [('native',d/'raw.map'),('nes',cost/'cross.map')]:
            maps[label]={}
            s=path.read_text().split('Segment list:')[1].split('Exports list')[0]
            for seg,a,b,z in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',s,re.M):
                maps[label][seg]=int(z,16);segments.append([name,label,seg,a,b,int(z,16)])
        code=maps['nes']['TARGET_CODE']; ro=maps['nes']['TARGET_RODATA']
        resources.append([name,len((cost/'game.nes').read_bytes()),sha(cost/'game.nes'),body,used,24576,code,ro,code+ro+used,6,8192,*check_arena(out/'base/nes/cost',cost,m)])
        for f in [d/'tree/crates/vtlxx/6502/runtime/state.s',d/'tree/target/debug/vtlxx6502',sim/'correctness.prg',cost/'cross.bin']:
            toolids.append(f'{sha(f)}  {f.relative_to(out)}')
        for t in (1,2):
            base=dyn['base'];current=dyn[name]
            assert set(base)==set(current)
            sums=Counter()
            for key,r in current.items():
                if key[0]!=t:continue
                ref=base[key]
                assert all(r[k]==ref[k] for k in ('owner','opcode','visits','category','detail','runtime')),(key,ref,r)
                fn=r['runtime'];g=r['category']
                cls=fn if fn in ('rt_push','rt_load_reg','rt_load_reg_byte','rt_store_reg') else 'other'
                oldv=int(ref['cycles']);newv=int(r['cycles'])
                sums[g,cls,'old']+=oldv;sums[g,cls,'new']+=newv
                if oldv!=newv:
                    pcdiff.append([name,t,key[1],r['owner'],g,fn,r['visits'],oldv,newv,oldv-newv])
            for g,cls in sorted({(g,cls) for g,cls,side in sums}):
                a=sums[g,cls,'old'];b=sums[g,cls,'new'];savings.append([name,t,g,cls,a,b,a-b])
    put(ev,'inputs-rom.csv','variant condition file bytes sha256',files)
    put(ev,'timing.csv','variant mode update wall nmi_cycles nmi_count net min_SP max_depth done_clear delay_nmis clear_publish fresh_nmis',timing)
    put(ev,'segments.csv','variant link segment start end bytes',segments)
    put(ev,'resources.csv','variant rom_bytes rom_sha game_bytes arena_used arena_reserved target_code target_rodata target_plus_arena vectors chr relocated_operands relocated_bytes',resources)
    put(ev,'compile.csv','variant source_sha input_bytes jsr return cycles stdout_sha',comp)
    put(ev,'helpers.csv','variant helper entry linked_hex bytes guard_pc taken_cross normal_JSR_cycles internal_HW_bytes',helpers)
    put(ev,'savings.csv','variant update category helper baseline_cycles measured_cycles saved',savings)
    put(ev,'pc-deltas.csv','variant update pc owner category runtime visits baseline measured saved',pcdiff)
    for fn,lines in [('probes.txt',probes),('sim.txt',hashes),('nes.txt',logs),('artifacts.txt',[i for i in toolids if '/target/debug/' not in i])]:
        (ev/fn).write_text('\n'.join(lines)+'\n')
    host=[platform.platform(),'Python '+platform.python_version()]
    for exe,flag in [('rustc','--version'),('cargo','--version'),('ca65','-V'),('ld65','-V'),('sim65','-V')]:
        host.append(sp.check_output([exe,flag],stderr=sp.STDOUT,text=True).strip())
    for p in [*state.PATCHES,state.COMPARE/'direct/compiler.patch',HERE/'push.patch',HERE/'store.patch']:
        host.append(f'{sha(p)}  {p.relative_to(ROOT)}')
    for p in [Path(os.environ['MESEN_ARCHIVE']),Path(os.environ['MESEN_AGENT']),Path(os.environ['MESEN_AGENT']).with_name('MesenCore.so')]:
        host.append(f'{sha(p)}  {p.name}')
    (out/'host.txt').write_text('\n'.join(host+toolids)+'\n')
    print('Four variants verified; evidence:',ev,flush=True)

if __name__=='__main__': collect(Path(sys.argv[1]).resolve())
