"""Source-only control: run both bodies on C0 and its own fixed input shell."""
from unittest.mock import patch
from measure_game import build, supplier, prev, U, B, sha
from sites import repeat


def run_controls(out):
    for c,src in [(1,'IL=@L(1)'),(2,'@L=1+0,AL')]:
        d=out/f'C{c}'
        dest=d/'reject-unit'; dest.mkdir()
        diagnostic=prev.native(d/'tree/target/debug/vtlxx6502',dest,'?=42 '+src,130,'')
        (dest/'diagnostic.txt').write_text(diagnostic+'\n')
    d=out/'C0'
    tree,cli=build(d,0)
    for s in (1,3):
        body,setup,nes=supplier(s)
        variant=d/f'S{s}'
        with patch.object(prev.sim,'game',lambda:body), patch.object(prev.sim,'setup',setup), patch.object(prev.terrain,'ROOT',tree):
            prev.sim.verify(variant/'sim')
        fixed=(U/'fixed/nes.vtl').read_text()
        orig=(prev.GAME/'nes.vtl').read_text()
        formal=nes('load',False,False)
        assert formal.startswith(body+fixed) and formal.count(fixed)==1
        src=body+orig+formal[len(body+fixed):]
        p=variant/'nes/cost'
        with patch.object(prev.nes_game,'nes_source',lambda *a:src):
            prev.nesrun.check(cli,p,'load')
        repeat(p,{},False)


def save(out,dst):
    lines=[]
    for c in (1,2):
        d=out/f'C{c}/reject-unit'
        lines.append(f'C{c} rejected minimal: { (d/"input.vtl").read_text() } ; native 130, empty stdout: '+(d/'diagnostic.txt').read_text().strip())
    for s in (1,3):
        d=out/'C0'/f'S{s}'
        n=d/'nes/cost'
        sim=d/'sim'
        for p in sorted(sim.glob('*.stdout')):
            baseline=out/'C1/S1/sim'/p.name
            assert p.read_bytes()==baseline.read_bytes()
        lines.extend([f'C0/S{s} same 14-case 22-update sim oracle + synthetic; load sim source {sha(sim/"load.vtl")}; image {sha(sim/"correctness.prg")}',
                      f'C0/S{s} formal cost only, C0 original shell {sha(prev.GAME/"nes.vtl")}, input {sha(n/"game.vtl")}, ROM {sha(n/"game.nes")}, actual cross {sha(n/"cross.bin")}'])
        lines.extend(l for l in (n/'observed.txt').read_text().splitlines() if l.startswith(('BEFORE ','EXACT ','HANDOFF ','WAIT ')))
    (dst/'controls.txt').write_text('\n'.join(lines)+'\n')
