; Standalone task bodies for case 14. No scheduler modifications.
entry0:
    jsr inner0
after_inner0:
    rts
inner0:
    PUSH_CELL $1234
    ldx #0
    jsr rt_store_reg
    PUSH_CELL 7
    PUSH_CELL $5678
    jsr rt_store_storage
    PUSH_CELL 1
    jsr coop_wait
resume0:
    ldx #0
    jsr rt_load_reg
saw_a0:
    dec rt_depth
    PUSH_CELL 7
    jsr rt_load_storage
saw_storage0:
    dec rt_depth
    PUSH_CELL 1
    jsr coop_wait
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
    PUSH_CELL 1
    jsr coop_wait
again0:
    PUSH_CELL 7
    PUSH_CELL $bef1
    jsr rt_store_storage
    rts
entry1:
appear:
    jsr inner1
after_inner1:
    PUSH_CELL 30
    jsr coop_wait
battle:
    rts
inner1:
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
    PUSH_CELL 60
    jsr coop_wait
resume1:
landing:
    rts
