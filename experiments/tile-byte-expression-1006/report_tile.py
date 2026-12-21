"""Reconcile disjoint emitted-PC windows with NES CPU time; no extrapolation."""
from collections import Counter
import os, re, shutil
from pathlib import Path
import subprocess as sp
from run_tile import HERE, ROOT, STATIC, SRC, PINS, change, prev, old, read, put, sha, state
from static_report import discover, indices
from tile_checks import sweep, probe, MAP

def geometry(n,v):
    hits,a,m=discover(n,'inline')
    im=(n/'game.nes').read_bytes()[16:32784]
    at=lambda p,n:im[p-32768:p-32768+n]
    word=lambda x:x.to_bytes(2,'little')
    jsr=lambda k:b'\x20'+word(m[k])
    reg=lambda k:m['rt_regs']+2*(ord(k)-65)
    rd=lambda k:bytes([0xa5,reg(k),0xa6,reg(k)+1])+jsr('rt_push')
    store=lambda k:bytes([0xa2,ord(k)-65])+jsr('rt_store_reg')
    parts=[('argV',store('V')),('argW',store('W'))]
    if v=='A':
        parts+=[('expr',rd('V')+bytes.fromhex('a9f0a200')+jsr('rt_push')+jsr('rt_and'))]
    parts += [('pushX',rd('W')),('XCOL',hits[0][1])]
    if v=='A':parts+=[('expr',jsr('rt_add'))]
    parts += [('storeT',store('T'))]
    if v=='B':parts+=[('expr',bytes([0xa5,reg('V'),0x29,240,0x05,reg('T'),0x85,reg('T')]))]
    parts += [('pushT',rd('T')),('MAZE',hits[1][1]),('return',b'\x60')]
    p=a['entries']['tile']; windows={}
    bypart=[]
    for tag,code in parts:
        assert at(p,len(code))==code,(v,tag,hex(p),at(p,len(code)).hex(),code.hex())
        if tag in ('XCOL','MAZE'):assert p==hits[tag=='MAZE'][0]
        bypart.append([v,n.name,tag,f'{p:04x}',code.hex()])
        windows.update(dict.fromkeys(range(p,p+len(code)),tag));p+=len(code)
    assert p==a['stops']['tile']
    # NMI handler saves all three registers, calls only the notification writer,
    # restores Y/X/A, then RTI restores P and the interrupted PC.
    irq=a['nmi'];notify=a['entries']['notify']
    assert at(irq,14)==bytes.fromhex('488a48984820')+word(notify)+bytes.fromhex('68a868aa6840')
    assert irq+13==a['rti'] and at(notify,6)==bytes.fromhex('a9018d100660')
    return hits,a,windows,bypart

