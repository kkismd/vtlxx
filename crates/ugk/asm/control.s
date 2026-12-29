; No recursive descent into a block. A work record contains only a typed
; owner-local PC/operand (or using mask). while needs two such records.
begin_do:
    jsr save_request
    jsr open_brace
    jsr save_cursor
    lda #T_DO
    jsr push_pc
    jmp body

begin_test:
    sta control_kind
    jsr save_request
    jsr save_cursor              ; condition entry, not the conditional branch
    jmp parse_condition

; A matched do body has just closed. The following while is mandatory.
end_do:
    lda record_value
    sta saved_pc
    lda record_value+1
    sta saved_pc+1
    jsr token
    cmp #T_WHILE
    jne syntax
    jsr save_request
    lda #T_DO
    sta control_kind
parse_condition:
    jsr token
    jsr byte_operand
    sta src_kind
    jsr token
    ldx #5
@lookup:
    cmp comparisons,x
    beq @found
    dex
    bpl @lookup
    jmp syntax
@found:
    stx operation
    jsr right_byte
    sta rhs_kind
    ldx src_index
    beq :+
    ldx src_kind
    beq :+
    cpx #O_RAM           ; CPX/CPY cannot compare with a dynamic element
    jcc operand_error
:   cmp #O_IMM
    bne :+
    ldx src_kind
    cpx #O_IMM
    jeq operand_error           ; neither operand supplies the comparison width
:   lda control_kind
    cmp #T_DO
    bne @block
    jsr expect_semi
    jsr restore_request
    lda operation
    eor #1                     ; inverse true falls through; original true jumps
    sta operation
    jmp @compare
@block:
    jsr open_brace
@compare:
    ldx src_kind
    cpx #O_RAM
    bcc @reg
    jsr implicit_a
    jsr load_left
    ldx #0
@reg:
    lda cmp_imm,x
    jsr rhs_opcode
    ldx operation
    cpx #4
    bcc @single
    lda #$90                   ; BCC +5 for <= or BCC +2 for >
    jsr emit_byte
    lda first_skip-4,x
    jsr emit_byte
@single:
    lda compare_branch,x
    jsr emit_byte
    lda #3
    jsr emit_byte
    lda control_kind
    cmp #T_DO
    bne @forward
    jsr jump_saved
    jmp body
@forward:
    cmp #T_WHILE
    bne :+
    jsr push_pc                 ; buried under its false-JMP record
:   jsr forward_jump
    lda control_kind
    jsr push_pc
    jmp body

; Paired for cheap negation: ==/!=, </>=, <=/>.
comparisons: .byte T_EQ,T_NE,'<',T_GE,T_LE,'>'
cmp_imm: .byte $c9,$e0,$c0
compare_branch: .byte $f0,$d0,$90,$b0,$f0,$d0
first_skip: .byte 5,2

open_brace:
    jsr token
    cmp #'{'
    jne syntax
    jmp restore_request
save_cursor:
    lda cursor
    sta saved_pc
    lda cursor+1
    sta saved_pc+1
    rts
push_pc:
    sta record_kind
    lda saved_pc
    sta record_value
    lda saved_pc+1
    sta record_value+1
    jmp push_control
forward_jump:
    lda #$4c
    jsr emit_byte
    jsr save_cursor             ; only this procedure creates forward operands
    lda #0
    jsr emit_byte
    lda #0
    jmp emit_byte
jump_saved:
    lda #$4c
    jsr emit_byte
    lda saved_pc
    jsr emit_byte
    lda saved_pc+1
    jmp emit_byte

close_control:
    cmp #T_DO
    jeq end_do
    lda record_value
    sta patch_ptr
    lda record_value+1
    sta patch_ptr+1
    ldx record_kind
    cpx #T_IF
    beq @if
    cpx #T_ELSE
    beq @patch
    cpx #T_WHILE
    jne internal
    jsr pop_control
    lda record_kind
    cmp #T_WHILE
    jne internal
    lda record_value
    sta saved_pc
    lda record_value+1
    sta saved_pc+1
    jsr jump_saved
@patch:
    jsr patch_here
    jmp body
@if:
    jsr token                  ; leave metadata untouched on non-else lookahead
    cmp #T_ELSE
    beq @else
    tax
    jsr patch_here             ; preserves X, token_at, name_buf, number
    txa
    jmp body_token
@else:
    jsr save_request
    jsr open_brace
    jsr forward_jump           ; true body jumps past else
    jsr patch_here             ; false condition lands after that jump
    lda #T_ELSE
    jsr push_pc
    jmp body

; Caller popped a typed IF/WHILE/ELSE operand created by forward_jump in
; the current not-yet-published proc; only this pair of bytes is patched.
; Neither speculative out-of-range writes nor scanning target code required.
patch_here:
    ldy #0
    lda cursor
    sta (patch_ptr),y
    iny
    lda cursor+1
    sta (patch_ptr),y
    rts
