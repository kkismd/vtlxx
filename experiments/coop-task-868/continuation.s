; #916 only: fixed four-dispatch continuation demonstrator, no wait API.
.setcpu "6502"
.export coop_start, coop_dispatch, coop_next, coop_done, coop_suspend
.export scheduler_sp, task_sp, stage
.export entry0, entry1, inner0, inner1, resume0, resume1
.export after_inner0, after_inner1, finish0, finish1, restore_task

.segment "BSS"
scheduler_sp: .res 1
task_sp:      .res 2
stage:        .res 1

.segment "CODE"
coop_start:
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
    ldx #$df
    txs
    jsr entry0
finish0:
    jmp finish_task
launch1:
    ldx #$3f
    txs
    jsr entry1
finish1:
    jmp finish_task
coop_done:
    rts

; Called only in the first two fixture dispatches with no argument.
coop_suspend:
    tsx
    txa
    ldx stage
    sta task_sp,x
finish_task:
    ldx scheduler_sp
    txs
    jmp coop_next
coop_next:
    inc stage
    jmp coop_dispatch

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
    jsr coop_suspend
resume0:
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
    jsr coop_suspend
resume1:
    rts
