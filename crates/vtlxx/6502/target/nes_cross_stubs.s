; Link placeholders only: the packager owns the eventual operands and vectors.
.setcpu "6502"
.export nes_driver, nes_nmi_body
.segment "TARGET_CODE"
nes_driver:
nes_nmi_body:
    rts
