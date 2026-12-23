; Included only for #1063 cases. The caller already recorded its CPU/SP guard.
.import rt_read_static, rt_static_bounds, rt_underflow
.importzp rt_lhs

.if static_capacity
    ; Each group exercises n-1, n, n+RTS. On a compile abort the common
    ; fixture checks the stage marker, lack of publication, and arena canary.
    .if TEST_CASE < 126
        length = 17
        n = 29
    .elseif TEST_CASE < 129
        length = 256
        n = 22
    .else
        length = 257
        n = 19
    .endif
    room = n - 1 + ((TEST_CASE-123) .mod 3)
    WORD cc_arena+$6000-room
    sta cc_cursor
    stx cc_cursor+1
    jsr cc_begin_owner
    sta entry
    stx entry+1
    WORD $31f2
    sta cc_static_start
    stx cc_static_start+1
    WORD length
    sta cc_static_length
    stx cc_static_length+1
    jsr cc_static_read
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
    cmp expect_read,y
    jne bad
    dey
    bpl @bytes
    .pushseg
    .segment "RODATA"
expect_read:
    .if length = 257
        .byte $a9,$f2,$85,<rt_lhs,$a9,$31,$85,<(rt_lhs+1)
        .byte $a9,$01,$85,<(rt_lhs+2),$a9,$01,$85,<(rt_lhs+3)
        .byte $20,<rt_read_static,>rt_read_static
    .else
        .byte $a6,<rt_depth,$d0,3,$4c,<rt_underflow,>rt_underflow,$ca
        .byte $b5,<rt_stack_hi,$f0,3,$4c,<rt_static_bounds,>rt_static_bounds,$b4,<rt_stack_lo
        .if length < 256
            .byte $c0,length,$90,3,$4c,<rt_static_bounds,>rt_static_bounds
        .endif
        .byte $b9,$f2,$31,$95,<rt_stack_lo
    .endif
    .assert *-expect_read = n, error, "fixture length"
    .byte $60
    .popseg
.else
    .import rt_storage
    ; length, index, depth before index evaluation, expected top after success
    .macro parameters len, idx, initial, value
        length = len
        index = idx
        initial_depth = initial
        result = value
    .endmacro
    .if TEST_CASE = 132
        parameters 1,0,0,$80
    .elseif TEST_CASE = 133
        parameters 255,254,14,$ff
    .elseif TEST_CASE = 134
        parameters 256,255,15,$c1
    .elseif TEST_CASE = 135
        parameters 257,256,14,42
    .elseif TEST_CASE = 136
        parameters 257,0,0,$80
    .elseif TEST_CASE = 137
        parameters 256,1,0,$77
    .elseif TEST_CASE = 138
        parameters 1,0,0,0             ; enter at depth 0 without a push
    .elseif TEST_CASE = 139
        parameters 0,0,0,0
    .elseif TEST_CASE = 140
        parameters 1,1,0,0
    .elseif TEST_CASE = 141
        parameters 255,255,14,0
    .elseif TEST_CASE = 142
        parameters 256,256,15,0
    .elseif TEST_CASE = 143
        parameters 255,$ffff,14,0
    .elseif TEST_CASE = 144
        parameters 1,0,16,0            ; real index push overflows before read
    .else
        parameters 257,257,15,0
    .endif
    ; Non-page-aligned payload; indexes 254, 255 and 256 cross the page.
    payload = cc_arena + $400 - <cc_arena + $fd
    .assert <payload = $fd, lderror, "fixture payload alignment"
    lda #$80
    sta payload
    lda #$77
    sta payload+1
    lda #$ff
    sta payload+254
    lda #$c1
    sta payload+255
    lda #42
    sta payload+256

    jsr cc_begin_owner
    sta entry
    stx entry+1
    ; A committed side effect before the read must survive all fatal paths.
    WORD $5ac3
    ldy #1
    jsr cc_store_const
    .if TEST_CASE <> 138
        WORD index
        jsr cc_push_const
    .endif
    WORD payload
    sta cc_static_start
    stx cc_static_start+1
    WORD length
    sta cc_static_length
    stx cc_static_length+1
    jsr cc_static_read
    jsr cc_complete_owner
    jsr rt_init
    ldx #15
@poison:
    txa
    ora #$40
    sta rt_stack_lo,x
    eor #$e0
    sta rt_stack_hi,x
    dex
    bpl @poison
    lda #initial_depth
    sta rt_depth
    lda #$d9
    sta rt_storage+89
    lda #$be
    sta rt_storage+256+89
    jsr invoke
    .if TEST_CASE >= 138
        jmp bad
    .else
        jsr check_state
        clc
        rts
    .endif

    .export rt_test_probe
rt_test_probe:
    .if TEST_CASE < 138
        jmp bad
    .else
        jsr check_state
        lda #'P'
        jmp serial_out
    .endif
check_state:
    lda rt_regs+2
    cmp #$c3
    jne bad
    lda rt_regs+3
    cmp #$5a
    jne bad
    lda rt_storage+89
    cmp #$d9
    jne bad
    lda rt_storage+256+89
    cmp #$be
    jne bad
    lda rt_depth
    .if TEST_CASE = 138 .or TEST_CASE = 144
        cmp #initial_depth
    .else
        cmp #initial_depth+1
    .endif
    jne bad
    ldx #15
@slot:
    .if TEST_CASE <> 138 .and TEST_CASE <> 144
        cpx #initial_depth
        bne @poison_slot
        .if TEST_CASE < 138
            lda #result
            ldy #0
        .else
            lda #<index
            ldy #>index
        .endif
        cmp rt_stack_lo,x
        jne bad
        tya
        cmp rt_stack_hi,x
        jne bad
        jmp @next
    .endif
@poison_slot:
    txa
    ora #$40
    cmp rt_stack_lo,x
    jne bad
    eor #$e0
    cmp rt_stack_hi,x
    jne bad
@next:
    dex
    bpl @slot
    rts
.endif
