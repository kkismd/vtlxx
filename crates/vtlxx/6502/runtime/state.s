; EC07 target-private runtime state. Cells are little-endian signed 16-bit words.
.setcpu "6502"

.export rt_init, rt_push, rt_pop_condition, rt_load_reg, rt_store_reg
.export rt_load_reg_byte, rt_store_reg_byte
.export rt_load_storage, rt_store_storage
.export rt_load_storage_low, rt_load_storage_high
.export rt_store_storage_low, rt_store_storage_high
.export rt_peek, rt_poke
.export rt_read_static
.export rt_need_one, rt_need_two, rt_commit_binary
.export rt_underflow, rt_overflow, rt_div_zero, rt_rem_zero, rt_entropy_unavailable, rt_input_failure
.export rt_rng_state
.exportzp rt_depth, rt_stack, rt_lhs, rt_rhs, rt_result, rt_regs
.exportzp rt_input_eof
.import halt
.ifdef ENTROPY16_TEST
.import entropy_test_calls
.endif
.ifdef RT_TEST_PROBE
.import rt_test_probe
.endif

.importzp zp_phase
rt_depth = zp_phase + 0
rt_stack = zp_phase + 1
rt_regs = zp_phase + 33
rt_lhs = zp_phase + 85
rt_rhs = zp_phase + 87
rt_result = zp_phase + 89
rt_index = zp_phase + 91
rt_input_eof = zp_phase + 92

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_BSS"
  .else
    .segment "TARGET_BSS"
  .endif
.else
  .segment "BSS"
.endif
; 256 low bytes followed by 256 high bytes, indexed by the Cell's low byte.
rt_storage: .res 512
rt_rng_state: .res 2
.ifdef RT_TEST_PROBE
.export rt_storage
.endif

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_CODE"
  .else
    .segment "TARGET_CODE"
  .endif
.else
  .segment "CODE"
.endif
rt_init:
    lda #0
    sta rt_depth
    sta rt_input_eof
    sta rt_rng_state
    sta rt_rng_state+1
.ifdef ENTROPY16_TEST
    sta entropy_test_calls
.endif
    ldx #51
@clear_regs:
    sta rt_regs,x
    dex
    bpl @clear_regs
    tax
@clear_storage:
    sta rt_storage,x
    sta rt_storage+256,x
    inx
    bne @clear_storage
    rts

; Internal stack construction used by the later native emitter: A low, X high.
rt_push:
    ldy rt_depth
    cpy #16
    bcc @space
    jmp rt_overflow
@space:
    pha
    txa
    pha
    tya
    asl a
    tay
    pla
    sta rt_stack+1,y
    pla
    sta rt_stack,y
    inc rt_depth
    rts

; Backend-only stack operation: consume one Cell and return Z=1 iff it was 0.
; Keep the condition's bytes intact until the underflow check succeeds.
rt_pop_condition:
    jsr rt_need_one
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    dec rt_depth
    lda rt_stack,y
    ora rt_stack+1,y
    rts

rt_need_one:
    lda rt_depth
    bne @present
    jmp rt_underflow
@present:
    rts

; Keep the committed stack untouched until a helper has computed its result.
rt_need_two:
    lda rt_depth
    cmp #2
    bcs @present
    jmp rt_underflow
@present:
    sec
    sbc #2
    asl a
    tay
    lda rt_stack,y
    sta rt_lhs
    lda rt_stack+1,y
    sta rt_lhs+1
    iny
    iny
    lda rt_stack,y
    sta rt_rhs
    lda rt_stack+1,y
    sta rt_rhs+1
    rts

rt_commit_binary:
    lda rt_depth
    sec
    sbc #2
    asl a
    tay
    lda rt_result
    sta rt_stack,y
    lda rt_result+1
    sta rt_stack+1,y
    dec rt_depth
    rts

; X is a known register number in 0..25, selected by generated code.
rt_load_reg:
    txa
    asl a
    tax
    lda rt_regs,x
    pha
    lda rt_regs+1,x
    tax
    pla
    jmp rt_push

rt_store_reg:
    stx rt_index
    jsr rt_need_one
    lda rt_index
    asl a
    tax
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    lda rt_stack,y
    sta rt_regs,x
    lda rt_stack+1,y
    sta rt_regs+1,x
    dec rt_depth
    rts

