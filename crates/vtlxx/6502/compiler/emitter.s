; Fixed native templates. All multi-byte forms reserve their full size first.
.setcpu "6502"
.import session_backend_error

.export cc_push_const, cc_call, cc_return, cc_jump, cc_jz
.export cc_store_const, cc_copy_cell
.export cc_load_reg, cc_store_reg
.export cc_load_reg_byte
.export cc_storage_transfer, cc_storage_word, cc_cell_arithmetic, cc_cell_immediate
.import rt_storage
.export cc_byte_branch, cc_signed_branch
.export cc_jump_placeholder, cc_jz_placeholder, cc_patch_here, cc_jump_to
.export cc_literal_output_begin, cc_literal_output_byte, cc_literal_output_finish
.export cc_static_reset, cc_static_begin, cc_static_byte, cc_static_finish, cc_static_read
.export cc_static_start, cc_static_length, cc_static_byte_seed
.export cc_word_shift, cc_byte_shift, cc_byte_op, cc_byte_operand, cc_byte_indexed, cc_byte_wait
.import cc_reserve, cc_write_byte_raw, cc_emit_byte, cc_mark, cc_patch, cc_track_patch
.import rt_push, rt_pop_condition, rt_store_reg, rt_print_bytes
.import rt_read_static, rt_underflow, rt_static_bounds
.importzp rt_depth, rt_stack_lo, rt_stack_hi, rt_lhs, rt_rhs
.importzp rt_regs
.import owner_require_active
.importzp cc_status, cc_arg, cc_cursor

.importzp zp_phase
em_word = zp_phase + 62
em_patch = zp_phase + 64
em_index = zp_phase + 66

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_BSS"
  .else
    .segment "TARGET_BSS"
  .endif
.else
  .segment "BSS"
.endif
literal_patch: .res 2
literal_start: .res 2
literal_count: .res 1
literal_byte:  .res 1
cc_static_start: .res 2
cc_static_length: .res 2
static_patch: .res 2
static_active: .res 1
static_byte: .res 1
; Input word is owned by the caller until entry; copied before nested calls.
cc_byte_operand: .res 2

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_RODATA"
  .else
    .segment "TARGET_RODATA"
  .endif
.else
  .segment "RODATA"
.endif
; Immediate opcode bases; STORE immediate is rejected before selection.
condition_opcode: .byte $d0,$f0,$d0,$90,$b0,$90,$b0 ; NZ, EQ, NE, LT, GE, GT, LE
signed_load: .byte $a5,$a5,$a9   ; zp/imm, zp/zp, imm/zp
signed_cmp:  .byte $c9,$c5,$c5
byte_base: .byte $a9, $89, $29, $09, $49, $69, $e9

; ROM bytes for the ordinary static read. Local branches bypass the absolute
; jumps; all runtime operands relocate against the target, even when copied
; by the cross compiler. The index really is on the value stack.
static_prefix:
    ldx rt_depth
    bne :+
    jmp rt_underflow
:
word_guard_size = * - static_prefix
.assert word_guard_size = 7, error, "word shift guard size"
    dex
    lda rt_stack_hi,x
    beq :+
    jmp rt_static_bounds
:
    ldy rt_stack_lo,x
static_prefix_end:
; The emitter supplies CPY #length immediately before this fragment.
static_low_check:
    bcc :+
    jmp rt_static_bounds
:
static_low_end:
word_steps:
    asl z:rt_stack_lo-1,x
    rol z:rt_stack_hi-1,x
    lsr z:rt_stack_hi-1,x
    ror z:rt_stack_lo-1,x
.assert * - word_steps = 8, error, "word shift step widths"

static_256_size = static_prefix_end - static_prefix + 5 ; LDA abs,Y; STA zp,X
static_short_size = static_256_size + 2 + static_low_end - static_low_check
.assert static_256_size = 22 .and static_short_size = 29, error, "static read lengths"

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_CODE"
  .else
    .segment "TARGET_CODE"
  .endif
.else
  .segment "CODE"
