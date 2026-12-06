; Bounded, one-pass source framing reader for an ECVTL compile-run.
; Input: u16 little-endian byte length, exactly that many source bytes,
; then the caller's runtime input. This module owns no source buffer.
.setcpu "6502"

.export fe_init, fe_next
.exportzp fe_remaining, fe_status
.import source_in

.importzp zp_phase
fe_remaining = zp_phase + 40
fe_status = zp_phase + 42

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_CODE"
  .else
    .segment "TARGET_CODE"
  .endif
.else
  .segment "CODE"
.endif
; Read the frame length. Carry is clear on success, set on truncated header.
fe_init:
    jsr source_in
    bcs @truncated
    sta fe_remaining
    jsr source_in
    bcs @truncated
    sta fe_remaining+1
    lda #0
    sta fe_status
    clc
    rts
@truncated:
    lda #1
    sta fe_status
    sec
    rts

; source_in returns a byte with carry clear; carry set indicates transport EOF.
; Return A=next source byte with carry clear; carry set means frame end or error.
; fe_status distinguishes successful frame end (0) from premature EOF (1).
; The caller must not call source_in after frame end.
fe_next:
    lda fe_status
    bne @failed
    lda fe_remaining
    ora fe_remaining+1
    beq @end
    jsr source_in
    bcs @truncated
    pha
    lda fe_remaining
    bne @dec_low
    dec fe_remaining+1
@dec_low:
    dec fe_remaining
    pla
    clc
    rts
@end:
    sec
    rts
@truncated:
    lda #1
    sta fe_status
@failed:
    sec
    rts
