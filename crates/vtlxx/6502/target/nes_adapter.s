; NES has no standard character device or entropy provider.
.setcpu "6502"
.export serial_in, serial_try_in, serial_out, entropy16, halt
.import rt_input_failure
.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_CODE"
  .else
    .segment "TARGET_CODE"
  .endif
.else
  .segment "CODE"
.endif
serial_in:
    jmp rt_input_failure
serial_try_in:
    ldx #3
    rts
serial_out:
    lda #8
    jmp halt
entropy16:
    sec
    rts
halt:
    sei
    lda #0
    sta $2000
    sta $2001
@stop:
    jmp @stop
