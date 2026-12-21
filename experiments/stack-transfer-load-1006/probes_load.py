"""Independent exact bytes and source-level execution, plus a small owner/arena probe."""
from pathlib import Path
import subprocess as sp
from run_load import HERE, prev, put, VARIANTS

def seq(m,byte,index,direct):
    call=lambda key:b'\x20'+m[key].to_bytes(2,'little')
    if not direct:return bytes([0xa2,index])+call('rt_load_reg_byte' if byte else 'rt_load_reg')
    zp=m['rt_regs']+(index if byte else 2*index)
    return bytes([0xa5,zp,0xa2 if byte else 0xa6,0 if byte else zp+1])+call('rt_push')

def run(img,src,expected,status=0):
    b=src.encode('ascii')
    pr=sp.run(['sim65','-x','200000000',img],input=len(b).to_bytes(2,'little')+b,capture_output=True)
    assert (pr.returncode,pr.stdout)==(status,expected),(src[:100],pr.returncode,pr.stdout,expected,pr.stderr)

def source_probes(name,d):
    q=d/'sim';img=q/'correctness.prg'; m=prev.labels(q/'correctness.lbl'); start=m['cc_arena']+1
    cells=[0x3421+0x102*i for i in range(26)] # distinguish both halves, also between cells
    init=' '.join(f'{chr(65+i)}=${val:04X}' for i,val in enumerate(cells))
    # Read register file as raw octets: a wrong load mapping cannot mask corruption.
    raw=' '.join(f'$=:({m["rt_regs"]+i})' for i in range(52))
    file=b''.join(x.to_bytes(2,'little') for x in cells)
    rows=[]
    for expr,i,byte in [('A',0,False),('Z',25,False),('AL',0,True),('AH',1,True),('ZL',50,True),('ZH',51,True)]:
        definition='&=f [ ~='+expr+' ] '
        direct=name in ('both',('byte' if byte else 'word'))
        code=seq(m,byte,i,direct)+b'\x60'
        peek=' '.join(f'$=:({start+j})' for j in range(len(code)))
        run(img,definition+peek,code)
        expected=file[i] if byte else cells[i]
        for n in (15,16):
            src=definition+init+' ~='+','.join(str(31*j+3) for j in range(n))+' f=() '
            # At depth 16, do not push a delimiter before consuming the top item.
            src+=' ?="," '.join(['?=~']*(n+1))+' '+raw
            want=','.join(map(str,[expected,*[31*j+3 for j in reversed(range(n))]])).encode()+file
            run(img,src,want if n==15 else b'',0 if n==15 else 2)
            rows.append([name,expr,n,2 if n==16 else 0,expected,code.hex()])
    return rows

def overflow_probe(d):
    """Observe all 16 prefix Cells and all 26 registers just before fatal HALT.
    Only this extra build enables the established RT_TEST_PROBE hook."""
    q=d/'overflow';q.mkdir(exist_ok=True)
    stub=q/'hook.s'
    stub.write_text('.export rt_test_probe\n.importzp rt_depth, rt_stack, rt_regs\n.import serial_out\n'
                    '.segment "CODE"\nrt_test_probe:\n lda rt_depth\n jsr serial_out\n'
                    '.repeat 32,I\n lda rt_stack+I\n jsr serial_out\n.endrepeat\n'
                    '.repeat 52,I\n lda rt_regs+I\n jsr serial_out\n.endrepeat\n rts\n')
    state=d/'tree/crates/vtlxx/6502/runtime/state.s';obj=q/'state.o';hook=q/'hook.o'
    sp.run(['ca65','-t','sim6502','-D','RT_TEST_PROBE',state,'-o',obj],check=True)
    sp.run(['ca65','-t','sim6502',stub,'-o',hook],check=True)
    objects=[d/'sim'/f'correctness-{i}.o' if i!=9 else obj for i in range(13)]
    img=q/'observed.prg'
    sp.run(['ld65','-t','sim6502','-o',img,*objects,hook,'sim6502.lib'],check=True)
    prefix=[0x1203+0x107*i for i in range(16)]
    cells=[0x3421+0x102*i for i in range(26)]
    expected=bytes([16])+b''.join(x.to_bytes(2,'little') for x in prefix+cells)
    init=' '.join(f'{chr(65+i)}={v}' for i,v in enumerate(cells))
    rows=[]
    for expr in ('A','Z','AL','AH','ZL','ZH'):
        src='&=f [ ~='+expr+' ] '+init+' ~='+','.join(map(str,prefix))+' f=()'
        run(img,src,expected,2)
        rows.append([expr,2,expected.hex()])
    return rows

def guards(d):
    q=d/'guard';q.mkdir(exist_ok=True)
    objs=[d/'sim'/f'correctness-{i}.o' for i in range(1,13)]
    rows=[]
    for byte in (0,1):
        for active,index,left,reason in [(0,0,6,3),(1,51 if byte else 25,6,1),(1,51 if byte else 25,7,1),(1,51 if byte else 25,8,0)]+([(1,52,6,3),(0,255,6,3)] if byte else []):
            obj=q/'tail.o'; img=q/'tail.prg';lbl=q/'tail.lbl'
            defs=[v for k,val in [('BYTE_LOAD',byte),('ACTIVE',active),('INDEX',index),('LEFT',left)] for v in ('-D',f'{k}={val}')]
            sp.run(['ca65','-t','sim6502',*defs,HERE/'tail.s','-o',obj],check=True)
            sp.run(['ld65','-t','sim6502','-Ln',lbl,'-o',img,obj,*objs,'sim6502.lib'],check=True)
            pr=sp.run(['sim65','-x','2000000',img],capture_output=True)
            bound=int(reason==0); raw=bytearray(b'\xed'*8)
            if active and index<52 and left>=7:
                raw[8-left:8-left+7]=seq(prev.labels(lbl),bool(byte),index,True)
                if bound:raw[-1]=0x60
            exp=bytes([reason,bound])+raw
            assert (pr.returncode,pr.stdout)==(132 if reason else 0,exp),(byte,index,left,pr,exp)
            rows.append([byte,active,index,left,pr.returncode,reason,bound,raw.hex()])
    return rows
def check(out):
    ev=out/'evidence'
    put(ev,'source-probes.csv','variant operand depth status expected_value linked_owner_hex',
        [row for name in VARIANTS for row in source_probes(name,out/name)])
    put(ev,'overflow-probes.csv','operand status depth_prefix_registers_hex',overflow_probe(out/'both'))
    put(ev,'tail-probes.csv','byte active index available status backend published observed_tail',guards(out/'both'))
