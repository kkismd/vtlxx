; Compile source once per run, then either skip or execute its completed driver.
; The source frame is followed by case_id and run_flag runtime bytes.
.setcpu "6502"
.export _main
.import fe_compile_only, rt_init, rt_push, rt_load_storage, rt_store_storage, serial_in, serial_out, halt
.import cc_arena
.importzp rt_regs, rt_depth, rt_stack

.segment "BSS"
driver:     .res 2
cycle_case: .res 1
dump_left:  .res 2
run_mode:   .res 1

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
    sta run_mode
    cmp #0
    beq @done
    jsr call_driver
    lda run_mode
    cmp #2
    beq verify
@done:
    lda #0
    jmp halt
@compile_failed:
    lda #90
    jmp halt

call_driver:
    jmp (driver)

; Separate correctness run: verify the original sentinel, resulting Cell,
; and B against constants, without charging observation to measured cycles.
verify:
    lda rt_depth
    cmp #1
    bne @fail
    lda rt_stack
    cmp #$57
    bne @fail
    lda rt_stack+1
    cmp #$13
    bne @fail
    lda cycle_case
    ldx #0
    jsr rt_push
    jsr rt_load_storage
    jsr serial_in ; operation: read=0, write=1, increment=2
    tax
    lda rt_stack+2
    cpx #1
    beq @write_low
    cpx #2
    beq @increment_low
    cmp #$cd
    bne @fail
    lda rt_regs+2
    cmp #$cd
    bne @fail
    lda rt_regs+3
    cmp #$ab
    bne @fail
    jmp @high_ab
@write_low:
    cmp #$34
    bne @fail
    lda rt_stack+3
    cmp #$12
    bne @fail
    jmp @ok
@increment_low:
    cmp #$ce
    bne @fail
@high_ab:
    lda rt_stack+3
    cmp #$ab
    bne @fail
@ok:
    lda #0
    jmp halt
@fail:
    lda #92
    jmp halt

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
    lda #$34
    sta rt_regs
    lda #$12
    sta rt_regs+1
    lda cycle_case
    sta rt_regs+16 ; I
    ldx #0
    jsr rt_push
    lda #$cd
    ldx #$ab
    jsr rt_push
    jsr rt_store_storage
    rts
