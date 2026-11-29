#!/usr/bin/env python3
"""Check parent sources and normalize generated JSR/JMP relocations in #722 evidence."""
import pathlib
import re
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "byte-direct-frontend"))
import product_sizes as sizes

parent, evidence = map(pathlib.Path, sys.argv[1:])
for source in [*sizes.SOURCES, sizes.CONFIG]:
    path = sizes.CRATE / source
    assert (parent / path).read_bytes() == sizes.read_source(path, "96bbbd66f35ae9c847e802c85a9a7977f31ead38"), path
print("clean parent archive: 13 product sources and config match git show")

groups = re.findall(r"generated \$([0-9A-F]+)\.\.\$[0-9A-F]+ \(exclusive\): ([0-9A-F ]+)", evidence.read_text())
assert len(groups) == 14
lengths = {0x60: 1, 0x18: 1, 0xA9: 2, 0xA2: 2, 0xA5: 2,
           0x85: 2, 0x86: 2, 0x69: 2, 0xD0: 2, 0xAD: 3, 0x8D: 3,
           0x20: 3, 0x4C: 3}
for name, i in zip(("nested", "empty", "multiple", "16", "8", "named", "mixed"), range(0, 14, 2)):
    origin, old = groups[i]
    relocated, new = groups[i + 1]
    old, new = bytes.fromhex(old), bytes.fromhex(new)
    assert len(old) == len(new)
    delta = int(relocated, 16) - int(origin, 16)
    at = 0
    while at < len(old):
        op = old[at]
        size = lengths[op]
        assert new[at] == op
        if op in (0x20, 0x4C):
            a = int.from_bytes(old[at + 1:at + 3], "little")
            b = int.from_bytes(new[at + 1:at + 3], "little")
            assert b == a + delta, (name, at, a, b)
        else:
            assert old[at:at + size] == new[at:at + size], (name, at)
        at += size
    assert at == len(old)
    print(f"{name}: {len(old)} bytes, instruction and call topology match; JSR/JMP addresses {delta:+d}")
