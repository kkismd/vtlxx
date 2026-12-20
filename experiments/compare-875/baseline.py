"""Recreate the pinned #975 C2/S3 representative ROM and run its original oracle."""
from pathlib import Path
import hashlib, os, sys, tarfile
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
INTEGRATION=HERE.parent/'byte-storage-875/integration'
sys.path.insert(0,str(INTEGRATION))
import measure_game as old
from measure_game import prev
from sites import repeat, templates

ROM='89be6790b090ac3622001741e9e00b554d145a13684243096c9202be89ba9981'
S3='9b1a99cae47de013a0c5abd09d993353541b4ab492ccfe901ce1b3a93f09249e'

def baseline(out):
    assert __debug__
    archive=Path(os.environ['MESEN_ARCHIVE'])
    exe=Path(os.environ['MESEN_AGENT'])
    assert prev.sha(archive)=='bff3c1d31a4b5ae5322b075330eccb3e78e96050d7a4e593c02804d8f1de7ae2'
    with tarfile.open(archive) as t:
        for f in (exe,exe.with_name('MesenCore.so')):
            member,=[m for m in t.getmembers() if m.isfile() and Path(m.name).name==f.name]
            assert hashlib.sha256(t.extractfile(member).read()).hexdigest()==prev.sha(f)
    out.mkdir(parents=True,exist_ok=False)
    tree,cli=old.build(out/'C2',2)
    src,setup,nes=old.supplier(3)
    assert hashlib.sha256(src.encode('ascii')).hexdigest()==S3
    source=nes('load',False,False)
    with patch.object(prev.nes_game,'nes_source',lambda *args: source):
        prev.nesrun.check(cli,out/'cost','load',False,False)
    assert prev.sha(out/'cost/game.nes')==ROM
    lines=repeat(out/'cost',{},False)
    for i,net in enumerate([217714,129672],1):
        assert any(l.startswith(f'EXACT update={i} ') and l.endswith(f'net={net}') for l in lines)
    return cli

if __name__=='__main__':
    baseline(Path(sys.argv[1]).resolve())
