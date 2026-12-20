"""Use published #973 sources/expectations without editing the frozen fixture."""
from hashlib import sha256
from unittest.mock import patch
import cases as read_cases
from native import native

def checks(cli, out, new):
    rows=[]
    def check(label, src, status, want):
        err=native(cli,out,src,status,want)
        rows.append(f'{label}\t{sha256(src.encode()).hexdigest()}\t{status}\t{want!r}\t{err}')
    # Enumerate unchanged #973 candidate oracle inputs without reimplementing
    # their expectations. Only the old stack write is deliberately incompatible.
    calls=[]
    with patch.object(read_cases,'native',lambda c,d,s,code,w: calls.append((s,code,w)) or ''):
        names=read_cases.checks(cli,out,True)
    assert len(calls)==len(names)==70
    for name,(s,code,w) in zip(names,calls):
        n=name.split('\t')[0]
        if new and n=='old/write/stack':code,w=130,''
        check('973/'+n,s,code,w)
    vals=list(range(1800,1816))
    stack=' ~='+','.join(map(str,vals))+' '
    drain=' '+' $=44 '.join(['?=~']*16)+' $=44 '
    pre=','.join(map(str,vals[::-1]))+','
    # full words and both neighbors; literal expectations independent of readback.
    base=('.LAST:=255 .VALUE:=$AB A=$5634 B=$FF00 Z=$C36D '
          '@=254,$4567 @=255,$BEEF @=0,$1234 @=1,$2789 ')
    watch=' $=44 '.join('?='+x for x in ('@(254)','@(255)','@(0)','@(1)','A','B','Z'))
    def signed(x):return str(x if x<32768 else x-65536)
    forms=[('@L=0,$56',0xbeef,0x1256),('@H=.LAST,.VALUE',0xabef,0x1234),
           ('@L=.LAST,AH',0xbe56,0x1234),('@H=BL,AL',0xbeef,0x3434),
           ('@H=BH,$41',0x41ef,0x1234),('@L=BH,BH',0xbeff,0x1234),
           ('@H=BH,BL',0x00ef,0x1234),('@L=0,$56 @H=0,$AB',0xbeef,0xab56)]
    for ctx in ('p','p,8'):
        fixed=ctx.endswith('8')
        def owner(body):return '&='+ctx+' [ '+body+' ] p=()'
        for body,last,zero in forms:
            good=new or not fixed
            check(ctx+'/'+body,base+(stack if new else '')+owner(body)+(drain if new else ' ')+watch,
                  0 if good else 130, ((pre if new else '')+','.join(map(signed,
                  [0x4567,last,zero,0x2789,0x5634,0xff00,0xc36d]))) if good else '')
        if not new:continue
        first='?=42 .NEG:=-1 .BIG:=256 .DATA:=[1] '
        for bad in ('A','B L','BL+1','(1)','()','~','.DATA','.MISS','',':($F000)','@L(1)'):
            for b in (bad+',5','5,'+bad):
                check(ctx+'/invalid '+b,first+owner('@H='+b),130,'')
        for bad in ('256','-1','$FFFF','.NEG','.BIG'):
            for b in (bad+',5','5,'+bad):
                check(ctx+'/range '+b,first+owner('@L='+b),131,'')
        for b in ('()','~+1','1,2,3','1','1,,2','1,AL,'):
            check(ctx+'/shape '+b,first+owner('@L='+b),130,'')
    if not new:
        check('old/full-stack is not equivalent',base+stack+'@L=0,$56 ?=42',2,'')
    if new:
        for before in ('','~=9 '):
            check('fixed/work '+before,base+'&=p,8 [ '+before+'@L=BL,AH ZH=~ :=$F020,~ ] p=() '
                  '?=Z $=44 ?=:($F020) $=44 ?=@(0)',0,'22125,86,4694')
    return rows

