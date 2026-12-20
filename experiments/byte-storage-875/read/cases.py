"""Independent native expectations; these precede compilation of the inputs."""
from native import native
from hashlib import sha256

def checks(cli,d,new):
    rows=[]
    def check(label,src,status,want):
        err=native(cli,d,src,status,want)
        rows.append(f'{label}\t{sha256(src.encode()).hexdigest()}\t{status}\t{want!r}\t{err}')
    def owner(body,fixed): return '&=p,8 [ '+body+' ] p=()' if fixed else body
    setup='@=0,$12A6 @=255,$FF39 A=$FF55 B=$00FF C=$54EF I=$2345 W=$3AFF Z=$331B '
    # Check all sixteen distinct stack Cells before any observation requiring a push.
    vals=list(range(1800,1816))
    fill=' ~='+','.join(map(str,vals))+' '
    drain=' '+' $=44 '.join(['?=~']*16)+' $=44 '
    prefix=','.join(map(str,vals[::-1]))+','
    watch=' ?=A $=44 ?=B $=44 ?=C $=44 ?=I $=44 ?=W $=44 ?=Z $=44 ?=@(0) $=44 ?=@(255)'
    # Same source old/new for the actual S2 read; old 16bit read and write controls.
    check('S2 IL=@L(WL)',setup+'IL=@L(WL) ?=I',0 if new else 130,'9017' if new else '')
    check('old/width/mask/whole',
          setup+'I=@L(BL) ?=I $=44 I=@H(BL)+256 ?=I $=44 ?=@(256) $=44 ?=@H(0-1) $=44 ?=@L(256)',
          0,'57,511,4774,255,166')
    check('old/write/stack',setup+'~=71,255,$AC @L=() ~=0,$27 @H=~+1 ?=@(255) $=44 ?=@(0) $=44 ?=~',
          0,'-84,10406,71')
    check('equivalent16',setup+'~=192 A=(A&$FF00)|@L(BL)'+watch+' $=44 ?=~',0,
          '-199,255,21743,9029,15103,13083,4774,-199,192')
    for fixed in (False,True):
        for body,dst in [('AL=@L(0)',-90),('AH=@H(.LAST)+1',85)]:
            check(('fixed' if fixed else 'ordinary')+'/acceptance '+body,
                  '.LAST:=255 '+setup+owner(body,fixed)+' ?=A',0 if new else 130,str(dst) if new else '')
    if not new: return rows
    for fixed in (False,True):
        label='fixed' if fixed else 'ordinary'
        for body,a,b,i in [
            ('AH=@H(AH)+1',85,255,9029),
            ('AL=@L(BL)',-199,255,9029),
            ('AL=@L(BH)',-90,255,9029),
            ('BL=@H(BH)',-171,18,9029),
            ('AL=@L(0)',-90,255,9029),
            ('AL=@H(0)',-238,255,9029),
            ('AL=@L($FF)',-199,255,9029),
            ('AH=@H(.LAST)+1',85,255,9029),
            ('IL=@L(BL)+1-2&63|128^1',-171,255,0x23B9)]:
            check(label+'/'+body,'.LAST:=255 '+setup+fill+owner(body,fixed)+drain+watch,0,
                  prefix+f'{a},{b},21743,{i},15103,13083,4774,-199')
        for bad in ('@L(B)','@L()','@L(BL+1)','@H(BL','@L(BL),1','1+@L(BL)','@H(~)',
                    '@H((BH))','@H(B L)','@L(BL,CL)','~','1+@L(1)','@L(.LAST+1)','@L(.DATA)','@L(.MISSING)'):
            check(label+'/reject '+bad,'.LAST:=255 .DATA:=[1] ?=42 '+owner('AL='+bad,fixed),130,'')
        for bad in ('-1','256','$FFFF','.BIG','.NEG'):
            check(label+'/range '+bad,'.BIG:=256 .NEG:=-1 ?=42 '+owner('AL=@L('+bad+')',fixed),131,'')
    check('fixed/constant-working',setup+'&=p,8 [ ~=@L(255) ZH=~ ] p=() ?=Z',0,'14619')
    check('candidate/equivalent16 control',setup+'~=192 AL=@L(BL)'+watch+' $=44 ?=~',0,
          '-199,255,21743,9029,15103,13083,4774,-199,192')
    check('fixed/working/other-target',setup+'&=p,8 [ ~=@L(BH) ZH=~ :=($F000,BL),@L(BH) AH=~ ] p=() '
          '?=Z $=44 ?=A $=44 ?=:($F0FF)',0,'-23013,-22955,166')
    check('raw/ordinary+fixed-operand',':=$F020,3 :=$F021,254 B=1 AL=:($F020,BL)+:($F020) ?=AL',0,'1')
    return rows
