.setcpu "6502"
.include "front.inc"
.macpack longbranch
.segment "ZEROPAGE": zeropage
cursor: .res 2
entry_addr: .res 2
nmi_addr: .res 2         ; zero until completed NMI entry
entry_depth: .res 1      ; selected roots only, independent of definition order
nmi_depth: .res 1
caller_domain: .res 1    ; permitted callee kind: T_PROC or T_NMI
nmi_name_at: .res 2      ; diagnostic if this second root exceeds combined depth
ram_next: .res 2     ; target normal RAM, not compiler work
zp_next: .res 2
oam_used: .res 1
alloc_zp: .res 1
alloc_local: .res 1
alloc_n: .res 2
alloc_size: .res 2
alloc_rec: .res 2
request_at: .res 2  ; start of current statement/name
allowed: .res 1     ; declared O | C
protected: .res 1   ; active using union
needs_a: .res 1     ; first statement of a newly protected A
reg_set: .res 1
reg_first: .res 1    ; first bit in the list, for ordered inputs
abi_input: .res 1    ; register mask; bit 7 marks Y first when both are present
abi_out: .res 1
abi_clobber: .res 1
proc_depth: .res 1   ; max live internal JSR count, saturated at 128
src_kind: .res 1
dst_kind: .res 1
src_value: .res 2
src_index: .res 1       ; 0=fixed, 1=X, 2=Y; immediately follows address
src_upper: .res 2      ; high-byte address of a word memory operand
dst_addr: .res 2
dst_index: .res 1       ; 0=fixed, 1=X, 2=Y; immediately follows address
dst_upper: .res 2      ; high-byte address of a word memory operand
rhs_kind: .res 1
left_value: .res 2
left_index: .res 1       ; 0=fixed, 1=X, 2=Y; immediately follows address
left_upper: .res 2      ; high-byte address of a word memory operand
high_plane: .res 1      ; negative only during high-byte code emission
left_at: .res 2         ; left operand location for deferred width checks
element_kind: .res 1     ; original indexed object tag
element_len: .res 2
element_at: .res 2       ; name location for a bare array diagnostic
operation: .res 1       ; normalized ALU or comparison index
control_kind: .res 1    ; current condition (if, while, do)
saved_pc: .res 2        ; local emission scratch, never live across a body
patch_ptr: .res 2
; Only live while parsing/emitting one call. Record pointer survives argument lookup.
call_rec: .res 2
call_abi: .res 1
arg_tag: .res 2
arg_lo: .res 2
arg_hi: .res 2
arg_reg: .res 2
arg_count: .res 1
arg_index: .res 1
.segment "CODE"
.export compiler_entry
.import __RESET_LOAD__, __RESET_SIZE__, __RUNTIME_LOAD__, __RUNTIME_SIZE__
compiler_entry:
    sei
    cld
    ldx #$ff
    txs
    jsr source_init
    jsr work_init
    lda #0
    sta high_plane
    sta entry_addr
    sta entry_addr+1
    sta nmi_addr
    sta nmi_addr+1
    sta cursor
    sta ram_next
    sta zp_next+1
    sta oam_used
    lda #2
    sta zp_next
    lda #$03
    sta ram_next+1
    lda #$82
    sta cursor+1
top:
    jsr token
    cmp #T_MMIO
    jeq mmio_decl
    cmp #T_ROM
    jeq rom_decl
    cmp #T_PROC
    jeq procedure
    cmp #T_NMI
    jeq nmi_decl
    cmp #T_CONST
    jeq const_decl
    cmp #T_BYTE
    bcc :+
    cmp #T_OAM+1
    jcc object_global
:
    cmp #T_ENTRY
    bne :+
    jmp entry_decl
:
    cmp #T_EOF
    bne syntax
    jmp complete
syntax:
    jmp bad_token
name_error:
    lda #3
    jmp diagnose
expect_name:
    jsr token
check_name:
    cmp #T_NAME
    beq :+
    cmp #T_KEY          ; reserved spelling, versus malformed/missing token
    bcs name_error
    bcc syntax
:   rts
new_name:
    jsr expect_name
    jsr lookup
    bcs name_error
save_request:
    ldx token_at
    stx request_at
    ldx token_at+1
    stx request_at+1
    rts
restore_request:
    lda request_at
    sta token_at
    lda request_at+1
    sta token_at+1
    rts
expect_semi:
    jsr token
    cmp #';'
    bne syntax
    rts
const_decl:
    jsr new_name
    lda #T_CONST
    sta record_kind
    jsr begin_global    ; pending, payload filled before publication
    jsr token
    cmp #'='
    jne syntax
    jsr token
    jsr resolve_source
    cmp #O_IMM
    jne operand_error
    ldy #2
    lda src_value
    sta (global_end),y
    iny
    lda src_value+1
    sta (global_end),y
    jsr expect_semi
    jsr finish_global
    jmp top
object_global:
    ldx #0
    jsr object_decl
    jmp top
nmi_decl:
    jsr token
    cmp #T_PROC
    bne :+
    lda #T_NMI              ; NMI callable
    bne procedure
