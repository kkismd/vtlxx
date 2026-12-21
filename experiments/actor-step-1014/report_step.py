"""Identify emitted ABI instructions, then reconcile every measured generated PC."""
from collections import Counter
import json,os,re,shutil
from pathlib import Path
from run_step import ROOT,HERE,PINS,BASE,SRC,old,prev,read,put,sha,state,change
from step_checks import probe

def geometry(n,v):
    a=json.loads((n/'addresses.json').read_text())
    m=prev.labels(n/'cross.lbl')
    im=(n/'game.nes').read_bytes()[16:32784]
    part=lambda p,l:im[p-32768:p-32768+l]
    word=lambda x:x.to_bytes(2,'little')
    jsr=lambda addr:b'\x20'+word(addr)
    rg=lambda c:m['rt_regs']+2*(ord(c)-65)
    def pushes(cs):
        return b''.join((bytes([0xa9,int(c)]) if c.isdigit() else bytes([0xa5,rg(c)]))+b'\xa2\0'+jsr(m['rt_push']) for c in cs)
    def pops(cs):
        return b''.join(bytes([0xa2,ord(c)-65])+jsr(m['rt_store_reg']) for c in cs)
    def imm(addr,k): return bytes([0xa9,k,0x85,addr])
    def g(k):return imm(rg('G'),k)+imm(rg('G')+1,0)
    if v=='A':
        forms={'actor':[('actor-input',pushes('ABCHIJ0')),('actor-result',pops('GHCBA'))],
               'step':[('step-entry',pops('GJIHCBA')),('step-success',pushes('PQEF1')),('step-fail',pushes('ABCH0'))]}
    else:
        copy=b''.join(bytes([0xa5,rg(r),0x85,rg(w)]) for r,w in zip('PQEF','ABCH'))
        forms={'actor':[('actor-input',b''.join(imm(rg(k)+1,0) for k in 'ABCHIJ')+g(0))],
               'step':[('step-success',copy+g(1)),('step-fail',g(0))]}
    w={};pieces=[]
    for owner,items in forms.items():
        start=a['entries'][owner]
        s=part(start,a['stops'][owner]-start)
        for tag,code in items:
            assert s.count(code)==1,(tag,s.hex())
            p=start+s.index(code);w.update(dict.fromkeys(range(p,p+len(code)),tag))
            pieces.append((v,n.name,owner,tag,f'{p:04x}',len(code),code.hex()))
    start=a['entries']['actor'];s=part(start,a['stops']['actor']-start)
    call=jsr(a['entries']['step']);assert s.count(call)==1
    pc=start+s.index(call);assert w[pc-1]=='actor-input'
    if v=='A':assert w[pc+3]=='actor-result'
    assert part(a['nmi'],14)==bytes.fromhex('488a48984820')+word(a['entries']['notify'])+bytes.fromhex('68a868aa6840')
    assert a['nmi']+13==a['rti'] and part(a['entries']['notify'],6)==bytes.fromhex('a9018d100660')
    return a,w,pieces,pc

