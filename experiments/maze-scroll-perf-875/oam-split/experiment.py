"""#1244: compare one source site with two existing statements, not a compiler pass."""
import argparse
import csv
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PERF = HERE.parent
sys.path.insert(0, str(PERF/'reprofile-2'))
import remeasure as prior
from remeasure import ab, c, g
from measure_order import fire_checks
from measure_immediate import fire, stats
from analyse import GAME
from resources import resources

OLD, NEW = 'X=@(BL)-K', 'X=@(BL) X=X-K'
DIGEST = {
    'play': ('667865762e7a5068a391ddb5535a59a2db549dd50cd1f69b16fb971c3473ba6b', '7976025d2c4afd137b5887f595a205b1a2cdaecfdc3929645eeefc9c94e68e15'),
    'metadata': ('39da188eb675777424dba6c5a9cad95380848febc537337e2c94f3c5a947a055', 'e3634ccaa68ceddf375ea587c0987f023389006d14af980d5ff8c456c3da9692'),
    'peak': ('e4d253241cbfd813005b6486b5dab6bb2fae892bc081f504b01020a999112e9c', 'fbec7242e81e0283fb26a5ca1365aaf7a5cb43dd673692ddf017e8c8eb52c635'),
    'fixture': ('f722cade6ea42976251b5f58fced88cc3de746c3560fa1053a85706f83045ee7', '865d83f669338223421f11879aee1d144733f531fb8046e53ffc37f3e73c427d'),
}
def source(mode, split):
    raw = g.compose(mode)
    part = raw.split('&=oamprep [')[1].split('\n]',1)[0]
    assert raw.count('&=oamprep [') == raw.count(OLD) == part.count(' %=GL [\n   '+OLD+' %=X<0 [ GL=0 ] %=X>255 [ GL=0 ]') == 1
    result = g.unique(raw, OLD, NEW) if split else raw
    assert not split or g.unique(result, NEW, OLD) == raw
    assert g.sha(result.encode()) == DIGEST[mode][split]
    return result

def build(out, cli, split):
    if not split:
        c.EXPECTED = prior.REF['products']['play']['rom_sha256']
        products,e,sites=ab.build(out,cli,True)
        assert {k:p['info'] for k,p in products.items()} == prior.REF['products']
        for mode in ('play','metadata','peak'):
            assert (out/mode/'integrated.vtl').read_bytes()==source(mode,False).encode()
    else:
        products={k:g.build(out/k,cli,source(k,True)) for k in ('play','metadata','peak')}
        marked,tokens=c.marked(source('play',True))
        products['map-only']=g.build(out/'map-only',cli,marked)
        c.OPS[0x50]=(2,'BVC')
        sites=c.mapping(products['play'],products['map-only'],tokens)
        e=g.directory(products['metadata'])
    products['fixture']=g.build(out/'fixture',cli,source('fixture',split))
    i=e['idle']-g.BASE; wait=bytes.fromhex('ad1006aa2902f0f88a60')
    common=products['play']['data'][:i+len(wait)]
    assert common.endswith(wait)
    assert all(g.directory(products[k]) == e and products[k]['data'].startswith(common)
               for k in ('metadata','peak','fixture'))
    p,=[a for a,q,_,t in sites if (q,t)==('oamprep','X=@(BL)' if split else OLD)]
    lab=products['play']['labs']; reg=lab['rt_regs']; bl=reg+2; k=reg+20;x=reg+46
    def code(a): return products['play']['rom'].read_bytes()[16+a-0x8000:]
    old=bytes.fromhex('a523a200201e80208180a535a636201e80207a83a217206c80')
    new=bytes([0xa4,bl,0xb9,0,3,0x85,x,0xb9,0,4,0x85,x+1,0x38,0xa5,x,0xe5,k,0x85,x,0xa5,x+1,0xe5,k+1,0x85,x+1])
    assert code(p)[:25]==(new if split else old),code(p)[:25].hex()
    if split: assert [a for a,q,_,t in sites if (q,t)==('oamprep','X=X-K')]==[p+12]
    # Exact linked NMI entry, complete called body, and RTI. Only $0640 is read;
    # not Cells or storage, including the two stores' intermediate result.
    nmi=lab['nes_nmi_registered']; notify=e['notify']; handler=bytes.fromhex('488a48984820')+notify.to_bytes(2,'little')+bytes.fromhex('68a868aa6840')
    assert code(nmi).startswith(handler)
    assert nmi+len(handler)-1==lab['nes_nmi_unregistered']-1
    body=code(notify); length=0
    while body[length]!=0x60:
        length+=c.width(body[length])
    notifycode=body[:length+1]
    return products,e,sites,p,dict(pc=p,code=code(p)[:25].hex(),nmi=handler.hex(),notify=notifycode.hex())

