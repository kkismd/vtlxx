"""#1258: run only the integrated #1252 normal and limited ROMs."""
import argparse
import csv
import json
import os
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PERF = HERE.parent
sys.path.insert(0, str(PERF/'hud-dirty'))
from adapter import build, c, g
from verify_hud import save

HUD = PERF/'hud-dirty/evidence'
TICKS = {'journey': (177, 193, 195), 'natural': (193,), 'peak': (2,)}
TARGET = [('journey',177), ('journey',193), ('peak',2)]
VISIT = 'tick call visit enemy x y enemy_x enemy_y low_x full_x y_in both x_cycles y_cycles'.split()
CALL = 'tick call x y active_visited g early'.split()


def hit_sites(sites, p):
    ts = [(a, t) for a, owner, _, t in sites if owner=='hit']
    def addr(t):
        a, = [a for a, tok in ts if tok==t]
        return a
    pc = dict(start=addr('L=.ENEMY1'), x=addr('WL=LL+.ACTOR_X'), y=addr('WL=LL+.ACTOR_Y'),
              inc=addr('LL=LL+1'), found=addr('GL=LL'), early=addr('#=()'), last=ts[-1][0])
    calls=[(a,q) for a,q,_,t in sites if t=='hit=()']
    assert ts[-1][1]==']' and {q for _,q in calls}=={'advance','fire'}
    assert all(p['data'][a-g.BASE:a-g.BASE+3]==b'\x20'+pc['start'].to_bytes(2,'little') for a,_ in calls)
    code = p['data']
    assert all(code[pc[k]-g.BASE]==0x60 for k in ('early','last'))
    return pc


def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def collect(raw, p, entries, pc, mode):
    script=(c.G3/'observe.lua').read_text()
    script=g.unique(script,'local records={}',(HERE/'hit.lua').read_text()+'\nlocal records={}')
    script=g.unique(script,"emu.log('VTLXX_RENDER_COMPLETE')","printHits();emu.log('VTLXX_RENDER_COMPLETE')")
    if mode in ('natural','journey'):
        # Same natural-delay coverage condition as #1252. Old-image checks remain.
        script=g.unique(script,"assert(nativeLate>0,'natural late frames missing')","do end")
    env=dict(L=g.layout(p,entries),mode=mode,natural=g.oracle(mode),rows=g.g2.ROWS,OWN=g.g2.OWN,
             P=pc, selected={'tick'+str(i):True for i in TICKS[mode]})
    lua=raw/(mode+'.lua')
    lua.write_text('\n'.join('local '+k+'='+g.g2.lua(v) for k,v in env.items())+'\n'+script)
    logs=g.run(Path(os.environ['MESEN_AGENT']).resolve(), p['rom'], lua,
               g.FRAMES[mode], marker=g.g2.MARKER, timeout=600)
    log=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log')
    def extract(prefix, fields):
        out=[]
        for s in log.splitlines():
            if not s.startswith(prefix+' '): continue
            tick,*v=s[len(prefix)+1:].split(',')
            out.append(dict(mode=mode, **dict(zip(fields,[int(tick.removeprefix('tick')),*map(int,v)],strict=True))))
        assert {r['tick'] for r in out}==set(TICKS[mode])
        return out
    rows=[s[4:].split(',') for s in log.splitlines() if s.startswith('ROW ')]
    ref=[r for r in read_csv(HUD/'updates.csv') if r['mode']==mode]
    assert len(rows)==len(ref)=={'journey':540,'natural':234,'peak':3}[mode]
    prev=int(rows[0][g.FIELDS.index('frame')]); performance={}
    for values,old in zip(rows,ref,strict=True):
        assert values==[old[k] for k in g.FIELDS],(mode,old['tag'])
        r=dict(zip(g.FIELDS,values,strict=True))
        net=int(r['wall'])-int(r['wait'])
        frame=int(r['frame'])
        assert (net,frame-prev)==(int(old['net']),int(old['interval']))
        if r['tag'].startswith('tick'):
            performance[int(r['tag'][4:])]=(net,frame-prev)
        prev=frame
    return extract('HIT_VISIT',VISIT),extract('HIT_CALL',CALL),performance


