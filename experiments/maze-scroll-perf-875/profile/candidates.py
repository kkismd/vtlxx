"""Static comparisons on observed sites. Bounds describe alternative templates
in isolation, not additive savings, emulator measurements or optimized frames."""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from capture import G3, ROOT, g, write_json
from analyse import table

def digest(p, checkout=ROOT):
    data=p.read_bytes()
    if p.name=='cross.map':
        # ld65 prints the checkout path in the import provenance. Retain
        # the entire map, including source paths relative to the root and
        # line numbers; only the absolute checkout prefix is machine-local.
        before, heading, imports=data.partition(b'Imports list:\n')
        prefix=str(checkout).encode()+b'/'
        assert heading and prefix in imports
        data=before+heading+imports.replace(prefix,b'<ROOT>/')
    return hashlib.sha256(data).hexdigest()

def main():
    p=argparse.ArgumentParser();p.add_argument('raw',type=Path);p.add_argument('out',type=Path);args=p.parse_args()
    d,out=args.raw,args.out;summary=json.loads((out/'rows.json').read_text())
    sites=list(csv.reader((out/'sites.csv').open()));keys=list(summary)
    rows=[]
    for j,key in enumerate(keys):
        vals={}
        def add(kind,n,old,lo,hi):
            a=vals.setdefault(kind,[0,0,0,0]);a[0]+=n;a[1]+=old;a[2]+=n*lo;a[3]+=n*hi
        for _,src,code,*vs in sites[1:]:
            proc,_,tok=src.split(':',2);n,_,_,old=map(int,vs[j].split('/'))
            # Only sampled, pure forms; skip hidden or implicit control tails.
            if not n:continue
            m=re.fullmatch(r'(?:%|\*)=([A-Z])(<|>=)([A-Z]|\d+)',tok)
            if m and len(code)==50:
                adj=2 if m[3].isdigit() else 0
                add('P2 compare '+('hit' if proc=='hit' else 'non-hit'),n,old,18-adj,23-adj)
            if re.fullmatch(r'[A-Z]=[A-Z][+-][A-Z]',tok) and len(code)==44:
                add('P2 arithmetic reg-reg',n,old,20,20)
            if re.fullmatch(r'([A-Z])=\1\+1',tok) and len(code)==44:
                add('P2 arithmetic self+1',n,old,8,13)
            if re.fullmatch(r'[A-Z]=@\([A-Z][HL]\)',tok) and len(code)==30:
                add('P2 storage indexed read',n,old,17,17)
            if re.fullmatch(r'@=[A-Z][HL],[A-Z]',tok) and len(code)==34:
                add('P2 storage indexed write',n,old,19,19)
        h=summary[key]['helpers'];n=sum(h.get(k,0) for k in ('rt_add','rt_sub'))
        # Each root call observed as 121 cycles on these links (verified by caller).
        add('P2 alternate stack add/sub helper ONLY',n,n*121,53,54)
        for k,(n,old,lo,hi) in vals.items():
            rows.append((key,k,n,old,lo,hi,old-hi,old-lo))
    table(out/'templates.csv',['row','standalone alternative','executions','baseline','new_low','new_high','saved_low','saved_high'],rows)
    # Check the signed subtraction/overflow identity, not a timing test.
    # C from CMP low: both reachable carries for all 256 x 256 high bytes.
    signed=lambda w:w-65536 if w>=32768 else w
    for a in range(256):
        for b in range(256):
            for borrow in (0,1):
                r=(a-b-borrow)&255
                overflow=bool((a^b)&(a^r)&128)
                assert (bool(r&128)^overflow)==(signed(a<<8)<signed((b<<8)+borrow))
    route={}; snapshots={}
    for mode in ('journey','natural','peak'):
        ledger=list(csv.DictReader((G3/'evidence'/f'{mode}.csv').open()));states=g.oracle(mode)
        assert len(states)==len(ledger)
        changed=[];cost=0;changed_cost=0
        hud=lambda s:(s[20],sum(s[i]>>8 for i in (10,11,12)),s[23])
        for i,(r,state) in enumerate(zip(ledger,states,strict=True)):
            assert sum(int(r[k]) for k in g.FIELDS[6:-1])==int(r['wall'])
            if not r['tag'].startswith('tick'):continue
            before=states[i-1]['state'];after=state['state']
            key=mode+'/'+str(i)
            if key in summary:
                # Storage snapshots are from the G3 independently checked oracle.
                snapshot=lambda s:dict(x=s[1],y=s[48],score=s[20],phase=s[23],event=s[24],
                    actors=[(s[1+j],s[48+j],s[8+j],s.get(15+j,0)) for j in range(5)],
                    shots=[(s[32+j],s[56+j],s[40+j]) for j in range(8)])
                snapshots[key]=dict(pad=state['pad'],before=snapshot(before),after=snapshot(after),
                    publication_frame=int(r['frame']),dirty=int(r['dirty']),window=int(r['L']),camera=int(r['x']),vblank_left=int(r['residual']))
            if hud(before)!=hud(after):changed.append(i);changed_cost+=int(r['hud'])
            else:cost+=int(r['hud'])
            if mode!='peak':assert (hud(before)!=hud(after))==bool(after[24]&0x34)
        ticks=sum(r['tag'].startswith('tick') for r in ledger)
        route[mode]=dict(ticks=ticks,hud_changed=changed,unchanged=ticks-len(changed),unchanged_hud_cycles=cost,
             unchanged_minus_guard_and_changed_guard=cost-14*(ticks-len(changed))-9*len(changed))
    write_json(out/'routes.json',dict(hud=route,state=snapshots))
    files={name:{f:digest(d/name/f) for f in ['integrated.vtl','integrated.nes','maze.chr','cross.map','cross.lbl']} for name in ['play','peak','metadata','map-only']}
    files['inputs']={str(p.relative_to(ROOT)):digest(p) for p in [G3/k for k in ['source.py','verify.py','observe.lua','report.py','evidence/journey.csv','evidence/natural.csv','evidence/peak.csv']]}
    write_json(out/'digests.json',files)

if __name__=='__main__':main()
