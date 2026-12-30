; Shared work: name spelling at $0200..023e, private flags at $023f,
; growing records at $0240 and descending control frames from $3f00.
; Member metadata is supplied by future declaration parser, not inferred here.
scope = name_buf+63       ; 0 idle, 1 pending global, 2 pending local inside global
records = scope+1
work_init:
    lda #0
    sta scope
    sta frame_top
    lda #>work_end
    sta frame_top+1
    lda #<records
    sta name_top
    sta global_end
    sta local_base
    sta local_end
    lda #>records
    sta name_top+1
    sta global_end+1
    sta local_base+1
    sta local_end+1
    rts

; A = positive requested size (maximum 71). Opposing cursors are exclusive.
; Do not compute speculative end = cursor + size until sufficient space is proved.
require_space:
    sta want
    sec
    lda frame_top
    sbc name_top
    sta free_bytes
    lda frame_top+1
    sbc name_top+1
    bcc corrupt
    bne @ok
    lda free_bytes
    cmp want
    bcc @full
@ok:rts
@full:
    lda #5
    jmp diagnose
corrupt:
    jmp internal

; Input: current name in name_buf/length (1..63); metadata kind and LE value.
; Checks for duplicate bindings and reserved names are parser responsibilities.
reserve_name:
    lda name_len
    beq corrupt
    cmp #64
    bcs corrupt
    clc
    adc #header
    ldx record_kind
    jsr record_size
    jsr require_space
    ldy #0
    lda name_len
    sta (name_top),y
    iny
    lda record_kind
    sta (name_top),y
    iny
    lda record_value
    sta (name_top),y
    iny
    lda record_value+1
    sta (name_top),y
    ldx #0
@copy:
    iny
    lda name_buf,x
    sta (name_top),y
    inx
    cpx name_len
    bne @copy
    clc
    lda name_top
    adc want
    sta name_top
    bcc :+
    inc name_top+1
:   rts

; A=header+spelling, X=kind. Only variable-sized metadata has a trailer.
record_size:
    ; T_PROC, T_NMI, T_ENTRY have identical trailers; ordinary entry
    ; selection is not itself a name record.
    .assert T_NMI = T_PROC+1 .and T_ENTRY = T_PROC+2, error, "proc record kinds"
    cpx #T_PROC
    bcc @object
    cpx #T_ENTRY+1
    bcs @done
    adc #proc_extra         ; C clear
    rts
@object:
    cpx #K_BYTES
    bcc @done
    cpx #K_ROM+1
    bcs @done
    adc #2                  ; C clear
@done:
    rts

begin_global:
    lda scope
    bne corrupt
    jsr reserve_name
    lda name_top
    sta local_base
    sta local_end
    lda name_top+1
    sta local_base+1
    sta local_end+1
    inc scope
    rts
begin_local:
    lda scope
    cmp #1
    bne corrupt
    jsr reserve_name
    inc scope
    rts
finish_local:
    lda scope
    cmp #2
    beq :+
    jmp corrupt
:
    lda name_top
    sta local_end
    lda name_top+1
    sta local_end+1
    dec scope
    rts
finish_global:
    lda scope
    cmp #1
    bne @bad
    ; Caller finished all checks/fixups. Drop only local name records.
    lda local_base
    sta name_top
    sta global_end
    sta local_end
    lda local_base+1
    sta name_top+1
    sta global_end+1
    sta local_end+1
    dec scope
    rts
@bad:
    jmp internal

; C set and ptr -> header when found. Newest procedure's locals first, then
; only published globals. Name record offsets cannot wrap inside checked work.
lookup:
    jsr lookup_local
    bcc lookup_global
    rts
lookup_local:
    lda local_base
    sta ptr
    lda local_base+1
    sta ptr+1
    lda local_end
    sta limit
    lda local_end+1
    sta limit+1
    jmp search
lookup_global:
    lda #<records
    sta ptr
    lda #>records
    sta ptr+1
    lda global_end
    sta limit
    lda global_end+1
    sta limit+1
search:
    lda ptr
    cmp limit
    bne @record
    lda ptr+1
    cmp limit+1
    beq @miss
@record:
    ldy #0
    lda (ptr),y
    cmp name_len
    bne @skip
    ldx #0
    ldy #header
@compare:
    lda (ptr),y
    cmp name_buf,x
    bne @skip
    iny
    inx
    cpx name_len
    bne @compare
    sec
    rts
@miss:
    clc
    rts
@skip:
    advance_record search

; Frames: kind + a 16-bit saved address. No recursive parser/HW-stack frame.
push_control:
    lda #frame_bytes
    jsr require_space
    sec
    lda frame_top
    sbc #frame_bytes
    sta frame_top
    bcs :+
    dec frame_top+1
:   ldy #0
    lda record_kind
    sta (frame_top),y
    iny
    lda record_value
    sta (frame_top),y
    iny
    lda record_value+1
    sta (frame_top),y
    rts
pop_control:
    lda frame_top
    cmp #<work_end
    bne @ok
    lda frame_top+1
    cmp #>work_end
    bne @ok
    jmp internal
@ok:
    ldy #0
    lda (frame_top),y
    sta record_kind
    iny
    lda (frame_top),y
    sta record_value
    iny
    lda (frame_top),y
    sta record_value+1
    clc
    lda frame_top
    adc #frame_bytes
    sta frame_top
    bcc :+
    inc frame_top+1
:   rts