; X is a backend-resolved byte offset in 0..51. These helpers clobber
; A, X, Y and flags; rt_need_one preserves X. No source selector is decoded.
rt_load_reg_byte:
    lda rt_regs,x
    ldx #0
    jmp rt_push

rt_store_reg_byte:
    jsr rt_need_one
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    lda rt_stack,y
    sta rt_regs,x
    dec rt_depth
    rts

; The low eight address bits select one of 256 Cells.
rt_load_storage:
    jsr rt_need_one
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    lda rt_stack,y
    tax
    lda rt_storage,x
    sta rt_stack,y
    lda rt_storage+256,x
    sta rt_stack+1,y
    rts

rt_store_storage:
    jsr rt_need_two
    lda rt_lhs
    tax
    lda rt_rhs
    sta rt_storage,x
    lda rt_rhs+1
    sta rt_storage+256,x
    dec rt_depth
    dec rt_depth
    rts

; Direct byte access. rt_lhs is a temporary indirect pointer; its runtime
; live range is confined to this call, as with the arithmetic helpers.
rt_peek:
    jsr rt_need_one
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    lda rt_stack,y
    sta rt_lhs
    lda rt_stack+1,y
    sta rt_lhs+1
    ldy #0
    lda (rt_lhs),y
    pha
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    pla
    sta rt_stack,y
    lda #0
    sta rt_stack+1,y
    rts

rt_poke:
    jsr rt_need_two
    ldy #0
    lda rt_rhs
    sta (rt_lhs),y
    dec rt_depth
    dec rt_depth
    rts

; Target-private read: rt_lhs is the absolute data start, rt_rhs its length.
; Replace the signed index on top with an unsigned byte only after validation.
rt_read_static:
    jsr rt_need_one
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    lda rt_stack+1,y
    bmi @bounds
    cmp rt_rhs+1
    bcc @valid
    bne @bounds
    lda rt_stack,y
    cmp rt_rhs
    bcs @bounds
@valid:
    clc
    lda rt_lhs
    adc rt_stack,y
    sta rt_result
    lda rt_lhs+1
    adc rt_stack+1,y
    sta rt_result+1
    ldy #0
    lda (rt_result),y
    pha
    lda rt_depth
    sec
    sbc #1
    asl a
    tay
    pla
    sta rt_stack,y
    lda #0
    sta rt_stack+1,y
    rts
@bounds:
    jmp rt_static_bounds

rt_underflow:
.ifdef RT_TEST_PROBE
    jsr rt_test_probe
.endif
    lda #1
    jmp halt
rt_overflow:
.ifdef RT_TEST_PROBE
    jsr rt_test_probe
.endif
    lda #2
    jmp halt
rt_div_zero:
.ifdef RT_TEST_PROBE
    jsr rt_test_probe
.endif
    lda #3
    jmp halt
rt_rem_zero:
.ifdef RT_TEST_PROBE
    jsr rt_test_probe
.endif
    lda #4
    jmp halt
rt_entropy_unavailable:
.ifdef RT_TEST_PROBE
    jsr rt_test_probe
.endif
    lda #5
    jmp halt
rt_input_failure:
.ifdef RT_TEST_PROBE
    jsr rt_test_probe
.endif
    lda #6
    jmp halt
rt_static_bounds:
.ifdef RT_TEST_PROBE
    jsr rt_test_probe
.endif
    lda #7
    jmp halt

; Link-private storage byte access. Loads replace the top index; stores consume
; index and value via rt_need_two scratch (rt_lhs/rt_rhs). Clobbers A/X/Y/flags.
.macro LOAD_STORAGE_BYTE name, offset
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

.macro STORE_STORAGE_BYTE name, offset
name:
    jsr rt_need_two
    ldx rt_lhs
    lda rt_rhs
    sta rt_storage+offset,x
    dec rt_depth
    dec rt_depth
    rts
.endmacro

LOAD_STORAGE_BYTE rt_load_storage_low, 0
LOAD_STORAGE_BYTE rt_load_storage_high, 256
STORE_STORAGE_BYTE rt_store_storage_low, 0
STORE_STORAGE_BYTE rt_store_storage_high, 256
