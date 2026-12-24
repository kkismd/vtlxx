"""Falsify HUD observers in a separate scratch directory after the full positive run."""
from pathlib import Path
import os
import subprocess
import sys
sys.dont_write_bytecode = True
import run as proof
from nes_runner import RunFailure


def check(agent, rom, script, diagnosis):
    try:
        proof.run(agent, rom, script, 150, marker='VTLXX_HUD_COMPLETE', timeout=90)
    except RunFailure as failure:
        assert failure.kind=='verification' and diagnosis in str(failure), str(failure)
        return
    raise AssertionError('negative control unexpectedly passed: '+diagnosis)


def main(good, out):
    out.mkdir(parents=True, exist_ok=False)
    cli=Path(os.environ.get('CARGO_TARGET_DIR',proof.ROOT/'target')).resolve()/'debug/vtlxx6502'
    case=good/'cost'
    source=(case/'game.vtl').read_text()
    agent=os.environ['MESEN_AGENT']
    for label, old, new, diagnosis in [
            ('digit','EL=RL+16','EL=RL+17','HUD staging offset/value'),
            ('range',':=$2006,$80',':=$2006,$81','HUD address/order'),
            ('scroll',':=$2005,0\n :=$2005,0',':=$2005,0\n :=$2005,1','HUD scroll restore')]:
        assert old in source
        src=out/(label+'.vtl');rom=out/(label+'.nes')
        src.write_text(source.replace(old,new,1))
        subprocess.run([cli,src,'--target','nes-nrom','--chr',good/'maze.chr','--mirroring','horizontal',
                        '--nmi','notify','--cycle-limit','100000000','-o',rom], check=True)
        unchanged=(case/'game.nes').read_bytes()
        assert sum(a!=b for a,b in zip(unchanged,rom.read_bytes(),strict=True))==1
        check(agent,rom,case/'check.lua',diagnosis)
        print(label+': '+diagnosis)
    # Inject an early publication at the PPU memory boundary, not a source/ROM change:
    # when update 3 has been staged, replace the old HUD with the pending one mid-delay.
    case=good/'restart-late';s=(case/'check.lua').read_text()
    old='if delayed and not finishFrame then\n  image()'
    assert s.count(old)==1
    s=s.replace(old,'''if delayed and not finishFrame then
  if hudDone and published==2 and stage=='done' then
   for i=1,16 do emu.write(895+i,nextHUD[i],emu.memType.nesNametableRam) end
  end
  image()''')
    script=out/'early.lua';script.write_text(s)
    check(agent,case/'game.nes',script,'BG nametable/attribute mismatch at $2385')
    print('early: prior HUD at $2385')

if __name__=='__main__':
    main(*[Path(arg).resolve() for arg in sys.argv[1:]])
