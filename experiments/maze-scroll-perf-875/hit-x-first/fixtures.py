"""Finite VTL driver invokes the same linked hit routine as the formal game."""
import sys
sys.dont_write_bytecode=True
from record_hits import HERE,source,g,env,run

# point X,Y; X,Y,alive for all three enemies; independent first-hit expectation.
# No direct writes by the emulator. The driver initializes real Cells/storage.
CASES=[
 ('bank',337,80,[(593,80,1),(100,80,1),(600,80,1)],7),
 ('negative-x',254,80,[(255,80,1),(500,80,1),(600,80,1)],7),
 ('exact',255,80,[(255,80,1),(500,80,1),(600,80,1)],2),
 ('borrow',256,80,[(255,80,1),(500,80,1),(600,80,1)],2),
 ('seven',262,87,[(255,80,1),(500,80,1),(600,80,1)],2),
 ('eight-x',263,80,[(255,80,1),(500,80,1),(600,80,1)],7),
 ('negative-y',255,79,[(255,80,1),(500,80,1),(600,80,1)],7),
 ('eight-y',255,88,[(255,80,1),(500,80,1),(600,80,1)],7),
 ('inactive-first',255,80,[(255,80,0),(255,80,1),(255,80,1)],3),
 ('last-only',255,80,[(255,80,0),(255,80,0),(255,80,1)],4),
 ('all-match',255,80,[(255,80,1),(255,80,1),(255,80,1)],2),
 ('all-inactive',255,80,[(255,80,0),(255,80,0),(255,80,0)],7),
]

def check(out,cli,p,e,h,new,mut=None):
    play=source('play',new)
    prefix,tail=play.rsplit('apuinit=() enable=() scene=()\n',1)
    assert tail.startswith('^=1\n') and tail.endswith('idle=()\n')
    if mut=='low-only':
        assert prefix.count('%=RH==0 [')>=3
        orig=(HERE/'hit.vtl').read_text()
        prefix=g.unique(prefix,orig,orig.replace('%=RH==0','%=RL<8'))
    if mut=='reverse':
        orig=(HERE/'hit.vtl').read_text()
        prefix=g.unique(prefix,orig,orig.replace('.ENEMY1','!.TMP').replace('.ENEMY3','.ENEMY1').replace('!.TMP','.ENEMY3'))
    driver=['F=$2541 K=$1832 D=$2001 N=$3502 ~=4660 ~=$ABCD']
    for name,x,y,enemies,want in CASES:
        oracle=next((i for i,(px,py,a) in enumerate(enemies,2) if a and 0<=x-px<8 and 0<=y-py<8),7)
        assert oracle==want
        for i,(px,py,a) in enumerate(enemies,2):
            driver.append(f'@={1+i},{px} @={48+i},{py} @={8+i},{256*a+1}')
        driver.append(f'X={x} Y={y} G=$AA77 hit=()')
    driver+=['idle=()']
    prod=g.build(out/'product',cli,prefix+'\n'.join(driver)+'\n')
    # All procedures stay at their normal addresses. A positive fixture must
    # exercise the exact linked machine-code bytes, not an isolated rewrite.
    end=e['idle']+10-g.BASE
    if mut is None: assert prod['data'][:end]==p['data'][:end]
    else:
        start=h['start']-g.BASE;stop=h['stop']-g.BASE
        assert prod['data'][:start]==p['data'][:start] and prod['data'][stop:end]==p['data'][stop:end]
        assert prod['data'][start:stop]!=p['data'][start:stop]
    L=g.layout(prod,{k:v for k,v in e.items() if k not in ('delay','probe')})
    P=dict(h,hi=p['labs']['rt_stack_hi'],lo=p['labs']['rt_stack_lo'])
    observer=(g.HERE/'observe.lua').read_text()
    setup=observer[observer.index('local M='):observer.index('local function clamp')]
    checks="""
local idx=0;local finished=false
pc(P.start,function()
 idx=idx+1;eq(reg('G'),0xAA77,'poison G');eq(rd(L.depth),2,'seed depth')
end)
for _,a in ipairs(P.rets) do pc(a,function()
 eq(reg('G'),expected[idx],'case '..names[idx]..' result')
end) end
pc(L.entry.idle,function()
 if finished then return end;finished=true
 eq(idx,#expected,'fixture calls');printHits();emu.log('HIT_FIXTURE_COMPLETE')
end)
"""
    lua=env(dict(L=L,P=P,expected=[k[-1] for k in CASES],names=[k[0] for k in CASES]))
    try:
        run(out/'run',prod,lua+setup+(HERE/'hit.lua').read_text()+checks,10,'HIT_FIXTURE_COMPLETE')
    except g.RunFailure as ex:
        if not mut or ex.kind!='verification': raise
        expected={'low-only':('got 2 expected 7','bank'),'reverse':('got 4 expected 3','inactive-first')}[mut]
        assert expected[0] in str(ex) and ('first full-width G' in str(ex) or 'case '+expected[1] in str(ex)),str(ex)[-500:]
        return dict(negative=mut,witness=expected[1],failure=expected[0])
    assert not mut,'incorrect implementation accepted'
    return dict(rom=prod['info']['rom_sha256'],cases={k[0]:k[-1] for k in CASES})

def callers(out,cli,p,e,h,new):
    """Hit right on fire, then on the first pixel of a subsequent advance."""
    prefix=source('play',new).rsplit('apuinit=() enable=() scene=()\n',1)[0]
    driver="""
@=1,16 @=48,16 @=8,257
@=3,20 @=50,20 @=10,257 @=4,20 @=51,20 @=11,257
F=$25FF K=0 J=0 U=1 fire=()
@=32,18 @=56,20 @=40,257 @=4,19
K=0 advance=() idle=()
"""
    prod=g.build(out/'product',cli,prefix+driver)
    end=e['idle']+10-g.BASE
    assert prod['data'][:end]==p['data'][:end]
    L=g.layout(prod,{k:v for k,v in e.items() if k not in ('delay','probe')})
    P=dict(h,hi=p['labs']['rt_stack_hi'],lo=p['labs']['rt_stack_lo'])
    template=(g.HERE/'observe.lua').read_text()
    setup=template[template.index('local M='):template.index('local function clamp')]
    checks="""
local complete=false
pc(P.advance-3,function()
 eq(stor(20),100,'fire score');eq(stor(24),5,'fire+impact event')
 eq(stor(10),1,'fire first enemy dead');eq(stor(11),257,'second enemy live')
 eq(reg('F'),0x25FF,'F after fire');eq(reg('K'),0,'K on first advance pixel')
end)
pc(L.entry.idle,function()
 if complete then return end;complete=true
 eq(stor(20),200,'advance score');eq(stor(24),5,'no extra event bits')
 eq(stor(11),1,'advance second enemy dead');eq(stor(40),1,'retire advanced shot')
 eq(stor(32),19,'first advance pixel only');eq(stor(56),20,'shot Y')
 eq(reg('F'),0x25FF,'F after advance');eq(reg('G'),3,'final full-width G')
 eq(coverage.fire_hit,1,'one immediate hit');eq(coverage.advance_hit,1,'one advanced hit')
 printHits();emu.log('HIT_CALLERS_COMPLETE')
end)
"""
    run(out/'run',prod,env(dict(L=L,P=P))+setup+(HERE/'hit.lua').read_text()+checks,10,'HIT_CALLERS_COMPLETE')
    return dict(rom=prod['info']['rom_sha256'],immediate_enemy=2,advanced_enemy=3,score=200,event=5)
