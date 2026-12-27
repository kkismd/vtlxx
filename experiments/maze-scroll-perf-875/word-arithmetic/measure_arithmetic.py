"""Matched whole-Cell addition/subtraction only; ordinary unmarked product.
Share the existing input, PC mapping, publication oracle and ledger."""
import argparse
from pathlib import Path
import json
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'storage-transfer'))
from compare import artifacts
from measure_transfers import ab, c, g, log_rows, pc_map

BASE = 'c0203b31e754a4ecc82ad5a4ccee691e6d3cd60cf3cf87dd5c4e846cda83bff8'


def kind(token):
    op = re.fullmatch(r'[A-Z]=[A-Z]([+-])[A-Z]', token)
    return {'+': 'add', '-': 'sub'}[op[1]] if op else None


def compare(old, new):
    # Verify non-target instruction bytes; only JSR/JMP to the corresponding
    # relocated internal position can change. Includes all static data.
    c.OPS[0x50] = (2, 'BVC')
    a, aa = artifacts(old)
    b, bb = artifacts(new)
    assert [row[1:] for row in aa] == [row[1:] for row in bb]
    assert a[:aa[0][0]] == b[:bb[0][0]]
    reloc = {i:i for i in range(aa[0][0])}
    same = moved = targets = 0
    for i, (p, _, _, token) in enumerate(aa):
        q = bb[i][0]
        reloc[p] = q
        if i == len(aa)-1: break
        if kind(token):
            targets += 1
        else:
            size = aa[i+1][0]-p
            assert size == bb[i+1][0]-q
            reloc.update({p+j:q+j for j in range(size)})
    for i, (p, _, _, token) in enumerate(aa[:-1]):
        if kind(token): continue
        q = bb[i][0]
        while p < aa[i+1][0]:
            op = a[p]; n = c.width(op)
            if a[p:p+n] != b[q:q+n]:
                assert op == b[q] and op in (0x20,0x4c)
                dest = int.from_bytes(a[p+1:p+3],'little')-g.BASE
                assert int.from_bytes(b[q+1:q+3],'little') == g.BASE+reloc[dest]
                moved += 1
            else:
                same += 1
            p += n; q += n
    return dict(targets=targets,byte_identical=same,relocated_jmp_jsr=moved)


def collect(out, cli, checkout, baseline):
    out.mkdir(parents=True, exist_ok=True)
    c.EXPECTED = BASE
    products, entries, sites = ab.build(out, cli, baseline)
    ev = dict(products={}, routes={}, templates={})
    prev = json.loads((HERE.parent/'storage-transfer/evidence/candidate.json').read_text())
    for mode in ('peak','journey','natural'):
        prod = products['peak' if mode=='peak' else 'play']
        e = {k:v for k,v in entries.items() if mode=='peak' or k not in ('probe','delay')}
        log = ab.observe(out,prod,e,sites,mode)
        route = ab.ledger(prod,sites,mode,log,False)
        route["frame_intervals"] = {str(k):v for k,v in route["frame_intervals"].items()}
        b = prod['rom'].read_bytes()[16:32784]
        mp, spans = pc_map(b,sites,{v:k for k,v in prod['labs'].items()})
        targets = {pc:(name,kind(mp[pc][3])) for pc,(name,_,_) in spans.items() if kind(mp[pc][3])}
        for pc,(name,k) in targets.items():
            _,code,seq = spans[pc]
            ops = [i[1] for i in seq]
            expected = ([0xa5,0xa6,0x20]*2+[0x20,0xa2,0x20]) if baseline else (
                [0x18,0xa5,0x65,0x85,0xa5,0x65,0x85] if k=='add' else
                [0x38,0xa5,0xe5,0x85,0xa5,0xe5,0x85])
            assert ops == expected,(name,code)
            ev['templates'][name] = code
        assert targets
        for tag,trace in log_rows(log)[0].items():
            row = route['selected'][tag]
            row = {k:v for k,v in row.items() if k in ('game','wall','nmi','wait','dma','residual')}
            nmi = prod['labs']['nes_nmi_registered']
            active = None; irq = False; agg = {}
            for i,(pc,cy) in enumerate(trace):
                if i+1<len(trace) and trace[i+1][0]==nmi: cy-=7
                if pc==nmi: irq=True
                if irq:
                    if b[pc-0x8000]==0x40: irq=False
                    continue
                if pc>=g.BASE: active=mp[pc][0]
                if active not in targets: continue
                name,k=targets[active]
                v=agg.setdefault(name,[0,0,0]);v[0]+=pc==active;v[1]+=cy;v[2]+=b[pc-0x8000]==0x20
            assert not irq
            if baseline:
                assert all(prev['routes'][mode]['selected'][tag][k]==v for k,v in row.items())
            else:
                assert all(v[1:]==[20*v[0],0] for v in agg.values())
            row['sites']=agg
            row['totals']={k:[sum(v[i] for name,v in agg.items() if kind(name.split(':',2)[2])==k)
                              for i in range(3)] for k in ('add','sub')}
            route['selected'][tag]=row
        if baseline:
            assert all(v==prev['routes'][mode][k] for k,v in route.items() if k!='selected')
        ev['routes'][mode]=route
        print(mode,route['frame_intervals'],flush=True)
    for k,prod in products.items():
        ev['products'][k]=dict(info=prod['info'],map=ab.digest(prod['d']/'cross.map',checkout),
                               labels=ab.digest(prod['d']/'cross.lbl'))
    c.write_json(out/'summary.json',ev)

if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path);p.add_argument('cli',type=Path);p.add_argument('checkout',type=Path)
    p.add_argument('--baseline',action='store_true')
    p.add_argument('--compare-with',type=Path)
    a=p.parse_args()
    collect(a.out.resolve(),a.cli.resolve(),a.checkout.resolve(),a.baseline)
    if a.compare_with:
        print(compare(a.compare_with,a.out))
