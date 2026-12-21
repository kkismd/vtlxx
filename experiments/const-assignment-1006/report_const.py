"""Verify original/replacement machine bytes and exclusive costs; collect reproducible evidence."""
from collections import Counter
import csv
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
from run_const import HERE, FIXED, VARIANTS, PREVIOUS, prev, old, put, read, sha
from probes_const import seq, source_probes, fatal_probes, diagnostic_probes, tail_probes

# Independently reviewed #1010 static census. Validate the source lines and
# require exactly this set of baseline PCs to match actual ROM/observation.
SITES = [
 ('choose',100,'N=4',0xa44d),('choose',100,'O=0',0xa459),
 ('step',129,'F=15',0xa5fd),('nearest',152,'E=7',0xa6d3),
 ('nearest',152,'U=512',0xa6df),('nearest',152,'L=2',0xa6eb),
 ('hit',191,'L=2',0xa8a7),('advance',219,'N=2',0xaa95),
 ('shots',237,'K=5',0xabbb),('actors',302,'K=1',0xae33),
 ('sight',310,'L=2',0xae91),('contacts',341,'K=2',0xb004),
 ('contacts',341,'F=1',0xb010),('contacts',341,'G=0',0xb01c),
]

def counts(out):
    roms=[];labels=[];tracks=[];maps=[]
    src=(HERE.parent/'byte-first-875/distance/distance.vtl').read_text().splitlines()
    for name in VARIANTS:
        d = out/name/'both'/'nes'/'cost'
        roms.append((d/'game.nes').read_bytes()[16:32784])
        labels.append(prev.labels(d/'cross.lbl'))
        tracks.append(read(out/name/'evidence/both-attribution.csv'))
        maps.append(json.loads((d/'addresses.json').read_text()))
    def machine(k, p, n): return roms[k][p-32768:p-32768+n]
    windows = [{(int(r['update']),int(r['pc'],16)):r for r in rows} for rows in tracks]
    guard = labels[1]['rt_const_store_guard']; dep=labels[1]['rt_depth']
    expected_guard=bytes([0xa5,dep,0xc9,16,0x90,3,0x4c])+labels[1]['rt_overflow'].to_bytes(2,'little')+b'\x60'
    assert machine(1,guard,10)==expected_guard
    crossing=int((guard+6)//256 != (guard+9)//256)
    sites=[]; delta=[]; totals=[]; touched=[set(),set()]
    cand_offsets=(0,3,5,7,9)
    base_offsets=(0,2,4,7,9)
    for owner,line,stmt,p in SITES:
        assert stmt in src[line-1].split()
        reg,val=stmt.split('='); cell=ord(reg)-ord('A'); val=int(val)
        candidates=[addr for addr in range(maps[1]['entries'][owner],maps[1]['stops'][owner]-11)
                    if machine(1,addr,12)==seq(labels[1],cell,val,True)]
        assert len(candidates)==1,(owner,stmt,candidates)
        q=candidates[0]
        a,b=seq(labels[0],cell,val,False),seq(labels[1],cell,val,True)
        assert machine(0,p,12)==a and machine(1,q,12)==b
        assert q==p  # verified, not inferred from same-sized templates
        for t, count in ((1,27),(2,12)):
            rs=[windows[0].get((t,p+i)) for i in base_offsets]
            cs=[windows[1].get((t,q+i)) for i in cand_offsets]
            if rs[0] is None:
                assert all(v is None for v in rs+cs)
                visits=old_cy=new_cy=0
            else:
                assert all(r['owner']==owner and r['category']=='other' for r in rs+cs)
                visits=int(rs[0]['visits'])
                assert all(int(r['visits'])==visits for r in rs+cs)
                assert [r['opcode'] for r in rs]==['a9','a2','20','a2','20']
                assert [r['opcode'] for r in cs]==['20','a9','85','a9','8d']
                assert [rs[2]['runtime'],rs[4]['runtime'],cs[0]['runtime']]==['rt_push','rt_store_reg','rt_const_store_guard']
                old_cy=sum(int(v['cycles']) for v in rs); new_cy=sum(int(v['cycles']) for v in cs)
                assert old_cy==109*visits and new_cy==(31+crossing)*visits
                touched[0].update((t,p+i) for i in base_offsets)
                touched[1].update((t,q+i) for i in cand_offsets)
            sites.append([t,owner,line,stmt,f'{p:04x}',f'{q:04x}',a.hex(),b.hex(),visits,old_cy,new_cy])
    assert set(windows[0])-touched[0]==set(windows[1])-touched[1]
    for key in sorted(set(windows[0])-touched[0]):
        x,y=(m[key] for m in windows)
        assert all(x[k]==y[k] for k in ('owner','category','opcode','visits','runtime'))
        if x['cycles']!=y['cycles']:
            delta.append([*key,x['owner'],x['category'],x['opcode'],x['runtime'],x['visits'],x['cycles'],y['cycles']])
    for turn,want in ((1,27),(2,12)):
        local=[r for r in sites if r[0]==turn]; assert sum(r[8] for r in local)==want
        residual = sum(int(r[7])-int(r[8]) for r in delta if r[0]==turn)
        a,b=[sum(int(r['cycles']) for r in rows if int(r['update'])==turn) for rows in tracks]
        saved=sum(r[9]-r[10] for r in local)
        assert a-b==saved+residual
        totals.append([turn,a,b,saved,residual,a-b])
    return sites,delta,totals,(guard,expected_guard,crossing)

def collect(out):
    ev=out/'evidence'
    ev.mkdir(exist_ok=True)
    sites,delta,totals,(guard,gb,cross) = counts(out)
    rs=[];ms=[];ts=[];hs=[];ss=[];ns=[];cs=[];arts=[];ps=[];fs=[];ds=[];tails=[]; host=[]; fall=[]
    for name in VARIANTS:
        d=out/name/'both'; n=d/'nes'; cost=n/'cost'
        prefix=out/name/'evidence'
        for fn in ('attribution.csv','windows.txt','sites.csv'):
            shutil.copyfile(prefix/f'both-{fn}',ev/f'{name}-{fn}')
        m=json.loads((cost/'addresses.json').read_text())
        sizes={k:m['stops'][k]-v for k,v in m['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        rs.append([name,sum(sizes.values())-shell,shell,m['driverEnd']-m['driver'],m['driverEnd']-m['arena'],
                   24576,(cost/'game.nes').stat().st_size,sha(cost/'game.nes')])
        for link,path in [('native',d/'raw.map'),('nes',cost/'cross.map')]:
            sec=path.read_text().split('Segment list:')[1].split('Exports list')[0]
            for seg,a,b,num in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',sec,re.M):
                ms.append([name,link,seg,a,b,int(num,16)])
        assert sorted(v.name for v in n.iterdir())==sorted(m for m,*_ in old.MODES)
        for mode,*_ in old.MODES:
            dr=n/mode
            for f in ('game.vtl','game.nes'): hs.append([name,mode,f,sha(dr/f)])
            obs=(dr/'trace.txt').read_text().splitlines()
            ns.extend([name+' '+mode,next(l for l in (dr/'check.lua').read_text().splitlines() if l.startswith('want=')),
                *[l for l in obs if l.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]])
            if mode not in ('cost','pad','late'):continue
            from run_load import state
            records=(dr/'observed.txt').read_text().splitlines()
            sel=lambda tag:[state.fields(l) for l in records if l.startswith(tag+' ')]
            exact,wait,pub=map(sel,['EXACT','WAIT','HANDOFF'])
            assert len(exact)==len(wait)==len(pub)==2
            for turn,(e,w,h) in enumerate(zip(exact,wait,pub),1):
                assert int(e['net'])==int(e['wall'])-int(e['nmi'])==int(h['bodyCPU'])
                assert int(w['freshNMI'])==1 and (mode!='late' or int(w['delayNMI'])>=2)
                ts.append([name,mode,turn,e['wall'],e['nmi'],e['count'],e['net'],h['minSP'],h['maxDepth'],
                           w['doneClearWall'],w['delayNMI'],w['clearPublishWall'],w['freshNMI']])
        for f in sorted((d/'sim').glob('*.vtl')): hs.append([name,'sim',f.name,sha(f)])
        files=sorted((d/'sim').glob('*.stdout'));assert len(files)==15
        for f in files:ss.extend([name+' '+f.name,f.read_text().rstrip()])
        cp=(d/'compile.txt').read_text().split();assert cp[4]=='WINDOW'
        cs.append([name,*cp[:4],cp[5],sha(d/'sim/load.stdout')])
        srcs=[d/'tree/crates/vtlxx/6502'/f for f in ('frontend/basic.s','compiler/emitter.s','runtime/state.s')]
        for f in (*srcs,d/'sim/correctness.prg',cost/'cross.bin'):arts.append(f'{sha(f)}  {f.relative_to(out)}')
        local, cases, templates=source_probes(d,name=='const')
        ps.extend([name,*r] for r in local)
        fs.extend([name,*r] for r in fatal_probes(d))
        ds.extend([name,*r] for r in diagnostic_probes(d))
        tails.extend([name,*r] for r in tail_probes(d,name=='const'))
        fall.extend([name,*r] for r in templates)
        (ev/'fallback.txt').write_text('\n'.join(repr(x) for x in cases)+'\n')
    assert rs[0][1:7]==rs[1][1:7]
    assert all(ts[i][6]==str(totals[(i%2)][1 if i<6 else 2]) for i in range(len(ts)))
    for f,head,rows in (
        ('assignments','update owner source_line statement base_pc candidate_pc base_hex candidate_hex visits baseline measured',sites),
        ('layout','update pc_decimal owner category opcode runtime visits baseline measured',delta),
        ('totals','update baseline measured assignment_savings other_savings saved',totals),
        ('timing','variant mode update wall nmi_cycles nmi_count net min_SP max_depth done_clear delay_nmis clear_publish fresh_nmis',ts),
        ('inputs-rom','variant condition file sha256',hs),
        ('resources','variant game_bytes shell_bytes driver_bytes arena_used arena_capacity rom_bytes cost_rom_sha256',rs),
        ('segments','variant link segment start end bytes',ms),('compile','variant source_sha input_bytes jsr return cycles stdout_sha',cs),
        ('runtime-probe','variant target literal depth status expected_value owner_hex',ps),
        ('fallback-templates','variant statement owner_hex',fall),
        ('overflow-probe','variant statement status depth_prefix_registers_hex',fs),
        ('diagnostic-probe','variant case source_bytes missing status',ds),
        ('tail-probe','variant active available status backend published observed_tail',tails),
    ): put(ev,f+'.csv',head,rows)
    arts.extend([f'{sha(HERE/"compiler.patch")}  compiler.patch',f'{sha(PREVIOUS/"compiler.patch")}  previous/compiler.patch',
                 f'{sha(Path(os.environ["MESEN_ARCHIVE"]))}  Mesen archive'])
    for cmd in (('python3','--version'),('cargo','--version'),('rustc','--version'),('ca65','-V'),('ld65','-V'),('sim65','-V')):
        host.append(sp.check_output(cmd,stderr=sp.STDOUT,text=True).strip())
    for filename,lines in [('sim.txt',ss),('nes.txt',ns),('artifacts.txt',arts),
                           ('toolchain.txt',[FIXED,*host]),
                           ('guard.txt',[f'guard={guard:04x} hex={gb.hex()} taken_page_cross={cross}'])]:
        (ev/filename).write_text('\n'.join(lines)+'\n')
    print(totals)
