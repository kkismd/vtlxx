from pathlib import Path
import subprocess

root = Path.cwd()
out = root / ".tmp/issue-748/split"
out.mkdir(parents=True, exist_ok=True)
sources = [
    "6502/frontend/basic.s", "6502/frontend/source.s",
    "6502/compiler/session.s", "6502/compiler/arena.s", "6502/compiler/emitter.s",
    "6502/compiler/owner.s", "6502/compiler/binding.s", "6502/target/zp_layout.s",
    "6502/runtime/state.s", "6502/runtime/primitives.s", "6502/runtime/arithmetic.s",
]
objects = []
for i, rel in enumerate(sources):
    text = (root / "crates/vtlxx" / rel).read_text()
    if rel == "6502/frontend/basic.s":
        text = text.replace('.import halt', '.import host_halt')
        text = text.replace('jmp halt', 'jmp host_halt')
        text = text.replace('    jsr fe_build_driver\n', '    jsr fe_build_driver\n    lda entry\n    ldx entry+1\n    clc\n    rts\n', 1)
        text = text.replace('.segment "CODE"', '.segment "HOSTCODE"')
        text = text.replace('.segment "RODATA"', '.segment "HOSTRODATA"')
        text = text.replace('.segment "BSS"', '.segment "HOSTBSS"')
    elif rel == "6502/frontend/source.s":
        text = text.replace('.import serial_in', '.import host_serial_in')
        text = text.replace('jsr serial_in', 'jsr host_serial_in')
        text = text.replace('.segment "CODE"', '.segment "HOSTCODE"')
    elif rel.startswith("6502/compiler/"):
        text = text.replace('.code', '.segment "HOSTCODE"')
        text = text.replace('.segment "CODE"', '.segment "HOSTCODE"')
        text = text.replace('.segment "RODATA"', '.segment "HOSTRODATA"')
        if rel.endswith("arena.s"):
            text = text.replace('.segment "BSS"', '.segment "ARENA"')
            text = text.replace('cc_arena_end:', 'cc_arena_end:\n.segment "HOSTBSS"')
        else:
            text = text.replace('.segment "BSS"', '.segment "HOSTBSS"')
    elif rel.endswith("zp_layout.s"):
        pass
    elif rel.startswith("6502/runtime/"):
        text = text.replace('.segment "CODE"', '.segment "TARGETCODE"')
        text = text.replace('.segment "RODATA"', '.segment "TARGETRODATA"')
        text = text.replace('.segment "BSS"', '.segment "TARGETBSS"')
    src = out / f"{i}.s"
    obj = out / f"{i}.o"
    src.write_text(text)
    subprocess.run(["ca65", "-D", "VTLXX_RAW", str(src), "-o", str(obj)], check=True)
    objects.append(obj)

main = out / "main.s"
main.write_text('''
.setcpu "6502"
.export _main
.import fe_compile_run, cc_arena
.importzp cc_cursor, fe_compile_status, zp_phase
.import host_serial_out, host_halt
dump_ptr = zp_phase + 100
.segment "HOSTBSS"
driver: .res 2
.segment "ENTRY"
_main:
    jsr fe_compile_run
    bcs @compile_error
    sta driver
    stx driver+1
    lda #<cc_arena
    jsr host_serial_out
    lda #>cc_arena
    jsr host_serial_out
    lda cc_cursor
    jsr host_serial_out
    lda cc_cursor+1
    jsr host_serial_out
    lda driver
    jsr host_serial_out
    lda driver+1
    jsr host_serial_out
    lda #<cc_arena
    sta dump_ptr
    lda #>cc_arena
    sta dump_ptr+1
@dump:
    lda dump_ptr+1
    cmp cc_cursor+1
    bne @emit
    lda dump_ptr
    cmp cc_cursor
    beq @done
@emit:
    ldy #0
    lda (dump_ptr),y
    jsr host_serial_out
    inc dump_ptr
    bne @dump
    inc dump_ptr+1
    jmp @dump
@done:
    lda #0
    jmp host_halt
@compile_error:
    lda fe_compile_status
    ora #$80
    jmp host_halt
''')
obj = out / "main.o"
subprocess.run(["ca65", "-D", "VTLXX_RAW", str(main), "-o", str(obj)], check=True)
objects.insert(0, obj)

