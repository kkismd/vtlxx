"""Independent native input/outputs; the official binary assembles the actual image."""
import os,re,shutil,subprocess

def native(cli,out,source,code,expected,env=None):
    file=out/'input.vtl'; file.write_text(source)
    p=subprocess.run([cli,file,'--seed','1234','--cycle-limit','200000000'],capture_output=True,env=env)
    assert (p.returncode,p.stdout.decode())==(code,expected),(source[:300],p.returncode,p.stdout,p.stderr)
    return p.stderr.decode().strip()

def report(cli,out,candidate):
    r=[]
    log=lambda n,s,code,w:r.append(f'{n}: status {code}, output {w!r}, '+native(cli,out,s,code,w))
    legacy='&=p,8 [ A=$56 ] A=$1234 p=() ?=A'
    log('old whole store',legacy,130 if candidate else 0,'' if candidate else '86')
    log('ordinary16/pop','~=42 A=$1234 AL=($0100+3)*3 ~=258 AH=~ ?=A ?="," ?=~',0,'521,42')
    if not candidate: return r
    s=('&=lo,8 [ AL=$56 ] &=hi,8 [ AH=$AB ] &=wrap,8 [ AL=255 AL=AL+1 ] '
       'A=$1234 B=$4321 ~=42,99 lo=() ?=A ?="," hi=() ?=A ?="," wrap=() ?=A '
       '?="," ?=B ?="," ?=~ ?="," ?=~')
    log('copy/halves/overflow',s,0,'4694,-21674,-21760,17185,99,42')
    s=('&=p,8 [ ZH=AL ZL=~+BH AH=ZL BL=3|4&1 CL=AL-BL^7 ] '
       'A=$1234 B=$2510 C=$1100 Y=$1357 Z=$1234 ~=99 p=() '
       '?=Z ?="," ?=A ?="," ?=B ?="," ?=C ?="," ?=Y ?="," ?=~')
    log('edge/other cell/tilde/left-assoc',s,0,'13401,22836,9473,4404,4951,99')
    s=('.SRC:=$F000 .DST:=$F100 :=.SRC+1,$AC :=.SRC+2,3 :=.DST,7 :=.DST+2,99 '
       'B=$1201 J=$4302 A=$5A42 &=p,8 [ :=(.DST,JL),:(.SRC,BL)+:(.SRC) '
       'AH=~ AL=:(.SRC,JL) *=$F001,$80,1 ZL=~ :=$F006,~ ] '
       ':=.SRC,5 p=() ?=AH ?="," ?=AL ?="," ?=:(.DST) ?="," ?=:(.DST+2) '
       '?="," ?=ZL ?="," ?=:($F006)')
    log('fixed/indexed/wait raw',s,0,'177,3,7,177,172,172')
    for name,body in [('bare','Z=1'),('selector','AX=2'),('disjoint','A H=2'),
                      ('unseeded','BL=~'),('indexed after seed','AL=1+:($F000,BL)'),
                      ('indexed high','AL=:($F000,BH)')]:
        log('reject '+name,'?=42 &=ok,8 [ ZL=1 ] &=bad,8 [ '+body+' ]',130,'')
    return r

def capture(out):
    exe=shutil.which('ld65'); b=out/'bin'; b.mkdir()
    w=b/'ld65'
    w.write_text('#!/usr/bin/env python3\nimport subprocess,sys\n'
                 +f'sys.exit(subprocess.call([{exe!r},*sys.argv[1:],"-m",{str(out/"raw.map")!r},'
                  f'"-Ln",{str(out/"raw.lbl")!r}]))\n')
    w.chmod(0o755)
    return dict(os.environ,PATH=str(b)+':'+os.environ['PATH'])

def labels(path):
    return {n:int(a,16) for a,n in re.findall(r'^al (\w+) \.(\S+)$',path.read_text(),re.M)}

def listing(cli,out,candidate):
    # First chunk (empty) ends in RTS. Peek the actual generated 1st owner's RAM.
    native(cli,out,'?=7',0,'7',env=capture(out))
    m=labels(out/'raw.lbl'); regs=m['rt_regs']; start=m['cc_arena']
    dst='AL' if candidate else 'A'
    store=[0x85,regs] if candidate else [0x85,regs,0xa2,0,0x86,regs+1]
    want=[0x60,0xa9,0x56,*store,0x60]
    s=f'&=p,8 [ {dst}=$56 ] p=() '+' ?="," '.join(f'?=:({start+i})' for i in range(len(want)))
    expected=','.join(map(str,want))
    native(cli,out,s,0,expected)
    return f'raw linked arena 0x{start:04x} bytes '+bytes(want).hex(' ')+' ; preceding RTS | LDA #$56 | STORE | RTS'

