from pathlib import Path
import re, subprocess, sys, struct

root = Path.cwd()
base = root / '.tmp/issue-748-nmi'
base.mkdir(exist_ok=True)
name = sys.argv[1]
source = sys.argv[2].encode()
if not (1 <= len(name) <= 8 and name.isascii() and name.islower() and name.isalpha()) and name != '-':
    print('invalid registration option rejected before compile')
    sys.exit(0)
enabled = name != '-'
request = name if enabled else 'a'
script = (root / 'experiments/issue-748/map_experiment.py').read_text().replace('.tmp/issue-748/split', '.tmp/issue-748-nmi/split')
injection = '''
    if rel == "6502/frontend/basic.s":
        text = text.replace('    bcs @write_definition_syntax', '    jcs @write_definition_syntax')
        text = text.replace('.segment "HOSTBSS"', '.segment "HOSTBSS"\\nnmi_found: .res 1\\nnmi_kind: .res 1\\ntracked_nmi_entry: .res 2', 1)
        text = text.replace('    jsr fe_init\\n', '    lda #0\\n    sta nmi_found\\n    sta tracked_nmi_entry\\n    sta tracked_nmi_entry+1\\n    jsr fe_init\\n', 1)
        text = text.replace('    jsr fe_finish_chunk\\n    jsr fe_build_driver', '    REQUIRE_NMI\\n    jsr fe_finish_chunk\\n    jsr fe_build_driver', 1)
        text = text.replace('    jsr require_form_boundary\\n    jsr cc_is_bound', '    lda byte_mode\\n    sta nmi_kind\\n    jsr require_form_boundary\\n    jsr cc_is_bound', 1)
        text = text.replace('    jsr cc_publish\\n    jsr fe_start_chunk', '    jsr cc_publish\\n    jsr nmi_track\\n    jsr fe_start_chunk', 1)
        text += "\\n.segment \\\"HOSTCODE\\\"\\nnmi_track:\\n    lda cc_name_len\\n    cmp #REQUEST_LEN\\n    bne @done\\n    ldx #REQUEST_LEN-1\\n@compare:\\n    lda cc_name,x\\n    cmp nmi_requested,x\\n    bne @done\\n    dex\\n    bpl @compare\\n    lda nmi_kind\\n    beq @done\\n    jsr cc_resolve\\n    sta tracked_nmi_entry\\n    stx tracked_nmi_entry+1\\n    lda #1\\n    sta nmi_found\\n@done:\\n    rts\\n.segment \\\"HOSTRODATA\\\"\\nnmi_requested: .byte REQUEST_BYTES\\n"
        text = text.replace('REQUIRE_NMI', REQUIRE_CODE)
'''
injection = injection.replace('REQUIRE_CODE', repr('lda nmi_found\n    bne :+\n    jmp syntax_error\n:' if enabled else 'nop')).replace('REQUEST_LEN', str(len(request))).replace('REQUEST_BYTES', ','.join(str(x) for x in request.encode()))
if not enabled:
    injection = injection.replace('nmi_track:\\n    lda cc_name_len', 'nmi_track:\\n    rts\\n    lda cc_name_len')
script = script.replace('    src = out / f"{i}.s"', injection + '\n    src = out / f"{i}.s"')
# Extend the host artifact with the tracked entry after the normal header.
script = script.replace('    lda #<cc_arena\n    sta dump_ptr', '    lda tracked_nmi_entry\n    jsr host_serial_out\n    lda tracked_nmi_entry+1\n    jsr host_serial_out\n    lda #<cc_arena\n    sta dump_ptr')
script = script.replace('.import fe_compile_run, cc_arena', '.import fe_compile_run, cc_arena, tracked_nmi_entry')
script = script.replace("text += \"\\n.segment", "text += \"\\n.export tracked_nmi_entry\\n.segment")
path = base / 'build.py'
path.write_text(script)
subprocess.run([sys.executable, str(path)], check=True, stdout=subprocess.DEVNULL)
maptext = (base / 'split/split.map').read_text()
match = re.search(r'^HOSTRODATA\s+[0-9A-F]+\s+([0-9A-F]+)', maptext, re.M)
host_size = int(match.group(1),16) + 1 - 0x200
runner = base / 'runner'
(runner / 'src').mkdir(parents=True, exist_ok=True)
(runner / 'Cargo.toml').write_text((root / 'experiments/issue-748/runner/Cargo.toml').read_text())
(runner / 'Cargo.lock').write_text((root / 'experiments/issue-748/runner/Cargo.lock').read_text())
runtext = (root / 'experiments/issue-748/runner/src/main.rs').read_text()
runtext = runtext.replace('let host_size = 0x18fcusize;', f'let host_size = {host_size}usize;')
(runner / 'src/main.rs').write_text(runtext)
(base / 'source.bin').write_bytes(struct.pack('<H',len(source))+source)
out = base / 'artifact.bin'
if out.exists(): out.unlink()
res = subprocess.run(['cargo','run','--offline','--quiet','--manifest-path',str(runner/'Cargo.toml'),'--',str(base/'split/split.bin'),str(base/'source.bin'),str(out)])
print('status',res.returncode,'artifact',out.exists())
if out.exists():
    data=out.read_bytes()
    print('origin, end, driver, nmi', [hex(x) for x in struct.unpack('<HHHH',data[:8])])
    if enabled:
        nmi = struct.unpack_from('<H', data, 6)[0]
        labels = (base / 'split/split.lbl').read_text()
        operand = int(re.search(r'^al ([0-9A-F]+) \.nmi_operand$', labels, re.M).group(1), 16)
        target_size = len((base / 'split/split.bin').read_bytes()) - host_size - 6
        target = bytearray((base / 'split/split.bin').read_bytes()[host_size:host_size+target_size])
        assert target[operand - 0x8000 - 1] == 0x20
        target[operand - 0x8000:operand - 0x8000 + 2] = struct.pack('<H', nmi)
        assert struct.unpack_from('<H', target, operand - 0x8000)[0] == nmi
        raw = (base / 'split/split.bin').read_bytes()
        prg = bytearray([0xff]) * 32768
        prg[:len(target)] = target
        origin, end, driver = struct.unpack_from('<HHH', data)
        prg[origin-0x8000:end-0x8000] = data[8:]
        prg[-6:] = raw[-6:]
        header = b'NES\x1a' + bytes([2,1,1]) + bytes(9)
        rom = header + prg + bytes(8192)
        (base / 'nmi.nes').write_bytes(rom)
        assert struct.unpack_from('<H', rom, 16 + operand - 0x8000)[0] == nmi
        print(f'ROM wrapper JSR operand at ${operand:04X} equals tracked entry ${nmi:04X}')