def collect(out):
    ev=out/'evidence';ev.mkdir(exist_ok=True)
    variants=('A','B'); tr={}; parts=[];roms=[]; timing=[];comp=[];res=[];segs=[]
    inputs=[]; totals=[]; counts=Counter(); layout=[]; loc=[]; sim=[];nes=[];probes=[];hashes=[]
    indexes={};addr={}; windows={}; resident={}
    for v in variants:
        d=out/v/'both'; cost=d/'nes/cost'
        for mode,*_ in old.MODES:
            n=d/'nes'/mode
            h,a,w,bs=geometry(n,v);parts+=bs
            p=n/'game.vtl';r=n/'game.nes'
            A=out/'A/both/nes'/mode
            assert sha(A/'game.vtl')==PINS[mode]['source_sha'] and sha(A/'game.nes')==PINS[mode]['rom_sha']
            if v=='B':assert p.read_bytes()==change((A/'game.vtl').read_text()).encode()
            roms.append([v,mode,sha(p),sha(r)])
            t=(n/'trace.txt').read_text().splitlines()
            want=next(l for l in (n/'check.lua').read_text().splitlines() if l.startswith('want='))
            assert want==next(l for l in (A/'check.lua').read_text().splitlines() if l.startswith('want='))
            assert 'VTLXX_MAZE_GAME_COMPLETE' in t
            nes += [v+' '+mode,want,*[l for l in t if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]]
            if mode in ('cost','late','pad'):
                log=(n/'observed.txt').read_text().splitlines()
                fields=lambda tag:[state.fields(l) for l in log if l.startswith(tag+' ')]
                for u,(e,wait,hand) in enumerate(zip(fields('EXACT'),fields('WAIT'),fields('HANDOFF'),strict=True),1):
                    assert int(e['net'])==int(e['wall'])-int(e['nmi'])==int(hand['bodyCPU'])
                    assert wait['freshNMI']=='1' and (mode!='late' or int(wait['delayNMI'])>=2)
                    timing.append([v,mode,u,e['wall'],e['nmi'],e['count'],e['net'],hand['minSP'],hand['maxDepth'],wait['doneClearWall'],wait['delayNMI'],wait['clearPublishWall'],wait['freshNMI']])
            if mode=='cost':
                indexes[v]=indices(n,h);addr[v]=a;windows[v]=w
        a=addr[v]; sizes={k:a['stops'][k]-p for k,p in a['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        res.append([v,sum(sizes.values())-shell,shell,a['driverEnd']-a['driver'],a['driverEnd']-a['arena'],24576,sha(cost/'game.nes')])
        cc=(d/'compile.txt').read_text().split(); assert cc[4]=='WINDOW'
        comp.append([v,*cc[:4],*cc[5:8],sha(d/'sim/load.stdout')])
        for n in sorted((d/'sim').glob('*.stdout')):
            assert n.read_bytes()==(out/'A/both/sim'/n.name).read_bytes()
            sim+=[v+' '+n.name,n.read_text().rstrip()]
            f=n.with_suffix('.vtl'); inputs.append([v,n.stem,sha(f),sha(n)])
        for link,path in [('raw',d/'raw.map'),('nes',cost/'cross.map')]:
            table=path.read_text().split('Segment list:')[1].split('Exports list')[0]
            for name,start,end,size in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',table,re.M):
                segs.append([v,link,name,start,end,int(size,16)])
        # Collect the actual public native CLI link without changing any input.
        raw=d/'probes/raw-link';raw.mkdir(parents=True,exist_ok=True)
        wrapper=raw/'ld65'
        wrapper.write_text('#!/usr/bin/env python3\nimport shutil, subprocess, sys\n'
                           +f"args=sys.argv[1:];subprocess.run([{shutil.which('ld65')!r},*args],check=True)\n"
                           +f"shutil.copyfile(args[args.index('-o')+1],{str(raw/'native.bin')!r})\n")
        wrapper.chmod(0o755)
        prev.native(d/'tree/target/debug/vtlxx6502',raw,'?=42',0,'42',
                    env=dict(os.environ,PATH=str(raw)+os.pathsep+os.environ['PATH']))
        resident[v]=[sha(raw/'native.bin'),sha(d/'sim/correctness.prg'),sha(cost/'cross.bin')]
        hashes.append(f"{resident[v][0]}  {v}/both/probes/raw-link/native.bin")
        probes+=probe(d,v)
        f=out/v/'evidence'/f'{v}-attribution.csv'
        shutil.copyfile(f,ev/f'{v}-attribution.csv')
        tr[v]={(int(r['update']),int(r['pc'],16)):r for r in read(f)}
        for f in [d/'sim/correctness.prg',cost/'cross.bin',d/'tree/crates/vtlxx/6502/frontend/basic.s',d/'tree/crates/vtlxx/6502/compiler/emitter.s',d/'tree/crates/vtlxx/6502/runtime/state.s']:
            hashes.append(f'{sha(f)}  {f.relative_to(out)}')
    assert resident['A']==resident['B'] and indexes['A']==indexes['B']
    assert [r[1:] for r in segs if r[0]=='A']==[r[1:] for r in segs if r[0]=='B']
    for u in (2,1):
        other={}
        for v in variants:
            ww=windows[v];aa=addr[v]
            h,_,_,_=geometry(out/v/'both/nes/cost',v)
            other[v]={}
            for (turn,p),r in tr[v].items():
                if turn!=u:continue
                tag=ww[p] if r['owner']=='tile' else 'outside'
                counts[u,v,tag]+=int(r['cycles'])
                if tag=='outside':
                    other[v][r['owner'],p-aa['entries'][r['owner']]]=r
            for i,tag in enumerate(('XCOL','MAZE')):
                pc,code,base=h[i];ix=indexes[v][u,i]; n=len(ix)
                br=0;data=0
                for (turn,p),r in tr[v].items():
                    if turn!=u or ww.get(p)!=tag:continue
                    assert int(r['visits'])==n
                    op=int(r['opcode'],16);cy=int(r['cycles'])
                    if op in (0xd0,0xf0,0x90):
                        extra=n*int((p+2)//256!=(p+5)//256);assert cy==3*n+extra;br+=extra
                    if op==0xb9:
                        extra=sum((base&255)+k>=256 for k in ix);assert cy==4*n+extra;data+=extra
                measured=counts[u,v,tag]
                assert measured==(33 if i==0 else 38)*n+br+data
                loc.append([u,v,tag,f'{pc:04x}',f'{base:04x}',' '.join(map(str,ix)),n,br,data,measured])
        assert set(other['A'])==set(other['B'])
        for key,x in other['A'].items():
            y=other['B'][key]
            assert all(x[k]==y[k] for k in ('owner','opcode','runtime','category','visits')),(x,y)
            if x['cycles']!=y['cycles']:layout.append([u,key[0],x['pc'],y['pc'],x['opcode'],x['runtime'],x['visits'],x['cycles'],y['cycles']])
        ab=[sum(int(r['cycles']) for (turn,_),r in tr[v].items() if turn==u) for v in variants]
        assert ab==[int(next(t[6] for t in timing if t[:3]==[v,'cost',u])) for v in variants]
        tags=sorted({tag for t,v,tag in counts if t==u});diff=lambda k:counts[u,'A',k]-counts[u,'B',k]
        savings=diff('expr');outside=diff('outside');reads=diff('XCOL')+diff('MAZE')
        assert sum(diff(k) for k in tags)==ab[0]-ab[1]==savings+outside+reads
        assert outside==sum(int(r[-2])-int(r[-1]) for r in layout if r[0]==u)
        n=len(indexes['A'][u,0]);assert [counts[u,v,'expr'] for v in variants]==[374*n,11*n]
        totals.append([u,n,*ab,savings,reads,outside,ab[0]-ab[1]])
    for f in (SRC,MAP,STATIC/'compiler.patch',STATIC/'evidence/roms.csv'):
        hashes.append(f'{sha(f)}  {f.relative_to(ROOT)}')
    for k in ('MESEN_AGENT','MESEN_ARCHIVE'):hashes.append(f'{sha(Path(os.environ[k]))}  {k}')
    for cmd in ('python3','cargo','rustc','ca65','ld65','sim65'):
        path=Path(shutil.which(cmd)) if cmd not in ('rustc','cargo') else Path(sp.check_output(['rustup','which',cmd],text=True).strip())
        version=sp.check_output([cmd,'-V' if cmd in ('ca65','ld65','sim65') else '--version'],stderr=sp.STDOUT,text=True).strip()
        hashes.append(f'{sha(path)}  {cmd} {version}')
    for file,head,rows in [
        ('roms','variant condition source_sha rom_sha',roms),('generated','variant condition piece pc hex',parts),
        ('sim','variant case input_sha output_sha',inputs),('resources','variant game_bytes shell_bytes driver_bytes arena_used arena_capacity cost_sha',res),
        ('segments','variant build segment start end bytes',segs),('compile','variant input_sha bytes jsr return cycles entry_SP min_SP output_sha',comp),
        ('timing','variant mode update wall nmi nmi_count body min_SP max_depth done_clear delay_nmis clear_publish fresh_nmis',timing),
        ('probes','variant prefix args_hex status live_cells_hex W V T checked_sha',probes),('host','XCOL MAZE coordinates walls passages',[sweep()]),
        ('reads','update variant table pc base indices calls branch_page_cycles data_page_cycles cycles',loc),
        ('windows','update variant piece cycles',[[*k,v] for k,v in sorted(counts.items())]),
        ('layout','update owner A_pc B_pc opcode runtime visits A_cycles B_cycles',layout),
        ('totals','update calls A_body B_body expression_saved read_layout_saved outside_layout_saved total_saved',totals)]:
        put(ev,file+'.csv',head,rows)
    for fn,rows in [('sim.txt',sim),('nes.txt',nes),('hashes.txt',hashes)]: (ev/fn).write_text('\n'.join(rows)+'\n')
    print(totals,res,comp,flush=True)
