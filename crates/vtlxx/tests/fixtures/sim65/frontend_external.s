.setcpu "6502"
.export _main
.import fe_compile_only_external, fe_external_name_len, fe_external_name, fe_external_entry
.import rt_init, rt_rng_state, serial_in, serial_out, halt
.importzp fe_compile_status, cc_status, sp

.segment "BSS"
driver: .res 2
saved_s: .res 1
saved_sp: .res 2

.segment "CODE"
_main:
    jsr serial_in
    bcc :+
    jmp bad
:
    sta fe_external_name_len
    ldx #0
@name:
    txa
    pha
    jsr serial_in
    bcc :+
    jmp bad
:
    tay
    pla
    tax
    tya
    sta fe_external_name,x
    inx
    cpx #8
    bne @name
    lda sp
    sta saved_sp
    lda sp+1
    sta saved_sp+1
    lda #$a5
    sta rt_rng_state
    lda #$5a
    sta rt_rng_state+1
    lda #$79
    sta $f000
    lda #$86
    sta $f001
    lda #$c3
    pha
    tsx
    stx saved_s
    jsr fe_compile_only_external
    sta driver
    stx driver+1
    php
    tsx
    inx
    cpx saved_s
    bne bad_stack
    plp
    bcs failed
    pla
    cmp #$c3
    bne bad
    jsr check_sentinel
    bcs bad
    jsr rt_init
    lda #0
    sta $f000
    sta $f001
    jsr call_driver
    lda $f000
    cmp #11
    bne bad
    lda $f001
    bne bad
    jsr call_external
    lda $f000
    jsr serial_out
    lda $f001
    jsr serial_out
    jsr serial_in
    bcs bad
    jsr serial_out
    lda #0
    jmp halt
failed:
    pla
    cmp #$c3
    bne bad
    jsr check_sentinel
    bcs bad
    ; Observe the next source/transport byte on failure, if available.
    jsr serial_in
    bcs :+
    jsr serial_out
:
    lda fe_compile_status
    cmp #4
    bne :+
    lda cc_status
    clc
    adc #32
    jmp halt
:
    clc
    adc #64
    jmp halt
bad_stack:
    pla
bad:
    lda #99
    jmp halt
check_sentinel:
    lda $f000
    cmp #$79
    bne @bad
    lda $f001
    cmp #$86
    bne @bad
    lda sp
    cmp saved_sp
    bne @bad
    lda sp+1
    cmp saved_sp+1
    bne @bad
    lda rt_rng_state
    cmp #$a5
    bne @bad
    lda rt_rng_state+1
    cmp #$5a
    bne @bad
    clc
    rts
@bad:
    sec
    rts
call_driver:
    jmp (driver)
call_external:
    jmp (fe_external_entry)
