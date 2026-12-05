.setcpu "6502"
.export _main
.import fe_compile_only_external, fe_compile_only, fe_external_name_len, fe_external_name, fe_external_entry
.import rt_rng_state, serial_in, serial_out, halt
.segment "BSS"
driver: .res 2
.segment "CODE"
_main:
    lda #1
    sta fe_external_name_len
    lda #'a'
    sta fe_external_name
    jsr prepare
    jsr fe_compile_only_external
    bcc :+
    jmp bad
:
    sta driver
    stx driver+1
    jsr check
    bcc :+
    jmp bad
:
    jsr call_external
    lda $f001
    cmp #21
    bne bad
    lda #'b'
    sta fe_external_name
    jsr prepare
    jsr fe_compile_only_external
    bcs bad
    sta driver
    stx driver+1
    jsr check
    bcs bad
    jsr call_external
    lda $f001
    cmp #22
    bne bad
    ; The normal entry explicitly selects no request; no b definition exists.
    jsr prepare
    jsr fe_compile_only
    bcs bad
    sta driver
    stx driver+1
    jsr check
    bcs bad
    jsr serial_in
    bcs bad
    jsr serial_out
    lda #0
    jmp halt
prepare:
    lda #$a5
    sta rt_rng_state
    lda #$5a
    sta rt_rng_state+1
    lda #$79
    sta $f000
    lda #$86
    sta $f001
    rts
check:
    lda rt_rng_state
    cmp #$a5
    bne @bad
    lda rt_rng_state+1
    cmp #$5a
    bne @bad
    lda $f000
    cmp #$79
    bne @bad
    lda $f001
    cmp #$86
    bne @bad
    clc
    rts
@bad:
    sec
    rts
call_external:
    jmp (fe_external_entry)
bad:
    lda #99
    jmp halt
