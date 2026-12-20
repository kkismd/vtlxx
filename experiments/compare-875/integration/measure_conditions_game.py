"""#990 game comparison: keep the #975 oracle, game shell, inputs and observer."""
import hashlib
import os
import sys
import tarfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path[:0] = [str(EXP), str(EXP/'direct'), str(EXP/'s4')]
from baseline import ROM, S3, old, prev, repeat
from verify_direct import build, PATCHES, ROOT
from game_s4 import game as s4
from sites import templates

VARIANTS = ((2,3),(2,4),(3,4),(3,3))
S4 = 'c39cef7955cafb4d7cde91806d13ab6585a2ae3ff43a518f1a7950252ed3e20b'
sha = prev.sha


def check_tools():
    assert __debug__ and sha(Path(os.environ['MESEN_ARCHIVE'])) == 'bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2'
    exe = Path(os.environ['MESEN_AGENT'])
    with tarfile.open(os.environ['MESEN_ARCHIVE']) as t:
        for f in (exe, exe.with_name('MesenCore.so')):
            m, = [m for m in t.getmembers() if m.isfile() and Path(m.name).name==f.name]
            assert hashlib.sha256(t.extractfile(m).read()).hexdigest() == sha(f)
    pins=(EXP/'direct/evidence/report.txt').read_text().splitlines()
    for p in [*PATCHES, EXP/'direct/compiler.patch']:
        assert f'{p.relative_to(ROOT)} {sha(p)}' in pins


def generate(out):
    check_tools()
    out.mkdir(parents=True,exist_ok=False)
    trace=prev.tracer(out)
    original,setup,nes=old.supplier(3)
    assert original.encode()==(old.B/'s3/evidence/S3.vtl').read_bytes()
    assert hashlib.sha256(original.encode()).hexdigest()==S3
    assert hashlib.sha256(s4().encode()).hexdigest()==S4
    for c in (2,3):
        tree,_,_,cli=build(out/f'C{c}',c==3)
        for cc,s in VARIANTS:
            if cc!=c: continue
            d=out/f'C{c}'/f'S{s}'
            body=original if s==3 else s4()
            print('sim',c,s,flush=True)
            with patch.object(prev.sim,'game',lambda:body), patch.object(prev.sim,'setup',setup), patch.object(prev.terrain,'ROOT',tree):
                prev.sim.verify(d/'sim')
            (d/'compile.txt').write_text(prev.probe_compile(trace,d/'sim/correctness.prg',d/'sim')+'\n')
            for name,key,physical,late in old.MODES:
                if (c,s)==(3,3) and name!='cost': continue
                source=nes(key,physical,late)
                assert source.startswith(original)
                src=body+source[len(original):]
                romdir=d/'nes'/name
                with patch.object(prev.nes_game,'nes_source',lambda *args:src):
                    prev.nesrun.check(cli,romdir,key,physical,late)
                if name in ('cost','pad','late'): repeat(romdir,{},physical)
            if (c,s)==(2,3): assert sha(d/'nes/cost/game.nes')==ROM


if __name__=='__main__':
    out=Path(sys.argv[1]).resolve()
    generate(out)
    from totals import collect
    collect(out)
