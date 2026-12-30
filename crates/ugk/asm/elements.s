; Ordinary value operands. Declaration lengths and const definitions use
; resolve_source (scalar/constant/register only), never recursively parse an index.
value_source:
    cmp #T_NAME
    beq :+
    ldx #0
    stx src_index
    jmp resolve_source
:   jsr lookup
    jcc name_error
value_name:                  ; also entered after RHS call disambiguation
    ldx #0
    stx src_index
    ldy #1
    lda (ptr),y
    cmp #T_WORD
    bne :+
    ; Adjacent bytes for a scalar, even at an odd address/page boundary.
    iny
    lda (ptr),y
    sta src_value
    clc
    adc #1
    sta src_upper
    iny
    lda (ptr),y
    sta src_value+1
    adc #0
    sta src_upper+1
    lda #T_WORD
    rts
:   cmp #K_WORDS
    beq @element
    cmp #K_ROM
    beq @element
    cmp #K_OAM
    beq @element
    cmp #K_BYTES
    beq @element
    jmp resolved_name
@element:
    sta element_kind
    iny
    lda (ptr),y
    sta src_value
    iny
    lda (ptr),y
    sta src_value+1
    ldy #0
    lda (ptr),y
    clc
    adc #header
    tay
    lda (ptr),y
    sta element_len
    iny
    lda (ptr),y
    sta element_len+1
    lda token_at
    sta element_at
    lda token_at+1
    sta element_at+1
    jsr token
    cmp #'['
    beq @index
    jsr element_location
    jmp operand_error
@index:
    jsr token
    cmp #T_X
    beq @dynamic
    cmp #T_Y
    beq @dynamic
    cmp #T_NUM
    beq @fixed
    cmp #T_NAME
    jne operand_error
    jsr lookup
    jcc name_error
    ldy #1
    lda (ptr),y
    cmp #T_CONST
    jne operand_error
    iny
    lda (ptr),y
    sta number
    iny
    lda (ptr),y
    sta number+1
@fixed:
    lda number+1             ; valid N is 1..256, hence any high index byte fails
    jne operand_error
    lda number
    ldx element_len+1
    bne @address
    cmp element_len
    jcs operand_error
@address:
    clc
    adc src_value
    sta src_value
    bcc @end
    inc src_value+1
    jmp @end
@dynamic:
    sec
    sbc #T_A
    sta src_index           ; no target range check: programmer guarantees i<N
@end:
    jsr token
    cmp #']'
    jne syntax
    jsr element_location    ; later operand checks report its start, not ']'
    lda element_kind
    cmp #K_WORDS
    bne :+
    ; src_value already includes any fixed index. Both planes use the same
    ; unmodified physical register for a dynamic index, including N=256.
    clc
    lda src_value
    adc element_len
    sta src_upper
    lda src_value+1
    adc element_len+1
    sta src_upper+1
    lda #K_WORDS
:   rts
element_location:
    lda element_at
    sta token_at
    lda element_at+1
    sta token_at+1
    rts
