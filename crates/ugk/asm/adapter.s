; Include once after front.inc in a compiler image. Call after SEI, CLD, TXS.
source_init:
    lda $3f00
    sta source_len
    lda $3f01
    sta source_len+1
    lda #0
    sta supplied
    sta supplied+1
    sta pos
    sta pos+1
    sta buffered
    rts

; Peek index 0/1 into A (C=0 byte, C=1 EOF). Only fill on demand.
peek:
    ldx #0
    beq fill
peek_second:
    ldx #1
fill:
    cpx buffered
    bcc available
    lda supplied
    cmp source_len
    bne read
    lda supplied+1
    cmp source_len+1
    beq eof
read:
    ldy buffered
    lda $3f02        ; the sole source-port instruction, absolute and unindexed
    sta queue,y
    inc buffered
    inc supplied
    bne fill
    inc supplied+1
    jmp fill         ; prior cursor < source_len <= $ffff
available:
    lda queue,x
    clc
    rts
eof:
    sec
    rts

; Precondition: peek returned a byte. No read-ahead on drop.
drop:
    lda queue+1
    sta queue
    dec buffered
    inc pos
    bne :+
    inc pos+1
:   rts

mark:
    lda pos
    sta token_at
    lda pos+1
    sta token_at+1
    rts
bad_here:
    jsr mark
bad_token:
    lda #2
diagnose:
    ldx token_at
    stx $3f04
    ldx token_at+1
    stx $3f05
    sta $3f03
internal:
    lda #10
    sta $3f03
