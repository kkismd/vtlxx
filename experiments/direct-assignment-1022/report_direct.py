"""Compare each measured site's bytes/time and translate the other PCs by owner."""
from collections import Counter
from pathlib import Path
import os
import re
import json
import shutil
import subprocess as sp
from run_direct import HERE, PREV, FIXED,VARIANTS,PINS,read,put,prev,old,sha
from run_load import state
from report_const import SITES as CONST
from checks import template,checks,fallback,diagnostics,tails,rust

COPY=[('step',131,'E=C',0xa60c),('nearest',159,'U=G',0xa784)]
SITES=sorted(CONST+COPY,key=lambda r:r[-1])
def measure_sites(out):
    dirs=[out/v/'both/nes/cost' for v in VARIANTS]
    labels=[prev.labels(d/'cross.lbl') for d in dirs]
    prgs=[(d/'game.nes').read_bytes()[16:32784] for d in dirs]
    maps=[json.loads((d/'addresses.json').read_text()) for d in dirs]
    def bytes_at(k,p,n):return prgs[k][p-0x8000:p-0x8000+n]
    traces=[{(int(r['update']),int(r['pc'],16)):r for r in read(out/v/'evidence/both-attribution.csv')} for v in VARIANTS]
    used=[set(),set()]; points={}; rows=[];rest=[];totals=[]
    text=(HERE.parent/'byte-first-875/distance/distance.vtl').read_text().splitlines()
    for owner,line,stmt,p in SITES:
        assert stmt in text[line-1].split()
        dst,src=stmt.split('='); copy=src.isalpha(); dest=ord(dst)-65
        value=ord(src)-65 if copy else int(src)
        code=[template(m,dest,value,copy,k==1) for k,m in enumerate(labels)]
        assert bytes_at(0,p,len(code[0]))==code[0]
        hits=[pc for pc in range(maps[1]['entries'][owner],maps[1]['stops'][owner]-len(code[1])+2) if bytes_at(1,pc,len(code[1]))==code[1]]
        assert len(hits)==1,(stmt,hits)
        q=hits[0];points[(owner,p)]=q
        for turn in (1,2):
            visited=[];cycles=[]
            for k,(pc,offsets) in enumerate([(p,([0,2,4,7,9] if copy else [0,3,5,7,9])),(q,[0,2,4,6])]):
                keys=[(turn,pc+i) for i in offsets]
                w=[traces[k].get(key) for key in keys]
                if not any(w):visited.append(0);cycles.append(0);continue
                assert all(r and r['category']=='other' and r['owner']==owner and r['visits']==w[0]['visits'] for r in w)
                assert [r['opcode'] for r in w]==[f'{code[k][i]:02x}' for i in offsets]
                used[k].update(keys)
                visited.append(int(w[0]['visits']));cycles.append(sum(int(r['cycles']) for r in w))
            n=visited[0];assert visited[1]==n and cycles==[n*(111 if copy else 31),n*(12 if copy else 10)]
            rows.append([turn,'copy' if copy else 'const',owner,line,stmt,f'{p:04x}',f'{q:04x}',*map(bytes.hex,code),n,*cycles])
    # Remaining source-body PC correspondence: owner start relocation + 4 B
    # removed at each earlier *changed* instruction in this specific owner.
    for (turn,p),x in sorted(traces[0].items()):
        if (turn,p) in used[0]:continue
        owner=x['owner']
        q=maps[1]['entries'][owner]+p-maps[0]['entries'][owner]-4*sum(1 for o,pc in points if owner==o and pc<p)
        y=traces[1][turn,q]; assert (turn,q) not in used[1]
        used[1].add((turn,q))
        assert all(x[f]==y[f] for f in ('owner','category','opcode','runtime','visits'))
        if x['cycles']!=y['cycles']:rest.append([turn,owner,hex(p),hex(q),x['opcode'],x['visits'],x['cycles'],y['cycles']])
    assert set(traces[1])==used[1]
    for t in (1,2):
        costs=[sum(int(r['cycles']) for (u,p),r in w.items() if u==t) for w in traces]
        totals_by_type=[]
        for label,want in [('const',27 if t==1 else 12),('copy',1 if t==1 else 4)]:
            s=[r for r in rows if r[0]==t and r[1]==label]
            assert sum(r[-3] for r in s)==want
            totals_by_type.append(sum(r[-2]-r[-1] for r in s))
        residual=sum(int(r[-2])-int(r[-1]) for r in rest if r[0]==t)
        assert costs[0]-costs[1]==sum(totals_by_type)+residual
        totals.append([t,*costs,*totals_by_type,residual,costs[0]-costs[1]])
    return rows,rest,totals

