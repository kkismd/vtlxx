; Private compiler storage, not a source language interface or target RAM allocation.
.segment "ZEROPAGE": zeropage
source_len: .res 2
supplied: .res 2
pos: .res 2          ; next logical byte; FIFO owns [pos, supplied)
token_at: .res 2
buffered: .res 1
queue: .res 2
name_len: .res 1
number: .res 2
radix: .res 1
digit: .res 1
twice: .res 2
kw_index: .res 1
op: .res 1
name_top: .res 2     ; next free low-side byte
global_end: .res 2   ; published globals [names, global_end)
local_base: .res 2   ; end of pending global, start of its locals
local_end: .res 2    ; published locals [local_base, local_end)
frame_top: .res 2    ; active controls [frame_top, work_end)
ptr: .res 2
limit: .res 2
free_bytes: .res 1
want: .res 1
record_kind: .res 1
record_value: .res 2
.segment "CODE"
name_buf = $0200
work_end = $3f00
; Name record: byte length, kind, payload low/high, spelling.
header = 4
; The proc trailer holds ordered I, O, C, call depth; arrays have a length.
proc_extra = 4
frame_bytes = 3      ; kind + owner-local address/value
T_EOF = 0
T_NAME = 1
T_NUM = 2
T_EQ = $80
T_NE = $81
T_LE = $82
T_GE = $83
T_INC = $84
T_DEC = $85
T_SHL = $86
T_SHR = $87
T_WADD = $88
T_KEY = $a0
; Single-character tokens (including opening quote) return their ASCII code.

; Private array record tags; spelling is followed by the 16-bit element count.
K_BYTES = $70
K_WORDS = $71
K_OAM = $72
K_ROM = $73
; Direction mask in the low bits (read=1, write=2); no record trailer.
K_IO_R = $fd
K_IO_W = $fe
K_IO_RW = $ff

; Shared iterator over completed names. Inline to keep name lookup
; (also used on non-MMIO code) at its original cost and stack depth.
.macro advance_record next
    ldy #1
    lda (ptr),y
    tax
    dey
    lda (ptr),y
    clc
    adc #header
    jsr record_size
    clc
    adc ptr
    sta ptr
    bcc next
    inc ptr+1
    jmp next
.endmacro