.endif
; Private compile-time ABI: cc_byte_operand=raw16 address, A=mask (1..255),
; X=condition (0 wait for clear, 1 wait for any set bit). Inputs are copied
; before calls. Clobbers A/X/Y and flags, plus emitter-owned em_word,
; em_patch and em_index (zp_phase+62..66), whose lifetime ends on return.
; Caller must not keep emitter scratch live across this call. Arena and owner
; scratch occupy distinct ranges. No runtime scratch or stack is used.
cc_byte_wait:
    sta em_index
    stx em_patch
    lda cc_byte_operand
    sta em_word
    lda cc_byte_operand+1
    sta em_word+1
    jsr owner_require_active
    lda em_index
    beq @bad
    lda em_patch
    cmp #2
    bcs @bad
    lda #8
    ldx em_word+1
    beq :+
    lda #9
:
    jsr cc_reserve
    lda #$a5
    ldx em_word+1
    beq :+
    lda #$ad
:
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_word+1
    beq :+
    jsr cc_write_byte_raw
:
    lda #$aa
    jsr cc_write_byte_raw
    lda #$29
    jsr cc_write_byte_raw
    lda em_index
    jsr cc_write_byte_raw
    lda #$d0
    ldx em_patch
    beq :+
    lda #$f0
:
    jsr cc_write_byte_raw
    lda #$f9
    ldx em_word+1
    beq :+
    lda #$f8
:
    jsr cc_write_byte_raw
    lda #$8a
    jmp cc_write_byte_raw
@bad:
    jmp byte_bad

; Private ABI: A=operation 0..6 (LOAD, STORE, AND, OR, XOR, ADD,
; SUB), X=kind (0 immediate, 1 raw address, 2 Cell byte), and
; cc_byte_operand=immediate/address or index,selector (0 low, 1 high).
; Immediate uses only the low byte; the high byte is ignored. The caller
; validates the source value as u8 before invoking this private entry.
; All input is saved before owner/reserve calls. em_word, em_index and
; em_patch are emitter-owned compile-phase scratch, dead on return.
cc_byte_op:
    sta em_index
    stx em_patch
    lda cc_byte_operand
    sta em_word
    lda cc_byte_operand+1
    sta em_word+1
    jsr owner_require_active
    lda em_index
    cmp #7
    bcc :+
    jmp byte_bad
:
    lda em_patch
    cmp #3
    bcc :+
    jmp byte_bad
:
    cmp #2
    bne @not_cell
    lda em_word
    cmp #26
    bcs byte_bad
    asl a
    clc
    adc #<rt_regs
    sta em_word
    lda em_word+1
    cmp #2
    bcs byte_bad
    clc
    adc em_word
    sta em_word
    lda #1
    sta em_patch
    bne @mode_ready
@not_cell:
    lda em_patch
    bne @address
    lda em_index
    cmp #1
    beq byte_bad
    bne @mode_ready
@address:
    lda em_word+1
    beq @mode_ready
    inc em_patch
@mode_ready:
    ; Mode is 0 immediate, 1 zero page, 2 absolute.
byte_select_opcode:
    ldx em_index
    lda byte_base,x
    ldx em_patch
    clc
    adc byte_delta,x
    sta em_patch+1
byte_select_done:
    lda #2
    ldx em_patch
    cpx #2
    bne @length_prefix
    clc
    adc #1
@length_prefix:
    ldx em_index
    cpx #5
    bcc @reserve
    clc
    adc #1
@reserve:
    jsr cc_reserve
    lda em_index
    cmp #5
    bcc @opcode
    lda #$18
    ldx em_index
    cpx #5
    beq @prefix
    lda #$38
@prefix:
    jsr cc_write_byte_raw
@opcode:
    lda em_patch+1
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_patch
    cmp #2
    bne @done
    lda em_word+1
    jsr cc_write_byte_raw
@done:
    rts
byte_bad:
    lda #3
    jmp session_backend_error

; Private ABI: A=direction (0 left, 1 right), X=count (1..7). Reserve
; the entire run before writing. em_patch / em_index are dead on return.
cc_byte_shift:
    sta em_patch
    stx em_index
    jsr owner_require_active
    lda em_patch
    cmp #2
    bcs byte_bad
    lda em_index
    beq byte_bad
    cmp #8
    bcs byte_bad
    jsr cc_reserve
    lda #$0a                    ; ASL A
    ldx em_patch
    beq @emit
    lda #$4a                    ; LSR A
@emit:
    jsr cc_write_byte_raw       ; preserves A, not Y
    dec em_index
    bne @emit
    rts

