"""Executable instruction boundaries and per-invocation read-only timestamps."""
import json,os
from run_inline import prev
from tile_checks import MAP

# Opcodes in the actual generated owner instruction streams; unknown forms fail closed.
LEN={int(x,16):n for n,ops in [
    (1,'18 38 60 88 8a 98 9a a8 aa ba c8 ca e8 48 68 0a 2a 4a ea'),
    (2,'a9 a2 a0 85 86 84 a5 a6 a4 29 49 09 05 65 e5 69 e9 c9 c5 c0 e0 90 b0 d0 f0 10 30 50 70 c6 e6 45 25 b5 95'),
    (3,'20 4c ad ae ac 8d 8e 8c bd b9 9d 99 6d ed cd')] for x in ops.split()}

def geometry(n,v):
    a=json.loads((n/'addresses.json').read_text());image=(n/'game.nes').read_bytes()[16:32784]
    def part(p,k):return image[p-32768:p-32768+k]
    def word(n):return n.to_bytes(2,'little')
    def table(data):
        assert image.count(data)==1
        return word(32768+image.index(data))
    m=prev.labels(n/'cross.lbl');reg=lambda c:m['rt_regs']+2*(ord(c)-65)
    xcol=table(bytes(x//16 for x in range(256)))
    maze=table(bytes(int(c) for row in MAP.read_text().splitlines() for c in row))
    code=(bytes([0xa4,reg('W'),0xb9])+xcol+bytes([0x85,reg('T'),0xa5,reg('V'),0x29,240,0x05,reg('T'),0x85,reg('T'),
        0xa4,reg('T'),0xc0,224,0x90,3,0x4c])+word(m['rt_static_bounds'])+b'\xb9'+maze+bytes([0x85,reg('T'),0xa9,0,0x85,reg('T')+1]))
    t=a['entries']['tile'];o=a['entries']['option'];ts=a['stops']['tile']
    assert ts-t==len(code)+1 and part(t,ts-t)==code+b'\x60'
    dest=b'\x20'+word(t)
    sites={}; counts={}; blocks={}; pieces=[];key={}
    for owner,start in a['entries'].items():
        p=start;idx=0
        while p<a['stops'][owner]:
            b=part(p,LEN[part(p,1)[0]])
            blocks[p]=b;key[p]=(owner,idx);idx+=1
            if b==dest:
                counts[owner]=1+counts.get(owner,0)
                sites[p]=f'{owner}-{counts[owner]}'
            p+=len(b)
        assert p==a['stops'][owner]
    want={'move':8,'fire':1,'advance':1}
    if v=='A':want['option']=1
    assert counts==want
    front=dest if v=='A' else code
    assert part(o,len(front)+2)==front+bytes([0xa5,reg('T')])
    def row(owner,label,p,b):pieces.append([v,n.name,owner,label,f'{p:04x}',len(b),b.hex()])
    row('tile','standalone-body',t,code);row('tile','return',ts-1,b'\x60')
    for p,label in sites.items():row(key[p][0],label,p,dest)
    if v=='B':row('option','inline',o,code)
    assert part(a['nmi'],14)==bytes.fromhex('488a48984820')+word(a['entries']['notify'])+bytes.fromhex('68a868aa6840')
    assert a['nmi']+13==a['rti'] and part(a['entries']['notify'],6)==bytes.fromhex('a9018d100660')
    return a,blocks,key,sites,pieces

def observe(n,v,a,sites):
    """Attribute the called body's *actual* cycles (including indexed page crossing) to its caller."""
    o=a['entries']['option'];t=a['entries']['tile'];r=a['stops']['tile']-1
    lua=["local who,startAt,entered,returnAt=nil,nil,nil,nil",
         """local function closeCall()
 if not who then return end
 local stopAt=net()
 emu.log(('TILEWINDOW %d %s %d %d %d'):format(turn,who,entered-startAt,returnAt-entered,stopAt-returnAt))
 who=nil
end"""]
    def at(p,body):lua.append(f'at({p},function() if active and not taken then {body} end end)')
    for p,name in sites.items():
        at(p,f'assert(not who);who="{name}";startAt=net()')
        at(p+3,'closeCall()')
    at(t,'assert(who);entered=net()');at(r,'assert(who);returnAt=net()')
    if v=='B':
        at(o,'assert(not who);who="option-1";startAt=net();entered=startAt')
        at(o+r-t,'returnAt=net();closeCall()')
    script=n/'per-call.lua'; script.write_text((n/'observed.lua').read_text()+'\n'+'\n'.join(lua)+'\n')
    logs=prev.nesrun.run(os.environ['MESEN_AGENT'],n/'game.nes',script,90,marker='VTLXX_MAZE_GAME_COMPLETE',timeout=60)
    lines=next(e['text'] for e in map(json.loads,(logs/'stdout.jsonl').read_text().splitlines()) if e['event']=='lua_log').splitlines()
    exact=lambda ls:[x for x in ls if x.startswith('EXACT ')]
    assert exact(lines)==exact((n/'observed.txt').read_text().splitlines())
    seen=[]
    for line in lines:
        if not line.startswith('TILEWINDOW '):continue
        _,u,who,jsr,body,rts=line.split()
        assert int(jsr)==int(rts)==(0 if v=='B' and who=='option-1' else 6)
        seen.append((int(u),who,int(jsr),int(body),int(rts)))
    return seen
