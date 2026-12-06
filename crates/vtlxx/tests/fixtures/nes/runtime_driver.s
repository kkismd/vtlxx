.setcpu "6502"
.export nes_driver
.import nes_reset, halt
.import rt_push, rt_div, rt_read_char, rt_try_read_char, rt_print_char, rt_read_entropy

.segment "HEADER"
.byte "NES", $1a, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
.segment "CHR"
.res $2000, 0
.segment "VECTORS"
.word fixture_nmi, nes_reset, fixture_irq
.segment "CODE"
fixture_nmi: rti
fixture_irq: jmp halt
nes_driver:
    ; Establish nonzero controls so halt has observable work to do.
    lda #$80
    sta $2000
    lda #$18
    sta $2001
.if CASE = 0
    inc $07ff
    rts
.elseif CASE = 1
    lda #1
    ldx #0
    jsr rt_push
    lda #0
    tax
    jsr rt_push
    jsr rt_div
.elseif CASE = 2
    jsr rt_read_char
.elseif CASE = 3
    jsr rt_try_read_char
.elseif CASE = 4
    lda #65
    ldx #0
    jsr rt_push
    jsr rt_print_char
.elseif CASE = 5
    jsr rt_read_entropy
.endif
    ; A returning fatal path is itself a failure.
    lda #$ff
    jmp halt
