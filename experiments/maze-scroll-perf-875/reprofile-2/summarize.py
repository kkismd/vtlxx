"""Compact ledger of actual costs and independent, non-additive alternatives."""
import argparse
from collections import Counter, defaultdict
import csv
import json
import re
from pathlib import Path
from remeasure import (BUDGET, GAME, HERE, MODES, PERF, REF, TICKS, at, c,
                       classify, eq, g, log_rows, ranges_for, stats, table)

from alternatives import alternatives as compare_prior_models


def candidates(r,state,old,sites):
    # Stage would use its existing scratch, not add an OAM or score cache.
    visible=lambda s:(s[20],sum(s[j]>>8 for j in (10,11,12)),s[23])
    changed=visible(state)!=visible(old)
    assert changed==bool(state[24]&0x34)
    h=int(r['hud'])
    # In stage: EL=@L(.EVENT)&52; %=EL [ hudprep=() ]. The old outer JSR
    # is not part of the measured hud scope; account for it on BOTH sides.
    ans={'HUD':(h+6,(h+6+15 if changed else 17),(h+6+16 if changed else 17))}
    for cat in ('storage-sub','while8','while16'):
        paid=lo=hi=0
        for name,(count,cy,false) in sites.items():
            proc,_,tok=name.split(':')
            if cat=='storage-sub' and tok=='X=@(BL)-K':
                assert not false
                low=high=25*count # aligned planes on this NES link
            elif cat=='while8' and (proc,tok)==('prepare','*=IL<28'):
                low,high=8*(count-false)+10*false,9*(count-false)+10*false
            elif cat=='while16' and proc=='hudprep' and tok.startswith('*=R>='):
                # LDA/CMP/LDA/SBC #imm (10), BVC/EOR (3..4, +1 on
                # crossing taken BVC), BPL (3..4 true; 2+JMP3 false).
                low=16*(count-false)+18*false;high=18*(count-false)+19*false
            else:continue
            paid+=cy;lo+=low;hi+=high
        ans[cat]=(paid,lo,hi)
    n=sum(v[0] for k,v in sites.items() if k.endswith(':X=@(BL)-K'))
    ans['storage-two-existing']=(ans['storage-sub'][0],37*n,37*n)
    return changed,ans


