.segment "HEADER"
.byte $4e,$45,$53,$1a,2,1,0,0,0,0,0,0,0,0,0,0
.segment "CODE"
reset:
 sei
 cld
 ldx #$ff
 txs
 lda #0
 sta $10
 sta $11
 sta $12
loop:
 lda #1
 sta $4016
 lda #0
 sta $4016
 ldx #8
read:
 lda $4016
 lsr a
 rol $11
 dex
 bne read
 lda $11
 and #$10
 beq released
 lda #1
 sta $10
 sta $12
 jmp loop
released:
 lda #0
 sta $12
 jmp loop
irq: rti
.segment "VECTORS"
.word irq,reset,irq
.segment "CHR"
.res 8192, 0