def collect(out):
    ev=out/'evidence';ev.mkdir(exist_ok=True)
    def csv(name,head,rows):put(ev,name+'.csv',head,rows)
    probes=[];roms=[];gen=[];timing=[];resource=[];segments=[];imgs=[];sim=[];nes=[];comp=[]
    counts=Counter();layout=[];outside={};net={};caller={};rows_by={}
    for v in ('A','B'):
        d=out/v/'both';cost=d/'nes/cost'
        for mode,*_ in old.MODES:
            n=d/'nes'/mode;a,w,ss,p=geometry(n,v);gen+=ss
            src=n/'game.vtl';rom=n/'game.nes'
            A=out/'A/both/nes'/mode
            assert sha(A/'game.vtl')==PINS[mode]['source_sha'] and sha(A/'game.nes')==PINS[mode]['rom_sha']
            if v=='B':assert src.read_bytes()==change((A/'game.vtl').read_text()).encode()
            roms.append([v,mode,sha(src),sha(rom)])
            trace=(n/'trace.txt').read_text().splitlines()
            want=lambda n:next(l for l in (n/'check.lua').read_text().splitlines() if l.startswith('want='))
            assert want(n)==want(A) and 'VTLXX_MAZE_GAME_COMPLETE' in trace
            nes+=[v+' '+mode,want(n),*[l for l in trace if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]]
            if mode in ('cost','late','pad'):
                lines=(n/'observed.txt').read_text().splitlines()
                fields=lambda s:[state.fields(l) for l in lines if l.startswith(s+' ')]
                for u,(e,h,t) in enumerate(zip(fields('EXACT'),fields('HANDOFF'),fields('WAIT'),strict=True),1):
                    assert int(e['net'])==int(e['wall'])-int(e['nmi'])==int(h['bodyCPU'])
                    assert t['freshNMI']=='1' and (mode!='late' or int(t['delayNMI'])>=2)
                    timing.append([v,mode,u,e['wall'],e['nmi'],e['count'],e['net'],h['minSP'],h['maxDepth'],t['doneClearWall'],t['delayNMI'],t['clearPublishWall'],t['freshNMI']])
                    if mode=='cost':
                        assert h['step']==h['actor']=='4'
                        net[v,u]=int(e['net']);caller[v,u]=int(h['step'])
        a,w,_,call=geometry(cost,v)
        sizes={k:a['stops'][k]-p for k,p in a['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        resource.append([v,sum(sizes.values())-shell,shell,a['driverEnd']-a['driver'],a['driverEnd']-a['arena'],24576,sizes['actor'],sizes['step'],(cost/'game.nes').stat().st_size])
        c=(d/'compile.txt').read_text().split();assert c[4]=='WINDOW'
        comp.append([v,*c[:4],*c[5:8],sha(d/'sim/load.stdout')])
        for f in sorted((d/'sim').glob('*.stdout')):
            assert f.read_bytes()==(out/'A/both/sim'/f.name).read_bytes()
            sim.append([v,f.stem,sha(f.with_suffix('.vtl')),sha(f)])
        for build,path in [('raw',d/'raw.map'),('nes',cost/'cross.map')]:
            table=path.read_text().split('Segment list:')[1].split('Exports list')[0]
            for k,b,e,s in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',table,re.M):
                segments.append([v,build,k,b,e,int(s,16)])
        raw=d/'probes/raw-link';raw.mkdir(parents=True,exist_ok=True)
        wrapper=raw/'ld65'
        wrapper.write_text('#!/usr/bin/env python3\nimport shutil, subprocess, sys\n'
            +f'args=sys.argv[1:];subprocess.run([{shutil.which("ld65")!r},*args],check=True)\n'
            +f'shutil.copyfile(args[args.index("-o")+1],{str(raw/"native.bin")!r})\n')
        wrapper.chmod(0o755)
        prev.native(d/'tree/target/debug/vtlxx6502',raw,'?=42',0,'42',env=dict(os.environ,PATH=str(raw)+os.pathsep+os.environ['PATH']))
        imgs.append([v,sha(raw/'native.bin'),sha(d/'sim/correctness.prg'),sha(cost/'cross.bin')])
        probes+=probe(d,v)
        f=out/v/'evidence'/f'{v}-attribution.csv';shutil.copyfile(f,ev/f.name)
        seen=set()
        for r in read(f):
            u=int(r['update']);p=int(r['pc'],16);owner=r['owner'];c=int(r['cycles'])
            assert (u,p) not in seen;seen.add((u,p))
            if p==call:assert int(r['visits'])==caller[v,u]
            tag=w.get(p,'other');counts[v,u,tag]+=c
            if tag=='other':
                key=(u,owner,p-a['entries'][owner]-sum(q<p and q>=a['entries'][owner] for q in w))
                assert key not in outside.setdefault(v,{})
                outside[v][key]=r
        assert all((u,call) in seen for u in (1,2))
    assert imgs[0][1:]==imgs[1][1:]
    assert [r[1:] for r in segments if r[0]=='A']==[r[1:] for r in segments if r[0]=='B']
    assert outside['A'].keys()==outside['B'].keys()
    for (u,owner,offset),x in outside['A'].items():
        y=outside['B'][u,owner,offset]
        assert all(x[k]==y[k] for k in ('owner','opcode','runtime','visits'))
        if x['cycles']!=y['cycles']:layout.append([u,owner,x['pc'],y['pc'],x['opcode'],x['visits'],x['cycles'],y['cycles']])
    tags=['actor-input','actor-result','step-entry','step-success','step-fail','other'];tot=[]
    for u in (2,1):
        amounts=lambda v:[counts[v,u,k] for k in tags]
        A,B=amounts('A'),amounts('B');ds=[x-y for x,y in zip(A,B)]
        assert sum(A)==net['A',u] and sum(B)==net['B',u]
        assert ds[-1]==sum(int(x[-2])-int(x[-1]) for x in layout if x[0]==u)
        tot.append([u,caller['B',u],sum(A),sum(B),*ds,sum(ds)])
    csv('roms','variant condition source_sha rom_sha',roms)
    csv('sim','variant case source_sha stdout_sha',sim)
    csv('images','variant raw_sha sim65_sha nes_cross_sha',imgs)
    csv('generated','variant mode owner section pc bytes code',gen)
    csv('probes','variant case prefix_depth prefix_hex call_form checked_cells expected_cells storage_sha',probes)
    csv('resources','variant game shell driver arena_used arena_capacity actor step container',resource)
    csv('segments','variant build segment start end bytes',segments)
    csv('compile','variant input_sha bytes jsr return cycles entry_SP min_SP output_sha',comp)
    csv('timing','variant mode update wall nmi nmi_count body min_SP max_depth done_clear delay_nmis clear_publish fresh_nmis',timing)
    csv('windows','variant update section cycles',[[v,u,k,counts[v,u,k]] for v in ('A','B') for u in (2,1) for k in tags])
    csv('layout','update owner A_pc B_pc opcode visits A_cycles B_cycles',layout)
    csv('totals','update calls A_body B_body actor_input_saved actor_results_saved step_entry_saved step_success_saved step_fail_saved layout_saved net_saved',tot)
    (ev/'nes.txt').write_text('\n'.join(nes)+'\n')
    print(tot,resource,comp,flush=True)
