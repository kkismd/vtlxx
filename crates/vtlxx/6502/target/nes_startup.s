; NROM target-private RESET. No stack frame is live during RAM clearing.
.setcpu "6502"
.export nes_reset, nes_driver_operand
.import rt_init, nes_driver, halt
.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_CODE"
  .else
    .segment "TARGET_CODE"
  .endif
.else
  .segment "CODE"
.endif
nes_reset:
    sei
    cld
    ldx #$ff
    txs
    inx
    stx $2000
    stx $2001
    stx $4010
    lda #$40
    sta $4017
    stx $4015
    bit $2002
; Two observed VBlanks cover the NTSC power-on PPU write-ignore interval.
@vblank1:
    bit $2002
    bpl @vblank1
@vblank2:
    bit $2002
    bpl @vblank2
    stx $2000
    stx $2001
    txa
@clear:
    sta $0000,x
    sta $0100,x
    sta $0300,x
    sta $0400,x
    sta $0500,x
    sta $0600,x
    sta $0700,x
    inx
    bne @clear
    lda #$ff
@oam:
    sta $0200,x
    inx
    bne @oam
    jsr rt_init
    .byte $20                    ; JSR absolute, operand exposed to packager
nes_driver_operand:
    .addr nes_driver
    lda #0
    jmp halt
