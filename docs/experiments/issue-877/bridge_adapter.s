; Minimal runtime-input adapter for the disposable stack bridge fixture.
.setcpu "6502"
.export serial_in
.import _getchar

.segment "CODE"
serial_in:
    jsr _getchar
    cpx #$ff
    beq @eof
    clc
    rts
@eof:
    sec
    rts
