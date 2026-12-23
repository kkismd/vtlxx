"""One explanatory site, not a new optimization or a whole-program attribution."""
import json,os,re,sys
from pathlib import Path
sys.dont_write_bytecode=True
from inputs import ROOT
sys.path.insert(0,str(ROOT/'crates/vtlxx/tests/common'))
from nes_runner import run

def probe(out):
    d=out/'runs/cost'
    meta=json.loads((d/'addresses.json').read_text())
    labels={n:int(a,16) for a,n in re.findall(r'^al (\w+) \.(\S+)$',(d/'cross.lbl').read_text(),re.M)}
    prg=(d/'game.nes').read_bytes()[16:32784]
    a,b=[meta[k]['step'] for k in ['entries','stops']]
    code=prg[a-32768:b-32768]
    call=lambda n:bytes([0x20])+labels[n].to_bytes(2,'little')
    h=labels['rt_regs']+14
    needle=bytes([0xa5,h,0xa6,h+1])+call('rt_push')+bytes([0xa9,1,0xa2,0])+call('rt_push')+call('rt_sub')+bytes([0xa2,5])+call('rt_store_reg')
    assert code.count(needle)==1
    pc=a+code.index(needle)
    extra=f"""
local count,start,tick,total=0,nil,nil,0
at(gamecall,function() count=0; total=0 end)
at({pc},function() count=count+1; tick=net() end)
at({pc+len(needle)},function() if tick then total=total+net()-tick;tick=nil end end)
at(gamecall+3,function()
 if turn<=#want then emu.log(('SUBSITE turn=%d visits=%d cycles=%d'):format(turn,count,total)) end
end)
"""
    script=d/'subsite.lua';script.write_text((d/'check.lua').read_text()+extra)
    logdir=run(os.environ['MESEN_AGENT'],d/'game.nes',script,90,marker='VTLXX_MAZE_GAME_COMPLETE',timeout=60)
    log=next(e['text'] for e in map(json.loads,(logdir/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    found=[x for x in log.splitlines() if x.startswith('SUBSITE ')]
    assert len(found)==2 and 'turn=1 visits=0 cycles=0' in found[0] and 'turn=2 visits=4 ' in found[1]
    print(f'step: ${pc:04x}.. ${pc+len(needle):04x} (end exclusive); {needle.hex(" ")}')
    print('\n'.join(found))
if __name__=='__main__': probe(Path(sys.argv[1]).resolve())
