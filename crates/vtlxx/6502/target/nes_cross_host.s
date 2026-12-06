; Host-only compile entry and input adapter for the NES cross link.
.setcpu "6502"
.export nes_cross_entry, nes_cross_complete, nes_cross_wait, nes_cross_stop
.export nes_cross_result
.export source_in, compile_halt
.import fe_compile_only, fe_compile_only_external, fe_external_name_len
.import fe_external_entry, cc_mark
.importzp fe_compile_status

nes_cross_wait = $7ff0
nes_cross_stop = $7ff1

.segment "HOST_ENTRY"
nes_cross_entry:
    lda #0
    sta nes_cross_result+6
    lda fe_external_name_len
    beq @ordinary
    jsr fe_compile_only_external
    jmp @result
@ordinary:
    jsr fe_compile_only
@result:
    bcc nes_cross_complete
    lda fe_compile_status
    ora #$80
    jmp compile_halt
nes_cross_complete:
    sta nes_cross_result
    stx nes_cross_result+1
    jsr cc_mark
    sta nes_cross_result+2
    stx nes_cross_result+3
    lda #0
    sta nes_cross_result+4
    sta nes_cross_result+5
    lda fe_external_name_len
    beq @publish
    lda fe_external_entry
    sta nes_cross_result+4
    lda fe_external_entry+1
    sta nes_cross_result+5
@publish:
    lda #1
    sta nes_cross_result+6
    lda #0
    jmp compile_halt

.segment "HOST_BSS"
nes_cross_result: .res 7

.segment "HOST_CODE"
source_in:
    jsr nes_cross_wait
    cpx #0
    beq @byte
    cpx #2
    beq @eof
    lda #6
    jmp compile_halt
@byte:
    clc
    rts
@eof:
    sec
    rts
compile_halt:
    jmp nes_cross_stop
