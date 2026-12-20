"""Build isolated C0, fixed-only, C1 trees. Output directory must be new."""
import csv,importlib.util,io,subprocess,sys,tarfile
from hashlib import sha256
from pathlib import Path
HERE=Path(__file__).resolve().parent
FIX=HERE.parent/'fixed'; ROOT=HERE.parents[2]
sys.path.insert(0,str(FIX))
from native import capture,native
from fixtures import fixtures
# Explicit local import (the fixed experiment also has a verify.py).
from cases import checks
from measure import tracer,measure
from nes_unit import unit
BASE='8c632b2b3d01589c92782e00ba4be7482263ae9a'
GAME='32cf35adbca32630ea82fa139eb9e8e8d8265bc0'

def digest(p): return sha256(p.read_bytes()).hexdigest()
def apply(tree,p): subprocess.run(['git','apply',str(p)],cwd=tree,check=True)
def main(out):
    if not __debug__: raise SystemExit('requires assertions (no -O)')
    out.mkdir(parents=True,exist_ok=False)
    subprocess.run(['git','diff','--exit-code',GAME,BASE,'--','crates','Cargo.lock'],cwd=ROOT,check=True)
    assert digest(HERE.parent/'evidence/S1.vtl')=='1d01c3253b43cc3e1e31503e03b2c78cbce12eb6a0fb3e2a5d22f33f21563d86'
    assert digest(FIX/'compiler.patch')=='013096cdc096aec7fe9b6cbd604f6329502fb1e31a78c6b886f54265e7add7c5'
    trace=tracer(out); maps=[]; rows=[]; logs=[f'base {BASE}',f'C0 production = {GAME}',
                                                'C1 incremental patch '+digest(HERE/'compiler.patch')]
    archive=subprocess.check_output(['git','archive',BASE],cwd=ROOT)
    for name in ('C0','fixed','C1'):
        print(name,flush=True)
        d=out/name; tree=d/'tree'; tree.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(archive)) as t: t.extractall(tree,filter='data')
        subprocess.run(['git','init','-q'],cwd=tree,check=True)
        if name!='C0': apply(tree,FIX/'compiler.patch')
        if name=='C1': apply(tree,HERE/'compiler.patch')
        subprocess.run(['cargo','build','--locked','--bin','vtlxx6502','--target-dir',tree/'target'],cwd=tree,check=True)
        cli=tree/'target/debug/vtlxx6502'
        logs+=['',name]; native(cli,d,'?=42',0,'42',capture(d))
        logs+=unit(cli,d,name)
        if name=='C1':
            spec=importlib.util.spec_from_file_location('fixed_verify',FIX/'verify.py')
            mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            logs+=mod.pad(cli,d/'fixed-pad',True)
        for kind,p in [('native',d/'raw.map'),('NES',d/'common/cross.map')]:
            maps+=[f'{name} {kind}',p.read_text().split('Exports list')[0].rstrip(),'']
            # Validate both linked image layouts, not just text search.
            linked=p.with_suffix('.lbl').read_text()
            for symbol in ('cc_store_reg_byte','rt_store_reg_byte'):
                assert (('.'+symbol+'\n') in linked)==(name!='C1')
            for symbol in ('cc_load_reg_byte','rt_load_reg_byte','rt_store_storage_low','rt_store_storage_high'):
                assert '.'+symbol+'\n' in linked
        if name=='fixed': continue
        logs+=checks(cli,d,name)
        rows+=measure(tree,d,trace,name)
        logs.append('sim65 measurement image sha256 '+digest(d/'cycles/measure.prg'))
        logs.append('#883 fourteen source/initial register/stack checks passed')
        if name=='C1':
            # Run the inherited tests unmodified first; add ordinary owner probes in a separate run.
            logs+=fixtures(tree)
            apply(tree,HERE/'owner-fixture.patch')
            for test in ('fixed_failed_owner','ordinary_byte_guard'):
                p=subprocess.run(['cargo','test','--locked','--test','sim65_frontend',test,'--','--ignored','--exact'],
                                 cwd=tree,capture_output=True,text=True)
                assert p.returncode==0 and '1 passed; 0 failed' in p.stdout,(p.stdout,p.stderr)
                logs.append(f'{test} (#963 ordinary fixture): 1 passed')
            asm='\n'.join(p.read_text() for p in (tree/'crates/vtlxx/6502').rglob('*.s'))
            assert all(n not in asm for n in ('cc_store_reg_byte','rt_store_reg_byte'))
    (out/'results.txt').write_text('\n'.join(logs)+'\n')
    (out/'segments.txt').write_text('\n'.join(maps))
    with (out/'cycles.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('compiler source bytes body_cycles compile_cycles compile_SP compile_min_SP body_SP body_min_SP entry_depth peak_depth end_depth skip_total run_total empty_skip empty_run calibration chunk_hex'.split())
        w.writerows(rows)
if __name__=='__main__': main(Path(sys.argv[1]).resolve())
