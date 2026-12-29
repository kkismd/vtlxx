; Global, read-only byte payloads interleave with completed procedures at cursor.
; Keep just the ordinary array record and a 16-bit count. The pending record
; is outside lookup's published range even when an item resolves another name.
rom_decl:
    jsr new_name
    lda #K_ROM
    sta record_kind
    lda cursor
    sta record_value
    lda cursor+1
    sta record_value+1
    ldx #0
    stx alloc_local
    stx alloc_n
    stx alloc_n+1
    jsr reserve_object
    jsr token
    cmp #'='
    jne syntax
    jsr token
    cmp #'"'
    beq @string
    cmp #'{'
    jne syntax
    jsr token
    cmp #'}'
    jeq operand_error
@item:
    jsr resolve_source
    cmp #O_IMM
    jne operand_error
    lda src_value+1
    jne operand_error
    lda src_value
    jsr @append
    jsr token
    cmp #'}'
    beq @end
    cmp #','
    jne syntax
    jsr token
    jmp @item               ; '}' after a comma is not an item
@string:
    jsr mark                ; byte position, including a 257th byte or closing quote
    jsr string_byte
    bcs @end
    jsr @append
    jmp @string
@end:
    lda alloc_n
    ora alloc_n+1
    jeq operand_error
    jsr expect_semi
    jsr set_object_length
    jsr finish_global
    jmp top
@append:
    ldx alloc_n+1           ; high byte 1 means 256 bytes already emitted
    jne operand_error
    inc alloc_n
    bne :+
    inc alloc_n+1
:   jmp emit_byte           ; user_end and its exclusive upper bound stay centralized
