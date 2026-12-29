.setcpu "6502"
.include "front.inc"
.macpack longbranch
.segment "ZEROPAGE": zeropage
cursor: .res 2
entry_addr: .res 2
ram_next: .res 2     ; target normal RAM, not compiler work
request_at: .res 2  ; start of current statement/name
allowed: .res 1     ; procedure clobber
protected: .res 1   ; active using union
needs_a: .res 1     ; first statement of a newly protected A
reg_set: .res 1
src_kind: .res 1
dst_kind: .res 1
src_value: .res 2
dst_addr: .res 2
rhs_kind: .res 1
left_value: .res 2
operation: .res 1       ; normalized ALU or comparison index
control_kind: .res 1    ; current condition (if, while, do)
saved_pc: .res 2        ; local emission scratch, never live across a body
patch_ptr: .res 2
.segment "CODE"
.export compiler_entry
.import __RESET_LOAD__, __RESET_SIZE__, __RUNTIME_LOAD__, __RUNTIME_SIZE__
compiler_entry:
    sei
    cld
    ldx #$ff
    txs
    jsr source_init
    jsr work_init
    lda #0
    sta entry_addr
    sta entry_addr+1
    sta cursor
    sta ram_next
    lda #$03
    sta ram_next+1
    lda #$82
    sta cursor+1
top:
    jsr token
    cmp #T_PROC
    jeq procedure
    cmp #T_CONST
    jeq const_decl
    cmp #T_BYTE
    jeq byte_decl
    cmp #T_ENTRY
    bne :+
    jmp entry_decl
:
    cmp #T_EOF
    bne syntax
    jmp complete
syntax:
    jmp bad_token
name_error:
    lda #3
    jmp diagnose
expect_name:
    jsr token
    cmp #T_NAME
    beq :+
    cmp #T_KEY          ; reserved spelling, versus malformed/missing token
    bcs name_error
    bcc syntax
:   rts
new_name:
    jsr expect_name
    jsr lookup
    bcs name_error
save_request:
    ldx token_at
    stx request_at
    ldx token_at+1
    stx request_at+1
    rts
restore_request:
    lda request_at
    sta token_at
    lda request_at+1
    sta token_at+1
    rts
expect_semi:
    jsr token
    cmp #';'
    bne syntax
    rts
const_decl:
    jsr new_name
    lda #T_CONST
    sta record_kind
    jsr begin_global    ; pending, payload filled before publication
    jsr token
    cmp #'='
    jne syntax
    jsr token
    jsr resolve_source
    cmp #O_IMM
    jne operand_error
    ldy #2
    lda src_value
    sta (global_end),y
    iny
    lda src_value+1
    sta (global_end),y
    jsr expect_semi
    jsr finish_global
    jmp top
byte_decl:
    jsr new_name
    lda #T_BYTE
    sta record_kind
    lda ram_next
    sta record_value
    lda ram_next+1
    sta record_value+1
    jsr begin_global
    jsr expect_semi
    jsr restore_request
    jsr alloc_ram_byte
    jsr finish_global
    jmp top
procedure:
    jsr new_name
    lda #T_PROC
    sta record_kind
    lda cursor
    sta record_value
    lda cursor+1
    sta record_value+1
    jsr begin_global
    lda #0
    sta protected
    sta needs_a
    sta allowed
    jsr token
    cmp #'('
    jne syntax
    jsr token
    cmp #T_CLOBBER
    bne :+
    jsr registers
    ldx reg_set
    stx allowed
:   cmp #')'
    jne syntax
    jsr token
    cmp #'{'
    jne syntax
body:
    jsr token
body_token:              ; if-without-else lookahead still has its spelling/offset
    ldx needs_a
    beq :+
    cmp #T_A
    jne operand_error
:   cmp #'}'
    jeq end_block
    cmp #T_USING
    jeq using_block
    cmp #T_IF
    jeq begin_test
    cmp #T_WHILE
    jeq begin_test
    cmp #T_DO
    jeq begin_do
    cmp #T_RETURN
    jne transfer
    jsr save_request
    jsr expect_semi
    jsr restore_request
    lda #$60
    jsr emit_byte
    jmp body
end_block:
    lda frame_top+1
    cmp #>work_end
    bne @using
    lda frame_top
    bne @using
    lda #$60
    jsr emit_byte
    jsr finish_global
    jmp top
@using:
    jsr pop_control
    lda record_kind
    cmp #T_USING
    jne close_control
    lda record_value
    sta protected
    jmp body
using_block:
    jsr save_request
    jsr registers
    cmp #'{'
    jne syntax
    jsr restore_request
    lda #T_USING
    sta record_kind
    lda #0
    sta record_value+1
    lda protected
    sta record_value
    jsr push_control
    lda protected
    eor #$ff
    and reg_set
    and #1
    sta needs_a
    lda reg_set
    ora protected
    sta protected
    jmp body
; Shared nonempty register list. A returns first non-comma token.
registers:
    lda #0
    sta reg_set
@more:
    jsr token
    sec
    sbc #T_A
    cmp #3
    jcs syntax
    tax
    lda reg_bits,x
    bit reg_set
    jne operand_error
    ora reg_set
    sta reg_set
    jsr token
    cmp #','
    beq @more
    rts
entry_decl:
    lda entry_addr+1
    beq :+
    jmp name_error
:   jsr expect_name
    jsr lookup
    bcs :+
    jmp name_error
:   ldy #1
    lda (ptr),y
    cmp #T_PROC
    beq :+
    jmp name_error
:   iny
    lda (ptr),y
    sta entry_addr
    iny
    lda (ptr),y
    sta entry_addr+1
    jsr token
    cmp #';'
    beq :+
    jmp syntax
:
    jmp top
complete:
    lda entry_addr+1
    bne :+
    jmp name_error
:   ldx #0
@reset:
    lda __RESET_LOAD__,x
    sta reset,x
    inx
    cpx #<__RESET_SIZE__   ; zero low byte means 256 iterations
    bne @reset
    ldx #0
@runtime:
    lda __RUNTIME_LOAD__,x
    sta startup,x
    inx
    cpx #<__RUNTIME_SIZE__
    bne @runtime
    lda entry_addr
    sta entry_operand
    sta $3f08
    lda entry_addr+1
    sta entry_operand+1
    sta $3f09
    lda #<rts_stub
    sta nmi_operand
    lda #>rts_stub
    sta nmi_operand+1
    lda #<rti_stub
    sta $fffa
    lda #>rti_stub
    sta $fffb
    lda #<reset
    sta $fffc
    lda #>reset
    sta $fffd
    lda #<irq_stop
    sta $fffe
    lda #>irq_stop
    sta $ffff
    lda cursor
    sta $3f06
    lda cursor+1
    sta $3f07
    lda #0
    sta $3f0a
    sta $3f0b
    lda #1
    sta $3f03
.include "scalar.s"
.include "control.s"
.include "ram.s"
.include "emit.s"
.include "adapter.s"
.include "lexer.s"
.include "work.s"
.include "runtime.s"