def observe(out,prod,e,mode,site,split):
    L=g.layout(prod,e);l=prod['labs']
    script=(c.G3/'observe.lua').read_text()
    script=g.unique(script,'local records={}',(HERE/'span.lua').read_text()+'\nlocal records={}')
    script=g.unique(script,"emu.log('VTLXX_RENDER_COMPLETE')","logSpans();emu.log('VTLXX_RENDER_COMPLETE')")
    if split and mode in ('natural','journey'):
        script=g.unique(script,"assert(nativeLate>0,'natural late frames missing')","do end")
    env=dict(L=L,mode=mode,natural=g.oracle(mode),rows=g.g2.ROWS,OWN=g.g2.OWN,
             stackLo=l['rt_stack_lo'],stackHi=l['rt_stack_hi'],site=site,split=1 if split else 0)
    script='\n'.join('local '+k+'='+g.g2.lua(v) for k,v in env.items())+'\nlocal split=split==1\n'+script
    folder=out/('capture-'+mode);folder.mkdir()
    lua=folder/'observe.lua';lua.write_text(script)
    logs=g.run(Path(os.environ['MESEN_AGENT']).resolve(),prod['rom'],lua,g.FRAMES[mode],marker=g.g2.MARKER,timeout=600)
    log=next(v['text'] for v in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if v['event']=='lua_log')
    (folder/'trace.txt').write_text(log)
    rows=[dict(zip(g.FIELDS,s[4:].split(','),strict=True)) for s in log.splitlines() if s.startswith('ROW ')]
    assert len(rows)==({'fixture':1030,'peak':3,'natural':234,'journey':540}[mode])
    spans=dict((tag,(int(n),int(z))) for tag,n,z in re.findall(r'^SPAN (\w+) (\d+),(\d+)$',log,re.M))
    assert set(spans)=={r['tag'] for r in rows}
    before=rows[0]['frame']
    for r in rows:
        assert sum(int(r[k]) for k in g.FIELDS[6:-1])==int(r['wall'])
        r.update(net=int(r['wall'])-int(r['wait']),interval=int(r['frame'])-int(before),calls=spans[r['tag']][0],cycles=spans[r['tag']][1]); before=r['frame']
        assert r['cycles']==r['calls']*(37 if split else 319)
    line=lambda k:next(s[len(k)+1:] for s in log.splitlines() if s.startswith(k+' '))
    result=dict(state=line('STATE'),resources=line('RESOURCE'),result=line('RESULT'),
                witnesses=dict(re.findall(r'^WITNESS (\S+) (\S+)$',log,re.M)))
    if mode=='fixture':
        assert set(('-1','0','255','256','high','borrow','low-only','no-borrow'))<=result['witnesses'].keys()
    else:
        timed=[r for r in rows if r['tag'].startswith('tick')]
        result.update(net=stats([r['net'] for r in timed]),calls=sum(r['calls'] for r in timed),cycles=sum(r['cycles'] for r in timed),
                      intervals=dict(Counter(r['interval'] for r in timed)),hz=round(60*len(timed)/sum(r['interval'] for r in timed),2),
                      min_vblank=min(int(r['residual']) for r in rows),over=[r['tag'] for r in timed if r['net']>29780])
    return rows,result

