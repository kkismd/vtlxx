"""#1252 source-only comparison. Never execute an instrumented/map-only ROM."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PERF = HERE.parent
sys.path.insert(0, str(PERF/'oam-split'))
import experiment as split
from experiment import c, g

MASK = 'EL=@L(.EVENT)&52 %=EL [ hudprep=() ]'
MODES = ('play', 'metadata', 'peak', 'fixture', 'collision')


def source(mode, candidate):
    if mode == 'collision':
        raw = g.compose(mode)
        old = g.unique(raw, split.OLD, split.NEW)
        assert g.unique(old, split.NEW, split.OLD) == raw
    else:
        old = split.source(mode, True)
    if not candidate:
        return old
    pairs = [(' oamprep=() hudprep=()\n]', ' oamprep=()\n]'),
             ('game=P effect=() stage=() ', 'game=P effect=() stage=() '+MASK+' ')]
    if mode != 'play':
        pairs.append(('&=probe [\n stage=() K=', '&=probe [\n stage=() hudprep=() K='))
    new = old
    for a,b in pairs:
        new = g.unique(new,a,b)
    reverse = new
    for a,b in reversed(pairs):
        reverse = g.unique(reverse,b,a)
    assert old == reverse
    assert new.count('resident=() oamprep=() hudprep=() :=$4015,3 :=$4003,0 first=()') == 1
    return new


def code(p, a, n):
    i=a-g.BASE
    assert i>=0
    return p['data'][i:i+n]


def jsr(a):
    return b'\x20'+a.to_bytes(2,'little')


def anchor(p, start, old):
    """Find the one exact byte string within the known procedure near its entry."""
    window=code(p,start,120)
    assert old in window, (hex(start),old.hex(),window.hex())
    return start+window.index(old)


def boundaries(p, e, candidate):
    # Verify the actual generated opcodes: read storage low plane, mask, store
    # and re-read EL, branch on true over false JMP, JSR HUD once then publish.
    endstage=anchor(p,e['stage'],jsr(e['oamprep']))+3
    afterstage=anchor(p,e['tick'],jsr(e['stage']))+3
    gate = b''
    if candidate:
        el=p['labs']['rt_regs']+8
        target=afterstage+17
        gate=bytes([0xad,0x18,3,0x29,52,0x85,el,0xa5,el,0xd0,3,0x4c])+target.to_bytes(2,'little')+jsr(e['hudprep'])
    assert code(p,endstage,1 if candidate else 4)==(b'\x60' if candidate else jsr(e['hudprep'])+b'\x60')
    assert code(p,afterstage,len(gate))==gate, (code(p,afterstage,len(gate)).hex(),gate.hex())
    nxt=code(p,afterstage+len(gate),3)
    assert nxt==jsr(e['publish']) or ('delay' in e and nxt==jsr(e['delay']))
    probe=anchor(p,e['probe'],jsr(e['stage']))+3 if 'probe' in e else None
    if probe and candidate:
        assert code(p,probe,3)==jsr(e['hudprep'])
    return endstage,afterstage,probe


def build(folder,cli,candidate):
    from json import loads
    ref=loads((PERF/'oam-split/evidence/comparison.json').read_text())['products'][1]
    prods={mode:g.build(folder/mode,cli,source(mode,candidate)) for mode in MODES}
    marked,tokens=c.marked(source('play',candidate))
    mapped=g.build(folder/'map-only',cli,marked)
    c.OPS[0x50]=(2,'BVC')
    sites=c.mapping(prods['play'],mapped,tokens)  # full strip/relocation check
    prods['map-only']=mapped
    if not candidate:
        assert all(prods[k]['info']==v for k,v in ref.items())
    entries={k:g.directory(p) for k,p in prods.items() if k not in ('play','map-only')}
    entries['play']={k:a for k,a in entries['metadata'].items() if k not in ('delay','probe')}
    e=entries['play']; end=e['idle']+10-g.BASE
    assert prods['play']['data'][end-10:end]==bytes.fromhex('ad1006aa2902f0f88a60')
    assert all(prods[k]['data'][:end]==prods['play']['data'][:end] for k in ('metadata','fixture','peak'))
    for k in ('peak','fixture'):
        assert entries[k]==entries['metadata']
    # collision moves delay into the common code, so get its own directory.
    for k in MODES:
        boundaries(prods[k],entries[k],candidate)
    return prods,entries,sites


def equivalent(a,b,ea,eb):
    """Inverse-relocate every unchanged instruction, including the driver.
    Static data and unoccupied bytes may not change. No generic byte diff."""
    st,tk,pr=boundaries(a,ea,False)
    s2,t2,p2=boundaries(b,eb,True)
    # Intervals are indexed in each arena. The new conditional and the two
    # moved JSRs were checked separately against their linked entry points.
    edits=[(st,3,s2,0),(tk,0,t2,17)]
    if pr is not None:
        edits.append((pr,0,p2,3))
    edits.sort()
    end=g.BASE+len(a['data']); end2=g.BASE+len(b['data'])
    edits.append((end,0,end2,0))
    pairs={}; l=r=g.BASE
    for x,n,y,m in edits:
        assert x-l==y-r
        pairs.update({i:r+i-l for i in range(l,x)})
        l=x+n;r=y+m
    assert l==end and r==end2
    # All program bytes preceding the changed stage call, including all
    # static columns, are at identical addresses. Internal callers could
    # need relocation only for a forward reference, prohibited by binding.
    assert a['data'][:st-g.BASE]==b['data'][:s2-g.BASE]
    at=st+3; relocated=0
    while at<end:
        to=pairs[at]; op=code(a,at,1)[0]; n=c.width(op)
        old,new=code(a,at,n),code(b,to,n)
        assert pairs[at+n-1]==to+n-1 and old[0]==new[0]
        if op in (0x20,0x4c):
            before=int.from_bytes(old[1:],'little')
            # A jump targeting the following instruction across an insertion
            # would skip the gate. The compiler emits no such edge here.
            assert new[1:]==pairs.get(before,before).to_bytes(2,'little')
            relocated+=old!=new
        elif op in (0x10,0x30,0x50,0x70,0x90,0xb0,0xd0,0xf0):
            dst=at+2+int.from_bytes(old[1:],'little',signed=True)
            assert to+2+int.from_bytes(new[1:],'little',signed=True)==pairs[dst]
        else:
            assert old==new,(hex(at),old,new)
        at+=n
    # Outside generated bytes only the driver's relocated start operand
    # may differ. Compare padding, headers, runtime, vectors and CHR too.
    aa=a['rom'].read_bytes();bb=b['rom'].read_bytes()
    hdr=16; idx=lambda v:hdr+v-0x8000
    off=idx(a['labs']['nes_driver_operand'])
    driver=int.from_bytes(aa[off:off+2],'little')
    assert bb[off:off+2]==pairs[driver].to_bytes(2,'little')
    assert aa[:off]==bb[:off] and aa[off+2:idx(g.BASE)]==bb[off+2:idx(g.BASE)]
    assert all(x==255 for x in aa[idx(end):idx(0xfffa)]+bb[idx(end2):idx(0xfffa)])
    assert aa[idx(0xfffa):]==bb[idx(0xfffa):] and a['info']['segments']==b['info']['segments']
    return dict(relocated_existing_jumps=relocated,arena_delta=end2-end,
                removed_stage_call=st,gate=t2,moved_probe=p2)
