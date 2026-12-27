"""Observe the pinned, unmarked ROM. Never run the map-only product."""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'word-arithmetic'))
from measure_arithmetic import ab, c, g

ROM = '619f38290490660301ae8d6003a41de135019501e8f7a101e62c5c7ce76150e1'
REF = json.loads((HERE.parent/'word-arithmetic/evidence/candidate.json').read_text())


def capture(out, cli):
    out = out.resolve()
    assert not out.is_relative_to(c.ROOT)
    out.mkdir(parents=True)  # refuse stale captures
    c.EXPECTED = ROM
    prods, entries, sites = ab.build(out, cli.resolve(), True)
    digests = {k:dict(info=v['info'],map=ab.digest(v['d']/'cross.map',c.ROOT),
                      labels=ab.digest(v['d']/'cross.lbl')) for k,v in prods.items()}
    assert digests == REF['products']
    c.write_json(out/'products.json', digests)
    c.write_json(out/'sites.json', sites)
    maxima = []
    for mode in ('peak','journey','natural'):
        v = prods['peak' if mode=='peak' else 'play']
        e = {k:p for k,p in entries.items() if mode=='peak' or k not in ('probe','delay')}
        log = ab.observe(out,v,e,sites,mode)
        result = ab.ledger(v,sites,mode,log,False)
        result['frame_intervals'] = {str(k):n for k,n in result['frame_intervals'].items()}
        old = REF['routes'][mode]
        assert all(result[k]==old[k] for k in old if k!='selected')
        for tag,sel in old['selected'].items():
            assert all(sel[k]==result['selected'][tag][k] for k in ('game','wall','nmi','wait','dma','residual'))
        rows = [dict(zip(g.FIELDS,line[4:].split(','),strict=True)) for line in log.splitlines() if line.startswith('ROW ')]
        with (out/f'{mode}.csv').open('w') as f:
            w=csv.DictWriter(f,g.FIELDS,lineterminator='\n'); w.writeheader(); w.writerows(rows)
        run = max((int(r['wall'])-int(r['wait']),int(r['tag'][4:]),mode)
                  for r in rows if r['tag'].startswith('tick'))
        maxima.append(run)
        print(mode, run, result['frame_intervals'],flush=True)
    # The loss path is not injected; cover it even if its max is not global.
    for _,i,mode in maxima:
        if i in c.TICKS.get(mode,[]): continue
        old_ticks = c.TICKS.get(mode,[])[:]
        c.TICKS[mode] = [i]
        d = out/('extra-'+mode); d.mkdir()
        v = prods['peak' if mode=='peak' else 'play']
        e = {k:p for k,p in entries.items() if mode=='peak' or k not in ('probe','delay')}
        log = ab.observe(d,v,e,sites,mode)
        a = [s for s in log.splitlines() if s.startswith('ROW ')]
        b = (out/('capture-'+mode)/'trace.txt').read_text().splitlines()
        assert a==[s for s in b if s.startswith('ROW ')]
        c.TICKS[mode]=old_ticks


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('temp',type=Path);p.add_argument('cli',type=Path)
    args=p.parse_args(); capture(args.temp,args.cli)
