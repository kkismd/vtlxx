; Operand tags 0/1/2 = A/X/Y, 3 = absolute RAM, 4 = integer.
O_RAM = 3
O_IMM = 4
reg_bits: .byte 1,2,4
operand_error:
    lda #4
    jmp diagnose

; A: current token. Return resolved tag and (for nonregisters) src_value.
; Name lookup sees only completed declarations. No full expression tree.
resolve_source:
    cmp #T_NUM
    bne @named
    lda number
    sta src_value
    lda number+1
    sta src_value+1
    lda #O_IMM
    rts
@named:
    cmp #T_NAME
    bne @reg
    jsr lookup
    jcc name_error
    ldy #2
    lda (ptr),y
    sta src_value
    iny
    lda (ptr),y
    sta src_value+1
    ldy #1
    lda (ptr),y
    cmp #T_CONST
    bne :+
    lda #O_IMM
    rts
:   cmp #T_BYTE
    bne operand_error
    lda #O_RAM
    rts
@reg:
    sec
    sbc #T_A
    cmp #3
    jcs syntax
    rts

transfer:
    ; Only a name/register can begin a transfer statement.
    cmp #T_NAME
    beq :+
    cmp #T_A
    jcc syntax
    cmp #T_Y+1
    jcs syntax
:   jsr save_request
    jsr resolve_source
    cmp #O_IMM
    beq operand_error
    sta dst_kind
    lda src_value
    sta dst_addr
    lda src_value+1
    sta dst_addr+1
    jsr token
    cmp #'='
    jne syntax
    jsr token
    jsr resolve_source
    sta src_kind
    cmp #O_IMM
    bne :+
    ldx src_value+1
    jne operand_error
:   lda src_kind
    bne :+
    lda protected          ; explicit read A; point at its spelling
    and #1
    jeq operand_error
    lda needs_a
    jne operand_error
:   jsr expect_semi
    jsr restore_request    ; protection, clobber and capacity belong to statement
    jsr check_transfer
    lda #0
    sta needs_a
    jsr emit_transfer
    jmp body

; W = bit of explicit register destination. C=A for RAM<-K/RAM or
; X<->Y only. R=source register was checked at its own token above.
check_transfer:
    ldy dst_kind
    cpy #O_RAM
    bne @reg
    ldx src_kind
    cpx #O_RAM
    bcs @a_work
    rts                    ; RAM<-reg, no register written
@reg:
    lda reg_bits,y
    and allowed
    jeq operand_error
    cpy #0
    bne @xy
    lda protected
    and #1
    jeq operand_error
    rts
@xy:
    ldx src_kind
    cpx #1
    bcc @done
    cpx #3
    bcs @done
    cpx dst_kind
    beq @done
@a_work:
    lda protected
    and #1
    jne operand_error
    lda allowed
    and #1
    jeq operand_error
@done:
    rts

emit_transfer:
    ldx src_kind
    ldy dst_kind
    cpx #O_RAM
    bcs @load
    cpy #O_RAM
    beq @store
    cpx dst_kind
    beq @identity
    cpx #0
    beq @from_a
    lda to_a,x
    jsr emit_byte
    ldy dst_kind
    beq @identity
@from_a:
    lda from_a,y
    jmp emit_byte
@load:
    cpy #O_RAM
    bne :+
    ldy #0                 ; load into A before a RAM store
:   cpx #O_IMM
    beq @imm
    lda abs_load,y
    jsr emit_byte
    lda src_value
    jsr emit_byte
    lda src_value+1
    jsr emit_byte
    jmp @loaded
@imm:
    lda imm_load,y
    jsr emit_byte
    lda src_value
    jsr emit_byte
@loaded:
    ldy dst_kind
    cpy #O_RAM
    bne @identity
    ldx #0
@store:
    lda abs_store,x
    jsr emit_byte
    lda dst_addr
    jsr emit_byte
    lda dst_addr+1
    jmp emit_byte
@identity:
    rts
from_a:    .byte 0,$aa,$a8
to_a:      .byte 0,$8a,$98
abs_load:  .byte $ad,$ae,$ac
imm_load:  .byte $a9,$a2,$a0
abs_store: .byte $8d,$8e,$8c
