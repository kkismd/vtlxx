; #275 backend proof. TEST_CASE selects one independent compiler operation sequence.
.setcpu "6502"
.macpack longbranch
.export _main
.import cc_init, cc_mark, cc_emit_byte, cc_patch
.import cc_reserve, cc_write_byte_raw
.import cc_push_const, cc_call, cc_return, cc_jump, cc_jz
.import cc_load_reg, cc_store_reg, cc_load_reg_byte
.import cc_store_const, cc_copy_cell
.import cc_storage_transfer
.import cc_byte_branch, cc_signed_branch, cc_storage_word, cc_cell_arithmetic
.import cc_cell_immediate
.import cc_byte_op, cc_byte_operand, cc_byte_indexed, cc_byte_wait
.importzp rt_regs, rt_stack_lo, rt_stack_hi
.import cc_jump_placeholder, cc_jz_placeholder, cc_patch_here, cc_jump_to
.import cc_begin_owner, cc_complete_owner, cc_is_bound, cc_publish, cc_resolve
.import cc_define_label, cc_label_jump
.import cc_static_begin, cc_static_byte, cc_static_finish, cc_static_read
.import cc_static_start, cc_static_length
.import cc_name_len, cc_name
.import cc_arena
.import rt_init, rt_print_number, rt_print_char, rt_push
.import serial_out, halt
.importzp cc_status, cc_arg, cc_cursor, cc_pending_count, rt_depth
.importzp session_entry_sp, fe_compile_status, sp

.macro WORD value
    lda #<(value)
    ldx #>(value)
.endmacro

; Set the private binding input for a single-character name.
.macro NAME value
    lda #1
    sta cc_name_len
    lda #value
    sta cc_name
.endmacro

.macro CELL_STORE index, selector
    lda #index
    sta cc_byte_operand
    lda #selector
    sta cc_byte_operand+1
    lda #1
    ldx #2
    jsr cc_byte_op
.endmacro

.macro OK
    lda cc_status
    beq :+
    jmp bad
:
.endmacro

.macro ERROR
    lda cc_status
    bne :+
    jmp bad
:
.endmacro

.segment "ZEROPAGE"
probe_ptr:   .res 2
entry:       .res 2

.segment "BSS"
patch:       .res 2
patch_two:   .res 2
address:     .res 2
counter:     .res 2
call_count:  .res 1
caller_sp: .res 1
software_sp: .res 2
phase: .res 1
patches: .res 98
byte_op: .res 1
byte_mode: .res 1
byte_slot: .res 1
byte_expected: .res 1
byte_target: .res 256

; #1056 each pair checks const/copy on the same owner and capacity boundary.
assign_no_owner = TEST_CASE = 115 .or TEST_CASE = 116
assign_short = TEST_CASE = 117 .or TEST_CASE = 118
assign_no_rts = TEST_CASE = 119 .or TEST_CASE = 120
assign_fits = TEST_CASE = 121 .or TEST_CASE = 122
static_capacity = TEST_CASE >= 123 .and TEST_CASE <= 131
static_short = static_capacity .and ((TEST_CASE-123) .mod 3 = 0)
static_no_rts = static_capacity .and ((TEST_CASE-123) .mod 3 = 1)
; Signed IF cases use the same capacity/owner/patch validation as byte IF.
reverse_caps = TEST_CASE >= 265 .and TEST_CASE <= 267
equality_caps = TEST_CASE >= 268 .and TEST_CASE <= 273
equality_bad = TEST_CASE >= 274 .and TEST_CASE <= 277
signed_caps = equality_caps .or (TEST_CASE >= 220 .and TEST_CASE <= 223) .or reverse_caps
signed_bad = equality_bad .or (TEST_CASE >= 224 .and TEST_CASE <= 228)
branch_capacity = (TEST_CASE >= 148 .and TEST_CASE <= 153) .or signed_caps
branch_short = TEST_CASE = 268 .or TEST_CASE = 271 .or TEST_CASE = 148 .or TEST_CASE = 151 .or TEST_CASE = 220 .or TEST_CASE = 221 .or TEST_CASE = 265
branch_no_rts = TEST_CASE = 269 .or TEST_CASE = 272 .or TEST_CASE = 149 .or TEST_CASE = 152 .or TEST_CASE = 222 .or TEST_CASE = 266
branch_bad = (TEST_CASE >= 154 .and TEST_CASE <= 158) .or signed_bad
storage_cases = TEST_CASE >= 161 .and TEST_CASE <= 178
transfer_caps = TEST_CASE >= 231 .and TEST_CASE <= 236
transfer_bad = TEST_CASE >= 237 .and TEST_CASE <= 240
byte_storage_caps = TEST_CASE >= 161 .and TEST_CASE <= 172
arithmetic_caps = TEST_CASE >= 241 .and TEST_CASE <= 246
arithmetic_bad = TEST_CASE >= 247 .and TEST_CASE <= 251
immediate_caps = TEST_CASE >= 252 .and TEST_CASE <= 257
immediate_bad = TEST_CASE >= 258 .and TEST_CASE <= 261
storage_caps = byte_storage_caps .or transfer_caps .or arithmetic_caps .or immediate_caps
storage_short = (immediate_caps .and ((TEST_CASE-252) .mod 3 = 0)) .or (arithmetic_caps .and ((TEST_CASE-241) .mod 3 = 0)) .or (byte_storage_caps .and ((TEST_CASE-161) .mod 3 = 0)) .or (transfer_caps .and ((TEST_CASE-231) .mod 3 = 0))
storage_no_rts = (immediate_caps .and ((TEST_CASE-252) .mod 3 = 1)) .or (arithmetic_caps .and ((TEST_CASE-241) .mod 3 = 1)) .or (byte_storage_caps .and ((TEST_CASE-161) .mod 3 = 1)) .or (transfer_caps .and ((TEST_CASE-231) .mod 3 = 1))
storage_bad = (TEST_CASE >= 173 .and TEST_CASE <= 178) .or transfer_bad .or arithmetic_bad .or immediate_bad
; #1093: fixed, fixed OOB, dynamic empty, dynamic short and dynamic long.
seed_caps = TEST_CASE >= 179 .and TEST_CASE <= 193
seed_short = seed_caps .and ((TEST_CASE-179) .mod 3 = 0)
seed_no_rts = seed_caps .and ((TEST_CASE-179) .mod 3 = 1)
seed_bad = TEST_CASE >= 194 .and TEST_CASE <= 196
seed_fatal = TEST_CASE = 197 .or TEST_CASE = 198
; #1149: n-1 / n / n+RTS for both accumulator shift directions.
byte_shift_caps = TEST_CASE >= 199 .and TEST_CASE <= 204
word_shift_caps = TEST_CASE >= 209 .and TEST_CASE <= 214
shift_caps = byte_shift_caps .or word_shift_caps
shift_short = (byte_shift_caps .and ((TEST_CASE-199) .mod 3 = 0)) .or (word_shift_caps .and ((TEST_CASE-209) .mod 3 = 0))
shift_no_rts = (byte_shift_caps .and ((TEST_CASE-199) .mod 3 = 1)) .or (word_shift_caps .and ((TEST_CASE-209) .mod 3 = 1))
shift_bad = (TEST_CASE >= 205 .and TEST_CASE <= 208) .or (TEST_CASE >= 215 .and TEST_CASE <= 218)
static_run = TEST_CASE >= 132 .and TEST_CASE <= 145
.segment "CODE"
_main:
    jsr rt_init
    jsr cc_init
.if TEST_CASE = 5 .or TEST_CASE = 6 .or TEST_CASE = 19 .or TEST_CASE = 21 .or TEST_CASE = 22 .or TEST_CASE = 40 .or TEST_CASE = 62 .or TEST_CASE = 63 .or TEST_CASE = 65 .or TEST_CASE = 76 .or TEST_CASE = 77 .or TEST_CASE = 86 .or TEST_CASE = 91 .or TEST_CASE = 98 .or TEST_CASE = 99 .or TEST_CASE = 100 .or (TEST_CASE >= 103 .and TEST_CASE <= 106) .or assign_short .or assign_no_rts .or assign_fits .or static_capacity .or branch_short .or storage_caps .or shift_caps .or seed_caps .or TEST_CASE = 146 .or TEST_CASE = 147
    ; Detect even a single byte written beyond the arena.
    lda #$a5
    sta cc_arena+$6000
.endif
    lda #$a5
    pha
    tsx
    stx caller_sp
    lda sp
    sta software_sp
    lda sp+1
    sta software_sp+1
    jsr probe_session
.if TEST_CASE = 4 .or TEST_CASE = 5 .or TEST_CASE = 6 .or TEST_CASE = 8 .or TEST_CASE = 9 .or TEST_CASE = 11 .or TEST_CASE = 12 .or TEST_CASE = 13 .or TEST_CASE = 15 .or TEST_CASE = 16 .or TEST_CASE = 19 .or TEST_CASE = 20 .or TEST_CASE = 21 .or TEST_CASE = 22 .or TEST_CASE = 31 .or TEST_CASE = 32 .or TEST_CASE = 33 .or TEST_CASE = 34 .or TEST_CASE = 35 .or TEST_CASE = 36 .or TEST_CASE = 37 .or TEST_CASE = 38 .or TEST_CASE = 39 .or TEST_CASE = 40 .or TEST_CASE = 41 .or TEST_CASE = 42 .or TEST_CASE = 43 .or TEST_CASE = 44 .or TEST_CASE = 45 .or TEST_CASE = 46 .or TEST_CASE = 48 .or TEST_CASE = 49 .or TEST_CASE = 51 .or TEST_CASE = 52 .or TEST_CASE = 54 .or TEST_CASE = 55 .or TEST_CASE = 56 .or TEST_CASE = 57 .or TEST_CASE = 60 .or TEST_CASE = 61 .or TEST_CASE = 62 .or TEST_CASE = 63 .or TEST_CASE = 64 .or TEST_CASE = 66 .or TEST_CASE = 67 .or TEST_CASE = 68 .or TEST_CASE = 69 .or TEST_CASE = 70 .or TEST_CASE = 71 .or TEST_CASE = 73 .or TEST_CASE = 74 .or TEST_CASE = 75 .or TEST_CASE = 76 .or TEST_CASE = 78 .or TEST_CASE = 83 .or TEST_CASE = 84 .or TEST_CASE = 85 .or TEST_CASE = 86 .or TEST_CASE = 90 .or TEST_CASE = 91 .or TEST_CASE = 94 .or TEST_CASE = 95 .or TEST_CASE = 96 .or TEST_CASE = 97 .or TEST_CASE = 98 .or TEST_CASE = 99 .or TEST_CASE = 101 .or TEST_CASE = 102 .or TEST_CASE = 103 .or TEST_CASE = 104 .or assign_no_owner .or assign_short .or assign_no_rts .or static_short .or static_no_rts .or branch_short .or branch_no_rts .or branch_bad .or shift_short .or seed_short .or shift_no_rts .or seed_no_rts .or storage_short .or storage_no_rts .or shift_bad .or seed_bad .or storage_bad .or TEST_CASE = 146
    bcs :+
    jmp bad
