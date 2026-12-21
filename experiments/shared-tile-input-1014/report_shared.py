"""Reconcile the old and new input instructions with the full linked PC traces."""
import json, os, re, shutil
from collections import Counter
from run_shared import HERE,PINS,prev,old,put,state,read,sha,change
from tile_input_checks import probe

def geometry(n,v):
    a=json.loads((n/'addresses.json').read_text()); m=prev.labels(n/'cross.lbl')
    im=(n/'game.nes').read_bytes()[16:32784]
    part=lambda p,l:im[p-32768:p-32768+l]
    word=lambda x:x.to_bytes(2,'little')
    jsr=lambda addr:b'\x20'+word(addr)
    rg=lambda c:m['rt_regs']+2*(ord(c)-65)
    def push(c):
        return (bytes([0xa9,int(c)]) if c.isdigit() else bytes([0xa5,rg(c)]))+b'\xa2\0'+jsr(m['rt_push'])
    def pop(c):return bytes([0xa2,ord(c)-65])+jsr(m['rt_store_reg'])
    def copy(src,dest):return bytes([0xa5,rg(src),0x85,rg(dest)])
    def imm(c,high,k=0):return bytes([0xa9,k,0x85,rg(c)+int(high)])
    clear=imm('W',True)+imm('V',True)
    pcs={};pieces=[]; calls={}
    def mark(owner,label,site,start,code):
        assert part(start,len(code))==code,(v,owner,site,hex(start))
        assert not any(p in pcs for p in range(start,start+len(code)))
        pcs.update(dict.fromkeys(range(start,start+len(code)),label))
        pieces.append((v,n.name,owner,site,label,f'{start:04x}',len(code),code.hex()))
    for owner,callee,forms in [
        ('choose','option',['XW0Q','WY1Q','XW2Q','WY3Q']),
        ('move','tile',['PQ','WQ','WQ','WV','PV','WV','PQ','PV']),
        ('fire','tile',['XY']),('advance','tile',['XY']),('option','tile',[''])]:
        p=a['entries'][owner]; data=part(p,a['stops'][owner]-p);call=jsr(a['entries'][callee])
        sites=[mt.start()+p for mt in re.finditer(re.escape(call),data)]
        assert len(sites)==len(forms)
        for i,(pc,cs) in enumerate(zip(sites,forms,strict=True)):
            calls[pc]=callee
            if owner=='option':continue # real tile call, no generated input here
            if v=='A':code=b''.join(push(c) for c in cs)
            elif owner=='choose':
                code=(copy('W','V')+copy('X','W') if i%2==0 else copy('Y','V'))+clear+imm('M',False,i)+imm('M',True)+copy('Q','R')+imm('R',True)
            else:code=b''.join(copy(s,t) for s,t in zip(cs,'WV') if s!=t)+clear
            mark(owner,'setup-'+owner,i,pc-len(code),code)
    for owner,cs in [('tile','VW'),('option','RM')]:
        if v=='A':mark(owner,'entry-'+owner,0,a['entries'][owner],b''.join(pop(c) for c in cs))
    assert part(a['nmi'],14)==bytes.fromhex('488a48984820')+word(a['entries']['notify'])+bytes.fromhex('68a868aa6840')
    assert a['nmi']+13==a['rti'] and part(a['entries']['notify'],6)==bytes.fromhex('a9018d100660')
    return a,pcs,pieces,calls

