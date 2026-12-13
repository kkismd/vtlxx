; Experimental stack-aware byte primitives. No frontend/emitter integration.
.setcpu "6502"
.export _main, exp_load_a_low, exp_load_a_high
.export exp_store_a_low, exp_store_a_high, halt, rt_test_probe
.import rt_init, rt_push, rt_need_one, serial_in
.importzp rt_depth, rt_stack, rt_regs
.import exit

.segment "BSS"
test_case:    .res 1
run_mode:     .res 1
probe_failed: .res 1
saved_status: .res 1
loop_count:   .res 1

.segment "CODE"
_main:
    jsr rt_init
    lda #0
    sta probe_failed
    lda #$34
    sta rt_regs
    lda #$12
    sta rt_regs+1
    jsr serial_in
    sta test_case
    jsr setup_stack
    jsr serial_in
    sta run_mode
    jsr select_operation
    lda run_mode
    cmp #2
    bne @no_check
    jmp check_success
@no_check:
    lda #0
    jmp halt

select_operation:
    lda test_case
    beq @read_low
    cmp #1
    beq @read_high
    cmp #2
    beq @read_low
    cmp #3
    beq @read_low
    cmp #4
    beq @store_low
    cmp #5
    beq @store_low
    cmp #6
    beq @store_high
    cmp #7
    beq @store_low
    cmp #8
    beq @store_low
    cmp #9
    beq @store_low
    lda #91
    jmp halt
@read_low:
    lda run_mode
    bne @run_low
    rts
@run_low:
    jsr exp_load_a_low
    rts
@read_high:
    lda run_mode
    bne @run_high
    rts
@run_high:
    jsr exp_load_a_high
    rts
@store_low:
    lda run_mode
    bne @run_store_low
    rts
@run_store_low:
    jsr exp_store_a_low
    rts
@store_high:
    lda run_mode
    bne @run_store_high
    rts
@run_store_high:
    jsr exp_store_a_high
    rts

; ( -- zero_extend(A.low) ), on the shared runtime value stack.
; LDA zp / LDX #0 / JMP rt_push; rt_push owns overflow and stack update.
exp_load_a_low:
    lda rt_regs
    ldx #0
    jmp rt_push

; ( -- zero_extend(A.high) )
exp_load_a_high:
    lda rt_regs+1
    ldx #0
    jmp rt_push

; ( value -- ), writes only A.low after the existing underflow check.
exp_store_a_low:
    jsr rt_need_one
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    lda rt_stack,y
    sta rt_regs
    dec rt_depth
    rts

; ( value -- ), writes only A.high after the existing underflow check.
exp_store_a_high:
    jsr rt_need_one
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    lda rt_stack,y
    sta rt_regs+1
    dec rt_depth
    rts

setup_stack:
    lda test_case
    cmp #1
    beq @high_cell
    cmp #2
    beq @depth15
    cmp #3
    beq @depth16
    cmp #4
    beq @two_values
    cmp #6
    beq @two_values
    cmp #7
    beq @two_values
    cmp #8
    beq @two_values
    cmp #9
    beq @depth16
    rts
@high_cell:
    lda #$cd
    sta rt_regs
    lda #$ab
    sta rt_regs+1
    rts
@depth15:
    lda #15
    sta loop_count
    jmp @push_sentinels
@depth16:
    lda #16
    sta loop_count
@push_sentinels:
    lda #$78
    ldx #$56
    jsr rt_push
    dec loop_count
    bne @push_sentinels
    rts
@two_values:
    lda #$78
    ldx #$56
    jsr rt_push
    lda test_case
    cmp #7
    beq @rhs_256
    cmp #8
    beq @rhs_minus_one
    lda #$cd
    ldx #$ab
    jmp rt_push
@rhs_256:
    lda #0
    ldx #1
    jmp rt_push
@rhs_minus_one:
    lda #$ff
    ldx #$ff
    jmp rt_push

check_success:
    lda test_case
    cmp #0
    beq @read_low
    cmp #1
    beq @read_high
    cmp #2
    beq @read_at_15
    cmp #4
    bne :+
    jmp @stored_low
:
    cmp #6
    bne :+
    jmp @stored_high
:
    cmp #7
    bne :+
    jmp @stored_256
:
    cmp #8
    bne :+
    jmp @stored_minus_one
:
    cmp #9
    bne :+
    jmp @stored_depth16
:
    lda #92
    jmp halt
