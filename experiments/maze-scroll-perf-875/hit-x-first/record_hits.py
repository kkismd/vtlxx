"""#1264 unmarked products, existing G3 bus oracle and independently checked calls."""
import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode=True
from product import HERE,PERF,source,build,equivalent,g,c,split,hud
from verify_hud import save
SIDES=('baseline','candidate')
MODES=('journey','natural','peak')

def run(out,p,lua,frames,marker):
    path=out/'observe.lua';path.parent.mkdir(parents=True);path.write_text(lua)
    logs=g.run(Path(os.environ['MESEN_AGENT']).resolve(),p['rom'],path,frames,marker=marker,timeout=600)
    log=next(x['text'] for x in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if x['event']=='lua_log')
    (out/'trace.txt').write_text(log)
    return log

def env(data):
    return ''.join('local '+k+'='+g.g2.lua(v)+'\n' for k,v in data.items())

def observe(out,p,e,mode,hit):
    L=g.layout(p,e);h=dict(hit,lo=p['labs']['rt_stack_lo'],hi=p['labs']['rt_stack_hi'])
    script=(c.G3/'observe.lua').read_text()
    script=g.unique(script,'local records={}',(HERE/'hit.lua').read_text()+'\nlocal records={}')
    script=g.unique(script,"emu.log('VTLXX_RENDER_COMPLETE')","printHits();emu.log('VTLXX_RENDER_COMPLETE')")
    if mode in ('journey','natural'):
        script=g.unique(script,"assert(nativeLate>0,'natural late frames missing')","do end")
    # The short initial camera=0 scene can fall between two opcode starts.
    # Read callbacks also sample operand bus cycles in the SAME 305..319 window;
    # neither the linked ROM nor the register/pixel expectations are changed.
    if mode=='peak':
        script=g.unique(script,'local witnessRef=nil','local witnessRef=nil;local busRef=nil')
        script=g.unique(script,'local function endV()',
          'local function endV()\n if busRef then emu.removeMemoryCallback(busRef,emu.callbackType.read,0x8000,0xffff,emu.cpuType.nes,M.nesMemory);busRef=nil end')
        script=g.unique(script,'endV();needV=x',
          'endV();needV=x\n if x==0 then busRef=emu.addMemoryCallback(prerender,emu.callbackType.read,0x8000,0xffff,emu.cpuType.nes,M.nesMemory) end')
    log=run(out,p,env(dict(L=L,P=h,mode=mode,natural=g.oracle(mode),rows=g.g2.ROWS,OWN=g.g2.OWN))+script,g.FRAMES[mode],g.g2.MARKER)
    rows=[dict(zip(g.FIELDS,[a[0],*map(int,a[1:])],strict=True)) for a in [r[4:].split(',') for r in log.splitlines() if r.startswith('ROW ')]]
    hits={k:tuple(map(int,z.split(','))) for k,z in re.findall(r'^HITS (\w+) ([\d,]+)$',log,re.M)}
    prev=rows[0]['frame']
    for r in rows:
        r['mode']=mode;r['net']=r['wall']-r['wait'];r['interval']=r['frame']-prev;prev=r['frame']
        r['hit_calls'],r['hit_cycles'],r['hit_matches']=hits.pop(r['tag'],(0,0,0))
        assert sum(r[k] for k in g.FIELDS[6:-1])==r['wall']
    assert not hits and len(rows)=={'journey':540,'natural':234,'peak':3}[mode]
    ticks=[r for r in rows if r['tag'].startswith('tick')]
    summary=dict(net=split.stats([r['net'] for r in ticks]),publications=len(rows),updates=len(ticks),
      frames=dict(Counter(r['interval'] for r in ticks)),hz=round(60*len(ticks)/sum(r['interval'] for r in ticks),2),
      vblank_min=min(r['residual'] for r in rows),over=[r['tag'] for r in ticks if r['net']>29780],
      calls=sum(r['hit_calls'] for r in rows),coverage={k:int(v) for k,v in sorted(re.findall(r'^COVER (\w+) (\d+)$',log,re.M))},
      observations=[r for r in log.splitlines() if r.startswith(('RESOURCE ','RESULT ','STATE ','G3 '))])
    return rows,summary
