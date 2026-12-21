"""Attribute two fixed turns using measured, disjoint instruction windows."""
import os, json, re, shutil, subprocess as sp
from pathlib import Path
from collections import Counter
from run_static import HERE, PREV, BASE, VARIANTS, PINS, read, put, prev, old, sha
from run_load import state
from static_checks import expected, payload, backend, exercise, failures, links
from probes_const import invoke, frame
SITE=[('XCOL',256,'W'),('MAZE',224,'T')]

def discover(n,v):
    m=prev.labels(n/'cross.lbl');addr=json.loads((n/'addresses.json').read_text())
    rom=(n/'game.nes').read_bytes()[16:32784]
    source=(n/'game.vtl').read_text()
    hits=[]
    for name,l,reg in SITE:
        b=bytes(map(int,re.search(r'\.'+name+r'\s*:=\s*\[([^\]]+)\]',source)[1].split()))
        assert len(b)==l
        offsets=[p+32768 for p in range(addr['arena']-32768,addr['entries']['tile']-32768) if rom.startswith(b,p)]
        assert len(offsets)==1
        base=offsets[0];code=expected(m,l,base,v=='inline');start=addr['entries']['tile'];end=addr['stops']['tile']
        pcs=[p for p in range(start,end) if rom.startswith(code,p-32768)]
        assert len(pcs)==1,(v,name,pcs);pc=pcs[0]
        rr=m['rt_regs']+2*(ord(reg)-65)
        assert rom[pc-32768-7:pc-32768]==bytes([0xa5,rr,0xa6,rr+1,0x20])+m['rt_push'].to_bytes(2,'little')
        hits.append((pc,code,base))
    return hits,addr,m

def indices(n,hits):
    src=(n/'observed.lua').read_text()
    for i,(pc,code,base) in enumerate(hits):
        src+=f'''
at({pc},function()
 if finished or taken or not active then return end
 local d=rd(depth); assert(d>0)
 local k=rd(depth+1+2*(d-1)); assert(rd(depth+2+2*(d-1))==0)
 emu.log(('IDX %d {i} %d'):format(turn,k))
end)
'''
    script=n/'index.lua';script.write_text(src)
    logs=prev.nesrun.run(os.environ['MESEN_AGENT'],n/'game.nes',script,90,marker='VTLXX_MAZE_GAME_COMPLETE',timeout=60)
    seen={}
    for obj in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()):
        if obj['event']=='lua_log':
            for line in obj['text'].splitlines():
                if line.startswith('IDX '):
                    u,i,k=map(int,line.split()[1:]);seen.setdefault((u,i),[]).append(k)
    assert sorted((k,len(x)) for k,x in seen.items())==[((1,0),22),((1,1),22),((2,0),6),((2,1),6)]
    return seen

