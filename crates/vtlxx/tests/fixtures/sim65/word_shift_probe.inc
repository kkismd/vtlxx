; #1150. Link the real split-stack plane and fatal-target addresses.
.import cc_word_shift, rt_underflow
    .if TEST_CASE <= 211
        n = 1
        direction = 0
    .elseif TEST_CASE <= 214
        n = 15
        direction = 1
    .else
        n = 4
        direction = 1
    .endif
    size = 7+4*n
    .if word_shift_caps
        room = size-1+((TEST_CASE-209) .mod 3)
        WORD cc_arena+$6000-room
        sta cc_cursor
        stx cc_cursor+1
    .endif
    .if TEST_CASE <> 215
        jsr cc_begin_owner
        sta entry
        stx entry+1
    .endif
    lda #direction
    ldx #n
    .if TEST_CASE = 216
        lda #2
    .elseif TEST_CASE = 217
        ldx #0
    .elseif TEST_CASE = 218
        ldx #16
    .endif
    jsr cc_word_shift
    inc phase
    jsr cc_complete_owner
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
    cmp entry
    jne bad
    cpx entry+1
    jne bad
    ldy #0
@check:
    lda (entry),y
    cmp word_expected,y
    jne bad
    .if TEST_CASE = 219
        tya
        pha
        lda (entry),y
        jsr serial_out
        pla
        tay
    .endif
    iny
    cpy #size+1
    bne @check
    .pushseg
    .segment "RODATA"
word_expected:
    .byte $a6,<rt_depth,$d0,3,$4c
    .word rt_underflow
    .repeat n
        .if direction
            .byte $56,<(rt_stack_hi-1),$76,<(rt_stack_lo-1)
        .else
            .byte $16,<(rt_stack_lo-1),$36,<(rt_stack_hi-1)
        .endif
    .endrepeat
    .byte $60
    .popseg