:   cmp #T_ENTRY            ; distinct name kind, never callable
    jne syntax
procedure:
    sta record_kind
    jsr new_name
    lda record_kind
    cmp #T_ENTRY
    bne :+
    ldx nmi_addr+1
    jne name_error
    ldx token_at
    stx nmi_name_at
    ldx token_at+1
    stx nmi_name_at+1
    lda #T_NMI
:   sta caller_domain
    lda cursor
    sta record_value
    lda cursor+1
    sta record_value+1
    jsr begin_global
    lda #0
    sta protected
    sta needs_a
    sta allowed
    jsr token
    cmp #'('
    jne syntax
    lda #0
    sta abi_input
    sta abi_out
    sta abi_clobber
    sta proc_depth
    jsr token
    cmp #')'
    beq header_done
    cmp #T_IN
    bne header_out
    jsr io_registers
    ldx reg_set
    stx abi_input
    cpx #6
    bne :+
    ldx reg_first
    cpx #4
    bne :+
    ldx #$86
    stx abi_input
:   cmp #')'
    beq header_done
    cmp #';'
    jne syntax
    jsr token
header_out:
    cmp #T_OUT
    bne header_clobber
    jsr io_registers
    ldx reg_set
    stx abi_out
    stx allowed
    cmp #')'
    beq header_done
    cmp #';'
    jne syntax
    jsr token
header_clobber:
    cmp #T_CLOBBER
    jne syntax
    ldx abi_out             ; O and C must be disjoint
    jsr parse_list
    cmp #')'
    jne syntax
    lda reg_set
    sta abi_clobber
    ora abi_out
    sta allowed
header_done:
    ldy #1
    lda (global_end),y
    cmp #T_ENTRY
    bne :+
    lda abi_input
    ora abi_out
    beq :+
    jsr restore_request      ; NMI entry name (not the closing parenthesis)
    jmp operand_error
:   jsr token
    cmp #'{'
    jne syntax
local_section:
    jsr token
    cmp #T_BYTE
    bcc body_token
    cmp #T_OAM
    bcs body_token
    ldx #1
    jsr object_decl
    jmp local_section
body:
    jsr token
body_token:              ; if-without-else lookahead still has its spelling/offset
    ldx needs_a
    beq :+
    cmp #T_A
    jne operand_error
:   cmp #'}'
    jeq end_block
    cmp #T_USING
    jeq using_block
    cmp #T_IF
    jeq begin_test
    cmp #T_WHILE
    jeq begin_test
    cmp #T_DO
    jeq begin_do
    cmp #T_CALL
    jeq direct_call
    cmp #T_RETURN
    jne transfer
    jsr save_request
    jsr expect_semi
    jsr restore_request
    lda #$60
    jsr emit_byte
    jmp body
end_block:
    lda frame_top+1
    cmp #>work_end
    bne @using
    lda frame_top
    bne @using
    lda #$60
    jsr emit_byte
    ; Pending proc begins at global_end. Only now, after the last RTS
    ; and all owner-local patches, expose its contract and name together.
    ldy #0
    lda (global_end),y
    clc
    adc #header
    tay
    lda abi_input
    sta (global_end),y
    iny
    lda abi_out
    sta (global_end),y
    iny
    lda abi_clobber
    sta (global_end),y
    iny
    lda proc_depth
    sta (global_end),y
    ldy #1
    lda (global_end),y
    cmp #T_ENTRY
    bne @publish
    iny
    lda (global_end),y
    sta nmi_addr
    iny
    lda (global_end),y
    sta nmi_addr+1
    lda proc_depth
    sta nmi_depth
    lda nmi_name_at
    sta token_at
    lda nmi_name_at+1
    sta token_at+1
    jsr check_roots
@publish:
    jsr finish_global
    jmp top
@using:
    jsr pop_control
    lda record_kind
    cmp #T_USING
    jne close_control
    lda record_value
    sta protected
    jmp body
using_block:
    jsr save_request
    jsr registers
    cmp #'{'
    jne syntax
    jsr restore_request
    lda #T_USING
    sta record_kind
    lda #0
    sta record_value+1
    lda protected
    sta record_value
    jsr push_control
    lda protected
    eor #$ff
    and reg_set
    and #1
    sta needs_a
    lda reg_set
    ora protected
    sta protected
    jmp body
; Shared nonempty register list. A returns first non-comma token.
io_registers:
    ldx #1                  ; A cannot be an input or output
    bne parse_list
registers:
    ldx #0                  ; using accepts all three registers
parse_list:
    stx dst_kind            ; forbidden bits during this list
    lda #0
    sta reg_set
@more:
    jsr token
    sec
    sbc #T_A
    cmp #3
    jcs syntax
    tax
    lda reg_bits,x
    bit dst_kind
    jne operand_error
    bit reg_set
    jne operand_error
    ldx reg_set
    bne :+
    sta reg_first
:   ora reg_set
    sta reg_set
    jsr token
    cmp #','
    beq @more
    rts
