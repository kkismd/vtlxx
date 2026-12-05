from pathlib import Path
import struct

base = Path(".tmp/issue-748")
for name, source in [
    ("source.bin", b'&=nmi8 [ :=$2003,0 :=$4014,2 ] nmi=() ?="ROM"'),
    ("failing-source.bin", b"A=1 @"),
]:
    (base / name).write_bytes(struct.pack("<H", len(source)) + source)
