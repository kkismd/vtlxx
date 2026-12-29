"""Build formally, run unmarked ROMs, and summarize #1252."""
import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode=True
from adapter import HERE,PERF,MODES,boundaries,build,equivalent,source,split,c,g

SIDE=('baseline','candidate')
ROUTES=('peak','natural','journey','fixture','collision')
OLD=PERF/'oam-split/evidence'
load=lambda path:json.loads(path.read_text())


def ally_fixture(oam_site, candidate, folder, cli):
    # No A edge; a live ally and enemy approach within the same open tile.
    # Distinct headings avoid the ally's own line-of-sight shot. The next
    # tick clears the event while leaving the HUD and absent ally unchanged.
    prefix,tail=source('peak',candidate).rsplit('apuinit=() enable=() scene=()\n',1)
    assert tail.startswith('@=1,251 ') and tail.endswith('Z=0 probe=() tick=() idle=()\n')
    src=prefix+'apuinit=() enable=() scene=()\n@=2,148 @=49,84 @=9,256 @=16,8\n@=3,148 @=50,84 @=10,259 @=17,8\nZ=0 probe=() tick=() tick=() idle=()\n'
    prod=g.build(folder/'ally',cli,src)
    state=g.spawn(128); states=[dict(pad=128,state=state.copy())]
    g.actor(state,1,148,84,0,rem=8);g.actor(state,2,148,84,3,rem=8)
    states.append(dict(pad=128,before=state.copy(),state=state.copy()))
    for event in (8,0):
        start=state.copy();g.tick(state,128)
        assert state[24]==event and state[9]<256 and state[20]==state[23]==0
        states.append(dict(pad=128,before=start,state=state.copy()))
    rows,result=observe(folder/'capture-ally',prod,g.directory(prod),'peak',candidate,oam_site,oracle=states)
    result['hud']=[{k:r[k] for k in ('tag','event','hudcalls','hudwrites','display')} for r in rows]
    result['rom_sha256']=prod['info']['rom_sha256']
    return result


def observe(folder,p,e,mode,candidate,site,negative=None,oracle=None):
    folder.mkdir()
    gate=boundaries(p,e,candidate)[1]
    l=p['labs']
    states = g.oracle(mode) if oracle is None else oracle
    env=dict(L=g.layout(p,e),mode=mode,natural=states,rows=g.g2.ROWS,OWN=g.g2.OWN,
             gatePC=gate,useGate=int(candidate),site=site,split=1,stackLo=l['rt_stack_lo'],stackHi=l['rt_stack_hi'])
    script=(c.G3/'observe.lua').read_text()
    probes=(PERF/'oam-split/span.lua').read_text()
    script=g.unique(script,'local guard={}',(HERE/'hud.lua').read_text()+'\nlocal guard={}')
    script=g.unique(script,'local records={}',probes+'\nlocal records={}')
    script=g.unique(script,'local function entry(name)','local function entry(name)\n hudEntry(name)')
    script=g.unique(script,"emu.log('VTLXX_RENDER_COMPLETE')","logSpans();logHUD();emu.log('VTLXX_RENDER_COMPLETE')")
    if mode in ('natural','journey'):  # #1244 baseline already allowed zero natural delay
        script=g.unique(script,"assert(nativeLate>0,'natural late frames missing')","do end")
    lua=folder/'observe.lua'
    lua.write_text('\n'.join('local '+k+'='+g.g2.lua(v) for k,v in env.items())
        +'\nlocal useGate=useGate==1;local split=split==1\n'+script)
    try:
        logs=g.run(Path(os.environ['MESEN_AGENT']).resolve(),p['rom'],lua,g.FRAMES[mode],marker=g.g2.MARKER,timeout=600)
    except g.RunFailure as ex:
        if negative and ex.kind=='verification' and negative in str(ex):
            return dict(rejected=negative,kind=ex.kind)
        raise
    assert not negative,'mutation accepted'
    log=next(x['text'] for x in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if x['event']=='lua_log')
    (folder/'trace.txt').write_text(log)
    rows=[{k:(v if k=='tag' else int(v)) for k,v in zip(g.FIELDS,s[4:].split(','),strict=True)}
          for s in log.splitlines() if s.startswith('ROW ')]
    spans={tag:(int(n),int(z)) for tag,n,z in re.findall(r'^SPAN (\w+) (\d+),(\d+)$',log,re.M)}
    hud={s.split(',')[0]:s.split(',')[1:] for s in [x[4:] for x in log.splitlines() if x.startswith('HUD ')]}
    assert len(rows)==(1030 if mode=='fixture' else len(states))
    prev=rows[0]['frame']
    for r in rows:
        tag=r['tag'];diff=r['frame']-prev;prev=r['frame']
        assert sum(r[k] for k in g.FIELDS[6:-1])==r['wall']
        key,event,calls,writes,clears,gate=hud.pop(tag)
        r.update(interval=diff,net=r['wall']-r['wait'],display=key,event=int(event),hudcalls=int(calls),
                 hudwrites=int(writes),clearwrites=int(clears),gate=int(gate),calls=spans[tag][0],cycles=spans[tag][1])
        assert r['cycles']==37*r['calls']
        if candidate and tag.startswith('tick'):
            overhead=r['gate']-r['hud']-6*r['hudcalls']
            assert overhead in ((15,16) if r['hudcalls'] else (17,)), (tag,overhead)
    assert not hud
    notes=[line for line in log.splitlines() if line.startswith(('STATE ','RESULT ','RESOURCE ','G3 '))]
    ticks=[r for r in rows if r['tag'].startswith('tick')]
    summary=dict(publications=len(rows),observations=notes,
                 calls=sum(r['hudcalls'] for r in rows),hud_writes=sum(r['hudwrites'] for r in rows),
                 separate_scene_writes=sum(r['clearwrites'] for r in rows),vblank_min=min(r['residual'] for r in rows))
    if ticks:
        summary.update(net=split.stats([r['net'] for r in ticks]),intervals=dict(Counter(r['interval'] for r in ticks)),
          hz=round(60*len(ticks)/sum(r['interval'] for r in ticks),2),over=[r['tag'] for r in ticks if r['net']>29780],
          components={k:dict(mean=round(sum(r[k] for r in ticks)/len(ticks),2),maximum=max(r[k] for r in ticks))
                     for k in g.FIELDS[6:-1]},calls_on_ticks=sum(r['hudcalls'] for r in ticks),
          writes_on_ticks=sum(r['hudwrites'] for r in ticks),events=dict(Counter(r['event'] for r in ticks)))
    return rows,summary


