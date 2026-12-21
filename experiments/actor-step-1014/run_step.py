"""Source-only actor/step contract experiment. No measured image instrumentation."""
from pathlib import Path
import subprocess as sp
import sys
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'tile-byte-expression-1006'))
import run_tile as tile
from run_tile import SRC, ROOT, static, old, prev, load, sha, put, state, read, digest

BASE='15e50729636f63cbb1f873f832d0d08ae483c70d'
PINS={r['condition']:r for r in read(tile.HERE/'evidence/roms.csv') if r['variant']=='B'}
SIM={r['case']:r for r in read(tile.HERE/'evidence/sim.csv') if r['variant']=='B'}
def change(s):
    """Each old site must occur once inside the designated private owner."""
    def edit(s,left,right,edits):
        pre,body=s.split(left);body,post=body.split(right,1)
        for old,new in edits:
            assert body.count(old)==1,(left,old)
            body=body.replace(old,new)
        return pre+left+body+right+post
    s=edit(s,'; step ','; Independent-Cell',[
        ("(x y dir rem gx gy reverse -- x' y' dir' rem' moved).","( -- ); zero-extended A/B/C/H/I/J/G in; A/B/C/H/G out."),
        ('    G=~ J=~ I=~ H=~ C=~ B=~ A=~\n',''),
        ('~=PL,QL,EL,FL,1 #=()','AL=PL BL=QL CL=EL HL=FL G=1 #=()'),
        ('~=AL,BL,CL,HL,0','G=0')])
    return edit(s,'; actor ( -- )','.SCORE :=',[
        ('I/J are stacked for step, not needed after;', 'I/J carry the target directly into step;'),
        ('step=AL,BL,CL,HL,IL,JL,0 G=~ H=~ C=~ B=~ A=~',
         'AH=0 BH=0 CH=0 HH=0 IH=0 JH=0 G=0 step=()')])

def game(v):
    base=tile.change(SRC.read_text('ascii'))
    return base if v=='A' else change(base)

def measure(out,v):
    par=out/v
    load.prepare(par)
    d=par/'both'; tree,cli=static.build('inline',d)
    body=game(v); original,setup,supply=old.supplier(3)
    sim=d/'sim'
    with patch.object(prev.sim,'game',lambda:body),patch.object(prev.sim,'setup',setup),patch.object(prev.terrain,'ROOT',tree):
        prev.sim.verify(sim)
    files=sorted(sim.glob('*.vtl'));assert len(files)==len(SIM)==15
    for f in files:
        src=f.read_text('ascii');assert src.startswith(body)
        canonical=game('A')+src[len(body):]
        assert digest(canonical)==SIM[f.stem]['input_sha']
        assert sha(f.with_suffix('.stdout'))==SIM[f.stem]['output_sha']
    (d/'compile.txt').write_text(prev.probe_compile(par/'observer/bin/sim65',sim/'correctness.prg',sim)+'\n')
    assert len(PINS)==len(old.MODES)==18
    for mode,key,pad,late in old.MODES:
        src=supply(key,pad,late);assert src.startswith(original)
        a=game('A')+src[len(original):];assert digest(a)==PINS[mode]['source_sha']
        full=body+src[len(original):]
        n=d/'nes'/mode
        with patch.object(prev.nes_game,'nes_source',lambda *args:full):
            prev.nesrun.check(cli,n,key,pad,late)
        assert (n/'game.vtl').read_bytes()==full.encode()
        if v=='A':assert sha(n/'game.nes')==PINS[mode]['rom_sha']
        if mode in ('cost','pad','late'):load.repeat(n,{},pad)
    tr=(d/'nes/cost/observed.txt').read_text().splitlines()
    net={int(e['update']):int(e['net']) for e in map(state.fields,[l for l in tr if l.startswith('EXACT ')])}
    if v=='A':assert net=={1:37230,2:18576}
    load.costrom(d,v,cli,body,par/'evidence',net)
    print(v,net,flush=True)

if __name__=='__main__':
    assert __debug__
    for f in (SRC,tile.HERE/'run_tile.py',tile.HERE/'evidence/roms.csv',tile.HERE/'evidence/sim.csv',static.HERE/'compiler.patch'):
        assert f.read_bytes()==sp.check_output(['git','show',BASE+':'+str(f.relative_to(ROOT))],cwd=ROOT)
    out=Path(sys.argv[1]).resolve();out.mkdir(exist_ok=True)
    for phase in sys.argv[2:] or ['A','B','report']:
        if phase in ('A','B'):measure(out,phase)
        elif phase=='report':
            from report_step import collect
            collect(out)
        else:raise ValueError(phase)
