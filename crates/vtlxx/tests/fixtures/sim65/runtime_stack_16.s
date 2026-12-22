.setcpu "6502"
.export _main
.import rt_init, rt_push, rt_print_number, rt_store_reg, rt_pop_condition, serial_out, halt
.importzp rt_depth, rt_regs
.include "runtime_macros.inc"

.segment "CODE"
_main:
    jsr rt_init
    .repeat 16, i
        PUSH i
    .endrepeat
    .repeat 16, i
        jsr rt_print_number
        .if i < 15
            SEP
        .endif
    .endrepeat
    ; Read distinct nonzero bytes from every slot via the full-width store, in
    ; reverse order. Expected bytes come from the push inputs, not stack RAM.
    .repeat 16, i
        PUSH (($e1 - 3*i) << 8) | ($21 + 5*i)
    .endrepeat
    .repeat 16, i
        ldx #25
        jsr rt_store_reg
        lda rt_regs+50
        cmp #($21 + 5*(15-i))
        beq :+
        jmp bad
:       lda rt_regs+51
        cmp #($e1 - 3*(15-i))
        beq :+
        jmp bad
:
    .endrepeat
    PUSH $0100
    jsr rt_pop_condition
    beq bad
    lda rt_depth
    bne bad
    DONE
bad:
    lda #99
    jmp halt
