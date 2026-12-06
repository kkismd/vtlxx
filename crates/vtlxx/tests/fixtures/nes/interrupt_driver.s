.setcpu "6502"
.export nes_driver, nes_nmi_body, fixture_enable, fixture_loop, fixture_brk
.import nes_reset, nes_nmi_registered, nes_nmi_unregistered, nes_irq
.segment "HEADER"
.byte "NES", $1a, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
.segment "CHR"
.res $2000, 0
.segment "VECTORS"
.if CASE = 1
.word nes_nmi_unregistered
.else
.word nes_nmi_registered
.endif
.word nes_reset, nes_irq
.segment "CODE"
nes_nmi_body:
    inc $07fe
    lda #$80
    ldx #$12
    ldy #$34
    clc
    rts
nes_driver:
    lda #$a5
    sta $01f5
    lda #$5a
    sta $01f0
fixture_enable:
    lda #$80
    sta $2000
.if CASE = 2
    lda #$18
    sta $2001
fixture_brk:
    brk
fixture_loop:
    nop
.else
    ldx #$56
    ldy #$67
    clv
    sec
    lda #$45
fixture_loop:
    jmp fixture_loop
fixture_brk:
    brk
.endif
