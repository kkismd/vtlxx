"""#1210: run only real unmarked products, with source/PC positions verified."""
import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'word-arithmetic'))
import measure_arithmetic as ar
from measure_arithmetic import ab, c, g, log_rows, pc_map
sys.path.insert(0, str(HERE.parent/'fire-regression'))
import check as fire

ROM = '619f38290490660301ae8d6003a41de135019501e8f7a101e62c5c7ce76150e1'
REF = json.loads((HERE.parent/'word-arithmetic/evidence/candidate.json').read_text())
PRED = {'journey':{193:7047,229:3402,360:3159,32:1701,195:3159},
        'natural':{193:4860},'peak':{2:8748}}
FIRE = ('right-down','left-down','fresh-held','already-held')


def kind(t):
    m = re.fullmatch(r'[A-Z]=[A-Z]([+-])-?[0-9]+',t)
    return {'+':'add','-':'sub'}[m[1]] if m else None


def stats(points):
    v=sorted(points)
    assert v
    return dict(n=len(v),mean=round(sum(v)/len(v),2),median=v[(len(v)-1)//2],
                p90=v[(len(v)-1)*9//10],maximum=v[-1],above_29780=sum(x>29780 for x in v))


def code(token, labs, old):
    d,l,op,n=re.fullmatch(r'([A-Z])=([A-Z])([+-])(-?[0-9]+)',token).groups()
    minus=op=='-';n=int(n)&65535
    a=labs['rt_regs'];d=a+2*(ord(d)-65);l=a+2*(ord(l)-65)
    def jsr(k):return b'\x20'+labs[k].to_bytes(2,'little')
    if old:
        return (bytes([0xa5,l,0xa6,l+1])+jsr('rt_push')+bytes([0xa9,n&255,0xa2,n>>8])+
                jsr('rt_push')+jsr('rt_sub' if minus else 'rt_add')+
                bytes([0xa2,(d-a)//2])+jsr('rt_store_reg'))
    op=0xe9 if minus else 0x69
    return bytes([0x38 if minus else 0x18,0xa5,l,op,n&255,0x85,d,
                  0xa5,l+1,op,n>>8,0x85,d+1])


def fire_layout(prod,sites):
    def addr(owner,token):
        p,=[p for p,q,_,t in sites if (q,t)==(owner,token)]
        return p
    def target(p):
        b=prod['rom'].read_bytes();i=16+p-0x8000
        assert b[i]==0x20
        return int.from_bytes(b[i+1:i+3],'little')
    labs=prod['labs']
    e={k:addr('game',k+'=()') for k in ('actors','sight','shots')}
    e.update(saved=addr('game','player=()'),pop=addr('shots','%=~'),
             attempt=target(next(p for p,q,line,t in sites if q=='shots' and line==300 and t=='tryfire=()')),
             fire=target(addr('tryfire','fire=()')),sample=target(addr('tick','sample=()')),
             commit=target(addr('publish','commit=()')),reg=labs['rt_regs'],
             lo=labs['rt_stack_lo'],hi=labs['rt_stack_hi'],depth=labs['rt_depth'])
    assert target(e['pop'])==labs['rt_pop_condition']
    return e


def collect(out, cli, checkout, baseline):
    assert not out.is_relative_to(c.ROOT)
    out.mkdir(parents=True)
    c.EXPECTED=ROM;c.TICKS={k:list(v) for k,v in PRED.items()}
    prods,entries,sites=ab.build(out,cli,baseline)
    ev=dict(products={},routes={},templates={},fire={},classification={})
    row_table=[]
    prior_rows=list(csv.DictReader((HERE.parent/'reprofile/evidence/publications.csv').open()))
    for mode in ('peak','journey','natural'):
        prod=prods['peak' if mode=='peak' else 'play']
        e={k:v for k,v in entries.items() if mode=='peak' or k not in ('probe','delay')}
        log=ab.observe(out,prod,e,sites,mode)
        route=ab.ledger(prod,sites,mode,log,False)
        route['frame_intervals']={str(k):v for k,v in route['frame_intervals'].items()}
        b=prod['rom'].read_bytes()[16:32784]
        mp,spans=pc_map(b,sites,{v:k for k,v in prod['labs'].items()})
        targets={pc:(name,kind(mp[pc][3])) for pc,(name,_,_) in spans.items() if kind(mp[pc][3])}
        for pc,(name,_) in targets.items():
            _,actual,seq=spans[pc]; token=mp[pc][3]
            assert bytes.fromhex(actual)==code(token,prod['labs'],baseline),(name,actual)
            ev['templates'][name]=actual
        # Observe unaffected byte and previous direct arithmetic independently.
        ev['classification']={'immediate':len(targets),'by_operator':dict(Counter(k for _,k in targets.values())),
                              'cell_cell':sum(bool(re.fullmatch(r'[A-Z]=[A-Z][+-][A-Z]',mp[p][3])) for p in spans),
                              'byte':sum(bool(re.fullmatch(r'[A-Z][LH]=.*[+-].*',mp[p][3])) for p in spans)}
        assert ev['classification']['immediate']==19 and ev['classification']['cell_cell']==5
        rows=[dict(zip(g.FIELDS,s[4:].split(','),strict=True)) for s in log.splitlines() if s.startswith('ROW ')]
        if baseline:
            saved=[r for r in prior_rows if r['mode']==mode]
            assert len(saved)==len(rows)
            assert all(all(a[k]==b[k] for k in g.FIELDS) for a,b in zip(saved,rows,strict=True))
        statsrows=[r for r in rows if r['tag'].startswith('tick')]
        assert len(statsrows)=={'peak':1,'journey':539,'natural':233}[mode]
        route['stats']={k:stats([f(r) for r in statsrows]) for k,f in {
            'net':lambda r:int(r['wall'])-int(r['wait']),
            'game':lambda r:sum(int(r[k]) for k in ('game','player','actors','sight','shots','contacts')),
            'wall':lambda r:int(r['wall']),
            'draw':lambda r:sum(int(r[k]) for k in ('camera','prepare','oam','hud','dma','transfer','scroll','commit'))
        }.items()}
        if mode!='peak':
            route['updates_per_second_60']=round(60*len(statsrows)/sum(int(k)*n for k,n in route['frame_intervals'].items()),2)
        for r in rows:row_table.append([mode,*[r[k] for k in g.FIELDS],int(r['wall'])-int(r['wait'])])
        for tag,trace in log_rows(log)[0].items():
            row={k:v for k,v in route['selected'][tag].items() if k in ('game','wall','nmi','wait','dma','residual')}
            active=None;irq=False;agg={};nmi=prod['labs']['nes_nmi_registered']
            for i,(pc,cy) in enumerate(trace):
                if i+1<len(trace) and trace[i+1][0]==nmi:cy-=7
                if pc==nmi:irq=True
                if irq:
                    if b[pc-0x8000]==0x40:irq=False
                    continue
                if pc>=g.BASE:active=mp[pc][0]
                if active not in targets:continue
                name,k=targets[active]
                v=agg.setdefault(name,[0,0,0]);v[0]+=pc==active;v[1]+=cy;v[2]+=b[pc-0x8000]==0x20
            assert not irq and agg
            assert all(v[1:]==[(261 if baseline else 18)*v[0],(7 if baseline else 0)*v[0]] for v in agg.values()),agg
            row['sites']=agg
            row['totals']={k:[sum(v[i] for name,v in agg.items() if kind(name.split(':',2)[2])==k)
                              for i in range(3)] for k in ('add','sub')}
            assert sum(v[0] for v in agg.values())*243==PRED[mode][int(tag[4:])],(tag,agg)
            row['predicted_saving']=PRED[mode][int(tag[4:])]
            route['selected'][tag]=row
        if baseline:
            assert all(route[k]==REF['routes'][mode][k] for k in REF['routes'][mode] if k!='selected')
        ev['routes'][mode]=route
        print(mode, route['frame_intervals'],route['stats']['net'],flush=True)
    for k,p in prods.items():
        ev['products'][k]=dict(info=p['info'],map=ab.digest(p['d']/'cross.map',checkout),labels=ab.digest(p['d']/'cross.lbl'))
    if baseline:assert ev['products']==REF['products']
    e=fire_layout(prods['play'],sites);ev['fire']['pc']={k:hex(v) for k,v in e.items()}
    for name in FIRE:
        pads=fire.ROUTES[name];folder=out/('fire-'+name)
        rows=fire.capture(folder,prods['play']['rom'],e,pads)
        events=fire.verify(rows,pads);fire.cover(name,events)
        ev['fire'][name]={'summary':fire.row_summary(folder,events),'events':events[len(fire.BASE):]}
    c.write_json(out/'summary.json',ev)
    with (out/'publications.csv').open('w') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['mode',*g.FIELDS,'net']);w.writerows(row_table)


def compare(old,new):
    ar.kind=kind
    result=ar.compare(old,new)
    a=json.loads((old/'summary.json').read_text());b=json.loads((new/'summary.json').read_text())
    for name in FIRE:
        assert a['fire'][name]==b['fire'][name]
        assert (old/('fire-'+name)/'trace.txt').read_bytes()==(new/('fire-'+name)/'trace.txt').read_bytes()
    for mode, pred in PRED.items():
        for i,want in pred.items():
            x=a['routes'][mode]['selected'][f'tick{i}'];y=b['routes'][mode]['selected'][f'tick{i}']
            assert {k:v[0] for k,v in x['sites'].items()}=={k:v[0] for k,v in y['sites'].items()}
            assert sum(v[1] for v in x['sites'].values())-sum(v[1] for v in y['sites'].values())==want
        assert a['routes'][mode]['state']==b['routes'][mode]['state']
    c.write_json(new/'comparison.json',result)
    print(result,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path);p.add_argument('cli',type=Path);p.add_argument('checkout',type=Path)
    p.add_argument('--baseline',action='store_true');p.add_argument('--compare-with',type=Path)
    a=p.parse_args();collect(a.out.resolve(),a.cli.resolve(),a.checkout.resolve(),a.baseline)
    if a.compare_with:compare(a.compare_with.resolve(),a.out.resolve())
