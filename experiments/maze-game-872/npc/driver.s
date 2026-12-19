; #941 runner adapted only for five VTLXX definitions and five consumed values.
.setcpu "6502"
.export _main
.import fe_compile_only, rt_init, serial_in, serial_out, halt, cc_arena
.importzp cc_cursor, rt_depth, rt_regs
.segment "ZEROPAGE"
ptr:    .res 2
driver: .res 2
.segment "BSS"
caller: .res 2
.segment "CODE"
_main:
    jsr fe_compile_only
    bcs fail
    sta driver
    stx driver+1
    ; Six top-level chunks: prelude, four empty inter-definition chunks, caller.
    ldy #15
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
    jsr serial_in
    cmp #2
    beq verify
    cmp #1
    bne done
    jsr call_caller
done:
    lda #0
    jmp halt
call_caller:
    jmp (caller)
reg0=0  ; A:x
reg1=2  ; B:y
reg2=4  ; C:dir
reg3=14 ; H:rem
reg4=12 ; G:moved
verify:
    lda #$A5
    .repeat 5, i
        sta rt_regs + .ident(.sprintf("reg%d", i))
    .endrepeat
    jsr call_caller
    lda rt_depth
    bne fail
    .repeat 5, i
        ldx #.ident(.sprintf("reg%d", i))
        jsr emit_cell
    .endrepeat
    jmp done
emit_cell:
    lda rt_regs+1,x
    bne fail                  ; all five expected cells fit a byte here
    lda rt_regs,x
    jmp serial_out
