"""Independent templates, sentinel state, actual cursor boundaries and public CLI oracles."""
import os
import subprocess as sp
from pathlib import Path
from run_direct import HERE,PREV,prev,put
from probes_const import CELLS,PREFIX,INIT,raw16,frame,invoke,check,fixture,seq as oldseq
def template(m,dst,src,copy,b):
    zp=m['rt_regs']+2*dst
    if copy:
        sq=m['rt_regs']+2*src
        if b:return bytes([0xa5,sq,0xa6,sq+1,0x85,zp,0x86,zp+1])
        jsr=lambda n:b'\x20'+m[n].to_bytes(2,'little')
        return bytes([0xa5,sq,0xa6,sq+1])+jsr('rt_push')+bytes([0xa2,dst])+jsr('rt_store_reg')
    if b:return bytes([0xa9,src&255,0x85,zp,0xa9,src>>8,0x85,zp+1])
    return oldseq(m,dst,src,True)
def witness(d):
    q=d/'probes';q.mkdir(exist_ok=True)
    src=q/'hook.s'
    src.write_text('.export rt_test_probe\n.importzp rt_depth, rt_stack, rt_regs\n.import serial_out\n'
      '.segment "CODE"\nrt_test_probe:\n lda rt_depth\n jsr serial_out\n'
      '.repeat 32,I\n lda rt_stack+I\n jsr serial_out\n.endrepeat\n'
      '.repeat 52,I\n lda rt_regs+I\n jsr serial_out\n.endrepeat\n rts\n')
    so=q/'state.o'
    sp.run(['ca65','-t','sim6502','-D','RT_TEST_PROBE',d/'tree/crates/vtlxx/6502/runtime/state.s','-o',so],check=True)
    rest=[d/'sim'/f'correctness-{i}.o' if i!=9 else so for i in range(13)]
    return fixture(d,'hook',src,rest=rest)[0]
def checks(d,name):
    b=name=='direct'; img=d/'sim/correctness.prg';m=prev.labels(d/'sim/correctness.lbl')
    hook=witness(d);start=m['cc_arena']+1;rows=[]
    assert ('rt_const_store_guard' in m)==(not b)
    if b:assert all('rt_const_store_guard' not in f.read_text() for f in (d/'tree/crates/vtlxx/6502').rglob('*.s'))
    for stmt,dst,src,copy in [('A=$B23F',0,0xb23f,0),('Z=-32768',25,32768,0),('A=32767',0,32767,0),
        ('Z=.NUM',25,0xae31,0),('A=A',0,0,1),('A=Z',0,25,1),('Z=A',25,0,1),('Z=Z',25,25,1)]:
        decl='.NUM := $AE31\n' if '.NUM' in stmt else ''
        proc=decl+f'&=f [ {stmt} ] '
        code=template(m,dst,src,copy,b)+b'\x60'
        check(img,proc+' '.join(f'$=:({start+i})' for i in range(len(code))),code)
        expected=CELLS.copy();expected[dst]=CELLS[src] if copy else src
        for depth in (0,15,16):
            push=' ~='+','.join(map(str,PREFIX[:depth])) if depth else ''
            program=proc+INIT+push+' f=()'
            if depth==16 and not b:
                check(hook,program,bytes([16])+raw16(PREFIX+CELLS),2)
                status=2
            else:
                pop=' '.join('?=~ ?=","' for i in range(depth))
                expected_output=''.join(f'{v},' for v in reversed(PREFIX[:depth])).encode()+raw16(expected)
                # With a full stack, inspect the stack by consuming it first.
                check(img,program+' '+pop+' '+' '.join(f'$=:({m["rt_regs"]+j})' for j in range(52)),expected_output)
                status=0
            rows.append([name,stmt,depth,status,code.hex()])
    for stmt in ('A=B+1','A=1,2','A=BL'):
        prog=f'&=f [ {stmt} ] {INIT} ~='+','.join(map(str,PREFIX))+' f=()'
        check(hook,prog,bytes([16])+raw16(PREFIX+CELLS),2)
        rows.append([name,stmt,16,2,'real push'])
    for stmt,output,status in [('A=~',b'',1),('A=()',b'',130),('B=9 A=B,1 ?=A ?=~',b'19',0),
        ('A=$ABCD A=AH ?=A',b'171',0),('B=$ABCD A=BL ?=A',b'205',0),
        ('A=$1201 AL=AL AH=AL ?=A',b'257',0),('AL=B',b'',130),
        ('A=B]',b'',130),('B=9 A=(B) ?=A',b'9',0),
        ('B=9 A=B; comment\n?=A',b'9',0),('B=9 A=B\t?=A',b'9',0),('B=9 A=B',b'',0),
        ('B=9 A=B+B ?=A',b'18',0),('A=B+?',b'',130)]:
        check(img,stmt,output,status);rows.append([name,stmt.replace('\n','\\n'),0,status,output.hex()])
    return rows
