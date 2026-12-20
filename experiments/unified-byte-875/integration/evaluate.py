"""#964: select source / compiler, reuse the unchanged #946 entry points and oracle."""
import hashlib, io, json, os, re, struct, subprocess, sys, tarfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
U = HERE.parent
ROOT = U.parents[1]
sys.path.insert(0, str(U))
from adapt import BASE, GAME, sources, inventory
sys.path.insert(0, str(GAME))
import verify as sim
import run as nesrun
import nes_game, terrain
sys.path[:0] = [str(U/'fixed'), str(U/'ordinary')]
from native import labels, capture, native
from measure import tracer
from listing import site_table, templates

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def cmd(*args, **kwargs): return subprocess.run(args, check=True, **kwargs)
def newtree(out, candidate):
    tree = out/'tree'
    tree.mkdir(parents=True)
    arc = subprocess.check_output(['git', 'archive', BASE], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(arc)) as t: t.extractall(tree, filter='data')
    if candidate:
        cmd('git','init','-q',cwd=tree)
        for p in ['fixed','ordinary']: cmd('git','apply',U/p/'compiler.patch',cwd=tree)
    cmd('cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target',cwd=tree)
    return tree

def probe_compile(trace, image, resultdir):
    # Measure the COMPLETE load sim65 specimen (including its 25-cell print checks),
    # not executing it in the compile window. Stock output independently verified first.
    m = labels(image.with_suffix('.lbl'))
    pc = m['fe_compile_run']; binary=image.read_bytes()
    load = int.from_bytes(binary[8:10],'little')
    offset = 12 + pc - load
    assert binary[offset:offset+3] == b'\x20' + m['fe_compile_only'].to_bytes(2,'little')
    src = (resultdir/'load.vtl').read_bytes()
    env = dict(os.environ, VTL963_WINDOW=f'{pc:x},{pc+3:x},{m["rt_depth"]:x}')
    p = cmd(trace, '-x', '200000000', image, input=struct.pack('<H',len(src))+src,
            capture_output=True, env=env)
    assert p.stdout == (resultdir/'load.stdout').read_bytes()
    assert re.fullmatch(rb'WINDOW \d+ \d+ \d+ \d+ \d+ \d+\n',p.stderr)
    return f'{sha(resultdir/"load.vtl")} {len(src)} {pc:04x} {pc+3:04x} '+p.stderr.decode().strip()

def nes_suite(cli, out, body, candidate, control):
    shell0=(GAME/'nes.vtl').read_text()
    shell=(U/'fixed/nes.vtl').read_text() if candidate else shell0
    original=nes_game.nes_source
    def selected(*args, **kwargs):
        s=original(*args, **kwargs)
        assert s.count(shell0)==1 and s.startswith(body+shell0)
        return s.replace(shell0,shell,1)
    with patch.object(nes_game,'game',lambda:body), patch.object(nes_game,'nes_source',selected):
        if not control:
            for k in sim.CASES: nesrun.check(cli,out/k,k)
            nesrun.check(cli,out/'boot','boot',True)
        for name,pad,late in [('cost',False,False),('pad',True,False),('late',False,True)]:
            nesrun.check(cli,out/name,'load',pad,late)
    repeat_load(out, body)

def repeat_load(out, body):
    initial,score,phase,prev=sim.CASES['load'][0]
    start=sim.cells(initial,score,phase,0,prev)
    for name in ['cost','pad','late']:
        d=out/name
        table=site_table(d) if body==(U/"evidence/S1.vtl").read_text() else {}
        # Keep #946 state, timing and call-count checks active in this independent repeat.
        lua=d/'extra.lua'
        lua.write_text((d/'check.lua').read_text()+'\nsitepc='+nesrun.lua(table)+'\ninitial='+nesrun.lua(start)+'\n'+
                       (HERE/'extra.lua').read_text())
        logs=nesrun.run(os.environ['MESEN_AGENT'],d/'game.nes',lua,90,marker='VTLXX_MAZE_GAME_COMPLETE',
                        input_spec='0:right@1-89' if name=='pad' else None,timeout=60)
        events=[json.loads(s) for s in (logs/'stdout.jsonl').read_text().splitlines()]
        t=next(e['text'] for e in events if e['event']=='lua_log')
        (d/'extra.txt').write_text(t+'\n')
        assert all(t.count(prefix)==2 for prefix in ('EXACT ','WAIT ','BEFORE '))

def main(out):
    if not __debug__: raise ValueError('requires assertions')
    assert sha(U/'fixed/compiler.patch')=='013096cdc096aec7fe9b6cbd604f6329502fb1e31a78c6b886f54265e7add7c5'
    assert sha(U/'ordinary/compiler.patch')=='fab7338cc7bcb9a9b505b2417d195c826870c4f5cb4d1226d11d062272886fa7'
    cmd('git','diff','--exit-code',BASE,'--','crates','Cargo.lock','experiments/maze-game-872',cwd=ROOT)
    s0,s1,rows,_=sources()
    assert inventory(rows)==(U/'inventory.tsv').read_text()
    assert (s0,s1)==tuple((U/'evidence'/f'S{i}.vtl').read_text() for i in [0,1])
    assert sha(U/'evidence/S1.vtl')=='1d01c3253b43cc3e1e31503e03b2c78cbce12eb6a0fb3e2a5d22f33f21563d86'
    out.mkdir(parents=True,exist_ok=False)
    trace=tracer(out)
    for c in [0,1]:
        d=out/f'C{c}'; tree=newtree(d,c); cli=tree/'target/debug/vtlxx6502'
        native(cli,d,'?=42',0,'42',env=capture(d))
        for s,body in [(1,s1),(0,s0)] if c else [(0,s0),(1,s1)]:
            variant=d/f'S{s}'; simdir=variant/'sim'
            with patch.object(sim,'game',lambda:body), patch.object(terrain,'ROOT',tree):
                sim.verify(simdir)
            (variant/'compile.txt').write_text(probe_compile(trace,simdir/'correctness.prg',simdir)+'\n')
            if s: templates(cli,variant/"templates")
            nes_suite(cli,variant/'nes',body,c,c==1 and s==0)
    from report import save
    save(out)
if __name__=='__main__': main(Path(sys.argv[1]).resolve())
