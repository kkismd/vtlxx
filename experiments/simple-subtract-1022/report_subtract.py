"""Use actual linked templates and mutually exclusive CPU windows."""
import hashlib
import json
import os
import re
import shutil
import subprocess as sp
from pathlib import Path
from run_subtract import HERE, PREV, FIXED, VARIANTS, PINS, read, put, prev, old, sha
from run_load import state
from check_subtract import template, test_values, fallback, diagnostics, tails, rust

OWNER, LINE, STMT = 'step', 131, 'F=H-1'


def identify(d, candidate):
    m = prev.labels(d/'cross.lbl')
    a = json.loads((d/'addresses.json').read_text())
    p = (d/'game.nes').read_bytes()[16:32784]
    code = template(m, 5, 7, 1, candidate)
    hits = [pc for pc in range(a['entries'][OWNER],a['stops'][OWNER]-len(code)+2)
            if p[pc-0x8000:pc-0x8000+len(code)]==code]
    assert len(hits)==1, hits
    return hits[0], code, a


def observe_site(d, pc, n, pad):
    rom=d/'game.nes'; before=sha(rom); script=d/'observe-sub.lua'
    script.write_text((d/'check.lua').read_text()+f"\nlocal subPC,subEnd={pc},{pc+n}\n"
                      +(HERE/'site.lua').read_text())
    logs=prev.nesrun.run(os.environ['MESEN_AGENT'],rom,script,90,marker='VTLXX_MAZE_GAME_COMPLETE',
                        input_spec='0:right@1-89' if pad else None,timeout=60)
    lines=[line for entry in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines())
           if entry['event']=='lua_log' for line in entry['text'].splitlines()]
    result={int(r[1]):list(map(int,r[2:])) for r in (line.split() for line in lines if line.startswith('SUB '))}
    handoffs=[state.fields(l) for l in lines if l.startswith('HANDOFF ')]
    assert len(result)==len(handoffs)>0 and sha(rom)==before
    for (t, (visits, site, body, wall, nmis, nmi)), h in zip(result.items(),handoffs):
        assert body==int(h['bodyCPU']) and wall-body==nmi
        assert 0<=site<=body
    return result


def measure_sites(out):
    s=(HERE.parent/'byte-first-875/distance/distance.vtl').read_text().splitlines()[LINE-1]
    assert STMT in s.split()
    when, disk, observations = [], [], {}
    for mode, _, pad, _ in old.MODES:
        both=[]
        for k,v in enumerate(VARIANTS):
            d=out/v/'both/nes'/mode
            p,code,m=identify(d, bool(k))
            seen=observe_site(d,p,len(code),pad)
            both.append(seen)
            disk.append([v,mode,OWNER,LINE,STMT,f'{p:04x}',len(code),code.hex()])
            if mode=='cost':
                when.append((p,code,m))
        assert both[0].keys()==both[1].keys()
        for t in both[0]:
            a,b=[x[t] for x in both]
            assert a[0]==b[0] and a[1]==a[0]*304 and b[1]==b[0]*20
            observations[mode,t]=[a,b]
    pc0,c0,m0=when[0]; pc1,c1,m1=when[1]
    assert pc0==0xa608 and pc1==m1['entries'][OWNER]+pc0-m0['entries'][OWNER]
    assert (len(c0),len(c1))==(22,14)
    traces=[{(int(r['update']),int(r['pc'],16)):r
             for r in read(out/v/'evidence/both-attribution.csv')} for v in VARIANTS]
    used=[set(),set()]; rest=[]; totals=[]; sites=[]
    for t in (1,2):
        a,b=observations['cost',t]
        for k,(p,cost,offsets,count) in enumerate([
            (pc0,a[1],[0,2,4,7,9,11,14,17,19],a[0]),
            (pc1,b[1],[0,2,3,5,6,8,10,12],b[0]),
        ]):
            keys=[(t,p+i) for i in offsets]
            seq=[traces[k].get(key) for key in keys]
            assert ((not any(seq)) if not count else
                    (all(r and r['owner']==OWNER and r['category']=='other'
                         and int(r['visits'])==count for r in seq)
                     and sum(int(r['cycles']) for r in seq)==cost))
            used[k].update(key for key,r in zip(keys,seq) if r)
        assert a[0]==(0 if t==1 else 4)
        sites.append([t,OWNER,LINE,STMT,f'{pc0:04x}',f'{pc1:04x}',c0.hex(),c1.hex(),a[0],a[1],b[1]])
    # Translate all unmodified instructions to their actual new owner PCs.
    for (t,p),x in sorted(traces[0].items()):
        if (t,p) in used[0]:
            continue
        owner=x['owner']
        q=m1['entries'][owner]+p-m0['entries'][owner]-8*int(owner==OWNER and p>pc0)
        y=traces[1][t,q]; assert (t,q) not in used[1]
        used[1].add((t,q))
        assert all(x[f]==y[f] for f in ('owner','category','opcode','runtime','visits')), (x,y)
        if x['cycles']!=y['cycles']:
            rest.append([t,owner,f'{p:04x}',f'{q:04x}',x['opcode'],x['visits'],x['cycles'],y['cycles']])
    assert set(traces[1])==used[1]
    scenarios=[]
    for (mode,t),(a,b) in observations.items():
        site_saved=a[1]-b[1]; saved=a[2]-b[2]; layout=saved-site_saved
        scenarios.append([mode,t,a[0],a[1],b[1],a[2],b[2],a[3],b[3],a[4],b[4],a[5],b[5],layout])
        if mode=='cost':
            assert sum(int(r[-2])-int(r[-1]) for r in rest if r[0]==t)==layout
            assert [a[2],b[2]]==[sum(int(r['cycles']) for (u,_),r in w.items() if u==t) for w in traces]
            assert a[2]==(49635 if t==1 else 23090)
            totals.append([t,a[2],b[2],site_saved,layout,saved])
    return sites,rest,totals,disk,scenarios

