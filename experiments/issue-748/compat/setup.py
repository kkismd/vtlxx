from pathlib import Path
root = Path('experiments/issue-748')
out = Path('.tmp/issue-748-compat')
s = (root / 'map_experiment.py').read_text().replace('.tmp/issue-748/split', '.tmp/issue-748-compat/split')
s = s.replace("        text = text.replace('    jsr fe_build_driver\\n', '    jsr fe_build_driver\\n    lda entry\\n    ldx entry+1\\n    clc\\n    rts\\n', 1)\n", '')
start = s.index('    sta driver\n')
end = s.index('@compile_error:', start)
s = s[:start] + '    lda #0\n    jmp host_halt\n' + s[end:]
s = s.replace('.export serial_in, serial_try_in, serial_out, halt, entropy16\n.segment "TARGETCODE"', '.export serial_in, serial_try_in, serial_out, halt, entropy16\n.import host_serial_out\n.segment "TARGETCODE"')
s = s.replace('serial_out: jmp halt', 'serial_out: jmp host_serial_out')
(out / 'map_run.py').write_text(s)
(out / 'runner/Cargo.toml').write_text((root / 'runner/Cargo.toml').read_text())
(out / 'runner/Cargo.lock').write_text((root / 'runner/Cargo.lock').read_text())
(out / 'runner/src/main.rs').write_text((root / 'runner/src/main.rs').read_text())
