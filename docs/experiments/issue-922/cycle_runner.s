; Derived from #878 cycle_runner.s: one generated chunk per process.
.setcpu "6502"
.export _main
.import fe_compile_only, rt_init, rt_push, rt_load_storage, rt_store_storage
.import serial_in, serial_out, halt, cc_arena
.import experiment_load_low, experiment_load_high, experiment_store_low, experiment_store_high
.importzp rt_regs, rt_depth, rt_stack
.segment "ZEROPAGE"
ptr: .res 2
.segment "BSS"
driver: .res 2
left: .res 2
mode: .res 1
case_id: .res 1
patch_offset: .res 1
.segment "RODATA"
initial_lo: .byte $34,$cd,$34,$34,$ff,$cd,$ff,$34
initial_hi: .byte $12,$ab,$12,$12,$12,$12,$12,$12
expected_lo: .byte $34,$cd,$01,$34,$00,$cd,$80,$34
expected_hi: .byte $12,$ab,$12,$01,$12,$cd,$12,$12
expected_b: .byte $34,$ab,0,0,0,0,0,$12
target_lo: .lobytes experiment_load_low,experiment_load_high,experiment_store_low,experiment_store_high
target_hi: .hibytes experiment_load_low,experiment_load_high,experiment_store_low,experiment_store_high
.segment "CODE"
_main:
    jsr fe_compile_only
    bcc :+
    jmp fail
:
    sta driver
    stx driver+1
    ; Each patch is (offset, selector 1..4), terminated by $ff.
    lda #<cc_arena
    sta ptr
    lda #>cc_arena
    sta ptr+1
patch_loop:
    jsr serial_in
    cmp #$ff
    beq patched
    sta patch_offset
    tay
    lda (ptr),y
    cmp #$20
    bne fail
    jsr serial_in
    sec
    sbc #1
    tax
    cpx #4
    bcs fail
    ldy patch_offset
    iny
    lda target_lo,x
    sta (ptr),y
    iny
    lda target_hi,x
    sta (ptr),y
    jmp patch_loop
patched:
    jsr dump_chunk
    jsr rt_init
    lda #$57
    ldx #$13
    jsr rt_push
    jsr serial_in
    sta case_id
    tax
    lda #1
    sta rt_regs+16
    ldx #0
    jsr rt_push
    ldy case_id
    lda initial_lo,y
    ldx initial_hi,y
    jsr rt_push
    jsr rt_store_storage
    jsr serial_in
    sta mode
    lda mode
    beq done
    jsr call_driver
    lda mode
    cmp #2
    beq verify
done:
    lda #0
    jmp halt
fail:
    lda #92
    jmp halt
call_driver:
    jmp (driver)
verify:
    lda rt_depth
    cmp #1
    bne fail
    lda rt_stack
    cmp #$57
    bne fail
    lda rt_stack+1
    cmp #$13
    bne fail
    lda #1
    ldx #0
    jsr rt_push
    jsr rt_load_storage
    ldy case_id
    lda rt_stack+2
    cmp expected_lo,y
    bne fail
    lda rt_stack+3
    cmp expected_hi,y
    bne fail
    cpy #2
    bcc check_b
    cpy #7
    bne done
check_b:
    lda rt_regs+2
    cmp expected_b,y
    bne fail
    lda rt_regs+3
    bne fail
    beq done
dump_chunk:
    sec
    lda driver
    sbc #<cc_arena
    sta left
    lda driver+1
    sbc #>cc_arena
    sta left+1
next:
    lda left
    ora left+1
    beq end_dump
    ldy #0
    lda (ptr),y
    jsr serial_out
    inc ptr
    bne :+
    inc ptr+1
:
    lda left
    bne :+
    dec left+1
:
    dec left
    jmp next
end_dump:
    rts
