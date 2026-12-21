; Diagnostic only. Run the actual emitter, owner, publication and fatal paths.
.export _main
.import cc_init, cc_begin_owner, cc_complete_owner, cc_publish, cc_is_bound
.import cc_load_reg, cc_load_reg_byte, cc_arena, cc_name_len, cc_name, serial_out, halt
.importzp cc_status, cc_cursor, session_entry_sp, fe_compile_status
.segment "CODE"
_main:
    jsr cc_init
    lda #1
    sta cc_name_len
    lda #'f'
    sta cc_name
    ldx #7
    lda #$ed
:   sta cc_arena+$5ff8,x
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
.repeat 8,I
    lda cc_arena+$5ff8+I
    jsr serial_out
.endrepeat
    pla
    jmp halt

session:
    tsx
    stx session_entry_sp
.if ACTIVE
    jsr cc_begin_owner
.endif
    lda #<(cc_arena+$6000-LEFT)
    sta cc_cursor
    lda #>(cc_arena+$6000-LEFT)
    sta cc_cursor+1
    ldx #INDEX
.if BYTE_LOAD
    jsr cc_load_reg_byte
.else
    jsr cc_load_reg
.endif
    jsr cc_complete_owner       ; includes space for RTS, before freeze
    jsr cc_publish             ; unreachable on error
    clc
    rts
