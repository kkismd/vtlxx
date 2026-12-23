"""Two independent failure controls on an unchanged, already verified ROM."""
from pathlib import Path
import os,re,sys
sys.dont_write_bytecode=True
from inputs import ROOT
sys.path.insert(0,str(ROOT/'crates/vtlxx/tests/common'))
from nes_runner import run,RunFailure

def check(out):
    for name,case,reason in [('wrong-cell','cost','update 1 cell 20 got 37 expected 38'),('no-pad','pad','pad transaction or snapshot mismatch')]:
        folder=out/'runs'/case
        script=(folder/'check.lua').read_text()
        if name=='wrong-cell':
            # Alter exactly one oracle value, never the ROM.
            anchor='15,37,128,128';assert anchor in script
            script=script.replace(anchor,'15,38,128,128',1)
        path=out/(name+'.lua');path.write_text(script)
        try: run(os.environ['MESEN_AGENT'],folder/'game.nes',path,90,marker='VTLXX_MAZE_GAME_COMPLETE',timeout=60)
        except RunFailure as err:
            assert err.kind=='verification' and reason in str(err),str(err)
            print(name,'rejected:',reason)
        else: raise AssertionError(name+' should have failed')
if __name__=='__main__': check(Path(sys.argv[1]).resolve())
