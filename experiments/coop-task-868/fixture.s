; #915: independent NROM-256; subsequent stages can reuse these private entries.
.setcpu "6502"
.export nes_driver, nes_nmi_body, tick, root_marker, root_rts
.export root_continue
.import coop_start, rt_push
.import nes_nmi_registered, nes_reset, nes_irq

.segment "HEADER"
.byte $4e,$45,$53,$1a,2,1,0,0
.res 8,0
.segment "VECTORS"
.addr nes_nmi_registered, nes_reset, nes_irq
.segment "CHR"
.res $2000,0

.segment "BSS"
tick: .res 1
root_marker: .res 1

.segment "CODE"
nes_driver:
    lda #0
    sta tick
    sta root_marker
    bit $2002             ; discard any VBlank left by RESET before enabling
.if CASE = 10
    lda #254
    sta tick
.else
.if CASE >= 11
    lda #254
    sta tick
.endif
    lda #$80
    sta $2000             ; rendering stays off (PPUMASK=0 from RESET)
.endif
.if CASE = 1
    lda #1
    ldx #0
    jsr rt_push
.endif
    jsr coop_start
root_continue:
    nop                   ; one-shot observation point before the root loop
@wait:
    lda tick
    cmp #3
    bcc @wait
    lda #$a5
    sta root_marker
root_rts:
    rts

nes_nmi_body:
    inc tick
    rts
