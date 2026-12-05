.setcpu "6502"
.export _main
.import fe_compile_only, rt_init, rt_rng_state, serial_in, serial_out, halt
.importzp fe_compile_status, cc_status, sp

.segment "BSS"
driver: .res 2
saved_s: .res 1
saved_sp: .res 2

.segment "CODE"
_main:
    lda sp
    sta saved_sp
    lda sp+1
    sta saved_sp+1
    lda #$a5
    sta rt_rng_state
    lda #$5a
    sta rt_rng_state+1
    lda #$c3
    pha
    tsx
    stx saved_s
    jsr fe_compile_only
    sta driver
    stx driver+1
    php
    tsx
    inx                     ; account for the saved status byte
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
    lda rt_rng_state
    ora rt_rng_state+1
    bne bad
    jsr call_driver         ; actual destination is the returned A/X
    jsr serial_in           ; source framing must leave runtime input untouched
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
    lda fe_compile_status
    cmp #4
    bne frontend_failure
    lda cc_status
    clc
    adc #32
    jmp halt
frontend_failure:
    clc
    adc #64
    jmp halt
bad_stack:
    pla                     ; discard saved status
bad:
    lda #99
    jmp halt
check_sentinel:
    lda sp
    cmp saved_sp
    bne sentinel_bad
    lda sp+1
    cmp saved_sp+1
    bne sentinel_bad
    lda rt_rng_state
    cmp #$a5
    bne sentinel_bad
    lda rt_rng_state+1
    cmp #$5a
    bne sentinel_bad
    clc
    rts
sentinel_bad:
    sec
    rts
call_driver:
    jmp (driver)