:
    lda fe_compile_status
    cmp #4
    beq :+
    jmp bad
:
.if TEST_CASE = 5 .or TEST_CASE = 6 .or TEST_CASE = 19 .or TEST_CASE = 21 .or TEST_CASE = 22 .or TEST_CASE = 33 .or TEST_CASE = 40 .or TEST_CASE = 62 .or TEST_CASE = 63 .or TEST_CASE = 76 .or TEST_CASE = 78 .or TEST_CASE = 86 .or TEST_CASE = 91 .or TEST_CASE = 98 .or TEST_CASE = 99 .or TEST_CASE = 103 .or TEST_CASE = 104 .or assign_short .or assign_no_rts .or static_short .or static_no_rts .or branch_short .or branch_no_rts .or shift_short .or seed_short .or shift_no_rts .or seed_no_rts .or storage_short .or storage_no_rts .or TEST_CASE = 146
    lda #1
.elseif TEST_CASE = 4 .or TEST_CASE = 16 .or TEST_CASE = 32 .or TEST_CASE = 48 .or TEST_CASE = 54 .or TEST_CASE = 55 .or TEST_CASE = 56 .or TEST_CASE = 57
    lda #2
.elseif TEST_CASE = 34 .or TEST_CASE = 52 .or TEST_CASE = 60 .or TEST_CASE = 61 .or TEST_CASE = 64 .or TEST_CASE = 66 .or TEST_CASE = 67 .or TEST_CASE = 68 .or TEST_CASE = 69 .or TEST_CASE = 70 .or TEST_CASE = 71 .or TEST_CASE = 73 .or TEST_CASE = 74 .or TEST_CASE = 75 .or TEST_CASE = 83 .or TEST_CASE = 84 .or TEST_CASE = 85 .or TEST_CASE = 90 .or TEST_CASE = 94 .or TEST_CASE = 95 .or TEST_CASE = 96 .or TEST_CASE = 97 .or TEST_CASE = 101 .or TEST_CASE = 102 .or assign_no_owner .or branch_bad .or shift_bad .or seed_bad .or storage_bad
    lda #3
.elseif TEST_CASE = 11
    lda #4
.elseif TEST_CASE = 12
    lda #5
.elseif TEST_CASE = 13
    lda #6
.elseif TEST_CASE = 15 .or TEST_CASE = 31 .or TEST_CASE = 38 .or TEST_CASE = 39 .or TEST_CASE = 41
    lda #7
.else
    lda #8
.endif
    cmp cc_status
    beq :+
    jmp bad
:
.if TEST_CASE = 4 .or TEST_CASE = 5 .or TEST_CASE = 6 .or TEST_CASE = 8 .or TEST_CASE = 15 .or TEST_CASE = 16 .or TEST_CASE = 19 .or TEST_CASE = 20 .or TEST_CASE = 21 .or TEST_CASE = 22 .or TEST_CASE = 31 .or TEST_CASE = 32 .or TEST_CASE = 33 .or TEST_CASE = 38 .or TEST_CASE = 40 .or TEST_CASE = 41 .or TEST_CASE = 48 .or TEST_CASE = 44 .or TEST_CASE = 45 .or TEST_CASE = 46 .or TEST_CASE = 49 .or TEST_CASE = 51 .or TEST_CASE = 52 .or TEST_CASE = 54 .or TEST_CASE = 55 .or TEST_CASE = 56 .or TEST_CASE = 57
    lda phase
    cmp #1
    jne bad
.endif
.if TEST_CASE = 63 .or TEST_CASE = 146
    ; Observe only how far control reached, not discarded compiler state.
    lda phase
    cmp #(TEST_CASE = 146)
    jne bad
.endif
.if assign_short .or assign_no_owner .or static_short .or branch_short .or branch_bad .or shift_short .or seed_short .or storage_short .or shift_bad .or seed_bad .or storage_bad
    lda phase               ; template never returned
    jne bad
    NAME 'p'
    jsr cc_is_bound
    jcs bad
.endif
.if TEST_CASE = 103 .or TEST_CASE = 104 .or assign_no_rts .or static_no_rts .or branch_no_rts .or storage_no_rts .or shift_no_rts .or seed_no_rts
    lda phase               ; load finished, but completion never returned
    cmp #1
    jne bad
    NAME 'p'
    jsr cc_is_bound
    jcs bad
.endif
.else
    bcc :+
    jmp bad
:
.endif
.if TEST_CASE = 5 .or TEST_CASE = 6 .or TEST_CASE = 19 .or TEST_CASE = 21 .or TEST_CASE = 22 .or TEST_CASE = 33 .or TEST_CASE = 40 .or TEST_CASE = 62 .or TEST_CASE = 63 .or TEST_CASE = 65 .or TEST_CASE = 76 .or TEST_CASE = 77 .or TEST_CASE = 86 .or TEST_CASE = 91 .or TEST_CASE = 98 .or TEST_CASE = 99 .or TEST_CASE = 100 .or (TEST_CASE >= 103 .and TEST_CASE <= 106) .or assign_short .or assign_no_rts .or assign_fits .or static_capacity .or branch_short .or storage_caps .or shift_caps .or seed_caps .or TEST_CASE = 146 .or TEST_CASE = 147
    lda cc_arena+$6000
    cmp #$a5
    jne bad
.endif
.if TEST_CASE = 54
    lda cc_arena+$6062
    cmp #$a5
    jne bad
.endif
    tsx
    cpx caller_sp
    jne bad
    lda sp
    cmp software_sp
    jne bad
    lda sp+1
    cmp software_sp+1
    jne bad
    pla
    cmp #$a5
    jne bad
    lda #'K'
    jsr serial_out
    lda #0
    jmp halt

probe_session:
    tsx
    stx session_entry_sp
.if TEST_CASE = 1
    ; PushConst, direct Call to an already resolved target, and final Return.
    jsr cc_begin_owner
    sta entry
    stx entry+1
    WORD 42
    jsr cc_push_const
    OK
    WORD rt_print_number
    jsr cc_call
    OK
    jsr cc_return
    OK
    ; Explicit Return must bypass later bytes in the same owner.
    WORD '?'
    jsr cc_push_const
    WORD rt_print_char
    jsr cc_call
    jsr cc_complete_owner
    OK
    jsr invoke
    lda rt_depth
    beq :+
    jmp bad
:
.elseif TEST_CASE = 2
    ; A forward placeholder enters later code, then a backward absolute Jump
    ; returns to an earlier block. The tail placeholder avoids looping.
    jsr cc_begin_owner
    sta entry
    stx entry+1
    jsr cc_jump_placeholder
    sta patch
    stx patch+1
    jsr cc_mark
    sta address
    stx address+1
    WORD 'B'
    jsr cc_push_const
    WORD rt_print_char
    jsr cc_call
    jsr cc_jump_placeholder
    sta patch_two
    stx patch_two+1
    lda patch
    ldx patch+1
    jsr cc_patch_here
    lda address
    ldx address+1
    jsr cc_jump_to
    lda patch_two
    ldx patch_two+1
    jsr cc_patch_here
    jsr cc_complete_owner
    OK
    jsr invoke
.elseif TEST_CASE = 3
    ; JZ consumes exactly one Cell in both paths.
    jsr cc_begin_owner
    sta entry
    stx entry+1
    WORD 0
    jsr cc_push_const
    jsr cc_jz_placeholder
    sta patch
    stx patch+1
    WORD '?'
    jsr cc_push_const
    WORD rt_print_char
    jsr cc_call
    lda patch
    ldx patch+1
    jsr cc_patch_here
    WORD 'Z'
    jsr cc_push_const
    WORD rt_print_char
    jsr cc_call
    WORD 7
    jsr cc_push_const
    jsr cc_jz_placeholder
    sta patch
    stx patch+1
    WORD 'N'
    jsr cc_push_const
    WORD rt_print_char
    jsr cc_call
    lda patch
    ldx patch+1
    jsr cc_patch_here
    jsr cc_complete_owner
    OK
    jsr invoke
    lda rt_depth
    beq :+
    jmp bad
:
.elseif TEST_CASE = 4
    ; Patch operand is the low byte of a fully emitted absolute field.
    jsr cc_jump_placeholder
    sta patch
    stx patch+1
    OK
    WORD $1234
    sta cc_arg
    stx cc_arg+1
    lda patch
    ldx patch+1
    jsr cc_patch
    OK
    lda patch
    sta cc_arg
    lda patch+1
    sta cc_arg+1
    ldy #0
    lda (cc_arg),y
    cmp #$34
    beq :+
    jmp bad
:
    iny
    lda (cc_arg),y
    cmp #$12
    beq :+
    jmp bad
:
    jsr cc_mark
    ; Three emitted bytes: low operand address + 2 = current cursor.
    sec
    sbc patch
    tay                     ; preserve low result without changing borrow
    txa
    sbc patch+1
    jne bad
    cpy #2
    jne bad
    ; A field beginning at the cursor is outside the emitted range.
    lda #1
    sta phase
    jsr cc_mark
    jsr cc_patch
.elseif TEST_CASE = 5
    ; Exactly 24576 bytes fit. The next byte aborts.
@fill:
    lda #$ea
    jsr cc_emit_byte
    OK
    inc counter
    bne :+
    inc counter+1
:
    lda counter+1
    cmp #$60
    bne @fill
    lda counter
    bne @fill
    jsr cc_mark
    sta address
    stx address+1
    lda #1
    sta phase
    lda #$ea
    jsr cc_emit_byte
.elseif TEST_CASE = 6
    ; A seven-byte PushConst fails with six bytes free.
