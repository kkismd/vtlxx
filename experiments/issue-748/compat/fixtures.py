from pathlib import Path
import struct
p = Path('.tmp/issue-748-compat')
for name, src in [('ok', b'?=A ?=@(0)'), ('bad', b'?=65 A=1 @')]:
    (p / (name + '.vtl')).write_bytes(src)
    (p / (name + '.bin')).write_bytes(struct.pack('<H', len(src)) + src)
s = (p / 'runner/src/main.rs').read_text().replace('0x18fcusize', '0x18acusize')
s = s.replace('eprintln!("guest halt status {status:#04x}, cycles {}, min S ${min_sp:02X}", cpu.cycles);', 'eprintln!("guest halt status {status:#04x}, cycles {}, min S ${min_sp:02X}, output bytes {}", cpu.cycles, output.len());')
(p / 'runner/src/main.rs').write_text(s)