; Private ABI: A=0 read, 1 store; X=Cell index 0..25;
; cc_byte_operand=raw 16-bit base. Clobbers A, X, Y, flags and the
; emitter-owned em_word, em_patch, em_index; inputs are saved before calls.
; Generated LDY zp preserves the runtime working value A for store.
cc_byte_indexed:
    sta em_patch
    stx em_index
    lda cc_byte_operand
    sta em_word
    lda cc_byte_operand+1
    sta em_word+1
    jsr owner_require_active
    lda em_patch
    cmp #2
    bcs byte_bad
    lda em_index
    cmp #26
    bcs byte_bad
    asl a
    clc
    adc #<rt_regs
    sta em_index
    lda #5
    jsr cc_reserve
    lda #164
    jsr cc_write_byte_raw
    lda em_index
    jsr cc_write_byte_raw
    lda #185
    ldx em_patch
    beq :+
    lda #153
:
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_word+1
    jmp cc_write_byte_raw

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_RODATA"
  .else
    .segment "TARGET_RODATA"
  .endif
.else
  .segment "RODATA"
.endif
byte_delta: .byte 0, $fc, 4
.assert <rt_regs + 51 <= $ff, lderror, "Cell registers must fit in zero page"
.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_CODE"
  .else
    .segment "TARGET_CODE"
  .endif
.else
  .segment "CODE"
.endif
; Static payload operations are sequential and require an active top-level
; owner. A fatal error aborts the compile session; only successful
; finish exposes cc_static_start/cc_static_length to the frontend.
cc_static_reset:
    lda #0
    sta static_active
    rts

cc_static_begin:
    jsr owner_require_active
    lda static_active
    bne @bad
    jsr cc_jump_placeholder
    sta static_patch
    stx static_patch+1
    jsr cc_mark
    sta cc_static_start
    stx cc_static_start+1
    lda #0
    sta cc_static_length
    sta cc_static_length+1
    lda #1
    sta static_active
@done:
    rts
@bad:
    lda #3
    jmp session_backend_error

cc_static_byte:
    sta static_byte
    lda static_active
    beq @bad
    ; Length 32768 is the largest useful payload.
    lda cc_static_length+1
    cmp #$80
    bcs @bad
    lda static_byte
    jsr cc_emit_byte
    inc cc_static_length
    bne @done
    inc cc_static_length+1
@done:
    rts
@bad:
    lda #3
    jmp session_backend_error

cc_static_finish:
    lda static_active
    beq @bad
    lda static_patch
    ldx static_patch+1
    jsr cc_patch_here
    lda #0
    sta static_active
@done:
    rts
@bad:
    lda #3
    jmp session_backend_error

; Caller sets cc_static_start and cc_static_length to a finished payload.
; Lengths 1..256 need only the linked depth/planes, payload and fatal
; entries. Keep the original full-width helper for zero and larger lengths.
cc_static_read:
    lda cc_static_length+1
    beq @low
    cmp #1
    bne @generic
    lda cc_static_length
    bne @generic
    lda #static_256_size
    bne @inline
@low:
    lda cc_static_length
    beq @generic
    lda #static_short_size
@inline:
    jsr cc_reserve
    ldx #0
@prefix:
    lda static_prefix,x
    jsr cc_write_byte_raw
    inx
    cpx #static_prefix_end-static_prefix
    bne @prefix
    lda cc_static_length
    beq @payload              ; 256 entries: high-byte test alone suffices
    lda #$c0                  ; CPY #length
    jsr cc_write_byte_raw
    lda cc_static_length
    jsr cc_write_byte_raw
    ldx #0
@bounds:
    lda static_low_check,x
    jsr cc_write_byte_raw
    inx
    cpx #static_low_end-static_low_check
    bne @bounds
@payload:
    lda #$b9                  ; LDA payload,Y
    jsr cc_write_byte_raw
    lda cc_static_start
    jsr cc_write_byte_raw
    lda cc_static_start+1
    jsr cc_write_byte_raw
    lda #$95                  ; STA rt_stack_lo,X
    jsr cc_write_byte_raw
    lda #<rt_stack_lo
    jmp cc_write_byte_raw
@generic:
    lda #19
    jsr cc_reserve
    ldx #0
@loop:
    lda #$a9
    jsr cc_write_byte_raw
    lda cc_static_start,x
    jsr cc_write_byte_raw
    lda #$85
    jsr cc_write_byte_raw
    txa
    clc
    adc #<rt_lhs
    jsr cc_write_byte_raw
    inx
    cpx #4
    bne @loop
    lda #$20
    jsr cc_write_byte_raw
    lda #<rt_read_static
    jsr cc_write_byte_raw
    lda #>rt_read_static
    jsr cc_write_byte_raw