@fill:
    lda #$ea
    jsr cc_emit_byte
    inc counter
    bne :+
    inc counter+1
:
    lda counter+1
    cmp #$5f
    bne @fill
    lda counter
    cmp #$fa                 ; 0x5ffa = 24570
    bne @fill
    OK
    jsr cc_mark
    sta address
    stx address+1
    lda #1
    sta phase
    WORD $abcd
    jsr cc_push_const
.elseif TEST_CASE = 7
    ; Reserve both bytes, then check the fixed start address and cursor separately.
    lda #$ff
    sta cc_cursor
    lda #>cc_arena+1
    sta cc_cursor+1
    lda #2
    jsr cc_reserve
    lda #$b2
    jsr cc_write_byte_raw
    lda #$a1
    jsr cc_write_byte_raw
    OK
    lda cc_cursor
    cmp #1
    jne bad
    lda cc_cursor+1
    cmp #>cc_arena+2
    jne bad
    lda #$ff
    sta probe_ptr
    lda #>cc_arena+1
    sta probe_ptr+1
    ldy #0
    lda (probe_ptr),y
    cmp #$b2
    beq :+
    jmp bad
:
    iny
    lda (probe_ptr),y
    cmp #$a1
    beq :+
    jmp bad
:
.elseif TEST_CASE = 8
    ; Distinct Write names resolve to their own completed targets.
    jsr cc_begin_owner
    jsr cc_complete_owner
    sta address
    stx address+1
    OK
    NAME 'a'
    jsr cc_publish
    OK
    jsr cc_begin_owner
    jsr cc_complete_owner
    sta patch
    stx patch+1
    OK
    NAME 'b'
    jsr cc_publish
    OK
    NAME 'a'
    jsr cc_resolve
    cmp address
    beq :+
    jmp bad
:
    cpx address+1
    beq :+
    jmp bad
:
    OK
    NAME 'b'
    jsr cc_resolve
    cmp patch
    jne bad
    cpx patch+1
    jne bad
    OK
    jsr cc_begin_owner
    jsr cc_complete_owner
    lda #1
    sta phase
    NAME 'a'
    jsr cc_publish
.elseif TEST_CASE = 9
    ; An unpublished owner cannot be bound, and an unbound slot fails resolve.
    jsr cc_begin_owner
    NAME 'a'
    jsr cc_publish
.elseif TEST_CASE = 10
    ; Forward label skips '?' and backward label repeats until helper returns 0.
    jsr cc_begin_owner
    sta entry
    stx entry+1
    WORD 1
    jsr cc_label_jump
    WORD '?'
    jsr cc_push_const
    WORD rt_print_char
    jsr cc_call
    WORD 1
    jsr cc_define_label
    OK
    WORD 'L'
    jsr cc_push_const
    WORD rt_print_char
    jsr cc_call
    WORD 2
    jsr cc_define_label
    WORD next_condition
    jsr cc_call
    jsr cc_jz_placeholder
    sta patch
    stx patch+1
    WORD 2
    jsr cc_label_jump
    lda patch
    ldx patch+1
    jsr cc_patch_here
    jsr cc_complete_owner
    OK
    jsr invoke
    lda call_count
    cmp #2
    beq :+
    jmp bad
:
    lda rt_depth
    beq :+
    jmp bad
:
.elseif TEST_CASE = 11
    jsr cc_begin_owner
    WORD 7
    jsr cc_define_label
    OK
    WORD 7
    jsr cc_define_label
.elseif TEST_CASE = 12
    jsr cc_begin_owner
    lda #1
    sta counter
@labels:
    lda counter
    ldx #0
    jsr cc_define_label
    OK
    inc counter
    lda counter
    cmp #33
    bne @labels
    WORD 33
    jsr cc_define_label
.elseif TEST_CASE = 13
    jsr cc_begin_owner
    lda #0
    sta counter
@fixups:
    WORD 7
    jsr cc_label_jump
    OK
    inc counter
    lda counter
    cmp #32
    bne @fixups
    WORD 7
    jsr cc_label_jump
.elseif TEST_CASE = 15
    ; Manual placeholders are also unresolved owner work until patched.
    jsr cc_begin_owner
    jsr cc_jump_placeholder
    OK
    lda #1
    sta phase
    jsr cc_complete_owner
.elseif TEST_CASE = 16
    ; A completed owner is frozen even though its bytes remain in the arena.
    jsr cc_begin_owner
    jsr cc_jump_placeholder
    sta patch
    stx patch+1
    jsr cc_patch_here
    jsr cc_complete_owner
    OK
    WORD $1234
    sta cc_arg
    stx cc_arg+1
    lda #1
    sta phase
    lda patch
    ldx patch+1
    jsr cc_patch
.elseif TEST_CASE = 17
    ; A resolved user binding is encoded as JSR abs16 in a later owner.
    jsr cc_begin_owner
    WORD 'Q'
    jsr cc_push_const
    WORD rt_print_char
    jsr cc_call
    jsr cc_complete_owner
    OK
    NAME 'a'
    jsr cc_publish
    OK
    jsr cc_begin_owner
    sta entry
    stx entry+1
    NAME 'a'
    jsr cc_resolve
    jsr cc_call
    jsr cc_complete_owner
    OK
    jsr invoke
.elseif TEST_CASE = 18
    ; Both ends of the register index range execute load/store templates.
    jsr cc_begin_owner
    sta entry
    stx entry+1
    WORD 'A'
    jsr cc_push_const
    ldx #0
    jsr cc_store_reg
    OK
    WORD 'Z'
    jsr cc_push_const
    ldx #25
    jsr cc_store_reg
    OK
    ldx #0
    jsr cc_load_reg
    WORD rt_print_char
    jsr cc_call
    ldx #25
    jsr cc_load_reg
    WORD rt_print_char
    jsr cc_call
    jsr cc_complete_owner
    OK
    lda entry
    sta cc_arg
    lda entry+1
    sta cc_arg+1
    ldy #0
    lda (cc_arg),y
    cmp #$a9
    beq :+
    jmp bad
:
    jsr invoke
    lda rt_depth
    beq :+
    jmp bad
:
.elseif TEST_CASE = 19
    ; Five-byte register template cannot fit into four remaining bytes.
    lda #<(cc_arena+$5ffc)
    sta cc_cursor
    lda #>(cc_arena+$5ffc)
    sta cc_cursor+1
    lda #1
    sta phase
    ldx #25
    jsr cc_store_reg
.elseif TEST_CASE = 20
    ; Availability queries are non-destructive and isolated by complete name.
    NAME 'a'
    jsr cc_is_bound
    bcc :+
    jmp bad
:
    lda cc_status
    beq :+
    jmp bad
:
    jsr cc_begin_owner
    jsr cc_complete_owner
    sta address
    stx address+1
    OK
    NAME 'a'
    jsr cc_publish
    OK
    NAME 'a'
    jsr cc_is_bound
    bcs :+
    jmp bad
:
    NAME 'a'
    jsr cc_is_bound
    bcs :+
    jmp bad
:
    lda cc_status
    beq :+
    jmp bad
:
    NAME 'b'
    jsr cc_is_bound
    bcc :+
    jmp bad
:
    NAME 'c'
    jsr cc_is_bound
    bcc :+
    jmp bad
:
    lda cc_status
    beq :+
    jmp bad
:
    ; The query leaves the published target usable and duplicate publish fails.
    NAME 'a'
    jsr cc_resolve
    cmp address
    beq :+
    jmp bad
:
    cpx address+1
    beq :+
    jmp bad
:
    jsr cc_begin_owner
    jsr cc_complete_owner
    lda #1
    sta phase
    NAME 'a'
    jsr cc_publish
.elseif TEST_CASE = 21
    ; A wrapping cursor is rejected before any write.
    lda #$ff
    sta cc_cursor
    sta cc_cursor+1
    lda #1
    sta phase
    lda #$42
    jsr cc_emit_byte
.elseif TEST_CASE = 22
    ; Completion cannot append its terminator beyond the arena.
    lda #<(cc_arena+$5fff)
    sta cc_cursor
    lda #>(cc_arena+$5fff)
    sta cc_cursor+1
    jsr cc_begin_owner
    lda #$ea
    jsr cc_emit_byte
    lda #1
    sta phase
    jsr cc_complete_owner
.elseif TEST_CASE = 28
    ; Two placeholders at identical offsets in different 2 KiB pages.
    jsr cc_jump_placeholder
    sta patch
    stx patch+1
    lda #<(cc_arena+$800)
    sta cc_cursor
    lda #>(cc_arena+$800)
    sta cc_cursor+1
    jsr cc_jump_placeholder
    sta patch_two
    stx patch_two+1
    lda cc_pending_count
    cmp #2
    beq :+
    jmp bad
:
    lda patch
    ldx patch+1
    jsr cc_patch_here
    OK
    lda cc_pending_count
    cmp #1
    beq :+
    jmp bad
:
    lda patch_two
    ldx patch_two+1
    jsr cc_patch_here
    OK
    lda cc_pending_count
    beq :+
    jmp bad
:
    ; The last legal u16 operand starts at $5ffe.
    lda #<(cc_arena+$5ffd)
    sta cc_cursor
    lda #>(cc_arena+$5ffd)
    sta cc_cursor+1
    jsr cc_jump_placeholder
    sta patch
    stx patch+1
    OK
    lda cc_pending_count
    cmp #1
    beq :+
    jmp bad
:
    lda patch
    ldx patch+1
    jsr cc_patch_here
    OK
    lda cc_pending_count
    beq :+
    jmp bad
:
.elseif TEST_CASE = 29
    jsr cc_begin_owner
    sta entry
    stx entry+1
    WORD 65
    jsr cc_push_const
    WORD rt_print_char
    jsr cc_call
    jsr cc_static_begin
    lda #$00              ; BRK must never execute
    jsr cc_static_byte
    lda #$ff
    jsr cc_static_byte
    jsr cc_static_finish
    OK
    lda cc_static_length
    cmp #2
    jne bad
    WORD 1
    jsr cc_push_const
    jsr cc_static_read
    WORD rt_print_number
    jsr cc_call
    jsr cc_static_begin   ; empty and terminal payloads
    jsr cc_static_finish
    jsr cc_static_begin
    lda #0
    jsr cc_static_byte
    jsr cc_static_finish
    jsr cc_complete_owner
    OK
    jsr rt_init
    jsr invoke
