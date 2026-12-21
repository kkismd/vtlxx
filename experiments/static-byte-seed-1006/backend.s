; Private isolated emitter caller. Observe exact arena tail and publication.
.setcpu "6502"
.export _main
.import cc_init, cc_begin_owner, cc_complete_owner, cc_publish, cc_is_bound
.import cc_byte_static, cc_byte_operand, cc_static_start, cc_static_length, cc_arena
.import cc_name_len, cc_name, serial_out, halt
.importzp cc_status, cc_cursor, session_entry_sp, fe_compile_status
.importzp rt_depth, rt_regs
base = cc_arena+$40ed
.segment "CODE"
_main:
    jsr cc_init
    lda #1
    sta cc_name_len
    lda #'f'
    sta cc_name
    lda #$ed
    ldx #39
:   sta cc_arena+$6000-40,x
    dex
    bpl :-
    jsr session
    lda #0
    bcc :+
    lda fe_compile_status
    ora #$80
:   pha
    lda cc_status
    jsr serial_out
    jsr cc_is_bound
    lda #0
    rol a
    jsr serial_out
.repeat 40,I
    lda cc_arena+$6000-40+I
    jsr serial_out
.endrepeat
.if RUN
    lda #16
    sta rt_depth
    lda #INDEX
    sta rt_regs+51
    lda #$8e
    sta base+INDEX
    ldx #$6d
    ldy #$b2
    jsr cc_arena+$6000-LEFT
    ; Observe the generated result and register values before serial_out.
    pha
    tya
    pha
    txa
    jsr serial_out
    pla
    jsr serial_out
    pla
    jsr serial_out
    lda rt_depth
    jsr serial_out
.endif
    pla
    jmp halt
session:
    tsx
    stx session_entry_sp
    lda #<(cc_arena+$6000-LEFT)
    sta cc_cursor
    lda #>(cc_arena+$6000-LEFT)
    sta cc_cursor+1
.if ACTIVE
    jsr cc_begin_owner
.endif
    lda #<base
    sta cc_static_start
    lda #>base
    sta cc_static_start+1
    lda #<LEN
    sta cc_static_length
    lda #>LEN
    sta cc_static_length+1
.if DYNAMIC
    lda #25
    ldx #1
.else
    lda #INDEX
    ldx #$ff
.endif
    sta cc_byte_operand
    stx cc_byte_operand+1
    jsr cc_byte_static
    jsr cc_complete_owner
    jsr cc_publish
    clc
    rts
