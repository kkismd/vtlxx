; Nonrecursive scanner. A=kind; name_buf/name_len or number are valid until next token.
; Punctuation never writes name_buf/name_len; declaration lookahead uses this for [ and ;.
; Initial quote is returned without buffering a string. The caller must drain string_byte.
token:
    jsr mark
    jsr peek
    bcc :+
    lda #T_EOF
    rts
:   cmp #' '
    beq whitespace
    cmp #9
    beq whitespace
    cmp #10
    beq whitespace
    cmp #13
    beq cr
    cmp #'#'
    beq comment
    cmp #'$'
    bne :+
    jmp hex_start
:
    jsr is_digit
    bcc :+
    jmp decimal_start
:
    jsr is_letter
    bcs identifier
    jmp punctuation
whitespace:
    jsr drop
    jmp token
cr:
    jsr mark        ; location of CR even within comments
    jsr drop
    jsr peek
    bcs invalid
    cmp #10
    bne invalid
    beq whitespace
comment:
    jsr drop
    jsr peek
    bcs token
    cmp #0
    bne :+
    jmp bad_here
:   cmp #13
    beq cr
    cmp #10
    bne comment
    beq whitespace
invalid:
    jmp bad_token

; Predicates preserve A, C=true. ASCII only.
is_digit:
    cmp #'0'
    bcc no
    cmp #'9'+1
    bcc yes
no: clc
    rts
is_letter:
    cmp #'_'
    beq yes
    cmp #'A'
    bcc no
    cmp #'Z'+1
    bcc yes
    cmp #'a'
    bcc no
    cmp #'z'+1
    bcs no
yes: sec
    rts
is_word:
    jsr is_letter
    bcc is_digit
    rts

identifier:
    ldy #0
    sty name_len
@more:
    ldy name_len
    cpy #63
    bne :+
    lda #11
    jmp diagnose
:   sta name_buf,y
    inc name_len
    jsr drop
    jsr peek
    bcs keyword
    jsr is_word
    bcs @more
    bcc keyword

hex_start:
    jsr drop
    lda #16
    bne start_number
decimal_start:
    lda #10
    jmp start_number

; Length-prefixed spellings. X walks ROM, Y indexes current identifier.
keyword:
    lda #T_KEY
    sta kw_index
    ldx #0
@try:
    lda keywords,x
    beq @name
    inx
    stx op
    cmp name_len
    bne @next
    ldy #0
@same:
    lda keywords,x
    cmp name_buf,y
    bne @miss
    inx
    iny
    cpy name_len
    bne @same
    lda kw_index
    rts
@miss:
    ldx op
    lda name_len
@next:
    clc
    adc op
    tax
    inc kw_index
    bne @try
@name:
    lda #T_NAME
    rts

start_number:
    sta radix
    lda #0
    sta number
    sta number+1
    jsr peek
    bcs invalid_number
    jsr digit_value
    bcc invalid_number
@add:
    sta digit
    lda radix
    cmp #16
    bne @decimal
    lda number+1
    cmp #$10
    bcs invalid_number
    ldx #4
@hex:
    asl number
    rol number+1
    dex
    bne @hex
    beq @sum
@decimal:
    ; Reject before 10*v+d: floor(65535/10)=$1999, remainder 5.
    lda number+1
    cmp #$19
    bcc @times
    bne invalid_number
    lda number
    cmp #$99
    bcc @times
    bne invalid_number
    lda digit
    cmp #6
    bcs invalid_number
@times:
    asl number
    rol number+1
    lda number
    sta twice
    lda number+1
    sta twice+1
    asl number
    rol number+1
    asl number
    rol number+1
    clc
    lda twice
    adc number
    sta number
    lda twice+1
    adc number+1
    sta number+1
@sum:
    lda digit
    clc
    adc number
    sta number
    bcc :+
    inc number+1
:   jsr drop
    jsr peek
    bcs @done
    jsr digit_value
    bcs @add
    ; digit_value leaves A unspecified for non-digits.
    lda queue
    jsr is_word
    bcs invalid_number
@done:
    lda #T_NUM
    rts
invalid_number:
    jmp bad_token
digit_value:
    jsr is_digit
    bcc :+
    sec
    sbc #'0'
    rts                 ; C=1
:   ldx radix
    cpx #16
    bne no_digit
    ora #$20
    cmp #'a'
    bcc no_digit
    cmp #'g'
    bcs no_digit
    sec
    sbc #'a'-10
    rts
no_digit:
    clc
    rts

punctuation:
    sta op
    ldx #singles_end-singles
@check:
    dex
    bmi @bad
    cmp singles,x
    bne @check
    jsr drop
    ldx op
    cpx #'<'
    bne @pairs
    jsr peek
    bcs @single
    cmp #'+'
    bne @pairs
    jsr peek_second
    bcs @single
    cmp #'>'
    bne @single
    jsr drop
    jsr drop
    lda #T_WADD
    rts
@pairs:
    ; Only the first eight starters below need a second byte.
    ldx #7
@pair:
    lda op
    cmp starts,x
    bne @prev
    stx kw_index
    jsr peek
    bcs @single
    ldx kw_index
    cmp seconds,x
    bne @prev
    jsr drop
    txa
    ora #T_EQ
    rts
@prev:
    dex
    bpl @pair
@single:
    lda op
    cmp #'!'
    beq @bad
    rts
@bad:
    jmp bad_token

; Called after an opening quote token. A=literal byte with C clear;
; C set at real closing quote (consumed). No escape, buffer or semantic length cap.
string_byte:
    jsr peek
    bcs @invalid
    cmp #'"'
    beq @end
    cmp #$20
    bcc @invalid
    cmp #$7f
    bcs @invalid
    sta op
    jsr drop
    lda op
    clc
    rts
@end:
    jsr drop
    sec
    rts
@invalid:
    jmp bad_here

singles: .byte ";{}[](),",'"',"=+-&|^<>!"
singles_end:
starts: .byte "=!<>+-<>"
seconds: .byte "====+-<>"
.macro keyword_entry id, spelling
    id = T_KEY + keyword_count
    keyword_count .set keyword_count+1
    .byte .strlen(spelling), spelling
.endmacro
keyword_count .set 0
keywords:
    keyword_entry T_A, "A"
    keyword_entry T_X, "X"
    keyword_entry T_Y, "Y"
    keyword_entry T_BYTE, "byte"
    keyword_entry T_WORD, "word"
    keyword_entry T_ZP, "zp"
    keyword_entry T_OAM, "oam"
    keyword_entry T_CONST, "const"
    keyword_entry T_ROM, "rom"
    keyword_entry T_MMIO, "mmio"
    keyword_entry T_READ, "read"
    keyword_entry T_WRITE, "write"
    keyword_entry T_READWRITE, "readwrite"
    keyword_entry T_PROC, "proc"
    keyword_entry T_NMI, "nmi"
    keyword_entry T_ENTRY, "entry"
    keyword_entry T_IN, "in"
    keyword_entry T_OUT, "out"
    keyword_entry T_CLOBBER, "clobber"
    keyword_entry T_USING, "using"
    keyword_entry T_CALL, "call"
    keyword_entry T_RETURN, "return"
    keyword_entry T_IF, "if"
    keyword_entry T_ELSE, "else"
    keyword_entry T_WHILE, "while"
    keyword_entry T_DO, "do"
    keyword_entry T_WIDEN, "widen"
    keyword_entry T_LO, "lo"
    keyword_entry T_HI, "hi"
    keyword_entry T_WAIT_FRAME, "wait_frame"
    .byte 0
.assert *-keywords <= 256, error, "keyword offset exceeds one byte"
