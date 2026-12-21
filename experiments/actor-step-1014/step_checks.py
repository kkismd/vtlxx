"""Private post-execution observation; never linked into a measurement ROM."""
import hashlib
import re
from run_step import game
from tile_checks import snapshot,MAP
from probes_const import CELLS,PREFIX,INIT,invoke,frame,raw16

STEPS=[
 ('center',(20,20,1,0,36,36,0),(21,20,1,15,1)),
 ('segment',(24,20,1,12,36,36,0),(25,20,1,11,1)),
 ('reverse',(25,20,1,11,36,36,1),(24,20,3,4,1)),
 ('old-wall',(4,4,3,0,4,4,0),(4,4,3,0,0)),
 ('isolated',(20,20,1,0,36,36,1),(20,20,1,0,0))]
def isolated(src):
    pat=r'(\.MAZE := \[)([^\]]+)(\])'
    def change(m):
        vals=list(map(int,m[2].split()))
        rows=MAP.read_text().splitlines()
        assert vals==[int(bit) for row in rows for bit in row]
        assert all(vals[i]==1 for i in (17,18,33))
        vals[18]=vals[33]=0
        assert not any(vals[i] for i in (1,18,33,16))
        return m[1]+'\n'+'\n'.join('    '+' '.join(map(str,vals[i:i+16])) for i in range(0,224,16))+'\n  '+m[3]
    s,n=re.subn(pat,change,src);assert n==1
    return s
def splitval(values):
    return bytes(x&255 for x in values)+bytes(x>>8 for x in values)

def probe(d,v):
    img=snapshot(d);src=game(v).split('.SCORE :=')[0]
    result=[]
    def check(label,p,body,store,action,want,overrides=None,flags=''):
        # Mark all storage, incl inactive slots; initialize before live prefix.
        init=INIT+' '+' '.join(f'@={k},${x:04X}' for k,x in enumerate(store))
        if overrides:
            init+=' '+' '.join(f'{k}=${x:04X}' for k,x in overrides.items())
        prefix=PREFIX[:p]
        rc,b=invoke(img,frame(body+'\n'+init+'\n'+('~='+','.join(map(str,prefix))+'\n' if p else '')+action))
        assert rc==0 and len(b)==597,(v,label,p,rc,len(b),b[:30])
        assert b[0]==p and b[1:1+2*p]==raw16(prefix),(v,label,p,b[:33])
        fields,expected=want
        for k,x in fields.items():
            i=33+2*(ord(k)-65)
            assert int.from_bytes(b[i:i+2],'little')==x,(v,label,p,k,b[i:i+2].hex(),hex(x))
        assert b[85:]==splitval(expected),(v,label,p,'storage')
        result.append([v,label,p,' '.join(f'{x:04x}' for x in prefix),flags,''.join(sorted(fields)),
                       ' '.join(f'{k}={x:04x}' for k,x in sorted(fields.items())),
                       hashlib.sha256(b[85:]).hexdigest()])
    original=[(i*59&255)+256*((i*133+9)&255) for i in range(256)]
    base=dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ',CELLS))
    for label,args,out in STEPS:
        body=isolated(src) if label=='isolated' else src
        x,y,di,h,i,j,g=args
        # In the old internal ABI these pops belong to the standalone caller.
        if v=='A': action='step='+','.join(map(str,args))+' G=~ H=~ C=~ B=~ A=~'
        else:action=' '.join(f'{k}={n}' for k,n in zip('ABCHIJG',args))+' step=()'
        scratch='EFPQ' if h else 'DEFXYIJNOMRPQWVT'
        want={k:a for k,a in base.items() if k not in scratch}
        want.update(zip('ABCHG',out));want.update(I=i,J=j)
        for p in (0,3,8):check(label,p,body,original,action,(want,original),flags='old-caller-pops' if v=='A' else 'shared')
    cases=[
      # label, K low, rem, goal, active targets, expected (x,y,dir,rem,moved)
      ('actor-segment',2,12,(36,36),False,(25,20,1,11,1)),
      ('actor-center',2,0,(36,36),False,(21,20,1,15,1)),
      ('actor-block',2,0,(36,36),False,(20,20,1,0,0)),
      ('ally-no-target',1,0,(36,36),False,None),
      ('ally-target',1,0,(228,196),True,(21,20,1,15,1))]
    for label,k,h,(i,j),active,out in cases:
        x,y=(24,20) if h else (20,20)
        store=original.copy()
        store[1]=i+256*j
        for idx in (10,11,12):store[idx]&=255
        if active:store[3]=i+256*j;store[10]|=256
        store[k+1]=x+256*y;store[k+8]=0x101;store[k+15]=0xAB00+h
        # K high deliberately nonzero, valid KL. Non-center actor does not set a goal.
        wanted=store.copy();wk=0x9a00+k
        corrupted={'K':wk}
        if out:
            a,b,c,r,g=out
            if g:
                wanted[k+1]=a+256*b;wanted[k+8]=(store[k+8]&0xff00)+c
                wanted[k+15]=(store[k+15]&0xff00)+r
            scratch='GHIJABCWEFPQ' if h else 'GHIJABCWDEFPMQRXNYOVT'
            if active:scratch+='LUS'
            fields={n:z for n,z in base.items() if n not in scratch}
            fields.update(zip('ABCHG',out));fields.update(I=0 if h else i,J=0 if h else j)
        else:
            # Full early-return scratch oracle; no high clears and no step.
            fields=base.copy()
            for n,low in zip('ABCHIJ',(x,y,1,0,0,0)):fields[n]=(base[n]&0xff00)+low
            fields.update(L=5,U=512,E=7,W=12)
        fields['K']=wk
        body=isolated(src) if label=='actor-block' else src
        for p in (0,3,8):check(label,p,body,store,'actor=()',(fields,wanted),corrupted)
        if active and v=='B':
            # Test-only early exit at *entry*, before step can overwrite inputs.
            # Last nearest distance 384 ensures G held a nonzero high byte.
            # Result G=0 suppresses actor publication; no measurement uses this path.
            body=body.replace('&=step [','&=step [ #=() ',1)
            check('actor-entry',3,body,store,'actor=()',(
                dict(zip('ABCHIJGK',(x,y,1,0,i,j,0,wk))),store),corrupted)
    if v=='B':
        # First four choose arguments occupy the remaining slots. The real
        # fifth push is still bounded (status 2); this is *not* old ABI overflow.
        prefix=PREFIX[:12]
        action='A=20 B=20 C=1 H=0 I=36 J=36 G=0 ~='+','.join(map(str,prefix))+' step=()'
        rc,b=invoke(img,frame(src+'\n'+action))
        live=prefix+[20,20,1,36]
        assert rc==2 and b[0]==16 and b[1:33]==raw16(live) and b[85:]==bytes(512)
        result.append([v,'choose-real-overflow',12,' '.join(f'{x:04x}' for x in prefix),
                       'status=2;16 live;4 args pushed','','',hashlib.sha256(b[85:]).hexdigest()])
    return result