@done:
    rts

; Ordinary byte seed only. Caller supplies a completed payload and length.
; X=index kind (0 immediate, 1 logical Cell byte); cc_byte_operand=index.
; No stack-top fetch or check: selector addresses refer to target ZP.
cc_static_byte_seed:
    stx em_index
    jsr owner_require_active
    ldx em_index
    beq @fixed
    cpx #1
    beq :+
    jmp byte_bad
:
    lda cc_byte_operand
    cmp #52
    bcc :+
    jmp byte_bad
:
    lda cc_static_length+1
    bne @long
    lda cc_static_length
    beq @bounds
    lda #12
    bne @indexed
@long:
    lda #5
@indexed:
    jsr cc_reserve
    lda #$a4                    ; LDY selector
    jsr cc_write_byte_raw
    lda cc_byte_operand
    clc
    adc #<rt_regs
    jsr cc_write_byte_raw
    lda cc_static_length+1
    bne @load_y
    lda #$c0                    ; CPY #length
    jsr cc_write_byte_raw
    lda cc_static_length
    jsr cc_write_byte_raw
    ldx #0
@check:
    lda static_low_check,x      ; BCC +3; JMP rt_static_bounds
    jsr cc_write_byte_raw
    inx
    cpx #static_low_end-static_low_check
    bne @check
@load_y:
    lda #$b9                    ; LDA payload,Y
    jsr cc_write_byte_raw
    ldx #0
    beq @address
@fixed:
    lda cc_static_length+1
    bne @load
    lda cc_byte_operand
    cmp cc_static_length
    bcs @bounds
@load:
    lda #3
    jsr cc_reserve
    lda #$ad                    ; LDA payload+index
    jsr cc_write_byte_raw
    ldx cc_byte_operand
@address:
    txa
    clc
    adc cc_static_start
    jsr cc_write_byte_raw       ; preserves carry
    lda cc_static_start+1
    adc #0
    jmp cc_write_byte_raw
@bounds:
    lda #<rt_static_bounds
    ldx #>rt_static_bounds
    jmp cc_jump

; Stream bytes into code arena chunks, with a tracked jump over each payload.
; An empty literal emits nothing. State is private to this sequential emitter.
cc_literal_output_begin:
    lda #0
    sta literal_count
    rts

; A = next validated content byte. A full chunk is finished only when the
; following byte arrives, so each emitted chunk has a count in 1..255.
cc_literal_output_byte:
    sta literal_byte
    lda literal_count
    cmp #255
    bne @start_if_needed
    jsr cc_literal_output_finish
@start_if_needed:
    lda literal_count
    bne @append
    jsr cc_jump_placeholder
    sta literal_patch
    stx literal_patch+1
    jsr cc_mark
    sta literal_start
    stx literal_start+1
@append:
    lda literal_byte
    jsr cc_emit_byte
    inc literal_count
@done:
    rts

; Reserve the entire fixed call template before patching or writing it.
cc_literal_output_finish:
    lda literal_count
    beq @done
    lda #9
    jsr cc_reserve
    lda literal_patch
    ldx literal_patch+1
    jsr cc_patch_here
    lda #$a9               ; LDA #<literal_start
    jsr cc_write_byte_raw
    lda literal_start
    jsr cc_write_byte_raw
    lda #$a2               ; LDX #>literal_start
    jsr cc_write_byte_raw
    lda literal_start+1
    jsr cc_write_byte_raw
    lda #$a0               ; LDY #count
    jsr cc_write_byte_raw
    lda literal_count
    jsr cc_write_byte_raw
    lda #$20               ; JSR rt_print_bytes
    jsr cc_write_byte_raw
    lda #<rt_print_bytes
    jsr cc_write_byte_raw
    lda #>rt_print_bytes
    jsr cc_write_byte_raw
    lda #0
    sta literal_count
@done:
    rts

; A/X = raw Cell bits. LDA #low; LDX #high; JSR rt_push.
cc_push_const:
    sta em_word
    stx em_word+1
    lda #7
    jsr cc_reserve
    lda #$a9
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda #$a2
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
emit_push_call:             ; caller has already reserved the entire template
    lda #$20
    jsr cc_write_byte_raw
    lda #<rt_push
    jsr cc_write_byte_raw
    lda #>rt_push
    jsr cc_write_byte_raw
