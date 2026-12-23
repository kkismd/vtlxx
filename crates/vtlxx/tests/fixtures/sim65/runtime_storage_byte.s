.setcpu "6502"
.export _main
.import rt_init, rt_push, halt
.include "runtime_macros.inc"
.import rt_load_storage, rt_store_storage
.import rt_load_storage_low, rt_load_storage_high
.importzp rt_depth, rt_stack_lo, rt_stack_hi

.macro REQUIRE location, expected
    lda location
    cmp #expected
    beq :+
    lda #99
    jmp halt
:
.endmacro

.segment "CODE"
_main:
    jsr rt_init
    PUSH $1357             ; sentinel below all operands
    PUSH $00ff
    PUSH $abcd
    jsr rt_store_storage
    PUSH $0000
    PUSH $1234
    jsr rt_store_storage
    PUSH $ffff             ; alias 255, zero-extended high read
    jsr rt_load_storage_high
    REQUIRE rt_depth, 2
    REQUIRE rt_stack_lo+1, $ab
    REQUIRE rt_stack_hi+1, 0
    PUSH $0100             ; alias zero; full-width read remains unchanged
    jsr rt_load_storage
    REQUIRE rt_stack_lo+2, $34
    REQUIRE rt_stack_hi+2, $12
    REQUIRE rt_stack_lo, $57
    REQUIRE rt_stack_hi, $13

    ; Independent examples. Keep one sentinel below each operation.
    jsr rt_init
    PUSH $1357
    PUSH 128
    jsr rt_load_storage_low
    REQUIRE rt_depth, 2
    REQUIRE rt_stack_lo+1, 0
    REQUIRE rt_stack_hi+1, 0
    dec rt_depth
    PUSH 128
    jsr rt_load_storage_high
    REQUIRE rt_stack_lo+1, 0
    REQUIRE rt_stack_hi+1, 0
    dec rt_depth

    ; Set adjacent cells via ordinary whole-cell storage.
    PUSH 127
    PUSH $1234
    jsr rt_store_storage
    PUSH 128
    PUSH $abcd
    jsr rt_store_storage
    PUSH 1
    PUSH $5678
    jsr rt_store_storage

    PUSH $017f              ; low-byte address 127, upper byte nonzero
    jsr rt_load_storage_low
    REQUIRE rt_depth, 2
    REQUIRE rt_stack_lo+1, $34
    REQUIRE rt_stack_hi+1, 0
    dec rt_depth
    PUSH 128
    jsr rt_load_storage_high
    REQUIRE rt_depth, 2
    REQUIRE rt_stack_lo+1, $ab
    REQUIRE rt_stack_hi+1, 0
    dec rt_depth
    PUSH 257                ; alias 1
    jsr rt_load_storage_low
    REQUIRE rt_stack_lo+1, $78
    REQUIRE rt_stack_hi+1, 0
    dec rt_depth

    ; Read replaces the index at full depth, leaving all 15 lower cells.
    jsr rt_init
    PUSH 128
    PUSH $abcd
    jsr rt_store_storage
    .repeat 15, I
        PUSH ($1200 + I)
    .endrepeat
    PUSH 128
    jsr rt_load_storage_high
    REQUIRE rt_depth, 16
    REQUIRE rt_stack_lo+15, $ab
    REQUIRE rt_stack_hi+15, 0
    .repeat 15, I
        REQUIRE rt_stack_lo+I, I
        REQUIRE rt_stack_hi+I, $12
    .endrepeat
    DONE