@read_low:
    lda rt_depth
    cmp #1
    beq :+
    jmp check_bad
:
    lda rt_stack
    cmp #$34
    beq :+
    jmp check_bad
:
    lda rt_stack+1
    beq :+
    jmp check_bad
:
    lda #0
    jmp halt
@read_high:
    lda rt_depth
    cmp #1
    beq :+
    jmp check_bad
:
    lda rt_stack
    cmp #$ab
    beq :+
    jmp check_bad
:
    lda rt_stack+1
    beq :+
    jmp check_bad
:
    lda #0
    jmp halt
@read_at_15:
    lda rt_depth
    cmp #16
    beq :+
    jmp check_bad
:
    lda rt_stack
    cmp #$78
    beq :+
    jmp check_bad
:
    lda rt_stack+1
    cmp #$56
    beq :+
    jmp check_bad
:
    lda rt_stack+30
    cmp #$34
    beq :+
    jmp check_bad
:
    lda rt_stack+31
    beq :+
    jmp check_bad
:
    lda #0
    jmp halt
@stored_low:
    lda rt_depth
    cmp #1
    beq :+
    jmp check_bad
:
    lda rt_stack
    cmp #$78
    beq :+
    jmp check_bad
:
    lda rt_stack+1
    cmp #$56
    beq :+
    jmp check_bad
:
    lda rt_regs
    cmp #$cd
    beq :+
    jmp check_bad
:
    lda rt_regs+1
    cmp #$12
    beq :+
    jmp check_bad
:
    lda #0
    jmp halt
@stored_high:
    lda rt_depth
    cmp #1
    beq :+
    jmp check_bad
:
    lda rt_stack
    cmp #$78
    beq :+
    jmp check_bad
:
    lda rt_stack+1
    cmp #$56
    beq :+
    jmp check_bad
:
    lda rt_regs
    cmp #$34
    beq :+
    jmp check_bad
:
    lda rt_regs+1
    cmp #$cd
    beq :+
    jmp check_bad
:
    lda #0
    jmp halt
@stored_256:
    lda rt_depth
    cmp #1
    beq :+
    jmp check_bad
:
    lda rt_stack
    cmp #$78
    beq :+
    jmp check_bad
:
    lda rt_stack+1
    cmp #$56
    beq :+
    jmp check_bad
:
    lda rt_regs
    beq :+
    jmp check_bad
:
    lda rt_regs+1
    cmp #$12
    beq :+
    jmp check_bad
:
    lda #0
    jmp halt
@stored_minus_one:
    lda rt_depth
    cmp #1
    beq :+
    jmp check_bad
:
    lda rt_stack
    cmp #$78
    beq :+
    jmp check_bad
:
    lda rt_stack+1
    cmp #$56
    beq :+
    jmp check_bad
:
    lda rt_regs
    cmp #$ff
    beq :+
    jmp check_bad
:
    lda rt_regs+1
    cmp #$12
    beq :+
    jmp check_bad
:
    lda #0
    jmp halt
@stored_depth16:
    lda rt_depth
    cmp #15
    beq :+
    jmp check_bad
:
    lda rt_stack
    cmp #$78
    beq :+
    jmp check_bad
:
    lda rt_stack+1
    cmp #$56
    beq :+
    jmp check_bad
:
    lda rt_regs
    cmp #$78
    beq :+
    jmp check_bad
:
    lda rt_regs+1
    cmp #$12
    beq :+
    jmp check_bad
:
    lda #0
    jmp halt
check_bad:
    lda #93
    jmp halt

; Called immediately before runtime fatal dispatch. Verify failure did not
; mutate the target or the committed stack.
rt_test_probe:
    lda rt_regs
    cmp #$34
    bne @probe_bad
    lda rt_regs+1
    cmp #$12
    bne @probe_bad
    lda test_case
    cmp #3
    beq @check_full
    cmp #5
    beq @check_empty
    jmp @probe_bad
@check_full:
    lda rt_depth
    cmp #16
    bne @probe_bad
    lda rt_stack
    cmp #$78
    bne @probe_bad
    lda rt_stack+1
    cmp #$56
    bne @probe_bad
    rts
@check_empty:
    lda rt_depth
    bne @probe_bad
    rts
@probe_bad:
    lda #1
    sta probe_failed
    rts

halt:
    sta saved_status
    lda probe_failed
    beq @status
    lda #99
    jmp exit
@status:
    lda saved_status
    jmp exit
