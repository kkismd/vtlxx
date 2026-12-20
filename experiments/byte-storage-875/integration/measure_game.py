"""#975: same #946 oracle/observer, #964 timing boundaries, #978 source suppliers."""
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
B = HERE.parent
U = B.parent/'unified-byte-875'
sys.path[:0] = [str(U/'integration'), str(B/'s3')]
import evaluate as prev
import game_s3 as s3
from game_s3 import s2

BASE = '55d4d2fd33899dec17727fcec0f18bfa318d8b70'
sha = prev.sha
cmd = prev.cmd
MODES = [(k, k, False, False) for k in prev.sim.CASES] + [
    ('boot','boot',True,False), ('cost','load',False,False),
    ('pad','load',True,False), ('late','load',False,True)]


def build(d, c):
    tree = d/'tree'
    tree.mkdir(parents=True)
    arc = subprocess.check_output(['git','archive',BASE],cwd=s2.ROOT)
    with tarfile.open(fileobj=io.BytesIO(arc)) as t:
        t.extractall(tree,filter='data')
    cmd('git','init','-q',cwd=tree)
    report = (B/'write/evidence/report.txt').read_text().splitlines()
    for p in (([U/'fixed',U/'ordinary'] if c else []) + ([B/'read',B/'write'] if c==2 else [])):
        path=p/'compiler.patch'
        assert f'{path.relative_to(s2.ROOT)} {sha(path)}' in report
        cmd('git','apply',path,cwd=tree)
    cmd('cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target',cwd=tree)
    cli = tree/'target/debug/vtlxx6502'
    prev.native(cli,d,'?=42',0,'42',env=prev.capture(d))
    return tree,cli


def supplier(s):
    if s==3:
        return s3.game(),s3.setup,s3.nes_source
    body=s2.body([])[s-1]
    setup = s2.build_game.setup if s==1 else lambda *args: s2.migrate(s2.build_game.setup(*args),'setup')
    def nes(key,physical,late):
        with patch.object(prev.nes_game,'game',lambda:body), patch.object(prev.nes_game,'setup',setup):
            original=prev.nes_game.nes_source(key,physical,late)
        old=(s2.GAME/'nes.vtl').read_text()
        assert original.startswith(body+old)
        return body+(U/'fixed/nes.vtl').read_text()+original[len(body+old):]
    return body,setup,nes


def generate(out):
    assert __debug__ and sha(Path(os.environ['MESEN_ARCHIVE']))=='bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2'
    # Verify the executable and core actually invoked, not just the downloaded archive.
    exe=Path(os.environ['MESEN_AGENT'])
    with tarfile.open(os.environ['MESEN_ARCHIVE']) as t:
        for file in (exe,exe.with_name('MesenCore.so')):
            member,=[m for m in t.getmembers() if Path(m.name).name==file.name and m.isfile()]
            assert hashlib.sha256(t.extractfile(member).read()).hexdigest()==sha(file)
    out.mkdir(parents=True,exist_ok=False)
    trace=prev.tracer(out)
    for c in (1,2):
        d=out/f'C{c}'
        tree,cli=build(d,c)
        for s in ((1,) if c==1 else (3,2)):
            variant=d/f'S{s}'
            body,setup,nes=supplier(s)
            ref=U/'evidence/S1.vtl' if s==1 else B/('s3/evidence/S3.vtl' if s==3 else 'evidence/S2.vtl')
            assert body==ref.read_text() and sha(ref)=={1:'1d01c3253b43cc3e1e31503e03b2c78cbce12eb6a0fb3e2a5d22f33f21563d86',2:'4deb652f28a8af4aec9238c1f5be4d04301db47bbae6f7122068783b441704fd',3:'9b1a99cae47de013a0c5abd09d993353541b4ab492ccfe901ce1b3a93f09249e'}[s]
            sim=variant/'sim'
            with patch.object(prev.sim,'game',lambda:body), patch.object(prev.sim,'setup',setup), patch.object(prev.terrain,'ROOT',tree):
                prev.sim.verify(sim)
            (variant/'compile.txt').write_text(prev.probe_compile(trace,sim/'correctness.prg',sim)+'\n')
            for name,key,physical,late in MODES:
                if s==2 and name!='cost':
                    continue
                src=nes(key,physical,late)
                with patch.object(prev.nes_game,'nes_source',lambda *a:src):
                    prev.nesrun.check(cli,variant/'nes'/name,key,physical,late)
            if s!=2:
                bad=supplier(3 if c==1 else 1)[0]+'?=42'
                dest=d/'reject'
                dest.mkdir()
                diag=prev.native(cli,dest,bad,130,'')
                (dest/'diagnostic.txt').write_text(diag+'\n')


if __name__=='__main__':
    out=Path(sys.argv[1]).resolve()
    generate(out)
    from controls import run_controls
    run_controls(out)
    from results import collect
    collect(out)