@done:
    rts

; A/X = already resolved executable/helper address.
cc_call:
    sta em_word
    stx em_word+1
    lda #3
    jsr cc_reserve
    lda #$20
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
@done:
    rts

; Private direct assignment ABI: Y=destination (0..25).
; cc_store_const: A/X=raw Cell. cc_copy_cell: X=source (0..25).
; Each requires an active owner and reserves the actual template before writing.
cc_store_const:
    sta em_word
    stx em_word+1
    jsr reserve_assignment
    lda #$a9                    ; LDA #low; STA dst; LDA #high; STA dst+1
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda #$85
    jsr cc_write_byte_raw
    lda em_index
    jsr cc_write_byte_raw
    lda #$a9
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
    lda #$85
    bne emit_assignment_high

cc_copy_cell:
    stx em_word
    jsr reserve_assignment
    lda #$a5                    ; load both bytes before either store (also self-copy)
    jsr cc_write_byte_raw
    lda em_word
    asl a
    adc #<rt_regs               ; ASL of a valid selector clears carry
    sta em_word
    jsr cc_write_byte_raw
    lda #$a6
    jsr cc_write_byte_raw
    inc em_word
    lda em_word
    jsr cc_write_byte_raw
    lda #$85
    jsr cc_write_byte_raw
    lda em_index
    jsr cc_write_byte_raw
    lda #$86
emit_assignment_high:
    jsr cc_write_byte_raw
    inc em_index
    lda em_index
    jmp cc_write_byte_raw

reserve_assignment:
    sty em_index
    jsr owner_require_active
    lda em_index
    asl a
    adc #<rt_regs
    sta em_index
    lda #8
    jmp cc_reserve

; X = resolved Cell index 0..25; the caller owns an active owner.
; LDA zp low; LDX zp high; JSR rt_push.
cc_load_reg:
    txa
    asl a
    clc
    adc #<rt_regs
    sta em_word
    tax
    inx
    stx em_word+1
    lda #$a6
    bne emit_reg_load       ; unconditional

; Other stores still pass the index to the runtime helper.

cc_store_reg:
    lda #<rt_store_reg
    ldy #>rt_store_reg
    jmp cc_indexed_call

; X = resolved byte offset 0..51. Check owner and selector before capacity.
; LDA zp selected; LDX #0; JSR rt_push.
cc_load_reg_byte:
    jsr cc_check_reg_byte
    txa
    clc
    adc #<rt_regs
    sta em_word
    ldx #0
    stx em_word+1
    lda #$a2
; em_word holds the two load operands; save the LDX opcode across reserve.
emit_reg_load:
    sta em_index
    lda #7
    jsr cc_reserve
    lda #$a5
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_index
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
    jmp emit_push_call

cc_check_reg_byte:
    stx em_index
    jsr owner_require_active
    lda em_index
    cmp #52
    bcc :+
    jmp byte_bad
:
    ldx em_index
    rts

cc_indexed_call:
    stx em_index
    sta em_word
    sty em_word+1
    lda #5
    jsr cc_reserve
    lda #$a2
    jsr cc_write_byte_raw
    lda em_index
    jsr cc_write_byte_raw
    lda #$20
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
@done:
    rts

cc_return:
    lda #1
    jsr cc_reserve
    lda #$60
    jsr cc_write_byte_raw
@done:
    rts

; A/X = absolute target. JMP abs16.
cc_jump:
cc_jump_to:
    sta em_word
    stx em_word+1
    lda #3
    jsr cc_reserve
    lda #$4c
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
@done:
    rts

; A/X = absolute target. Pop one condition; nonzero skips absolute JMP.
cc_jz:
    sta em_word
    stx em_word+1
    lda #8
    jsr cc_reserve
    lda #$20
    jsr cc_write_byte_raw
    lda #<rt_pop_condition
    jsr cc_write_byte_raw
    lda #>rt_pop_condition
    jsr cc_write_byte_raw
    lda #$d0
    jsr cc_write_byte_raw
    lda #3
    jsr cc_write_byte_raw
    lda #$4c
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
@done:
    rts

; Patch address is the low byte of the absolute operand.
cc_jump_placeholder:
    lda cc_cursor
    clc
    adc #1
    sta em_patch
    lda cc_cursor+1
    adc #0
    sta em_patch+1
    lda #0
    tax
    jsr cc_jump
    lda em_patch
    ldx em_patch+1
    jsr cc_track_patch
    lda em_patch
    ldx em_patch+1
    rts

