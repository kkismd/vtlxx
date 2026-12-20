"""Locate the two frozen bodies' source occurrences independently in their real ROM."""
import re
import json
from collections import defaultdict
from measure_final import previous,prev
import conditions as cond
from site_windows import direct_head,observe

PURE=re.compile(r'[A-Z][HL](?:(?:==|!=|<=|>=|<|>)(?:[A-Z][HL]|[0-9]+))?')
def locate(cli,d,body):
    rows=[]
    for ln,line in enumerate(body.splitlines(),1):
        line=line.partition(';')[0]
        if m:=re.match(r'\s*&=(\w+)',line):owner=m[1]
        def add(col,expr,value=False):
            ops=cond.OPER.findall(expr); assert len(ops)<=1
            rows.append(dict(id=f'{ln}.{col+1}',owner=owner,expr=expr,
                             kind='value' if value else 'condition',op=ops[0] if ops else '',
                             direct=not value and bool(PURE.fullmatch(expr))))
        rest=list(line)
        for m in re.finditer(r'%=(\S+)\s*\[',line):
            add(m.start(),m[1]);rest[m.start():m.end()]=' '*(m.end()-m.start())
        left=''.join(rest)
        for m in cond.OPER.finditer(left):
            assert owner=='choose' and 'option=' in left
            a=left.rindex(',',0,m.start())+1;add(a,left[a:].strip(),True)
    normal=[r for r in rows if not r['direct']]
    sy=cond.locate(cli,d,d/'nes/cost',normal)
    n=d/'nes/cost'; m=json.loads((n/'addresses.json').read_text())
    im=(n/'game.nes').read_bytes()[16:32784]
    words=defaultdict(list)
    for r in rows:
        if r['direct']:words[r['owner'],direct_head(r['expr'],sy['rt_regs'])].append(r)
    for (owner,pattern),group in words.items():
        a,z=m['entries'][owner],m['stops'][owner]
        starts=[a+j.start() for j in re.finditer(re.escape(pattern),im[a-32768:z-32768])]
        assert len(starts)==len(group),(owner,pattern.hex(),starts)
        for r,p in zip(group,starts):
            end=p+len(pattern)+2;code=im[p-32768:end-32768]
            dest=int.from_bytes(code[-2:],'little')
            assert end<=dest<=z
            r.update(start=p,cmp=0,pop=0,yes=end,no=dest,end=end,code=code.hex())
    for owner in list(m['entries'])[:list(m['entries']).index('game')+1]:
        rr=[r for r in rows if r['owner']==owner]
        assert all(x['end']<=y['start'] for x,y in zip(rr,rr[1:])),owner
        a,z=m['entries'][owner],m['stops'][owner];code=im[a-32768:z-32768]
        for key,addr in [('pop',sy['rt_pop_condition'])]+[(op,sy[k]) for op,k in cond.OPS.items()]:
            hits=[a+j.start() for j in re.finditer(re.escape(cond.form(addr)),code)]
            assert hits==([r['pop'] for r in rr if r['pop']] if key=='pop' else
                          [r['cmp'] for r in rr if r['cmp'] and r['op']==key]),(owner,key)
    return rows,sy