def collect(out):
    ev=out/'evidence';ev.mkdir(exist_ok=True)
    def csv(name,head,rows):put(ev,name+'.csv',head,rows)
    counts=Counter(); nc=Counter(); helpers=Counter(); outside={}; net={}
    pieces=[];layout=[];roms=[];resources=[];timing=[];compile_rows=[];sims=[];nes=[];imgs=[];segments=[];probes=[]
    for v in 'AB':
        d=out/v/'both';cost=d/'nes/cost'
        for mode,*_ in old.MODES:
            n=d/'nes'/mode;a,w,ss,calls=geometry(n,v);pieces.extend(ss)
            baseline=out/'A/both/nes'/mode
            assert sha(baseline/'game.vtl')==PINS[mode]['source_sha'] and sha(baseline/'game.nes')==PINS[mode]['rom_sha']
            if v=='B':assert (n/'game.vtl').read_text()==change((baseline/'game.vtl').read_text())
            roms.append((v,mode,sha(n/'game.vtl'),sha(n/'game.nes')))
            trace=(n/'trace.txt').read_text().splitlines()
            oracle=lambda path:next(l for l in (path/'check.lua').read_text().splitlines() if l.startswith('want='))
            assert oracle(n)==oracle(baseline) and 'VTLXX_MAZE_GAME_COMPLETE' in trace
            nes.extend([v+' '+mode,oracle(n),*[l for l in trace if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]])
            if mode not in ('cost','pad','late'):continue
            lines=(n/'observed.txt').read_text().splitlines()
            fields=lambda s:[state.fields(l) for l in lines if l.startswith(s+' ')]
            for u,(e,h,t) in enumerate(zip(fields('EXACT'),fields('HANDOFF'),fields('WAIT'),strict=True),1):
                assert int(e['net'])==int(e['wall'])-int(e['nmi'])==int(h['bodyCPU'])
                assert t['freshNMI']=='1' and (mode!='late' or int(t['delayNMI'])>=2)
                timing.append((v,mode,u,e['wall'],e['nmi'],e['count'],e['net'],h['minSP'],h['maxDepth'],t['doneClearWall'],t['delayNMI'],t['clearPublishWall'],t['freshNMI']))
                if mode=='cost':net[v,u]=int(e['net'])
        a,w,_,calls=geometry(cost,v)
        sizes={k:a['stops'][k]-p for k,p in a['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        resources.append((v,sum(sizes.values())-shell,shell,a['driverEnd']-a['driver'],a['driverEnd']-a['arena'],24576,*[sizes[k] for k in ('tile','choose','option','move','fire','advance')],(cost/'game.nes').stat().st_size))
        c=(d/'compile.txt').read_text().split();assert c[4]=='WINDOW'
        compile_rows.append([v,*c[:4],*c[5:8],sha(d/'sim/load.stdout')])
        for f in sorted((d/'sim').glob('*.stdout')):
            assert f.read_bytes()==(out/'A/both/sim'/f.name).read_bytes()
            sims.append((v,f.stem,sha(f.with_suffix('.vtl')),sha(f)))
        for build,path in [('raw',d/'raw.map'),('nes',cost/'cross.map')]:
            table=path.read_text().split('Segment list:')[1].split('Exports list')[0]
            for k,b,e,size in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',table,re.M):
                segments.append((v,build,k,b,e,int(size,16)))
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
        seen=set();outside[v]={}
        for r in read(f):
            u=int(r['update']);p=int(r['pc'],16);owner=r['owner'];start=a['entries'][owner];cy=int(r['cycles'])
            assert (u,p) not in seen;seen.add((u,p))
            tag=w.get(p,'other');counts[v,u,tag]+=cy
            if p in calls:nc[v,u,calls[p]]+=int(r['visits'])
            if tag!='other' and r['runtime'] in ('rt_push','rt_store_reg'):helpers[v,u]+=cy
            if tag=='other':
                key=(u,owner,p-start-sum(start<=q<p for q in w))
                assert key not in outside[v];outside[v][key]=r
    assert imgs[0][1:]==imgs[1][1:]
    assert [r[1:] for r in segments if r[0]=='A']==[r[1:] for r in segments if r[0]=='B']
    assert outside['A'].keys()==outside['B'].keys()
    for (u,owner,_),x in outside['A'].items():
        y=outside['B'][u,owner,_]
        assert all(x[k]==y[k] for k in ('owner','opcode','runtime','visits')),(x,y)
        if x['cycles']!=y['cycles']:layout.append([u,owner,x['pc'],y['pc'],x['opcode'],x['visits'],x['cycles'],y['cycles']])
    tags=('setup-move','setup-fire','setup-advance','setup-choose','entry-option','entry-tile','other')
    tot=[]
    for u in (2,1):
        amounts=lambda v:[counts[v,u,k] for k in tags]
        A,B=amounts('A'),amounts('B')
        assert sum(A)==net['A',u] and sum(B)==net['B',u]
        assert sum(A[:-1])=={1:8344,2:1320}[u] and helpers['A',u]=={1:7828,2:1236}[u]
        for v in 'AB':assert (nc[v,u,'tile'],nc[v,u,'option'])==({1:(22,16),2:(6,0)}[u])
        assert A[-1]-B[-1]==sum(int(l[-2])-int(l[-1]) for l in layout if l[0]==u)
        tot.append([u,nc['B',u,'tile'],nc['B',u,'option'],sum(A),sum(B),helpers['A',u],sum(A[:-1]),sum(B[:-1]),sum(A[:-1])-sum(B[:-1]),A[-1]-B[-1],sum(A)-sum(B)])
    csv('roms','variant condition source_sha rom_sha',roms)
    csv('sim','variant case source_sha stdout_sha',sims)
    csv('images','variant raw_sha sim65_sha nes_cross_sha',imgs)
    csv('generated','variant mode owner site section pc bytes code',pieces)
    csv('probes','variant case prefix_depth status expected_stack checked_cells storage_sha',probes)
    csv('resources','variant game shell driver arena_used arena_capacity tile choose option move fire advance container',resources)
    csv('segments','variant build segment start end bytes',segments)
    csv('compile','variant input_sha bytes jsr return cycles entry_SP min_SP output_sha',compile_rows)
    csv('timing','variant mode update wall nmi nmi_count body min_SP max_depth done_clear delay_nmis clear_publish fresh_nmis',timing)
    csv('windows','variant update section cycles',[(v,u,k,counts[v,u,k]) for v in 'AB' for u in (2,1) for k in tags])
    csv('layout','update owner A_pc B_pc opcode visits A_cycles B_cycles',layout)
    csv('totals','update tile_calls option_calls A_body B_body A_helpers A_setup B_setup input_saved layout_saved net_saved',tot)
    (ev/'nes.txt').write_text('\n'.join(nes)+'\n')
    print(tot,resources,compile_rows,flush=True)