; Pure whole-Cell assignment. A=0 add / 1 subtract; X=left, Y=right,
; cc_byte_operand=destination. All IDs are logical. Non-overlapping words
; (or identical aliases) make the low store safe before either high read.
cc_cell_arithmetic:
    sta em_index
    stx em_word
    sty em_patch
    lda cc_byte_operand
    sta em_word+1
    jsr owner_require_active
    lda em_patch
    cmp #26
    bcs word_arithmetic_invalid
    asl a
    adc #<rt_regs
    sta em_patch
    clc
    adc #1
    sta em_patch+1
    lda #$65                    ; ADC zp
    bne word_arithmetic

; A=operation, X=left Cell, Y=destination, cc_byte_operand=raw16 literal.
; Only the RHS operand bytes and addressing opcode differ between forms.
cc_cell_immediate:
    sta em_index
    stx em_word
    sty em_word+1
    lda cc_byte_operand
    sta em_patch
    lda cc_byte_operand+1
    sta em_patch+1
    jsr owner_require_active
    lda #$69                    ; ADC immediate

word_arithmetic:
    ldx em_index
    cpx #2
    bcs word_arithmetic_invalid
    cpx #0
    beq :+
    ora #$80                    ; corresponding SBC
:
    sta em_index
    ldx #1
@resolve:
    lda em_word,x               ; destination then left; RHS already resolved
    cmp #26
    bcs word_arithmetic_invalid
    asl a
    adc #<rt_regs
    sta em_word,x
    dex
    bpl @resolve
    lda #13
    jsr cc_reserve
    lda em_index
    asl a                       ; original opcode bit 7 distinguishes SBC
    lda #$18                    ; CLC
    bcc :+
    lda #$38                    ; SEC
:
    jsr cc_write_byte_raw
    ldx #0
@plane:
    lda #$a5
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_index
    jsr cc_write_byte_raw
    lda em_patch,x
    jsr cc_write_byte_raw
    lda #$85
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
    inc em_word
    inc em_word+1
    inx
    cpx #2
    bne @plane
    rts
word_arithmetic_invalid:
    jmp byte_bad

; A=read/write (0/1), X=logical index selector, Y=full Cell. Both
; templates snapshot the index *before* the first store (including alias).
; cc_write_byte_raw preserves X, not Y. Reserve both planes in one check.
cc_storage_word:
    sta em_index
    stx em_word
    sty em_word+1
    jsr owner_require_active
    lda em_index
    cmp #2
    bcs @invalid
    lda em_word
    cmp #52
    bcs @invalid
    clc
    adc #<rt_regs
    sta em_word
    lda em_word+1
    cmp #26
    bcs @invalid
    asl a
    adc #<rt_regs
    sta em_word+1
    lda #12
    jsr cc_reserve
    lda #$a4                    ; LDY zp
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    ldx #0
@plane:
    lda em_index
    beq @read
    lda #$a5                    ; LDA zp; STA abs,Y
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
    lda #$99
    jsr @address
    jmp @next
@read:
    lda #$b9                    ; LDA abs,Y; STA zp
    jsr @address
    lda #$85
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
@next:
    inc em_word+1
    inx
    cpx #2
    bne @plane
    rts
@address:
    jsr cc_write_byte_raw
    lda #<rt_storage
    jsr cc_write_byte_raw
    txa
    clc
    adc #>rt_storage
    jmp cc_write_byte_raw
@invalid:
    jmp byte_bad

; A=plane (low/high 0/1); X=index kind (immediate/selector 0/1);
; Y=read / store immediate / store selector (0/1/2). cc_byte_operand holds
; index, value as raw bytes or logical selectors (2*Cell+H). Target storage
; is a pair of contiguous planes, not host compiler storage in NES builds.
cc_storage_transfer:
    sta em_word+1
    stx em_patch
    sty em_patch+1
    jsr owner_require_active
    lda em_word+1
    cmp #2
    bcc :+
    jmp byte_bad
:
    clc
    adc #>rt_storage
    sta em_word+1
    ldx em_patch
    cpx #2
    bcs @early_bad
    lda cc_byte_operand
    cpx #0
    beq @fixed
    cmp #52
    bcs @early_bad
    clc
    adc #<rt_regs
    sta em_index
    lda #0
    beq @fixed
