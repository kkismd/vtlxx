; dst = finished_proc(args); no general expression or implicit temporaries.
; dst_addr stays live until the single store after the JSR.
call_assignment:
    jsr proc_abi_index
    jsr remember_call
    jsr token
    cmp #'('
    jne syntax
    lda #0
    sta arg_count
    jsr token
    cmp #')'
    beq @close
@arg:
    ldx arg_count
    cpx #2
    jcs operand_error
    jsr byte_operand
    cmp #0                   ; even in using A, A is not an actual argument
    jeq operand_error
    cmp #O_IMM+1             ; array elements are not scalar call arguments
    jcs operand_error
    ldx arg_count
    sta arg_tag,x
    lda src_value
    sta arg_lo,x
    lda src_value+1
    sta arg_hi,x
    inc arg_count
    jsr token
    cmp #')'
    beq @close
    cmp #','
    jne syntax
    jsr token
    cmp #')'
    jeq syntax
    jmp @arg
@close:
    jsr expect_semi
    jsr restore_request
    lda dst_kind
    cmp #O_RAM
    jne operand_error
    jsr check_call
    ldy call_abi
    iny
    lda (call_rec),y
    cmp #2
    beq :+
    cmp #4
    jne operand_error
:   dey
    lda protected
    eor #$ff
    and (call_rec),y
    and #6                   ; stored bit 7 is order, not an effect
    jne operand_error
    lda (call_rec),y
    ldx #0
    cmp #0
    beq @arity
    inx
    ldy #1                   ; X first unless I=Y or I=Y,X
    cmp #2
    beq @first
    cmp #4
    beq @y
    inx                      ; two different input registers
    cmp #6
    beq @first
@y: iny
@first:
    sty arg_reg
    tya
    eor #3                   ; second input is the other index
    sta arg_reg+1
@arity:
    cpx arg_count
    jne operand_error
    cpx #2
    bne @checks
    ; A cross-register preparation can also clobber A, which cannot be
    ; an argument. Thus the only possible W/C vs later R conflict is
    ; arg2 reading arg1's destination, even for an identity preparation.
    lda arg_tag+1
    cmp arg_reg
    jeq operand_error
@checks:
    lda #0
    sta arg_index
@check_arg:
    ldx arg_index
    cpx arg_count
    beq @check_store
    jsr prepare_transfer
    jsr check_transfer
    inc arg_index
    bne @check_arg
@check_store:
    jsr result_transfer
    jsr check_transfer
    lda #0
    sta arg_index
@emit_arg:
    ldx arg_index
    cpx arg_count
    beq @call
    jsr prepare_transfer
    jsr emit_transfer
    inc arg_index
    bne @emit_arg
@call:
    jsr emit_call
    jsr result_transfer
    jsr emit_transfer
    jmp body

prepare_transfer:
    lda #0
    sta src_index            ; all accepted arguments are non-indexed
    lda arg_tag,x
    sta src_kind
    lda arg_lo,x
    sta src_value
    lda arg_hi,x
    sta src_value+1
    lda arg_reg,x
    sta dst_kind
    rts
result_transfer:
    ldy call_abi
    iny
    lda (call_rec),y
    lsr                      ; O mask 2/4 => X/Y tag 1/2
    sta src_kind
    lda #O_RAM
    sta dst_kind
    rts
