"""A/B of one signed-IF template, not a benchmark framework. Temp products and
instruction traces belong OUTSIDE the repository (see README)."""
import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / 'profile'))
import capture as c
from analyse import GAME, log_rows, pc_map
from candidates import digest
g = c.g

def build(out, cli, baseline):
    products = {mode: g.build(out/mode, cli, g.compose(mode))
                for mode in ('play', 'metadata', 'peak')}
    play, meta, peak = products.values()
    assert play['info']['source_sha256'] == '667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b'
    assert (play['info']['rom_sha256'] == c.EXPECTED) == baseline
    e = g.directory(meta)
    i = e['idle']-g.BASE
    wait = bytes.fromhex('ad1006aa2902f0f88a60')
    assert meta['data'][i:i+len(wait)] == wait
    assert play['data'][:i+len(wait)] == meta['data'][:i+len(wait)] == peak['data'][:i+len(wait)]
    assert g.directory(peak) == e
    marked, tokens = c.marked(g.compose('play'))
    products['map-only'] = g.build(out/'map-only', cli, marked)
    c.OPS[0x50] = (2, 'BVC')
    sites = c.mapping(play, products['map-only'], tokens)
    return products, e, sites

def observe(out, prod, entries, sites, mode):
    # Reuse the G3 state/input/OAM/CIRAM/bus/pixel oracle and #1187 counter.
    L = g.layout(prod, entries)
    hit, = [pc for pc,proc,_,s in sites if proc=='hit' and s=='WL=LL+.ACTOR_X']
    ext = (c.HERE/'capture.lua').read_text()
    script = (c.G3/'observe.lua').read_text()
    for old, new in [('local records={}', ext+'\nlocal records={}'),
        ('origin=cyc();last=origin;', 'origin=cyc();profStart(tag,origin);last=origin;'),
        ("local t=cyc();switch('driver',t)", "local t=cyc();profFinish(t);switch('driver',t)"),
        ("emu.log('VTLXX_RENDER_COMPLETE')", "profLog();emu.log('VTLXX_RENDER_COMPLETE')")]:
        assert script.count(old)==1
        script=script.replace(old,new)
    env=dict(L=L, mode=mode, rows=g.g2.ROWS, natural=g.oracle(mode), OWN=g.g2.OWN,
             selected={f'tick{i}':True for i in c.TICKS.get(mode,[])},hitX=hit)
    d=out/('capture-'+mode);d.mkdir(exist_ok=True)
    lua=d/'observe.lua'
    lua.write_text('\n'.join('local '+k+'='+g.g2.lua(v) for k,v in env.items())+'\n'+script)
    logs=g.run(Path(os.environ['MESEN_AGENT']).resolve(),prod['rom'],lua,g.FRAMES[mode],marker=g.g2.MARKER,timeout=600)
    log=next(x['text'] for x in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if x['event']=='lua_log')
    (d/'trace.txt').write_text(log)
    return log

def ledger(prod, sites, mode, log, baseline):
    saved=list(csv.DictReader((c.G3/'evidence'/f'{mode}.csv').open()))
    rows=[dict(zip(g.FIELDS,s[4:].split(','),strict=True)) for s in log.splitlines() if s.startswith('ROW ')]
    assert len(rows)==len(saved)==len(g.oracle(mode))
    for a,b in zip(rows,saved,strict=True):
        assert all(a[k]==b[k] for k in (g.FIELDS if baseline else ['tag','x','L','dirty']))
        assert sum(int(a[k]) for k in g.FIELDS[6:-1])==int(a['wall'])
    b=prod['rom'].read_bytes()[16:32784]; labs=prod['labs']
    mp,spans=pc_map(b,sites,{v:k for k,v in labs.items()})
    traces,_=log_rows(log); selected={}
    for i in c.TICKS.get(mode,[]):
        tag=f'tick{i}';r=next(x for x in rows if x['tag']==tag);t=traces[tag]
        count=Counter();cost=Counter();by_site={};site=None;irq=False
        for n,(pc,cy) in enumerate(t):
            if n+1<len(t) and t[n+1][0]==labs['nes_nmi_registered']:cy-=7
            if pc==labs['nes_nmi_registered']:irq=True
            if irq:
                if b[pc-0x8000]==0x40: irq=False
                continue
            if pc>=g.BASE:site=mp[pc][0]
            assert site is not None
            name,code,_=spans[site];token=mp[site][3]
            if not re.fullmatch(r'(?:%|\*)=[A-Z](?:<|>=)(?:[A-Z]|\d+)',token):continue
            k='if' if token.startswith('%') else 'while'
            size=len(bytes.fromhex(code))
            assert size==(17 if not baseline and k=='if' else 25),(name,size)
            if k=='if' and not baseline:
                assert bytes.fromhex(code)[8:12] == bytes.fromhex('50024980')
            count[k]+=pc==site; cost[k]+=cy
            v=by_site.setdefault(name,[0,0]);v[0]+=pc==site;v[1]+=cy
        assert not irq
        selected[tag]=dict(if_count=count['if'],if_cycles=cost['if'],while_count=count['while'],while_cycles=cost['while'],
             game=sum(int(r[k]) for k in GAME),wall=int(r['wall']),nmi=int(r['nmi'])//98,wait=int(r['wait']),dma=int(r['dma']),
             residual=int(r['residual']),sites=by_site)
    frames=[int(r['frame']) for r in rows]
    return dict(publications=len(rows),frame_intervals=dict(sorted(Counter(b-a for a,b in zip(frames,frames[1:])).items())),
        min_vblank=min(int(r['residual']) for r in rows),max_game=max(sum(int(r[k]) for k in GAME) for r in rows[1:]),
        state=next(s for s in log.splitlines() if s.startswith('STATE ')),resource=next(s for s in log.splitlines() if s.startswith('RESOURCE ')),selected=selected)

def main():
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);p.add_argument('cli',type=Path);p.add_argument('checkout',type=Path)
    p.add_argument('--baseline',action='store_true');p.add_argument('--saved-traces',action='store_true');args=p.parse_args()
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    products,e,sites=build(out,args.cli.resolve(),args.baseline)
    evidence={'products':{},'routes':{}}
    for mode in ['peak','journey','natural']:
        prod=products['peak' if mode=='peak' else 'play']
        path=out/('capture-'+mode)/'trace.txt'
        log=path.read_text() if args.saved_traces and path.exists() else observe(out,prod,{k:v for k,v in e.items() if mode=='peak' or k not in ('probe','delay')},sites,mode)
        evidence['routes'][mode]=ledger(prod,sites,mode,log,args.baseline)
        print(mode,evidence['routes'][mode]['frame_intervals'],flush=True)
    for k,prod in products.items():
        evidence['products'][k]=dict(info=prod['info'],map=digest(prod['d']/'cross.map',args.checkout.resolve()),labels=digest(prod['d']/'cross.lbl'))
    c.write_json(out/'summary.json',evidence)
if __name__=='__main__':main()
