.setcpu "6502"
.export _main
.import rt_init, rt_push, rt_store_reg
.import rt_load_storage, rt_store_storage, rt_print_number
.importzp rt_depth, rt_regs
.import serial_out, halt
.include "runtime_macros.inc"

.macro PUSH_REG number
    lda rt_regs + 2 * number
    ldx rt_regs + 2 * number + 1
    jsr rt_push
.endmacro

.segment "CODE"
_main:
    jsr rt_init

    PUSH_REG 0
    jsr rt_print_number
    SEP
    PUSH_REG 25
    jsr rt_print_number
    SEP
    PUSH 0
    jsr rt_load_storage
    jsr rt_print_number
    SEP
    PUSH 127
    jsr rt_load_storage
    jsr rt_print_number
    SEP

    PUSH 4660
    ldx #0
    jsr rt_store_reg
    PUSH_REG 0
    jsr rt_print_number
    SEP
    PUSH 22136
    ldx #25
    jsr rt_store_reg
    PUSH_REG 25
    jsr rt_print_number
    SEP

    PUSH 127
    PUSH 4660
    jsr rt_store_storage
    PUSH 127
    jsr rt_load_storage
    jsr rt_print_number
    SEP
    PUSH 128
    PUSH 22136
    jsr rt_store_storage
    PUSH 128
    jsr rt_load_storage
    jsr rt_print_number
    SEP
    PUSH 384
    jsr rt_load_storage
    jsr rt_print_number
    SEP
    PUSH_REG 0
    jsr rt_print_number
    SEP
    PUSH_REG 25
    jsr rt_print_number
    SEP
    lda rt_depth
    beq @before_reinit_empty
    lda #9
    jmp halt
@before_reinit_empty:

    ; One initializer must clear every runtime state owner for a new run.
    jsr rt_init
    PUSH_REG 0
    jsr rt_print_number
    SEP
    PUSH_REG 25
    jsr rt_print_number
    SEP
    PUSH 0
    jsr rt_load_storage
    jsr rt_print_number
    SEP
    PUSH 127
    jsr rt_load_storage
    jsr rt_print_number
    lda rt_depth
    beq @empty
    lda #9
    jmp halt
@empty:
    DONE
