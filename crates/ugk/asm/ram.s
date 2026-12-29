; Declarations never emit initialization. The symbol remains pending through ';'
; and the full allocation check; the physical cursors outlive local names.
object_decl:
    stx alloc_local
    ldx #0
    stx alloc_zp
    stx alloc_n+1
    inx
    stx alloc_n
    cmp #T_ZP
    bne @kind
    stx alloc_zp
    jsr token
    cmp #T_BYTE
    beq @kind
    cmp #T_WORD
    jne syntax
@kind:
    sta record_kind
    jsr expect_name
    lda alloc_local
    beq :+
    jsr lookup_local
    jmp @duplicate
:   jsr lookup_global
@duplicate:
    jcs name_error
    jsr save_request
    jsr token
    ldx record_kind
    cpx #T_OAM
    bne @normal
    cmp #';'
    jne syntax
    jsr restore_request
    lda oam_used
    jne name_error
    inc oam_used
    ldx #K_OAM
    stx record_kind
    ldx #0
    stx alloc_n
    stx record_value
    inx
    stx alloc_n+1
    inx
    stx record_value+1
    jsr reserve_object
    jmp @metadata
@normal:
    cmp #';'
    beq @scalar
    cmp #'['
    jne syntax
    lda #K_BYTES
    cpx #T_WORD
    bne :+
    lda #K_WORDS
:   sta record_kind
    jsr reserve_object       ; brackets can contain another name; save spelling now
    jsr token
    jsr resolve_source
    cmp #O_IMM
    jne operand_error
    ldx src_value
    lda src_value+1
    beq @small
    cmp #1
    jne operand_error
    cpx #0
    jne operand_error
    beq @length
@small:
    cpx #0
    jeq operand_error
@length:
    stx alloc_n
    sta alloc_n+1
    jsr token
    cmp #']'
    jne syntax
    jsr expect_semi
    jmp @allocate
@scalar:
    jsr reserve_object
@allocate:
    jsr restore_request
    lda alloc_n
    sta alloc_size
    lda alloc_n+1
    sta alloc_size+1
    ldx record_kind
    cpx #T_WORD
    beq :+
    cpx #K_WORDS
    bne @region
:   asl alloc_size
    rol alloc_size+1
@region:
    ldx #ram_next
    ldy #8                  ; exclusive physical end $0800
    lda alloc_zp
    beq :+
    ldx #zp_next
    ldy #1                  ; exclusive physical end $0100
:   sty limit+1
    ldy #2
    lda $00,x
    sta (alloc_rec),y
    clc
    adc alloc_size
    sta $00,x
    iny
    lda $01,x
    sta (alloc_rec),y
    adc alloc_size+1
    sta $01,x               ; cursor <= $0800 and request <=512: cannot wrap u16
    cmp limit+1
    bcc @metadata
    bne @full
    lda $00,x
    beq @metadata
@full:
    lda #7
    cpx #ram_next
    beq :+
    lda #6
:   jmp diagnose
@metadata:
    lda record_kind
    cmp #K_BYTES
    bcc @publish
    cmp #K_OAM+1
    bcs @publish
    jsr set_object_length
@publish:
    lda alloc_local
    jeq finish_global
    jmp finish_local

; Shared RAM/OAM/ROM record trailer on a still-unpublished object.
set_object_length:
    ldy #0
    lda (alloc_rec),y
    clc
    adc #header
    tay
    lda alloc_n
    sta (alloc_rec),y
    iny
    lda alloc_n+1
    sta (alloc_rec),y
    rts

reserve_object:
    jsr restore_request
    lda name_top
    sta alloc_rec
    lda name_top+1
    sta alloc_rec+1
    lda alloc_local
    jeq begin_global
    jmp begin_local
