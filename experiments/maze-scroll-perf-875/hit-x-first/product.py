"""Build #1264 from the previous HUD candidate; only hit differs."""
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PERF = HERE.parent
sys.path.insert(0, str(PERF/'hud-dirty'))
import adapter as hud
from adapter import g,c,split

def source(mode, new):
    old = hud.source(mode,True)
    if not new: return old
    begin = old.index('  &=hit [\n')
    end = old.index('; impact ( -- )',begin)
    replacement=(HERE/'hit.vtl').read_text()
    result=g.unique(old,old[begin:end],replacement)
    assert g.unique(result,replacement,old[begin:end])==old
    return result

def build(out,cli,new):
    modes=('play','peak','metadata')
    p={k:g.build(out/k,cli,source(k,new)) for k in modes}
    marked,tokens=c.marked(source('play',new))
    c.OPS[0x50]=(2,'BVC')
    sites=c.mapping(p['play'],g.build(out/'map-only',cli,marked),tokens)
    e=g.directory(p['metadata'])
    assert g.directory(p['peak'])==e
    end=e['idle']+10-g.BASE
    assert p['play']['data'][:end]==p['peak']['data'][:end]==p['metadata']['data'][:end]
    assert p['play']['data'][end-10:end]==bytes.fromhex('ad1006aa2902f0f88a60')
    where=[(a,t) for a,q,_,t in sites if q=='hit']
    start,stop=where[0][0],where[-1][0]+1
    assert where[-1][1]==']' and p['play']['data'][stop-1-g.BASE]==0x60
    calls={q:a for a,q,_,t in sites if t=='hit=()'}
    assert set(calls)=={'fire','advance'}
    addr=start; rets=[]
    while addr<stop:
        op=p['play']['data'][addr-g.BASE]
        if op==0x60: rets.append(addr)
        addr+=c.width(op)
    assert addr==stop and len(rets)==(4 if new else 2)
    h=dict(start=start,stop=stop,rets=rets,fire=calls['fire']+3,advance=calls['advance']+3)
    return p,e,sites,h

def equivalent(a,b,old,new):
    """Normalize all unchanged instruction targets outside hit, including header fixups."""
    same=old['start']; x=old['stop']; y=new['stop']; delta=y-x
    assert same==new['start'] and len(b['data'])==len(a['data'])+delta
    assert a['data'][:same-g.BASE]==b['data'][:same-g.BASE]
    def relocate(dst):
        assert not same<dst<x, 'external edge into hit'
        return dst+delta if x<=dst<g.BASE+len(a['data']) else dst
    at=x; changes=0
    while at<g.BASE+len(a['data']):
        ax=at-g.BASE; op=a['data'][ax]; n=c.width(op)
        u=a['data'][ax:ax+n];v=b['data'][ax+delta:ax+delta+n]
        if op in (0x20,0x4c):
            assert v[0]==op and int.from_bytes(v[1:],'little')==relocate(int.from_bytes(u[1:],'little'))
        else:
            assert u==v,(hex(at),u.hex(),v.hex())
            if op in (0x10,0x30,0x50,0x70,0x90,0xb0,0xd0,0xf0):
                d=at+2+int.from_bytes(u[1:],'little',signed=True)
                assert d+delta==relocate(d)
        changes+=u!=v; at+=n
    assert at==g.BASE+len(a['data'])
    aa=a['rom'].read_bytes(); bb=b['rom'].read_bytes(); pos=lambda v:16+v-0x8000
    prefix=bytearray(aa[:pos(g.BASE)])
    for name in ('nes_nmi_operand','nes_driver_operand'):
        i=pos(a['labs'][name]); prefix[i:i+2]=relocate(int.from_bytes(prefix[i:i+2],'little')).to_bytes(2,'little')
    assert prefix==bb[:pos(g.BASE)]
    for r,p in ((aa,a),(bb,b)):
        assert all(v==255 for v in r[pos(g.BASE)+len(p['data']):pos(0xfffa)])
    assert aa[pos(0xfffa):]==bb[pos(0xfffa):] and a['info']['segments']==b['info']['segments']
    return dict(relocated_jumps=changes,hit_bytes=[x-same,y-same],arena_delta=delta)
