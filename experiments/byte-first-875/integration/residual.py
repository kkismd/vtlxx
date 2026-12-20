"""Two orthogonal cuts: source condition/value windows and non-window instructions."""
import csv
import json
import os
from collections import Counter
from measure_final import HERE,prev,sha
from windows import locate,observe

def put(ev,name,head,rows):
    with (ev/name).open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(head.split());w.writerows(rows)

def costrom(d,name,cli,body,ev,nets):
    n=d/'nes/cost';rom=n/'game.nes';before=sha(rom)
    rows,sy=locate(cli,d,body); records=observe(d,rows,sy)
    (ev/f'{name}-windows.txt').write_text('\n'.join(records)+'\n')
    put(ev,f'{name}-sites.csv','source owner expr kind form start end true false generated_hex',
        [(r['id'],r['owner'],r['expr'],r['kind'],'direct' if r['direct'] else 'stack',
          *[f'{r[k]:04x}' for k in ('start','end','yes','no')],r['code']) for r in rows])
    m=json.loads((n/'addresses.json').read_text())
    runtime={v:k for k,v in sy.items() if k.startswith('rt_')}
    lut={p:r for r in rows for p in range(r['start'],r['end'])}
    script=n/'two_turns.lua';script.write_text((n/'observed.lua').read_text()+(HERE/'two_turns.lua').read_text())
    logs=prev.nesrun.run(os.environ['MESEN_AGENT'],rom,script,90,marker='VTLXX_MAZE_GAME_COMPLETE',timeout=60)
    lines=next(x['text'] for x in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if x['event']=='lua_log').splitlines()
    assert [l for l in lines if l.startswith('EXACT ')]==[l for l in records if l.startswith('EXACT ')]
    assert sha(rom)==before
    raw=[l for l in lines if l.startswith('PC ')]
    (ev/f'{name}-pcs.txt').write_text('\n'.join(raw)+'\n')
    im=rom.read_bytes()[16:32784]
    owner={p:k for k,v in m['entries'].items() for p in range(v,m['stops'][k]+1)}
    totals=Counter(); sitecost=Counter();details=[]
    # Class by the operation performed by the generated instruction, not by
    # every internal machine instruction in the runtime implementation.
    for line in raw:
        _,u,s,k,ts=line.split(); t=int(u);p=int(s,16);v=int(ts)
        op=im[p-32768]; target=int.from_bytes(im[p-32767:p-32765],'little')
        fn=runtime.get(target,'') if op==0x20 else ''
        if p in lut:
            r=lut[p];group=r['kind'];sub='in-window';sitecost[t,r['id']]+=v
        else:
            group='other'
            if fn=='rt_read_static':sub='static-read'
            elif fn.startswith(('rt_load_','rt_store_')):sub='load-store-helper'
            elif fn=='rt_push':sub='stack-transfer'
            elif fn in ('rt_add','rt_sub','rt_and','rt_or','rt_xor','rt_mul','rt_div','rt_rem'):sub='arithmetic-helper'
            elif op in (0xa5,0xb5,0xad,0xbd,0xb9,0xa6,0xae,0x85,0x95,0x8d,0x9d,0x99):sub='inline-memory'
            elif op in (0x69,0x65,0xe9,0xe5,0x29,0x25,0x09,0x05,0x49,0x45,0xe6,0xc6):sub='inline-arithmetic'
            else:sub='unattributed'
        totals[t,group,sub]+=v
        details.append([u,s,owner[p],f'{op:02x}',fn,group,sub,k,v])
    put(ev,f'{name}-attribution.csv','update pc owner opcode runtime category detail visits cycles',details)
    observations=Counter();spans={1:[],2:[]}
    for l in records:
        w=l.split()
        if w[0] in ('OBS','DIRECT'):
            t=int(w[1]);a,b=map(int,w[3:5]);spans[t].append((a,b))
            assert b-a==sum(map(int,w[5:9]))
            observations[t,w[2]]+=b-a
    assert observations==sitecost
    for t in (1,2):
        spans[t].sort()
        assert all(b<=c for (_,b),(c,_) in zip(spans[t],spans[t][1:]))
        assert sum(v for (u,_,_),v in totals.items() if u==t)==nets[t]
    return [[name,t,g,sum(v for (u,group,_),v in totals.items() if u==t and group==g)]
            for t in (1,2) for g in ('condition','value','other')]
