; Target-private interrupt entries. The packager owns vector and operand selection.
.setcpu "6502"
.export nes_nmi_registered, nes_nmi_unregistered, nes_irq, nes_nmi_operand
.import nes_nmi_body, halt
.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_CODE"
  .else
    .segment "TARGET_CODE"
  .endif
.else
  .segment "CODE"
.endif
nes_nmi_registered:
    pha
    txa
    pha
    tya
    pha
    .byte $20                    ; JSR absolute, resolved even in fixture links
nes_nmi_operand:
    .addr nes_nmi_body
    pla
    tay
    pla
    tax
    pla
    rti

nes_nmi_unregistered:
    rti

nes_irq:
    lda #9
    jmp halt
