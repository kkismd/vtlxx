"""Transient frontend observation: same-size completion/publication call sites."""
from measure import build,run

def probes(tree,out):
    src=(tree/'crates/vtlxx/6502/frontend/basic.s').read_text()
    comp='    jsr cc_complete_owner\n    ldx definition_length'
    pub='    jsr cc_publish\n'
    guard='byte_storage_seed:\n    compile_stack_guard\n'
    assert all(src.count(s)==1 for s in (comp,pub,guard))
    src=src.replace(comp,comp.replace('jsr cc_complete_owner','jsr probe_complete')).replace(pub,'    jsr probe_publish\n')
    src+='''
.import serial_out
.segment "CODE"
probe_complete:
    lda #'C'
    jsr serial_out
    jmp cc_complete_owner
probe_publish:
    lda #'P'
    jsr serial_out
    jmp cc_publish
'''
    rows=[]
    for left in (None,2,3,4,5):
        d=out/('owner' if left is None else f'left{left}');d.mkdir()
        text=src
        runner='''
.setcpu "6502"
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
        if left is not None:
            text = '.import cc_arena\n.importzp cc_cursor\n'+text
            pre='    lda #$ed\n'+''.join(f'    sta cc_arena+${i:04x}\n' for i in range(0x5ffb,0x6001))
            pre+=f'    lda #<(cc_arena+$6000-{left})\n    sta cc_cursor\n    lda #>(cc_arena+$6000-{left})\n    sta cc_cursor+1\n'
            text=text.replace(guard,guard+pre)
            runner+='    lda cc_status\n    jsr serial_out\n'
            runner+=''.join(f'    lda cc_arena+${i:04x}\n    jsr serial_out\n' for i in range(0x5ffb,0x6001))
        runner+='    lda fe_compile_status\n    ora #$80\n    jmp halt\n'
        front=d/'basic.s';front.write_text(text);r=d/'runner.s';r.write_text(runner)
        image,m=build(tree,d,r,front)
        for context in ('p','p,8'):
            def wrap(body): return '?=42 &='+context+' [ '+body+' ] p=()'
            if left is None:
                for name,src1,status,want,length in [
                    ('completed',wrap('AH=@H(BL)'),0,b'CP42',None),
                    ('unfinished',wrap('AH=@H(BL) ZL=@H(B)'),130,b'',None),
                    ('transport/truncated','?=42 &='+context+' [ AH=@H(BL',129,b'',300)]:
                    got,raw,_=run(image,src1,length=length,timed=False)
                    assert (got,raw)==(status,want),(got,raw)
                    rows.append(f'{context}/{name} status={got} output={raw!r}')
            else:
                # A trailing bad statement must not win over the earlier arena error.
                ix='255' if left<4 else 'BL'
                got,raw,_=run(image,wrap(f'AH=@H({ix}) ZL=@L(B)'),timed=False)
                plane=m['rt_storage']+256
                tail=bytes([164,m['rt_regs']+2,185,plane&255,plane>>8,237])
                if left==3:
                    addr=plane+255
                    tail=bytes([237,237,173,addr&255,addr>>8,237])
                assert (got,raw)==(132,b'\x01'+(bytes([237])*6 if left in (2,4) else tail)),(got,raw)
                rows.append(f'{context}/free={left} status={got} backend+tail={raw.hex()}')
    # Inject only the guard's comparison value; do not move the real CPU SP.
    # Starting at the new seed guard, subsequent real guards remain active.
    for observed in (24,25):
        d=out/f'guard{observed}';d.mkdir()
        guard_src=src.replace(guard,"byte_storage_seed:\n"+f"    ldx #{observed}\n    cpx #25\n    bcs :+\n    jmp compile_stack_exhausted\n:\n    compile_stack_guard\n")
        front=d/'basic.s';front.write_text(guard_src)
        runner=tree/'crates/vtlxx/6502/target/sim65_cli.s'
        image,_=build(tree,d,runner,front)
        for ctx in ('p','p,8'):
            for ix in ('BL','255'):
                status,raw,_=run(image,f'?=42 &={ctx} [ AL=@L({ix}) ] p=()',timed=False)
                assert (status,raw)==((132,b'') if observed==24 else (0,b'CP42'))
        rows.append(f'seed guard {observed}: ordinary/fixed, selector/constant=4 expected outcomes')
    return rows
