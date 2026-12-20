"""Run from a repository containing the baseline git object, to a NEW directory."""
import csv,io,os,platform,subprocess as sp,sys,tarfile
from hashlib import sha256
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'read'))
from verify import BASE,PARENTS,U,ROOT,sha,capture,segments,labels,native
from guard import probes
from cycles import measure
from write_cases import checks
from rom import unit

def native_code(cli,d):
    m=labels(d/'raw.lbl');p=m['rt_storage'];r=m['rt_regs'];a=m['cc_arena'];lines=[]
    for ctx in ('p','p,8'):
        for src,code in [('@L=255,AH',[165,r+1,141,(p+255)&255,(p+255)>>8]),
                         ('@H=BH,$AB',[164,r+3,169,171,153,p&255,(p+256)>>8])]:
            want=[96,*code,96]
            native(cli,d,'&='+ctx+' [ '+src+' ] '+' $=44 '.join(f'?=:({a+i})' for i in range(len(want))),
                   0,','.join(map(str,want)))
            lines.append(f'raw {ctx} storage={p:04x} regs={r:02x} owner={a+1:04x} {src} bytes='+bytes(want).hex())
    return lines

def main(out):
    if not __debug__:raise SystemExit('enable assertions')
    out.mkdir(parents=True,exist_ok=False);ev=out/'evidence';ev.mkdir()
    patches=[U/'fixed/compiler.patch',U/'ordinary/compiler.patch',HERE.parent/'read/compiler.patch',HERE/'compiler.patch']
    assert [sha(p) for p in patches[:3]]==PARENTS+['34dd684b935189b5b17493482270ac7d7be8795c63bae37d139e0614a5934110']
    report=['baseline '+BASE,'#979 base 9378720c7db0c779bde9081d24eddbd79148fd38','Python '+platform.python_version()]
    report+=[sp.check_output([cmd,'--version'],text=True,stderr=sp.STDOUT).strip() for cmd in ('cargo','ca65','ld65','sim65')]
    report+=[f'{p.relative_to(ROOT)} {sha(p)}' for p in patches]
    arc=sp.check_output(['git','archive',BASE,'crates','Cargo.toml','Cargo.lock','docs/experiments/issue-883'],cwd=ROOT)
    cycles=[];maps=[]
    for new,ver in ((False,'C1-read'),(True,'write')):
        d=out/ver;tree=d/'tree';tree.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(arc)) as t:t.extractall(tree,filter='data')
        sp.run(['git','init','-q'],cwd=tree,check=True)
        for patch in patches[:3+new]:sp.run(['git','apply',patch],cwd=tree,check=True)
        sp.run(['cargo','build','--locked','--bin','vtlxx6502'],cwd=tree,check=True)
        cli=tree/'target/debug/vtlxx6502';native(cli,d,'?=42',0,'42',capture(d))
        report+=[ver]
        for rel in ('frontend/basic.s','compiler/emitter.s','runtime/state.s'):
            report.append(rel+' '+sha(tree/'crates/vtlxx/6502'/rel))
        rows=checks(cli,d,new)
        (ev/(ver+'-native.tsv')).write_text('case\tsource_sha256\tstatus\tstdout\tdiagnostic\n'+'\n'.join(rows)+'\n')
        q=d/'cycles';q.mkdir();cycles+=measure(tree,q,new)
        report+=unit(cli,d,new)
        for path in (d/'raw.map',d/'nes/cross.map'):
            k=path.relative_to(d);maps+=[f'{ver} {k} segment start end size']+[f'{n} {a:06x} {b:06x} {v}' for n,(a,b,v) in segments(path).items()]
            # Track module CODE contributions rather than interpreting net as gross.
            modules=path.read_text().split('Segment list:')[0].split('Modules list:')[-1]
            maps+=modules.strip().splitlines()
        for path in ('raw.lbl','nes/cross.lbl'):
            syms=labels(d/path)
            for name in ('rt_load_storage_low','rt_load_storage_high','rt_store_storage','rt_load_storage','rt_storage'):
                assert name in syms
            for name in ('rt_store_storage_low','rt_store_storage_high'):
                assert (name in syms)==(not new)
        for rel in ('cycles/runner.s','cycles/fixture.prg','raw.map','raw.bin','raw.lbl','nes/cross.map','nes/cross.bin','nes/cross.lbl','nes/unit.lua'):
            f=d/rel
            if f.suffix=='.map':
                report.append(rel+' (relative sources) '+sha256(f.read_text().replace(str(tree)+'/', '').encode()).hexdigest())
            else:report.append(rel+' '+sha(f))
        if new:report+=native_code(cli,d)+probes(tree,d)
    (ev/'segments.txt').write_text('\n'.join(maps)+'\n')
    (ev/'report.txt').write_text('\n'.join(report)+'\n')
    with (ev/'cycles.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow('version context index source bytes cycles skip run empty_skip empty_run body_hex Y_X_A_storage00_FF_100_1FF_depth_prefixLE'.split());w.writerows(cycles)
if __name__=='__main__':main(Path(sys.argv[1]).resolve())

