"""#1001: compare just the frozen game bodies on a single formal C3."""
import hashlib
import sys
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'distance'))
import measure_distance as dist
from measure_distance import previous,prev,old,repeat,state,sha

C='eff892f9797f70c5145f88b6941a588eff8d0457a5cb9c4b6877bd715baea1eb'
CROM='266a097728cd080f70d31ec2dec8f87d9582f730a4a281be4fdaf3902f4a1d01'
def h(b): return hashlib.sha256(b).hexdigest()

def generate(out):
    previous.check_tools()
    out.mkdir(parents=True,exist_ok=False)
    tree,_,_,cli=previous.build(out/'C3',True)
    trace=prev.tracer(out)
    s3,setup,supply=old.supplier(3)
    tails={}; refs=(previous.HERE/'evidence/hashes.txt').read_text().splitlines()
    for name,body in [('S4',previous.s4()),('C',dist.game())]:
        assert h(body.encode())==(previous.S4 if name=='S4' else C)
        d=out/name;sim=d/'sim'
        print(name,'sim',flush=True)
        with patch.object(prev.sim,'game',lambda:body),patch.object(prev.sim,'setup',setup),patch.object(prev.terrain,'ROOT',tree):
            prev.sim.verify(sim)
        # Only the fifteen formal integration inputs must match between variants.
        for f in sim.glob('*.vtl'):
            s=f.read_text();assert s.startswith(body) and tails.setdefault(f.name,s[len(body):])==s[len(body):]
        image=sim/'correctness.prg'; depth=prev.labels(image.with_suffix('.lbl'))['rt_depth']
        (d/'compile.txt').write_text(prev.probe_compile(trace,image,sim)+'\n')
        state.poison_checks(sim,body,setup,image,depth)
        dist.bounds(sim,body,image,depth,'coords' if name=='C' else 'baseline')
        dist.stage_checks(sim,body,image,depth,False)
        if name=='C':
            # Preserve both common legal inputs and C-only poisoned coordinate checks.
            sub=sim/'low-contract';sub.mkdir()
            dist.stage_checks(sub,body,image,depth,True)
        for mode,key,pad,late in old.MODES:
            print(name,mode,flush=True)
            src=supply(key,pad,late); assert src.startswith(s3)
            suffix=src[len(s3):]; assert tails.setdefault('nes/'+mode,suffix)==suffix
            full=body+suffix;rom=d/'nes'/mode
            with patch.object(prev.nes_game,'nes_source',lambda *args:full):
                prev.nesrun.check(cli,rom,key,pad,late)
            assert (rom/'game.vtl').read_bytes()==full.encode()
            if name=='S4':
                for f in (rom/'game.nes',rom/'game.vtl'):
                    assert f'{sha(f)}  C3/S4/nes/{mode}/{f.name}' in refs
            if mode=='cost':assert sha(rom/'game.nes')==(state.BASE_ROM if name=='S4' else CROM)
            if mode in ('cost','pad','late'):repeat(rom,{},pad)
    assert len(tails)==15+18

if __name__=='__main__':
    out=Path(sys.argv[1]).resolve()
    generate(out)
    from report_final import collect
    collect(out)
