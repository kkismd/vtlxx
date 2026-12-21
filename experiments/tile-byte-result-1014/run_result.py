"""#1040 tile result protocol. The compiled A source is #1039 B, not distance.vtl."""
from pathlib import Path
from unittest.mock import patch
import re, subprocess as sp, sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'static-byte-seed-1006'))
import run_seed as seed
from run_seed import ROOT, prev, old, load, read, sha, state, put
BASE = '035c322bab8c6c328b0e28a09c4375a9e3a44b96'
PINS = {r['condition']: r for r in read(seed.HERE/'evidence/roms.csv') if r['variant']=='B'}
SIM = {r['case']: r for r in read(seed.HERE/'evidence/sim.csv') if r['variant']=='B'}
TILE_BODY = 'TL=.XCOL(WL) TL=VL&240|TL TL=.MAZE(TL) TH=0'
OLD = 'T=.XCOL(W) TL=VL&240|TL\n    ~=.MAZE(T)'

def inventory(s):
    owner = None; uses = []; calls = []
    for i,line in enumerate(s.splitlines(),1):
        code=line.partition(';')[0].strip()
        m=re.match(r'&=(\w+)\s+\[',code)
        if m:owner=m[1]
        if re.search(r'(?<![\w.])T(?:L|H)?(?!\w)',code):
            uses.append((owner,i,code))
        if 'tile=()' in code:calls.append((owner,i,code))
    return uses,calls

def change(s):
    uses,calls=inventory(s)
    assert [row[0] for row in uses]==['tile','tile'], uses
    assert [row[0] for row in calls]==['move']*8+['option','fire','advance'],calls
    def replace(a,b,count):
        nonlocal s
        assert s.count(a)==count,(a,s.count(a),count)
        s=s.replace(a,b)
    replace(OLD,TILE_BODY,1)
    replace('tile reads W/V and returns one flag;', 'tile reads W/V and returns a full flag in T;',1)
    replace('%=~ [ WL=','%=TL [ WL=',3)
    replace('%=~ [ VL=','%=TL [ VL=',1)
    replace('tile=()\n    %=~ [','tile=()\n    %=TL [',1)
    replace('^=2\n    S=~\n    %=SL','^=2\n    S=T\n    %=SL',1)
    replace('tile=() G=~','tile=() GL=TL GH=0',2)
    assert s.count('hit=XL,YL G=~')==2
    return s

seed_game=seed.game

def game(v):
    a=seed_game('B')
    return a if v=='A' else change(a)

def build(v,d):return seed_build('B',d)
seed_build=seed.build

def measure(out,v):
    assert game('A')==seed.game('B')
    with patch.multiple(seed,build=build,game=game,PINS=PINS,SIM=SIM):
        seed.measure(out,v)

if __name__=='__main__':
    assert __debug__
    for f in [seed.HERE/'run_seed.py',seed.HERE/'compiler.patch',seed.HERE/'evidence/roms.csv',seed.HERE/'evidence/sim.csv']:
        assert f.read_bytes()==sp.check_output(['git','show',BASE+':'+str(f.relative_to(ROOT))],cwd=ROOT)
    out=Path(sys.argv[1]).resolve();out.mkdir(exist_ok=True)
    for phase in sys.argv[2:] or ['A','B','report']:
        if phase in ('A','B'):measure(out,phase)
        elif phase=='report':
            from report_result import collect
            collect(out)
        else:raise ValueError(phase)
