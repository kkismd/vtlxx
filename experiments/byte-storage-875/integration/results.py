"""Collect exact, replayable observations from the 3 independently linked loads."""
import csv
import hashlib
import json

from measure_game import BASE,B,U,prev,sha
import sites
from compare_branches import observe
from report import kv,csvout


def collect(out):
    dst=out/'evidence'
    dst.mkdir()
    from controls import save
    save(out,dst)
    timings=[('variant','fixture','update','net','player','actors','sight','shots','contacts','other','choose_in_actors','wall','NMI','NMIs','pad_sample','done_clear','delay_NMIs','clear_publish','fresh_NMI','frame','min_SP','max_depth')]
    records=[('variant','update','site','part','owner','source','PC','bytes','count','cycles')]
    branches=[('variant','update','helper.branch','PC','target','page_cross','taken','penalty')]
    compiler=[f'base {BASE}']
    hashes=[]
    logs=[]
    sim=[]
    maps=[]
    res=[]
    addrs={}
    snapshots={}
    sitecnt={}
    sums={}
    totals={}
    for p in [U/'fixed/compiler.patch',U/'ordinary/compiler.patch',B/'read/compiler.patch',B/'write/compiler.patch',U/'evidence/S1.vtl',B/'evidence/S2.vtl',B/'s3/evidence/S3.vtl',U/'fixed/nes.vtl',prev.GAME/'nes.vtl']:
        compiler.append(f'{sha(p)}  {p.relative_to(B.parents[1])}')
    for c,s in [(1,1),(2,3),(2,2)]:
        d=out/f'C{c}'; variant=d/f'S{s}'; name=f'C{c}/S{s}'
        tree=d/'tree'; cli=tree/'target/debug/vtlxx6502'
        n=variant/'nes'; body=tree/'crates/vtlxx/6502'
        if s!=2:
            listing=''.join(f'{sha(p)}  {p.relative_to(body)}\n' for p in sorted(body.rglob('*')) if p.is_file())
            compiler += [f'C{c} tree/6502 sorted source digest {hashlib.sha256(listing.encode()).hexdigest()}',
                         f'C{c} rejected input {sha(d/"reject/input.vtl")} native status 130, empty stdout; '+(d/'reject/diagnostic.txt').read_text().strip()]
            maps += [name+' native', (d/'raw.map').read_text().split('Exports list')[0].rstrip()]
        maps += [name+' NES', (n/'cost/cross.map').read_text().split('Exports list')[0].rstrip()]
        res.append(name+' native sim65 load sourceSHA bytes startPC endPC WINDOW cpuCycles startSP minSP pre/peak/post uninitialized depth bytes: '+(variant/'compile.txt').read_text().strip())
        rows=sites.rows(s); units=sites.templates(cli,variant/'templates',rows)
        paths=[*(variant/'sim').glob('*.vtl'),variant/'sim/correctness.prg', *n.glob('*/game.vtl'), *n.glob('*/game.nes'), n/'cost/cross.bin', *(variant/'templates').glob('*/unit.vtl'), *(variant/'templates').glob('*/unit.nes')]
        hashes.extend(f'{sha(p)}  {p.relative_to(out)}' for p in sorted(paths))
        for p in sorted((variant/'sim').glob('*.stdout')):
            outbytes=p.read_bytes()
            assert snapshots.setdefault(p.name,outbytes)==outbytes
            sim.extend([name+' '+p.stem,outbytes.decode().rstrip()])
        for fixture in sorted(n.iterdir()):
            tag=fixture.name
            t=(fixture/'trace.txt').read_text().splitlines()
            logs+=[name+' '+tag,*[line for line in t if line.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]]
            if tag not in ('cost','pad','late'):
                continue
            key=name+'/'+tag
            m=addrs[key]=json.loads((fixture/'addresses.json').read_text())
            tab,desc=sites.matched(fixture,rows,units) if tag=='cost' else ({},{})
            extra=sites.repeat(fixture,tab,tag=='pad')
            pick=lambda prefix:[l for l in extra if l.startswith(prefix+' ')]
            logs.extend(pick('BEFORE')+pick('EXACT')+pick('WAIT')+pick('SITES'))
            events=[list(map(kv,pick(k))) for k in ('HANDOFF','EXACT','WAIT')]
            assert all(len(es)==2 for es in events)
            for i,(h,x,w) in enumerate(zip(*events),1):
                net=int(x['net'])
                assert net==int(h['bodyCPU'])==int(x['wall'])-int(x['nmi'])
                assert int(w['freshNMI'])==1 and (tag!='late' or int(w['delayNMI'])>=2)
                parts=[int(h[k]) for k in ('player','actors','sight','shots','contacts')]
                other=net-sum(parts)
                assert other>=0 and 0<=int(h['chooseCPU'])<=parts[1]
                timings.append([name,tag,i,net,*parts,other,h['chooseCPU'],x['wall'],x['nmi'],x['count'],h['sample'],w['doneClearWall'],w['delayNMI'],w['clearPublishWall'],w['freshNMI'],h['frame'],h['minSP'],h['maxDepth']])
                if tag!='cost':
                    continue
                measured={}; counts={}; expenditure=0
                for v in pick('SITES')[i-1].split()[2:]:
                    k,num,cycles=v.split(':');num=int(num);cycles=int(cycles)
                    assert k not in measured
                    measured[k]=(num,cycles)
                    site,owner,src,pc,hexbytes=desc[k]
                    assert counts.setdefault(site,num)==num
                    assert owner!='restart' or (num,cycles)==(0,0)
                    records.append((name,i,site,k.rsplit('.',1)[1],owner,src,pc,hexbytes,num,cycles))
                    expenditure+=cycles
                assert measured.keys()==desc.keys() and len(counts)==47
                assert sitecnt.setdefault(i,counts)==counts
                sums[name,i]=expenditure;totals[name,i]=net
            if tag=='cost':
                branches.extend([[name,*r] for r in observe(fixture)])
                ex={'notify','enable','begin','done','sync','sample','turn'}
                sizes={k:m['stops'][k]-a for k,a in m['entries'].items()}
                body_size=sum(v for k,v in sizes.items() if k not in ex)
                shell=sum(sizes[k] for k in ex)
                driver=m['driverEnd']-m['driver']
                used=m['driverEnd']-m['arena']
                res.append(f'{name} game procedures={body_size} shell={shell} (sample={sizes["sample"]}); tables=480, driver={driver}, chunk/table jumps, executable setup and other={used-body_size-shell-driver-480}, total used={used}/24576 bytes; procedures '+json.dumps(sizes,sort_keys=True))
    # Baseline independently rerun, compared only after observing it.
    prior=list(csv.DictReader((U/'integration/evidence/timing.csv').open()))
    for i in (1,2):
        row,=[v for v in prior if v['variant']=='S1/C1' and v['fixture']=='cost' and int(v['update'])==i]
        assert totals['C1/S1',i]==int(row['net'])
    outrows=[('update','from','to','before','after','saving','saving_pct','over_29780','all_sites_old','all_sites_new','sites_saved','other_saved')]
    for i in (1,2):
        for a,b in [('C1/S1','C2/S3'),('C1/S1','C2/S2'),('C2/S2','C2/S3')]:
            x,y=totals[a,i],totals[b,i];u,v=sums[a,i],sums[b,i]
            outrows.append([i,a,b,x,y,x-y,f'{100*(x-y)/x:.3f}',y-29780,u,v,u-v,(x-y)-(u-v)])
    for fn,rows in [('timing',timings),('sites',records),('branches',branches),('comparison',outrows)]:
        csvout(dst/(fn+'.csv'),rows)
    for fn,rows in [('compiler',compiler),('hashes',hashes),('trace',logs),('sim',sim),('maps',maps),('resources',res)]:
        (dst/(fn+'.txt')).write_text('\n'.join(rows)+'\n')
    (dst/'addresses.json').write_text(json.dumps(addrs,indent=1,sort_keys=True)+'\n')
