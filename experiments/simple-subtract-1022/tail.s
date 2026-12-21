; Test-only, actual emitter, owner, completion/freeze, publication and status.
.setcpu "6502"
.export _main
.import cc_init, cc_begin_owner, cc_complete_owner, cc_publish, cc_is_bound
.import cc_load_reg, cc_push_const, cc_call, cc_store_reg, rt_sub
.import cc_arena, cc_name_len, cc_name, serial_out, halt
.importzp cc_status, cc_cursor, session_entry_sp, fe_compile_status
.if FAST
.import cc_sub_candidate, cc_sub_const, cc_sub_source
.endif
.segment "CODE"
_main:
    jsr cc_init
    lda #1
    sta cc_name_len
    lda #'f'
    sta cc_name
    ldx #23
    lda #$ed
:   sta cc_arena+$5fe8,x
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
.repeat 24,I
    lda cc_arena+$5fe8+I
    jsr serial_out
.endrepeat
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
    ldx #1
.if FAST
  .if ACTIVE
    jsr cc_sub_candidate
    bcc legacy
    stx cc_sub_source
  .else
    ; Exercise the real emitter entry, not just the preliminary owner check.
    stx cc_sub_source
  .endif
    lda #1
    ldx #0
    ldy #25
    jsr cc_sub_const
    jmp complete
.endif
legacy:
    jsr cc_load_reg
    lda #1
    ldx #0
    jsr cc_push_const
    lda #<rt_sub
    ldx #>rt_sub
    jsr cc_call
    ldx #25
    jsr cc_store_reg
complete:
    jsr cc_complete_owner
    jsr cc_publish
    clc
    rts
