; NES code. Labels have target run addresses, not compiler CPU addresses.
.export reset, startup, entry_operand, nmi_operand, wrapper, rti_stub, rts_stub, irq_stop, wait_frame
busy = $00
frame_ready = $01
.segment "RESET"
reset:
    ldx #0
    stx $2000
    stx $2001
    sei
    cld
    ldx #$ff
    txs
    lda #$40
    sta $4017
    lda #0
    sta $4010
    sta $4015
    sta busy
    sta frame_ready
    bit $2002            ; discard stale flag; observe two subsequent VBlanks
@first:
    bit $2002
    bpl @first
@second:
    bit $2002
    bpl @second
    sta $2000
    sta $2001
    jmp startup         ; no live call frame anywhere on the RESET page
.segment "RUNTIME"
startup:
entry_operand = *+1
    jsr $ffff           ; compiler patches both bytes
    lda #1
    sta busy            ; acceptance point for termination
    lda #0
    sta $2000
    sta $2001
    sta $4010
    sta $4015
    lda #$40
    sta $4017
halt:
    jmp halt
irq_stop:
    jmp irq_stop
wrapper:
    pha
    lda busy
    bne restore_a
    txa
    pha
    tsx
    .repeat 5
        inx
    .endrepeat
    lda $0100,x         ; (SP + 5) mod 256: stacked PCH
    cmp #>reset
    beq restore_x
    lda #1
    sta busy
    tya
    pha
nmi_operand = *+1
    jsr $ffff           ; completed NMI entry, or harmless RTS if absent
    lda #1
    sta frame_ready
    pla
    tay
    pla
    tax
    lda #0
    sta busy
    beq restore_a
restore_x:
    pla
    tax
restore_a:
    pla
rti_stub:
    rti
rts_stub:
    rts
wait_frame:
    lda #0
    sta frame_ready
@fresh:
    lda frame_ready
    beq @fresh
    rts