.elseif TEST_CASE = 30
    jsr cc_begin_owner
    jsr cc_static_begin
    ldx #0
@bytes:
    txa
    pha
    jsr cc_static_byte
    pla
    tax
    inx
    bne @bytes
    lda #42
    jsr cc_static_byte
    jsr cc_static_finish
    OK
    lda cc_static_length
    cmp #1
    jne bad
    lda cc_static_length+1
    cmp #1
    jne bad
    jsr cc_complete_owner
    OK
.elseif TEST_CASE = 31
    jsr cc_begin_owner
    jsr cc_static_begin
    lda #1
    jsr cc_static_byte
    lda #1
    sta phase
    jsr cc_complete_owner ; outstanding skip prevents completion
.elseif TEST_CASE = 32
    jsr cc_begin_owner
    jsr cc_static_begin
    lda #1
    jsr cc_static_byte
    lda #2
    jsr cc_static_byte
    jsr cc_static_finish
    OK
    lda #1
    sta phase
    lda cc_static_start
    ldx cc_static_start+1
    jsr cc_patch          ; payload is not a tracked operand
.elseif TEST_CASE = 33
    jsr cc_begin_owner
    lda #<(cc_arena+$5ffc)
    sta cc_cursor
    lda #>(cc_arena+$5ffc)
    sta cc_cursor+1
    jsr cc_static_begin
    lda #42
    jsr cc_static_byte    ; exactly fills the arena
    OK
    ; Registration is complete; use the first table byte as an arena sentinel.
    lda #$a5
    sta cc_arena+$6000
    lda #1
    sta phase
    lda #43
    jsr cc_static_byte
.elseif TEST_CASE = 34
    ; A static byte outside a payload is owner/static misuse.
    lda #42
    jsr cc_static_byte
.elseif TEST_CASE = 35
    NAME 'z'
    jsr cc_resolve
.elseif TEST_CASE = 36
    lda #0
    sta cc_name_len
    jsr cc_resolve
.elseif TEST_CASE = 37
    NAME 'A'
    jsr cc_resolve
.elseif TEST_CASE = 38
    jsr cc_begin_owner
    WORD 7
    jsr cc_label_jump
    lda #1
    sta phase
    jsr cc_complete_owner
.elseif TEST_CASE = 39
    ; Labels belong to the owner in which they were defined.
    jsr cc_begin_owner
    WORD 7
    jsr cc_define_label
    jsr cc_complete_owner
    jsr cc_begin_owner
    WORD 7
    jsr cc_label_jump
    jsr cc_complete_owner
.elseif TEST_CASE = 40
    jsr cc_begin_owner
    lda #<(cc_arena+$5ffa)
    sta cc_cursor
    lda #>(cc_arena+$5ffa)
    sta cc_cursor+1
    lda #1
    sta phase
    ldx #25
    jsr cc_load_reg
.elseif TEST_CASE = 41
    jsr cc_begin_owner
    jsr cc_jz_placeholder
    lda #1
    sta phase
    jsr cc_complete_owner
.elseif TEST_CASE = 42
    lda #0
    sta cc_name_len
    jsr cc_is_bound
.elseif TEST_CASE = 43
    NAME 'A'
    jsr cc_is_bound
.elseif TEST_CASE = 44
    ; Reinitialization revokes an unconsumed completion.
    jsr cc_begin_owner
    jsr cc_complete_owner
    jsr cc_init
    lda #1
    sta phase
    NAME 'a'
    jsr cc_publish
.elseif TEST_CASE = 45
    ; Starting a new owner revokes the previous unpublished completion.
    jsr cc_begin_owner
    jsr cc_complete_owner
    jsr cc_begin_owner
    lda #1
    sta phase
    NAME 'a'
    jsr cc_publish
.elseif TEST_CASE = 46
    ; A different name cannot consume the same completion twice.
    jsr cc_begin_owner
    jsr cc_complete_owner
    NAME 'a'
    jsr cc_publish
    lda #1
    sta phase
    NAME 'b'
    jsr cc_publish
.elseif TEST_CASE = 47
    ; A new session starts with no binding from a successful previous one.
    jsr cc_begin_owner
    jsr cc_complete_owner
    NAME 'a'
    jsr cc_publish
    NAME 'a'
    jsr cc_is_bound
    bcs :+
    jmp bad
:
    jsr cc_init
    NAME 'a'
    jsr cc_is_bound
    bcc :+
    jmp bad
:
.elseif TEST_CASE = 48
    ; Resolving the same operand twice fails while its owner is still active.
    jsr cc_begin_owner
    jsr cc_jump_placeholder
    sta patch
    stx patch+1
    jsr cc_patch_here
    lda #1
    sta phase
    lda patch
    ldx patch+1
    jsr cc_patch_here
.elseif TEST_CASE = 49
    ; An initialized session has no completed owner to publish.
    lda #1
    sta phase
    NAME 'a'
    jsr cc_publish
.elseif TEST_CASE = 50
    ; Intermediate and final arena entries publish and resolve correctly.
    lda #<(cc_arena+$800)
    sta cc_cursor
    lda #>(cc_arena+$800)
    sta cc_cursor+1
    jsr cc_begin_owner
    jsr cc_complete_owner
    sta address
    stx address+1
    cmp #<(cc_arena+$800)
    jne bad
    cpx #>(cc_arena+$800)
    jne bad
    NAME 'a'
    jsr cc_publish
    NAME 'a'
    jsr cc_resolve
    cmp address
    jne bad
    cpx address+1
    jne bad
    lda #<(cc_arena+$5fff)
    sta cc_cursor
    lda #>(cc_arena+$5fff)
    sta cc_cursor+1
    jsr cc_begin_owner
    jsr cc_complete_owner
    sta address
    stx address+1
    cmp #<(cc_arena+$5fff)
    jne bad
    cpx #>(cc_arena+$5fff)
    jne bad
    NAME 'b'
    jsr cc_publish
    NAME 'b'
    jsr cc_resolve
    cmp address
    jne bad
    cpx address+1
    jne bad
    jsr cc_init
    jsr cc_begin_owner
    jsr cc_complete_owner
    sta address
    stx address+1
    NAME 'c'
    jsr cc_publish
    NAME 'c'
    jsr cc_resolve
    cmp address
    jne bad
    cpx address+1
    jne bad
.elseif TEST_CASE = 51
    ; A consumed owner remains unavailable after another begins.
    jsr cc_begin_owner
    jsr cc_complete_owner
    NAME 'a'
    jsr cc_publish
    jsr cc_begin_owner
    lda #1
    sta phase
    NAME 'b'
    jsr cc_publish
.elseif TEST_CASE = 52
    ; Beginning another owner during construction is misuse.
    jsr cc_begin_owner
    lda #1
    sta phase
    jsr cc_begin_owner
 .elseif TEST_CASE = 53
    ; Fill all slots through real emitter calls, consume a middle slot, then
    ; reuse it. Reverse resolution checks swapped and surviving entries.
    jsr cc_begin_owner
    ldx #0
@register:
    stx counter
    jsr cc_jump_placeholder
    ldy counter
    sta patches,y
    txa
    sta patches+1,y
    ldx counter
    inx
    inx
    cpx #98
    bne @register
    lda cc_pending_count
    cmp #49
    jne bad
    WORD $a15c
    sta cc_arg
    stx cc_arg+1
    lda patches+20
    ldx patches+21
    jsr cc_patch
    ldy #20
    jsr verify_value
    lda cc_pending_count
    cmp #48
    jne bad
    jsr cc_jump_placeholder
    sta patches+20
    stx patches+21
    lda cc_pending_count
    cmp #49
    jne bad
    ldx #96
@resolve:
    stx counter
    WORD $a15c
    sta cc_arg
    stx cc_arg+1
    ldy counter
    lda patches,y
    ldx patches+1,y
    jsr cc_patch
    ldy counter
    jsr verify_value
    ldx counter
    dex
    dex
    bpl @resolve
    lda cc_pending_count
    jne bad
    ; A fresh session discards pending registrations.
    jsr cc_jump_placeholder
    jsr cc_init
    lda cc_pending_count
    jne bad
.elseif TEST_CASE = 54
    ; A 50th real placeholder must abort after the first 49 succeeded.
    jsr cc_begin_owner
    lda #0
    sta counter
@fill_table:
    jsr cc_jump_placeholder
    inc counter
    lda counter
    cmp #49
    bne @fill_table
    lda cc_pending_count
    cmp #49
    jne bad
    lda #$a5
    sta cc_arena+$6062
    lda #1
    sta phase
    jsr cc_jump_placeholder
.elseif TEST_CASE = 55
    ; Session reset cannot retain an earlier registration.
    jsr cc_begin_owner
    jsr cc_jump_placeholder
    sta patch
    stx patch+1
    jsr cc_init
    jsr cc_begin_owner
    ; Emit equivalent bytes without registering a placeholder.
    WORD $1234
    jsr cc_jump
    lda #1
    sta phase
    lda patch
    ldx patch+1
    jsr cc_patch
.elseif TEST_CASE = 56
    ; Generated operands which were never placeholders are not patchable.
    jsr cc_begin_owner
    WORD $1234
    jsr cc_jump
    jsr cc_mark
    sec
    sbc #2
    sta patch
    txa
    sbc #0
    tax
    lda #1
    sta phase
    lda patch
    jsr cc_patch
.elseif TEST_CASE = 57
    ; Reject operand+2 wrap independently of prior operations.
    jsr cc_begin_owner
    lda #1
    sta phase
    WORD $ffff
    jsr cc_patch
 .elseif TEST_CASE = 58
    ; Exhaustive opcode/mode matrix: immediate, $00ff and $0100.
    jsr cc_begin_owner
    lda #0
    sta byte_op
    sta byte_slot
@op:
    lda #0
    sta byte_mode
@mode:
    ; STORE has no immediate form.
    lda byte_op
    cmp #1
    bne @emit
    lda byte_mode
    bne @emit
    jmp @next
@emit:
    lda cc_cursor
    sta probe_ptr
    lda cc_cursor+1
    sta probe_ptr+1
    lda #$ff
    sta cc_byte_operand
    lda #$80               ; immediate high byte must be ignored
    sta cc_byte_operand+1
    ldx byte_mode
    beq @call
    lda #0
    sta cc_byte_operand+1
    dex
    beq :+
    lda #0                 ; absolute boundary $0100
    sta cc_byte_operand
    lda #1
    sta cc_byte_operand+1
