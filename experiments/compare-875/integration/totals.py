"""Reduce logs from the unchanged #946/#975 independent oracle and site observers."""
import csv
import hashlib
import json
import platform
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from measure_conditions_game import EXP,HERE,ROOT,VARIANTS,PATCHES,old,prev,sha
from site_windows import locate,observe
from report import kv,csvout

def file(d,name,rows):
    (d/name).write_text('\n'.join(rows)+'\n')

def byphase(lines,key):
    return [kv(l) for l in lines if l.startswith(key+' ')]

def reduction(name,rows,raw,net,reference):
    grouped=defaultdict(list); spans=defaultdict(list)
    entries=defaultdict(list)
    for line in raw:
        s=line.split()
        if s[0]=='ENTRY':
            entries[int(s[1]),s[2],s[3]].append((int(s[4],16),int(s[6])))
        if s[0] not in ('OBS','DIRECT'): continue
        t=int(s[1]);a,b,ev,cmp,pop,br,truth=map(int,s[3:])
        assert b-a==ev+cmp+pop+br and truth in (0,1)
        spans[t].append((a,b));grouped[t,s[2]].append((ev,cmp,pop,br,truth))
    dynamic=[];summary=[]; sitecost={}
    for t in (1,2):
        span=sorted(spans[t]);assert all(b<=c for (_,b),(c,_) in zip(span,span[1:]))
        groups=defaultdict(lambda:[0]*7)
        for r in rows:
            key=r['id']; obs=grouped[t,key]; n=len(obs)
            ev,cmp,pop,br,yes=[sum(o[j] for o in obs) for j in range(5)]
            assert reference.setdefault((t,key),(n,yes))==(n,yes)
            category='selected' if r['proposal'] else 'value' if r['kind']=='value' else 'remaining'
            if not r['direct']:
                checks=[]
                if r['cmp']:
                    from conditions import OPS
                    checks.append((OPS[r['op']],r['cmp']))
                if r['pop']: checks.append(('rt_pop_condition',r['pop']))
                for helper,pc in checks:
                    events=entries[t,key,helper]; assert len(events)==n and all(v==pc for v,_ in events)
                    assert [v!=0 for _,v in events]==[bool(x[-1]) for x in obs]
            g=groups[category]
            for j,v in enumerate([n,yes,ev,cmp,pop,br,n if r['op'] else 0]):g[j]+=v
            dynamic.append([name,t,key,r['owner'],r['expr'],category,'direct' if r['direct'] else 'old',f"{r['start']:04x}",f"{r['yes']:04x}",f"{r['no']:04x}",r['code'],n,yes,n-yes,ev,cmp,pop,br,ev+cmp+pop+br])
        allcost=0
        for gname,g in groups.items():
            n,yes,ev,cmp,pop,br,comparisons=g
            total=ev+cmp+pop+br;allcost+=total
            summary.append([name,t,gname,n,comparisons,yes,ev,cmp,pop,br,total])
            if gname=='selected':
                assert n==(106 if t==1 else 76)
                sitecost[t]=total
        assert allcost==sum(b-a for a,b in span) and allcost<net[t]
        summary.append([name,t,'outside_92','','','','','','','',net[t]-allcost])
    return dynamic,summary,sitecost


