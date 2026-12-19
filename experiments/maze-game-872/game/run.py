"""Run all snapshot checks, then repeat the verified load for cost/sync observations."""
import json,os,shutil,sys
from pathlib import Path
from nes_game import build,HERE
from nes import run
from build_game import cells
from game_cases import CASES,snapshots,boot_snapshots
def lua(x):
    if isinstance(x,bool): return 'true' if x else 'false'
    if isinstance(x,dict): return '{'+','.join(f'["{k}"]={lua(v)}' for k,v in x.items())+'}'
    if isinstance(x,list): return '{'+','.join(map(lua,x))+'}'
    return str(x)
def check(cli,out,key,physical=False,late=False):
    m=build(cli,out,key,physical,late)
    keydata=boot_snapshots() if key=='boot' else list(snapshots(key))
    img=(out/'game.nes').read_bytes()[16:32784]
    a,b=[m[k]['step'] for k in ['entries','stops']]
    dest=m['entries']['choose']
    jsr=b'\x20'+dest.to_bytes(2,'little')
    assert img[a-32768:b-32768].count(jsr)==1
    head=dict(RESET=m['reset'],DRIVER=m['driver'],IRQ=m['irq'],NMI=m['nmi'],RTI=m['rti'],
              entry=m['entries'],stop=m['stops'],storage=m['storage'],depth=m['valueDepth'],
              gamecall=m['gamecall'],sections=m['sections'],physical=physical,delayed=late,
              loadCheck=key=='load',synthetic=key=='death',chooseReturn=a+img[a-32768:b-32768].index(jsr)+3,
              want=[cells(*s) for s in keydata])
    script=out/'check.lua'
    script.write_text('\n'.join(f'{k}={lua(v)}' for k,v in head.items())+'\n'+(HERE/'observe.lua').read_text())
    logs=run(os.environ['MESEN_AGENT'],out/'game.nes',script,90,marker='VTLXX_MAZE_GAME_COMPLETE',
             input_spec='0:right@1-89' if physical else None,timeout=60)
    shutil.copyfile(logs/'stdout.jsonl',out/'stdout.jsonl')
    log=next(e['text'] for e in map(json.loads,(out/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    (out/'trace.txt').write_text(log+'\n')
    print(f"{key}: {len(keydata)} full snapshots, ROM {m['sha']} {out.name}",flush=True)
def main():
    cli=Path(sys.argv[1]).resolve(); out=Path(sys.argv[2]).resolve()
    for key in sys.argv[3:] or CASES: check(cli,out/key,key)
    if len(sys.argv)==3:
        check(cli,out/'boot','boot',physical=True)
        for name,physical,late in [('cost',False,False),('pad',True,False),('late',False,True)]:
            check(cli,out/name,'load',physical,late)
if __name__=='__main__': main()

