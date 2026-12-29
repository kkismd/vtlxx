.setcpu "6502"
.include "front.inc"
.segment "ZEROPAGE": zeropage
cursor: .res 2
entry_addr: .res 2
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
    lda #$82
    sta cursor+1
top:
    jsr token
    cmp #T_PROC
    beq procedure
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
procedure:
    jsr expect_name
    jsr lookup
    bcs name_error
    lda #T_PROC
    sta record_kind
    lda cursor
    sta record_value
    lda cursor+1
    sta record_value+1
    jsr begin_global
    jsr token
    cmp #'('
    bne syntax
    jsr token
    cmp #')'
    bne syntax
    jsr token
    cmp #'{'
    bne syntax
@body:
    jsr token
    cmp #'}'
    beq @end
    cmp #T_RETURN
    bne syntax
    ; record_value has already been copied to the pending global.
    lda token_at
    sta record_value
    lda token_at+1
    sta record_value+1
    jsr token
    cmp #';'
    bne syntax
    lda record_value  ; PRG capacity failure belongs to the return request
    sta token_at
    lda record_value+1
    sta token_at+1
    lda #$60
    jsr emit_byte
    jmp @body
@end:
    lda #$60            ; ordinary fallthrough, also after explicit returns
    jsr emit_byte
    jsr finish_global   ; only now visible to lookup
    jmp top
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
.include "emit.s"
.include "adapter.s"
.include "lexer.s"
.include "work.s"
.include "runtime.s"
