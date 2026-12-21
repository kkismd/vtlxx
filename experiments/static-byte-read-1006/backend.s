; Private backend caller. The normal ABI cannot reach depth 0 after a real
; index push; enter the actual emitted code with independent machine state.
.setcpu "6502"
.export _main
.import cc_init, cc_begin_owner, cc_complete_owner, cc_publish, cc_is_bound
.import cc_static_read, cc_static_start, cc_static_length, cc_arena
.import cc_name_len, cc_name, serial_out, halt
.importzp cc_status, cc_cursor, session_entry_sp, fe_compile_status
.importzp rt_depth, rt_stack
.ifndef DEPTH
DEPTH = 0
IX = $00fa
BASE_OFF = $4023
.endif
base = cc_arena+BASE_OFF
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
    ; No language binding is needed by the test entry. Compile scratch is
    ; dead. Jump to the generated read without an index (must not continue).
    lda #DEPTH
    sta rt_depth
    lda #<IX
    sta rt_stack
    lda #>IX
    sta rt_stack+1
    jsr cc_arena+$6000-LEFT
    lda #$5a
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
    jsr cc_static_read
    jsr cc_complete_owner
    jsr cc_publish
    clc
    rts