def collect(out):
    dst=out/'evidence'; dst.mkdir()
    timings=[('variant','fixture','update','net','player','actors','sight','shots','contacts','game_rest','choose_in_actors','wall','nmi','nmis','sample','done_clear','delay_nmis','clear_publish','fresh_nmi','frame','min_SP','max_depth')]
    sites=[('variant','update','S3_site','owner','expression','category','form','start','true_pc','false_pc','generated_hex','visits','true','false','operand','compare','condition_pop','branch','total')]
    sums=[('variant','update','category','visits','comparison_visits','true','operand','compare','condition_pop','branch','total')]
    resources=[('variant','source_bytes','game_bytes','shell_bytes','driver_bytes','table_bytes','other_arena','arena_used','arena_reserved','compile_load_input_SHA','compile_load_input_bytes','compile_jsr','compile_return','compile_cycles')]
    segs=[('compiler','map','name','start','end','bytes')]
    hashes=[]; traces=[]; sims=[]; rawout=[]; pcs={}
    oracle={}; reference={}; workload={}; roots={}
    for c,s in VARIANTS:
        name=f'C{c}/S{s}'; base=out/f'C{c}';d=base/f'S{s}';n=d/'nes'
        body=old.s3.game() if s==3 else (EXP/'s4/evidence/S4.vtl').read_text()
        cli=base/'tree/target/debug/vtlxx6502'
        sim=d/'sim'; sn=sorted(sim.glob('*.stdout'));assert len(sn)==15
        for p in sn:
            assert oracle.setdefault(p.stem,p.read_bytes())==p.read_bytes()
            sims+=[name+' '+p.stem,p.read_text().rstrip()]
        roms=sorted(n.glob('*/game.nes'))
        assert len(roms)==(1 if (c,s)==(3,3) else 18)
        for p in sorted([*roms,*n.glob('*/game.vtl'),*sim.glob('*.vtl'),sim/'correctness.prg',n/'cost/cross.bin']):
            hashes.append(f'{sha(p)}  {p.relative_to(out)}')
        # Independently enforce identical stimulus/suffix even when S3 and S4 differ.
        for p in [*n.glob('*/game.vtl'),*sim.glob('*.vtl')]:
            source=p.read_text(); assert source.startswith(body)
            tail=source[len(body):]
            assert roots.setdefault(str(p.relative_to(d)),tail)==tail
        for rom in roms:
            dr=rom.parent
            traces+=[name+' '+dr.name,*[l for l in (dr/'trace.txt').read_text().splitlines() if l.startswith(('RESET ','NMI ','RTI ','PAD ','CLEAR ','HANDOFF ','synthetic ','VTLXX_'))]]
        net={}
        for dr in sorted(n.iterdir()):
            if dr.name not in ('cost','pad','late'):continue
            ls=(dr/'observed.txt').read_text().splitlines()
            traces.extend([l for l in [name+' '+dr.name+' timing',*ls] if l.startswith((name,'BEFORE ','EXACT ','WAIT '))])
            events=[byphase(ls,k) for k in ('HANDOFF','EXACT','WAIT')]
            assert all(len(es)==2 for es in events)
            for t,(h,x,w) in enumerate(zip(*events),1):
                nt=int(x['net']);assert nt==int(x['wall'])-int(x['nmi'])==int(h['bodyCPU'])
                assert int(w['freshNMI'])==1 and (dr.name!='late' or int(w['delayNMI'])>=2)
                parts=[int(h[k]) for k in ('player','actors','sight','shots','contacts')]
                rest=nt-sum(parts);assert rest>=0 and 0<=int(h['chooseCPU'])<=parts[1]
                assert [int(h[k]) for k in ('choose','tile','hit')]==([4,22,4] if t==1 else [0,6,4])
                timings.append([name,dr.name,t,nt,*parts,rest,h['chooseCPU'],x['wall'],x['nmi'],x['count'],h['sample'],w['doneClearWall'],w['delayNMI'],w['clearPublishWall'],w['freshNMI'],h['frame'],h['minSP'],h['maxDepth']])
                if dr.name=='cost':net[t]=nt
        m=json.loads((n/'cost/addresses.json').read_text());pcs[name]=m
        im=(n/'cost/game.nes').read_bytes()[16:32784]
        sizes={k:m['stops'][k]-a for k,a in m['entries'].items()}
        shell=sum(sizes[k] for k in ('notify','enable','begin','done','sync','sample','turn'))
        size=sum(sizes.values())-shell; driver=m['driverEnd']-m['driver']; used=m['driverEnd']-m['arena']
        cp=(d/'compile.txt').read_text().split();assert cp[4]=='WINDOW'
        resources.append([name,len(body),size,shell,driver,480,used-size-shell-driver-480,used,24576,*cp[:4],cp[5]])
        if (c,s) in ((2,3),(3,4)):
            for plat,mp in [('native',base/'raw.map'),('nes',n/'cost/cross.map')]:
                ls=mp.read_text().split('Segment list:')[1].split('Exports list')[0]
                for k,a,b,sz in re.findall(r'^(\w+)\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+([0-9A-F]{6})\s+',ls,re.M):
                    segs.append([c,plat,k,a,b,int(sz,16)])
        rows,sy=locate(cli,d,c,s)
        raw=observe(d,rows,sy)
        rawout+=[name,*raw]
        dy,su,window=reduction(name,rows,raw,net,reference)
        sites.extend(dy);sums.extend(su)
        workload[name]=(net,window)
        if (c,s)==(2,3):
            assert net=={1:217714,2:129672} and window=={1:37520,2:24918}
            # All owner bytes and not merely the ROM SHA define the no-migration control.
            basebytes=im[m['arena']-32768:m['driverEnd']-32768]
        if (c,s)==(3,3):
            controlbytes=im[m['arena']-32768:m['driverEnd']-32768]
            hashes.append('C3/S3 arena/driver bytes equal to C2/S3: '+str(controlbytes==basebytes))
    comparison=[('update','from','to','before','after','saving','percent','over_29780','sites_before','sites_after','sites_saving','outside_sites_saving')]
    for t in (1,2):
        for a,b in [('C2/S3','C2/S4'),('C2/S4','C3/S4'),('C2/S3','C3/S4'),('C2/S3','C3/S3')]:
            x,ax=[v[t] for v in workload[a]]; y,by=[v[t] for v in workload[b]]
            comparison.append([t,a,b,x,y,x-y,f'{(x-y)*100/x:.3f}',y-29780,ax,by,ax-by,x-y-(ax-by)])
    for fn,rr in [('timing',timings),('sites',sites),('condition_totals',sums),('comparison',comparison),('resources',resources),('segments',segs)]:csvout(dst/(fn+'.csv'),rr)
    file(dst,'hashes.txt',hashes);file(dst,'trace.txt',traces);file(dst,'sim.txt',sims);file(dst,'windows.txt',rawout)
    (dst/'addresses.json').write_text(json.dumps(pcs,indent=1,sort_keys=True)+'\n')
    compiler=['base '+old.BASE,'direct patch base 9e25a80a8ef0e34de05ec8a7860bd0ec25bcabab',platform.python_version()]
    for tool,flag in [('cargo','--version'),('ca65','-V'),('ld65','-V'),('sim65','-V')]:
        compiler.append(subprocess.check_output([tool,flag],stderr=subprocess.STDOUT,text=True).strip())
    for p in [*PATCHES,EXP/'direct/compiler.patch',old.B/'s3/evidence/S3.vtl',EXP/'s4/evidence/S4.vtl']:
        compiler.append(f'{p.relative_to(ROOT)} {sha(p)}')
    for c in (2,3):
        base=out/f'C{c}'
        for p in [base/'raw.bin',base/'sim/correctness.prg',base/'nes/cross.bin']:
            compiler.append(f'{p.relative_to(out)} {sha(p)}')
    file(dst,'compiler.txt',compiler)


if __name__=='__main__':collect(Path(sys.argv[1]).resolve())
