; #941 runner: obtain last chunk from the real frontend's driver and dump the
; arena. Empty-run calibration excludes call_indirect and the chunk's RTS.
.setcpu "6502"
.export _main
.import fe_compile_only, cc_arena, rt_init, rt_push, rt_store_storage
.import rt_add, rt_sub, rt_and, rt_or, rt_xor, serial_in, serial_out, halt
.importzp cc_cursor, rt_depth, rt_stack, rt_regs
.segment "ZEROPAGE"
ptr: .res 2
.segment "BSS"
callee: .res 2
limit: .res 2
index: .res 1
.segment "RODATA"
targets: .addr add_call, sub_call, and_call, or_call, xor_call
.segment "CODE"
add_call: jsr rt_add
          rts
sub_call: jsr rt_sub
          rts
and_call: jsr rt_and
          rts
or_call:  jsr rt_or
          rts
xor_call: jsr rt_xor
          rts

_main:
    cld
    jsr fe_compile_only
    bcc :+
    lda #91
    jmp halt
:
    sta ptr
    stx ptr+1
    jsr serial_out
    lda ptr+1
    jsr serial_out
    ldy #4                     ; JSR prelude, JSR final chunk, RTS
    lda (ptr),y                ; driver shape checked in Python
    sta callee
    iny
    lda (ptr),y
    sta callee+1
    lda #<cc_arena
    sta ptr
    lda #>cc_arena
    sta ptr+1
    lda cc_cursor
    sta limit
    lda cc_cursor+1
    sta limit+1
dump:
    lda ptr
    cmp limit
    bne :+
    lda ptr+1
    cmp limit+1
    beq setup
:
    ldy #0
    lda (ptr),y
    jsr serial_out
    inc ptr
    bne dump
    inc ptr+1
    jmp dump

setup:
    jsr rt_init
    lda #3                     ; storage[3]=$AB2A, not just a low byte
    ldx #0
    jsr rt_push
    lda #$2a
    ldx #$ab
    jsr rt_push
    jsr rt_store_storage
    lda #$ff                   ; A=$00ff, N=$0100, B=$a55a
    sta rt_regs
    lda #1
    sta rt_regs+27
    lda #$5a
    sta rt_regs+2
    lda #$a5
    sta rt_regs+3
    sta rt_regs+34             ; poison both tile result and storage-read result
    sta rt_regs+35
    sta rt_regs+30
    sta rt_regs+31
    lda #2                     ; L=2
    sta rt_regs+22
    jsr serial_in              ; 0 selects generated chunk; 1..5 direct JSR wrapper
    cmp #0
    beq :+
    sec
    sbc #1
    asl
    tax
    lda targets,x
    sta callee
    lda targets+1,x
    sta callee+1
:
    jsr serial_in              ; initial stack: live Cells only
    sta rt_depth
    asl
    sta limit
    lda #0
    sta index
    beq test_end
fill:
    jsr serial_in
    ldx index
    sta rt_stack,x
    inc index
test_end:
    lda index
    cmp limit
    bne fill
    jsr serial_in
    cld
    cmp #2
    beq verify
    cmp #1
    bne done
    jsr invoke
done:
    lda #0
    jmp halt
invoke:
    jmp (callee)
verify:
    jsr invoke
    lda #$4b                   ; positive continuation marker, absent on fatal
    jsr serial_out
    lda rt_depth
    jsr serial_out
    lda rt_depth
    asl
    sta limit
    lda #0
    sta index
    beq check_stack
out_stack:
    ldx index
    lda rt_stack,x
    jsr serial_out
    inc index
check_stack:
    lda index
    cmp limit
    bne out_stack
    lda #0
    sta index
out_regs:
    ldx index
    lda rt_regs,x
    jsr serial_out
    inc index
    lda index
    cmp #52
    bne out_regs
    jmp done
