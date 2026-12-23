; #1093. Only completed payloads reach this emitter from the name table.
.import cc_static_byte_seed, rt_static_bounds
.if seed_fatal
    ; A real failing read must leave the full stack AND destination untouched.
    jsr cc_begin_owner
    sta entry
    stx entry+1
    WORD $31f2
    sta cc_static_start
    stx cc_static_start+1
    WORD 3
    sta cc_static_length
    stx cc_static_length+1
    lda #3                     ; fixed index 3 or selector BH = 3
    sta cc_byte_operand
    ldx #(TEST_CASE = 198)
    jsr cc_static_byte_seed
    CELL_STORE 0,0
    jsr cc_complete_owner
    jsr rt_init
    lda #3
    sta rt_regs+3
    lda #$85
    sta rt_regs
    lda #$fa
    sta rt_regs+1
    lda #16
    sta rt_depth
    ldx #15
@fill:
    txa
    eor #$d5
    sta rt_stack_hi,x
    eor #$b9
    sta rt_stack_lo,x
    dex
    bpl @fill
    jsr invoke
    jmp bad
.export rt_test_probe
rt_test_probe:
    lda rt_regs
    cmp #$85
    jne bad
    lda rt_regs+1
    cmp #$fa
    jne bad
    lda rt_depth
    cmp #16
    jne bad
    ldx #15
@preserved:
    txa
    eor #$d5
    cmp rt_stack_hi,x
    jne bad
    eor #$b9
    cmp rt_stack_lo,x
    jne bad
    dex
    bpl @preserved
    lda #'P'
    jmp serial_out
.else
    .if seed_caps
        variant = (TEST_CASE-179) / 3
    .else
        variant = 0
    .endif
    indexed = variant >= 2
    .if variant = 4
        n = 5
        length = 257
    .elseif variant = 3
        n = 12
        length = 255
    .else
        n = 3
        .if variant = 2
            length = 0
        .elseif variant = 1
            length = 5
        .else
            length = 256
        .endif
    .endif
    .if seed_caps
        room = n-1 + ((TEST_CASE-179) .mod 3)
        WORD cc_arena+$6000-room
        sta cc_cursor
        stx cc_cursor+1
    .endif
    .if TEST_CASE <> 194
        jsr cc_begin_owner
        sta entry
        stx entry+1
    .endif
    WORD $31fc
    sta cc_static_start
    stx cc_static_start+1
    WORD length
    sta cc_static_length
    stx cc_static_length+1
    lda #5
    ldx #indexed
    .if TEST_CASE = 195
        ldx #2
    .elseif TEST_CASE = 196
        ldx #1
        lda #52
    .endif
    sta cc_byte_operand
    jsr cc_static_byte_seed
    inc phase
    jsr cc_complete_owner
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
    cmp entry
    jne bad
    cpx entry+1
    jne bad
    ldy #n
@bytes:
    lda (entry),y
    cmp expect_seed,y
    jne bad
    dey
    bpl @bytes
    .pushseg
    .segment "RODATA"
expect_seed:
    .if variant = 0
        .byte $ad,$01,$32      ; $31fc+5, including carry
    .elseif variant = 1 .or variant = 2
        .byte $4c,<rt_static_bounds,>rt_static_bounds
    .else
        .byte $a4,<(rt_regs+5)
        .if variant = 3
            .byte $c0,255,$90,3,$4c,<rt_static_bounds,>rt_static_bounds
        .endif
        .byte $b9,$fc,$31
    .endif
    .assert *-expect_seed=n, error, "wrong oracle length"
    .byte $60
    .popseg
.endif
