"""Generate compact, deterministic evidence; raw PC logs stay outside git."""
import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from capture_current import HERE, REF, ab, c, g
from analyse import BUCKET, GAME, log_rows, table
from attribution import classify, walk
from alternatives import alternatives


def ref(path):
    return json.loads((HERE.parent/path).read_text())


def stats(points):
    v=sorted(points)
    return dict(n=len(v),mean=round(sum(v)/len(v),2),median=v[(len(v)-1)//2],
                p90=v[(len(v)-1)*9//10],maximum=v[-1],above_29780=sum(x>29780 for x in v))


def snapshot(s):
    return dict(x=s[1],y=s[48],score=s[20],phase=s[23],event=s[24],
                actors=[[s[1+j],s[48+j],s[8+j],s.get(15+j,0)] for j in range(5)],
                shots=[[s[32+j],s[56+j],s[40+j]] for j in range(8)])


def main(raw,out):
    raw=raw.resolve();out.mkdir(parents=True,exist_ok=True)
    sites=json.loads((raw/'sites.json').read_text())
    phase0=ref('profile/evidence/rows.json');snap=ref('profile/evidence/routes.json')['state']
    p0sites=list(csv.reader((HERE.parent/'profile/evidence/sites.csv').open()))
    p0col={x.split(':')[0]:i for i,x in enumerate(p0sites[0]) if i>=3}
    previf=ref('if-compare/evidence/candidate.json')
    prevst=ref('storage-transfer/evidence/candidate.json')
    ticks=[];details={};routes={};cost_rows=[];code_rows=[];hit_rows=[];p0_rows=[];alt_rows=[]
    for mode in ('journey','natural','peak'):
        d=raw/('peak' if mode=='peak' else 'play')
        b=(d/'integrated.nes').read_bytes()[16:32784]
        lab={k:int(v,16) for v,k in re.findall(r'^al (\w+) \.(\S+)$',(d/'cross.lbl').read_text(),re.M)}
        mp,sp,direct=classify(b,sites,lab)
        rows=list(csv.DictReader((raw/(mode+'.csv')).open())); states=g.oracle(mode)
        net=defaultdict(list);hud=Counter();changes=[]
        for i,(r,state) in enumerate(zip(rows,states,strict=True)):
            v=int(r['wall'])-int(r['wait'])
            f=int(r['frame'])-int(rows[i-1]['frame']) if i else None
            dirty=int(r['dirty'])>=0;delta=None
            if r['tag'].startswith('tick'):
                assert i>0
                for k in ('all',f'{f}frame','dirty' if dirty else 'clean',f'{f}frame/'+('dirty' if dirty else 'clean')):
                    net[k].append(v)
                visible=lambda s:(s[20],sum(s[j]>>8 for j in (10,11,12)),s[23])
                delta=int(visible(state['state'])!=visible(states[i-1]['state']))
                assert bool(delta)==bool(state['state'][24]&0x34)
                hud['changed' if delta else 'unchanged']+=1
                hud['changed_cycles' if delta else 'unchanged_cycles']+=int(r['hud'])
                if delta:changes.append(i)
            ticks.append([mode,*[r[k] for k in g.FIELDS],v,f,delta])
        # Candidate guard: unchanged 14; changed 9 or 10 if branch crosses.
        hud['saving_lo']=hud['unchanged_cycles']-14*hud['unchanged']-10*hud['changed']
        hud['saving_hi']=hud['unchanged_cycles']-14*hud['unchanged']-9*hud['changed']
        routes[mode]=dict(net={k:stats(v) for k,v in sorted(net.items())},hud=dict(hud),
                          hud_changed_ticks=changes,publications=len(rows),
                          min_vblank=min(int(r['residual']) for r in rows),
                          max_game=REF['routes'][mode]['max_game'])
        paths=[raw/f'capture-{mode}/trace.txt',*sorted(raw.glob(f'extra-{mode}/capture-{mode}/trace.txt'))]
        for path in paths:
            trace,hits=log_rows(path.read_text())
            for tag,tr in trace.items():
                idx=int(tag[4:]); key=f'{mode}/{idx}';row=rows[idx];state=states[idx]
                assert tag==row['tag']
                details[key],cnt,cy,hist,vis=walk(row,tr,hits[tag],b,lab,mp,sp,direct)
                ds=details[key]
                ds['state']=dict(pad=state['pad'],before=snapshot(states[idx-1]['state']),after=snapshot(state['state']))
                if key in snap:
                    assert all(ds['state'][k]==snap[key][k] for k in ds['state'])
                    assert all(int(row[a])==snap[key][z] for a,z in [('dirty','dirty'),('x','camera'),('L','window')])
                    # Same work by source and procedure. Cycles and PCs changed.
                    assert ds['calls']==phase0[key]['edges']
                    ds['p0_procedures']={k:[phase0[key]['procedure_exclusive'][k],phase0[key]['procedure_inclusive'][k]]
                                          for k in ds['exclusive']}
                dr=defaultdict(lambda:[0,0])
                for p,k in direct.items():
                    dr[k][0]+=cnt[p];dr[k][1]+=cy[p]
                ds['direct_count_cycles']=dict(dr)
                if tag in REF['routes'][mode]['selected']:
                    sr=prevst['routes'][mode]['selected'][tag]
                    assert all(dr[k]==sr['totals'][k][:2] for k in ('read','write'))
                    assert dr['sub']==REF['routes'][mode]['selected'][tag]['totals']['sub'][:2]
                    cmp=previf['routes'][mode]['selected'][tag]
                    assert dr['if'][0]==cmp['if_count']
                    ds['signed_if_prior_cycles']=cmp['if_cycles']
                    if key=='journey/193':
                        assert [dr[k][0] for k in ('if','read','write','sub')]==[121,75,20,39]
                sums,unit,overlap,y,visits,pred,helpers=alternatives(mp,sp,direct,cnt,cy,hist,vis,lab)
                ds.update(predicates=pred,helper_calls=helpers,helper_call_cycle_histogram=unit,helper_overlap=overlap,y_first=y)
                for k,(n,old,lo,hi) in sums.items():alt_rows.append([key,k,n,old,lo,hi,old-hi,old-lo])
                hit_rows.extend([key,*v] for v in visits)
                for p in sorted(cnt):
                    q,form=mp[p][1],mp[p][3];name,h,seq=sp[p]
                    # Record all active sites without copying prior evidence.
                    cost_rows.append([key,f'{p:04x}',name,direct.get(p,''),cnt[p],cy[p]])
                    if key in p0col and (p in direct or form=='X=@(BL)-K' or re.fullmatch(r'\*=[A-Z][LH]?(?:<|>=)\d+',form)):
                        old=[x for x in p0sites[1:] if x[1]==name]
                        if old:
                            z,=old;visits0,_,_,oldtotal=map(int,z[p0col[key]].split('/'))
                            assert cnt[p]==visits0,(key,name,cnt[p],visits0)
                            p0_rows.append([key,name,z[0],f'{p:04x}',cnt[p],oldtotal,cy[p]])
                    selected=(q=='hit' and form in ('P=@(WL)','%=X>=P','R=X-P','%=R<8','WL=LL+.ACTOR_Y','QL=@L(WL)','RL=YL-QL','%=RL<8') or
                              q=='oamprep' and form=='X=@(BL)-K' or q=='prepare' and form=='*=IL<28' or
                              q=='advance' and form=='X=X+1' or q=='hudprep' and form=='*=R>=100')
                    if selected:
                        for a,op,mn,arg,dest in seq:
                            v=hist.get(a,{})
                            code_rows.append([key,name,f'{a:04x}',mp[a][4],b[a-32768:a-32768+c.width(op)].hex(),
                                              mn,dest,';'.join(f'{k}x{n}' for k,n in sorted(v.items()))])
    assert len(ticks)==777
    table(out/'publications.csv',['mode',*g.FIELDS,'net','interval','hud_changed'],ticks)
    table(out/'candidates.csv',['row','alternative','count_or_remaining_calls','measured','static_low','static_high','saved_low','saved_high'],alt_rows)
    table(out/'visits.csv',['row','enemy','x','y','enemy_x','enemy_y','X_measured','Y_measured','Y_static'],hit_rows)
    table(out/'opcodes.csv',['row','source','pc','bucket','hex','opcode','runtime','cycles_x_count'],code_rows)
    site_matrix=defaultdict(dict)
    for row,p,name,kind,n,cy in cost_rows:site_matrix[p,name,kind][row]=f'{n}/{cy}'
    table(out/'sites.csv',['pc','procedure:line:source','direct',*details],
          ([*s,*[v.get(row,'') for row in details]] for s,v in sorted(site_matrix.items())))
    table(out/'paired-sites.csv',['row','source','pc_P0','pc_current','visits','P0','current'],p0_rows)
    c.write_json(out/'routes.json',routes);c.write_json(out/'details.json',details)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('raw',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args();main(a.raw,a.out)
