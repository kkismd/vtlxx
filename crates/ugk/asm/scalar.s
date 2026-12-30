; Operand tags 0/1/2 = A/X/Y; K_BYTES/K_OAM retain the object kind even for a fixed element.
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
    bne source_register
    jsr lookup
    jcc name_error
resolved_name:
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
source_register:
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
    cmp #T_NAME
    bne @register
    jsr lookup
    jcc name_error
    ldy #1
    lda (ptr),y
    cmp #K_IO_R
    jcs mmio_write
    jsr value_name
    jmp @dest
@register:
    jsr value_source
@dest:
    cmp #O_IMM
    jeq operand_error
    cmp #K_ROM              ; reject every ROM destination before emitting any write
    jeq operand_error
    sta dst_kind
    lda src_upper
    sta dst_upper
    lda src_upper+1
    sta dst_upper+1
    lda src_index
    sta dst_index
    lda src_value
    sta dst_addr
    lda src_value+1
    sta dst_addr+1
    jsr token
    cmp #T_INC
    jeq incdec
    cmp #T_DEC
    jeq incdec
    cmp #'='
    jne syntax
    jsr token
    cmp #T_WIDEN
    bcc :+
    cmp #T_HI+1
    jcc conversion
:   cmp #T_NAME
    bne @operand
    jsr lookup
    jcc name_error
    ldy #1
    lda (ptr),y
    cmp #T_PROC
    bcc :+
    cmp #T_ENTRY+1          ; all proc kinds; callable_abi checks domain
    jcc call_assignment
:   cmp #K_IO_R
    jcs mmio_read
    jsr value_name
    jmp @checked
@operand:
    jsr value_source
@checked:
    sta src_kind
    lda dst_kind
    jsr is_word_memory
    beq @word
    lda src_kind
    jsr check_byte_operand
    jsr token
    cmp #T_WADD
    jeq invalid_destination
    jmp @operator
@word:
    ; Until the operator is known a byte may be the left input of <+>.
    lda token_at
    sta left_at
    lda token_at+1
    sta left_at+1
    jsr token
    cmp #T_WADD
    jeq widening_add
    tax
    lda src_kind
    jsr word_operand
    txa
@operator:
    cmp #';'
    jne binary
simple_transfer:
    jsr restore_request    ; protection, clobber and capacity belong to statement
    jsr check_transfer
    lda #0
    sta needs_a
    jsr emit_transfer
    lda dst_kind
    jsr is_word_memory
    bne :+
    dec high_plane
    jsr emit_transfer
    inc high_plane
:   jmp body

; Determine effects before selecting opcodes. Explicit X/Y index reads need no
; write permission. Direct indexed transfers preserve A unless the table uses it.
check_transfer:
    ldy dst_kind
    cpy #O_RAM
    bcc @reg
    ldx src_kind
    cpx #O_RAM
    bcs implicit_a
    cpx #0
    beq @done
    lda dst_index
    bne implicit_a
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
    cpy src_index           ; loading into the index itself needs A
    beq implicit_a
    ldx src_kind
    cpx #1
    bcc @done
    cpx #3
    bcs @done
    cpx dst_kind
    bne implicit_a
@done: rts
implicit_a:
    lda protected
    and #1
    jne operand_error
    lda allowed
    and #1
    jeq operand_error
    rts

emit_transfer:
    ldx src_kind
    ldy dst_kind
    cpx #O_RAM
    bcs @load
    cpy #O_RAM
    bcs @store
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
    bcc :+
    ldy #0                 ; load into A before a RAM store
:   cpx #O_IMM
    beq @imm
    cpy #0
    beq @direct
    cpy src_index
    bne @direct
    lda #$ad                ; load using old index, then replace that register
    ldx #src_value
    jsr emit_memory
    ldy dst_kind
    lda from_a,y
    jmp emit_byte
@direct:
    lda abs_load,y
    ldx #src_value
    jsr emit_memory
    jmp @loaded
@imm:
    lda imm_load,y
    jsr emit_byte
    jsr immediate_rhs
    jsr emit_byte
@loaded:
    ldy dst_kind
    cpy #O_RAM
    bcc @identity
    ldx #0
@store:
    cpx #0
    beq :+
    ldy dst_index
    beq :+
    lda to_a,x              ; preserve both physical indexes for indexed STA
    jsr emit_byte
    ldx #0
:   lda abs_store,x
    jmp store_memory
@identity:
    rts
from_a:    .byte 0,$aa,$a8
to_a:      .byte 0,$8a,$98
abs_load:  .byte $ad,$ae,$ac
imm_load:  .byte $a9,$a2,$a0
abs_store: .byte $8d,$8e,$8c

