.setcpu "6502"
.export _main
.import rt_init, rt_push, rt_load_storage, rt_store_storage, halt
.import experiment_load_low, experiment_load_high
.import experiment_store_low, experiment_store_high
.importzp rt_depth, rt_stack

.macro PUSH value
    lda #<value
    ldx #>value
    jsr rt_push
.endmacro

.macro REQUIRE location, value
    lda location
    cmp #value
    beq :+
    lda #1
    jmp halt
:
.endmacro

.segment "CODE"
_main:
    jsr rt_init
.if CASE = 1
    ; No operands: existing rt_need_one must terminate with underflow.
    jsr experiment_load_low
    lda #90
    jmp halt
.elseif CASE = 2
    ; Only one operand: existing rt_need_two must terminate with underflow.
    PUSH 127
    jsr experiment_store_high
    lda #91
    jmp halt
.else
    PUSH $1357             ; sentinel below all operands
    PUSH $00ff
    PUSH $abcd
    jsr rt_store_storage
    PUSH $0000
    PUSH $1234
    jsr rt_store_storage
    PUSH $ffff             ; alias 255, zero-extended high read
    jsr experiment_load_high
    REQUIRE rt_depth, 2
    REQUIRE rt_stack+2, $ab
    REQUIRE rt_stack+3, 0
    PUSH $0100             ; alias zero; store only low eight bits
    PUSH $01ff
    jsr experiment_store_low
    REQUIRE rt_depth, 2
    PUSH $0000
    jsr rt_load_storage
    REQUIRE rt_stack+4, $ff
    REQUIRE rt_stack+5, $12
    PUSH $00ff
    PUSH $0100
    jsr experiment_store_high
    PUSH $ffff
    jsr rt_load_storage
    REQUIRE rt_stack+6, $cd
    REQUIRE rt_stack+7, 0
    REQUIRE rt_stack, $57
    REQUIRE rt_stack+1, $13

    ; Independent examples. Keep one sentinel below each operation.
    jsr rt_init
    PUSH $1357
    PUSH 128
    jsr experiment_load_low
    REQUIRE rt_depth, 2
    REQUIRE rt_stack+2, 0
    REQUIRE rt_stack+3, 0
    dec rt_depth
    PUSH 128
    jsr experiment_load_high
    REQUIRE rt_stack+2, 0
    REQUIRE rt_stack+3, 0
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
    jsr experiment_load_low
    REQUIRE rt_depth, 2
    REQUIRE rt_stack+2, $34
    REQUIRE rt_stack+3, 0
    dec rt_depth
    PUSH 128
    jsr experiment_load_high
    REQUIRE rt_depth, 2
    REQUIRE rt_stack+2, $ab
    REQUIRE rt_stack+3, 0
    dec rt_depth
    PUSH 257                ; alias 1
    jsr experiment_load_low
    REQUIRE rt_stack+2, $78
    REQUIRE rt_stack+3, 0
    dec rt_depth

    ; Four independently observed writes, including both high-bit values.
    PUSH 127
    PUSH 0
    jsr experiment_store_low
    REQUIRE rt_depth, 1
    PUSH 127
    jsr rt_load_storage
    REQUIRE rt_stack+2, $00
    REQUIRE rt_stack+3, $12
    dec rt_depth

    PUSH 128
    PUSH 255
    jsr experiment_store_high
    REQUIRE rt_depth, 1
    PUSH 128
    jsr rt_load_storage
    REQUIRE rt_stack+2, $cd
    REQUIRE rt_stack+3, $ff
    dec rt_depth
    PUSH 127                ; adjacent cell survived the write at 128
    jsr rt_load_storage
    REQUIRE rt_stack+2, $00
    REQUIRE rt_stack+3, $12
    dec rt_depth

    PUSH 257                ; alias 1; preserve existing low byte
    PUSH 256
    jsr experiment_store_high
    REQUIRE rt_depth, 1
    PUSH 1
    jsr rt_load_storage
    REQUIRE rt_stack+2, $78
    REQUIRE rt_stack+3, $00
    dec rt_depth

    PUSH 127
    PUSH $ffff
    jsr experiment_store_low
    REQUIRE rt_depth, 1
    PUSH 127
    jsr rt_load_storage
    REQUIRE rt_stack+2, $ff
    REQUIRE rt_stack+3, $12
    dec rt_depth
    ; The write at 127 must not alter its adjacent cell 128.
    PUSH 128
    jsr rt_load_storage
    REQUIRE rt_stack+2, $cd
    REQUIRE rt_stack+3, $ff
    dec rt_depth
    REQUIRE rt_depth, 1
    REQUIRE rt_stack, $57
    REQUIRE rt_stack+1, $13
    lda #0
    jmp halt
.endif
