"""Compare linked instruction windows, then reconcile the complete remaining trace."""
import json
from run_choose import prev

def geometry(n,v):
    a=json.loads((n/'addresses.json').read_text())
    m=prev.labels(n/'cross.lbl')
    im=(n/'game.nes').read_bytes()[16:32784]
    part=lambda pc,l:im[pc-0x8000:pc-0x8000+l]
    word=lambda x:x.to_bytes(2,'little')
    jsr=lambda p:b'\x20'+word(p)
    reg=lambda c:m['rt_regs']+2*(ord(c)-65)
    def pop(c):return bytes([0xa2,ord(c)-65])+jsr(m['rt_store_reg'])
    def copy(s,d,high=0):return bytes([0xa5,reg(s)+high,0x85,reg(d)+high])
    def zero_high(c):return bytes([0xa9,0,0x85,reg(c)+1])
    start=a['entries']['step']; data=part(start,a['stops']['step']-start)
    call=jsr(a['entries']['choose']);assert data.count(call)==1
    pc=start+data.index(call); e=a['entries']['choose'];end=a['stops']['choose']
    if v=='A':
        args=b''.join(bytes([0xa5,reg(c),0xa2,0])+jsr(m['rt_push']) for c in 'ABCIJ')
        entry=b''.join(pop(c) for c in 'JIDYX')
        result=bytes([0xa5,reg('N'),0xa6,reg('N')+1])+jsr(m['rt_push'])
        sites=[('step','step-input',pc-len(args),args),('choose','choose-entry',e,entry),
               ('choose','choose-result',end-1-len(result),result),('step','step-result',pc+3,pop('E'))]
    else:
        args=b''.join(copy(s,d) for s,d in zip('ABC','XYD'))+b''.join(zero_high(c) for c in 'XYD')
        result=bytes([0xa5,reg('N'),0xa6,reg('N')+1,0x85,reg('E'),0x86,reg('E')+1])
        sites=[('step','step-input',pc-len(args),args),('step','step-result',pc+3,result)]
    assert part(end-1,1)==b'\x60'
    w={};rows=[]
    for owner,tag,p,b in sites:
        assert part(p,len(b))==b,(owner,tag,part(p,len(b)).hex(),b.hex(),hex(p))
        assert not any(q in w for q in range(p,p+len(b)))
        w.update(dict.fromkeys(range(p,p+len(b)),tag))
        rows.append((v,n.name,owner,tag,f'{p:04x}',len(b),b.hex()))
    assert pc not in w and end-1 not in w
    assert part(a['nmi'],14)==bytes.fromhex('488a48984820')+word(a['entries']['notify'])+bytes.fromhex('68a868aa6840')
    assert a['nmi']+13==a['rti'] and part(a['entries']['notify'],6)==bytes.fromhex('a9018d100660')
    return a,w,rows,{pc:'choose'}