:
    ldx #1
@call:
    lda byte_op
    jsr cc_byte_op
    ldy #0
    lda byte_op
    cmp #5
    bcc @opcode
    beq :+
    lda #$38
    bne :++
:
    lda #$18
:
    cmp (probe_ptr),y
    jne bad
    iny
@opcode:
    ldx byte_slot
    lda byte_opcodes,x
    cmp (probe_ptr),y
    jne bad
    iny
    lda byte_mode
    cmp #2
    beq :+
    lda (probe_ptr),y
    cmp #$ff
    jne bad
    jmp @operand_checked
:
    lda (probe_ptr),y
    jne bad
@operand_checked:
    lda byte_mode
    cmp #2
    bne @length
    iny
    lda (probe_ptr),y
    cmp #1
    jne bad
@length:
    iny                     ; Y is the complete emitted length, prefix included
    tya
    clc
    adc probe_ptr
    php
    cmp cc_cursor
    jne bad
    plp
    lda probe_ptr+1
    adc #0
    cmp cc_cursor+1
    jne bad
@next:
    inc byte_slot
    inc byte_mode
    lda byte_mode
    cmp #3
    jne @mode
    inc byte_op
    lda byte_op
    cmp #7
    jne @op
    ; Every Cell index and selector maps to the runtime zero page.
    lda #0
    sta byte_op
@cell:
    lda #0
    sta byte_mode
@selector:
    lda cc_cursor
    sta probe_ptr
    lda cc_cursor+1
    sta probe_ptr+1
    lda byte_op
    sta cc_byte_operand
    lda byte_mode
    sta cc_byte_operand+1
    lda #0
    ldx #2
    jsr cc_byte_op
    ldy #0
    lda (probe_ptr),y
    cmp #$a5
    jne bad
    iny
    lda byte_op
    asl a
    clc
    adc #<rt_regs
    adc byte_mode
    cmp (probe_ptr),y
    jne bad
    lda #1
    ldx #2
    jsr cc_byte_op
    ldy #2
    lda (probe_ptr),y
    cmp #$85
    jne bad
    iny
    lda byte_op
    asl a
    clc
    adc #<rt_regs
    adc byte_mode
    cmp (probe_ptr),y
    jne bad
    lda probe_ptr
    clc
    adc #4
    php
    cmp cc_cursor
    jne bad
    plp
    lda probe_ptr+1
    adc #0
    cmp cc_cursor+1
    jne bad
    inc byte_mode
    lda byte_mode
    cmp #2
    jne @selector
    inc byte_op
    lda byte_op
    cmp #26
    jne @cell
    ; Full-address upper boundary is an absolute operand.
    lda cc_cursor
    sta probe_ptr
    lda cc_cursor+1
    sta probe_ptr+1
    lda #$ff
    sta cc_byte_operand
    sta cc_byte_operand+1
    lda #0
    ldx #1
    jsr cc_byte_op
    ldy #0
    lda (probe_ptr),y
    cmp #$ad
    jne bad
    iny
    lda (probe_ptr),y
    cmp #$ff
    jne bad
    iny
    lda (probe_ptr),y
    cmp #$ff
    jne bad
.elseif TEST_CASE = 59
    ; Execute only after completion and reset runtime overlay after compilation.
    jsr cc_begin_owner
    sta entry
    stx entry+1
    lda #$ff
    sta cc_byte_operand
    lda #0
    ldx #0
    jsr cc_byte_op           ; A = 255
    lda #1
    sta cc_byte_operand
    lda #5
    ldx #0
    jsr cc_byte_op           ; A = 0 regardless of incoming carry
    lda #1
    sta cc_byte_operand
    lda #6
    ldx #0
    jsr cc_byte_op           ; A = 255, carry clear
    lda #0
    sta cc_byte_operand
    lda #6
    ldx #0
    jsr cc_byte_op           ; A remains 255 even with incoming carry clear
    lda #$0f
    sta cc_byte_operand
    lda #2
    ldx #0
    jsr cc_byte_op
    lda #$30
    sta cc_byte_operand
    lda #3
    ldx #0
    jsr cc_byte_op
    lda #$03
    sta cc_byte_operand
    lda #4
    ldx #0
    jsr cc_byte_op           ; A = $3c
    CELL_STORE 25, 0
    lda #<byte_target
    sta cc_byte_operand
    lda #>byte_target
    sta cc_byte_operand+1
    lda #1
    ldx #1
    jsr cc_byte_op
    lda #0
    ldx #1
    jsr cc_byte_op           ; read back test-owned RAM
    lda #<probe_ptr
    sta cc_byte_operand
    lda #0
    sta cc_byte_operand+1
    lda #1
    ldx #1
    jsr cc_byte_op           ; store to test-owned zero page
    lda #0
    ldx #1
    jsr cc_byte_op           ; load from test-owned zero page
    lda #0
    sta cc_byte_operand
    sta cc_byte_operand+1
    lda #4
    ldx #2
    jsr cc_byte_op           ; XOR Cell A low
    lda #<byte_target
    sta cc_byte_operand
    lda #>byte_target
    sta cc_byte_operand+1
    lda #1
    ldx #1
    jsr cc_byte_op           ; A and RAM now $3f
    lda #25
    sta cc_byte_operand
    lda #0
    sta cc_byte_operand+1
    ldx #2
    jsr cc_byte_op           ; read stored low byte
    jsr cc_complete_owner
    jsr rt_init
    lda #$55
    ldx #$a6
    jsr rt_push              ; a live Cell with nonzero high byte
    lda rt_depth
    cmp #1
    jne bad
    lda rt_stack_lo
    cmp #$55
    jne bad
    lda rt_stack_hi
    cmp #$a6
    jne bad
    lda #3
    sta rt_regs
    lda #$aa
    sta rt_regs+49
    sta rt_regs+51
    lda #$42
    sec
    jsr invoke
    cmp #$3c
    jne bad
    cmp rt_regs+50
    jne bad
    lda byte_target
    cmp #$3f
    jne bad
    lda probe_ptr
    cmp #$3c
    jne bad
    lda rt_regs+51
    cmp #$aa
    jne bad
    lda rt_regs+49
    cmp #$aa
    jne bad
    lda rt_stack_lo
    cmp #$55
    jne bad
    lda rt_stack_hi
    cmp #$a6
    jne bad
    lda rt_depth
    cmp #1
    jne bad
.elseif TEST_CASE = 60
    ; No active owner for Cell STORE.
    CELL_STORE 0, 1
.elseif TEST_CASE = 61
    ; Completed owner is frozen.
    jsr cc_begin_owner
    jsr cc_complete_owner
    CELL_STORE 0, 0
.elseif TEST_CASE = 62
    ; ADD immediate is three bytes: two free cannot fit prefix and operand.
    jsr cc_begin_owner
    lda #<(cc_arena+$5ffe)
    sta cc_cursor
    lda #>(cc_arena+$5ffe)
    sta cc_cursor+1
    lda #5
    ldx #0
    jsr cc_byte_op
.elseif TEST_CASE = 63
    ; Cell store reserves both bytes together.
    jsr cc_begin_owner
    lda #<(cc_arena+$5fff)
    sta cc_cursor
    lda #>(cc_arena+$5fff)
    sta cc_cursor+1
    CELL_STORE 25, 0
    inc phase
.elseif TEST_CASE = 64
    ; An invalid internal Cell index must fail rather than address outside Cells.
    jsr cc_begin_owner
    CELL_STORE 26, 0
 .elseif TEST_CASE = 65
    ; Both templates fit exactly, without writing the byte after the arena.
    jsr cc_begin_owner
    lda #<(cc_arena+$5ffe)
    sta cc_cursor
    lda #>(cc_arena+$5ffe)
    sta cc_cursor+1
    CELL_STORE 25, 0
    lda cc_cursor
    cmp #<(cc_arena+$6000)
    jne bad
    lda cc_cursor+1
    cmp #>(cc_arena+$6000)
    jne bad
    jsr cc_init
    jsr cc_begin_owner
    lda #<(cc_arena+$5ffd)
    sta cc_cursor
    lda #>(cc_arena+$5ffd)
    sta cc_cursor+1
    lda #5
    ldx #0
    jsr cc_byte_op
    lda cc_cursor
    cmp #<(cc_arena+$6000)
    jne bad
    lda cc_cursor+1
    cmp #>(cc_arena+$6000)
    jne bad
.elseif TEST_CASE = 66
    jsr cc_begin_owner
    lda #0
    sta cc_byte_operand
    lda #2
    sta cc_byte_operand+1
    lda #0
    ldx #2
    jsr cc_byte_op
.elseif TEST_CASE = 67
    jsr cc_begin_owner
    lda #7
    ldx #0
    jsr cc_byte_op
.elseif TEST_CASE = 68
    jsr cc_begin_owner
    lda #1
    ldx #0
    jsr cc_byte_op
 .elseif TEST_CASE = 69
    jsr cc_begin_owner
    lda #26
    sta cc_byte_operand
    lda #0
    sta cc_byte_operand+1
    ldx #2
    jsr cc_byte_op
.elseif TEST_CASE = 70
    jsr cc_begin_owner
    lda #0
    ldx #3
    jsr cc_byte_op
.elseif TEST_CASE = 71
    ; Invalid selector in Cell STORE must not silently select the low byte.
    jsr cc_begin_owner
    CELL_STORE 0, 2
 .elseif TEST_CASE = 72
    ; Verify both opcodes and boundary bases, then execute from safe RAM.
    jsr cc_begin_owner
    sta entry
    stx entry+1
    lda #<byte_target
    sta cc_byte_operand
    lda #>byte_target
    sta cc_byte_operand+1
    lda #0
    ldx #0
    jsr cc_byte_indexed
    lda #1
    ldx #25
    jsr cc_byte_indexed
    CELL_STORE 25, 0
    lda #<byte_target
    sta cc_byte_operand
    lda #>byte_target
    sta cc_byte_operand+1
    lda #0
    ldx #25
    jsr cc_byte_indexed
    jsr cc_complete_owner
    ldy #0
    lda (entry),y
    cmp #164
    jne bad
    iny
    lda (entry),y
    cmp #<rt_regs
    jne bad
    iny
    lda (entry),y
    cmp #185
    jne bad
    ldy #5
    lda (entry),y
    cmp #164
    jne bad
    iny
    lda (entry),y
    cmp #<rt_regs+50
    jne bad
    iny
    lda (entry),y
    cmp #153
    jne bad
    jsr rt_init
    lda #255
    sta rt_regs
    lda #0
    sta rt_regs+50
    lda #255
    sta rt_regs+1
    sta rt_regs+51
    lda #2
    sta byte_target+1
    lda #1
    sta byte_target+255
    lda #0
    sta byte_target
    jsr invoke
    cmp #2
    jne bad
    lda rt_regs+50
    cmp #1
    jne bad
    lda byte_target
    cmp #1
    jne bad
    lda rt_regs+51
    cmp #255
    jne bad
