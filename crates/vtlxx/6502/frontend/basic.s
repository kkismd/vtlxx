; Streaming basic ECVTL source compiler and top-level compile/run driver.
; The only source state is one lookahead byte; no source text is retained.
.setcpu "6502"
.macpack longbranch

.importzp fe_compile_status, session_entry_sp
.import session_abort
.export fe_compile_run, fe_compile_only, fe_compile_only_external
.export fe_external_name_len, fe_external_name, fe_external_entry

.import fe_init, fe_next, cc_init, cc_begin_owner, cc_complete_owner
.import cc_define_label, cc_label_jump, cc_return
.import cc_mark, cc_jz_placeholder, cc_jump_placeholder, cc_patch_here
.import cc_byte_branch, cc_signed_branch, cc_jump_to
.import cc_is_bound, cc_publish, cc_resolve
.import cc_name, cc_name_len
.import cc_push_const, cc_call, cc_load_reg, cc_store_reg
.import cc_load_reg_byte
.import cc_store_const, cc_copy_cell, cc_cell_arithmetic, cc_cell_immediate
.import cc_static_byte_seed
.import cc_word_shift, cc_byte_shift, cc_byte_op, cc_byte_operand, cc_byte_indexed, cc_byte_wait
.import cc_static_begin, cc_static_byte, cc_static_finish, cc_static_read
.import cc_static_start, cc_static_length
.import cc_literal_output_begin, cc_literal_output_byte, cc_literal_output_finish
.import rt_init, rt_load_storage, rt_store_storage
.import rt_load_storage_low, rt_load_storage_high
.import cc_storage_transfer, cc_storage_word
.import rt_peek, rt_poke
.import rt_add, rt_sub, rt_mul, rt_div, rt_rem
.import rt_and, rt_or, rt_xor
.import cell_add, cell_sub, cell_mul
.importzp rt_lhs, rt_rhs, rt_result
.import rt_eq, rt_ne, rt_lt, rt_le, rt_gt, rt_ge
.import rt_print_number, rt_print_char, rt_read_char, rt_try_read_char, rt_read_entropy
.importzp fe_status, cc_arg
.import compile_halt

