; #1149. A = direction, X = count. cc_complete_owner reserves RTS separately.
.import cc_byte_shift
    .if TEST_CASE <= 201
        n = 1
        direction = 0
    .else
        n = 7
        direction = 1
    .endif
    .if shift_caps
        room = n-1 + ((TEST_CASE-199) .mod 3)
        WORD cc_arena+$6000-room
        sta cc_cursor
        stx cc_cursor+1
    .endif
    .if TEST_CASE <> 205
        jsr cc_begin_owner
        sta entry
        stx entry+1
    .endif
    lda #direction
    ldx #n
    .if TEST_CASE = 206
        lda #2
    .elseif TEST_CASE = 207
        ldx #0
    .elseif TEST_CASE = 208
        ldx #8
    .endif
    jsr cc_byte_shift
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
    lda (entry),y
    cmp #$60
    jne bad
@bytes:
    dey
    lda (entry),y
    .if direction
        cmp #$4a
    .else
        cmp #$0a
    .endif
    jne bad
    tya
    bne @bytes