.elseif TEST_CASE = 73
    lda #0
    ldx #0
    jsr cc_byte_indexed
.elseif TEST_CASE = 74
    jsr cc_begin_owner
    lda #2
    ldx #0
    jsr cc_byte_indexed
.elseif TEST_CASE = 75
    jsr cc_begin_owner
    lda #0
    ldx #26
    jsr cc_byte_indexed
.elseif TEST_CASE = 76
    jsr cc_begin_owner
    lda #<(cc_arena+24572)
    sta cc_cursor
    lda #>(cc_arena+24572)
    sta cc_cursor+1
    lda #1
    ldx #25
    jsr cc_byte_indexed
.elseif TEST_CASE = 77
    jsr cc_begin_owner
    lda #<(cc_arena+24571)
    sta cc_cursor
    lda #>(cc_arena+24571)
    sta cc_cursor+1
    lda #0
    ldx #0
    jsr cc_byte_indexed
    lda cc_cursor
    cmp #<(cc_arena+24576)
    jne bad
    lda cc_cursor+1
    cmp #>(cc_arena+24576)
    jne bad
.elseif TEST_CASE = 78
    ; Five bytes fit but owner completion still needs one byte for RTS.
    jsr cc_begin_owner
    lda #<(cc_arena+24571)
    sta cc_cursor
    lda #>(cc_arena+24571)
    sta cc_cursor+1
    lda #0
    ldx #0
    jsr cc_byte_indexed
    jsr cc_complete_owner
.elseif TEST_CASE = 79
    jsr cc_begin_owner
    sta entry
    stx entry+1
    lda #0
    sta cc_byte_operand
    lda #0
    sta cc_byte_operand+1
    lda #0
    ldx #0
    jsr cc_byte_indexed
    lda #0
    sta cc_byte_operand
    lda #0
    sta cc_byte_operand+1
    lda #1
    ldx #25
    jsr cc_byte_indexed
    lda #255
    sta cc_byte_operand
    lda #0
    sta cc_byte_operand+1
    lda #0
    ldx #0
    jsr cc_byte_indexed
    lda #255
    sta cc_byte_operand
    lda #0
    sta cc_byte_operand+1
    lda #1
    ldx #25
    jsr cc_byte_indexed
    lda #0
    sta cc_byte_operand
    lda #1
    sta cc_byte_operand+1
    lda #0
    ldx #0
    jsr cc_byte_indexed
    lda #0
    sta cc_byte_operand
    lda #1
    sta cc_byte_operand+1
    lda #1
    ldx #25
    jsr cc_byte_indexed
    lda #255
    sta cc_byte_operand
    lda #255
    sta cc_byte_operand+1
    lda #0
    ldx #0
    jsr cc_byte_indexed
    lda #255
    sta cc_byte_operand
    lda #255
    sta cc_byte_operand+1
    lda #1
    ldx #25
    jsr cc_byte_indexed
    jsr cc_complete_owner
    lda #0
    sta counter
@dump:
    ldy counter
    lda (entry),y
    jsr serial_out
    inc counter
    lda counter
    cmp #40
    bne @dump
.elseif TEST_CASE = 89
    jsr cc_begin_owner
    lda #0
    sta byte_slot
@boundary:
    lda cc_cursor
    sta probe_ptr
    lda cc_cursor+1
    sta probe_ptr+1
    ldx byte_slot
    lda wait_address_lo,x
    sta cc_byte_operand
    lda wait_address_hi,x
    sta cc_byte_operand+1
    lda #$40
    ldx #1
    jsr cc_byte_wait
    ldy #0
@boundary_output:
    lda (probe_ptr),y
    sty byte_expected
    jsr serial_out
    ldy byte_expected
    iny
    tya
    clc
    adc probe_ptr
    cmp cc_cursor
    bne @boundary_output
    inc byte_slot
    lda byte_slot
    cmp #4
    bne @boundary
.elseif TEST_CASE = 90
    ; Invalid mask wins over the capacity failure that would follow it.
    jsr cc_begin_owner
    lda #<(cc_arena+$5fff)
    sta cc_cursor
    lda #>(cc_arena+$5fff)
    sta cc_cursor+1
    lda #0
    ldx #0
    jsr cc_byte_wait
.elseif TEST_CASE = 91
    ; Absolute template needs nine bytes; only eight remain.
    jsr cc_begin_owner
    lda #<(cc_arena+$5ff8)
    sta cc_cursor
    lda #>(cc_arena+$5ff8)
    sta cc_cursor+1
    lda #1
    sta cc_byte_operand+1
    lda #1
    ldx #1
    jsr cc_byte_wait
.elseif TEST_CASE = 88
    ; Exact fit reserves only the template, not the owner's later RTS.
    jsr cc_begin_owner
    lda #<(cc_arena+$5ff8)
    sta cc_cursor
    lda #>(cc_arena+$5ff8)
    sta cc_cursor+1
    lda #0
    sta cc_byte_operand+1
    lda #1
    ldx #0
    jsr cc_byte_wait
    lda cc_cursor
    cmp #<(cc_arena+$6000)
    jne bad
    lda cc_cursor+1
    cmp #>(cc_arena+$6000)
    jne bad
    jsr cc_init
    jsr cc_begin_owner
    lda #<(cc_arena+$5ff7)
    sta cc_cursor
    lda #>(cc_arena+$5ff7)
    sta cc_cursor+1
    lda #1
    sta cc_byte_operand+1
    lda #255
    ldx #1
    jsr cc_byte_wait
    lda cc_cursor
    cmp #<(cc_arena+$6000)
    jne bad
    lda cc_cursor+1
    cmp #>(cc_arena+$6000)
    jne bad
.elseif TEST_CASE = 87
    jsr cc_begin_owner
    lda #0
    sta byte_mode
@wait_mode:
    lda #0
    sta byte_op
@wait_condition:
    lda #0
    sta byte_slot
@wait_mask:
    lda cc_cursor
    sta probe_ptr
    lda cc_cursor+1
    sta probe_ptr+1
    lda #$35
    sta cc_byte_operand
    lda byte_mode
    sta cc_byte_operand+1
    ldx byte_slot
    lda wait_masks,x
    ldx byte_op
    jsr cc_byte_wait
    ldy #0
@wait_output:
    lda (probe_ptr),y
    sty byte_expected
    jsr serial_out
    ldy byte_expected
    iny
    tya
    clc
    adc probe_ptr
    cmp cc_cursor
    bne @wait_output
    inc byte_slot
    lda byte_slot
    cmp #4
    bne @wait_mask
    inc byte_op
    lda byte_op
    cmp #2
    bne @wait_condition
    inc byte_mode
    lda byte_mode
    cmp #2
    bne @wait_mode
.elseif TEST_CASE = 82
    jsr cc_begin_owner
    sta entry
    stx entry+1
    ; Interleave existing emitter operations to exercise scratch ownership.
    lda #$21
    sta cc_byte_operand
    lda #0
    ldx #0
    jsr cc_byte_op
    lda #<byte_target
    sta cc_byte_operand
    lda #>byte_target
    sta cc_byte_operand+1
    lda #$c1
    sta byte_target
    lda #$c0
    ldx #1
    jsr cc_byte_wait
    lda #$01
    sta cc_byte_operand
    lda #4
    ldx #0
    jsr cc_byte_op
    jsr cc_complete_owner
    jsr rt_init
    lda #$73
    sta rt_regs
    lda #$a9
    sta rt_regs+1
    lda #$55
    ldx #$a6
    jsr rt_push
    lda #$41
    jsr invoke
    cmp #$c0
    jne bad
    lda rt_regs
    cmp #$73
    jne bad
    lda rt_regs+1
    cmp #$a9
    jne bad
    lda rt_depth
    cmp #1
    jne bad
    lda rt_stack_lo
    cmp #$55
    jne bad
    lda rt_stack_hi
    cmp #$a6
    jne bad
.elseif TEST_CASE = 83
    lda #1
    ldx #0
    jsr cc_byte_wait
.elseif TEST_CASE = 84
    jsr cc_begin_owner
    lda #0
    ldx #0
    jsr cc_byte_wait
.elseif TEST_CASE = 85
    jsr cc_begin_owner
    lda #1
    ldx #2
    jsr cc_byte_wait
.elseif TEST_CASE = 86
    jsr cc_begin_owner
    lda #<(cc_arena+$5ff9)
    sta cc_cursor
    lda #>(cc_arena+$5ff9)
    sta cc_cursor+1
    lda #0
    sta cc_byte_operand+1
    lda #1
    ldx #0
    jsr cc_byte_wait
 .elseif TEST_CASE = 92
    ; Inspect every emitted byte, including the linked read helper and ZP store address.
    jsr cc_begin_owner
    lda #0
    sta byte_slot
@reg_byte:
    lda cc_cursor
    sta probe_ptr
    lda cc_cursor+1
    sta probe_ptr+1
    ldx byte_slot
    jsr cc_load_reg_byte
    ldy #0
    lda (probe_ptr),y
    cmp #$a5
    jne bad
    iny
    lda byte_slot
    clc
    adc #<rt_regs
    cmp (probe_ptr),y
    jne bad
    iny
    lda (probe_ptr),y
    cmp #$a2
    jne bad
    iny
    lda (probe_ptr),y
    jne bad                 ; LDX #0
    iny
    lda (probe_ptr),y
    cmp #$20
    jne bad
    iny
    lda (probe_ptr),y
    cmp #<rt_push
    jne bad
    iny
    lda (probe_ptr),y
    cmp #>rt_push
    jne bad
    lda cc_cursor
    sta probe_ptr
    lda cc_cursor+1
    sta probe_ptr+1
    lda byte_slot
    lsr a
    sta cc_byte_operand
    lda #0
    rol a
    sta cc_byte_operand+1
    lda #1
    ldx #2
    jsr cc_byte_op
    ldy #0
    lda (probe_ptr),y
    cmp #$85
    jne bad
    iny
    lda byte_slot
    clc
    adc #<rt_regs
    cmp (probe_ptr),y
    jne bad
    inc byte_slot
    lda byte_slot
    cmp #52
    jne @reg_byte
    ; 52 pairs of 7-byte loads and 2-byte stores.
    lda cc_cursor
    cmp #<(cc_arena + 468)
    jne bad
    lda cc_cursor+1
    cmp #>(cc_arena + 468)
    jne bad