; Compile-private CPU stack guard (#417/#424). The audited unguarded
; increment is at most 24 bytes; reserve one further byte at the page bottom.
; No pushes here or on the fatal path. A/Y are preserved; X/N/Z/C are dead at
; each use (operand's incoming Z must be consumed BEFORE this macro).
; Re-audit linked calls, temporary pushes and entry coverage when changing
; these paths, the adapter or cc65 library. See docs/ecvtl-6502-stack-guard.md.
.macro compile_stack_guard
    tsx
    cpx #25
    bcs :+
    jmp compile_stack_exhausted
:
.endmacro

.importzp zp_phase
.segment "ZEROPAGE"

look_state = zp_phase + 0        ; 0 empty, 1 byte, 2 frame end, 3 transport error
look_byte = zp_phase + 1
byte_write = zp_phase + 2       ; 0 ordinary, 1..52 fixed Cell, 53/54 storage L/H
assignment = zp_phase + 3       ; 0 disabled, 1 first atom, 2 emitted
STORAGE_WRITE_LOW = 53
STORAGE_WRITE_HIGH = 54
target_index = zp_phase + 11
nesting = zp_phase + 12
structured_depth = zp_phase + 13
; Nonzero only between a naked IF left Cell and its first resolved RHS.
if_pending = zp_phase + 14
while_offset = zp_phase + 16
patch_scratch = zp_phase + 17
while_word = zp_phase + 19
negative = zp_phase + 21
literal = zp_phase + 22
digit = zp_phase + 24
operator_index = zp_phase + 25
.segment "ZEROPAGE"
entry:             .res 2

fe_defer_error:    .res 1 ; only while classifying a constant value reader error
chunk_count = zp_phase + 26
chunk_index = zp_phase + 27
chunk_target = zp_phase + 28
call_target = zp_phase + 31
constant_count = zp_phase + 33
constant_length = zp_phase + 34
constant_slot = zp_phase + 35
constant_index = zp_phase + 36
constant_char = zp_phase + 37
constant_ptr = zp_phase + 38

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_RODATA"
  .else
    .segment "TARGET_RODATA"
  .endif
.else
  .segment "RODATA"
.endif
operator_chars: .byte '+','-','*','/','%','<','>','&','|','^'
operator_low:   .byte <rt_add,<rt_sub,<rt_mul,<rt_div,<rt_rem,<rt_lt,<rt_gt,<rt_and,<rt_or,<rt_xor
operator_high:  .byte >rt_add,>rt_sub,>rt_mul,>rt_div,>rt_rem,>rt_lt,>rt_gt,>rt_and,>rt_or,>rt_xor
operator_count = * - operator_high
; Indices match cc_signed_branch: LT, GE, reversed LT, reversed GE, EQ, NE.
signed_helpers: .word rt_lt, rt_ge, rt_gt, rt_le, rt_eq, rt_ne
signed_helpers_size = * - signed_helpers

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_BSS"
  .else
    .segment "TARGET_BSS"
  .endif
.else
  .segment "BSS"
.endif
constant_name: .res 16
constant_table: .res 128*22 ; name[17], kind, value/start, length
static_slots: .res 16
static_state: .res 1
definition_kind: .res 1
while_loop_targets: .res 16*2
structured_patches: .res 16*2
top_level_chunk_targets: .res 65*2
definition_name: .res 8
definition_length: .res 1
; Live only during a top-level integer declaration, across reader and lookup calls.
constant_definition_name: .res 16
constant_definition_length: .res 1
constant_accumulator: .res 2
constant_operator: .res 1
byte_mode: .res 1
byte_initialized: .res 1
byte_target: .res 1
byte_address: .res 2
byte_operation: .res 1
; Destination survives the entire RHS; index_temp survives reader calls only.
byte_indexed_target: .res 1
byte_target_index: .res 1
byte_index_temp: .res 1
; Caller input is independent of the source and parser scratch. On successful
; external compilation only, fe_external_entry is valid until the next session.
fe_external_name_len: .res 1
fe_external_name: .res 8
fe_external_entry: .res 2
external_length: .res 1
external_name: .res 8
external_found: .res 1

.ifdef NES_CROSS
  .ifdef NES_CROSS_HOST
    .segment "HOST_CODE"
  .else
    .segment "TARGET_CODE"
  .endif
.else
  .segment "CODE"
.endif
; Carry clear on success; A/X is the completed entry. Compile errors never
; enter generated code. The caller may inspect fe_compile_status/cc_status.
; CPU stack exhaustion alone halts immediately instead of returning.
fe_compile_run:
    jsr fe_compile_only
    bcs @failed
    jsr rt_init
    ; JSR through a completed entry, preserving a normal return address.
    lda #>(@returned-1)
    pha
    lda #<(@returned-1)
    pha
    jmp (entry)
@returned:
    lda entry
    ldx entry+1
    clc
@failed:
    rts

; Return a completed driver in A/X without starting runtime. Its arena address
; remains valid only until the next compile session reinitializes the arena.
fe_compile_only:
    lda #0
    sta external_length
    jmp fe_compile_common

; Caller supplies 1..8 ASCII lowercase bytes in fe_external_name and length
; in fe_external_name_len. Success returns driver in A/X, C clear, and the
; completed external entry in fe_external_entry. On failure C is set and the
; result is undefined. No runtime initialization or execution is performed.
fe_compile_only_external:
    tsx
    stx session_entry_sp
    lda #0
    sta fe_defer_error
    sta fe_compile_status
    lda fe_external_name_len
    jeq external_error
    cmp #9
    jcs external_error
    sta external_length
    tax
@copy_external:
    dex
    lda fe_external_name,x
    cmp #'a'
    jcc external_error
    cmp #'z'+1
    jcs external_error
    sta external_name,x
    cpx #0
    bne @copy_external
fe_compile_common:
    tsx
    stx session_entry_sp
    lda #0
    sta fe_compile_status
    sta fe_defer_error
    sta look_state
    sta nesting
    sta structured_depth
    sta chunk_count
    sta constant_count
    sta byte_mode
    sta if_pending
    sta external_found
    jsr fe_init
    jcs source_error
    jsr cc_init
    jsr fe_start_chunk
@next_statement:
    jsr skip_separators
    lda look_state
    cmp #3
    jeq source_error
    cmp #2
    beq @complete
    lda look_byte
    cmp #'.'
    beq @definition
    jsr statement
    jmp @checked
@definition:
    jsr fe_definition
@checked:
    jmp @next_statement
@complete:
    ; Close and retain the final source chunk, then make the final driver the
    ; only runtime entry. No chunk executes until the whole source compiles.
    jsr fe_finish_chunk
    jsr fe_build_driver
    lda external_length
    beq :+
    lda external_found
    jeq external_error
:
    lda entry
    ldx entry+1
    clc
    rts

external_error:
    lda #5
    jmp set_error

; Start one top-level runtime chunk. #294 uses the same operation after a
; named definition owner has completed and published.
fe_start_chunk:
    jsr cc_begin_owner
@started:
    clc
    rts

; Complete the active top-level chunk and retain only its completed u16 entry.
; Up to 64 Write definitions separate the source into at most 65 chunks.
fe_finish_chunk:
    lda chunk_count
    cmp #65
    bcc @capacity_available
    ; Chunk targets are frontend-owned compile state, not backend status.
    lda #4
    jmp set_error
@capacity_available:
    jsr cc_complete_owner
    sta chunk_target
    stx chunk_target+1
@completed:
    lda chunk_count
    asl a
    tay
    lda chunk_target
    sta top_level_chunk_targets,y
    iny
    lda chunk_target+1
    sta top_level_chunk_targets,y
    inc chunk_count
    clc
    rts

; Build a completed executable that calls every top-level chunk in source order.
; Named definition owners are deliberately absent from this runtime sequence.
fe_build_driver:
    jsr cc_begin_owner
@driver_started:
    lda #0
    sta chunk_index
@next_chunk:
    lda chunk_index
    cmp chunk_count
    beq @complete_driver
    asl a
    tay
    lda top_level_chunk_targets,y
    sta chunk_target
    iny
    lda top_level_chunk_targets,y
    tax
    lda chunk_target
    jsr cc_call
@chunk_called:
    inc chunk_index
    jmp @next_chunk
@complete_driver:
    jsr cc_complete_owner
    sta entry
    stx entry+1
@driver_completed:
    lda entry
    ldx entry+1
    clc
    rts

; Only CPU stack exhaustion bypasses ordinary return.
; The sim6502 process is discarded; no generated runtime has started.
compile_stack_exhausted:
    lda #4
    sta fe_compile_status
    lda #$84
    jmp compile_halt

source_error:
    lda #1
    bne set_error
syntax_error:
    lda #2
    bne set_error
literal_error:
    lda #3
    bne set_error
backend_error:
    lda #4
set_error:
    sta fe_compile_status
    ; Constant value readers can discover a tentative syntax/literal error
    ; before their caller classifies a transport EOF. Only those calls defer.
    lda fe_defer_error
    beq compile_abort
    sec
    rts
compile_abort:
    jmp session_abort

; Fill the single lookahead byte. Frame end is cached and never read again.
peek:
    lda look_state
    bne @ready
    jsr fe_next
    bcc @byte
    lda fe_status
    beq @end
    lda #3
    bne @state
@end:
    lda #2
@state:
    sta look_state
    rts
@byte:
    sta look_byte
    lda #1
    sta look_state
@ready:
    rts

take:
    lda #0
    sta look_state
    rts

; Stream a quoted ASCII literal to the backend without retaining source.
; Entered by tail jump from statement, whose stack guard covers these calls.
literal_output:
    jsr take
    jsr cc_literal_output_begin
@next:
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #'"'
    beq @end
    cmp #10
    jeq syntax_error
    cmp #13
    jeq syntax_error
    cmp #$80
    jcs syntax_error
    jsr cc_literal_output_byte
    jsr take
    jmp @next
@end:
    jsr take
    jsr peek
    jsr statement_end
    jsr cc_literal_output_finish
@done:
    rts

; Skip logical-line separators and comments, leaving the first target byte.
skip_separators:
    jsr peek
    lda look_state
    cmp #1
    jne @done
    lda look_byte
    cmp #';'
    beq @comment
    cmp #' '
    beq @skip
    cmp #9
    beq @skip
    cmp #10
    beq @skip
    cmp #13
    jne @done
@skip:
    jsr take
    jmp skip_separators
@comment:
    jsr take
@comment_byte:
    jsr peek
    lda look_state
    cmp #1
    bne @done
    lda look_byte
    cmp #10
    beq @skip
    jsr take
    jmp @comment_byte
@done:
    rts

; Extend a lowercase name in cc_name, preserving the first non-name byte.
; A ninth lowercase letter is always a syntax error.
scan_write_name_tail:
    lda look_state
    cmp #1
    bne @done
    lda look_byte
    cmp #'a'
    bcc @done
    cmp #'z'+1
    bcs @done
    ldx cc_name_len
    cpx #8
    bcs @bad
    sta cc_name,x
    inc cc_name_len
    jsr take
    jsr peek
    jmp scan_write_name_tail
@bad:
    jmp syntax_error
@done:
    rts

statement:
    compile_stack_guard
    lda #0
    sta byte_write
    sta assignment
    lda look_byte
    sta target_index
    jsr take
    jsr peek
    lda look_state
    cmp #1
    jne syntax_error
    lda target_index
    cmp #'@'
    beq @storage_selector
    cmp #'A'
    bcc @selector_done
    cmp #'Z'+1
    bcs @selector_done
    lda look_byte
    cmp #'H'
    beq @byte_target
    cmp #'L'
    bne @selector_done
@byte_target:
    lda target_index
    sec
    sbc #'A'
    asl a
    ldx look_byte
    cpx #'H'
    bne @selector_low
    clc
    adc #1
@selector_low:
    clc
    adc #1
    bne @save_selector
@storage_selector:
    lda look_byte
    cmp #'L'
    beq @storage_low
    cmp #'H'
    bne @selector_done
    lda #STORAGE_WRITE_HIGH
    bne @save_selector
@storage_low:
    lda #STORAGE_WRITE_LOW
@save_selector:
    sta byte_write
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
@selector_done:
    lda target_index
    cmp #'a'
    jcc @require_equals
    cmp #'z'+1
    jcs @require_equals
    lda target_index
    sta cc_name
    lda #1
    sta cc_name_len
    jsr scan_write_name_tail
@require_equals:
    lda look_byte
    cmp #'='
    jne syntax_error
    jsr take
    lda byte_write
    beq :+
    cmp #STORAGE_WRITE_LOW
    jcs storage_byte_store
    ; byte_write = 1 + 2*Cell + H. Save both pieces outside RHS scratch.
    sec
    sbc #1
    lsr a
    sta byte_target
    lda #0
    rol a
    sta byte_target_index
    lda #0
    sta byte_operation
    ; Scope the byte readers' transport-error classification to this statement.
    ; No normal statement is parsed inside a fixed body.
    inc byte_mode
    jsr ordinary_byte_seed
    jsr byte_operators
    dec byte_mode
    rts
:
    lda target_index
    cmp #'^'
    jeq fe_label
    cmp #'#'
    bne @not_jump
    ; `#=()` is an explicit return; keep numeric and named operands on the
    ; existing owner-local label path. Validate the whole empty form before
    ; emitting the existing RTS.
    jsr peek
    lda look_state
    cmp #1
    bne @label_operand
    lda look_byte
    cmp #'('
    bne @label_operand
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #')'
    jne syntax_error
    jsr take
    jsr peek
    jsr statement_end
    jmp cc_return
@label_operand:
    jmp fe_label
@not_jump:
    cmp #'%'
    jeq @conditional
    cmp #'*'
    jeq @while
    cmp #'&'
    jeq @write_definition
    lda target_index
    cmp #'~'
    beq @target_ok
    cmp #'A'
    bcc @special
    cmp #'Z'+1
    bcc @target_ok
    cmp #'a'
    bcc @special
    cmp #'z'+1
    bcc @target_ok
@special:
    cmp #'@'
    beq @target_ok
    cmp #':'
    beq @target_ok
    cmp #'?'
    beq @target_ok
    cmp #'$'
    jne syntax_error
@target_ok:
    lda target_index
    cmp #'?'
    jeq @question_output
    cmp #':'
    beq @call_operands
    lda target_index
    cmp #'a'
    jcc @compile_operand
    cmp #'z'+1
    jcs @compile_operand
    ; Resolve at compile time. Runtime code calls only the resolved target.
    jsr cc_resolve
    sta call_target
    stx call_target+1
@call_operands:
    ; `p=()` has no operands; keep its parentheses out of value().
    jsr peek
    lda look_state
    cmp #3
    bne :+
    lda target_index
    cmp #':'
    jeq source_error
    lda look_state
:
    cmp #1
    jne @compile_operand
    lda look_byte
    cmp #'('
    jne @compile_operand
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #')'
    bne @call_group
    jsr take
    jsr peek
    jsr statement_end
    lda target_index
    cmp #':'
    jeq @poke
    lda call_target
    ldx call_target+1
    jmp cc_call
@call_group:
    ; The opening parenthesis was consumed to distinguish `()` from a normal
    ; grouped operand. Compile the group contents, then continue the ordinary
    ; operator/comma path with its result already on the value stack.
    jsr enter_nesting
    lda #0
    jsr operand
    jsr close_group
    dec nesting
    lda #1
    jsr operand
    jmp @operands_ready
@question_output:
    ; Only exact `?=()` is a zero-operand newline output. Preserve ordinary
    ; grouped-expression handling whenever the parentheses are nonempty.
    jsr peek
    lda look_state
    cmp #1
    jne @compile_operand
    lda look_byte
    cmp #'"'
    jeq literal_output
    cmp #'('
    jne @compile_operand
    jsr take
    jsr peek
    lda look_state
    cmp #1
    bne @question_group
    lda look_byte
    cmp #')'
    bne @question_group
    jsr take
    jsr peek
    jsr statement_end
    lda #10
    ldx #0
    jsr cc_push_const
    lda #<rt_print_char
    ldx #>rt_print_char
    jsr cc_call
    rts
@question_group:
    ; The opener is consumed, so compile the group through the same operand
    ; path used by a Write call, then continue normal RHS parsing.
    jsr enter_nesting
    lda #0
    jsr operand
    jsr close_group
    dec nesting
    lda #1
    jsr operand
    jmp @operands_ready
@compile_operand:
    jsr peek
    lda look_state
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #'~'
    bne @value
    jsr take
    lda #1
    bne @operand
@value:
    lda target_index
    cmp #'@'
    beq @storage_write
    cmp #'A'
    bcc :+
    cmp #'Z'+1
    bcs :+
    inc assignment
:
    lda #0                      ; operand branches on entry Z
@operand:
    jsr operand
    lda assignment
    cmp #2
    jne @operands_ready
    rts                         ; legitimate, unconsumed cached terminator
@storage_write:
    ; Only reached for non-~ ordinary @=. Never retain a candidate across
    ; recursive value parsing. On disqualification emit exactly the consumed
    ; atoms, then seed the old operand continuation with its existing top.
    jsr cell_ahead
    bcc @from_value
    jsr cell_atom
    bcc @from_whole
    stx byte_address
    jsr peek
    cmp #1
    bne @from_index
    lda look_byte
    cmp #','
    bne @from_index
    jsr take
    jsr peek
    jsr cell_ahead
    bcc @other_rhs
    jsr cell_atom
    stx byte_address+1
    bcs @byte_rhs
    jsr cached_end
    bcc @whole_rhs
    ldy byte_address+1
    ldx byte_address
    lda #1
    jmp cc_storage_word
@whole_rhs:
    ldx byte_address
    jsr cc_load_reg_byte
    ldx byte_address+1
@from_whole:
    jsr cc_load_reg
    jmp @seeded
@byte_rhs:
    ldx byte_address
    jsr cc_load_reg_byte
    ldx byte_address+1
    jmp @emit_byte
@other_rhs:
    ldx byte_address
    jsr cc_load_reg_byte
@from_value:
    lda #0
    jmp @operand
@from_index:
    ldx byte_address
@emit_byte:
    jsr cc_load_reg_byte
@seeded:
    lda #1
    jsr operand
@operands_ready:
@comma:
    jsr peek
    lda look_state
    cmp #1
    bne @end
    lda look_byte
    cmp #','
    bne @end
    jsr take
    lda #0
    jsr operand
    jmp @comma

@end:
    jsr statement_end
    lda target_index
    cmp #'~'
    jeq @done
    cmp #'a'
    bcc @ordinary_store
    cmp #'z'+1
    bcc @write_call
@ordinary_store:
    cmp #'A'
    bcc @write_special
    cmp #'Z'+1
    bcs @write_special
    sec
    sbc #'A'
    tax
    jmp cc_store_reg
@write_special:
    cmp #'@'
    bne @check_poke
    lda #<rt_store_storage
    ldx #>rt_store_storage
    jmp cc_call
@check_poke:
    cmp #':'
    bne @number
@poke:
    lda #<rt_poke
    ldx #>rt_poke
    jmp cc_call
@number:
    cmp #'?'
    bne @char
    lda #<rt_print_number
    ldx #>rt_print_number
    jmp cc_call
@char:
    lda #<rt_print_char
    ldx #>rt_print_char
    jmp cc_call
@write_call:
    lda call_target
    ldx call_target+1
    jmp cc_call
@conditional:
    lda structured_depth
    cmp #16
    jcs syntax_error
    jsr peek
    lda look_state
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #'['
    jeq @condition_empty
    cmp #'~'
    beq @condition_stack
    cmp #'A'
    bcc @ordinary_condition
    cmp #'Z'+1
    bcs @ordinary_condition
    sec
    sbc #'A'
    sta byte_target             ; survives reader; never inside a fixed byte body
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    bne @condition_cell
    lda look_byte
    cmp #'H'
    beq @condition_byte
    cmp #'L'
    beq @condition_byte
@condition_cell:
    lda look_state
    cmp #1
    bne @cell_normal
    lda look_byte
    cmp #'<'
    beq @cell_compare
    cmp #'>'
    beq @cell_compare
    cmp #'='
    beq @cell_compare
    cmp #'!'
    bne @cell_normal
@cell_compare:
    jsr signed_if
    jmp @condition_patch
@cell_normal:
    ldx byte_target
    jsr cc_load_reg             ; not an assignment/direct-copy candidate
    lda #1                      ; operand takes the incoming Z flag
    jsr operand
    jmp @condition_ready
@condition_byte:
    jsr byte_condition
    jmp @condition_patch
@ordinary_condition:
    lda #0
    jsr operand
    jmp @condition_ready
@condition_stack:
    ; A root `~` continues the condition from the existing value stack.
    ; It emits no value itself; JumpIfZero later consumes the result.
    jsr take
    lda #1
    jsr operand
@condition_ready:
    jsr statement_end
    jsr cc_jz_placeholder
@condition_patch:
    sta patch_scratch
    stx patch_scratch+1
    lda structured_depth
    asl a
    tay
    lda patch_scratch
    sta structured_patches,y
    iny
    lda patch_scratch+1
    sta structured_patches,y
    jsr required_block
    jsr skip_separators
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    bne @one_arm
    lda look_byte
    cmp #'['
    bne @one_arm
    ; Replace the false patch with the end patch in this depth's frame.
    lda structured_depth
    asl a
    tay
    lda structured_patches,y
    sta patch_scratch
    iny
    lda structured_patches,y
    sta patch_scratch+1
    jsr cc_jump_placeholder
    sta while_word
    stx while_word+1
    lda structured_depth
    asl a
    tay
    lda while_word
    sta structured_patches,y
    iny
    lda while_word+1
    sta structured_patches,y
    lda patch_scratch
    ldx patch_scratch+1
    jsr cc_patch_here
    jsr required_block
@one_arm:
    lda structured_depth
    asl a
    tay
    lda structured_patches,y
    sta patch_scratch
    iny
    lda structured_patches,y
    tax
    lda patch_scratch
    jsr cc_patch_here
    rts
@condition_empty:
    jmp syntax_error
@while:
    ; Compile one ordinary RHS condition at the loop target. The generated
    ; condition code then runs again after each body jump.
    lda structured_depth
    cmp #16
    jcs syntax_error

    ; Mark before emitting the condition so every iteration starts there.
    jsr cc_mark
    sta while_word
    stx while_word+1
    lda structured_depth
    asl a
    tay
    lda while_word
    sta while_loop_targets,y
    iny
    lda while_word+1
    sta while_loop_targets,y

    ; Match IF's bounded RHS entry, including its root-stack form. An empty
    ; RHS (including `*=()`) and a block in condition position are invalid.
    jsr peek
    lda look_state
    cmp #1
    bne @while_syntax
    lda look_byte
    cmp #'['
    beq @while_syntax
    cmp #'~'
    beq @while_condition_stack
    lda #0
    jsr operand
    jmp @while_condition_ready
@while_condition_stack:
    jsr take
    lda #1
    jsr operand
@while_condition_ready:
    jsr statement_end

    ; The JZ consumes exactly the condition's top runtime Cell.
    jsr cc_jz_placeholder
    sta while_word
    stx while_word+1
    lda structured_depth
    asl a
    tay
    lda while_word
    sta structured_patches,y
    iny
    lda while_word+1
    sta structured_patches,y

    ; The body is one required block. Recompute the frame after nested source
    ; compilation, which may overwrite shared scratch and frame indexes.
    jsr required_block
    lda structured_depth
    asl a
    sta while_offset
    tay
    lda while_loop_targets,y
    sta while_word
    iny
    lda while_loop_targets,y
    tax
    lda while_word
    jsr cc_jump_to
    ldy while_offset
    lda structured_patches,y
    sta while_word
    iny
    lda structured_patches,y
    tax
    lda while_word
    jsr cc_patch_here
    rts
@while_syntax:
    jmp syntax_error
@done:
    rts

; Top-level `&=p [ ... ]` creates a fresh owner and publishes its completed
; Write target only after required-block compilation and owner completion.
@write_definition:
    lda structured_depth
    jne @write_definition_syntax
    jsr peek
    lda look_state
    cmp #1
    jne @write_definition_syntax
    lda look_byte
    cmp #'a'
    jcc @write_definition_syntax
    cmp #'z'+1
    jcs @write_definition_syntax
    sta cc_name
    lda #1
    sta cc_name_len
    jsr take
    jsr peek
    jsr scan_write_name_tail
    lda #0
    sta byte_mode
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    bne @write_suffix_done
    lda look_byte
    cmp #','
    bne @write_suffix_done
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne @write_definition_syntax
    lda look_byte
    cmp #'8'
    jne @write_definition_syntax
    inc byte_mode
    jsr take
@write_suffix_done:
    jsr require_form_boundary
    jsr cc_is_bound
    bcs @write_definition_syntax
    lda cc_name_len
    sta definition_length
    tax
@save_definition_name:
    dex
    lda cc_name,x
    sta definition_name,x
    cpx #0
    bne @save_definition_name

    ; Preserve source order by finishing the prior chunk before the named
    ; owner, then resume with a fresh chunk after publication.
    jsr fe_finish_chunk
    jsr cc_begin_owner
    lda byte_mode
    beq :+
    jsr byte_block
    jmp :++
:
    jsr required_block
:
    jsr cc_complete_owner
    ldx definition_length
    stx cc_name_len
@restore_definition_name:
    dex
    lda definition_name,x
    sta cc_name,x
    cpx #0
    bne @restore_definition_name
    jsr cc_publish
    ; The published entry is the only candidate: skip name comparisons when
    ; no request exists, it is already resolved, or this is a normal Write.
    sta chunk_target
    stx chunk_target+1
    lda byte_mode
    beq @published
    lda external_length
    beq @published
    lda external_found
    bne @published
    lda external_length
    cmp definition_length
    bne @published
    tax
@compare_external:
    dex
    lda external_name,x
    cmp definition_name,x
    bne @published
    cpx #0
    bne @compare_external
    lda chunk_target
    sta fe_external_entry
    lda chunk_target+1
    sta fe_external_entry+1
    inc external_found
@published:
    lda #0
    sta byte_mode
    jsr fe_start_chunk
    rts
@write_definition_syntax:
    jmp syntax_error

; Numeric label operands use the compile-run constant table.
fe_label:
    jsr resolve_label_operand
    jsr statement_end
    lda target_index
    cmp #'^'
    bne @jump
    lda literal
    ldx literal+1
    jmp cc_define_label
@jump:
    lda literal
    ldx literal+1
    jmp cc_label_jump
@done:
    rts

; Top-level `.NAME := value`. The table is compile-run local and never emitted.
fe_definition:
    jsr take
    jsr scan_constant_name
    jsr constant_find
    bcc :+
    jmp syntax_error             ; duplicate
:
    lda constant_count
    cmp #128
    bcc :+
    jmp syntax_error
:
    jsr skip_horizontal
    lda look_state
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #':'
    jne syntax_error
    jsr take
    jsr peek
    lda look_state
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #'='
    jne syntax_error
    jsr take
    jsr skip_horizontal
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne literal_error
    lda #0
    sta definition_kind
    lda look_byte
    cmp #'['
    bne @integer
    lda #1
    sta definition_kind
    jsr static_definition
    jmp @publish
@integer:
    lda constant_length
    sta constant_definition_length
    tax
@save_name:
    dex
    lda constant_name,x
    sta constant_definition_name,x
    cpx #0
    bne @save_name
    jsr constant_expression
    jsr statement_end
    lda constant_definition_length
    sta constant_length
    tax
@restore_name:
    dex
    lda constant_definition_name,x
    sta constant_name,x
    cpx #0
    bne @restore_name
@publish:
    ; Validate everything before publishing a table entry.
    lda constant_count
    sta constant_slot
    jsr constant_address
    ldy #0
    ldx #0
@copy_name:
    cpx constant_length
    beq @store_value
    lda constant_name,x
    sta (constant_ptr),y
    iny
    inx
    bne @copy_name
@store_value:
    lda #0
    sta (constant_ptr),y
    ldy #17
    lda definition_kind
    sta (constant_ptr),y
    cmp #0
    beq @integer_value
    iny
    lda cc_static_start
    sta (constant_ptr),y
    iny
    lda cc_static_start+1
    sta (constant_ptr),y
    iny
    lda cc_static_length
    sta (constant_ptr),y
    iny
    lda cc_static_length+1
    sta (constant_ptr),y
    jmp @published
@integer_value:
    iny
    lda literal
    sta (constant_ptr),y
    iny
    lda literal+1
    sta (constant_ptr),y
@published:
    inc constant_count
@definition_done:
    rts

; One value and a single lookahead survive each iteration. No runtime stack or
; generated code is involved. The saved LHS and accumulator are private BSS.
constant_expression:
    jsr constant_expression_value
@next:
    lda literal
    sta constant_accumulator
    lda literal+1
    sta constant_accumulator+1
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    bne @done
    lda look_byte
    cmp #'+'
    beq @operator
    cmp #'-'
    beq @operator
    cmp #'*'
    bne @done
@operator:
    sta constant_operator
    jsr take
    jsr peek
    jsr constant_expression_value
    lda constant_accumulator
    sta rt_lhs
    lda constant_accumulator+1
    sta rt_lhs+1
    lda literal
    sta rt_rhs
    lda literal+1
    sta rt_rhs+1
    lda constant_operator
    cmp #'+'
    beq @add
    cmp #'-'
    beq @sub
    jsr cell_mul
    jmp @result
@add:
    jsr cell_add
    jmp @result
@sub:
    jsr cell_sub
@result:
    lda rt_result
    sta literal
    lda rt_result+1
    sta literal+1
    jmp @next
@done:
    rts

constant_expression_value:
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne literal_error
    lda look_byte
    cmp #'.'
    beq @name
    lda #1
    sta fe_defer_error
    lda look_byte
    cmp #'$'
    bne :+
    jsr take
    jsr parse_hex
    jmp @parsed
:
    jsr parse_literal
@parsed:
    lda #0
    sta fe_defer_error
    ; parse_literal treats a non-byte immediately after '-' as literal error.
    lda look_state
    cmp #3
    jeq source_error
    lda fe_compile_status
    jne compile_abort
    rts
@name:
    jsr take
    lda #1
    sta fe_defer_error
    jsr scan_constant_name
    lda #0
    sta fe_defer_error
    lda look_state
    cmp #3
    jeq source_error
    lda fe_compile_status
    jne compile_abort
    jsr constant_find
    jcc syntax_error
    jsr constant_kind
    jne syntax_error
    jsr constant_load_value
@done:
    rts

; State: 0 initial, 1 element, 2 comma, 3 whitespace after element.
static_definition:
    jsr take
    jsr cc_static_begin
    lda #0
    sta static_state
@next:
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #']'
    jeq @close
    cmp #','
    jeq @comma
    cmp #';'
    jeq @comment
    cmp #' '
    jeq @space
    cmp #9
    jeq @space
    cmp #10
    jeq @space
    cmp #13
    jeq @space
    lda static_state
    cmp #1
    jeq syntax_error
    lda look_byte
    cmp #'"'
    beq @string
    cmp #'$'
    beq @hex
    cmp #'0'
    jcc syntax_error
    cmp #'9'+1
    jcs syntax_error
    jsr parse_literal
    jmp @byte
@hex:
    jsr take
    jsr parse_hex
@byte:
    lda literal+1
    jne literal_error
    lda literal
    jsr cc_static_byte
    jmp @element
@string:
    jsr take
@string_next:
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #'"'
    beq @string_end
    cmp #$20
    jcc syntax_error
    cmp #$7f
    jcs syntax_error
    jsr cc_static_byte
    jsr take
    jmp @string_next
@string_end:
    jsr take
@element:
    lda #1
    sta static_state
    jmp @next
@space:
    lda static_state
    cmp #1
    bne :+
    lda #3
    sta static_state
:
    jsr take
    jmp @next
@comment:
    lda static_state
    cmp #1
    bne :+
    lda #3
    sta static_state
:
    jsr take
@comment_next:
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #10
    beq @space
    jsr take
    jmp @comment_next
@comma:
    lda static_state
    cmp #1
    beq :+
    cmp #3
    jne syntax_error
:
    lda #2
    sta static_state
    jsr take
    jmp @next
@close:
    lda static_state
    cmp #2
    jeq syntax_error
    jsr take
    jsr peek
    jsr statement_end
    jsr cc_static_finish
@done:
    rts

; Consume only space and tab; a newline cannot occur inside a declaration.
skip_horizontal:
    jsr peek
    lda look_state
    cmp #1
    bne @done
    lda look_byte
    cmp #' '
    beq @skip
    cmp #9
    bne @done
@skip:
    jsr take
    jmp skip_horizontal
@done:
    rts

expect_comma:
    jsr peek
    lda look_state
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #','
    jne syntax_error
    jmp take

; Resolve decimal or named integer label operand into literal, restricted to
; the non-negative signed-i16 range shared with the portable numeric labels.
resolve_label_operand:
    jsr read_raw16
    bne @bad_range
    lda literal+1
    bmi @bad_range
    clc
    rts
@bad_range:
    jmp literal_error

; Read a raw16 integer into literal. A is nonzero only for a decimal minus.
read_raw16:
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #'$'
    beq @hex
    cmp #'-'
    beq @decimal
    cmp #'0'
    bcc @named
    cmp #'9'+1
    bcc @decimal
@named:
    cmp #'.'
    jne syntax_error
    jsr take
    jsr scan_constant_name
    jsr constant_find
    bcs :+
    jmp syntax_error
:
    jsr constant_kind
    jne syntax_error
    jsr constant_load_value
    lda #0
    rts
@decimal:
    jsr parse_literal
    lda negative
    rts
@hex:
    jsr take
    jsr parse_hex
    lda #0
    rts

; Scan [A-Z][A-Z0-9_]+ into a 16-byte temporary with a bounded lookahead.
scan_constant_name:
    lda #0
    sta constant_length
    jsr peek
    lda look_state
    cmp #3
    bne :+
    lda byte_mode
    jne source_error
    lda look_state
:
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #'A'
    jcc syntax_error
    cmp #'Z'+1
    jcs syntax_error
    lda #0
    sta constant_length
scan_constant_tail:
@name_byte:
    lda look_byte
    sta constant_char
    lda constant_length
    cmp #16
    bcc :+
    jmp syntax_error
:
    tax
    lda constant_char
    sta constant_name,x
    inc constant_length
    jsr take
    jsr peek
    lda look_state
    cmp #1
    bne @name_end
    lda look_byte
    cmp #'A'
    bcc @not_upper
    cmp #'Z'+1
    bcc @name_byte
@not_upper:
    cmp #'0'
    bcc @name_end
    cmp #'9'+1
    bcc @name_byte
    cmp #'_'
    beq @name_byte
@name_end:
    lda look_state
    cmp #3
    bne :+
    lda byte_mode
    jne source_error
:
    lda constant_length
    cmp #2
    bcs :+
    jmp syntax_error
:
    rts

; Carry set means the bounded name is already present.
constant_find:
    lda #0
    sta constant_slot
    lda #<constant_table
    sta constant_ptr
    lda #>constant_table
    sta constant_ptr+1
@find_slot:
    lda constant_slot
    cmp constant_count
    beq @not_found
    ldy #0
    ldx #0
@compare:
    cpx constant_length
    beq @check_end
    lda (constant_ptr),y
    cmp constant_name,x
    bne @next_slot
    iny
    inx
    bne @compare
@check_end:
    lda (constant_ptr),y
    beq @found
@next_slot:
    inc constant_slot
    clc
    lda constant_ptr
    adc #22
    sta constant_ptr
    bcc :+
    inc constant_ptr+1
:
    jmp @find_slot
@found:
    sec
    rts
@not_found:
    clc
    rts

; Copy the completed static binding at constant_ptr (not a source name).
load_static_extent:
    ldy #18
    lda (constant_ptr),y
    sta cc_static_start
    iny
    lda (constant_ptr),y
    sta cc_static_start+1
    iny
    lda (constant_ptr),y
    sta cc_static_length
    iny
    lda (constant_ptr),y
    sta cc_static_length+1
    rts

constant_load_value:
    ; Move from name start to the saved two-byte value.
    jsr constant_address
    ldy #18
    lda (constant_ptr),y
    sta literal
    iny
    lda (constant_ptr),y
    sta literal+1
    rts

constant_kind:
    jsr constant_address
    ldy #17
    lda (constant_ptr),y
    rts

; Convert constant_slot to a full 16-bit address. Entry offsets are 22 bytes;
; repeated pointer increments avoid truncating offsets above 255 into Y.
constant_address:
    lda #<constant_table
    sta constant_ptr
    lda #>constant_table
    sta constant_ptr+1
    lda constant_slot
    sta constant_index
@advance:
    lda constant_index
    beq @address_ready
    clc
    lda constant_ptr
    adc #22
    sta constant_ptr
    lda constant_ptr+1
    adc #0
    sta constant_ptr+1
    dec constant_index
    jmp @advance
@address_ready:
    rts

; Check the byte after a consumed delimiter without consuming a separator.
; Frame end is a valid boundary; opener callers reject it separately.
require_form_boundary:
    jsr peek

; Whitespace, newline, comment, or frame end terminates one statement.
statement_end:
    lda look_state
    cmp #3
    jeq source_error
    cmp #2
    beq @ok
    lda look_byte
    jsr is_statement_separator
    jne syntax_error
@ok:
    rts

; Z set iff A is a byte separator (EOF is decided by the caller).
is_statement_separator:
    cmp #' '
    beq @ok
    cmp #9
    beq @ok
    cmp #10
    beq @ok
    cmp #13
    beq @ok
    cmp #';'
@ok:
    rts

; Required source block, compiled inline into the current owner.
required_block:
    compile_stack_guard
    jsr block_opener
    lda structured_depth
    cmp #16
    jcs syntax_error
    inc structured_depth
    jsr take
    jsr require_form_boundary
    lda look_state
    cmp #2
    jeq syntax_error
@block_next:
    jsr block_input
    lda look_byte
    cmp #']'
    beq @block_close
    jsr statement
    jmp @block_next
@block_close:
    jsr take
    jsr require_form_boundary
    dec structured_depth
    rts
; Straight-line byte procedure. All scratch here is compile-only;
; the generated accumulator is the CPU A register, not a runtime allocation.
byte_block:
    compile_stack_guard
    lda #0
    sta byte_initialized
    jsr block_opener
    jsr take
    jsr require_form_boundary
@next:
    compile_stack_guard
    jsr block_input
    lda look_byte
    cmp #']'
    beq @close
    jsr byte_stmt
    jmp @next
@close:
    jsr take
    jmp require_form_boundary

; Leave the first non-separator byte in lookahead.
block_opener:
    jsr block_input
    lda look_byte
    cmp #'['
    jne syntax_error
    rts

block_input:
    jsr skip_separators
    jmp require_input_state

byte_require_input:
    jsr peek
require_input_state:
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    rts

byte_expect:
    pha
    jsr byte_require_input
    pla
    cmp look_byte
    jne syntax_error
    jmp take

byte_stmt:
    compile_stack_guard
    lda #0
    sta byte_indexed_target
    lda look_byte
    cmp #'*'
    jeq byte_wait_stmt
    sta byte_target
    cmp #'~'
    beq @target_ok
    cmp #':'
    beq @target_ok
    cmp #'A'
    jcc syntax_error
    cmp #'Z'+1
    jcs syntax_error
    sec
    sbc #'A'
    sta byte_target
    jsr take
    jsr byte_require_input
    ldx #0
    lda look_byte
    cmp #'L'
    beq @save_selector
    cmp #'H'
    jne syntax_error
    inx
@save_selector:
    ; Cell and indexed-raw destinations are disjoint. Keep the resolved
    ; selector here, not in the RHS operand or RHS index scratch.
    stx byte_target_index
@target_ok:
    jsr take
    lda #'='
    jsr byte_expect
    lda byte_target
    cmp #':'
    bne @expression
    jsr byte_require_input
    lda look_byte
    cmp #'('
    bne @address
    jsr take
    lda #1
    sta byte_indexed_target
@address:
    jsr byte_number
    lda literal
    sta byte_address
    lda literal+1
    sta byte_address+1
    lda byte_indexed_target
    beq @address_end
    lda #','
    jsr byte_expect
    jsr byte_index
    stx byte_target_index
    lda #')'
    jsr byte_expect
@address_end:
    lda #','
    jsr byte_expect
@expression:
    jsr byte_require_input
    lda look_byte
    cmp #'~'
    bne @seed
    lda byte_initialized
    jeq syntax_error
    jsr take
    jmp byte_operators
@seed:
    lda #0
    sta byte_operation
    jsr byte_arg
    lda #1
    sta byte_initialized
byte_operators:
    compile_stack_guard
    jsr peek
    lda look_state
    cmp #1
    bne @end
    lda look_byte
    cmp #'<'
    beq @shift
    cmp #'>'
    beq @shift
    ldx #4
@find:
    cmp byte_operator_chars,x
    beq @operator
    dex
    bpl @find
@end:
    jsr statement_end
    lda byte_target
    cmp #'~'
    beq @done
    cmp #':'
    bne @cell_store
    lda byte_address
    sta cc_byte_operand
    lda byte_address+1
    sta cc_byte_operand+1
    lda byte_indexed_target
    beq @fixed_store
    ldx byte_target_index
    lda #1
    jmp cc_byte_indexed
@fixed_store:
    lda #1
    tax
    jmp cc_byte_op
@cell_store:
    sta cc_byte_operand
    lda byte_target_index
    sta cc_byte_operand+1
    lda #1
    ldx #2
    jmp cc_byte_op
@done:
    rts
@operator:
    lda byte_operator_codes,x
    sta byte_operation
    jsr take
    jsr byte_arg
    jmp byte_operators

@shift:
    ldx #8
    jsr shift_count
    jsr cc_byte_shift
    jmp byte_operators

; A = first '<' or '>' (still in lookahead), X = exclusive count bound.
; A = direction (0 left, 1 right), X = count on return. Both scratch
; bytes are dead between byte operators; the destination remains live.
shift_count:
    sta byte_operation
    stx byte_index_temp
    jsr take
    lda byte_operation
    jsr byte_expect
; Both operator characters consumed. byte_operation = direction character,
; byte_index_temp = exclusive bound. Read one raw16 integer, never a value.
shift_number:
    jsr byte_number
    lda literal+1
    jne literal_error
    ldx literal
    jeq literal_error
    cpx byte_index_temp
    jcs literal_error
    lda #0
    ldy byte_operation
    cpy #'>'
    rol a
    rts

; Arguments remain frontend-owned until the entire statement is validated.
byte_wait_stmt:
    jsr take
    lda #'='
    jsr byte_expect
    jsr byte_number
    lda literal
    sta byte_address
    lda literal+1
    sta byte_address+1
    lda #','
    jsr byte_expect
    jsr byte_number
    lda literal+1
    jne literal_error
    lda literal
    jeq literal_error
    sta byte_operation
    lda #','
    jsr byte_expect
    jsr byte_number
    lda literal+1
    jne literal_error
    lda literal
    cmp #2
    jcs literal_error
    jsr statement_end
    lda byte_address
    sta cc_byte_operand
    lda byte_address+1
    sta cc_byte_operand+1
    ldx literal
    lda byte_operation
    jsr cc_byte_wait
    lda #1
    sta byte_initialized
    rts

byte_operator_chars: .byte '+','-','&','|','^'
byte_operator_codes: .byte 5,6,2,3,4

; Ordinary IF only. byte_target / byte_operation are exclusive to this
; statement, not the integer/name reader. No code is emitted until its end.
byte_condition:
    compile_stack_guard
    asl byte_target             ; logical selector = 2*index + H
    cmp #'H'                    ; guard preserves A
    bne :+
    inc byte_target
:
    jsr take
    jsr peek
    lda #0
    sta byte_operation
    lda look_state
    cmp #1
    jne @nonzero
    lda look_byte
    jsr is_statement_separator
    jeq @nonzero
    lda look_byte
    cmp #'='
    beq @equal
    cmp #'!'
    beq @not_equal
    cmp #'<'
    beq @less
    cmp #'>'
    jne syntax_error
    ldx #5                      ; >, or >=
    ldy #4
    bne @order
@less:
    ldx #3                      ; <, or <=
    ldy #6
@order:
    stx byte_operation
    sty byte_index_temp
    jsr take
    jsr byte_require_input
    lda look_byte
    cmp #'='
    bne @rhs
    ldx byte_index_temp
    stx byte_operation
    jsr take
    jmp @rhs
@equal:
    ldx #1
    bne @expect_equal
@not_equal:
    ldx #2
@expect_equal:
    stx byte_operation
    jsr take
    lda #'='
    jsr byte_expect
@rhs:
    inc byte_mode
    jsr pure_byte_operand
    dec byte_mode
    sta cc_byte_operand
    sty byte_index_temp
    jsr statement_end
    ldy byte_index_temp
    jmp @emit
@nonzero:
    jsr statement_end
    ldy #0
@emit:
    lda byte_operation
    ldx byte_target
    jmp cc_byte_branch

; Ordinary IF only. The inactive byte-destination scratch (byte_target,
; byte_address and byte_target_index) holds the left Cell, resolved runtime
; comparison and RHS kind. No recursive value may inherit if_pending.
signed_if:
    compile_stack_guard
    lda #1
    sta if_pending
    jsr operator                ; consumes exactly the normal operator
    bcc @comparison
    jsr cc_word_shift           ; operator flushed left before count parsing
    jmp @tail
@comparison:
    sta byte_address
    stx byte_address+1
    ldy #signed_helpers_size-2
@find:
    lda byte_address
    cmp signed_helpers,y
    bne @previous
    txa
    cmp signed_helpers+1,y
    beq @candidate
@previous:
    dey
    dey
    bpl @find
    bmi @not_pure
@candidate:
    sty byte_operation          ; candidate identity, not the fallback helper
    jsr peek
    lda look_state
    cmp #1
    bne @read                   ; value owns EOF/transport diagnostics
    lda look_byte
    cmp #'$'
    beq @read
    cmp #'-'
    beq @read
    cmp #'.'
    beq @read
    cmp #'0'
    bcc @not_pure
    cmp #'9'+1
    bcc @read
    cmp #'A'
    bcc @not_pure
    cmp #'Z'+1
    bcc @read
@not_pure:
    jsr flush_if_left
@read:
    jsr value                   ; only three leaf exits may remain pending
    lda if_pending
    beq @call
    lda look_state
    cmp #2
    beq @direct
    lda look_byte
    jsr is_statement_separator
    beq @direct
    ; An additional operator or invalid suffix remains in lookahead.
    jsr flush_if_left
    ldx cc_byte_operand
    lda byte_target_index
    beq @literal
    jsr cc_load_reg
    jmp @call
@literal:
    txa
    ldx cc_byte_operand+1
    jsr cc_push_const
@call:
    lda byte_address
    ldx byte_address+1
    jsr cc_call
@tail:
    lda #1
    jsr operand
    jsr statement_end
    jmp cc_jz_placeholder
@direct:
    lda #0
    sta if_pending
    lda byte_operation          ; both source atoms and the end are now known
    lsr a
    ldx byte_target
    ldy byte_target_index
    jmp cc_signed_branch

; When called at a disqualifying leaf this is a no-op outside signed_if.
flush_if_left:
    lda if_pending
    beq @done
    dec if_pending
    ldx byte_target
    jmp cc_load_reg
@done:
    rts

; Read one unsigned byte or adjacent Cell selector (Y=0/1, A=value).
; Lookahead caches the following byte. Callers set byte_mode for the
; ordinary integer reader and check their own required delimiter.
pure_byte_operand:
    compile_stack_guard
    jsr byte_require_input
    lda look_byte
    cmp #'A'
    bcc @immediate
    cmp #'Z'+1
    bcs @immediate
    sec
    sbc #'A'
    asl a
    sta cc_byte_operand
    jsr take
    jsr byte_require_input
    lda look_byte
    cmp #'L'
    beq :+
    cmp #'H'
    jne syntax_error
    inc cc_byte_operand
:
    jsr take
    jsr peek
    lda cc_byte_operand
    ldy #1
    rts
@immediate:
    jsr byte_number
    lda literal+1
    jne literal_error
    lda literal
    ldy #0
    rts

ordinary_byte_seed:
    compile_stack_guard
    jsr byte_require_input
    lda look_byte
    cmp #'.'
    beq @named
    cmp #'@'
    jne byte_arg
    jsr take
    jsr byte_require_input
    lda look_byte
    ldy #0
    cmp #'L'
    beq :+
    cmp #'H'
    jne syntax_error
    iny
:
    sty byte_address            ; unused by an ordinary Cell destination
    jsr take
    lda #'('
    jsr byte_expect
    jsr pure_byte_operand
    sta cc_byte_operand
    sty byte_index_temp
    lda #')'
    jsr byte_expect
    lda byte_address
    ldx byte_index_temp
    ldy #0
    jmp cc_storage_transfer
@named:
    jsr take
    jsr scan_constant_name
    jsr constant_find
    jcc syntax_error
    jsr constant_kind
    bne @table
    jsr constant_load_value
    jmp byte_immediate_value
@table:
    ; constant_kind left constant_ptr on the completed outer table. A named
    ; index may lookup another slot, so copy the resolved payload now.
    jsr load_static_extent
    lda #'('
    jsr byte_expect
    jsr pure_byte_operand
    sta cc_byte_operand
    sty byte_index_temp
    lda #')'
    jsr byte_expect
    ldx byte_index_temp
    jmp cc_static_byte_seed

storage_byte_store:
    compile_stack_guard
    inc byte_mode
    jsr pure_byte_operand
    sta byte_address            ; live across second operand/name resolution
    sty byte_index_temp
    lda #','
    jsr byte_expect
    jsr pure_byte_operand
    sta cc_byte_operand+1
    iny
    sty byte_operation          ; store immediate or selector
    jsr statement_end
    dec byte_mode
    lda byte_address
    sta cc_byte_operand
    lda byte_write
    sec
    sbc #STORAGE_WRITE_LOW
    ldx byte_index_temp
    ldy byte_operation
    jmp cc_storage_transfer

byte_arg:
    compile_stack_guard
    jsr byte_require_input
    lda look_byte
    cmp #':'
    beq @read
    cmp #'A'
    bcc @immediate
    cmp #'Z'+1
    bcs @immediate
    sec
    sbc #'A'
    sta cc_byte_operand
    jsr take
    jsr byte_require_input
    lda look_byte
    cmp #'H'
    beq @high
    cmp #'L'
    jne syntax_error
    lda #0
    beq @selector
@high:
    lda #1
@selector:
    sta cc_byte_operand+1
    jsr take
    ldx #2
    bne byte_emit_operand
@read:
    jsr take
    lda #'('
    jsr byte_expect
    jsr byte_number
    lda literal
    sta cc_byte_operand
    lda literal+1
    sta cc_byte_operand+1
    jsr byte_require_input
    lda look_byte
    cmp #','
    bne @fixed_read
    lda byte_operation
    jne syntax_error
    jsr take
    jsr byte_index
    stx byte_index_temp
    lda #')'
    jsr byte_expect
    ldx byte_index_temp
    lda #0
    jmp cc_byte_indexed
@fixed_read:
    lda #')'
    jsr byte_expect
    ldx #1
    bne byte_emit_operand
@immediate:
    jsr byte_number
byte_immediate_value:
    lda literal+1
    jne literal_error
    lda literal
    sta cc_byte_operand
    ldx #0
byte_emit_operand:
    lda byte_operation
    jmp cc_byte_op

; Parse an adjacent A-Z followed by L; return its zero-based Cell number in X.
byte_index:
    jsr byte_require_input
    lda look_byte
    cmp #'A'
    jcc syntax_error
    cmp #'Z'+1
    jcs syntax_error
    sec
    sbc #'A'
    sta byte_index_temp
    jsr take
    lda #'L'
    jsr byte_expect
    ldx byte_index_temp
    rts

; Literal or previously declared integer constant, leaving raw16 in literal.
byte_number:
    compile_stack_guard
    jmp read_raw16

; A=1 means the existing stack top seeds this operand. Operators are emitted
; as encountered, so every binary operation is left associative.
operand:
    bne @operators
    compile_stack_guard
    jsr value
    lda assignment
    cmp #2
    beq @done
    lda #0                      ; no later atom can own this statement
    sta assignment
@operators:
    compile_stack_guard
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #2
    beq @done
    lda look_byte
    cmp #','
    beq @done
    cmp #')'
    beq @done
    cmp #' '
    beq @done
    cmp #9
    beq @done
    cmp #10
    beq @done
    cmp #13
    beq @done
    cmp #';'
    beq @done
    jsr operator
    bcs @shift
    pha
    txa
    pha
    jsr value
    pla
    tax
    pla
    jsr cc_call
    jmp @operators
@shift:
    jsr cc_word_shift
    jmp @operators
@done:
    rts

value:
    compile_stack_guard
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #'('
    jeq @group
    cmp #'$'
    jeq @read_char
    cmp #$60
    jeq @try_read_char
    cmp #$21
    jeq @read_entropy
    cmp #$27
    jeq char_literal
    cmp #'0'
    bcc @minus
    cmp #'9'+1
    jcc @literal
@minus:
    cmp #'-'
    jeq @literal
    cmp #'.'
    beq @named
    cmp #'A'
    jcc @applied
    cmp #'Z'+1
    jcs @applied
    jsr cell_atom
    bcc @whole_reg
    txa
    pha
    jsr flush_if_left
    pla
    tax
    jmp cc_load_reg_byte
@whole_reg:
    lda if_pending
    beq :+
    stx cc_byte_operand
    sta byte_target_index       ; 1 = full Cell
    rts
:
    jsr direct_destination
    bcc :+
    jsr cc_copy_cell
    jmp assignment_emitted
:
    jmp try_cell_arithmetic
@named:
    jsr take
    jsr scan_constant_name
    jsr constant_find
    bcs :+
    jmp syntax_error
:
    jsr constant_kind
    bne @named_data
    lda look_state
    cmp #1
    bne @named_integer
    lda look_byte
    cmp #'('
    jeq syntax_error
@named_integer:
    jsr constant_load_value
    jmp emit_assignment_literal
@named_data:
    jsr flush_if_left
    lda #0
    sta assignment
    lda look_state
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #'('
    jne syntax_error
    jsr take
    jsr enter_nesting
    ldx nesting
    dex
    lda constant_slot
    sta static_slots,x
    lda #0
    jsr operand
    jsr close_group
@named_leave:
    ldx nesting
    dex
    lda static_slots,x
    sta constant_slot
    dec nesting
    jsr constant_address
    jsr load_static_extent
    jmp cc_static_read
@applied:
    cmp #'@'
    beq @applied_start
    cmp #':'
    jne syntax_error
@applied_start:
    ; This frame owns its selection until its operand list is complete.
    ; A nested static-data or applied read uses a different nesting slot.
    jsr enter_nesting
    ldx nesting
    dex
    lda look_byte
    sta static_slots,x
    jsr take
    jsr peek
    lda look_state
    cmp #3
    bne :+
    ldx nesting
    dex
    lda static_slots,x
    cmp #':'
    jeq source_error
    lda look_state
:
    cmp #1
    jne syntax_error
    ldx nesting
    dex
    lda static_slots,x
    cmp #'@'
    bne @applied_open
    lda look_byte
    cmp #'L'
    beq @applied_selector
    cmp #'H'
    bne @applied_open
@applied_selector:
    sta static_slots,x
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
@applied_open:
    lda look_byte
    cmp #'('
    jne syntax_error
    jsr take
    lda assignment
    beq @normal_index
    lda #0
    sta assignment              ; no nested operand may inherit this candidate
    ldx nesting
    dex
    lda static_slots,x
    cmp #'@'
    bne @normal_index
    jsr peek
    jsr cell_ahead
    bcc @normal_index
    jsr cell_atom
    bcc @full_index
    stx byte_address
    jsr peek
    cmp #1
    bne @other_index
    lda look_byte
    cmp #')'
    bne @other_index
    jsr close_group
    dec nesting
    jsr peek
    jsr cached_end
    bcc @storage_suffix
    lda target_index
    sec
    sbc #'A'
    tay
    ldx byte_address
    lda #0
    jsr cc_storage_word
    lda #2
    sta assignment
    rts
@storage_suffix:
    ldx byte_address
    jsr cc_load_reg_byte
    jmp @read_word
@other_index:
    ldx byte_address
    jsr cc_load_reg_byte
    jmp @seed_index
@full_index:
    jsr cc_load_reg
@seed_index:
    lda #1
    bne @parse_index
@normal_index:
    lda #0
@parse_index:
    jsr operand
@applied_comma:
    jsr peek
    lda look_state
    cmp #1
    bne @close_applied
    lda look_byte
    cmp #','
    bne @close_applied
    jsr take
    lda #0
    jsr operand
    jmp @applied_comma
@close_applied:
    jsr close_group
@leave:
    ldx nesting
    dex
    lda static_slots,x
    dec nesting
    cmp #':'
    beq @peek_byte
    cmp #'L'
    beq @read_storage_low
    cmp #'H'
    beq @read_storage_high
@read_word:
    lda #<rt_load_storage
    ldx #>rt_load_storage
    jmp cc_call
@read_storage_low:
    lda #<rt_load_storage_low
    ldx #>rt_load_storage_low
    jmp cc_call
@read_storage_high:
    lda #<rt_load_storage_high
    ldx #>rt_load_storage_high
    jmp cc_call
@peek_byte:
    lda #<rt_peek
    ldx #>rt_peek
    jmp cc_call
@literal:
    jsr parse_literal
    jmp emit_assignment_literal
@read_char:
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    bne @input
    jsr hex_digit
    bcc @input
    jsr parse_hex
    jmp emit_assignment_literal
@input:
    jsr flush_if_left
    lda #<rt_read_char
    ldx #>rt_read_char
    jmp cc_call
@try_read_char:
    jsr take
    lda #<rt_try_read_char
    ldx #>rt_try_read_char
    jmp cc_call
@read_entropy:
    jsr take
    lda #<rt_read_entropy
    ldx #>rt_read_entropy
    jmp cc_call
@group:
    lda #0
    sta assignment
    jsr take
    jsr enter_nesting
    lda #0
    jsr operand
    jsr close_group
@leave_group:
    dec nesting
@done:
    rts

; Only the first whole Cell of an ordinary whole-Cell assignment reaches
; this candidate. Left ID and kind live in otherwise inactive byte/IF
; scratch until the RHS is classified. No source rewind, speculative
; output, or state carried into nested value parsing.
try_cell_arithmetic:
    lda assignment
    cmp #1
    bne @load
    lda look_byte               ; whole Cell cached the next byte
    cmp #'+'
    beq @operator
    cmp #'-'
    bne @load
@operator:
    stx byte_target
    jsr operator                ; the existing resolver consumes + or -
    lda operator_index          ; 0=add, 1=subtract
    sta byte_operation
    jsr peek
    jsr cell_ahead
    bcc @not_cell
    jsr cell_atom
    stx byte_target_index
    bcs @byte
    jsr direct_destination
    bcc @both
    sty cc_byte_operand
    ldy byte_target_index
    ldx byte_target
    lda byte_operation
    jsr cc_cell_arithmetic
    jmp assignment_emitted
@load:
    jmp cc_load_reg
@both:
    ldx byte_target
    jsr cc_load_reg
    ldx byte_target_index
    jsr cc_load_reg
    jmp @call
@byte:
    ldx byte_target
    jsr cc_load_reg
    ldx byte_target_index
    jsr cc_load_reg_byte
@call:
    ldy byte_operation
@resolved:
    lda operator_low,y
    ldx operator_high,y
    jmp cc_call
; The operator is already consumed. Only a real cached source byte can
; start a decimal literal; never interpret look_byte left over at EOF/error.
@not_cell:
    lda look_state
    cmp #1
    bne @other
    lda look_byte
    cmp #'-'
    beq @decimal
    cmp #'0'
    bcc @other
    cmp #'9'+1
    bcs @other
@decimal:
    ; Tail-entered from guarded value. parse_literal owns literal/digit/
    ; negative, not byte_target/byte_operation. It retains the ordinary
    ; distinction between a malformed negative, frame EOF, and transport.
    jsr parse_literal
    jsr direct_destination
    bcc @decimal_prefix
    lda literal
    sta cc_byte_operand
    lda literal+1
    sta cc_byte_operand+1
    ldx byte_target
    lda byte_operation
    jsr cc_cell_immediate
    jmp assignment_emitted
@decimal_prefix:
    lda #0
    sta assignment
    ldx byte_target
    jsr cc_load_reg
    lda literal
    ldx literal+1
    jsr cc_push_const
    jmp @call
@other:
    ldx byte_target
    jsr cc_load_reg
    lda #0
    sta assignment              ; value may be recursive or side-effectful
    lda byte_operation
    pha
    jsr value
    pla
    tay
    jmp @resolved

; C set iff a cached byte starts an ordinary Cell atom.
cell_ahead:
    lda look_state
    cmp #1
    bne @no
    lda look_byte
    cmp #'A'
    bcc @no
    cmp #'Z'+1
    bcs @no
    sec
    rts
@no:
    clc
    rts

; Single ordinary Cell atom reader. Returns X = Cell (C clear) or byte
; selector (C set). Whole-Cell lookahead is cached; H/L consumes exactly
; the selector, leaving the following byte unread until its caller needs it.
cell_atom:
    lda look_byte
    sec
    sbc #'A'
    pha
    jsr take
    jsr peek
    cmp #3
    jeq source_error
    cmp #1
    bne @whole
    lda look_byte
    cmp #'H'
    beq @high
    cmp #'L'
    bne @whole
    clc
    bcc @byte
@high:
    sec
@byte:
    pla
    rol a
    tax
    jsr take
    sec
    rts
@whole:
    pla
    tax
    clc
    rts

; Cached separator/true frame end only. Source error stays with the old
; continuation. Does not consume the byte or touch X.
cached_end:
    lda look_state
    cmp #2
    beq @yes
    cmp #1
    bne @no
    lda look_byte
    jsr is_statement_separator
    bne @no
@yes:
    sec
    rts
@no:
    clc
    rts

; All reads and diagnostics belong to the ordinary parser. Select the direct
; template only from a terminator it has already observed. X (source Cell)
; is preserved; on success Y is the resolved destination.
direct_destination:
    lda assignment
    cmp #1
    bne @no
    jsr cached_end
    bcc @no
@yes:
    lda target_index
    sec
    sbc #'A'
    tay                         ; carry remains set for every legal destination
    rts
@no:
    clc
    rts

emit_assignment_literal:
    lda if_pending
    beq :+
    lda literal
    sta cc_byte_operand
    lda literal+1
    sta cc_byte_operand+1
    lda #0
    sta byte_target_index       ; 0 = integer
    rts
:
    jsr direct_destination
    lda literal
    ldx literal+1
    bcc :+
    jsr cc_store_const
assignment_emitted:
    inc assignment              ; reached only when the complete template exists
    rts
:
    jmp cc_push_const

; Character literal reader, entered by a long branch from value: with the
; opening quote as the lookahead byte. 'c' is exactly one printable ASCII
; byte other than ' itself between single quotes, with no escape syntax
; (ADR #613). The payload and the closing quote are both validated before
; anything is emitted, then the byte lowers to the same cc_push_const as a
; decimal literal. `digit` is free scratch here: it is only live inside
; parse_literal. Payload bytes such as ';', ' ' or '(' are consumed here,
; never reparsed as separators, comments or structure. This block lives
; outside value: so value:'s short branches keep their audited ranges.
char_literal:
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #$20
    jcc syntax_error
    cmp #$7f
    jcs syntax_error
    cmp #$27
    jeq syntax_error
    sta digit
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #$27
    jne syntax_error
    jsr take
    lda digit
    ldx #0
    jmp cc_push_const

enter_nesting:
    inc nesting
    lda nesting
    cmp #17
    bcc @ok
    jmp syntax_error
@ok:
    rts

close_group:
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    jne syntax_error
    lda look_byte
    cmp #')'
    jne syntax_error
    jmp take

; Convert look_byte to a nibble in A, carry set if it is a hex digit.
hex_digit:
    lda look_byte
    cmp #'0'
    bcc @no
    cmp #'9'+1
    bcc @decimal
    cmp #'A'
    bcc @no
    cmp #'F'+1
    bcs @no
    sec
    sbc #'A'-10
    sec
    rts
@decimal:
    sec
    sbc #'0'
    sec
    rts
@no:
    clc
    rts

; '$' already consumed. negative is free scratch except in decimal labels.
parse_hex:
    lda #0
    sta literal
    sta literal+1
    sta negative
@next:
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    bne @end
    jsr hex_digit
    bcc @end
    ldx negative
    cpx #4
    jcs literal_error
    sta digit
    asl literal
    rol literal+1
    asl literal
    rol literal+1
    asl literal
    rol literal+1
    asl literal
    rol literal+1
    lda literal
    ora digit
    sta literal
    inc negative
    jsr take
    jmp @next
@end:
    lda negative
    jeq literal_error
    rts

; Signed decimal literal. Check before multiply so overflow cannot wrap.
parse_literal:
    lda #0
    sta negative
    sta literal
    sta literal+1
    lda look_byte
    cmp #'-'
    bne @digits
    lda #1
    sta negative
    jsr take
    jsr peek
    lda look_state
    cmp #3
    bne :+
    lda byte_mode
    jne source_error
    lda look_state
:
    cmp #1
    jne literal_error
@digits:
    lda look_byte
    cmp #'0'
    jcc literal_error
    cmp #'9'+1
    jcs literal_error
@loop:
    lda look_byte
    sec
    sbc #'0'
    sta digit
    lda literal+1
    cmp #>3276
    bcc @multiply
    jne literal_error
    lda literal
    cmp #<3276
    bcc @multiply
    jne literal_error
    lda digit
    cmp #8
    bcc @multiply
    jne literal_error
    lda negative
    jeq literal_error
@multiply:
    ; 10*x = 2*x + 8*x, using a temporary on the CPU stack.
    asl literal
    rol literal+1
    lda literal+1
    pha
    lda literal
    pha
    asl literal
    rol literal+1
    asl literal
    rol literal+1
    pla
    clc
    adc literal
    sta literal
    pla
    adc literal+1
    sta literal+1
    lda literal
    clc
    adc digit
    sta literal
    bcc @next
    inc literal+1
@next:
    jsr take
    jsr peek
    lda look_state
    cmp #3
    jeq source_error
    cmp #1
    bne @finish
    lda look_byte
    cmp #'0'
    bcc @finish
    cmp #'9'+1
    bcc @loop
@finish:
    lda negative
    beq @emit
    sec
    lda #0
    sbc literal
    sta literal
    lda #0
    sbc literal+1
    sta literal+1
@emit:
    rts

; Built-in binary role resolution. Composite comparison consumes two bytes.
operator:
    lda look_byte
    cmp #'='
    beq @equal
    cmp #'!'
    beq @not_equal
    cmp #'<'
    beq @less
    cmp #'>'
    beq @greater
    ldx #0
@find:
    cmp operator_chars,x
    beq @found
    inx
    cpx #operator_count
    bne @find
    jmp syntax_error
@found:
    stx operator_index
    jsr take
    ldy operator_index
    lda operator_low,y
    ldx operator_high,y
    clc                         ; A/X = binary runtime target
    rts
@equal:
    lda #<rt_eq
    ldx #>rt_eq
    jmp @double
@not_equal:
    lda #<rt_ne
    ldx #>rt_ne
@double:
    pha
    txa
    pha
    jsr take
    jsr peek
    lda look_state
    cmp #1
    bne @bad_double
    lda look_byte
    cmp #'='
    bne @bad_double
    jsr take
    pla
    tax
    pla
    clc                         ; A/X = binary runtime target
    rts
@bad_double:
    pla
    pla
    jmp syntax_error
@less:
    lda #0
    sta operator_index
    lda #<rt_lt
    ldx #>rt_lt
    jmp @optional_equal
@greater:
    lda #1
    sta operator_index
    lda #<rt_gt
    ldx #>rt_gt
@optional_equal:
    pha
    txa
    pha
    jsr take
    jsr peek
    lda look_state
    cmp #1
    bne @single
    lda look_byte
    ldx operator_index
    cmp operator_chars+5,x      ; entries 5/6 are '<' / '>'
    beq @shift
    cmp #'='
    bne @single
    jsr take
    pla
    pla
    lda operator_index
    bne @greater_equal
    lda #<rt_le
    ldx #>rt_le
    clc                         ; A/X = binary runtime target
    rts
@greater_equal:
    lda #<rt_ge
    ldx #>rt_ge
    clc                         ; A/X = binary runtime target
    rts
@single:
    pla
    tax
    pla
    clc                         ; A/X = binary runtime target
    rts
@shift:
    sta byte_operation
    pla
    pla                         ; discard saved comparison target
    jsr flush_if_left           ; before reading the (possibly invalid) count
    jsr take                    ; consume only the known second character
    lda #16
    sta byte_index_temp
    inc byte_mode               ; use strict source transport for count only
    jsr shift_number
    dec byte_mode
    sec                         ; A/X = resolved direction/count
    rts