def analyze(out):
    seen=[]; hs=[]; addrs=[]; traces=[]; allrom=[]; local=[]; layout=[]; totals=[]; ins=[]
    for v in VARIANTS:
        for mode,*_ in old.MODES:
            n=out/v/'both/nes'/mode
            h,a,m=discover(n,v)
            for (name,_,_), (p,code,b) in zip(SITE,h):
                allrom.append([v,mode,name,f'{b:04x}',f'{p:04x}',code.hex(),f'{m["rt_underflow"]:04x}',f'{m["rt_static_bounds"]:04x}' if v=='inline' else ''])
            if mode=='cost':
                hs.append(h);addrs.append(a);seen.append(indices(n,h))
        traces.append({(int(r['update']),int(r['pc'],16)):r for r in read(out/v/'evidence/both-attribution.csv')})
    assert seen[0]==seen[1]
    marked=[set(),set()]
    for t in (2,1):
        savings=0; savings0=0; ix_cost=[]; ring=[]
        for k,v in enumerate(VARIANTS):
            tr=traces[k]; ix=0; subtotal=0
            for i,(p,c,b) in enumerate(hs[k]):
                n=SITE[i][1]; idx=seen[k][t,i]; count=len(idx); csum=0
                ix+=sum(int(tr[t,pc]['cycles']) for pc in (p-7,p-5,p-3))
                for pc in range(p,p+len(c)):
                    if (t,pc) not in tr:continue
                    r=tr[t,pc]; marked[k].add((t,pc));cost=int(r['cycles']);csum+=cost
                    assert r['owner']=='tile' and int(r['visits'])==count
                    op=int(r['opcode'],16);extra=0
                    if k and op in (0xd0,0xf0,0x90):
                        extra=count*int((pc+2)//256!=(pc+5)//256);assert cost==3*count+extra
                    if k and op==0xb9:
                        extra=sum((b&255)+j>=256 for j in idx);assert cost==4*count+extra
                    ins.append([v,t,SITE[i][0],f'{pc:04x}',f'{op:02x}',r['runtime'],count,cost,extra])
                basecost=(33 if n==256 else 38) if k else (132 if n==256 else 142)
                pg=csum-count*basecost
                assert pg==sum(x[-1] for x in ins if x[:3]==[v,t,SITE[i][0]])
                local.append([v,t,SITE[i][0],f'{b:04x}',f'{p:04x}',len(c),count,' '.join(map(str,idx)),basecost,pg,csum])
                subtotal+=csum
            if k:savings=savings0-subtotal
            else:savings0=subtotal
            ix_cost.append(ix)
            ring.append(sum(int(r['cycles']) for (u,_),r in tr.items() if u==t and r['runtime'] in ('rt_load_storage_low','rt_load_storage_high')))
        assert ix_cost[0]==ix_cost[1] and ring==[126,126]
        for (u,p),x in traces[0].items():
            if u!=t or (u,p) in marked[0]:continue
            own=x['owner'];q=p+addrs[1]['entries'][own]-addrs[0]['entries'][own]
            if own=='tile':
                q+=sum(len(hs[1][i][1])-len(c) for i,(src,c,_) in enumerate(hs[0]) if p>=src+len(c))
            y=traces[1][u,q];assert (u,q) not in marked[1]
            assert all(x[f]==y[f] for f in ('owner','opcode','runtime','category','visits')),(x,y)
            marked[1].add((u,q))
            if x['cycles']!=y['cycles']:layout.append([u,own,f'{p:04x}',f'{q:04x}',x['opcode'],x['runtime'],x['visits'],x['cycles'],y['cycles']])
        ab=[sum(int(r['cycles']) for (u,_),r in tr.items() if u==t) for tr in traces]
        outside=sum(int(r[-2])-int(r[-1]) for r in layout if r[0]==t)
        assert ab[0]-ab[1]==savings+outside
        totals.append([t,*ab,savings,outside,ab[0]-ab[1],*ix_cost,*ring])
    assert set(traces[1])==marked[1]
    return allrom,local,ins,layout,totals

def raw(d,v):
    m=prev.labels(d/'raw.lbl');cli=d/'tree/target/debug/vtlxx6502';rows=[];start=m['cc_arena']
    for length in (0,1,224,255,256,257):
        b=payload(length);p=start+3
        table='.DATA := ['+' '.join(map(str,b))+']\n'
        prog='&=get [ ~=.DATA(0) ]\n'
        # JMP over payload; first chunk RTS, procedure's literal push, actual
        # read and RTS. Test against actual linked, public raw CLI output.
        code=expected(m,length,p,v=='inline')
        stream=b'\x4c'+(p+length).to_bytes(2,'little')+b+b'\x60\xa9\x00\xa2\x00\x20'+m['rt_push'].to_bytes(2,'little')+code+b'\x60'
        s=d/'probes/raw.vtl';s.write_text(table+prog+' '.join(f'$=:({start+i})' for i in range(len(stream))))
        r=sp.run([cli,s,'--seed','1234','--cycle-limit','200000000'],capture_output=True)
        assert (r.returncode,r.stdout)==(0,stream),(length,r.returncode,r.stderr,r.stdout[:30],stream[:30])
        rows.append([v,'native',length,f'{p:04x}',f'{p+length+8:04x}',code.hex(),f'{m["rt_underflow"]:04x}',f'{m["rt_static_bounds"]:04x}' if v=='inline' else ''])
    return rows

def collect(out):
    ev=out/'evidence';ev.mkdir(exist_ok=True)
    allrom,loc,ins,layout,totals=analyze(out)
    seg=[];res=[];timing=[];rom=[];art=[];sim=[];nes=[];comp=[];probes=[];syntax=[];tails=[];rawrows=[];targets=[]
    for v in VARIANTS:
        d=out/v/'both';cost=d/'nes/cost'; hh,a,m=discover(cost,v)
        for mode,*_ in old.MODES:
            n=d/'nes'/mode;ss=sha(n/'game.vtl');rs=sha(n/'game.nes')
            assert ss==PINS[mode][0] and (v!='base' or rs==PINS[mode][1]);rom.append([v,mode,ss,rs])
            nes.extend([v+' '+mode,*[l for l in (n/'check.lua').read_text().splitlines() if l.startswith('want=')],*[l for l in (n/'trace.txt').read_text().splitlines() if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]])
            if mode in ('cost','late','pad'):
                logs=(n/'observed.txt').read_text().splitlines()
                by=lambda tag:[state.fields(l) for l in logs if l.startswith(tag+' ')]
                for t,(e,w,h) in enumerate(zip(by('EXACT'),by('WAIT'),by('HANDOFF'),strict=True),1):
                    assert int(e['net'])==int(e['wall'])-int(e['nmi'])==int(h['bodyCPU'])
                    assert w['freshNMI']=='1' and (mode!='late' or int(w['delayNMI'])>=2)
                    timing.append([v,mode,t,e['wall'],e['nmi'],e['count'],e['net'],h['minSP'],h['maxDepth'],w['doneClearWall'],w['delayNMI'],w['clearPublishWall'],w['freshNMI']])
        sizes={j:a['stops'][j]-p for j,p in a['entries'].items()}
        shell=sum(sizes[j] for j in ('notify','enable','begin','done','sync','sample','turn'))
        res.append([v,sum(sizes.values())-shell,shell,a['driverEnd']-a['driver'],a['driverEnd']-a['arena'],24576,(cost/'game.nes').stat().st_size,sha(cost/'game.nes')])
        cc=(d/'compile.txt').read_text().split();assert cc[4]=='WINDOW';comp.append([v,*cc[:4],*cc[5:8],sha(d/'sim/load.stdout')])
        for link,path in [('native',d/'raw.map'),('nes',cost/'cross.map')]:
            text=path.read_text().split('Segment list:')[1].split('Exports list')[0]
            for name,s,e,n in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',text,re.M):seg.append([v,link,name,s,e,int(n,16)])
        ns={r[2]:r[-1] for r in seg if r[:2]==[v,'nes']}
        targets.append((cost/'cross.bin').read_bytes()[sum(ns[t] for t in ('HOST_ENTRY','HOST_CODE','HOST_RODATA')):])
        assert len(targets[-1])==ns['TARGET_CODE']+ns['TARGET_RODATA']
        for f in sorted((d/'sim').glob('*.stdout')):sim.extend([v+' '+f.name,f.read_text().rstrip()])
        shutil.copyfile(out/v/'evidence/both-attribution.csv',ev/(v+'-attribution.csv'))
        tails.extend(backend(d,v));a,b=exercise(d,v);probes.extend(a);syntax.extend(b);rawrows.extend(raw(d,v))
        for f in [d/'tree/crates/vtlxx/6502'/p for p in ('frontend/basic.s','compiler/emitter.s','runtime/state.s')]+[d/'sim/correctness.prg',cost/'cross.bin',d/'raw.lbl']:
            art.append(f'{sha(f)}  {f.relative_to(out)}')
    assert targets[0]==targets[1]
    for f in (PREV/'compiler.patch',HERE/'compiler.patch',HERE.parent/'byte-first-875/distance/distance.vtl'):
        art.append(f'{sha(f)}  {f.relative_to(HERE.parents[1])}')
    for k in ('MESEN_AGENT','MESEN_ARCHIVE'):art.append(f'{sha(Path(os.environ[k]))}  {k}')
    for cmd in ('python3','cargo','rustc','ca65','ld65','sim65'):
        path=Path(shutil.which(cmd)) if cmd not in ('rustc','cargo') else Path(sp.check_output(['rustup','which',cmd],text=True).strip())
        art.append(f'{sha(path)}  {cmd} {sp.check_output([cmd,"-V" if cmd in ("ca65","ld65","sim65") else "--version"],stderr=sp.STDOUT,text=True).strip()}')
    for fn,header,data in [
      ('rom-sites','variant condition table base pc generated_hex underflow bounds_if_exported',allrom),
      ('fatal-windows','length index depth begin end payload status nominal branch_pages data_pages cycles entry_SP min_SP',failures(out/'inline/both')),
      ('linked-entries','build role symbol_or_listing address_and_code',links(out/'inline/both')),
      ('raw-sites','variant link length base pc generated_hex underflow bounds_if_exported',rawrows),
      ('local','variant update table base pc bytes calls indices nominal page_cycles cycles',loc),
      ('instructions','variant update table pc opcode runtime visits cycles page_cycles',ins),
      ('layout','update owner A_pc B_pc opcode runtime visits A_cycles B_cycles',layout),
      ('totals','update A_body B_body read_saved layout_saved saved A_index B_index A_mutable_load B_mutable_load',totals),
      ('resources','variant game_bytes shell_bytes driver_bytes arena_used arena_capacity rom_size cost_sha',res),
      ('segments','variant link segment start end bytes',seg),('roms','variant condition source_sha rom_sha',rom),
      ('timing','variant mode update wall nmi nmi_count body min_SP max_depth done_clear delay_nmis clear_publish fresh_nmis',timing),
      ('compile','variant source_sha input_bytes jsr return cycles entry_SP_dec min_SP_dec output_sha',comp),
      ('values','variant length index initial_depth status checked_state_sha',probes),
      ('syntax','variant source_or_case status output_or_reason',syntax),
      ('tails','variant length active remaining execute_depth0 status cc_status published tail40',tails)]:
        put(ev,fn+'.csv',header,data)
    for fn,data in [('sim.txt',sim),('nes.txt',nes),('hashes.txt',art)]:(ev/fn).write_text('\n'.join(data)+'\n')
    print('totals',totals,'resources',res)