def collect(out):
    ev=out/'evidence';ev.mkdir(exist_ok=True)
    sites,diff,totals=measure_sites(out)
    resource=[];segments=[];timing=[];roms=[];compile_data=[];sim=[];nes=[];probe=[];diagnostic=[];legacy=[];tail=[];art=[]
    for k,v in enumerate(VARIANTS):
        d=out/v/'both'
        for suffix in ('attribution.csv','windows.txt','sites.csv','categories.csv'):
            shutil.copyfile(out/v/'evidence'/('both-'+suffix),ev/(v+'-'+suffix))
        for mode,*_ in old.MODES:
            n=d/'nes'/mode
            assert sha(n/'game.vtl')==PINS[mode,'game.vtl']
            if not k:assert sha(n/'game.nes')==PINS[mode,'game.nes']
            roms.append([v,mode,sha(n/'game.vtl'),sha(n/'game.nes')])
            nes.extend([v+' '+mode,*[l for l in (n/'check.lua').read_text().splitlines() if l.startswith('want=')],
                     *[l for l in (n/'trace.txt').read_text().splitlines() if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]])
            if mode in ('cost','pad','late'):
                lines=(n/'observed.txt').read_text().splitlines()
                groups=[[state.fields(l) for l in lines if l.startswith(tag+' ')] for tag in ('EXACT','WAIT','HANDOFF')]
                assert all(len(vals)==2 for vals in groups)
                for t,(e,w,h) in enumerate(zip(*groups),1):
                    assert int(e['net'])==int(e['wall'])-int(e['nmi'])==int(h['bodyCPU'])
                    assert int(w['freshNMI'])==1 and (mode!='late' or int(w['delayNMI'])>=2)
                    timing.append([v,mode,t,e['wall'],e['nmi'],e['count'],e['net'],h['minSP'],h['maxDepth'],w['doneClearWall'],w['delayNMI'],w['clearPublishWall'],w['freshNMI']])
        cost=d/'nes/cost';m=json.loads((cost/'addresses.json').read_text())
        sizes={key:m['stops'][key]-p for key,p in m['entries'].items()}
        shell=sum(sizes[key] for key in ('notify','enable','begin','done','sync','sample','turn'))
        resource.append([v,sum(sizes.values())-shell,shell,m['driverEnd']-m['driver'],m['driverEnd']-m['arena'],24576,(cost/'game.nes').stat().st_size,sha(cost/'game.nes')])
        for link,path in [('native',d/'raw.map'),('nes',cost/'cross.map')]:
            material=path.read_text().split('Segment list:')[1].split('Exports list')[0]
            for seg,a,b,num in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',material,re.M):
                segments.append([v,link,seg,a,b,int(num,16)])
        for f in sorted((d/'sim').glob('*.stdout')):
            sim.extend([v+' '+f.name,f.read_text().rstrip()])
        cp=(d/'compile.txt').read_text().split(); assert cp[4]=='WINDOW'
        compile_data.append([v,*cp[:4],cp[5],sha(d/'sim/load.stdout')])
        for f in (d/'tree/crates/vtlxx/6502/frontend/basic.s',d/'tree/crates/vtlxx/6502/compiler/emitter.s',d/'tree/crates/vtlxx/6502/runtime/state.s',d/'sim/correctness.prg',cost/'cross.bin'):
            art.append(f'{sha(f)}  {f.relative_to(out)}')
        legacy.extend(fallback(d,v));probe.extend(checks(d,v));diagnostic.extend(diagnostics(d,v));tail.extend(tails(d,v))
    assert resource[1][1]-resource[0][1]==-64
    for name,header,rows in [
        ('sites','update kind owner line statement baseline_pc candidate_pc baseline_hex candidate_hex count base_cycles candidate_cycles',sites),
        ('other-differences','update owner baseline_pc candidate_pc opcode visits baseline candidate',diff),
        ('totals','update baseline candidate const_saved copy_saved layout_saved saved',totals),
        ('resources','variant game_bytes shell_bytes driver_bytes arena_used arena_capacity rom_size cost_sha',resource),
        ('segments','variant link segment start end bytes',segments),('compile','variant source_sha input_bytes jsr return cycles output_sha',compile_data),
        ('timing','variant mode update wall nmi nmi_count net min_SP max_depth done_clear delay_nmis clear_publish fresh_nmis',timing),
        ('roms','variant condition source_sha rom_sha',roms),
        ('value-probes','variant statement initial_depth exit code_or_output',probe),
        ('fallback-templates','variant statement bytes',legacy),
        ('diagnostics','variant case source_bytes simulated_missing status',diagnostic),
        ('tails','variant kind active remaining exit backend published tail',tail),
        ('rust','source rust_exit output error',rust(out))]:
        put(ev,name+'.csv',header,rows)
    for path in (HERE/'compiler.patch',PREV/'compiler.patch'):
        art.append(f'{sha(path)}  {path.relative_to(HERE.parents[1])}')
    art.append(f'{sha(Path(os.environ["MESEN_ARCHIVE"]))}  Mesen archive')
    for name,lines in [('sim.txt',sim),('nes.txt',nes),('hashes.txt',art),('toolchain.txt',[FIXED,*[sp.check_output(cmd,stderr=sp.STDOUT,text=True).strip() for cmd in (('python3','--version'),('cargo','--version'),('rustc','--version'),('ca65','-V'),('ld65','-V'),('sim65','-V'))]])]:
        (ev/name).write_text('\n'.join(lines)+'\n')
    print(totals,resource)