def save(path,rows):
    with path.open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader();writer.writerows(rows)


def main(raw,cli):
    assert not raw.is_relative_to(c.ROOT)
    raw.mkdir(parents=True,exist_ok=False)
    versions=[]; measures=[]; note={}
    for i,side in enumerate(SIDE):
        out=raw/side;prods,entries,sites=build(out,cli,bool(i))
        versions.append((prods,entries,sites))
        note[side]=dict(products={k:p['info'] for k,p in prods.items()},routes={})
        print(side,'built',prods['play']['info']['rom_sha256'],flush=True)
    codecheck={}
    for k in MODES:
        aa,bb=[(p[k],e[k]) for p,e,_ in versions]
        codecheck[k]=equivalent(aa[0],bb[0],aa[1],bb[1])
    oldrows={(r['mode'],r['tag']):r for r in csv.DictReader((OLD/'updates.csv').open())}
    for i,side in enumerate(SIDE):
        out=raw/side;prods,entries,sites=versions[i]
        pc,=[a for a,q,_,t in sites if (q,t)==('oamprep','X=@(BL)')]
        columns=[]
        for mode in ROUTES:
            k='play' if mode in ('natural','journey') else mode
            rows,summary=observe(out/('capture-'+mode),prods[k],entries[k],mode,bool(i),pc)
            for r in rows:
                if mode not in ('fixture','collision') and not i:
                    was=oldrows.pop((mode,r['tag']))
                    assert all(str(r[n])==was[n] for n in [*g.FIELDS,'calls','cycles','net','interval'])
                columns.append(dict(mode=mode,**r))
            note[side]['routes'][mode]=summary
            print(side,mode,summary.get('net'),summary['calls'],flush=True)
        measures.append(columns)
        note[side]['ally_only']=ally_fixture(pc,bool(i),out,cli)
        note[side]['fire']=split.fire_checks(out,prods,sites,split.fire.capture)
        split.resources(c.ROOT,cli,out/'play',out/'resources')
        note[side]['resources']=load(out/'resources/resources.json')
    assert not oldrows
    for a,b in zip(*measures,strict=True):
        assert all(a[k]==b[k] for k in ('mode','tag','x','L','dirty','display','event','calls','cycles','clearwrites'))
    assert note['baseline']['resources']==load(OLD/'comparison.json')['resources'][1]
    assert all(note['baseline']['resources'][k]==note['candidate']['resources'][k] for k in ('raw','sim6502'))
    assert note['baseline']['fire']==note['candidate']['fire']
    for name in note['baseline']['fire']:
        a,b=[(raw/side/('fire-'+name)/'trace.txt').read_bytes() for side in SIDE]
        assert a==b
    # The scene erases all slots first: skipping its rebuild must be detected
    # even on the first frame, before publish/DMA or presentation.
    mut=g.unique(source('collision',True),'resident=() oamprep=() hudprep=()','resident=() oamprep=()')
    prod=g.build(raw/'negative',cli,mut)
    negative=observe(raw/'negative-run',prod,g.directory(prod),'collision',True,pc,'HUD calls init1: got 0 expected 1')
    evidence=raw/'evidence';evidence.mkdir()
    note.update(code_check=codecheck,negative=negative)
    ticks=[r for r in measures[1] if r['tag'].startswith('tick')]
    assert {m:[r['tag'] for r in ticks if r['mode']==m and r['hudcalls']] for m in ROUTES}=={
        'journey':['tick195','tick270','tick539'],'natural':['tick212','tick233'],'peak':[],'fixture':[],'collision':['tick2']}
    assert [r['display'] for r in measures[1] if r['mode']=='collision' and r['tag']!='init1']==['12345/3/0','12445/2/2']
    c.write_json(evidence/'report.json',note)
    # Archive each candidate performance row once. The existing baseline rows
    # remain immutable and were checked above (including every G3 cycle bucket).
    save(evidence/'updates.csv',[r for r in measures[1] if r['mode'] not in ('fixture','collision')])
    print('HUD_DIRTY_AB_COMPLETE',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('raw',type=Path);p.add_argument('cli',type=Path)
    a=p.parse_args();main(a.raw.resolve(),a.cli.resolve())
