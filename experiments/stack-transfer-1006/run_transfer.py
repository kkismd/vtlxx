"""#1007. Independently link each runtime; reuse #1001's fixed inputs and observers."""
import hashlib
import io
import os
from pathlib import Path
import subprocess as sp
import sys
import tarfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
INTEGRATION = HERE.parent/'byte-first-875/integration'
sys.path.insert(0, str(INTEGRATION))
from measure_final import previous, prev, old, repeat, dist, state, sha
from residual import costrom
from report_final import put

VARIANTS = ('base', 'push', 'store', 'both')
FIXED = 'c0671d35a414651c1264308370c6f15ada7c3279'
PINS = (INTEGRATION/'evidence/compiler.txt').read_text().splitlines()
HASHES = dict(line.split('  ', 1)[::-1] for line in (INTEGRATION/'evidence/hashes.txt').read_text().splitlines())
STATE = 'crates/vtlxx/6502/runtime/state.s'

def build(name, d):
    tree = d/'tree'
    tree.mkdir(parents=True)
    data = sp.check_output(['git','archive',old.BASE,'Cargo.lock','Cargo.toml','crates'], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(tree, filter='data')
    sp.run(['git','init','-q'], cwd=tree, check=True)
    for p in [*state.PATCHES, state.COMPARE/'direct/compiler.patch']:
        assert f'{sha(p)}  {p.relative_to(ROOT)}' in PINS
        sp.run(['git','apply',p], cwd=tree, check=True)
    # Both target helper bodies survived all five C3 patches verbatim.
    original = sp.check_output(['git','show',old.BASE+':'+STATE],cwd=ROOT).decode()
    s = (tree/STATE).read_text()
    for label in ('rt_push:', 'rt_store_reg:'):
        unit=lambda text: text.split(label,1)[1].split('    rts',1)[0]
        assert unit(s)==unit(original)
    for key in ('push','store'):
        if name in (key,'both'):
            sp.run(['git','apply',HERE/(key+'.patch')], cwd=tree, check=True)
    sp.run(['cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target'], cwd=tree, check=True)
    cli = tree/'target/debug/vtlxx6502'
    prev.native(cli, d, '?=42', 0, '42', env=prev.capture(d))
    return tree, cli

def measure(name, out, trace):
    d = out/name
    tree, cli = build(name,d)
    original, setup, supply = old.supplier(3)
    body = dist.game()
    assert hashlib.sha256(body.encode()).hexdigest() == HASHES['C body']
    sim = d/'sim'
    with patch.object(prev.sim,'game',lambda:body), patch.object(prev.sim,'setup',setup), patch.object(prev.terrain,'ROOT',tree):
        prev.sim.verify(sim)
    for path in sim.glob('*.vtl'):
        assert sha(path) == HASHES['C/sim/'+path.name]
    image = sim/'correctness.prg'
    if name=='base':
        assert sha(image) == HASHES['C/sim/correctness.prg']
    (d/'compile.txt').write_text(prev.probe_compile(trace,image,sim)+'\n')
    from probes import check_probes
    check_probes(tree,d)
    for mode,key,pad,late in old.MODES:
        if name in ('push','store') and mode!='cost':
            continue
        src = supply(key,pad,late)
        assert src.startswith(original)
        full = body + src[len(original):]
        rom = d/'nes'/mode
        with patch.object(prev.nes_game,'nes_source',lambda *args:full):
            prev.nesrun.check(cli,rom,key,pad,late)
        assert sha(rom/'game.vtl') == HASHES['C/nes/'+mode+'/game.vtl']
        if name=='base':
            assert sha(rom/'game.nes') == HASHES['C/nes/'+mode+'/game.nes']
        if mode in ('cost','pad','late'):
            repeat(rom,{},pad)
    ls = (d/'nes/cost/observed.txt').read_text().splitlines()
    net = {int(f['update']):int(f['net']) for f in map(state.fields,[l for l in ls if l.startswith('EXACT ')])}
    if name=='base':
        assert net == {1:61764,2:29104}
    ev = out/'evidence'
    categories = costrom(d,name,cli,body,ev,net)
    put(ev,name+'-categories.csv','variant update category cycles',categories)
    print(name,net,flush=True)

def run(out):
    assert __debug__
    previous.check_tools()
    for rel in ['experiments/byte-first-875/distance/distance.vtl',
                'experiments/byte-first-875/integration/evidence/C-attribution.csv']:
        assert (ROOT/rel).read_bytes() == sp.check_output(['git','show',FIXED+':'+rel],cwd=ROOT)
    out.mkdir(parents=True,exist_ok=False)
    (out/'evidence').mkdir()
    trace = prev.tracer(out)
    for name in VARIANTS:
        measure(name,out,trace)
    from report_transfer import collect
    collect(out)

if __name__=='__main__':
    run(Path(sys.argv[1]).resolve())
