; Host-only compile entry and input adapter for the NES cross link.
.setcpu "6502"
.export nes_cross_entry, nes_cross_complete, nes_cross_wait, nes_cross_stop
.export source_in, compile_halt
.import fe_compile_only, fe_compile_only_external, fe_external_name_len
.importzp fe_compile_status

nes_cross_wait = $7ff0
nes_cross_stop = $7ff1

.segment "HOST_ENTRY"
nes_cross_entry:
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
; A/X still hold the completed driver here. Future artifact capture belongs here.
nes_cross_complete:
    lda #0
    jmp compile_halt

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
