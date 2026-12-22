.setcpu "6502"
.macpack longbranch
.export _main, rt_test_probe
.import rt_init, rt_push, rt_load_reg_byte, rt_store_reg_byte, serial_out, halt
.importzp rt_depth, rt_stack_lo, rt_stack_hi, rt_regs
.include "runtime_macros.inc"

.segment "BSS"
index: .res 1

.segment "CODE"
_main:
    jsr rt_init
.if TEST_CASE = 1
    lda #0
    sta index
@next:
    ; Distinct bytes, including negative 16-bit Cells. Reset every iteration
    ; so all 51 unselected bytes can be checked independently after a write.
    ldx #51
@init:
    txa
    eor #$a5
    sta rt_regs,x
    dex
    bpl @init
    PUSH $1234
    ldx index
    jsr rt_load_reg_byte
    lda rt_depth
    cmp #2
    jne bad
    lda index
    eor #$a5
    cmp rt_stack_lo+1
    jne bad
    lda rt_stack_hi+1
    jne bad
    ; Observe the selected byte before the following store can mask damage.
    ldx index
    txa
    eor #$a5
    cmp rt_regs,x
    jne bad
    ; Write a different low byte with a nonzero high byte.
    lda index
    eor #$5a
    sta rt_stack_lo+1
    lda #$ff
    sta rt_stack_hi+1
    ldx index
    jsr rt_store_reg_byte
    lda rt_depth
    cmp #1
    jne bad
    lda rt_stack_lo
    cmp #$34
    jne bad
    lda rt_stack_hi
    cmp #$12
    jne bad
    ldx #51
@check:
    txa
    cpx index
    beq @selected
    eor #$a5
    bne @compare
@selected:
    eor #$5a
@compare:
    cmp rt_regs,x
    jne bad
    dex
    bpl @check
    dec rt_depth
    inc index
    lda index
    cmp #52
    jne @next
    ; 256 and -1 truncate to their low bytes.
    PUSH 256
    ldx #0
    jsr rt_store_reg_byte
    lda rt_regs
    jne bad
    PUSH -1
    ldx #51
    jsr rt_store_reg_byte
    lda rt_regs+51
    cmp #255
    jne bad
    ; A read at depth 15 and a store at depth 16 both succeed.
    .repeat 15, i
        PUSH i
    .endrepeat
    ldx #51
    jsr rt_load_reg_byte
    lda rt_depth
    cmp #16
    jne bad
    lda rt_stack_lo+15
    cmp #255
    jne bad
    lda rt_stack_hi+15
    jne bad
    ldx #0
    jsr rt_store_reg_byte
    lda rt_depth
    cmp #15
    jne bad
    lda rt_regs
    cmp #255
    jne bad
    ldx #14
@stack:
    txa
    cmp rt_stack_lo,x
    jne bad
    lda rt_stack_hi,x
    jne bad
    dex
    bpl @stack
    lda #'K'
    jsr serial_out
    lda #0
    jmp halt
.elseif TEST_CASE = 2
    .repeat 16, i
        PUSH i
    .endrepeat
    ldx #51
    jsr rt_load_reg_byte
.elseif TEST_CASE = 3
    lda #$a5
    sta rt_regs+50
    lda #$5a
    sta rt_regs+51
    ldx #51
    jsr rt_store_reg_byte
.endif
bad:
    lda #'F'
    jsr serial_out
    lda #99
    jmp halt

rt_test_probe:
.if TEST_CASE = 2
    lda rt_depth
    cmp #16
    jne bad
    ldx #15
@stack:
    txa
    cmp rt_stack_lo,x
    jne bad
    lda rt_stack_hi,x
    jne bad
    dex
    bpl @stack
.elseif TEST_CASE = 3
    lda rt_depth
    jne bad
    lda rt_regs+50
    cmp #$a5
    jne bad
    lda rt_regs+51
    cmp #$5a
    jne bad
.endif
    lda #'K'
    jsr serial_out
    rts
