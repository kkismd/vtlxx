"""Summarize the measured rows; archive every original CSV row with LF line endings."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

def screenshot(p,d):
    """Exact crop of one existing RGB screenshot; never rerender the scene."""
    from PIL import Image
    import shutil
    orig=d/'maze-scroll-g3-win-256x240.png'
    shutil.copyfile(p,orig)
    with Image.open(orig) as rgb:
        assert rgb.size==(256,240)
        crop=rgb.crop((0,8,256,232));crop.save(d/'maze-scroll-g3-win-256x224.png')
        assert crop.tobytes()==rgb.tobytes()[8*256*3:232*256*3]
        bg=rgb.getpixel((255,239))
        ink=sum(n for n,v in rgb.crop((0,232,256,240)).getcolors(2048) if v!=bg)
        assert ink>0 and crop.crop((0,216,256,224)).getcolors(2048)==[(2048,bg)]
        return dict(ink_pixels=ink,full_rgb_sha256=hashlib.sha256(rgb.tobytes()).hexdigest(),
                    crop_rgb_sha256=hashlib.sha256(crop.tobytes()).hexdigest())

def summarize(raw,out):
    out.mkdir(parents=True,exist_ok=True)
    obj=json.loads((raw/'results.json').read_text())
    ret={k:obj[k] for k in ('static','build','mutations')}
    # Only successful normal/fixture builds are resource evidence. Mutants have
    # their own verified failures and are not candidates for deployment.
    ret['build']={k:v for k,v in ret['build'].items() if not k.startswith('mutant-')}
    ret['runs']={}
    for m,r in obj['runs'].items():
        src=raw/('run-'+m)/'publications.csv'
        rows=[{k:(v if k=='tag' else int(v)) for k,v in row.items()} for row in csv.DictReader(src.open())]
        (out/(m+'.csv')).write_text(src.read_text())
        cats=list(rows[0])[6:-1];game=['game','player','actors','sight','shots','contacts']
        for row in rows:
            assert sum(row[k] for k in cats)==row['wall']
            row['game_total']=sum(row[k] for k in game)
        groups={'init':[],'clean':[],'dirty':[],'forced_delay':[]}
        gaps=Counter()
        for i,row in enumerate(rows):
            group='init' if row['tag'].startswith('init') else 'forced_delay' if row['delay'] else 'dirty' if row['dirty']!=-1 else 'clean'
            groups[group].append(row)
            if i and group!='init':gaps[row['frame']-rows[i-1]['frame']]+=1
        ret['runs'][m]=dict(observations=r['observations'],frame_gaps=dict(sorted(gaps.items())),
            costs={k:dict(count=len(v),min_vblank_row=min(v,key=lambda r:r['residual']),
                  peak_game_row=max(v,key=lambda r:r['game_total']),
                  ranges={a:[min(r[a] for r in v),max(r[a] for r in v)] for a in ['game_total',*cats,'wall','residual']})
                    for k,v in groups.items() if v})
    ret['screens']=screenshot(raw/'run-journey/screen.png',out)
    (out/'results.json').write_text(json.dumps(ret,indent=2)+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('raw',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args();summarize(a.raw,a.out)
