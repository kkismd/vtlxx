"""Reproduce the old and new official ROM comparisons for Task #1264."""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.dont_write_bytecode=True
from product import HERE,PERF,c,split,build,equivalent
import record_hits as m
import fixtures

def aligned(old,new):
    # #1207 locates the player's call on the historical source line. Match all
    # unchanged tokens and use their original line numbers, not a guessed delta.
    a=[r for r in old if r[1]!='hit'];b=[r for r in new if r[1]!='hit']
    assert [(q,t) for _,q,_,t in a]==[(q,t) for _,q,_,t in b]
    return [[pc,q,l,t] for (pc,q,_,t),(_,_,l,_) in zip(b,a,strict=True)]

def main(raw,cli):
    raw.mkdir(parents=True,exist_ok=False)
    versions=[build(raw/side,cli,i) for i,side in enumerate(m.SIDES)]
    a,b=versions
    code={k:equivalent(a[0][k],b[0][k],a[3],b[3]) for k in a[0]}
    report=dict(code=code);ledgers=[]
    old_report=json.loads((PERF/'hud-dirty/evidence/report.json').read_text())['candidate']
    old_rows={(r['mode'],r['tag']):r for r in csv.DictReader((PERF/'hud-dirty/evidence/updates.csv').open())}
    digest=json.loads((PERF/'hit-visits/evidence/routes.json').read_text())['rom']
    assert all(a[0][k]['info']['rom_sha256']==sha for k,sha in digest.items())
    for i,((p,e,sites,h),side) in enumerate(zip(versions,m.SIDES,strict=True)):
        out=raw/side
        result=dict(products={k:v['info'] for k,v in p.items()},hit_pcs=h,routes={})
        report[side]=result; ledgers.append([])
        for mode in m.MODES:
            special=mode=='peak';k='peak' if special else 'play'
            ent=e if special else {k:v for k,v in e.items() if k not in ('delay','probe')}
            rows,summary=m.observe(out/('run-'+mode),p[k],ent,mode,h)
            result['routes'][mode]=summary;ledgers[i].extend(rows)
            if not i:
                for r in rows:
                    got=old_rows.pop((mode,r['tag']))
                    assert all(got[j]==str(r[j]) for j in [*m.g.FIELDS,'net','interval'])
            print(side,mode,summary['frames'],summary['net'],flush=True)
        result['fire']=split.fire_checks(out,p,aligned(a[2],sites),split.fire.capture)
        split.resources(c.ROOT,cli,out/'play',out/'resources')
        result['resources']=json.loads((out/'resources/resources.json').read_text())
        result['fixture']=fixtures.check(out/'fixture',cli,p['play'],e,h,i)
        result['callers']=fixtures.callers(out/'callers',cli,p['play'],e,h,i)
        if i:
            result['negative']=[fixtures.check(out/('negative-'+k),cli,p['play'],e,h,i,k) for k in ('low-only','reverse')]
    assert not old_rows and report['baseline']['resources']==old_report['resources']
    for side in ('raw','sim6502'):
        assert report['baseline']['resources'][side]==report['candidate']['resources'][side]
    assert report['baseline']['fire']==report['candidate']['fire']==old_report['fire']
    for name in report['baseline']['fire']:
        a,b=[(raw/side/('fire-'+name)/'trace.txt').read_bytes() for side in m.SIDES]
        assert a==b
    for a,b in zip(*ledgers,strict=True):
        assert all(a[k]==b[k] for k in ('mode','tag','x','L','dirty','hit_calls','hit_matches'))
    out=raw/'evidence';out.mkdir()
    for side,rows in zip(m.SIDES,ledgers,strict=True):m.save(out/(side+'.csv'),rows)
    c.write_json(out/'report.json',report)
    print('HIT_X_FIRST_COMPLETE',flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('out',type=Path);ap.add_argument('cli',type=Path)
    args=ap.parse_args();raw=args.out.resolve()
    assert not raw.is_relative_to(c.ROOT)
    main(raw,args.cli.resolve())
