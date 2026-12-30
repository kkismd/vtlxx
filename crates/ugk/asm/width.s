; Explicit width operations (#1228/#1229); words here are scalars only.
invalid_destination:
    jsr restore_request
    jmp operand_error
invalid_left:
    lda left_at
    sta token_at
    lda left_at+1
    sta token_at+1
    jmp operand_error

; The three conversions are complete statements, not recursive expressions.
conversion:
    sta operation
    jsr token
    cmp #'('
    jne syntax
    jsr token
    jsr value_source
    sta src_kind
    ldx operation
    cpx #T_WIDEN
    beq @widen
    cmp #O_IMM
    beq @literal
    cmp #T_WORD             ; even a fixed word element isn't a scalar
    jne operand_error
    lda #O_RAM
    sta src_kind
    cpx #T_HI
    bne @extract
    lda src_upper
    sta src_value
    lda src_upper+1
    sta src_value+1
    jmp @extract
@literal:
    cpx #T_HI
    bne @extract
    lda src_value+1
    sta src_value
@extract:
    lda dst_kind
    jsr is_word_memory
    jeq invalid_destination
    jsr close_conversion
    jsr check_transfer      ; selected source is now a fixed byte or immediate
    lda #0
    sta needs_a
    jsr emit_transfer
    jmp body
@widen:
    cmp #0
    jeq operand_error
    jsr check_byte_operand
    lda dst_kind
    cmp #T_WORD
    jne invalid_destination
    jsr close_conversion
    jsr implicit_a
    jsr emit_transfer       ; read once and store the low byte first
    lda #$a9
    jsr emit_byte
    lda #0
    jsr emit_byte
    jmp store_high_a
close_conversion:
    jsr token
    cmp #')'
    jne syntax
    jsr expect_semi
    jmp restore_request

; A widening add always has a scalar word destination and at least one byte.
; Even two untyped literals are *byte* inputs here.
widening_add:
    lda dst_kind
    cmp #T_WORD
    jne invalid_destination
    lda src_kind
    beq @bad_left
    cmp #K_WORDS
    beq @bad_left
    cmp #O_IMM
    bne :+
    ldx src_value+1
    bne @bad_left
:   jsr save_left
    jsr token
    jsr value_source
    cmp #O_RAM
    jcc operand_error
    cmp #T_WORD
    bne @byte_right
    ldx src_kind
    cpx #T_WORD
    jeq operand_error
    jmp @right
@bad_left:
    jmp invalid_left
@byte_right:
    jsr check_byte_operand
@right:
    sta rhs_kind
    jsr expect_semi
    jsr restore_request
    jsr implicit_a
    jsr load_left
    lda #$18                ; CLC before low ADC only
    jsr emit_byte
    lda #$69
    jsr rhs_opcode
    lda #$8d
    jsr store_memory
    dec high_plane
    lda src_kind
    cmp #T_WORD
    bne @zero_left
    jsr load_left
    jmp @right_high
@zero_left:
    lda #$a9
    jsr emit_byte
    lda #0
    jsr emit_byte
@right_high:
    lda #$69
    ldx rhs_kind
    cpx #T_WORD
    bne @zero_right
    jsr rhs_opcode
    jmp store_selected_a
@zero_right:
    jsr emit_byte
    lda #0
    jsr emit_byte
    jmp store_selected_a
store_high_a:
    dec high_plane
store_selected_a:
    lda #$8d
    jsr store_memory
    inc high_plane
    jmp body

word_shift:
    lda dst_addr
    cmp left_value
    bne @copy
    lda dst_addr+1
    cmp left_value+1
    beq @repeat
@copy:
    jsr copy_plane
    dec high_plane
    jsr copy_plane
    inc high_plane
@repeat:
    lda operation
    cmp #5
    bne @right
    lda #$0e                ; ASL low; ROL high
    jsr store_memory
    dec high_plane
    lda #$2e
    jsr store_memory
    inc high_plane
    jmp @next
@right:
    dec high_plane
    lda #$4e                ; LSR high; ROR low
    jsr store_memory
    inc high_plane
    lda #$6e
    jsr store_memory
@next:
    dec src_value           ; count lives in compiler, not target RAM
    bne @repeat
    jmp body
copy_plane:
    jsr load_left
    lda #$8d
    jmp store_memory
