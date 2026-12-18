; Experimental only: append byte-view entries to the unchanged runtime state.
; This is not a parser or a production implementation.
.include "../../../crates/vtlxx/6502/runtime/state.s"

.export experiment_load_low, experiment_load_high
.export experiment_store_low, experiment_store_high

.macro LOAD_BYTE name, offset
name:
    jsr rt_need_one
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    lda rt_stack,y
    tax
    lda rt_storage+offset,x
    sta rt_stack,y
    lda #0
    sta rt_stack+1,y
    rts
.endmacro

.macro STORE_BYTE name, offset
name:
    jsr rt_need_two
    ldx rt_lhs
    lda rt_rhs
    sta rt_storage+offset,x
    dec rt_depth
    dec rt_depth
    rts
.endmacro

LOAD_BYTE experiment_load_low, 0
LOAD_BYTE experiment_load_high, 256
STORE_BYTE experiment_store_low, 0
STORE_BYTE experiment_store_high, 256