def fallback(d,name):
    img=d/'sim/correctness.prg'
    m=prev.labels(d/'sim/correctness.lbl');start=m['cc_arena']+1
    jsr=lambda n:bytes([0x20])+m[n].to_bytes(2,'little')
    push=lambda v:oldseq(m,0,v,False)[:7]
    store=bytes([0xa2,0])+jsr('rt_store_reg')
    src=lambda n,h:bytes([0xa5,m['rt_regs']+2*n+(h==1)])+(bytes([0xa2,0]) if h is not None else bytes([0xa6,m['rt_regs']+2*n+1]))+jsr('rt_push')
    word=src(1,None)
    rows=[]
    for stmt,raw in [('A=B+1',word+push(1)+jsr('rt_add')),('A=B,1',word+push(1)),('A=(B)',word),
        ('A=1,2',push(1)+push(2)),('A=BL',src(1,0)),('A=AH',src(0,1)),('A=AL',src(0,0)),
        ('A=~',b''),('A=$',jsr('rt_read_char')),('A=.NUM+1',push(42)+push(1)+jsr('rt_add'))]:
        code=raw+store+b'\x60'
        check(img,'.NUM := 42\n&=f [ '+stmt+' ] '+' '.join(f'$=:({start+i})' for i in range(len(code))),code)
        rows.append([name,stmt,code.hex()])
    return rows
def diagnostics(d,name):
    img,_=fixture(d,'negative',d/'tree/crates/vtlxx/tests/fixtures/sim65/negative_compile_probe.s')
    # 4B byte-immediate statement is invariant in both variants. 6144 fills
    # precisely the available template arena on both profiles.
    full='AL=1\n'*6144; oldfull='A=1\n'*2048; named='.NUM := 42\n'
    rows=[]
    for key,prog,missing,want in [
      ('syntax','A=()',0,66),('bare-end','%=1 [ A=B]',0,66),('byte-range','AH=$1234',0,67),
      ('name-transport',named+'A=.NUM',1,65),('name-kind','A=.BAD',1,66),
      ('decimal-transport','A=1',1,65),('hex-transport','A=$A',1,65),
      ('true-first-full-expression',full+'A=B+?',0,33),('same-cursor-name',named+full+'A=.NUM',1,33),
      ('same-cursor-decimal',full+'A=1',1,65),('same-cursor-cell',full+'A=B',1,65),
      ('old-budget-now-reaches-syntax',oldfull+'A=1+?',0,66 if name=='direct' else 33),
    ]:
        check(img,prog,status=want,missing=missing);rows.append([name,key,len(prog),missing,want])
    return rows
def tails(d,name):
    b=name=='direct';q=d/'probes';rows=[]
    for copy in (0,1):
        for active,left in [(0,13),*[(1,i) for i in (6,7,8,9,11,12,13)]]:
            target=q/f'tail-{copy}-{active}-{left}'
            defs=[s for k,v in [('COPY',copy),('FAST',b),('ACTIVE',active),('LEFT',left)] for s in ('-D',f'{k}={int(v)}')]
            sp.run(['ca65','-t','sim6502',*defs,HERE/'tail.s','-o',str(target)+'.o'],check=True)
            sp.run(['ld65','-t','sim6502','-Ln',str(target)+'.lbl','-o',target,str(target)+'.o',*[d/'sim'/f'correctness-{i}.o' for i in range(1,13)],'sim6502.lib'],check=True)
            code=template(prev.labels(Path(str(target)+'.lbl')),25,0 if copy else 0xa53c,copy,b)
            n=len(code);why=3 if not active else int(left<n+1)
            raw=bytearray(b'\xed'*16);written=0 if not active else n if left>=n else 7 if copy and not b and left>=7 else 0
            raw[16-left:16-left+written]=code[:written]
            if not why:raw[16-left+n]=0x60
            expected=bytes([why,int(not why)])+raw
            status,observed=invoke(target)
            assert (status,observed)==(132 if why else 0,expected),(name,copy,active,left,status,observed.hex(),expected.hex())
            rows.append([name,'copy' if copy else 'integer',active,left,status,why,int(not why),raw.hex()])
    return rows
def rust(out):
    root=HERE.parents[1]; tgt=out/'rust-target';q=out/'rust-input.vtl'
    sp.run(['cargo','build','--locked','--bin','vtlxx','--target-dir',tgt],cwd=root,check=True)
    rows=[]
    for src,want,underflow in [('B=$7A21 A=B ?=A',b'31265',False),
        ('~=17,29 Z=$1234 B=Z Z=Z A=B+1 ?=A ?="," ?=~ ?="," ?=~',b'4661,29,17',False),
        ('A=~',b'',True)]:
        q.write_text(src)
        p=sp.run([tgt/'debug/vtlxx',q],stdin=sp.DEVNULL,capture_output=True)
        assert p.stdout==want and ((p.returncode!=0 and b'Underflow' in p.stderr) if underflow else p.returncode==0),(src,p)
        for n in ('base','direct'):
            check(out/n/'both/sim/correctness.prg',src,want,1 if underflow else 0)
        rows.append([src,p.returncode,p.stdout.decode(),p.stderr.decode().strip()])
    return rows
