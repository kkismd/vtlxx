"""Same-size owner probes; no changes to uninstrumented release links."""
from measure import build,run

def probes(tree,out):
    text=(tree/'crates/vtlxx/6502/frontend/basic.s').read_text()
    comp='    jsr cc_complete_owner\n    ldx definition_length';pub='    jsr cc_publish\n'
    guard='byte_storage_write:\n    compile_stack_guard\n'
    assert all(text.count(s)==1 for s in (comp,pub,guard))
    text=text.replace(comp,comp.replace('jsr cc_complete_owner','jsr probe_complete')).replace(pub,'    jsr probe_publish\n')
    text+='''
.import serial_out
.segment "CODE"
probe_complete:
    jsr cc_complete_owner
    lda #'C'
    jmp serial_out
probe_publish:
    jsr cc_publish
    pha
    txa
    pha
    lda #'P'
    jsr serial_out
    pla
    tax
    pla
    rts
'''
    rows=[]
    for left in (None,4,5,6,7,24,25):
        d=out/f'probe{left}';d.mkdir()
        src=text
        runner='''
.export _main
.import fe_compile_run, serial_out, halt, cc_arena
.importzp fe_compile_status, cc_status
.segment "CODE"
_main:
    jsr fe_compile_run
    bcs @failed
    lda #0
    jmp halt
@failed:
'''
        tail=range(0x5ff9,0x6001)
        if left in (4,5,6,7):
            src='.import cc_arena\n.importzp cc_cursor\n'+src
            injection='    lda #$ed\n'+''.join(f'    sta cc_arena+${i:04x}\n' for i in tail)
            injection+=f'    lda #<(cc_arena+$6000-{left})\n    sta cc_cursor\n    lda #>(cc_arena+$6000-{left})\n    sta cc_cursor+1\n'
            src=src.replace(guard,guard+injection)
            runner+='    lda cc_status\n    jsr serial_out\n'+''.join(f'    lda cc_arena+${i:04x}\n    jsr serial_out\n' for i in tail)
        if left in (24,25):
            src=src.replace(guard,'byte_storage_write:\n'+f'    ldx #{left}\n    cpx #25\n    bcs :+\n    jmp compile_stack_exhausted\n:\n    compile_stack_guard\n')
        runner+='    lda fe_compile_status\n    ora #$80\n    jmp halt\n'
        f=d/'basic.s';f.write_text(src);r=d/'runner.s';r.write_text(runner);img,m=build(tree,d,r,f)
        for ctx in ('p','p,8'):
            def wrap(body):return '?=42 &='+ctx+' [ '+body+' ] p=()'
            def check(src,status,want,length=None):
                got,bs,_=run(img,src,length=length,timed=False)
                assert (got,bs)==(status,want),(ctx,left,src,got,bs,want)
                rows.append(f'{ctx} left/guard={left} source={src!r} length={length} status={got} out={bs.hex()}')
            if left is None:
                check(wrap('@H=0,AH'),0,b'CP42')
                check(wrap('@H=0,AH @L=3,'),130,b'')
                for partial in ('@H=','@H=BL','@H=BL,','@H=BL,A','@H=BL,AH','@H=.AB', '@H=.', '@H=.A', '@H=-', '@H=0,.BAD', '@H=0,-'):
                    check('?=42 .AB:=3 &='+ctx+' [ '+partial,129,b'',300)
            elif left in (24,25):
                for ix in ('BL','255'):
                    check(wrap('@H='+ix+',AH'),132 if left==24 else 0,b'' if left==24 else b'CP42')
            else:
                dyn=left>=6
                pl=m['rt_storage']+256+(0 if dyn else 255)
                seq=bytes(([164,m['rt_regs']+2] if dyn else [])+[165,m['rt_regs']+1,153 if dyn else 141,pl&255,pl>>8])
                expected=bytearray([237]*8)
                if len(seq)==left:expected[7-left:7]=seq
                # With an exact fit the next (owner RTS) reservation fails.
                body='@H='+('BL' if dyn else '255')+',AH'
                check(wrap(body if left in (5,7) else body+' @L=~'),132,b'\x01'+expected)
                # Invalid suffix on THIS statement must not emit even with enough room.
                check(wrap(body+',9'),130,b'\x00'+bytes([237])*8)
    return rows

