"""Reuse the #1040 full-state map probes; add direct option at stack capacity."""
from unittest.mock import patch
from run_inline import game
import result_checks as prior
from tile_checks import snapshot
from probes_const import CELLS,INIT,PREFIX,raw16,invoke,frame
import hashlib

def probe(d,v):
    with patch.object(prior,'game',lambda _:game(v)):
        rows=[(v,*r[1:]) for r in prior.probe(d,'B')]
    img=snapshot(d);s=game(v);unit=s[:s.index('\n  ]',s.index('  &=option ['))+4]
    letters='ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    vals=[(i*23&255)+256*((i*37+91)&255) for i in range(256)]
    backing=bytes(i&255 for i in vals)+bytes(i>>8 for i in vals)
    init=INIT+' '+' '.join(f'@={i},${n:04X}' for i,n in enumerate(vals))
    for label,x,y,m,rev,r,n,o in [
            ('wall',0,0,0,1,1,3,3),('better',20,20,0,1,1,2,2),
            ('tie',20,20,2,1,1,0,3),('fallback',20,20,0,1,0,4,0),
            ('reverse-wins',20,20,1,1,1,4,0),('reverse-loses',20,20,1,1,1,3,2)]:
        flag=prior.tile(x,y);score=(1 if m==rev else 2+r) if flag else r
        updated=flag and score>o
        c=dict(zip(letters,CELLS));c.update(W=x,V=y,T=flag,M=m,D=rev,R=score,N=m if updated else n,O=score if updated else o)
        action=f'W={x} V={y} M={m} D={rev} R={r} N={n} O={o} option=()'
        pre='~='+','.join(map(str,PREFIX));status,obs=invoke(img,frame(unit+'\n'+init+'\n'+pre+'\n'+action))
        assert status==0 and obs==bytes([16])+raw16(PREFIX)+raw16([c[k] for k in letters])+backing,(v,label)
        rows.append((v,'option-full-'+label,16,status,','.join(map(str,PREFIX)),letters,hashlib.sha256(backing).hexdigest()))
    return rows
