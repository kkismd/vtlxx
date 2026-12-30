; Only simple-transfer parsing calls mmio_read / mmio_write. Ordinary value
; resolution rejects these tags, so calls, conditions, width operations and
; ALU operands cannot promote a port into a general-purpose byte.
mmio_decl:
    jsr token
    sec
    sbc #T_READ
    cmp #3
    jcs syntax
    adc #K_IO_R             ; C clear, keywords read/write/readwrite are consecutive
    sta record_kind
    jsr new_name
    jsr begin_global        ; keep spelling outside the published range
    jsr token
    cmp #'='
    jne syntax
    jsr token
    jsr resolve_source
    cmp #O_IMM
    jne operand_error
    ldx src_value
    lda src_value+1
    cmp #$20
    beq @ppu
    cmp #$40
    jne operand_error
    cpx #$18
    jcs operand_error
    cpx #$09
    jeq operand_error
    cpx #$0d
    jeq operand_error
    cpx #$15
    lda #2
    bcc @mask
    lda #3
    bne @mask
@ppu:
    cpx #8
    jcs operand_error
    lda ppu_directions,x
@mask:
    eor #$ff
    and #3
    and record_kind
    jne operand_error
    ; Compare only published globals; current record at global_end is pending.
    lda #<records
    sta ptr
    lda #>records
    sta ptr+1
@scan:
    lda ptr
    cmp global_end
    bne @record
    lda ptr+1
    cmp global_end+1
    beq @publish
@record:
    ldy #1
    lda (ptr),y
    cmp #K_IO_R
    bcc @next
    and record_kind
    and #3
    beq @next
    iny
    lda (ptr),y
    cmp src_value
    bne @next
    iny
    lda (ptr),y
    cmp src_value+1
    jeq operand_error        ; address token of the overlapping declaration
@next:
    advance_record @scan
@publish:
    ldy #2
    lda src_value
    sta (global_end),y
    iny
    lda src_value+1
    sta (global_end),y
    jsr expect_semi
    jsr finish_global
    jmp top
ppu_directions: .byte 2,2,1,2,3,2,2,3

; Construct a fixed absolute descriptor only after direction validation. This
; descriptor is private to the existing simple-transfer R/W/C check + emitter.
port_address:
    ldy #2
    lda (ptr),y
    sta $00,x
    iny
    lda (ptr),y
    sta $01,x
    lda #0
    sta $02,x
    rts
mmio_write:
    cmp #K_IO_R
    jeq operand_error
    ldx #dst_addr
    jsr port_address
    lda #O_RAM
    sta dst_kind
    jsr token
    cmp #'='
    beq @source
    cmp #'['
    jeq operand_error
    cmp #T_INC
    jeq operand_error
    cmp #T_DEC
    jeq operand_error
    jmp syntax
@source:
    jsr token
    cmp #T_WIDEN
    bcc :+
    cmp #T_HI+1
    jcc operand_error       ; only a simple byte, not a width operation
:   jsr byte_operand        ; no MMIO, word, proc or conversion here
    sta src_kind
    jmp mmio_end
mmio_read:
    cmp #K_IO_W
    jeq operand_error
    lda dst_kind
    jsr is_word_memory
    jeq operand_error
    ldx #src_value
    jsr port_address
    lda #O_RAM
    sta src_kind
mmio_end:
    jsr token
    cmp #';'
    jeq simple_transfer
    cmp #'['
    jeq operand_error
    cmp #T_WADD
    jeq operand_error
    ldx #6
@op:cmp alu_tokens,x         ; recognized operation, invalid MMIO operand
    jeq operand_error
    dex
    bpl @op
    jmp syntax              ; e.g. missing ';' at EOF
