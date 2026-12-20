"""Compare #940's three unchanged <=, >, >= helpers in the four actual cost ROMs.
Observe taken relative branches to distinguish code placement from byte syntax."""
import json,os
from native import labels
from run import run,lua
def observe(d):
    sym=labels(d/'cross.lbl'); img=(d/'game.nes').read_bytes()[16:32784]
    # Exact branch order in runtime/arithmetic.s after JSR compare_cells.
    branches={}
    for k,ops in [('rt_le',[0x90,0xf0,0xd0]),('rt_gt',[0x90,0xf0,0xd0]),('rt_ge',[0xb0,0x90])]:
        p=sym[k]
        assert img[p-32768]==0x20
        for i,op in enumerate(ops):
            a=p+3+2*i; assert img[a-32768]==op
            rel=int.from_bytes(img[a-32768+1:a-32768+2],'little',signed=True)
            dest=a+2+rel
            branches[f'{k}.{i}']=[a,op,dest,int((a+2)>>8 != dest>>8)]
    script=d/'branch.lua'
    script.write_text((d/'check.lua').read_text()+'\nlocal cmp='+lua(branches)+r'''
local nt={}
for k,v in pairs(cmp) do
 at(v[1],function()
  if not active or finished then return end
  local p=st()['cpu.ps']; local op=v[2]
  if (op==0x90 and (p&1)==0) or (op==0xb0 and (p&1)~=0)
    or (op==0xf0 and (p&2)~=0) or (op==0xd0 and (p&2)==0) then nt[k]=(nt[k] or 0)+1 end
 end)
end
at(gamecall+3,function()
 if finished then return end
 local keys={}; for k in pairs(cmp) do table.insert(keys,k) end; table.sort(keys)
 for _,k in ipairs(keys) do local v=cmp[k]
  emu.log(('BRANCH %d %s %04x %04x %d %d %d'):format(turn,k,v[1],v[3],v[4],nt[k] or 0,v[4]*(nt[k] or 0)))
 end
 nt={}
end)
''')
    logs=run(os.environ['MESEN_AGENT'],d/'game.nes',script,90,marker='VTLXX_MAZE_GAME_COMPLETE',timeout=60)
    t=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    assert [s for s in t.splitlines() if s.startswith('HANDOFF ')]==[s for s in (d/'trace.txt').read_text().splitlines() if s.startswith('HANDOFF ')]
    rows=[s.split()[1:] for s in t.splitlines() if s.startswith('BRANCH ')]
    assert len(rows)==16
    return rows
