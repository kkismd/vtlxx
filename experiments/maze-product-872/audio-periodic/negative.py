"""Scratch-only controls: the original, unchanged observer must reject each fault."""
import os
from pathlib import Path
import subprocess
import sys
sys.dont_write_bytecode = True
import run as proof
from nes_runner import RunFailure, run


def main(good, out):
    out.mkdir(parents=True, exist_ok=False)
    cli = Path(os.environ.get('CARGO_TARGET_DIR', proof.ROOT/'target')).resolve()/'debug/vtlxx6502'
    # Each legal source changes one immediate byte or one register address, keeping
    # every observation PC valid. No faulty ROM is used for the timing or PCM data.
    for label, fixture, old, new, diag in [
        ('constant-timer','cost','&$10|$EF','&$00|$EF','n=17 step=1 reg=4002'),
        ('silent','cost','&$08^$08','&$00^$00','n=1 step=2 reg=4000'),
        ('length','cost',':=$4000,:($0640)',':=$4003,:($0640)','n=1 step=2 reg=4003'),
        ('stalled','late',':=$0640,:($0640)+1',':=$0640,:($0640)+0','n=1 step=3 reg=0640')]:
        case=good/fixture
        text=proof.once((case/'game.vtl').read_text(),old,new)
        src,rom=out/(label+'.vtl'),out/(label+'.nes')
        src.write_text(text)
        subprocess.run([cli,src,'--target','nes-nrom','--chr',good/'maze.chr','--mirroring','horizontal',
                        '--nmi','notify','--cycle-limit','100000000','-o',rom],check=True,stdout=subprocess.DEVNULL)
        oldrom=(case/'game.nes').read_bytes()
        delta=sum(a!=b for a,b in zip(oldrom,rom.read_bytes(),strict=True))
        assert delta==(2 if label=='silent' else 1)
        try:
            run(os.environ['MESEN_AGENT'],rom,case/'check.lua',40,marker='VTLXX_PERIODIC_COMPLETE',timeout=60)
        except RunFailure as exc:
            assert exc.kind=='verification' and diag in str(exc), str(exc)
        else:
            raise AssertionError(label+' unexpectedly passed')
        print(label,delta,'changed bytes:',diag,flush=True)


if __name__=='__main__':
    main(*[Path(arg).resolve() for arg in sys.argv[1:]])
