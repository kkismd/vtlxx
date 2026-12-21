"""Identify disjoint transfer/decision windows in the actual target image."""
import json, re
from run_result import prev
from tile_checks import MAP

def geometry(n,v):
    a=json.loads((n/'addresses.json').read_text())
    m=prev.labels(n/'cross.lbl');image=(n/'game.nes').read_bytes()[16:32784]
    part=lambda p,k:image[p-0x8000:p-0x8000+k]
    word=lambda x:x.to_bytes(2,'little')
    jsr=lambda p:b'\x20'+word(p)
    reg=lambda c:m['rt_regs']+2*(ord(c)-65)
    sites={}; rows=[]; calls={}
    def mark(owner,tag,p,expected):
        assert expected and part(p,len(expected))==expected,(v,n.name,owner,tag,hex(p))
        for q in range(p,p+len(expected)):
            assert q not in sites
            sites[q]=tag
        rows.append((v,n.name,owner,tag,f'{p:04x}',len(expected),expected.hex()))
    start=a['entries']['tile'];end=a['stops']['tile'];body=part(start,end-start)
    assert body[-1:]==b'\x60'
    if v=='B':
        xcol=bytes(x//16 for x in range(256));maze=bytes(int(c) for row in MAP.read_text().splitlines() for c in row)
        def table(payload):
            assert image.count(payload)==1
            return word(0x8000+image.index(payload))
        expect=(bytes([0xa4,reg('W'),0xb9])+table(xcol)+bytes([0x85,reg('T'),0xa5,reg('V'),0x29,240,0x05,reg('T'),0x85,reg('T'),
                0xa4,reg('T'),0xc0,224,0x90,3,0x4c])+word(m['rt_static_bounds'])+b'\xb9'+table(maze)+
                bytes([0x85,reg('T'),0xa9,0,0x85,reg('T')+1]))
        assert body[:-1]==expect
    else:
        assert body.count(jsr(m['rt_push']))==2 and jsr(m['rt_store_reg']) in body
    mark('tile','tile-body',start,body[:-1]) # real caller JSR / callee RTS outside
    def pop(c):return bytes([0xa2,ord(c)-65])+jsr(m['rt_store_reg'])
    for owner,num in [('move',8),('option',1),('fire',1),('advance',1)]:
        off=a['entries'][owner]; data=part(off,a['stops'][owner]-off)
        matches=list(re.finditer(re.escape(jsr(start)),data));assert len(matches)==num
        for i,mt in enumerate(matches):
            pc=off+mt.start();calls[pc]=owner
            if owner=='move' and i%2==1: continue  # obtain S at shared join, not here
            if owner in ('move','option'):
                code=jsr(m['rt_pop_condition']) if v=='A' else bytes([0xa5,reg('T')])
            else:
                code=pop('G') if v=='A' else bytes([0xa5,reg('T'),0x85,reg('G'),0xa9,0,0x85,reg('G')+1])
            mark(owner,'consume-'+owner,pc+3,code)
        if owner=='move':
            code=pop('S') if v=='A' else bytes([0xa5,reg('T'),0xa6,reg('T')+1,0x85,reg('S'),0x86,reg('S')+1])
            assert data.count(code)==1
            p=off+data.index(code)
            assert part(p+len(code),4)==bytes([0xa5,reg('S'),0xd0,3])
            mark(owner,'join-S',p,code)
    assert part(a['nmi'],14)==bytes.fromhex('488a48984820')+word(a['entries']['notify'])+bytes.fromhex('68a868aa6840')
    assert a['nmi']+13==a['rti'] and part(a['entries']['notify'],6)==bytes.fromhex('a9018d100660')
    return a,sites,rows,calls
