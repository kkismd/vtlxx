.setcpu "6502"
.include "front.inc"
.segment "CODE"
.export compiler_entry
compiler_entry:
logptr = $f0
item = $f2
command = $f3
; Test ONLY: not a compiler entry point or a PRG generator.
; mode=0 token trace, 1 consume-only+stack watermark, 2 name/control API script.
    sei
    cld
    ldx #$ff
    txs
    lda #paint
    ldx #0
:   sta $0100,x
    inx
    bne :-
    jsr source_init
    jsr work_init
    lda #$80
    sta logptr+1
    lda #$10
    sta logptr
    jmp test_loop
test_loop:
    jsr token
    sta item
.if mode = 2
    cmp #T_EOF
    bne :+
    jmp done
:   cmp #'{'             ; control push/pop
    bne :+
    lda pos
    sta record_kind
    lda token_at
    sta record_value
    lda token_at+1
    sta record_value+1
    jsr push_control
    jmp test_loop
:   cmp #'}'
    bne :+
    jsr pop_control
    lda record_kind
    jsr log
    lda record_value
    jsr log
    lda record_value+1
    jsr log
    jmp test_loop
:   cmp #';'
    bne :+
    jsr finish_global
    jmp test_loop
:   cmp #')'
    bne :+
    jsr finish_local
    jmp test_loop
:   cmp #'+'
    beq operand
    cmp #'-'
    beq operand
    cmp #'='
    beq operand
    jmp fixture_bad
operand:
    sta command
    jsr token
    cmp #T_NAME
    bne fixture_bad
    lda token_at
    sta record_value
    lda token_at+1
    sta record_value+1
    lda command
    sta record_kind
    cmp #'+'
    bne :+
    jsr begin_global
    jmp test_loop
:   cmp #'-'
    bne :+
    jsr begin_local
    jmp test_loop
:   jsr lookup
    bcc no_record
    ldy #1
    lda (ptr),y
    jsr log
    ldy #2
    lda (ptr),y
    jsr log
    ldy #3
    lda (ptr),y
    jsr log
    jmp test_loop
no_record:
    lda #0
    jsr log
    jmp test_loop
fixture_bad:
    jmp bad_token
.else
.if mode = 0
    jsr log
    lda token_at
    jsr log
    lda token_at+1
    jsr log
    lda item
    cmp #T_NAME
    bne :+
    lda name_len
    jsr log
    ldx #0
name_loop:
    lda name_buf,x
    jsr log
    inx
    cpx name_len
    bne name_loop
:   lda item
    cmp #T_NUM
    bne :+
    lda number
    jsr log
    lda number+1
    jsr log
:
.endif
    lda item
    cmp #T_EOF
    beq done
    cmp #'"'
    bne test_loop
string_loop:
    jsr string_byte
    bcs string_end
.if mode = 0
    jsr log
.endif
    jmp string_loop
string_end:
.if mode = 0
    lda #0
    jsr log
.endif
    jmp test_loop
.endif
done:
    lda #$c7              ; test-only completion marker, never terminal 01
    sta $8000
    lda name_top
    sta $8001
    lda name_top+1
    sta $8002
    lda frame_top
    sta $8003
    lda frame_top+1
    sta $8004
    ldx #0
:   lda $0100,x
    cmp #paint
    bne :+
    inx
    bne :-
:   stx $8005              ; first changed stack address; use two paint values
    lda #10
    sta $3f03
log:
    ldy #0
    sta (logptr),y
    inc logptr
    bne :+
    inc logptr+1
:   rts
.include "adapter.s"
.include "lexer.s"
.include "work.s"
