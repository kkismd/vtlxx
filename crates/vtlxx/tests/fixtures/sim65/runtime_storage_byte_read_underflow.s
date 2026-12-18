.setcpu "6502"
.export _main
.import rt_init, rt_push, halt
.include "runtime_macros.inc"
.import rt_load_storage_low

.segment "CODE"
_main:
    jsr rt_init
    jsr rt_load_storage_low
    ; Return instead of aborting must not look like underflow.
    lda #99
    jmp halt
