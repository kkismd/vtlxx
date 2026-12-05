.segment "HEADER"
.byte $4e,$45,$53,$1a,2,1,0,0,0,0,0,0,0,0,0,0
.segment "CODE"
reset:
 sei
 cld
 ldx #$ff
 txs
 inx
 stx $2000
 stx $2001
 stx $4010
 stx $00
 stx $01
wait1: bit $2002
 bpl wait1
wait2: bit $2002
 bpl wait2
 ldx #0
fill: txa
 sta $0200,x
 inx
 bne fill
 lda #$3f
 sta $2006
 lda #0
 sta $2006
 lda #$0f
 sta $2007
 lda #$21
 sta $2007
 lda #$30
 sta $2007
 lda #$16
 sta $2007
 lda #$20
 sta $2006
 lda #0
 sta $2006
 ldy #4
 ldx #0
clear: sta $2007
 inx
 bne clear
 dey
 bne clear
 lda #0
 sta $2005
 sta $2005
.ifdef MUTATION_NO_NMI
 lda #0
.else
 lda #$80
.endif
 sta $2000
 lda #$0a
 sta $2001
 jmp loop
.segment "MAIN"
loop: inc $01
 jmp loop
.segment "NMI"
nmi:
 pha
 txa
 pha
 tya
 pha
 inc $00
 lda #0
 sta $2003
.ifdef MUTATION_BAD_DMA
 lda #3
.else
 lda #2
.endif
 sta $4014
.ifdef MUTATION_LATE
 ldy #4
delay_outer: ldx #0
delay_inner: dex
 bne delay_inner
 dey
 bne delay_outer
.endif
.ifdef MUTATION_SKIP_PPU
 lda $00
 cmp #3
 beq skip_ppu
.endif
 lda #$20
 sta $2006
 lda #0
 sta $2006
 lda #1
 sta $2007
.ifdef MUTATION_SKIP_PPU
skip_ppu:
.endif
 lda #0
 sta $2005
 sta $2005
 pla
 tay
 pla
 tax
 pla
 rti
irq: rti
.segment "VECTORS"
.word nmi,reset,irq
.segment "CHR"
.res 16, $ff
.ifdef MUTATION_BAD_IMAGE
.res 16, $ff
.else
.res 16, $00
.endif
.res 8160, $00
