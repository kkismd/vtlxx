; Coverage missing from runtime_stack_16, runtime_probe and runtime_reg_byte:
; nonzero high/low full-width A/Z, 15 -> 16 -> 15, all other regs and prefix.
.setcpu "6502"
.macpack longbranch
.export _main, rt_test_probe
.import rt_init, rt_push, rt_store_reg, rt_load_reg, rt_load_reg_byte, serial_out, halt
.importzp rt_regs, rt_depth, rt_stack
.include "runtime_macros.inc"
.segment "CODE"
_main:
    jsr rt_init
    ldx #51
@init:
    txa
    eor #$a5
    sta rt_regs,x
    dex
    bpl @init
.if TEST_CASE = 2
    ; Store into Z at depth zero: the hook sees exactly the initialized regs.
    ldx #25
    jsr rt_store_reg
    jmp fail
.endif
    PUSH $b321
    lda rt_depth
    cmp #1
    jne fail
    ldx #0
    jsr rt_store_reg
    lda rt_depth
    jne fail
    lda rt_regs
    cmp #$21
    jne fail
    lda rt_regs+1
    cmp #$b3
    jne fail
    .repeat 15, i
        PUSH ($8410 + $0101*i)
    .endrepeat
    ldx #50
    lda #$5a
    sta rt_regs,x
    lda #$c9
    sta rt_regs+1,x
    ldx #25
    jsr rt_load_reg
    lda rt_depth
    cmp #16
    jne fail
    lda rt_stack+30
    cmp #$5a
    jne fail
    lda rt_stack+31
    cmp #$c9
    jne fail
    ldx #0
    jsr rt_store_reg
    lda rt_depth
    cmp #15
    jne fail
    lda rt_regs
    cmp #$5a
    jne fail
    lda rt_regs+1
    cmp #$c9
    jne fail
    ldx #0
    jsr rt_load_reg
    lda #$af
    sta rt_stack+30
    ldx #25
    jsr rt_store_reg
    lda rt_regs+50
    cmp #$af
    jne fail
    lda rt_regs+51
    cmp #$c9
    jne fail
    lda rt_regs
    cmp #$5a
    jne fail
    lda rt_regs+1
    cmp #$c9
    jne fail
    lda rt_depth
    cmp #15
    jne fail
    ldx #49
@regs:
    txa
    eor #$a5
    cmp rt_regs,x
    jne fail
    dex
    cpx #1
    bne @regs
    ldx #28
@prefix:
    txa
    lsr a
    ora #$10
    cmp rt_stack,x
    jne fail
    txa
    lsr a
    clc
    adc #$84
    cmp rt_stack+1,x
    jne fail
    dex
    dex
    bpl @prefix
    ldx #51
    jsr rt_load_reg_byte
    lda rt_depth
    cmp #16
    jne fail
    lda rt_stack+30
    cmp #$c9
    jne fail
    lda rt_stack+31
    jne fail
    lda #'K'
    jsr serial_out
    DONE

rt_test_probe:
    lda rt_depth
    jne fail
    ldx #51
@reg:
    txa
    eor #$a5
    cmp rt_regs,x
    jne fail
    dex
    bpl @reg
    lda #'K'
    jsr serial_out
    rts
fail:
    lda #99
    jmp halt
