; cursor is the next target code byte, initially $8200. Only advance it here.
; A = instruction byte (the minimum grammar emits RTS).
emit_byte:
    ldy cursor+1
    cpy #$ff
    bne @write
    ldy cursor
    cpy #$fa
    bcc @write
    lda #8
    jmp diagnose
@write:
    ldy #0
    sta (cursor),y
    inc cursor
    bne :+
    inc cursor+1
:   rts
