"""#1238: unchanged formal G3 ROMs. Use the marker build only to find PCs."""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PERF = HERE.parent
sys.path[:0] = [str(PERF/'if-equality'), str(PERF/'reprofile')]
import measure_equality as eq
import measure_order as order
import attribution as at
from measure_equality import ab, c, g, pc_map
from measure_immediate import stats
from analyse import GAME, log_rows, table

REF = json.loads((PERF/'if-equality/evidence/candidate.json').read_text())
TICKS = {**eq.TICKS, 'journey': [*eq.TICKS['journey'], 177, 472]}
MODES = ('journey', 'natural', 'peak')
BUDGET = 29_780


def classify(b, sites, labs):
    # #1202 independently verifies each #1190/#1196/#1200 site and its operands.
    mp, spans, kinds = at.classify(b, sites, labs)
    for p,k in list(kinds.items()):
        kinds[p] = {'if':'1190', 'read':'1196/read','write':'1196/write','sub':'1200/sub','add':'1200/add'}[k]
    order_dst, eq_dst = order.destinations(sites), eq.destinations(sites)
    for p,(name,h,seq) in spans.items():
        t=mp[p][3]
        if order.operands(t):
            expected=order.expected(t,labs,order_dst[p],False);kind='1218';group='compare16'
        elif eq.operands(t):
            expected=eq.expected(t,labs,eq_dst[p],False);kind='1232/'+eq.operands(t)[1];group='compare16'
        elif op:=eq.previous.kind(t):
            expected=eq.previous.code(t,labs,False);kind='1210/'+op;group='arithmetic16'
        else:continue
        if kind=='1218':kind+='/'+order.operands(t)[1]
        assert expected.hex()==h and p not in kinds,(name,h)
        kinds[p]=kind
        for a,*_ in seq:
            assert not mp[a][5]
            mp[a]=(*mp[a][:4],group,mp[a][5])
    for p in kinds:
        if kinds[p]=='1190':kinds[p]+='/'+re.fullmatch(r'%=[A-Z](<|>=).+',mp[p][3])[1]
    return mp,spans,kinds


def ranges_for(mp,spans):
    names=[];ranges=[]
    for p,(name,h,seq) in spans.items():
        _,proc,_,tok,*_=mp[p]
        # Focus on mixed storage, real While conditions and two controls; all PCs
        # are generated from the verified program, never from saved addresses.
        if not (tok=='X=@(BL)-K' or re.fullmatch(r'\*=[A-Z][LH]?(?:<|>=)\d+',tok)
                or tok=='%=X==767' or (proc,tok)==('hit','P=@(WL)')): continue
        edge=[p,p+len(bytes.fromhex(h))]
        if tok.startswith(('*=','%=')):
            assert seq[-1][1]==0x4c
            edge.append(seq[-1][3])
        names.append(name);ranges.append(edge)
    return names,ranges


def capture(raw,cli):
    assert not raw.is_relative_to(c.ROOT)
    raw.mkdir(parents=True)  # fresh output only
    c.EXPECTED=REF['products']['play']['rom_sha256'];c.TICKS=TICKS
    products,e,sites=ab.build(raw,cli,True)
    assert {k:v['info'] for k,v in products.items()}==REF['products']
    c.write_json(raw/'sites.json',sites)
    saved=list(csv.DictReader((PERF/'if-equality/evidence/candidate-publications.csv').open()))
    for mode in MODES:
        v=products['peak' if mode=='peak' else 'play']
        b=v['rom'].read_bytes()[16:32784]
        mp,sp=pc_map(b,sites,{v:k for k,v in v['labs'].items()})
        names,ranges=ranges_for(mp,sp)
        script=(c.HERE/'capture.lua').read_text()+'\nlocal ranges='+g.g2.lua(ranges)+'\n'+(HERE/'ranges.lua').read_text()
        # The prior observer adds this extension to its normal G3 oracle.
        # Only the temporary host-side Lua changes, not g.compose or either ROM.
        (raw/'capture.lua').write_text(script)
        prior=c.HERE
        try:
            c.HERE=raw
            log=ab.observe(raw,v,{k:p for k,p in e.items() if mode=='peak' or k not in ('probe','delay')},sites,mode)
        finally:c.HERE=prior
        rr=ab.ledger(v,sites,mode,log,False)
        assert rr['state']==REF['routes'][mode]['state']
        prior_rows=[r for r in saved if r['mode']==mode]
        actual=[s[4:].split(',') for s in log.splitlines() if s.startswith('ROW ')]
        assert actual==[[r[k] for k in g.FIELDS] for r in prior_rows]
        assert len(actual)=={'journey':540,'natural':234,'peak':3}[mode]
        print(mode,len(actual),'publications and STATE matched',flush=True)
    return products


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('raw',type=Path);parser.add_argument('cli',type=Path)
    args=parser.parse_args();capture(args.raw.resolve(),args.cli.resolve())
