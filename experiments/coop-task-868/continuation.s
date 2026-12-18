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

.segment "CODE"
coop_start:
    REQUIRE_EMPTY 1
    tsx
    stx scheduler_sp
    lda #0
    sta stage
coop_dispatch:
    lda stage
    beq launch0
    cmp #1
    beq launch1
    cmp #4
    beq coop_done
    and #1
    tay
    ldx task_sp,y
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
    beq wait_underflow
    cmp #1
    bne wait_excess
    lda rt_stack+1
    bmi wait_negative
    bne wait_too_large
    lda rt_stack
    beq wait_zero
    sta pending
    dec rt_depth
    tsx
    txa
    ldx stage
    sta task_sp,x
finish_task:
    ldx scheduler_sp
    txs
    jmp coop_next
coop_next:
    lda pending
    sta received
    lda #0
    sta pending
    inc stage
    jmp coop_dispatch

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
.else
    PUSH_CELL 1
.endif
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
    PUSH_CELL 255
    jsr coop_wait
resume1:
    rts
