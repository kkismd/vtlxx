; ram_next is the validated next address in [$0300,$0800]. The caller
; captures its value in a byte record; this never writes target RAM.
alloc_ram_byte:
    lda ram_next+1
    cmp #$08
    bcc :+
    lda #7
    jmp diagnose
:   inc ram_next
    bne :+
    inc ram_next+1
:   rts