.elseif TEST_CASE = 93
    ; The compile/runtime overlay is initialized only after completion.
    jsr cc_begin_owner
    sta entry
    stx entry+1
    lda #0
    sta cc_byte_operand
    sta cc_byte_operand+1
    ldx #2
    jsr cc_byte_op              ; LDA AL
    lda #25
    sta cc_byte_operand
    lda #1
    sta cc_byte_operand+1
    ldx #2
    jsr cc_byte_op              ; STA ZH
    ldx #50
    jsr cc_load_reg_byte
    jsr cc_complete_owner
    jsr rt_init
    lda #$a5
    sta rt_regs
    lda #$42
    sta rt_regs+50
    lda #$ff
    sta rt_regs+51
    lda #$73
    ldx #$91
    jsr rt_push
    jsr invoke
    lda rt_regs+50
    cmp #$42
    jne bad
    lda rt_regs+51
    cmp #$a5
    jne bad
    lda rt_depth
    cmp #2
    jne bad
    lda rt_stack_lo
    cmp #$73
    jne bad
    lda rt_stack_hi
    cmp #$91
    jne bad
    lda rt_stack_lo+1
    cmp #$42
    jne bad
    lda rt_stack_hi+1
    jne bad
.elseif TEST_CASE = 94
    ldx #0
    jsr cc_load_reg_byte
.elseif TEST_CASE = 95
    lda #1
    ldx #2
    jsr cc_byte_op
.elseif TEST_CASE = 96
    jsr cc_begin_owner
    ldx #52
    jsr cc_load_reg_byte
.elseif TEST_CASE = 97
    jsr cc_begin_owner
    lda #26
    sta cc_byte_operand
    lda #1
    ldx #2
    jsr cc_byte_op
.elseif TEST_CASE = 98 .or TEST_CASE = 99
    jsr cc_begin_owner
.if TEST_CASE = 98
    remaining = 6
.else
    remaining = 1
.endif
    lda #<(cc_arena+$6000-remaining)
    sta cc_cursor
    lda #>(cc_arena+$6000-remaining)
    sta cc_cursor+1
    ldx #51
.if TEST_CASE = 98
    jsr cc_load_reg_byte
.else
    lda #1
    ldx #2
    jsr cc_byte_op
.endif
.elseif TEST_CASE = 100
    jsr cc_begin_owner
    lda #<(cc_arena+$5ff9)
    sta cc_cursor
    lda #>(cc_arena+$5ff9)
    sta cc_cursor+1
    ldx #51
    jsr cc_load_reg_byte
    lda cc_cursor
    cmp #<(cc_arena+$6000)
    jne bad
    lda cc_cursor+1
    cmp #>(cc_arena+$6000)
    jne bad
.elseif TEST_CASE = 101
    jsr cc_begin_owner
    ldx #255
    jsr cc_load_reg_byte
.elseif TEST_CASE = 102
    jsr cc_begin_owner
    lda #2
    sta cc_byte_operand+1
    lda #1
    ldx #2
    jsr cc_byte_op
.elseif TEST_CASE >= 103 .and TEST_CASE <= 106
    ; With just 7 bytes the load fits, but final RTS does not. With 8,
    ; completing and publishing returns precisely the saved entry.
.if TEST_CASE <= 104
    remaining = 7
.else
    remaining = 8
.endif
    WORD cc_arena+$6000-remaining
    sta cc_cursor
    stx cc_cursor+1
    jsr cc_begin_owner
    sta entry
    stx entry+1
.if TEST_CASE = 103 .or TEST_CASE = 105
    ldx #25
    jsr cc_load_reg
.else
    ldx #51
    jsr cc_load_reg_byte
.endif
    inc phase
    jsr cc_complete_owner
    inc phase
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
    cmp entry
    jne bad
    cpx entry+1
    jne bad
    lda cc_arena+$5fff
    cmp #$60
    jne bad
    lda cc_cursor
    cmp #<(cc_arena+$6000)
    jne bad
    lda cc_cursor+1
    cmp #>(cc_arena+$6000)
    jne bad
.elseif TEST_CASE >= 107 .and TEST_CASE <= 114
    ; Independent execution checks for both ends of the register range.
    jsr cc_begin_owner
    sta entry
    stx entry+1
.if TEST_CASE <= 108 .or TEST_CASE = 113
  .if TEST_CASE = 107
    ldx #0
  .else
    ldx #25
  .endif
    jsr cc_load_reg
.else
  .if TEST_CASE = 109
    ldx #0
  .elseif TEST_CASE = 110
    ldx #1
  .elseif TEST_CASE = 111
    ldx #50
  .else
    ldx #51
  .endif
    jsr cc_load_reg_byte
.endif
    jsr cc_complete_owner
    jsr rt_init
    ldx #51
@regs:
    txa
    ora #$80
    sta rt_regs,x
    dex
    bpl @regs
    ldx #15
@stack:
    txa
    ora #$40
    sta rt_stack_lo,x
    eor #$e0
    sta rt_stack_hi,x
    dex
    bpl @stack
.if TEST_CASE >= 113
    lda #16
.else
    lda #15
.endif
    sta rt_depth
    jsr invoke
.if TEST_CASE >= 113
    jmp bad                 ; full stack must halt in the actual rt_push
.else
    jsr verify_preserved
    lda rt_stack_lo+15
  .if TEST_CASE = 107 .or TEST_CASE = 109
    cmp #$80
  .elseif TEST_CASE = 108 .or TEST_CASE = 111
    cmp #$b2
  .elseif TEST_CASE = 110
    cmp #$81
  .else
    cmp #$b3
  .endif
    jne bad
    lda rt_stack_hi+15
  .if TEST_CASE = 107
    cmp #$81
  .elseif TEST_CASE = 108
    cmp #$b3
  .else
    cmp #0
  .endif
    jne bad
.endif
.elseif TEST_CASE >= 115 .and TEST_CASE <= 122
.if !assign_no_owner
    room = 7 + assign_no_rts + 2 * assign_fits
    WORD cc_arena+$6000-room
    sta cc_cursor
    stx cc_cursor+1
    jsr cc_begin_owner
    sta entry
    stx entry+1
.endif
    ldy #25
.if TEST_CASE .mod 2
    WORD $9a5c
    jsr cc_store_const
.else
    ldx #0
    jsr cc_copy_cell
.endif
    inc phase
    jsr cc_complete_owner
    inc phase
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
    cmp entry
    jne bad
    cpx entry+1
    jne bad
.if assign_fits
    ldy #8
@bytes:
    lda (entry),y
    cmp expected_assignment,y
    jne bad
    dey
    bpl @bytes
    .pushseg
    .segment "RODATA"
expected_assignment:
  .if TEST_CASE = 121
    .byte $a9,$5c,$85,<(rt_regs+50),$a9,$9a,$85,<(rt_regs+51),$60
  .else
    .byte $a5,<rt_regs,$a6,<(rt_regs+1),$85,<(rt_regs+50),$86,<(rt_regs+51),$60
  .endif
    .popseg
.endif
.elseif TEST_CASE = 146 .or TEST_CASE = 147
    ; The store fits in two bytes. Publication is possible only if RTS fits.
    WORD cc_arena+$6000-(TEST_CASE-144)
    sta cc_cursor
    stx cc_cursor+1
    jsr cc_begin_owner
    sta entry
    stx entry+1
    CELL_STORE 25, 1
    inc phase
    jsr cc_complete_owner
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
    cmp entry
    jne bad
    cpx entry+1
    jne bad
    lda #$7b
    sta rt_regs+50
    lda #$ca
    ldx #$d1
    jsr invoke
    cmp #$ca
    jne bad
    cpx #$d1
    jne bad
    cmp rt_regs+51
    jne bad
    lda rt_regs+50
    cmp #$7b
    jne bad
.elseif TEST_CASE >= 209 .and TEST_CASE <= 219
    .include "word_shift_probe.inc"
.elseif byte_shift_caps .or shift_bad
    .include "byte_shift_probe.inc"
.elseif seed_caps .or seed_bad .or seed_fatal
    .include "static_byte_seed_probe.inc"
.elseif arithmetic_caps .or arithmetic_bad
.if arithmetic_caps
    room = 12 + ((TEST_CASE-241) .mod 3)
    WORD cc_arena+$6000-room
    sta cc_cursor
    stx cc_cursor+1
.endif
.if TEST_CASE <> 247
    jsr cc_begin_owner
.endif
    lda #(25+(TEST_CASE=251))
    sta cc_byte_operand
    lda #((TEST_CASE>=244 .and TEST_CASE<=246) + 2*(TEST_CASE=248))
    ldx #(25+(TEST_CASE=249))
    ldy #(25+(TEST_CASE=250))
    jsr cc_cell_arithmetic
    inc phase
    jsr cc_complete_owner
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
.elseif immediate_caps .or immediate_bad .or TEST_CASE = 262
.if immediate_caps
    room = 12 + ((TEST_CASE-252) .mod 3)
    WORD cc_arena+$6000-room
    sta cc_cursor
    stx cc_cursor+1
.endif
.if TEST_CASE <> 258
    jsr cc_begin_owner
    sta entry
    stx entry+1
.endif
    WORD $80ff
    sta cc_byte_operand
    stx cc_byte_operand+1
    lda #((TEST_CASE>=255 .and TEST_CASE<=257) + 2*(TEST_CASE=259))
    ldx #(25+(TEST_CASE=260))
    ldy #(0+26*(TEST_CASE=261))
    jsr cc_cell_immediate
    inc phase
    jsr cc_complete_owner
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
    cmp entry
    jne bad
    cpx entry+1
    jne bad
.if TEST_CASE = 254 .or TEST_CASE = 257
    ldy #13