def main(raw,out):
    out.mkdir(parents=True,exist_ok=True)
    sites=json.loads((raw/'sites.json').read_text())
    freq=json.loads((PERF/'if-equality/evidence/candidate-frequency.json').read_text())
    old=list(csv.DictReader((PERF/'if-equality/evidence/candidate-publications.csv').open()))
    details={};routes={};source={};over=[];allstats=[]
    for mode in MODES:
        d=raw/('peak' if mode=='peak' else 'play')
        b=(d/'integrated.nes').read_bytes()[16:32784]
        assert g.sha((d/'integrated.nes').read_bytes())==REF['products'][d.name]['rom_sha256']
        labs={k:int(v,16) for v,k in re.findall(r'^al (\w+) \.(\S+)$',(d/'cross.lbl').read_text(),re.M)}
        mp,sp,kinds=classify(b,sites,labs)
        names,_=ranges_for(mp,sp)
        if not source:
            for p in sorted(set(kinds)|{p for p in sp if sp[p][0] in names}):
                source[sp[p][0]]=[f'{p:04x}',sp[p][1],kinds.get(p,'generic')]
        else:
            assert all(source[n][:2]==[f'{p:04x}',h] for p,(n,h,_) in sp.items() if n in source)
        log=(raw/f'capture-{mode}/trace.txt').read_text()
        rows=[dict(zip(g.FIELDS,line[4:].split(','),strict=True)) for line in log.splitlines() if line.startswith('ROW ')]
        assert [[r[k] for k in g.FIELDS] for r in rows]==[[r[k] for k in g.FIELDS] for r in old if r['mode']==mode]
        assert [s for s in log.splitlines() if s.startswith('STATE ')]==[REF['routes'][mode]['state']]
        sparse={}
        for line in log.splitlines():
            if line.startswith('SITES '):
                _,tag,cols=line.split()
                assert tag not in sparse
                sparse[tag]=dict(zip(names,(list(map(int,v.split(','))) for v in cols.split(';')),strict=True))
        assert list(sparse)==[r['tag'] for r in rows]
        key,=[k for k in names if k.endswith(':%=X==767')]
        assert [sum(v[key][i] for v in sparse.values()) for i in (0,1)]==[freq[mode][key][k] for k in ('calls','cycles')]
        states=g.oracle(mode);traces,hits=log_rows(log)
        assert set(traces)=={f'tick{i}' for i in TICKS[mode]}
        for tag,tr in traces.items():
            row=next(r for r in rows if r['tag']==tag)
            ds,n,cy,hist,vis=at.walk(row,tr,hits[tag],b,labs,mp,sp,kinds)
            assert ds['negative_misclass_rejected'] and ds['unmatched']==0
            bucket=defaultdict(lambda:[0,0])
            for p,k in kinds.items():
                bucket[k][0]+=n[p];bucket[k][1]+=cy[p]
            # Aggregates alone would accept a cost-neutral classification swap.
            # Check the entire X==767 span versus an independent sparse timer;
            # walk separately exercises the cost-neutral negative for hit/read.
            ds['backedges']={}
            for p,(name,h,seq) in sp.items():
                if name in sparse[tag]:
                    calls,cost,false=sparse[tag][name]
                    assert [n[p],cy[p]]==[calls,cost],(mode,tag,name)
                    if mp[p][3].startswith('*='):
                        back=[a for _,_,ins in sp.values() for a,op,_,dst,_ in ins if op==0x4c and dst==p]
                        visits=sum(sum(hist.get(a,{}).values()) for a in back)
                        assert back and visits==calls-false,(name,visits,calls,false)
                        if calls:ds['backedges'][name]=[','.join(f'{x:04x}' for x in back),visits,3*visits]
                    if name==key:
                        assert kinds[p]=='1232/==' and len(bytes.fromhex(h))==15
                        assert all(mp[a][4]=='compare16' for a,*_ in seq)
                    if name.endswith(':P=@(WL)') and name.startswith('hit:'):
                        assert cost==17*calls
            # Reprice the previous mixed-storage hypothesis and the hit ordering
            # using *current* instruction intervals/operands, not its old costs.
            savings,_,overlap,y,_,_,helpers=compare_prior_models(mp,sp,kinds,n,cy,hist,vis,labs)
            mixed=sum(v[1] for name,v in sparse[tag].items() if name.endswith(':X=@(BL)-K'))
            assert savings.get('storage_sub',[0,0])[1]==mixed
            ds['other_checks']={'Y_first':y,'generic_arithmetic_calls':helpers,
                'generic_arithmetic_cost_and_model':savings.get('#955',[0,0,0,0]),
                'mixed_storage_overlap_calls':overlap.get('storage_sub',0)}
            ds['direct_calls_cycles']=dict(bucket)
            ds['direct_calls_cycles'].setdefault('1232/!=',[0,0])
            ds['range_calls_cycles_false']={name:v for name,v in sparse[tag].items() if v[0]}
            ds['dma_procedure_without_stall']=int(row['dma'])-ds['dma_stall']
            # Keep detailed by-form and procedure scope once per representative.
            details[f'{mode}/{tag}']=ds
        site_sums=defaultdict(lambda:defaultdict(lambda:[0,0,0]))
        groups=defaultdict(list); sums=defaultdict(list);fr=Counter();changed_tags=[]
        sections=g.FIELDS[6:-1]
        for i,(r,s) in enumerate(zip(rows,states,strict=True)):
            if not r['tag'].startswith('tick'):continue
            frdiff=int(r['frame'])-int(rows[i-1]['frame']);fr[frdiff]+=1
            net=int(r['wall'])-int(r['wait']);ex=net>BUDGET;dirty=int(r['dirty'])>=0
            assert sum(int(r[k]) for k in sections)==int(r['wall'])
            changed,models0=candidates(r,s['state'],states[i-1]['state'],sparse[r['tag']])
            if changed:changed_tags.append(r['tag'])
            labels=['all','exchange' if dirty else 'no exchange','changed HUD' if changed else 'same HUD']
            if ex:labels+=['over','over exchange' if dirty else 'over no exchange']
            if 161<=i<=194:labels+=['161..194']
            if (mode,i) in (('journey',193),('peak',2),('natural',193)):labels+=['maximum']
            for label in labels:
                groups[label].append((net,frdiff,r));sums[label].append((net,models0))
            for scope in (['all','over'] if ex else ['all']):
                for name,vals in sparse[r['tag']].items():
                    for j,x in enumerate(vals):site_sums[scope][name][j]+=x
            if ex:
                savings=[(z[0]-z[2],z[0]-z[1]) for z in models0.values()]
                over.append([mode,i,frdiff,net,net-BUDGET,int(dirty),int(changed),s['state'][20],sum(s['state'][j]>>8 for j in (10,11,12)),s['state'][23],sum(int(r[k]) for k in GAME),
                             *[r[k] for k in sections],*[x for pair in savings for x in pair]])
        routes[mode]=dict(publications=len(rows),measured_frames=dict(fr),changed_HUD=changed_tags,
          X_eq_767_calls_cycles=[sum(v[key][i] for v in sparse.values()) for i in (0,1)],
          min_vblank=min(int(r['residual']) for r in rows),
          sparse_calls_cycles_false=dict(site_sums),
          deficit_distribution={f'{a}..{b}':sum(a<=n-BUDGET<=b for n,_,_ in groups['over'])
             for a,b in ((1,499),(500,999),(1000,1999),(2000,3999),(4000,7999),(8000,16000))},
          groups={k:dict(net=stats([x[0] for x in vals]),frames=dict(Counter(x[1] for x in vals)),
                         game_group_sum=sum(int(r[z]) for _,_,r in vals for z in GAME),
                         scopes_sum={z:sum(int(r[z]) for _,_,r in vals) for z in sections})
                  for k,vals in groups.items()})
        assert len(groups['all'])=={'peak':1,'journey':539,'natural':233}[mode]
        for label,vals in sums.items():
            for k in vals[0][1]:
                actual=sum(v[k][0] for _,v in vals)
                low=sum(v[k][0]-v[k][2] for _,v in vals);hi=sum(v[k][0]-v[k][1] for _,v in vals)
                allstats.append([mode,label,len(vals),k,actual,low,hi,round(low/len(vals),2),round(hi/len(vals),2),
                    sum(n>BUDGET and n-(v[k][0]-v[k][2])<=BUDGET for n,v in vals),
                    sum(n>BUDGET and n-(v[k][0]-v[k][1])<=BUDGET for n,v in vals)])
    assert Counter(v[0] for v in over)=={'journey':38,'natural':3,'peak':1}
    table(out/'overruns.csv',['mode','tick','actual_frames','net','over','exchange','hud_changed','score','enemies','phase','game_group',*sections,
        *(f'{k}_{w}' for k in ('HUD','storage-sub','while8','while16','storage-two-existing') for w in ('saved_low','saved_high'))],over)
    table(out/'alternatives.csv',['mode','group','updates','candidate','measured_sum','saved_low','saved_high','mean_low','mean_high',
                                  'cross_budget_low','cross_budget_high'],allstats)
    table(out/'spans.csv',['source','pc','bytes','class'],([k,*v] for k,v in source.items()))
    # Each route/tick on its own line; no copy of the 777 unchanged rows,
    # intermediate ROMs or raw PC streams in the committed evidence.
    for file,obj in [('routes.json',routes),('detail.json',details)]:
        with (out/file).open('w') as f:
            f.write('{\n')
            for i,(label,data) in enumerate(obj.items()):
                f.write((',' if i else '')+json.dumps(label)+':{\n')
                items=list(data.items())
                for j,(k,v) in enumerate(items):
                    f.write(' '+json.dumps(k)+':'+json.dumps(v,separators=(',',':'))+(',' if j<len(items)-1 else '')+'\n')
                f.write('}\n')
            f.write('}\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('raw',type=Path);p.add_argument('evidence',type=Path)
    a=p.parse_args();main(a.raw.resolve(),a.evidence.resolve())
