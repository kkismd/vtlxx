"""Collect stable, machine-produced evidence; keep full maps/scripts/JSONL in the run."""
import csv,hashlib,json,re
from pathlib import Path
from adapt import GAME
from compare_branches import observe

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def kv(line): return dict(re.findall(r'(\w+)=(\w+)',line))
def lines(t,p):return [s for s in t.splitlines() if s.startswith(p)]
def csvout(path,rows):
    with path.open('w',newline='') as f: csv.writer(f,lineterminator='\n').writerows(rows)
def save(out):
    dst=out/'evidence'; dst.mkdir()
    root=GAME.parents[2]; u=Path(__file__).resolve().parents[1]
    manifest=[]; trace=[]; sim=[]; maps=[]; addrs={}; resources=[]
    timing=[['variant','fixture','update','net','player','actors','sight','shots','contacts','rest','choose_in_actors','wall','nmi','nmi_count','sample','done_clear_wall','delay_nmis','clear_publish_wall','fresh_nmi','frame','SP_min_hex','depth_peak']]
    sites=[['variant','update','site','owner','source','PC','hex','count','cycles']]
    selected={}; snapshots={}
    branch=[['variant','update','branch','PC','target','cross_page','taken','penalty_cycles']]
    compiler=[]
    for c in (0,1):
        tree=out/f'C{c}/tree/crates/vtlxx/6502'
        listing=''.join(f'{sha(p)}  {p.relative_to(tree)}\n' for p in sorted(tree.rglob('*')) if p.is_file())
        compiler.append(f'C{c} all 6502 files (sorted file SHA256 + path) '+hashlib.sha256(listing.encode()).hexdigest())
        for f in ('frontend/basic.s','compiler/emitter.s','runtime/state.s','runtime/primitives.s'):
            compiler.append(f'C{c} {f} '+sha(tree/f))
    for p in (u/'fixed/compiler.patch',u/'ordinary/compiler.patch',u/'evidence/S0.vtl',u/'evidence/S1.vtl',u/'fixed/nes.vtl',GAME/'nes.vtl'):
        compiler.append(f'{p.relative_to(root)} '+sha(p))
    for c,s in [(0,0),(0,1),(1,1),(1,0)]:
        name=f'S{s}/C{c}'; d=out/f'C{c}'/f'S{s}'; n=d/'nes'
        raw=out/f'C{c}'/'raw.map'
        branch.extend([[name,*r] for r in observe(n/'cost')])
        paths=[*(d/'sim').glob('*.vtl'),d/'sim/correctness.prg',*(n.glob('*/game.vtl')),
               *(n.glob('*/game.nes')),n/'cost/cross.bin']
        if (d/'templates').exists():paths+=list((d/'templates').glob('units.*'))
        for p in sorted(paths): manifest.append(f'{sha(p)}  {p.relative_to(out)}')
        if not s:
            maps+=['C'+str(c)+' raw native',raw.read_text().split('Exports list')[0].rstrip()]
        maps+=[name+' formal NES', (n/'cost/cross.map').read_text().split('Exports list')[0].rstrip()]
        resources += [name+' native sim65 FULL load.vtl SHA256/bytes/JSR/return/WINDOW cycles startSP minSP pre/peak/post value-depth RAM (uninitialized during compile): '+(d/'compile.txt').read_text().strip()]
        for p in sorted((d/'sim').glob('*.stdout')):
            sim.extend([f'{name} {p.stem}',p.read_text().rstrip()])
            snaps=snapshots.setdefault(p.name,p.read_bytes()); assert snaps==p.read_bytes()
        for dir in sorted(n.iterdir()):
            t=(dir/'trace.txt').read_text()
            # Keep the raw guest observations, discard only scaffold callback registration chatter.
            trace+=['',f'{name} {dir.name}',*[v for v in t.splitlines() if v.startswith(('RESET ','NMI ','RTI ','CLEAR ','PAD ','HANDOFF ','synthetic ','VTLXX_'))]]
            if not (dir/'extra.txt').exists():continue
            e=(dir/'extra.txt').read_text()
            exact=list(map(kv,lines(e,'EXACT '))); waits=list(map(kv,lines(e,'WAIT ')))
            hn=lines(t,'HANDOFF '); assert hn==lines(e,'HANDOFF ') and len(exact)==len(waits)==len(hn)==2
            trace.extend(lines(e,'BEFORE ')+lines(e,'EXACT ')+lines(e,'WAIT ')+lines(e,'SITES '))
            addrs[name+'/'+dir.name]=json.loads((dir/'addresses.json').read_text())
            m=addrs[name+'/'+dir.name]
            for idx,(h,x,w) in enumerate(zip(hn,exact,waits),1):
                h=kv(h); body=int(h['bodyCPU']); assert int(x['net'])==body==int(x['wall'])-int(x['nmi'])
                assert int(w['freshNMI'])==1
                if dir.name=='late': assert int(w['delayNMI'])>=2
                parts=[int(h[k]) for k in ['player','actors','sight','shots','contacts']]
                residual=body-sum(parts); assert residual>=0 and int(h['chooseCPU'])<=parts[1]
                timing.append([name,dir.name,idx,body,*parts,residual,h['chooseCPU'],x['wall'],x['nmi'],x['count'],h['sample'],w['doneClearWall'],w['delayNMI'],w['clearPublishWall'],w['freshNMI'],h['frame'],h['minSP'],h['maxDepth']])
                if dir.name=='cost':
                    selected[name,idx]=body
                    assert h['maxDepth']=='8'
                    if s:
                        byid={l.split()[0]:l.split()[1:] for l in (dir/'sites.txt').read_text().splitlines()}
                        counts=lines(e,'SITES ')[idx-1].split()[2:]
                        assert len(counts)==25
                        for data in counts:
                            k,num,cy=data.split(':')
                            sites.append([name,idx,k,*byid[k],num,cy])
            if dir.name=='cost':
                bd=sum(m['stops'][k]-v for k,v in m['entries'].items() if k not in ['notify','enable','begin','done','sync','sample','turn'])
                resources.append(f'{name} normal body bytes {bd}; arena used {m["driverEnd"]-m["arena"]}; sample bytes {m["stops"]["sample"]-m["entries"]["sample"]}')
    diffs=[['update','from','to','base','candidate','delta','saving_percent','over_29780']]
    for i in [1,2]:
        for a,b in [('S0/C0','S1/C0'),('S1/C0','S1/C1'),('S0/C0','S1/C1'),('S0/C0','S0/C1')]:
            x,y=selected[a,i],selected[b,i]
            diffs.append([i,a,b,x,y,y-x,f'{(x-y)*100/x:.3f}',y-29780])
    for j in [1,2]:
        a,b=([r for r in sites[1:] if r[0]==f'S1/C{c}' and r[1]==j] for c in (0,1))
        assert {r[2]:r[-2] for r in a}=={r[2]:r[-2] for r in b}
        saving=sum(int(r[-1]) for r in a)-sum(int(r[-1]) for r in b)
        observed=selected['S1/C0',j]-selected['S1/C1',j]
        resources.append(f'update {j}: 25 sites executed {sum(int(r[-2]) for r in a)} times; local measured savings {saving}; whole savings {observed}; other executed instructions/layout difference {observed-saving}')
    for f,rows in [('branch',branch),('timing',timing),('sites',sites),('deltas',diffs)]:csvout(dst/(f+'.csv'),rows)
    for f,rows in [('compiler',compiler),('hashes',manifest),('trace',trace),('sim',sim),('resources',resources),('maps',maps)]:
        (dst/(f+'.txt')).write_text('\n'.join(rows)+'\n')
    (dst/'addresses.json').write_text(json.dumps(addrs,indent=1,sort_keys=True)+'\n')