@immediate_bytes:
    lda (entry),y
    cmp immediate_expected,y
    jne bad
    dey
    bpl @immediate_bytes
.endif
.if TEST_CASE = 254 .or TEST_CASE = 257 .or TEST_CASE = 262
    lda #$ff
    sta rt_regs+50
    lda #$01
    sta rt_regs+51
    jsr invoke
    lda rt_regs
  .if TEST_CASE <> 257
    cmp #$fe
    jne bad
    lda rt_regs+1
    cmp #$82
  .else
    cmp #0
    jne bad
    lda rt_regs+1
    cmp #$81
  .endif
    jne bad
    lda rt_regs+50
    cmp #$ff
    jne bad
    lda rt_regs+51
    cmp #$01
    jne bad
    lda rt_depth
    jne bad
    .pushseg
    .segment "RODATA"
immediate_expected:
  .if TEST_CASE = 254
    .byte $18,$a5,<(rt_regs+50),$69,$ff,$85,<rt_regs,$a5,<(rt_regs+51),$69,$80,$85,<(rt_regs+1),$60
  .else
    .byte $38,$a5,<(rt_regs+50),$e9,$ff,$85,<rt_regs,$a5,<(rt_regs+51),$e9,$80,$85,<(rt_regs+1),$60
  .endif
    .popseg
.endif
.elseif transfer_caps .or transfer_bad
.if transfer_caps
    room = 11 + ((TEST_CASE-231) .mod 3)
    WORD cc_arena+$6000-room
    sta cc_cursor
    stx cc_cursor+1
.endif
.if TEST_CASE <> 237
    jsr cc_begin_owner
.endif
    lda #((TEST_CASE>=234 .and TEST_CASE<=236) + 2*(TEST_CASE=238))
    ldx #(51+(TEST_CASE=239))
    ldy #(25+(TEST_CASE=240))
    jsr cc_storage_word
    inc phase
    jsr cc_complete_owner
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
.elseif storage_cases
.if storage_caps
    indexed = ((TEST_CASE-161) / 3) .mod 2
    writing = (TEST_CASE >= 167)
    room = 3 + 2*indexed + 2*writing + 1 - 2*storage_short - storage_no_rts
    WORD cc_arena+$6000-room
    sta cc_cursor
    stx cc_cursor+1
.endif
.if TEST_CASE <> 173
    jsr cc_begin_owner
    sta entry
    stx entry+1
.endif
    lda #51
    sta cc_byte_operand
    sta cc_byte_operand+1
.if storage_caps
    ldx #indexed
    ldy #(2*writing)
    lda #1
.else
    ldx #1
    ldy #2
.if TEST_CASE = 175
    ldx #2
.elseif TEST_CASE = 176
    lda #52
    sta cc_byte_operand
.elseif TEST_CASE = 177
    lda #52
    sta cc_byte_operand+1
.elseif TEST_CASE = 178
    ldy #3
.endif
    lda #(1+(TEST_CASE = 174))
.endif
    jsr cc_storage_transfer
    inc phase
    jsr cc_complete_owner
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
    cmp entry
    jne bad
    cpx entry+1
    jne bad
.elseif TEST_CASE = 160 .or TEST_CASE = 229 .or TEST_CASE = 230 .or TEST_CASE = 263 .or TEST_CASE = 264
    jsr cc_begin_owner
    sta entry
    stx entry+1
 .if TEST_CASE >= 229
    lda #1
    sta cc_byte_operand
    lda #((TEST_CASE = 230) + 2*(TEST_CASE=263) + 3*(TEST_CASE=264))
    ldx #0
    ldy #1
    jsr cc_signed_branch
 .else
    lda #128
    sta cc_byte_operand
    lda #5                      ; ZH > 128, pure operand reversal
    ldx #51
    ldy #0
    jsr cc_byte_branch
 .endif
    jsr cc_patch_here
    jsr cc_complete_owner
    ldy #0
@send:
    tya
    pha
    lda (entry),y
    jsr serial_out
    pla
    tay
    iny
    cpy #(9+8*(TEST_CASE>=229))
    bne @send
.elseif branch_capacity .or branch_bad .or TEST_CASE = 159
.if equality_caps .or equality_bad
    branch_size = 15
.elseif signed_caps .or signed_bad
    branch_size = 17
.else
    branch_size = 7 + 2*(TEST_CASE >= 151)
.endif
.if signed_caps
 .if equality_caps
    room = 14 + ((TEST_CASE-268) .mod 3)
 .else
    room = 15 + TEST_CASE - 220 - 44*reverse_caps
 .endif
    WORD cc_arena+$6000-room
    sta cc_cursor
    stx cc_cursor+1
.elseif branch_capacity
    room = branch_size + 1 - branch_no_rts - 2*branch_short
    WORD cc_arena+$6000-room
    sta cc_cursor
    stx cc_cursor+1
.elseif TEST_CASE = 159
    ; Force the actual low JMP operand over a page in this owner.
    lda #$fc
    sta cc_cursor
    inc cc_cursor+1
.endif
.if TEST_CASE <> 154 .and TEST_CASE <> 224 .and TEST_CASE <> 274
    jsr cc_begin_owner
    sta entry
    stx entry+1
.endif
    NAME 'p'
    jsr cc_is_bound
    jcs bad
 .if signed_caps .or signed_bad
    lda #$7f
    sta cc_byte_operand+1
    lda #$ff
    sta cc_byte_operand
 .if equality_caps .or equality_bad
    ldx #(25+(TEST_CASE=275))   ; failed lhs / rhs Cell / kind independently
    ldy #((TEST_CASE=276)+2*(TEST_CASE=277))
    lda #(4+(TEST_CASE>=271 .and TEST_CASE<=273))
 .else
    ldx #(25+(TEST_CASE=225))
    ldy #((TEST_CASE=227)+2*(TEST_CASE=228))
    lda #(1+5*(TEST_CASE=226)+2*reverse_caps)
 .endif
    jsr cc_signed_branch
 .else
    lda #129
.if TEST_CASE = 157
    lda #52
.endif
    sta cc_byte_operand
    ldx #51
.if TEST_CASE = 155
    ldx #52
.endif
    ldy #0
.if TEST_CASE = 157
    ldy #1
.elseif TEST_CASE = 158
    ldy #2
.endif
    lda #0
.if TEST_CASE >= 151
    lda #5                  ; ZH > 129: load immediate, compare Cell
.endif
.if TEST_CASE = 156
    lda #7
.endif
    jsr cc_byte_branch
 .endif
    sta patch
    stx patch+1
    lda entry
    clc
    adc #branch_size-2
    tay
    lda entry+1
    adc #0
    cpy patch
    jne bad
    cmp patch+1
    jne bad
    lda patch
    ldx patch+1
    jsr cc_patch_here
    inc phase
    jsr cc_complete_owner
    NAME 'p'
    jsr cc_publish
    jsr cc_resolve
    cmp entry
    jne bad
    cpx entry+1
    jne bad
    ldy #0
@code:
    lda (entry),y
    cmp branch_expected,y
    jne bad
    iny
    cpy #branch_size-2
    bne @code
    lda entry
    clc
    adc #branch_size
    tax
    lda entry+1
    adc #0
    iny
    cmp (entry),y
    jne bad
    dey
    txa
    cmp (entry),y
    jne bad
    iny
    iny
    lda #$60
    cmp (entry),y
    jne bad
    .pushseg
    .segment "RODATA"
branch_expected:
.if equality_caps
    neq = TEST_CASE >= 271
    .byte $a5,<(rt_regs+50),$c9,$ff,$d0,6+3*neq
    .byte $a5,<(rt_regs+51),$c9,$7f,$f0-$20*neq,3,$4c
.elseif reverse_caps
    .byte $a9,$ff,$c5,<(rt_regs+50),$a9,$7f,$e5,<(rt_regs+51),$50,2,$49,$80,$10,3,$4c
.elseif signed_caps .or signed_bad
    .byte $a5,<(rt_regs+50),$c9,$ff,$a5,<(rt_regs+51),$e9,$7f,$50,2,$49,$80,$10,3,$4c
.elseif TEST_CASE >= 151
    .byte $a9,129,$c5,<(rt_regs+51),$90,3,$4c
.else
    .byte $a5,<(rt_regs+51),$d0,3,$4c
.endif
    .popseg
.elseif static_capacity .or static_run
    .include "static_read_probe.inc"
.else
    .error "unknown backend probe case"
.endif
    clc
    rts

bad:
    lda #'F'
    jsr serial_out
    lda #9
    jmp halt

invoke:
    jmp (entry)

.if TEST_CASE >= 107 .and TEST_CASE <= 114
.if TEST_CASE >= 113
.export rt_test_probe
rt_test_probe:               ; called only by instrumented fatal fixture
    jsr verify_preserved
    lda #'P'
    jmp serial_out
.endif
verify_preserved:
    lda rt_depth
    cmp #16
    jne bad
    ldx #51
@cells:
    txa
    ora #$80
    cmp rt_regs,x
    jne bad
    dex
    bpl @cells
.if TEST_CASE >= 113
    ldx #15
.else
    ldx #14
.endif
@prefix:
    txa
    ora #$40
    cmp rt_stack_lo,x
    jne bad
    eor #$e0
    cmp rt_stack_hi,x
    jne bad
    dex
    bpl @prefix
    rts
.endif

next_condition:
    inc call_count
    lda call_count
    cmp #1
    beq :+
    lda #0
    ldx #0
    jmp rt_push
:
    lda #1
    ldx #0
    jmp rt_push

; Y = byte offset of a saved operand. Check both bytes of the replacement.
verify_value:
    lda patches,y
    sta probe_ptr
    lda patches+1,y
    sta probe_ptr+1
    ldy #0
    lda (probe_ptr),y
    cmp #$5c
    jne bad
    iny
    lda (probe_ptr),y
    cmp #$a1
    jne bad
    rts

.segment "RODATA"
byte_opcodes:
    .byte $a9,$a5,$ad, $00,$85,$8d, $29,$25,$2d
    .byte $09,$05,$0d, $49,$45,$4d, $69,$65,$6d, $e9,$e5,$ed

.segment "RODATA"
wait_masks: .byte 1, 64, 128, 255
wait_address_lo: .byte $00, $ff, $00, $ff
wait_address_hi: .byte $00, $00, $01, $ff
