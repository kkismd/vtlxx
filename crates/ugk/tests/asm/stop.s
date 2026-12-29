.setcpu "6502"
.segment "CODE"
.export compiler_entry
compiler_entry:
        sei
        cld
        ldx #$ff
        txs
        lda #$0a
        sta $3f03
        sta $8000      ; must never execute