@early_bad:
    jmp byte_bad
@fixed:
    clc
    adc #<rt_storage
    sta em_word
    bcc :+
    inc em_word+1
:
    ldy em_patch+1
    cpy #3
    bcs @bad
    cpy #2
    bne :+
    lda cc_byte_operand+1
    cmp #52
    bcs @bad
:
    lda #3
    cpx #0
    beq :+
    lda #5
:
    cpy #0
    beq :+
    clc
    adc #2
:
    jsr cc_reserve
    ldx em_patch
    beq @value
    lda #$a4                    ; LDY selector
    jsr cc_write_byte_raw
    lda em_index
    jsr cc_write_byte_raw
@value:
    ldy em_patch+1
    beq @read
    lda #$a9                    ; LDA immediate / zero page
    cpy #1
    beq :+
    lda #$a5
:
    jsr cc_write_byte_raw
    lda cc_byte_operand+1
    ldy em_patch+1
    cpy #2
    bne :+
    clc
    adc #<rt_regs
:
    jsr cc_write_byte_raw
    lda #$8d                    ; STA abs / abs,Y
    bne @address
@read:
    lda #$ad                    ; LDA abs / abs,Y
@address:
    cpx #0
    beq :+
    clc
    adc #$0c
:
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda em_word+1
    jmp cc_write_byte_raw
@bad:
    jmp byte_bad

; A=condition tag, X=logical left selector 2*Cell + H, Y=right kind
; (0 immediate or NZ, 1 logical selector), cc_byte_operand low=right.
; Only the emitter maps selectors to register ZP. Neither operand has effects.
cc_byte_branch:
    sta em_index
    stx em_word
    sty em_patch
    jsr owner_require_active
    ldx em_index
    cpx #7
    bcs @bad
    lda em_word
    cmp #52
    bcs @bad
    clc
    adc #<rt_regs
    sta em_word
    lda em_patch
    cmp #2
    bcs @bad
    cmp #1
    lda cc_byte_operand
    bcc @right_ready
    cpx #0                      ; nonzero has no right selector
    beq @bad
    cmp #52
    bcs @bad
    clc
    adc #<rt_regs
@right_ready:
    sta em_word+1
    lda #7
    cpx #0
    beq @reserve
    lda #9
@reserve:
    jsr cc_reserve
    ldx em_index
    cpx #5
    bcs @reverse
    lda #$a5                    ; LDA left zp
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    cpx #0
    beq @branch
    lda #$c9                    ; CMP right imm/zp
    ldy em_patch
    beq :+
    lda #$c5
:
    jsr cc_write_byte_raw
    lda em_word+1
    jmp @compare_arg
@bad:
    jmp byte_bad
@reverse:
    lda #$a9                    ; LDA right imm/zp; CMP left zp
    ldy em_patch
    beq :+
    lda #$a5
:
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
    lda #$c5
    jsr cc_write_byte_raw
    lda em_word
@compare_arg:
    jsr cc_write_byte_raw
@branch:
    lda condition_opcode,x
branch_false_patch:
    jsr cc_write_byte_raw
    lda #3
    jsr cc_write_byte_raw
    lda #$4c
    jsr cc_write_byte_raw
    jsr cc_mark                 ; cursor is start+5 or start+7, with carry
    sta em_patch
    stx em_patch+1
    lda #0
    jsr cc_write_byte_raw
    lda #0
    jsr cc_write_byte_raw
    jmp track_em_patch

; Ordinary word IF: A=LT(0)/GE(1)/GT(2)/LE(3)/EQ(4)/NE(5), X=logical full left Cell,
; Y=immediate(0)/full Cell(1), cc_byte_operand=word/Cell index.
; CMP supplies the low-byte no-borrow carry to SBC. BVC bypasses EOR
; exactly when the high-byte sign is already the signed difference.
cc_signed_branch:
    sta em_index
    stx em_word
    sty em_patch
    jsr owner_require_active
    lda em_index
    cmp #6
    bcc :+
    jmp byte_bad
:
    lda em_word
    cmp #26
    bcc :+
    jmp byte_bad
:
    asl a
    adc #<rt_regs               ; valid Cell means carry clear
    sta em_word
    adc #1                      ; last zero-page Cell is below $ff
    sta em_word+1
    lda em_patch
    cmp #2
    bcc :+
    jmp byte_bad