lookup_kind:                 ; current token, locals shadow completed globals
    jsr check_name
    jsr lookup
    jcc name_error
    ldy #1
    lda (ptr),y
    rts
callable_abi:                ; shared by explicit and limited assignment calls
    cmp caller_domain        ; T_ENTRY is neither domain's callable kind
    jne name_error
proc_abi_index:
    ldy #0
    lda (ptr),y
    clc
    adc #header
    tay                      ; first byte after spelling
    rts
direct_call:
    jsr save_request         ; keep call token for effect/PRG diagnostics
    jsr token
    cmp #T_WAIT_FRAME
    bne @named
    ldx caller_domain
    cpx #T_PROC
    jne name_error
    lda #<wait_contract
    sta ptr
    lda #>wait_contract
    sta ptr+1
    ldy #header
    bne @call
@named:
    jsr lookup_kind
    jsr callable_abi
@call:
    jsr remember_call
    jsr expect_semi
    jsr restore_request
    jsr check_call
    jsr emit_call
    jmp body
; Static record for the reserved spelling: same linked target, ABI and live
; depth calculation as a named call. Never inserted into the source name table.
wait_contract:
    .byte 0,T_PROC
    .word wait_frame
    .byte 0,0,1,0
remember_call:
    sty call_abi
    lda ptr
    sta call_rec
    lda ptr+1
    sta call_rec+1
    rts
; Common contract for the JSR itself (I has no preparation in explicit calls).
check_call:
    ldy call_abi
    iny
    lda protected
    eor #$ff
    and (call_rec),y         ; O must be protected
    jne operand_error
    lda (call_rec),y
    iny
    ora (call_rec),y
    sta rhs_kind             ; O | C
    lda allowed
    eor #$ff
    and rhs_kind
    jne operand_error
    lda protected
    and (call_rec),y         ; no protected clobber
    jne operand_error
    rts
emit_call:
    ldy call_abi
    iny
    iny
    iny
    lda (call_rec),y
    cmp #128
    bcs :+
    adc #1                   ; C clear
:   cmp proc_depth
    bcc :+
    sta proc_depth
:   lda #$20
    jsr emit_byte
    ldy #2
    lda (call_rec),y
    jsr emit_byte
    ldy #3
    lda (call_rec),y
    jmp emit_byte
entry_decl:
    lda entry_addr+1
    jne name_error
    jsr token
    jsr lookup_kind
    cmp #T_PROC
    jne name_error
    jsr proc_abi_index
    lda (ptr),y
    iny
    ora (ptr),y
    jne operand_error
    iny
    iny
    lda (ptr),y
    sta entry_depth
    cmp #128                 ; plus startup: at most 128 live JSRs
    bcs stack_error
    ldy #2
    lda (ptr),y
    sta entry_addr
    iny
    lda (ptr),y
    sta entry_addr+1
    jsr check_roots
    jsr token
    cmp #';'
    beq :+
    jmp syntax
:
    jmp top

; When both roots are selected: 2 startup + 6 interrupt/context + 2 body
; JSR + 4 busy reentry + 2*(Dfg+Dnmi) <= 256. Ignore unselected records.
check_roots:
    lda entry_addr+1
    beq @ok
    lda nmi_addr+1
    beq @ok
    clc
    lda entry_depth
    adc nmi_depth
    bcs stack_error
    cmp #122
    bcs stack_error
@ok:rts
stack_error:
    lda #9
    jmp diagnose
complete:
    lda entry_addr+1
    bne :+
    jmp name_error
:   ldx #0
@reset:
    lda __RESET_LOAD__,x
    sta reset,x
    inx
    cpx #<__RESET_SIZE__   ; zero low byte means 256 iterations
    bne @reset
    ldx #0
@runtime:
    lda __RUNTIME_LOAD__,x
    sta startup,x
    inx
    cpx #<__RUNTIME_SIZE__
    bne @runtime
    lda entry_addr
    sta entry_operand
    sta $3f08
    lda entry_addr+1
    sta entry_operand+1
    sta $3f09
    lda nmi_addr
    sta $3f0a
    ldx nmi_addr+1
    stx $3f0b
    beq @stub
    sta nmi_operand
    stx nmi_operand+1
    lda #<wrapper
    ldx #>wrapper
    bne @vector
@stub:
    lda #<rts_stub
    sta nmi_operand
    lda #>rts_stub
    sta nmi_operand+1
    lda #<rti_stub
    ldx #>rti_stub
@vector:
    sta $fffa
    stx $fffb
    lda #<reset
    sta $fffc
    lda #>reset
    sta $fffd
    lda #<irq_stop
    sta $fffe
    lda #>irq_stop
    sta $ffff
    lda cursor
    sta $3f06
    lda cursor+1
    sta $3f07
    lda #1
    sta $3f03
.include "elements.s"
.include "scalar.s"
.include "width.s"
.include "call_assignment.s"
.include "control.s"
.include "ram.s"
.include "rom.s"
.include "mmio.s"
.include "emit.s"
.include "adapter.s"
.include "lexer.s"
.include "work.s"
.include "runtime.s"
