"""Bind the pinned #984 source census to actual bytes in each cost ROM."""
import csv
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from measure_conditions_game import EXP, HERE, prev, sha
import conditions as oldsites


def direct_head(expr,reg):
    # ADR #987 specifies pure operands. Verify the emitted bytes, not just the opcode count.
    m=re.fullmatch(r'([A-Z][HL])(?:(==|!=|<=|>=|<|>)([A-Z][HL]|[0-9]+))?',expr)
    assert m
    lhs,op,rhs=m.groups()
    zp=lambda s: reg+2*(ord(s[0])-ord('A'))+(s[1]=='H')
    if op is None: return bytes([0xa5,zp(lhs),0xd0,3,0x4c])
    imm=rhs.isdigit()
    val=int(rhs) if imm else zp(rhs)
    load=[0xa5,zp(lhs),0xc9 if imm else 0xc5,val]
    if op in ('>','<='):
        load=[0xa9 if imm else 0xa5,val,0xc5,zp(lhs)]
    branch={'==':0xf0,'!=':0xd0,'<':0x90,'>=':0xb0,'>':0x90,'<=':0xb0}
    return bytes(load+[branch[op],3,0x4c])


def locate(cli,variant,c,s):
    d=variant/'nes/cost'
    elig={r['id']:r for r in csv.DictReader((EXP/'evidence/eligibility.csv').open())}
    rows=oldsites.inventory()
    assert len(rows)==len(elig)==92
    for r in rows:
        e=elig[r['id']]; assert e['S3']==r['expr']
        r['proposal']=e['proposal']
        r['direct']=bool(c==3 and s==4 and r['proposal'])
        if s==4 and r['proposal']: r['expr']=r['proposal']
    # Non-direct sites still call rt_pop_condition. #984 checks completeness of all
    # pop and comparison JSRs within each such owner; check the remaining owners below.
    old=[r for r in rows if not r['direct']]
    sy=oldsites.locate(cli,variant,d,old)
    m=json.loads((d/'addresses.json').read_text())
    im=(d/'game.nes').read_bytes()[16:32784]
    groups=defaultdict(list)
    for r in rows:
        if r['direct']:groups[r['owner'],direct_head(r['expr'],sy['rt_regs'])].append(r)
    for (owner,head),rs in groups.items():
        lo,hi=m['entries'][owner],m['stops'][owner]
        hits=[lo+j.start() for j in re.finditer(re.escape(head),im[lo-32768:hi-32768])]
        assert len(hits)==len(rs),(owner,head.hex(),hits,rs)
        for r,a in zip(rs,hits):
            end=a+len(head)+2
            code=im[a-32768:end-32768]
            dest=int.from_bytes(code[-2:],'little')
            assert end<=dest<hi,(r,end,dest,hi)
            r.update(start=a,cmp=0,pop=0,yes=end,no=dest,end=end,code=code.hex())
    for owner in {r['owner'] for r in rows}:
        rr=[r for r in rows if r['owner']==owner]
        assert all(x['end']<=y['start'] for x,y in zip(rr,rr[1:]))
        a,z=m['entries'][owner],m['stops'][owner]
        assert im[a-32768:z-32768].count(oldsites.form(sy['rt_pop_condition']))==sum(bool(r['pop']) for r in rr)
    return rows,sy


def observe(variant,rows,sy):
    d=variant/'nes/cost'
    rom=d/'game.nes'; before=sha(rom)
    oldrows={r['id']:[r[k] for k in ('start','cmp','pop','yes','no','end')] for r in rows if not r['direct']}
    helpers={k:sy[k] for k in [*oldsites.OPS.values(),'rt_pop_condition']}
    direct={r['id']:[r['start'],r['end']-5,r['yes'],r['no'],len(bytes.fromhex(r['code']))] for r in rows if r['direct']}
    lua=(d/'observed.lua').read_text()+'\nlocal sites='+prev.nesrun.lua(oldrows)+'\nlocal helpers='+prev.nesrun.lua(helpers)+'\n'+(EXP/'condition.lua').read_text()+'\nlocal directs='+prev.nesrun.lua(direct)+'\n'+(HERE/'direct.lua').read_text()
    script=d/'site_windows.lua'; script.write_text(lua)
    logs=prev.nesrun.run(os.environ['MESEN_AGENT'],rom,script,90,marker='VTLXX_MAZE_GAME_COMPLETE',timeout=60)
    log=next(x['text'] for x in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if x['event']=='lua_log')
    raw=log.splitlines()
    prefix=('BEFORE ','HANDOFF ','EXACT ')
    assert [l for l in raw if l.startswith(prefix)]==[l for l in (d/'observed.txt').read_text().splitlines() if l.startswith(prefix)]
    assert sha(rom)==before
    return [l for l in raw if l.startswith(prefix+('OBS ','ENTRY ','DIRECT '))]