def version(out,cli,split):
    out.mkdir(parents=True)
    products,e,sites,pc,ident=build(out,cli,split)
    c.write_json(out/'ident.json',ident); print(out.name,ident,flush=True)
    c.write_json(out/'products.json',{k:p['info'] for k,p in products.items()})
    allrows=[];summary={}
    for mode in ('peak','natural','journey','fixture'):
        prod=products[mode if mode in ('peak','fixture') else 'play']
        ent={k:v for k,v in e.items() if mode in ('peak','fixture') or k not in ('delay','probe')}
        rows,summary[mode]=observe(out,prod,ent,mode,pc,split)
        if not split and mode!='fixture':
            ref=list(csv.DictReader((PERF/'if-equality/evidence/candidate-publications.csv').open()))
            expected=[r for r in ref if r['mode']==mode]
            assert all(all(a[k]==b[k] for k in g.FIELDS) for a,b in zip(rows,expected,strict=True))
        allrows.extend(dict(mode=mode,**r) for r in rows)
        print(mode,summary[mode],flush=True)
    with (out/'rows.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(allrows[0]),lineterminator='\n')
        w.writeheader();w.writerows(allrows)
    summary['fire']=fire_checks(out,products,sites,fire.capture)
    c.write_json(out/'summary.json',summary)
    resources(c.ROOT,cli,out/'play',out/'resources')

def fire_times(d, name):
    """Timestamp (but never rephase) each existing #1207 logical observation."""
    folder=d/('fire-'+name)
    lua=folder/'timed.lua'
    anchor="emu.log('SHOT '..table.concat(a,'|'))"
    timing="local state=emu.getState(); emu.log(('TIME %d %d %d'):format(idx,state['ppu.frameCount'],state['cpu.cycleCount']))"
    lua.write_text(g.unique((folder/'observe.lua').read_text(),anchor,timing+'; '+anchor))
    pads=fire.ROUTES[name]
    logs=g.run(os.environ['MESEN_AGENT'],d/'play/integrated.nes',lua,5*len(pads)+100,marker='FIRE_TRACE_COMPLETE',timeout=90)
    log=next(x['text'] for x in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if x['event']=='lua_log')
    expected=(folder/'trace.txt').read_text().splitlines()
    assert [l[5:] for l in log.splitlines() if l.startswith('SHOT ')]==expected
    values=[list(map(int,l.split()[1:])) for l in log.splitlines() if l.startswith('TIME ')]
    assert [i for i,_,_ in values]==list(range(len(pads)+1))
    return dict(intervals=dict(Counter(b[1]-a[1] for a,b in zip(values,values[1:]))),
                elapsed_cycles=values[-1][2]-values[0][2], first_commit=values[0][2],last_commit=values[-1][2])

def compare(raw,out):
    out.mkdir()
    old,new=[raw/k for k in ('baseline','candidate')]
    load=lambda d,name:json.loads((d/name).read_text())
    src=[load(d,'ident.json') for d in (old,new)]
    p,q=src
    assert p['pc']==q['pc'] and p['nmi']==q['nmi'] and p['notify']==q['notify']
    # Validate vector, registered handler and full called body from linked ROMs.
    nmi=bytes.fromhex(p['nmi']); notify=int.from_bytes(nmi[6:8],'little')
    def linked(rom,pc,n):return rom[16+pc-0x8000:16+pc-0x8000+n]
    def word(rom,pc):return int.from_bytes(linked(rom,pc,2),'little')
    # A fixed body has only three absolute reads of the same tick byte and no
    # subroutine calls. Enumerate the complete allowed sequence, not byte search.
    expected='ad4006291009ef8d0240ad40062908490809b08d0040ad40061869018d4006a9018d100660'
    for d,info in zip((old,new),src,strict=True):
        rom=(d/'play/integrated.nes').read_bytes()
        labs={k:int(v,16) for v,k in re.findall(r'^al (\w+) \.(\S+)$',(d/'play/cross.lbl').read_text(),re.M)}
        assert linked(rom,word(rom,0xfffa),len(nmi))==nmi
        assert linked(rom,word(rom,0xfffc),2)==bytes.fromhex('78d8')  # SEI; CLD
        assert linked(rom,word(rom,0xfffe),5)==b'\xa9\x09\x4c'+labs['halt'].to_bytes(2,'little')
        assert linked(rom,notify,len(bytes.fromhex(expected))).hex()==expected
        info['notify']=expected  # through first RTS only

    products=[load(d,'products.json') for d in (old,new)]
    for mode in DIGEST:
        a,b=[(d/mode/'integrated.nes').read_bytes() for d in (old,new)]
        i=16+p['pc']-0x8000
        assert a[i:i+25].hex()==p['code'] and b[i:i+25].hex()==q['code']
        assert a[:i]==b[:i] and a[i+25:]==b[i+25:] and a!=b
        assert products[0][mode]['segments']==products[1][mode]['segments']
    res=[load(d/'resources','resources.json') for d in (old,new)]
    assert res[0]==load(PERF/'if-equality/evidence','candidate-resources.json')
    assert all(res[0][k]==res[1][k] for k in ('raw','sim6502'))
    sums=[load(d,'summary.json') for d in (old,new)]
    assert sums[0]['fire']==sums[1]['fire']
    for name in sums[0]['fire']:
        assert (old/('fire-'+name)/'trace.txt').read_bytes()==(new/('fire-'+name)/'trace.txt').read_bytes()
        for d,summary in zip((old,new),sums,strict=True):
            summary['fire'][name]['timing']=fire_times(d,name)
    aa,bb=[list(csv.DictReader((d/'rows.csv').open())) for d in (old,new)]
    for a,b in zip(aa,bb,strict=True):
        assert all(a[k]==b[k] for k in ('mode','tag','x','L','dirty','calls'))
    for mode in (*prior.MODES,'fixture'):
        assert sums[0][mode]['state']==sums[1][mode]['state']
        assert sums[0][mode]['witnesses']==sums[1][mode]['witnesses']
    # #1238 already stores baseline ROWs; keep the new timings, with old net
    # and cadence beside them, instead of a second copy of the whole baseline.
    with (out/'updates.csv').open('w',newline='') as f:
        keys=['mode',*g.FIELDS,'calls','cycles','net','interval','old_net','old_interval']
        w=csv.DictWriter(f,fieldnames=keys,lineterminator='\n');w.writeheader()
        for a,b in zip(aa,bb,strict=True):
            if b['mode']!='fixture':w.writerow(dict(b,old_net=a['net'],old_interval=a['interval']))
    for mode in prior.MODES:
        pair=[sumry[mode] for sumry in sums]
        for rs,summary in zip((aa,bb),pair,strict=True):
            ticks=[r for r in rs if r['mode']==mode and r['tag'].startswith('tick')]
            def values(rows):
                return {k:dict(mean=round(sum(v)/len(v),2),maximum=max(v))
                        for k in ('game_group','oam','hud','camera','prepare','nmi','dma')
                        if (v:=[sum(int(r[n]) for n in GAME) if k=='game_group' else int(r[k]) for r in rows])}
            summary['components']=values(ticks)
            summary['exchanges']={key:dict(n=len(v),above=sum(int(r['net'])>29780 for r in v))
                for flag,key in ((True,'exchange'),(False,'no_exchange'))
                if (v:=[r for r in ticks if (r['dirty']!='-1')==flag])}
    complete=dict(site=src,products=products,resources=res,routes=sums)
    (out/'comparison.json').write_text(json.dumps(complete,ensure_ascii=False,indent=1,sort_keys=True)+'\n')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('raw',type=Path);parser.add_argument('cli',type=Path)
    parser.add_argument('stage',choices=('baseline','candidate','compare'))
    a=parser.parse_args();raw=a.raw.resolve()
    assert not raw.is_relative_to(c.ROOT)
    if a.stage=='compare':compare(raw,raw/'evidence')
    else:version(raw/a.stage,a.cli.resolve(),a.stage=='candidate')