:
    lda em_patch
    beq @immediate
    lda cc_byte_operand
    cmp #26
    bcc :+
    jmp byte_bad
:
    asl a
    adc #<rt_regs
    sta cc_byte_operand
    clc
    adc #1
    sta cc_byte_operand+1
@immediate:
    ldx em_index
    lda #17
    cpx #4
    bcc :+
    lda #15                     ; two CMPs, short-circuit low mismatch
:
    jsr cc_reserve
    ldx em_patch                ; 0: zp vs #imm; 1: zp vs zp
    lda em_index
    cmp #4
    bcs @ordered                ; equality never swaps operands
    cmp #2
    bcc @ordered
    ; Reverse resolved data only; opcode index 2 is #imm vs zp.
    ldy #1
@swap:
    lda em_word,y
    sta em_patch+1              ; dead until branch_false_patch sets the patch
    lda cc_byte_operand,y
    sta em_word,y
    lda em_patch+1
    sta cc_byte_operand,y
    dey
    bpl @swap
    cpx #0
    bne @ordered
    ldx #2
@ordered:
    lda signed_load,x
    jsr cc_write_byte_raw
    lda em_word
    jsr cc_write_byte_raw
    lda signed_cmp,x
    jsr cc_write_byte_raw
    lda cc_byte_operand
    jsr cc_write_byte_raw
    lda em_index
    cmp #4
    bcc @high
    lda #$d0                    ; BNE straight to false JMP (EQ) or body (NE)
    jsr cc_write_byte_raw
    lda #6
    ldy em_index
    cpy #4
    beq :+
    lda #9
:
    jsr cc_write_byte_raw
@high:
    lda signed_load,x           ; LDA high preserves the generated CMP carry
    jsr cc_write_byte_raw
    lda em_word+1
    jsr cc_write_byte_raw
    lda signed_cmp,x
    ldy em_index
    cpy #4
    bcs :+
    ora #$20                    ; order: CMP immediate/zp -> SBC immediate/zp
:
    jsr cc_write_byte_raw
    lda cc_byte_operand+1
    jsr cc_write_byte_raw
    lda em_index
    cmp #4
    bcc @sign
    beq :+
    lda #$d0                    ; high bytes unequal -> NE true
    bne :++
:
    lda #$f0                    ; high bytes equal -> EQ true
:
    jmp branch_false_patch
@sign:
    lda #$50                    ; BVC +2
    jsr cc_write_byte_raw
    lda #2
    jsr cc_write_byte_raw
    lda #$49                    ; EOR #$80
    jsr cc_write_byte_raw
    lda #$80
    jsr cc_write_byte_raw
    lsr em_index                ; bit 0 selects BMI / BPL after ordering
    lda #$30
    bcc :+
    lda #$10
:
    jmp branch_false_patch

cc_jz_placeholder:
    lda cc_cursor
    clc
    adc #6
    sta em_patch
    lda cc_cursor+1
    adc #0
    sta em_patch+1
    lda #0
    tax
    jsr cc_jz
track_em_patch:
    lda em_patch
    ldx em_patch+1
    jsr cc_track_patch
    lda em_patch
    ldx em_patch+1
    rts

cc_patch_here:
    sta em_patch
    stx em_patch+1
    jsr cc_mark
    sta cc_arg
    stx cc_arg+1
    lda em_patch
    ldx em_patch+1
    jmp cc_patch

; Private compile ABI: A=direction (0 left/1 right), X=count (1..15).
; The top is addressed with X=depth, so the runtime guard precedes all RMW.
cc_word_shift:
    sta em_patch
    stx em_index
    jsr owner_require_active
    lda em_patch
    cmp #2
    bcs @bad
    asl a
    asl a
    sta em_patch                ; offset in word_steps
    lda em_index
    beq @bad
    cmp #16
    bcs @bad
    asl a
    asl a
    adc #word_guard_size        ; count <= 15, ASL left carry clear
    jsr cc_reserve
    ldx #0
@guard:
    lda static_prefix,x
    jsr cc_write_byte_raw
    inx
    cpx #word_guard_size
    bne @guard
@step:
    ldx em_patch
@copy:
    lda word_steps,x
    jsr cc_write_byte_raw       ; clobbers Y, preserves X
    inx
    txa
    and #3
    bne @copy
    dec em_index
    bne @step
    rts

@bad:
    jmp byte_bad
