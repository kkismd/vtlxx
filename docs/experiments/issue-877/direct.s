; Isolated hand-written 6502 operations for Issue #877.
; rt_regs matches state.s: zp_phase+33, 26 Cells, little-endian, 2-byte stride.
.setcpu "6502"
.export _main
.import exit

.segment "ZEROPAGE"
zp_phase: .res 100
rt_regs = zp_phase + 33

.segment "CODE"
_main:
    ; A=$1234, B=$ABCD (independent expected fixtures).
    lda #$34
    sta rt_regs
    lda #$12
    sta rt_regs+1
    lda #$cd
    sta rt_regs+2
    lda #$ab
    sta rt_regs+3

    ; low read B = zero_extend(A.low)
    lda rt_regs
    sta rt_regs+2
    lda #0
    sta rt_regs+3
    lda rt_regs+2
    cmp #$34
    beq :+
    jmp @bad
:
    lda rt_regs+3
    beq :+
    jmp @bad
:

    ; AH read: $abcd.high -> zero-extended $00ab in B.
    lda #$cd
    sta rt_regs
    lda #$ab
    sta rt_regs+1
    lda #0
    sta rt_regs+3
    lda rt_regs+1
    sta rt_regs+2
    lda rt_regs+2
    cmp #$ab
    beq :+
    jmp @bad
:
    lda rt_regs+3
    beq :+
    jmp @bad
:

    ; B restored, low constant store A.low=1; A must become $1201.
    lda #$12
    sta rt_regs+1
    lda #$cd
    sta rt_regs+2
    lda #$ab
    sta rt_regs+3
    lda #1
    sta rt_regs
    lda rt_regs+1
    cmp #$12
    beq :+
    jmp @bad
:
    lda rt_regs
    cmp #1
    beq :+
    jmp @bad
:

    ; Restore A=$1234; A.high=1; A must become $0134.
    lda #$34
    sta rt_regs
    lda #$12
    sta rt_regs+1
    lda #1
    sta rt_regs+1
    lda rt_regs
    cmp #$34
    beq :+
    jmp @bad
:
    lda rt_regs+1
    cmp #1
    beq :+
    jmp @bad
:

    ; Restore A=$1234; AL=BL copies only B.low, leaving B unchanged.
    lda #$34
    sta rt_regs
    lda #$12
    sta rt_regs+1
    lda rt_regs+2
    sta rt_regs
    lda rt_regs
    cmp #$cd
    beq :+
    jmp @bad
:
    lda rt_regs+1
    cmp #$12
    beq :+
    jmp @bad
:
    lda rt_regs+2
    cmp #$cd
    beq :+
    jmp @bad
:
    lda rt_regs+3
    cmp #$ab
    bne @bad

    ; AH=AL, then AL=AL+1 with byte wrap and preserved high byte.
    lda rt_regs
    sta rt_regs+1
    lda rt_regs+1
    cmp #$cd
    bne @bad
    lda #$ff
    sta rt_regs
    inc rt_regs
    lda rt_regs
    bne @bad
    lda rt_regs+1
    cmp #$cd
    bne @bad

    ; Store low byte of 256 (0), then of -1 ($ff).
    lda #0
    sta rt_regs
    lda rt_regs
    bne @bad
    lda #$ff
    sta rt_regs
    lda rt_regs
    cmp #$ff
    bne @bad

    lda #0
    jmp exit
@bad:
    lda #1
    jmp exit