def estimate(rows, net, ncalls):
    # Applies only to target rows: 16 full scans, no dead enemies/no early return.
    n=len(rows); assert n==3*ncalls==48 and not any(r['both'] for r in rows)
    xold=lambda r:r['x_cycles']
    cur=sum(map(xold,rows))
    true=sum(r['full_x'] for r in rows)
    # (lo, hi) with placement uncertainty in the proposed X conditional branches.
    def xc(r,kind):
        low,yes=r['low_x'],r['full_x']
        if kind=='A': z=41+38*low-2*yes
        elif kind=='A+B': z=28+35*low-2*yes
        elif kind=='B': return xold(r)-13,xold(r)-13
        else: return xold(r),xold(r)
        return z,z+low+yes
    values=[]
    for kind in ('current','A','B','A+B'):
        fixed=kind in ('B','A+B')
        # X load savings are already in xc(B/A+B); no addition of X a second time.
        loop_state_y=72*ncalls+13*(n+true) if fixed else 0
        low=cur-sum(xc(r,kind)[1] for r in rows)+loop_state_y
        high=cur-sum(xc(r,kind)[0] for r in rows)+loop_state_y
        # Reversing the same predicate: delete X only on !Y; add Y only on !X.
        # Current byte Y read is aligned; fixed index saves 13, Y condition
        # is modeled at the reference branch placement (no taken page crossing).
        def yc(r): return (39 if r['y_in'] else 41)-13*fixed
        addy=sum(yc(r) for r in rows if not r['full_x'])
        # Compute total Y-first savings directly: uncertain X branches on !Y
        # vanish and must not be combined as if they still had independent ranges.
        base=cur+sum(r['y_cycles'] for r in rows)-sum(yc(r) for r in rows)
        if fixed: base+=72*ncalls+13*n  # fixed loop and state, not Y twice
        ylo,yhi=(base-sum(xc(r,kind)[i] for r in rows if r['y_in']) for i in (1,0))
        omitlo,omithi=(sum(xc(r,kind)[i] for r in rows if not r['y_in']) for i in (0,1))
        values.append(dict(candidate=kind,x_first_save_lo=low,x_first_save_hi=high,
            nominal_margin_lo=29780-net+low,nominal_margin_hi=29780-net+high,
            y_first_extra_save_lo=omitlo-addy,y_first_extra_save_hi=omithi-addy,
            y_first_save_lo=ylo,y_first_save_hi=yhi))
    return values


def main(raw,cli):
    assert not raw.is_relative_to(c.ROOT)
    raw.mkdir(parents=True)
    products,entries,sites=build(raw/'formal',cli,True)
    ref=json.loads((HUD/'report.json').read_text())['candidate']['products']
    for k in ('play','peak'): assert products[k]['info']==ref[k]
    pc=hit_sites(sites,products['play'])
    visits=[];calls=[];perf={};routes={}
    for mode in TICKS:
        k='peak' if mode=='peak' else 'play'
        v,h,perf[mode]=collect(raw,products[k],entries[k],pc,mode)
        visits+=v;calls+=h
        f=perf[mode]
        routes[mode]=dict(publications={'journey':540,'natural':234,'peak':3}[mode],
                          updates=len(f),intervals=dict(Counter(k[1] for k in f.values())),
                          average_net=round(sum(k[0] for k in f.values())/len(f),2),
                          max_net=max(k[0] for k in f.values()))
    assert routes['journey']['intervals']=={1:537,2:2} and routes['natural']['intervals']=={1:233}
    assert [perf[m][t] for m,t in TARGET]==[(32197,2),(32282,2),(37722,2)]
    old=read_csv(PERF/'reprofile/evidence/visits.csv')
    key=('enemy','x','y','enemy_x','enemy_y')
    for m,t in [('journey',193),('peak',2),('journey',195),('natural',193)]:
        a=[r for r in visits if (r['mode'],r['tick'])==(m,t)]
        b=[r for r in old if r['row']==f'{m}/{t}']
        assert [tuple(r[k] for k in key) for r in a]==[tuple(int(r[k]) for k in key) for r in b]
        assert [(r['x_cycles'],r['y_cycles']) for r in a]==[(int(r['X_measured']),int(r['Y_measured'])) for r in b]
    # Detect wrong host-only classifications against actual PCs/returns; no mutant ROMs.
    assert any(r['full_x'] and not r['y_in'] and not r['both'] and r['y_cycles']>0 for r in visits)
    assert any((r['x'],r['enemy_x'])==(337,593) and r['low_x'] and not r['full_x']
               and r['y_in'] and not r['both'] and r['y_cycles']==0 for r in visits)
    assert any((r['mode'],r['tick'],r['active_visited'],r['g'],r['early'])==('journey',195,2,3,1) for r in calls)
    # Mutate only the host classification, then compare each result to the
    # observed return (early RTS at the specific enemy). Both errors must fail.
    rets={(r['mode'],r['tick'],r['call']):r['g'] for r in calls}
    actual=[int(rets[r['mode'],r['tick'],r['call']]==r['enemy']) for r in visits]
    assert [r['both'] for r in visits]==actual
    assert [r['full_x'] for r in visits]!=actual
    assert [r['low_x'] and r['y_in'] for r in visits]!=actual
    costs=[];summaries=[]
    for m,t in TARGET:
        a=[r for r in visits if (r['mode'],r['tick'])==(m,t)]
        h=[r for r in calls if (r['mode'],r['tick'])==(m,t)]
        net,interval=perf[m][t]
        summaries.append(dict(mode=m,tick=t,net=net,interval=interval,calls=len(h),visits=len(a),
            **{k:sum(r[k] for r in a) for k in ('low_x','full_x','y_in','both','x_cycles','y_cycles')}))
        costs += [dict(mode=m,tick=t,**r) for r in estimate(a,net,len(h))]
    out=raw/'evidence';out.mkdir()
    for name,data in [('visits',visits),('calls',calls),('observed',summaries),('estimates',costs)]:
        save(out/(name+'.csv'),data)
    c.write_json(out/'routes.json',dict(rom={k:products[k]['info']['rom_sha256'] for k in ('play','peak')},
                                       hit_pc={k:hex(v) for k,v in pc.items()},routes=routes))
    print('HIT_VISITS_COMPLETE')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('raw',type=Path);p.add_argument('cli',type=Path)
    args=p.parse_args();main(args.raw.resolve(),args.cli.resolve())
