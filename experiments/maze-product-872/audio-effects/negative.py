"""Compile legal, same-size fault controls; feed them to the unchanged observer."""
import os
from pathlib import Path
import subprocess
import sys
sys.dont_write_bytecode=True
from run import ROOT, once
from nes_runner import run,RunFailure

def main(good,out):
    out.mkdir(parents=True,exist_ok=False)
    cli=Path(os.environ.get('CARGO_TARGET_DIR',ROOT/'target')).resolve()/'debug/vtlxx6502'
    for label,fixture,changes,diagnostic in (
       ('priority','last-hit',(('WL=EL&$20 %=WL [ AL=$50 BL=$48','WL=EL&$04 %=WL [ AL=$80 BL=$38'),
                                ('WL=EL&$04 %=WL [ AL=$80 BL=$38 trigger=() #=() ]\n WL=EL&$01','WL=EL&$20 %=WL [ AL=$50 BL=$48 trigger=() #=() ]\n WL=EL&$01')),'effect register/value/priority'),
       ('phantom','cost',(('WL=EL&$02','WL=EL|$02'),),'trigger without selected event'),
       ('no-reload','edges',((':=$4007,BL',':=$4006,BL'),),'effect register/value/priority'),
       ('halt-length','death',((':=$4004,$5A',':=$4004,$7A'),),'APU initialization order/value'),
       ('nmi-owner','cost',((':=$4002,:($0640)',':=$4006,:($0640)'),),'periodic sequence/value'),
    ):
        case=good/fixture;s=(case/'game.vtl').read_text()
        for a,b in changes:s=once(s,a,b)
        src,rom=out/(label+'.vtl'),out/(label+'.nes');src.write_text(s)
        subprocess.run([cli,src,'--target','nes-nrom','--chr',good/'maze.chr','--mirroring','horizontal',
                        '--nmi','notify','--cycle-limit','100000000','-o',rom],check=True,stdout=subprocess.DEVNULL)
        d=sum(a!=b for a,b in zip((case/'game.nes').read_bytes(),rom.read_bytes(),strict=True))
        assert 0<d<=6
        try:run(os.environ['MESEN_AGENT'],rom,case/'check.lua',45,marker='VTLXX_EFFECTS_COMPLETE',timeout=60)
        except RunFailure as exc:
            assert exc.kind=='verification' and diagnostic in str(exc),str(exc)
        else:raise AssertionError(label+' unexpectedly passed')
        print(label,d,diagnostic,flush=True)
if __name__=='__main__':main(*[Path(p).resolve() for p in sys.argv[1:]])
