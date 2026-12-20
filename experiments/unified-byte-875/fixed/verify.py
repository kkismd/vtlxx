"""Rebuild both official CLIs in clean trees, run the fixed-body experiment."""
from hashlib import sha256
import io,json,os,re,subprocess,sys,tarfile
from pathlib import Path
from unittest.mock import patch
from native import report,listing,labels
from fixtures import fixtures
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
BASE='68511b7e8fb331976fc3cfb5ffbe4ece426ed95a'
GAME=ROOT/'experiments/maze-game-872/game'
sys.path.insert(0,str(GAME))
import nes_game
from nes import run
def digest(data): return sha256(data).hexdigest()
def segments(path):
    return path.read_text().split('Exports list')[0].rstrip()
def pad(cli,out,candidate):
    old=(GAME/'nes.vtl').read_text()
    s=nes_game.nes_source('load',True)
    assert s.count(old)==1 and s.count('enable=()\n')==1
    # Setup-only poison. Do not modify turn=P, game, its physical input or NMI.
    s=s.replace(old,(HERE/'nes.vtl').read_text() if candidate else old)
    s=s.replace('enable=()\n','P=$6D55\nenable=()\n')
    with patch.object(nes_game,'nes_source',lambda *args:s):
        m=nes_game.build(cli,out,'load',True)
    l=labels(out/'cross.lbl'); a=m['entries']['sample']; b=m['stops']['sample']
    code=(out/'game.nes').read_bytes()[16+a-32768:16+b-32768]
    assert code[-1]==0x60
    rows=[f'formal NES ROM {m["sha"]}; source {digest(s.encode())}',
          f'sample {len(code)} B incl RTS: {code.hex(" ")}']
    for name,want in [('none',0),('a',1),('right',128)]:
        values=dict(want=want,sample=a,ret=b-1,turn=m['entries']['turn'],depth=l['rt_depth'],
                    stack=l['rt_stack'],p=l['rt_regs']+2*15)
        lua=out/(name+'.lua')
        lua.write_text(''.join(f'{k}={v}\n' for k,v in values.items())+(HERE/'pad.lua').read_text())
        logs=run(os.environ['MESEN_AGENT'],out/'game.nes',lua,30,marker='FIXED_PAD_VERIFIED',
                 input_spec=None if name=='none' else f'0:{name}@1-29',timeout=45)
        log=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
        rows.append(f'{name}: '+next(x for x in log.splitlines() if x.startswith('poison=')))
    return rows
def main(out):
    if not __debug__: raise SystemExit('requires assertions')
    out.mkdir(parents=True,exist_ok=False)
    data=subprocess.check_output(['git','archive',BASE],cwd=ROOT)
    results=[f'base {BASE}',f'compiler.patch sha256 {digest((HERE/"compiler.patch").read_bytes())}']
    maps=[]
    for name in ('C0','C1'):
        d=out/name; tree=d/'tree'; tree.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(data)) as t: t.extractall(tree,filter='data')
        c=name=='C1'
        subprocess.run(['git','init','-q'],cwd=tree,check=True)  # never discover an enclosing checkout
        if c: subprocess.run(['git','apply',str(HERE/'compiler.patch')],cwd=tree,check=True)
        subprocess.run(['cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target'],cwd=tree,check=True)
        cli=tree/'target/debug/vtlxx6502'
        results += ['',name]+report(cli,d,c)+[listing(cli,d,c)]
        results += pad(cli,d/'nes',c)
        for kind,file in [('raw',d/'raw.map'),('NES cross',d/'nes/cross.map')]:
            maps += [name+' '+kind,segments(file),'']
        if c: results += fixtures(tree)
    (out/'results.txt').write_text('\n'.join(x.rstrip() for x in results)+'\n')
    (out/'segments.txt').write_text('\n'.join(maps))
    print(out/'results.txt')
if __name__=='__main__': main(Path(sys.argv[1]).resolve())

