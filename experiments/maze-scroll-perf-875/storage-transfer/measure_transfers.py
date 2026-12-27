"""Measure only the ten whole-cell transfers on the unmarked G3 ROM. Reuse
the separately verified #1190 source/PC mapping, input and rendering oracle."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / 'if-compare'))
import measure as ab
from analyse import pc_map, log_rows, GAME

c, g = ab.c, ab.g
BASE_ROM = '1b6fdbaa8443823afc3cddcdd27f0b708d5e918dacc33c27be079e963f20d9d6'


def kind(token):
    if re.fullmatch(r'[A-Z]=@\([A-Z][HL]\)', token):
        return 'read'
    if re.fullmatch(r'@=[A-Z][HL],[A-Z]', token):
        return 'write'
    return None


def main():
    p = argparse.ArgumentParser()
    for k in ['out', 'cli', 'checkout']:
        p.add_argument(k, type=Path)
    p.add_argument('--baseline', action='store_true')
    p.add_argument('--saved-traces', action='store_true')
    a = p.parse_args()
    out, cli, checkout = map(Path.resolve, (a.out, a.cli, a.checkout))
    out.mkdir(parents=True, exist_ok=True)
    c.EXPECTED = BASE_ROM
    products, entries, sites = ab.build(out, cli, a.baseline)
    ev = {'products': {}, 'routes': {}, 'templates': {}}
    play = products['play']
    b = play['rom'].read_bytes()[16:32784]
    mp, spans = pc_map(b, sites, {v:k for k,v in play['labs'].items()})
    for pc, (name, code, seq) in spans.items():
        token = mp[pc][3]
        k = kind(token)
        if not k:
            continue
        ops = [i[1] for i in seq]
        want = ([0xa5,0xa2,0x20,0x20,0xa2,0x20] if k=='read' else
                [0xa5,0xa2,0x20,0xa5,0xa6,0x20,0x20]) if a.baseline else (
                [0xa4,0xb9,0x85,0xb9,0x85] if k=='read' else [0xa4,0xa5,0x99,0xa5,0x99])
        assert ops == want, (name, ops)
        ev['templates'][name] = code
    assert Counter(kind(k.split(':',2)[2]) for k in ev['templates']) == {'read':7, 'write':3}

    for mode in ['peak', 'journey', 'natural']:
        prod = products['peak' if mode=='peak' else 'play']
        path = out/('capture-'+mode)/'trace.txt'
        e = {k:v for k,v in entries.items() if mode=='peak' or k not in ('probe','delay')}
        log = path.read_text() if a.saved_traces and path.exists() else ab.observe(out,prod,e,sites,mode)
        old = json.loads((HERE.parent/'if-compare/evidence/candidate.json').read_text())['routes'][mode]
        rows = [dict(zip(g.FIELDS,s[4:].split(','),strict=True)) for s in log.splitlines() if s.startswith('ROW ')]
        saved = list(csv.DictReader((c.G3/'evidence'/f'{mode}.csv').open()))
        assert len(rows)==len(saved)==len(g.oracle(mode))
        for r,s in zip(rows,saved,strict=True):
            assert all(r[k]==s[k] for k in ['tag','x','L','dirty'])
            assert sum(int(r[k]) for k in g.FIELDS[6:-1])==int(r['wall'])
        frames = [int(r['frame']) for r in rows]
        route = dict(publications=len(rows),frame_intervals={str(k):v for k,v in sorted(Counter(b-a for a,b in zip(frames,frames[1:])).items())},
             min_vblank=min(int(r['residual']) for r in rows),max_game=max(sum(int(r[k]) for k in GAME) for r in rows[1:]),
             state=next(s for s in log.splitlines() if s.startswith('STATE ')),resource=next(s for s in log.splitlines() if s.startswith('RESOURCE ')),selected={})
        if a.baseline:
            assert all(route[k]==old[k] for k in route if k!='selected')
        traces,_ = log_rows(log)
        for idx in c.TICKS.get(mode,[]):
            tag=f'tick{idx}';t=traces[tag];irq=False;site=None;by_site={};r=next(x for x in rows if x['tag']==tag)
            nmi=prod['labs']['nes_nmi_registered']
            for n,(pc,cy) in enumerate(t):
                if n+1<len(t) and t[n+1][0]==nmi:cy-=7
                if pc==nmi:irq=True
                if irq:
                    if b[pc-0x8000]==0x40: irq=False
                    continue
                if pc>=g.BASE:site=mp[pc][0]
                assert site is not None
                name=spans[site][0]
                if name not in ev['templates']:continue
                v=by_site.setdefault(name,[0,0,0])
                v[0]+=pc==site;v[1]+=cy;v[2]+=b[pc-0x8000]==0x20
            assert not irq
            counts={}
            for k in ('read','write'):
                vv=[v for name,v in by_site.items() if k==kind(name.split(':',2)[2])]
                counts[k]=[sum(x[i] for x in vv) for i in range(3)]
            if not a.baseline:
                assert all(counts[k][1:]==[counts[k][0]*cy,0] for k,cy in [('read',17),('write',19)])
            values=dict(game=sum(int(r[k]) for k in GAME),wall=int(r['wall']),nmi=int(r['nmi'])//98,
                wait=int(r['wait']),dma=int(r['dma']),residual=int(r['residual']))
            if a.baseline:assert all(v==old['selected'][tag][k] for k,v in values.items())
            route['selected'][tag]=dict(**values,totals=counts,sites=by_site)
        ev['routes'][mode]=route
        print(mode,route['frame_intervals'],flush=True)
    for k,v in products.items():
        ev['products'][k]=dict(info=v['info'],map=ab.digest(v['d']/'cross.map',checkout),labels=ab.digest(v['d']/'cross.lbl'))
    c.write_json(out/'summary.json',ev)

if __name__=='__main__':
    main()
