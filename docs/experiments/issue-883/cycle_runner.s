; Compile source once per run, then either skip or execute its completed driver.
; The source frame is followed by case_id and run_flag runtime bytes.
.setcpu "6502"
.export _main
.import fe_compile_only, rt_init, rt_push, serial_in, serial_out, halt
.import cc_arena
.importzp rt_regs

.segment "BSS"
driver:     .res 2
cycle_case: .res 1
dump_left:  .res 2

.segment "ZEROPAGE"
dump_ptr:   .res 2

.segment "CODE"
_main:
    jsr fe_compile_only
    bcs @compile_failed
    sta driver
    stx driver+1
    jsr dump_chunk
    jsr rt_init
    lda #$57
    ldx #$13
    jsr rt_push ; lower-stack sentinel, depth 1 for both paths
    ldx #4
    lda #100
@other_regs:
    sta rt_regs,x
    clc
    adc #1
    inx
    inx
    cpx #52
    bne @other_regs
    jsr serial_in
    sta cycle_case
    jsr init_case
    jsr serial_in
    cmp #0
    beq @done
    jsr call_driver
@done:
    lda #0
    jmp halt
@compile_failed:
    lda #90
    jmp halt

call_driver:
    jmp (driver)

; Emit the actual generated top-level chunk (including its RTS) before the
; cycle window. This identical observation work is present in both modes.
dump_chunk:
    lda #<cc_arena
    sta dump_ptr
    lda #>cc_arena
    sta dump_ptr+1
    sec
    lda driver
    sbc #<cc_arena
    sta dump_left
    lda driver+1
    sbc #>cc_arena
    sta dump_left+1
@next:
    lda dump_left
    ora dump_left+1
    beq @done
    ldy #0
    lda (dump_ptr),y
    jsr serial_out
    inc dump_ptr
    bne :+
    inc dump_ptr+1
:
    lda dump_left
    bne @dec_low
    dec dump_left+1
@dec_low:
    dec dump_left
    jmp @next
@done:
    rts

init_case:
    lda cycle_case
    beq @low_read
    cmp #1
    beq @high_read
    cmp #2
    beq @low_const
    cmp #3
    beq @high_const
    cmp #4
    beq @copy
    cmp #5
    beq @same_copy
    cmp #6
    beq @increment
    lda #91
    jmp halt
@low_read:
    lda #$34
    sta rt_regs
    lda #$12
    sta rt_regs+1
    rts
@high_read:
    lda #$cd
    sta rt_regs
    lda #$ab
    sta rt_regs+1
    rts
@low_const:
@high_const:
@same_copy:
    lda #$34
    sta rt_regs
    lda #$12
    sta rt_regs+1
    rts
@copy:
    lda #$34
    sta rt_regs
    lda #$12
    sta rt_regs+1
    lda #$cd
    sta rt_regs+2
    lda #$ab
    sta rt_regs+3
    rts
@increment:
    lda #$ff
    sta rt_regs
    lda #$12
    sta rt_regs+1
    rts
