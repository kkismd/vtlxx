; #917: private checked wait, still fixed four-dispatch continuation.
.setcpu "6502"
.export coop_start, coop_dispatch, coop_next, coop_done, coop_wait
.export scheduler_sp, task_sp, stage, pending, received, reason
.export saw_a0, saw_storage0, saw_a1, saw_storage1
.import rt_push, rt_load_reg, rt_store_reg, rt_load_storage, rt_store_storage, halt
.importzp rt_depth, rt_stack
.macpack longbranch

.macro PUSH_CELL value
    lda #<(value)
    ldx #>(value)
    jsr rt_push
.endmacro

.macro REQUIRE_EMPTY code
    lda rt_depth
    beq :+
    lda #code
    jmp fail
:
.endmacro
.export entry0, entry1, inner0, inner1, resume0, resume1
.export after_inner0, after_inner1, finish0, finish1, restore_task

.segment "BSS"
scheduler_sp: .res 1
task_sp:      .res 2
stage:        .res 1
pending:      .res 1
received:     .res 1
reason:       .res 1
.export slot_state, remaining, selected, last_tick, scheduler_update, sampled, updated
slot_state: .res 2 ; 0 fresh, 1 running, 2 waiting, 3 ready, 4 done
remaining: .res 2
selected: .res 1
last_tick: .res 1
snapshot: .res 1
elapsed: .res 1

.segment "CODE"
coop_start:
    REQUIRE_EMPTY 1
    tsx
    stx scheduler_sp
    lda #0
    sta stage
    sta slot_state
    sta slot_state+1
    sta remaining
    sta remaining+1
    sta pending
    lda tick
    sta last_tick
.if CASE = 10
    ; Test-only caller, no dispatch or task-SP manipulation.
@probe:
    jsr scheduler_update
    jmp @probe
.endif
.if CASE >= 11
    ldx #1
    stx selected             ; next scan begins with slot zero
.endif
coop_dispatch:
.if CASE >= 11
    lda selected
    eor #1
    tax
    ldy #2
@scan:
    lda slot_state,x
    beq @fresh
    cmp #3
    beq @ready
    txa
    eor #1
    tax
    dey
    bne @scan
    lda slot_state
    and slot_state+1
    cmp #4                   ; only DONE has bit 2
    jeq coop_done
    jsr scheduler_update
    jmp coop_dispatch
@fresh:
    stx selected
    lda #1
    sta slot_state,x
    cpx #0
    beq launch0
    jmp launch1
@ready:
    stx selected
    lda #1
    sta slot_state,x
    lda task_sp,x
    tax
.else
    lda stage
    cmp #4
    beq coop_done
    and #1
    tax
    stx selected
    lda #1
    sta slot_state,x
    lda #0
    sta remaining,x
    lda stage
    beq launch0
    cmp #1
    beq launch1
    and #1
    tay
    ldx task_sp,y
.endif
    txs
restore_task:
    rts
launch0:
.if CASE = 8
    PUSH_CELL 1
.endif
    REQUIRE_EMPTY 8
    ldx #$df
    txs
    jsr entry0
finish0:
    REQUIRE_EMPTY 7
    jmp finish_task
launch1:
    REQUIRE_EMPTY 8
    ldx #$3f
    txs
    jsr entry1
finish1:
    REQUIRE_EMPTY 7
    jmp finish_task
coop_done:
.if CASE = 9
    PUSH_CELL 1
.endif
    REQUIRE_EMPTY 9
    rts

; (n --), valid only with exactly one positive byte-sized Cell.
coop_wait:
    lda rt_depth
    jeq wait_underflow
    cmp #1
    jne wait_excess
    lda rt_stack+1
    jmi wait_negative
    jne wait_too_large
    lda rt_stack
    jeq wait_zero
    sta pending
    dec rt_depth
    tsx
    txa
    ldx selected
    sta task_sp,x
finish_task:
    ldx scheduler_sp
    txs
    jmp coop_next
coop_next:
    jsr scheduler_update
    lda received
    bne :+
    ldx selected
    lda #4
    sta slot_state,x
:
.if CASE < 11
    inc stage
.endif
    jmp coop_dispatch

; Called on scheduler SP. With pending=0 this is a pure time service.
scheduler_update:
    lda tick
sampled:
    sta snapshot
    sec
    sbc last_tick
    sta elapsed
    ldx #1
@slot:
    lda slot_state,x
    cmp #2
    bne @next
    lda remaining,x
    sec
    sbc elapsed
    bcc @ready
    bne @save
@ready:
    lda #3
    sta slot_state,x
    lda #0
@save:
    sta remaining,x
@next:
    dex
    bpl @slot
    lda snapshot
    sta last_tick
    lda pending
    sta received
    beq updated
    ldx selected
    sta remaining,x
    lda #2
    sta slot_state,x
    lda #0
    sta pending
updated:
    rts

wait_underflow:
    lda #2
    bne fail
wait_excess:
    lda #3
    bne fail
wait_zero:
    lda #4
    bne fail
wait_negative:
    lda #5
    bne fail
wait_too_large:
    lda #6
fail:
    sta reason
    jmp halt

.import tick
.if CASE = 14
.include "workload.inc"
.else
entry0:
    jsr inner0
after_inner0:
    rts
inner0:
    ; Instrumentation workload: let a real NMI interrupt this task.
    lda tick
@tick0:
    cmp tick
    beq @tick0
    PUSH_CELL $1234
    ldx #0
    jsr rt_store_reg
    PUSH_CELL 7
    PUSH_CELL $5678
    jsr rt_store_storage
.if CASE = 2
    ; leave empty
.elseif CASE = 3
    PUSH_CELL 1
    PUSH_CELL 2
.elseif CASE = 4
    PUSH_CELL 0
.elseif CASE = 5
    PUSH_CELL -1
.elseif CASE = 6
    PUSH_CELL 256
.elseif CASE = 12
    PUSH_CELL 3
.else
    PUSH_CELL 1
.endif
    jsr coop_wait
resume0:
.if CASE = 13
    PUSH_CELL 2
    jsr coop_wait
.endif
    ldx #0
    jsr rt_load_reg
saw_a0:
    dec rt_depth
    PUSH_CELL 7
    jsr rt_load_storage
saw_storage0:
    dec rt_depth
.if CASE = 7
    PUSH_CELL 1
.endif
    rts

entry1:
    jsr inner1
after_inner1:
    rts
inner1:
    lda tick
@tick1:
    cmp tick
    beq @tick1
.if CASE = 12
    lda tick
@extra:
    cmp tick
    beq @extra
.endif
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
.if CASE = 12
    PUSH_CELL 1
.elseif CASE = 13
    PUSH_CELL 2
.else
    PUSH_CELL 255
.endif
    jsr coop_wait
resume1:
    rts
.endif
