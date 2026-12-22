"""Reconcile the exact game/links, legacy fixtures, and isolated hardware probes."""
import csv,hashlib,os,re,shutil
from collections import Counter,defaultdict
from run_split import base,old,prev,state,sha,read
from inline_geometry import geometry
from compiler_checks import private,index_tails
from runtime_checks import verify

def collect(out):
    ev=out/'evidence';ev.mkdir(exist_ok=True)
    def save(name,header,rows):
        with (ev/(name+'.csv')).open('w',newline='') as f:
            w=csv.writer(f,lineterminator='\n');w.writerow(header.split());w.writerows(rows)
    def digest(rows):
        import json
        return hashlib.sha256(json.dumps(rows,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
    totals={};rawpc={};resources=[];roms=[];timing=[];sims=[];files=[];sections=[];assets=[];symbols=[];checks=[];tails=[];runtime=[];nes=[];argv=[]
    for v in 'AB':
        d=out/v/'both';cost=d/'nes/cost';q=d/'probes';q.mkdir(exist_ok=True)
        for mode,*_ in old.MODES:
            n=d/'nes'/mode
            a,blocks,keys,sites,_=geometry(n,'B')  # both have the #1045 inline game
            roms.append((v,mode,sha(n/'game.vtl'),sha(n/'game.nes')))
            oracle=next(l for l in (n/'check.lua').read_text().splitlines() if l.startswith('want='))
            trace=(n/'trace.txt').read_text().splitlines()
            assert 'VTLXX_MAZE_GAME_COMPLETE' in trace
            nes.extend([v+' '+mode,oracle,*[l for l in trace if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]])
            if mode not in ('cost','late','pad'):continue
            lines=(n/'observed.txt').read_text().splitlines()
            fields=lambda k:[state.fields(l) for l in lines if l.startswith(k+' ')]
            for u,(e,h,t) in enumerate(zip(fields('EXACT'),fields('HANDOFF'),fields('WAIT'),strict=True),1):
                net=int(e['net']);assert net==int(e['wall'])-int(e['nmi'])==int(h['bodyCPU'])
                assert t['freshNMI']=='1' and (mode!='late' or int(t['delayNMI'])>=2)
                timing.append((v,mode,u,e['wall'],e['nmi'],e['count'],net,h['minSP'],h['maxDepth'],t['doneClearWall'],t['delayNMI'],t['freshNMI']))
                if mode=='cost':totals[v,u]=net
        a,blocks,keys,sites,_=geometry(cost,'B')
        sizes={k:a['stops'][k]-p for k,p in a['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        resources.append((v,sum(sizes.values())-shell,shell,a['driverEnd']-a['driver'],a['driverEnd']-a['arena'],24576,(cost/'game.nes').stat().st_size))
        c=(d/'compile.txt').read_text().split();argv.append([v,*c[:4],*c[5:8],sha(d/'sim/load.stdout')])
        for f in sorted((d/'sim').glob('*.stdout')):sims.append((v,f.stem,sha(f.with_suffix('.vtl')),sha(f)))
        # Save exactly the raw linked executable produced by the normal CLI.
        raw=q/'raw-link';raw.mkdir(exist_ok=True)
        wr=raw/'ld65';wr.write_text('#!/usr/bin/env python3\nimport subprocess,shutil,sys\na=sys.argv[1:]\n'+f'subprocess.run([{shutil.which("ld65")!r},*a],check=True)\nshutil.copyfile(a[a.index("-o")+1],{str(raw/"native.bin")!r})\n')
        wr.chmod(0o755)
        prev.native(d/'tree/target/debug/vtlxx6502',raw,'?=42',0,'42',env=dict(os.environ,PATH=str(raw)+os.pathsep+os.environ['PATH']))
        for target,stem,img in [('raw',d/'raw',raw/'native.bin'),('sim65',d/'sim/correctness',d/'sim/correctness.prg'),('nes',cost/'cross',cost/'cross.bin')]:
            text=stem.with_suffix('.map').read_text().split('Segment list:')[1].split('Exports list')[0]
            for k,b,e,size in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',text,re.M):
                sections.append((v,target,k,b,e,int(size,16)))
            assets.append((v,target,img.stat().st_size,sha(img)))
            m=prev.labels(stem.with_suffix('.lbl'));z=m['zp_phase']
            assert all(m[k]==z+o for k,o in [('rt_depth',0),('rt_stack',1),('rt_regs',33),('rt_lhs',85),('rt_rhs',87),('rt_result',89),('rt_input_eof',92)])
            assert 0<=z<=z+32<=255
            peers=sorted((k,j) for k,j in m.items() if 0<=j<=z+99 and not k.startswith('__'))
            for k,j in peers:symbols.append((v,target,k,j))
            if v=='B':
                lo,hi=m['rt_stack_lo'],m['rt_stack_hi'];assert (lo,hi)==(z+1,z+17) and hi+15<=255
                # Capture actual linked instructions, not a relocatable listing.
                im=img.read_bytes()
                if target=='raw':start=m['VTLXX_LOAD']
                elif target=='sim65':start=int.from_bytes(im[8:10],'little');im=im[12:]
                else:start=0x8000;im=(cost/'game.nes').read_bytes()[16:32784]
                code=lambda k,l:im[m[k]-start:m[l]-start]
                word=lambda n:n.to_bytes(2,'little')
                push=bytes([0xa4,z,0xc0,16,0x90,3,0x4c])+word(m['rt_overflow'])+bytes([0x96,hi,0x99])+word(lo)+bytes([0xe6,z,0x60])
                store=bytes([0x8a,0x0a,0xaa,0xa4,z,0xd0,3,0x4c])+word(m['rt_underflow'])+b'\xb9'+word(lo-1)+bytes([0x95,z+33,0xb9])+word(hi-1)+bytes([0x95,z+34,0xc6,z,0x60])
                assert code('rt_push','rt_pop_condition')==push and code('rt_store_reg','rt_load_reg_byte')==store
                files.append([target,z,lo,hi,lo-1,hi-1,z+33,hex(m['rt_push']),push.hex(),hex(m['rt_store_reg']),store.hex()])
        attrib=out/v/'evidence'/f'{v}-attribution.csv'
        if v=='A':assert attrib.read_bytes()==(base.HERE/'evidence/B-attribution.csv').read_bytes()
        else:shutil.copyfile(attrib,ev/'B-attribution.csv')
        rawpc[v]={}
        # Non-overlap: runtime JSR includes entry through RTS, including nested helpers.
        # Separately identify adjacent caller-side single loads; everything else stays in caller-other.
        for row in read(attrib):
            u=int(row['update']);p=int(row['pc'],16);op=blocks[p];fn=row['runtime']
            if fn:key=fn
            elif op[0] in (0xa9,0xa2,0xa5,0xa6):
                nd=p+len(op)
                # Immediate register setup must lead in 1 or 2 loads to the transfer JSR.
                nx=blocks.get(nd,b'')
                if nx and nx[0] in (0xa2,0xa6):nd+=len(nx);nx=blocks.get(nd,b'')
                key='caller-adjacent-load' if nx[:1]==b'\x20' and int.from_bytes(nx[1:],'little') in (m['rt_push'],m['rt_store_reg']) else 'caller-other'
            else:key='caller-other'
            rawpc[v][u,p]=(row['owner'],op[0],key,int(row['visits']),int(row['cycles']))
        rr=verify(d,v)
        # Publish raw-byte samples for every distinct depth and output/failure; full sweep regenerates via runner.
        runtime.extend(r for r in rr if not re.fullmatch(r'(?:rt_load_storage(?:_low|_high)?|write)\d+',r[1]) or r[1].endswith('255'))
        subs=private(d,v);tt=index_tails(d,v);tails+=tt
        for name,rs in zip(('direct-runtime','game-private','static-index','index-diagnostics','stack-free-seed','seed-diagnostics','seed-owner','index-owner'),[rr,*subs,tt],strict=True):
            checks.append([v,name,len(rs),digest(rs)])
    for t in ('raw','sim65','nes'):
        aliases=lambda v:{k:j for variant,target,k,j in symbols if variant==v and target==t}
        a,b=aliases('A'),aliases('B')
        assert b==dict(a,rt_stack_lo=a['rt_stack'],rt_stack_hi=a['rt_stack']+16)
    assert rawpc['A'].keys()==rawpc['B'].keys()
    ledger=defaultdict(Counter);layout=[]
    for key,x in rawpc['A'].items():
        u,p=key;y=rawpc['B'][key]
        assert x[:4]==y[:4]
        for v,r in [('A',x),('B',y)]:
            owner,op,k,n,cy=r;ledger[v,u,k]['visits']+=n;ledger[v,u,k]['cycles']+=cy
        if x[2].startswith('caller') and x[-1]!=y[-1]:layout.append((u,f'{p:04x}',*x,y[-1]))
    detail=[]
    for u in (2,1):
        names=sorted(k for v,j,k in ledger if v=='A' and j==u)
        for k in names:
            x,y=[ledger[v,u,k] for v in 'AB']
            detail.append([u,k,x['visits'],x['cycles'],y['cycles'],x['cycles']-y['cycles']])
        for v in 'AB':assert sum(ledger[v,u,k]['cycles'] for k in names)==totals[v,u]
    save('costs','update group visits cycles_A cycles_B saved',detail)
    save('layout','update pc owner opcode group visits cycles_A cycles_B',layout)
    save('images','variant link bytes sha256',assets);save('segments','variant link segment start end bytes',sections)
    save('symbols','variant link zp_symbol address',symbols);save('linked-code','link phase low high low_minus1 high_minus1 regs push_address push_hex store_address store_hex',files)
    save('resources','variant game shell driver arena_used arena_capacity rom',resources)
    save('compile','variant input_sha bytes jsr return cycles entry_SP min_SP output_sha',argv)
    save('roms','variant mode source_sha rom_sha',roms);save('sim','variant case source_sha stdout_sha',sims)
    save('timing','variant mode update wall nmi count body minSP value_depth done_clear delay_NMIs fresh_NMI',timing)
    save('checks','variant family cases canonical_rows_sha256',checks)
    save('runtime','variant case helper depth_before depth_after status io_calls serial_out_hex physical32_hex',runtime)
    save('index-owner','variant length active available run depth index status reason published template_hex',tails)
    (ev/'nes.txt').write_text('\n'.join(nes)+'\n')
    print('cycles',totals,'resources',resources,flush=True)