host_adapter = (root / "crates/vtlxx/6502/target/mos6502_adapter.s").read_text()
for old, new in [("serial_in", "host_serial_in"), ("serial_try_in", "host_serial_try_in"),
                 ("serial_out", "host_serial_out"), ("halt", "host_halt"), ("entropy16", "host_entropy16")]:
    host_adapter = host_adapter.replace(old, new)
host_adapter = host_adapter.replace('$fff0', '$7ff0').replace('$fff1', '$7ff1').replace('$fff2', '$7ff2')
host_adapter = host_adapter.replace('.segment "CODE"', '.segment "HOSTCODE"')
src = out / "host_adapter.s"
obj = out / "host_adapter.o"
src.write_text(host_adapter)
subprocess.run(["ca65", "-D", "VTLXX_RAW", "-D", "SIM65_ENTROPY_UNAVAILABLE", str(src), "-o", str(obj)], check=True)
objects.append(obj)

target_stub = out / "target_stub.s"
target_stub.write_text('''
.setcpu "6502"
.export serial_in, serial_try_in, serial_out, halt, entropy16
.segment "TARGETCODE"
halt: jmp halt
serial_in: jmp halt
serial_try_in: jmp halt
serial_out: jmp halt
entropy16: sec
    rts
''')
obj = out / "target_stub.o"
subprocess.run(["ca65", str(target_stub), "-o", str(obj)], check=True)
objects.append(obj)

vectors = out / "vectors.s"
vectors.write_text('''.setcpu "6502"
.export nmi_entry, reset_entry, irq_entry, nmi_operand, driver_operand
.import _main, halt
.import rt_init
.segment "VECTORS"
.word nmi_entry, reset_entry, irq_entry
.segment "TARGETCODE"
nmi_entry:
    pha
    txa
    pha
    tya
    pha
    jsr $0000
nmi_operand = nmi_entry + 6
    pla
    tay
    pla
    tax
    pla
    rti
irq_entry: jmp halt
reset_entry:
    sei
    cld
    ldx #$ff
    txs
    lda #0
    sta $2000
    sta $2001
    sta $4010
    sta $4015
    lda #$40
    sta $4017
@wait1:
    bit $2002
    bpl @wait1
@wait2:
    bit $2002
    bpl @wait2
    lda #0
    ldx #0
@clear:
    sta $0000,x
    sta $0100,x
    sta $0200,x
    sta $0300,x
    sta $0400,x
    sta $0500,x
    sta $0600,x
    sta $0700,x
    inx
    bne @clear
    jsr rt_init
driver_call:
    jsr $0000
driver_operand = driver_call + 1
@halt:
    jmp @halt
''')
obj = out / "vectors.o"
subprocess.run(["ca65", str(vectors), "-o", str(obj)], check=True)
objects.append(obj)

cfg = out / "split.cfg"
cfg.write_text('''
MEMORY {
  ZP: start=$0000, size=$0100, type=rw, file="";
  TARGETRAM: start=$0300, size=$0500, type=rw, file="";
  HOSTRAM: start=$5000, size=$3000, type=rw, file="";
  HOST: start=$0200, size=$5DF0, type=rw, file=%O;
  PRG: start=$8000, size=$7FFA, type=ro, file=%O;
  ARENA: start=$8800, size=$6000, type=rw, file="";
  VECT: start=$FFFA, size=$0006, type=ro, file=%O;
}
SEGMENTS {
  CODE: load=HOST, type=ro, optional=yes;
  RODATA: load=HOST, type=ro, optional=yes;
  DATA: load=HOSTRAM, type=rw, optional=yes;
  BSS: load=HOSTRAM, type=bss, optional=yes;
  ZEROPAGE: load=ZP, type=zp;
  ENTRY: load=HOST, type=ro;
  HOSTCODE: load=HOST, type=ro;
  HOSTRODATA: load=HOST, type=ro, optional=yes;
  HOSTBSS: load=HOSTRAM, type=bss;
  TARGETCODE: load=PRG, type=ro;
  TARGETRODATA: load=PRG, type=ro, optional=yes;
  TARGETBSS: load=TARGETRAM, type=bss;
  ARENA: load=ARENA, type=bss;
  VECTORS: load=VECT, type=ro;
}
''')
image = out / "split.bin"
subprocess.run(["ld65", "-C", str(cfg), "-D", "VTLXX_LOAD=0x0200", "-o", str(image), "-m", str(out / "split.map"),
                "-Ln", str(out / "split.lbl"), *map(str, objects)], check=True)
print((out / "split.map").read_text().split("Exports list by name:")[0])
