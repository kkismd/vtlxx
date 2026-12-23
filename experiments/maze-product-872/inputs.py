"""Archive is used for source and independent game oracle only, never for a build."""
import csv, hashlib, json, re, subprocess as sp, sys
from pathlib import Path
ARCHIVE='e30ead99d686054280171e61600006298451f454'
PRODUCT='2fd6dc69d65581f6a7c0acaae8eff98e6dc92d43'
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
def sha(data):
    return hashlib.sha256(data).hexdigest()
def rows(path):
    with path.open() as f: return list(csv.DictReader(f))
def verify_archive(path):
    assert sp.check_output(['git','-C',path,'rev-parse','HEAD'],text=True).strip()==ARCHIVE
    assert not sp.check_output(['git','-C',path,'status','--porcelain','--untracked-files=no'])
def load(path):
    verify_archive(path)
    work=path/'experiments/split-value-stack-1048'
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(work)); import run_split as archive
    body=archive.base.game('B')
    orig,setup,supply=archive.old.supplier(3)
    v=archive.prev.sim
    sims={}; games={}; expected={}; modes={}
    depth=int(next(r['address'] for r in rows(work/'evidence/symbols.csv') if (r['variant'],r['link'],r['zp_symbol'])==('B','sim65','rt_depth')))
    for key,(initial,steps) in v.CASES.items():
        src=body+setup(*initial); wants=[]
        for (pad,*_),state in zip(steps,v.snapshots(key),strict=True):
            src+=f'~=$1234\ngame={pad}\n'+v.output(*[f'@({i})' for i in range(25)],f':({depth})','~',f':({depth})')
            wants.append([*v.cells(*state),2,4660,1])
        sims[key]=src; expected[key]=wants
    sims['synthetic']=body+'resolve=1,1\n'+v.output('@(.PHASE)','@(.EVENT)')
    expected['synthetic']=[[2,16]]
    for mode,key,pad,late in archive.old.MODES:
        provided=supply(key,pad,late)
        assert provided.startswith(orig)
        games[mode]=body+provided[len(orig):]
        states=archive.prev.nesrun.boot_snapshots() if key=='boot' else v.snapshots(key)
        modes[mode]=dict(key=key,physical=pad,late=late,want=[v.cells(*s) for s in states])
    for filename,field,srcs,num in [('sim','case',sims,15),('roms','mode',games,18)]:
        pins={r[field]:r['source_sha'] for r in rows(work/f'evidence/{filename}.csv') if r['variant']=='B'}
        assert len(pins)==num and {k:sha(s.encode('ascii')) for k,s in srcs.items()}==pins
    return body,sims,games,expected,modes,depth

def write(path,archive):
    body,sims,games,expected,modes,depth=load(archive)
    path.mkdir(parents=True,exist_ok=True)
    (path/'game.vtl').write_text(body)
    (path/'oracle.json').write_text(json.dumps(dict(sim=expected,nes=modes,old_depth=depth),indent=2)+'\n')
    for family,srcs in [('sim',sims),('nes',games)]:
        folder=path/family;folder.mkdir(exist_ok=True)
        for key,src in srcs.items(): (folder/(key+'.vtl')).write_text(src)
if __name__=='__main__': write(Path(sys.argv[2]),Path(sys.argv[1]).resolve())
