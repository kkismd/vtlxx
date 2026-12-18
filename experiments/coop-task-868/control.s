; #921: two ordinary state machines, frame counters wrap modulo 256.
; Each deadline is polled within 128 ticks; the signed difference is valid.
.import rt_push, rt_store_reg, rt_load_reg, rt_store_storage, rt_load_storage, tick
.importzp rt_depth
.export coop_start
.segment "BSS"
game: .res 1
scene: .res 1
due_g: .res 1
due_s: .res 1
.segment "CODE"
.macro PUSH_CELL value
 lda #<value
 ldx #>value
 jsr rt_push
.endmacro
.macro waitfor ticks, deadline, state
 lda tick
 clc
 adc #ticks
 sta deadline
 inc state
.endmacro
coop_start:
 lda #0
 sta game
 sta scene
 jmp entry0
idle:
 lda tick
:
 cmp tick
 beq :-
frame:
 lda tick
 sec
 sbc due_s
 bmi check_game
 ldx scene
 cpx #1
 beq landing
 cpx #2
 beq battle
check_game:
 lda tick
 sec
 sbc due_g
 bmi idle
 ldx game
 cpx #1
 beq resume0
 cpx #2
 bne :+
 jmp second0
:
 cpx #3
 bne :+
 jmp again0
:
 jmp idle
landing:
 waitfor 30,due_s,scene
 jmp check_game
battle:
 rts
entry0:
    PUSH_CELL $1234
    ldx #0
    jsr rt_store_reg
    PUSH_CELL 7
    PUSH_CELL $5678
    jsr rt_store_storage
 waitfor 1,due_g,game
 jmp entry1
resume0:
    ldx #0
    jsr rt_load_reg
saw_a0:
    dec rt_depth
    PUSH_CELL 7
    jsr rt_load_storage
saw_storage0:
    dec rt_depth
 waitfor 1,due_g,game
 jmp frame
second0:
    PUSH_CELL 7
    PUSH_CELL $bef0
    jsr rt_store_storage
    ; Simulated busy game update, preserving one frame before landing.
    lda tick
    clc
    adc #58
:
    cmp tick
    bne :-
 waitfor 1,due_g,game
 jmp frame
again0:
    PUSH_CELL 7
    PUSH_CELL $bef1
    jsr rt_store_storage
 inc game
 jmp frame
entry1:
    ldx #0
    jsr rt_load_reg
saw_a1:
    dec rt_depth
    PUSH_CELL 7
    jsr rt_load_storage
saw_storage1:
    dec rt_depth
    PUSH_CELL $abcd
    ldx #0
    jsr rt_store_reg
    PUSH_CELL 7
    PUSH_CELL $beef
    jsr rt_store_storage
    lda tick
    clc
    adc #2
:
    cmp tick
    bne :-
 waitfor 60,due_s,scene
 jmp frame
