.setcpu "6502"
.export _main
.import rt_init, rt_push, halt
.include "runtime_macros.inc"
.import rt_store_storage_high

.segment "CODE"
_main:
    jsr rt_init
    PUSH 127
    jsr rt_store_storage_high
    ; Return instead of aborting must not look like underflow.
    lda #99
    jmp halt
