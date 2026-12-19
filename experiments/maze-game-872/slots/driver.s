; Adapt #941/#943 runner: penultimate top-level chunk initializes storage;
; final chunk is ONLY a direction literal, JSR update and RTS (or empty).
.setcpu "6502"
.export _main
.import fe_compile_only, rt_init, serial_in, serial_out, halt, cc_arena
.import rt_push, rt_load_storage, rt_pop_condition
.importzp cc_cursor, rt_depth, rt_stack
.segment "ZEROPAGE"
ptr: .res 2
driver: .res 2
.segment "BSS"
setup: .res 2
caller: .res 2
.segment "CODE"
_main:
    jsr fe_compile_only
    bcs fail
    sta driver
    stx driver+1
    .ifndef SETUP_OFFSET
    SETUP_OFFSET = 21 ; #944 default
    .endif
    ldy #SETUP_OFFSET
    lda (driver),y
    cmp #$20
    bne fail
    iny
    lda (driver),y
    sta setup
    iny
    lda (driver),y
    sta setup+1
    iny
    lda (driver),y
    cmp #$20
    bne fail
    iny
    lda (driver),y
    sta caller
    iny
    lda (driver),y
    sta caller+1
    iny
    lda (driver),y
    cmp #$60
    bne fail
    lda driver
    jsr serial_out
    lda driver+1
    jsr serial_out
    lda #<cc_arena
    sta ptr
    lda #>cc_arena
    sta ptr+1
dump:
    lda ptr
    cmp cc_cursor
    bne emit
    lda ptr+1
    cmp cc_cursor+1
    beq dispatch
emit:
    ldy #0
    lda (ptr),y
    jsr serial_out
    inc ptr
    bne dump
    inc ptr+1
    jmp dump
fail:
    lda #92
    jmp halt
dispatch:
    jsr rt_init
    jsr call_setup
    jsr serial_in
    cmp #2
    beq verify
    cmp #1
    bne done
    jsr call_update
done:
    lda #0
    jmp halt
call_setup:
    jmp (setup)
call_update:
    jmp (caller)
verify:
    jsr call_update
    lda rt_depth
    bne fail
    ldx #0
loop:
    txa
    pha
    ldx #0
    jsr rt_push
    jsr rt_load_storage
    lda rt_stack
    jsr serial_out
    lda rt_stack+1
    jsr serial_out
    jsr rt_pop_condition
    pla
    tax
    inx
    cpx #35
    bne loop
    jmp done
