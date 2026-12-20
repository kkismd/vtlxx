"""Place the cursor at the arena tail in a probe build. Keep the real reserve,
track, patch, owner completion/publication and physical stack guards unchanged."""
from pathlib import Path
import importlib.util
import struct,subprocess as sp
READ=Path(__file__).resolve().parents[2]/'byte-storage-875/read/measure.py'
spec=importlib.util.spec_from_file_location('read_fixture_builder',READ)
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)

def guards(tree,d):
    orig=(tree/'crates/vtlxx/6502/frontend/basic.s').read_text()
    anchor='byte_cond:\n    compile_stack_guard\n'
    assert orig.count(anchor)==1
    # Return cc_status, cursor, pending, lookup of f, and last ten bytes.
    runner="""
.export _main
.import fe_compile_only, cc_arena, cc_name, cc_name_len, cc_is_bound, serial_out, halt
.importzp fe_compile_status, cc_status, cc_pending_count, cc_cursor
.segment "CODE"
_main:
    jsr fe_compile_only
    lda #0
    bcc :+
    lda fe_compile_status
    ora #$80
:   pha
    lda cc_status
    jsr serial_out
    lda cc_cursor
    jsr serial_out
    lda cc_cursor+1
    jsr serial_out
    lda cc_pending_count
    jsr serial_out
    lda #'f'
    sta cc_name
    lda #1
    sta cc_name_len
    jsr cc_is_bound
    lda #0
    rol a
    jsr serial_out
"""+''.join(f'    lda cc_arena+${i:04x}\n    jsr serial_out\n' for i in range(0x5ff6,0x6000))+"""
    pla
    jmp halt
"""
    rows=[]
    for left,force_full in [(6,0),(7,0),(8,0),(9,0),(10,0),(9,1)]:
        q=d/f'probe-{left}-{force_full}';q.mkdir(exist_ok=True)
        inject='    lda #$ed\n'+''.join(f'    sta cc_arena+${i:04x}\n' for i in range(0x5ff6,0x6000))
        inject+=f'    lda #<(cc_arena+$6000-{left})\n    sta cc_cursor\n    lda #>(cc_arena+$6000-{left})\n    sta cc_cursor+1\n'
        if force_full:inject+='    lda #49\n    sta cc_pending_count\n'
        inject+='    lda look_byte\n'  # restore the selector consumed by byte_half
        basic=q/'basic.s';basic.write_text('.import cc_arena\n.importzp cc_cursor, cc_pending_count\n'+orig.replace(anchor,anchor+inject))
        stub=q/'runner.s';stub.write_text(runner);img,m=builder.build(tree,q,stub,basic)
        a=m['cc_arena']+0x6000-left
        # Do not overwrite the byte after cc_arena: it is the patch table.
        for op in ((False,) if left<=7 else (True,)):
            expr='AH>255' if op else 'AH'
            w=9 if op else 7
            for invalid in (False,True):
                src=f'&=f [ %={expr}'+('+1' if invalid else '')+' [ ] ]'
                data=src.encode()
                proc=sp.run(['sim65','-x','200000000',img],input=struct.pack('<H',len(data))+data,capture_output=True)
                ok=not invalid and left>w and not force_full
                status=130 if invalid else 0 if ok else 132
                bcode=0 if ok or invalid else 2 if force_full else 1
                emit=not invalid and left>=w
                # A published named owner appends RTS, then the driver's
                # separate RTS reservation can fail: leave that distinct.
                n=a+(w if emit else 0)
                after=a+w
                raw=bytearray([0xed]*10)
                if emit:
                    seq=bytes([0xa9,255,0xc5,m['rt_regs']+1,0x90,3,0x4c] if op else [0xa5,m['rt_regs']+1,0xd0,3,0x4c])
                    raw[10-left:10-left+w]=seq+struct.pack('<H',0 if force_full else after)
                    if ok:
                        n+=1;raw[10-left+w]=0x60
                        # Driver still needs its own termination. Check f was
                        # published nonetheless, unlike exact-fit condition cases.
                        status,bcode=132,1
                expected=bytes([bcode])+struct.pack('<H',n)+bytes([49 if force_full else 0,int(ok)])+raw
                assert (proc.returncode,proc.stdout)==(status,expected),(left,force_full,src,proc.returncode,proc.stdout.hex(),status,expected.hex())
                rows.append(f'arena left={left} forced_full_pending={force_full} bad_suffix={invalid} expr={expr} status={status} backend,cursorLE,pending,bound,tail={proc.stdout.hex()}')
    return rows
