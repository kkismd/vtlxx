"""Expectations fixed independently of generated code (native official CLI)."""
from native import native


def checks(cli,out,variant):
    c=variant=='C1'
    rows=[]
    def check(name,source,status,want):
        err=native(cli,out,source,status,want)
        rows.append(f'{name}: status={status} output={want!r} {err}'.rstrip())
    # Drop values by printing with ?=~, not ?=A or literal delimiters while full.
    # The sentinel top is popped *before* the first push from a numeric read.
    vals=[291+i*257 for i in range(16)]
    fill=' ~='+','.join(map(str,vals))+' '
    drain=' '+' $=44 '.join(['?=~']*16)+' $=44 '
    prefix=','.join(map(str,reversed(vals)))+','
    for kind in (['ordinary','fixed'] if c else ['ordinary']):
        for n,(stmt,a,b,k,want) in enumerate([
            ('AL=1',0x1234,0x4001,0x6345,0x1201),
            ('AH=BL',0x1234,0x4042,0x6345,0x4234),
            ('AL=AL+1',0x12ff,0x4001,0x6345,0x1200),
            ('AL=BL+CL',0x1234,0x40fe,0x6303,0x1201),
            ('AL=AL&15',0x12f2,0x4031,0x6345,0x1202)]):
            setup=f'A={a} B={b} C={k} Y=2345 Z=4386 '
            body=stmt if kind=='ordinary' else '&=p,8 [ '+stmt+' ] p=()'
            observe=' ?=A $=44 ?=B $=44 ?=C $=44 ?=Y $=44 ?=Z'
            expected=f'{want},{b},{k},2345,4386'
            check(f'{kind}/{n}/empty',setup+body+observe,0,expected)
            if c:
                check(f'{kind}/{n}/empty-confirm',setup+body+observe+' ?=~',1,expected)
                check(f'{kind}/{n}/full',setup+fill+body+drain+observe,0,prefix+expected)
    # C0 evaluates or pops 16-bit operands; C1 commits to byte grammar.
    for rhs,old,err in [('256',0,131),('(AL+1)/2',2,130),('1,2',2,130),
                        ('A',4,130),('()',19,130),('~',19,130)]:
        s='?=42 A=4 ~=19 AL='+rhs+' $=44 ?=AL'
        check('legacy '+rhs,s,err if c else 0,'' if c else f'42,{old}')
    check('storage stack/group/half',
          '@=3,$1234 ~=71,3,$56 @L=() ~=3,170 @H=~+1 ?=@(3) $=44 ?=~ '
          '@L=3,(@L(3)+2)/2 $=44 ?=@L(3) $=44 ?=@H(3)',0,'-21674,71,44,171')
    check('ordinary read still overflows','?=42 '+fill+'B=AH',2,'42')
    if not c: return rows
    for label,stmt in [('tilde after fixed','&=p,8 [ AL=1 ] p=() AH=~'),
                       ('tilde after normal','AL=1 AH=~'),('indexed op','AL=1+:($0610,BL)'),
                       ('index high','AL=:($0610,BH)'),('mul','AL=1*2'),('rem','AL=3%2'),('div','AL=2/1'),
                       ('cmp','AL=1<2'),('call','&=p [ ~=42 ] AL=p()'),
                       ('bare','AL=B'),('group','AL=(BL)'),('missing equal','AL+2')]:
        check('reject '+label,'?=42 '+stmt,130,'')
    check('reject named range','?=42 .VAL:=256 AL=.VAL',131,'')
    check('normal control/explicit seed',
          '&=set [ ZH=BL ] &=noisy,8 [ ~=199 ] A=$1234 B=$0945 Y=$2345 Z=$1342 '
          '%=0 [ AL=7 ] %=1 [ AH=BL ] I=0 *=I<2 [ AL=AL+1 I=I+1 ] '
          'set=() noisy=() ZL=AL ?=A $=44 ?=Z $=44 ?=B $=44 ?=Y',0,'17718,17718,2373,9029')
    check('constant/left associate/fixed accumulator sharing',
          '.VAL:=5 &=p,8 [ AH=.VAL|2&3 ZH=~-1^1 ] A=$1234 Z=$4321 p=() '
          'AL=.VAL|2&3 ZL=AH-1^1 ?=A $=44 ?=Z',0,'771,771')
    return rows
