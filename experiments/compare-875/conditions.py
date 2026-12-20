"""Measure only S3 comparisons/condition consumption on the unchanged #970 ROM."""
import csv, json, os, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from baseline import HERE, ROM, baseline, old, prev, templates

OPS={'==':'rt_eq','!=':'rt_ne','<':'rt_lt','<=':'rt_le','>':'rt_gt','>=':'rt_ge'}
OPER=re.compile('==|!=|<=|>=|<|>')
def inventory():
    rows=[]
    for ln,line in enumerate(old.s3.game().splitlines(),1):
        line=line.partition(';')[0]
        if m:=re.match(r'\s*&=(\w+)',line): owner=m[1]
        hidden=list(line)
        for m in re.finditer(r'%=(\S+)\s*\[',line):
            expr=m[1]; ops=OPER.findall(expr); assert len(ops)<=1
            cat=('simple' if re.fullmatch(r'[A-Z](?:==|!=|<=|>=|<|>)(?:[A-Z]|[0-9]+)',expr) else 'computed') if ops else 'truth'
            rows.append(dict(id=f'{ln}.{m.start()+1}',owner=owner,expr=expr,kind=cat,op=ops[0] if ops else ''))
            hidden[m.start():m.end()]=' '*(m.end()-m.start())
        left=''.join(hidden)
        for op in OPER.finditer(left):
            assert owner=='choose' and 'option=' in left
            expr=left[left.rindex(',',0,op.start())+1:].strip()
            rows.append(dict(id=f'{ln}.{left.index(expr)+1}',owner=owner,expr=expr,kind='value',op=op[0]))
    assert Counter(r['kind'] for r in rows)==dict(simple=44,computed=16,truth=28,value=4)
    assert not any(re.match('^[A-Z][HL]',r['expr']) for r in rows)
    return rows

def form(n): return b'\x20'+n.to_bytes(2,'little')
def locate(cli,out,d,rows):
    # Emit each expression unchanged as a push statement in an auxiliary owner.
    # Only recognition bytes; this specimen does not supply runtime timings.
    exprs=sorted({r['expr'] for r in rows}-{'~'})
    pats=templates(cli,out/'templates',[(str(i),'p','~='+s) for i,s in enumerate(exprs)])
    m=json.loads((d/'addresses.json').read_text())
    im=(d/'game.nes').read_bytes()[16:32784]; sy=prev.labels(d/'cross.lbl')
    pop=form(sy['rt_pop_condition'])+bytes.fromhex('d0034c')
    pos=lambda b,x,a,z:[a+j.start() for j in re.finditer(re.escape(x),b[a-32768:z-32768])]
    occupied=set()
    for owner in dict.fromkeys(r['owner'] for r in rows):
        group=[r for r in rows if r['owner']==owner]
        a=m['entries'][owner]; z=m['stops'][owner]
        pops=pos(im,pop,a,z); cond=[r for r in group if r['kind']!='value']
        assert len(pops)==len(cond),(owner,len(pops),len(cond))
        for r in group:
            expr,op=r['expr'],r['op']; code=b'' if expr=='~' else pats['~='+expr]
            if r['kind']=='value':
                at,=pos(im,code,a,z); end=at+len(code); j=0; yes=no=0
            else:
                j=pops[cond.index(r)]; at=j-len(code); end=j+8
                yes=end; no=int.from_bytes(im[j-32768+6:j-32768+8],'little')
            assert a<=at and end<=z and im[at-32768:at-32768+len(code)]==code,(owner,r)
            cmp=at+len(code)-3 if op else 0
            if op: assert code.endswith(form(sy[OPS[op]]))
            assert not occupied.intersection(range(at,end)),r
            occupied.update(range(at,end))
            r.update(start=at,cmp=cmp,pop=j,yes=yes,no=no,end=end,code=im[at-32768:end-32768].hex())
        for op,k in OPS.items():
            assert pos(im,form(sy[k]),a,z)==[r['cmp'] for r in group if r['op']==op],(owner,k)
    return sy

def write(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,rows[0].keys(),lineterminator='\n');w.writeheader();w.writerows(rows)

def run(out,d,rows,sy):
    oldlua=(d/'observed.lua').read_text()
    defs={r['id']:[r[k] for k in ('start','cmp','pop','yes','no','end')] for r in rows}
    helpers={k:sy[k] for k in [*OPS.values(),'rt_pop_condition']}
    scripts='\nlocal sites='+prev.nesrun.lua(defs)+'\nlocal helpers='+prev.nesrun.lua(helpers)+'\n'+(HERE/'condition.lua').read_text()
    ev=out/'evidence';ev.mkdir()
    write(ev/'inventory.csv',rows)
    dpath=d/'conditions.lua';dpath.write_text(oldlua+scripts)
    logs=prev.nesrun.run(os.environ['MESEN_AGENT'],d/'game.nes',dpath,90,marker='VTLXX_MAZE_GAME_COMPLETE',timeout=60)
    trace=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    accepted=('BEFORE ','HANDOFF ','EXACT ')
    reference=[s for s in (d/'observed.txt').read_text().splitlines() if s.startswith(accepted)]
    assert [s for s in trace.splitlines() if s.startswith(accepted)]==reference
    raw=[s for s in trace.splitlines() if s.startswith(accepted+('OBS ','ENTRY '))]
    (ev/'observations.txt').write_text('\n'.join(raw)+'\n')
    assert prev.sha(d/'game.nes')==ROM
    return ev

def main(out):
    cli=baseline(out); d=out/'cost'; rows=inventory(); sy=locate(cli,out,d,rows)
    ev=run(out,d,rows,sy)
    from condition_report import collect
    collect(ev)
    from condition_checks import spot, controls
    spot(d,ev,sy);controls(cli,out,ev)
if __name__=='__main__':main(Path(sys.argv[1]).resolve())
