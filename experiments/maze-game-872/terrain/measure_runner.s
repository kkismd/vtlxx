; #941: execute only the last completed top-level chunk (the tile invocation).
; From #928 cycle_runner.s: use the unmodified production compiler and compare
; run/skip from the same compiled image. No opcode or operand is patched.
.setcpu "6502"
.export _main
.import fe_compile_only, rt_init, serial_in, serial_out, halt, cc_arena
.importzp cc_cursor, rt_depth, rt_regs

.segment "ZEROPAGE"
dump_ptr: .res 2
driver:   .res 2

.segment "BSS"
caller:   .res 2
end_ptr:  .res 2

.segment "CODE"
_main:
    jsr fe_compile_only
    bcs fail
    sta driver
    stx driver+1
    ; Production emits JSR prelude, JSR caller, RTS. Check the shape before
    ; obtaining the last chunk address. measure.py checks its range and bytes.
    ldy #0
    lda (driver),y
    cmp #$20
    bne fail
    ldy #3
    lda (driver),y
    cmp #$20
    bne fail
    iny
    lda (driver),y
    sta caller
    iny
    lda (driver),y
    sta caller+1
    iny
    lda (driver),y
    cmp #$60
    bne fail
    lda cc_cursor
    sta end_ptr
    lda cc_cursor+1
    sta end_ptr+1
    ; Fixed-identical mode-independent output before the measured dispatch.
    lda driver
    jsr serial_out
    lda driver+1
    jsr serial_out
    lda #<cc_arena
    sta dump_ptr
    lda #>cc_arena
    sta dump_ptr+1
next_byte:
    lda dump_ptr
    cmp end_ptr
    bne dump_byte
    lda dump_ptr+1
    cmp end_ptr+1
    beq dispatch
dump_byte:
    ldy #0
    lda (dump_ptr),y
    jsr serial_out
    inc dump_ptr
    bne next_byte
    inc dump_ptr+1
    bne next_byte
fail:
    lda #92
    jmp halt

dispatch:
    jsr rt_init
    jsr serial_in
    cmp #2
    beq verify
    cmp #1
    bne done
    jsr call_caller
done:
    lda #0
    jmp halt

verify:
    lda #$A5                   ; reject an unchanged register, even for wall=0
    sta rt_regs+34
    jsr call_caller
    lda rt_depth
    bne fail
    lda rt_regs+35             ; R, high byte
    bne fail
    lda rt_regs+34             ; R, low byte
    jsr serial_out
    jmp done

call_caller:
    jmp (caller)
