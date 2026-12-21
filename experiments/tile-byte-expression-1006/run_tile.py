"""#1030: same #1029 compiler for both isolated source inputs."""
import hashlib
import os
from pathlib import Path
import subprocess as sp
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
STATIC = HERE.parent / 'static-byte-read-1006'
sys.path.insert(0, str(STATIC))
import run_static as static
from run_static import run_load as load, prev, old, read, sha, put
from run_load import state
BASE = '49cc9238e651c253eae87a49f4110f30fad43303'
SRC = HERE.parent/'byte-first-875/distance/distance.vtl'
OLD = 'T=(V&240)+.XCOL(W)'
NEW = 'T=.XCOL(W) TL=VL&240|TL'
PINS = {r['condition']:r for r in read(STATIC/'evidence/roms.csv') if r['variant']=='inline'}

def digest(s): return hashlib.sha256(s.encode('ascii')).hexdigest()

def change(s):
    assert s.count(OLD)==1 and s.count(NEW)==0
    tile=s.split('&=tile [',1)[1].split(']',1)[0]
    assert tile.split()==['V=~','W=~',OLD,'~=.MAZE(T)']
    return s.replace(OLD,NEW,1)

def measure(out,v):
    parent=out/v
    load.prepare(parent)
    d=parent/'both'; tree,cli=static.build('inline',d)
    a=SRC.read_text('ascii')
    assert a.encode()==sp.check_output(['git','show',BASE+':'+str(SRC.relative_to(ROOT))],cwd=ROOT)
    transform=lambda s: s if v=='A' else change(s)
    body=transform(a)
    original,setup,supply=old.supplier(3)
    sim=d/'sim'
    with patch.object(prev.sim,'game',lambda:body),patch.object(prev.sim,'setup',setup),patch.object(prev.terrain,'ROOT',tree):
        prev.sim.verify(sim)
    simfiles=sorted(sim.glob('*.vtl'))
    assert len(simfiles)==15
    for f in simfiles:
        actual=f.read_text('ascii'); assert actual.startswith(body)
        canonical=a+actual[len(body):]
        assert digest(canonical)==load.PINS['sim',f.name] and actual==transform(canonical)
    (d/'compile.txt').write_text(prev.probe_compile(parent/'observer/bin/sim65',sim/'correctness.prg',sim)+'\n')
    assert len(PINS)==len(old.MODES)==18
    for mode,key,pad,late in old.MODES:
        src=supply(key,pad,late); assert src.startswith(original)
        canonical=a+src[len(original):]; assert digest(canonical)==PINS[mode]['source_sha']
        full=body+src[len(original):]; assert full==transform(canonical)
        n=d/'nes'/mode
        with patch.object(prev.nes_game,'nes_source',lambda *args:full):
            prev.nesrun.check(cli,n,key,pad,late)
        assert (n/'game.vtl').read_bytes()==full.encode()
        if v=='A': assert sha(n/'game.nes')==PINS[mode]['rom_sha']
        if mode in ('cost','pad','late'): load.repeat(n,{},pad)
    tr=(d/'nes/cost/observed.txt').read_text().splitlines()
    net={int(e['update']):int(e['net']) for e in map(state.fields,[l for l in tr if l.startswith('EXACT ')])}
    if v=='A': assert net=={1:45209,2:20747}
    load.costrom(d,v,cli,body,parent/'evidence',net)
    print(v,net,flush=True)

if __name__=='__main__':
    assert __debug__
    out=Path(sys.argv[1]).resolve(); out.mkdir(exist_ok=True)
    for phase in sys.argv[2:] or ['A','B','report']:
        if phase in ('A','B'): measure(out,phase)
        elif phase=='report':
            from report_tile import collect
            collect(out)
        else: raise ValueError(phase)