; The two word tags remain distinct (#1204/#1227). Z reports word memory.
is_word_memory:
    cmp #T_WORD
    beq :+
    cmp #K_WORDS
:   rts
assignment_operand:
    ldx dst_kind
    cpx #T_WORD
    beq word_operand
    cpx #K_WORDS
    bne check_byte_operand
word_operand:
    cmp #O_IMM
    beq :+
    jsr is_word_memory
    beq :+
    jsr restore_request       ; no implicit promotion into a word destination
    jmp operand_error
:   rts
; Byte-only operations (including call preparation) retain their original limits.
byte_operand:
    jsr value_source
check_byte_operand:
    jsr is_word_memory
    jeq operand_error
    cmp #O_IMM
    bne :+
    ldx src_value+1
    jne operand_error
:
check_explicit_a:
    cmp #0
    bne :+
    ldx needs_a
    jne operand_error
    lda protected
    and #1
    jeq operand_error
    lda #0
:   rts

; Only X, Y and ordinary byte RAM have a postfix form.
incdec:
    sec
    sbc #T_INC
    sta operation
    jsr expect_semi
    jsr restore_request
    ldx dst_kind
    jeq operand_error
    cpx #O_RAM
    bcs @memory
    lda reg_bits,x
    and allowed
    jeq operand_error
    dex
    txa
    asl
    ora operation
    tax
    lda index_steps,x
    jsr emit_byte
    jmp body
@memory:
    txa
    jsr is_word_memory
    jeq operand_error
    lda dst_index
    jne operand_error
    ldx operation
    lda mem_steps,x
    jsr store_memory
    jmp body
index_steps: .byte $e8,$ca,$c8,$88
mem_steps: .byte $ee,$ce

; src_kind is the left operand's kind; keep it and its payload while
; resolving the right operand into src_value/src_upper.
save_left:
    lda src_upper
    sta left_upper
    lda src_upper+1
    sta left_upper+1
    lda src_index
    sta left_index
    lda src_value
    sta left_value
    lda src_value+1
    sta left_value+1
    rts

binary:
    ldx #6
@find:
    cmp alu_tokens,x
    beq @found
    dex
    bpl @find
    jmp syntax
@found:
    stx operation
    jsr save_left
    jsr token
    jsr value_source
    ldx operation
    cpx #5
    bcs @count
    jsr assignment_operand
    cmp #O_RAM
    jcc operand_error
    sta rhs_kind
    jmp @width_ok
@count:
    ; Shift counts are constants, never values coerced to destination width.
    cmp #O_IMM
    jne operand_error
    lda src_value+1
    jne operand_error
    ldx src_value
    jeq operand_error
    lda dst_kind
    jsr is_word_memory
    beq @word_count
    cpx #8
    jcs operand_error
    jmp @width_ok
@word_count:
    cmp #K_WORDS
    jeq invalid_destination
    lda src_kind
    cmp #T_WORD
    jne invalid_left
    txa
    cmp #16
    jcs operand_error
    jsr expect_semi
    jsr restore_request
    jsr implicit_a          ; declared even for an in-place shift
    jmp word_shift
@width_ok:
    jsr expect_semi
    jsr restore_request
    ldx dst_kind
    beq @explicit
    cpx #O_RAM
    jcc operand_error
    ldx src_kind
    jeq operand_error
    jsr implicit_a
    jmp @emit
@explicit:
    lda allowed
    and protected
    and #1
    jeq operand_error
@emit:
    lda #0
    sta needs_a
    jsr load_left
    ldx operation
    cpx #5
    bcs @shift
    cpx #2
    bcs @alu
    lda carry_ops,x
    jsr emit_byte
@alu:
    lda alu_imm,x
    jsr rhs_opcode
    jmp @finish
@shift:
    ldx src_value
@repeat:
    ldy operation
    lda shifts-5,y
    jsr emit_byte
    dex
    bne @repeat
@finish:
    lda dst_kind
    beq @done
    lda #$8d
    jsr store_memory
    lda dst_kind
    jsr is_word_memory
    bne @done
    ; Target LDA/STA do not modify C. Never reinitialize carry on high.
    dec high_plane
    jsr load_left
    ldx operation
    lda alu_imm,x
    jsr rhs_opcode
    lda #$8d
    jsr store_memory
    inc high_plane
@done:
    jmp body
alu_tokens: .byte '+','-','&','|','^',T_SHL,T_SHR
alu_imm: .byte $69,$e9,$29,$09,$49
carry_ops: .byte $18,$38
shifts: .byte $0a,$4a

; Require left already resolved. A/X/Y only require transfer or nothing.
load_left:
    ldx src_kind
    beq @done
    cpx #O_RAM
    bcs @memory
    lda to_a,x
    jmp emit_byte
@memory:
    cpx #O_IMM
    bne :+
    lda #$a9
    jsr emit_byte
    ldx #left_value
    jsr immediate_plane
    jmp emit_byte
:   lda #$ad
    ldx #left_value
    jmp emit_memory
@done: rts

; Immediate ALU/CMP to absolute: +4 (CPX/CPY +12).
rhs_opcode:
    ldx rhs_kind
    cpx #O_IMM
    bne :+
    jsr emit_byte
    jsr immediate_rhs
    jmp emit_byte
:   cmp #$e0
    beq @index
    cmp #$c0
    bne :+
@index:
    clc
    adc #8
:   clc
    adc #4
    ldx #src_value
    jmp emit_memory

immediate_rhs:
    ldx #src_value
immediate_plane:
    bit high_plane
    bpl :+
    inx
:   lda $00,x
    rts

store_memory:
    ldx #dst_addr
; A = legal absolute opcode; X = compiler ZP address of target address.
; For all non-indexed scalar operations used here the ZP opcode is abs - 8.
emit_memory:
    ldy $02,x               ; descriptor = low address, index, high address
    bit high_plane
    bpl :+
    inx
    inx
    inx
:   cpy #0
    beq @fixed
    cpy #1
    beq @index_x
    cmp #$ae                ; LDX abs,Y / zp,Y (not LDA/STA/ALU/CMP zp,Y)
    beq @index_x            ; same +$10 adjustment as LDY abs,X / zp,X
    clc
    adc #$0c
    jmp @absolute
@index_x:
    clc
    adc #$10
@fixed:
    ldy $01,x
    bne @absolute
    sec
    sbc #8
    jsr emit_byte
    lda $00,x
    jmp emit_byte
@absolute:
    jsr emit_byte
    lda $00,x
    jsr emit_byte
    lda $01,x
    jmp emit_byte