def collect(out):
    ev=out/'evidence';ev.mkdir(exist_ok=True)
    sites,diff,totals,all_sites,scenarios=measure_sites(out)
    target_slices=[]; resource=[];segments=[];timing=[];roms=[];compile_data=[];sim=[];nes=[];probe=[];diagnostic=[];legacy=[];tail=[];art=[]
    for k,v in enumerate(VARIANTS):
        d=out/v/'both'
        for suffix in ('attribution.csv','windows.txt','sites.csv','categories.csv'):
            shutil.copyfile(out/v/'evidence'/('both-'+suffix),ev/(v+'-'+suffix))
        for mode,*_ in old.MODES:
            n=d/'nes'/mode
            assert sha(n/'game.vtl')==PINS[mode][0]
            if not k:assert sha(n/'game.nes')==PINS[mode][1]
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
        sz = {r[2]: r[5] for r in segments if r[0]==v and r[1]=='nes'}
        host_n = sum(sz[x] for x in ('HOST_ENTRY','HOST_CODE','HOST_RODATA'))
        target = (cost/'cross.bin').read_bytes()[host_n:]
        assert len(target)==sz['TARGET_CODE']+sz['TARGET_RODATA']
        target_slices.append(target)
        for f in sorted((d/'sim').glob('*.stdout')):
            sim.extend([v+' '+f.name,f.read_text().rstrip()])
        cp=(d/'compile.txt').read_text().split(); assert cp[4]=='WINDOW'
        compile_data.append([v,*cp[:4],*cp[5:8],sha(d/'sim/load.stdout')])
        for f in (d/'tree/crates/vtlxx/6502/frontend/basic.s',d/'tree/crates/vtlxx/6502/compiler/emitter.s',d/'tree/crates/vtlxx/6502/compiler/arena.s',d/'tree/crates/vtlxx/6502/runtime/state.s',d/'sim/correctness.prg',cost/'cross.bin',d/'raw.lbl'):
            art.append(f'{sha(f)}  {f.relative_to(out)}')
        legacy.extend(fallback(d,v));probe.extend(test_values(d,v));diagnostic.extend(diagnostics(d,v));tail.extend(tails(d,v))
    assert resource[1][1]-resource[0][1]==-8
    assert target_slices[0]==target_slices[1]
    art.append(f'{hashlib.sha256(target_slices[0]).hexdigest()}  both cost cross.bin TARGET_CODE+TARGET_RODATA')
    for name,header,rows in [
        ('sites','update owner line statement baseline_pc candidate_pc baseline_hex candidate_hex count base_cycles candidate_cycles',sites),
        ('other-differences','update owner baseline_pc candidate_pc opcode visits baseline candidate',diff),
        ('totals','update baseline candidate subtract_saved layout_saved saved',totals),
        ('rom-sites','variant condition owner line statement pc bytes generated_hex',all_sites),
        ('scenario-timing','condition update visits base_site candidate_site base_body candidate_body base_wall candidate_wall base_nmi_count candidate_nmi_count base_nmi candidate_nmi other_difference',scenarios),
        ('resources','variant game_bytes shell_bytes driver_bytes arena_used arena_capacity rom_size cost_sha',resource),
        ('segments','variant link segment start end bytes',segments),('compile','variant source_sha input_bytes jsr return cycles entry_SP_dec min_SP_dec output_sha',compile_data),
        ('timing','variant mode update wall nmi nmi_count net min_SP max_depth done_clear delay_nmis clear_publish fresh_nmis',timing),
        ('roms','variant condition source_sha rom_sha',roms),
        ('value-probes','variant statement source_value initial_depth exit required_result code_or_operation observed',probe),
        ('fallback-templates','variant statement bytes',legacy),
        ('diagnostics','variant case remaining source_bytes simulated_missing status',diagnostic),
        ('tails','variant active remaining exit backend published bytes_before_rts tail',tail),
        ('rust','source rust_exit output error',rust(out))]:
        put(ev,name+'.csv',header,rows)
    for path in (HERE/'compiler.patch',PREV/'compiler.patch',HERE.parent/'byte-first-875/distance/distance.vtl'):
        art.append(f'{sha(path)}  {path.relative_to(HERE.parents[1])}')
    art.append(f'{sha(Path(os.environ["MESEN_ARCHIVE"]))}  Mesen archive')
    art.append(f'{sha(Path(os.environ["MESEN_AGENT"]))}  mesen-agent')
    for binary in ('ca65','ld65','sim65','cargo','rustc','python3'):
        path=Path(shutil.which(binary))
        if binary in ('cargo','rustc') and shutil.which('rustup'):
            real=sp.run(['rustup','which',binary],capture_output=True,text=True)
            if real.returncode==0:
                path=Path(real.stdout.strip())
        art.append(f'{sha(path)}  {binary}')
    for name,lines in [('sim.txt',sim),('nes.txt',nes),('hashes.txt',art),('toolchain.txt',[FIXED,'cc65 upstream V2.19 (Git 555282497c3ecf8b313d87d5973093af19c35bd5)','Mesen Agent v0.1.0',*[sp.check_output(cmd,stderr=sp.STDOUT,text=True).strip() for cmd in (('python3','--version'),('cargo','--version'),('rustc','--version'),('ca65','-V'),('ld65','-V'),('sim65','-V'))]])]:
        (ev/name).write_text('\n'.join(lines)+'\n')
    print(totals,resource)
