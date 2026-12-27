"""Attribute G3 PC intervals to their original, byte-verified source sites."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import re
from pathlib import Path
from capture import G3, HERE, ROOT, OPS, TICKS, g, write_json

GROUP = {'sample':'driver','game':'game','player':'player','actors':'actors','sight':'sight',
         'shots':'shots','contacts':'contacts','effect':'effect','hudprep':'hud','camera':'camera',
         'prepare':'prepare','oamprep':'oam','fresh':'wait','dma':'dma','transfer':'transfer',
         'stripes':'transfer','scroll':'scroll','commit':'commit'}
GAME = {'game','player','actors','sight','shots','contacts'}
CMP={'rt_eq','rt_ge','rt_le','rt_lt','rt_ne','rt_gt'}
ALU={'rt_sub','rt_add'}
BUCKET=['storage16','compare16','arithmetic16','stack/call','other']

def table(path,fields,rows):
    with path.open('w',newline='') as f:
        writer=csv.writer(f,lineterminator='\n');writer.writerow(fields);writer.writerows(rows)

def pc_map(b,sites,labs):
    # Sites which generate zero bytes (labels etc.) do not own a PC.
    result={}; spans={}
    for (p,proc,line,token),(end,*_) in zip(sites,sites[1:]):
        if end==p:continue
        data=b[p-0x8000:end-0x8000]; seq=[];i=0
        while i<len(data):
            op=data[i];n,name=OPS[op]
            # Trailing driver bytes following idle are not an observed site.
            inst=data[i:i+n];arg=int.from_bytes(inst[1:],'little')
            dest=labs.get(arg,'') if op==0x20 else ''
            seq.append((p+i,op,name,arg,dest));i+=n
        assert i==len(data)
        ds={v[4] for v in seq};sitesig=f'{proc}:{line}:{token}'
        # Each CPU opcode has one owner. Mixed storage-read/expression sites
        # give the index and read prefix to storage, the value consumers to ALU.
        kind=('compare16' if ds&CMP else 'arithmetic16' if ds&ALU else
              'storage16' if ds&{'rt_load_storage','rt_store_storage'} else
              'stack/call' if token.startswith('~=') or token.endswith('=~') or
              token=='%=~' or re.match(r'^[a-z]+=',token) else 'other')
        load=next((v[0] for v in seq if v[4]=='rt_load_storage'),-1)
        for a,op,name,arg,dest in seq:
            bucket=kind
            if load>=0 and a<=load:bucket='storage16'
            if dest=='rt_store_storage':bucket='storage16'
            if op==0x60 or op==0x20 and arg>=g.BASE:bucket='stack/call'
            result[a]=(p,proc,line,token,bucket,dest)
        spans[p]=(sitesig,data.hex(),seq)
    return result,spans

def log_rows(log):
    traces=defaultdict(list);hits=defaultdict(list)
    for line in log.splitlines():
        if line.startswith('PC '):
            _,tag,s=line.split();assert len(s)%7==0
            traces[tag].extend((int(s[i:i+4],16),int(s[i+4:i+7],16)) for i in range(0,len(s),7))
        if line.startswith('HIT '):
            _,tag,*v=line.split();hits[tag].append(list(map(int,v)))
    return traces,hits

def analyze(row,trace,hitdata,b,labs,mp,spans):
    where=lambda a:b[a-0x8000]
    nmi=labs['nes_nmi_registered']; irq=False
    frames=[['tick','driver',0]]; coarse=Counter(); groups=defaultdict(Counter)
    site_n=Counter(); site_c=Counter(); visit_cost=defaultdict(list); pc_hist=defaultdict(Counter)
    # All runtime PC intervals are rooted at their generated JSR. The last
    # generated site is valid until that JSR returns, even through tail JMPs.
    rt_entries={v:k for k,v in labs.items() if 0x8000<=v<g.BASE and (k.startswith('rt_') or k.startswith('cell_'))}
    cmp_fn= int.from_bytes(b[labs['rt_ge']-0x8000+1:labs['rt_ge']-0x8000+3],'little')
    rt_entries[cmp_fn]='compare_cells'
    helper=Counter();edge=Counter();proc_cost=Counter();proc_inc=Counter()
    yrows=[]; hit=None; nmis=stall=0;rootpc=None
    for idx,(pc,cycles) in enumerate(trace):
        nxt=trace[idx+1][0] if idx+1<len(trace) else None
        if nxt==nmi:
            cycles-=7;coarse['nmi']+=7;nmis+=1
        if pc==nmi:irq=True
        if irq:
            coarse['nmi']+=cycles
            if where(pc)==0x40:irq=False
            continue
        assert frames and 2<=cycles
        frame=frames[-1];proc,grp=frame[:2];coarse[grp]+=cycles
        for f in frames:f[2]+=cycles
        proc_cost[proc]+=cycles
        if pc>=g.BASE:rootpc=pc
        else:
            assert rootpc is not None and where(rootpc)==0x20,(pc,rootpc)
            if pc in rt_entries:helper[rt_entries[pc]]+=1
        p,pname,ln,tok,bucket,dest=mp[rootpc]
        assert pname==proc,(hex(pc),pname,proc,tok)
        if cycles>16:
            assert grp=='dma' and 513<=cycles-6<=514,(hex(pc),cycles)
            stall+=cycles-6
        groups[grp][bucket]+=cycles
        if pc==p:
            site_n[p]+=1;visit_cost[p].append(0)
            if proc=='hit' and tok=='WL=LL+.ACTOR_X':
                hit=Counter();yrows.append(hit)
        site_c[p]+=cycles
        assert visit_cost[p],(hex(pc),hex(p),tok)
        visit_cost[p][-1]+=cycles
        # Histograms describe each generated opcode *including* its runtime
        # callee, but never a generated user procedure called by that opcode.
        if pc>=g.BASE:pc_hist[pc][idx]=cycles
        else:pc_hist[rootpc][last_op]+=cycles
        if pc>=g.BASE:last_op=idx
        if proc=='hit' and hit is not None:hit[tok]+=cycles
        op=where(pc)
        if pc>=g.BASE and op==0x20 and nxt is not None:
            target=int.from_bytes(b[pc-0x8000+1:pc-0x8000+3],'little')
            if target>=g.BASE:
                callee=mp[target][1];edge[f'{proc}>{callee}']+=1
                frames.append([callee,GROUP.get(callee,grp),0])
        if pc>=g.BASE and op==0x60:
            proc_inc[proc]+=frames.pop()[2]
            if proc=='hit':hit=None
    assert not frames and not irq
    assert coarse['nmi']==98*nmis
    assert dict(coarse)=={k:int(row[k]) for k in g.FIELDS[6:-1] if int(row[k])},(coarse,row)
    assert sum(site_c.values())+coarse['nmi']==int(row['wall'])
    # Independently derive exact expectations for representative simple sites.
    # This guard detects a cost-neutral swap, unlike the grand total assertion.
    assert len(yrows)==len(hitdata)
    known=next(a for a,v in mp.items() if v[1]=='hit' and v[3]=='P=@(WL)')
    def group_test(data):
        by_bucket=Counter()
        for pc,hist in pc_hist.items():
            if data[pc][0]==known:by_bucket[data[pc][4]]+=sum(hist.values())
        # This 15-byte template consists of index load/push, storage read
        # with need_one and register write with need_one. The original ROM
        # must spend 158 cycles per call in storage, none in comparison.
        assert by_bucket=={'storage16':158*site_n[known]},by_bucket
        return sum(by_bucket.values())
    group_test(mp)
    changed=dict(mp);changed[known]=(*mp[known][:4],'compare16',mp[known][5])
    try:group_test(changed)
    except AssertionError:pass
    else:raise AssertionError('cross-bucket negative accepted')
    # Independent membership check for the #955 counterfactual.
    alu_calls=sum(helper[k] for k in ALU)
    durations=Counter(v for a,h in pc_hist.items() if mp[a][5] in ALU for v in h.values())
    assert durations=={121:alu_calls},durations
    counts=Counter();saved=0;penalty=0
    xpart=['WL=LL+.ACTOR_X','P=@(WL)','%=X>=P','R=X-P','%=R<8']
    ypart=['WL=LL+.ACTOR_Y','QL=@L(WL)','RL=YL-QL','%=RL<8']
    for obs,(enemy,x,y,ex,ey) in zip(yrows,hitdata,strict=True):
        xin=0<=x-ex<8;yin=0<=y-ey<8
        assert bool(obs[ypart[0]])==xin
        counts['active']+=1
        counts['x_in' if xin else 'x_out']+=1;counts['y_in' if yin else 'y_out']+=1
        counts[f'x{int(xin)}y{int(yin)}']+=1
        counts['same_y']+=int(y==ey)
        counts['x_ge']+=int(x>=ex)
        if not yin:saved+=sum(obs[k] for k in xpart)
        if not xin:penalty+=39 if yin else 41
        # Existing layout: aligned storage, no page crosses for taken Y branch.
        if xin:assert sum(obs[k] for k in ypart)==(39 if yin else 41)
    h={key:counts[key] for key in ['active','x_in','x_out','x_ge','y_in','y_out','same_y','x0y0','x0y1','x1y0','x1y1']}
    h.update(omit_x_measured=saved,extra_y_static=penalty,net_static=saved-penalty)
    out=dict(coarse=dict(coarse),nmi_count=nmis,dma_stall=stall,wall=int(row['wall']),
        unattributed_wall_cycles=0,groups={k:dict(v) for k,v in groups.items()},helpers=dict(helper),edges=dict(edge),
        procedure_exclusive=dict(proc_cost),procedure_inclusive=dict(proc_inc),hit=h)
    return out,site_n,site_c,visit_cost,{p:Counter(v.values()) for p,v in pc_hist.items()}

def main():
    p=argparse.ArgumentParser();p.add_argument('raw',type=Path);p.add_argument('out',type=Path);args=p.parse_args()
    raw=args.raw;out=args.out;out.mkdir(parents=True,exist_ok=True)
    sites=json.loads((raw/'map.json').read_text()); summary={}; allsites={}; allpc={}
    for mode,ticks in TICKS.items():
        build=raw/('play' if mode=='journey' else mode)
        b=(build/'integrated.nes').read_bytes()[16:16+32768]
        labs={s:int(v,16) for v,s in re.findall(r'^al (\w+) \.(\S+)$',(build/'cross.lbl').read_text(),re.M)}
        mp,spans=pc_map(b,sites,{v:k for k,v in labs.items()})
        rows={r['tag']:r for r in csv.DictReader((G3/'evidence'/f'{mode}.csv').open())}
        traces,hits=log_rows((raw/f'capture-{mode}/trace.txt').read_text())
        assert set(traces)=={f'tick{i}' for i in ticks}
        for t in ticks:
            tag=f'tick{t}';key=f'{mode}/{t}';stats,n,c,vis,pc=analyze(rows[tag],traces[tag],hits[tag],b,labs,mp,spans)
            summary[key]=stats
            for a in c:
                allsites.setdefault(a,{})[key]=(n[a],min(vis[a]),max(vis[a]),c[a])
            for a,h in pc.items():allpc.setdefault(a,{})[key]=h
    names=list(summary)
    table(out/'sites.csv',['pc','procedure:line:source','generated_hex',*[k+':visits/min/max/total' for k in names]],
          ([f'{a:04x}',*spans[a][:2],*['/'.join(map(str,allsites[a].get(k,(0,0,0,0)))) for k in names]] for a in sorted(allsites)))
    # Reconstruct complete disassembly from the ROM, never store raw traces.
    select={'P=@(WL)','%=X>=P','R=X-P','%=R<8','WL=LL+.ACTOR_Y','QL=@L(WL)','RL=YL-QL','%=RL<8','X=@(BL)-K','X=X+1','@=WL,X','~=0','Y=~','oamwrite=()','AL=.EAST(BL)+1'}
    table(out/'opcodes.csv',['pc','site','bucket','bytes','mnemonic','destination',*names],
        ([f'{a:04x}',spans[mp[a][0]][0],mp[a][4],b[a-0x8000:a-0x8000+OPS[b[a-0x8000]][0]].hex(),
          OPS[b[a-0x8000]][1],mp[a][5],*[','.join(f'{cost}x{count}' for cost,count in sorted(allpc[a].get(k,{}).items())) for k in names]]
         for a in sorted(allpc) if mp[a][3] in select and mp[a][1] in {'hit','advance','oamprep','prepare','overlap','move'}))
    write_json(out/'rows.json',summary)
if __name__=='__main__':main()
