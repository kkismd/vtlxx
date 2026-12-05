from pathlib import Path
import re
import struct

base = Path(".tmp/issue-748")
link = base / "split/split.bin"
labels = (base / "split/split.lbl").read_text()
artifact = (base / "artifact.bin").read_bytes()
entry, end, driver = struct.unpack("<HHH", artifact[:6])
arena = artifact[6:]
assert entry == 0x8800 and len(arena) == end - entry

symbols = {}
for line in labels.splitlines():
    match = re.fullmatch(r"al ([0-9A-F]{6}) \.([A-Za-z0-9_]+)", line)
    if match:
        symbols[match.group(2)] = int(match.group(1), 16)

def sym(name):
    return symbols[name]

host_size = 0x18FC
target_size = len(link.read_bytes()) - host_size - 6
raw = link.read_bytes()
target = bytearray(raw[host_size:host_size + target_size])
vectors = raw[-6:]
prg = bytearray([0xFF]) * 32768
prg[:target_size] = target
arena_offset = entry - 0x8000
prg[arena_offset:arena_offset + len(arena)] = arena

# In this fixture the only completed fixed-8 owner starts after its empty
# preceding source chunk. The compiler currently does not export this metadata.
nmi_body = entry + 1
assert arena[1:12] == bytes.fromhex("a9008d0320a9028d144060")
static_at = arena.index(b"ROM")
assert static_at == 18
assert arena[15:18] == bytes.fromhex("4c1588")
assert arena[21:27] == bytes.fromhex("a912a288a003")
assert arena[27:30] == bytes([0x20, sym("rt_print_bytes") & 255, sym("rt_print_bytes") >> 8])
driver_at = driver - entry
assert arena[driver_at:driver_at + 7] == bytes.fromhex("200088200c8860")
prg[sym("nmi_operand") - 0x8000:sym("nmi_operand") - 0x8000 + 2] = struct.pack("<H", nmi_body)
prg[sym("driver_operand") - 0x8000:sym("driver_operand") - 0x8000 + 2] = struct.pack("<H", driver)

assert prg[sym("nmi_entry") - 0x8000:sym("nmi_entry") - 0x8000 + 14] == bytes.fromhex(
    "48 8a 48 98 48 20" + f"{nmi_body & 255:02x} {nmi_body >> 8:02x}" + " 68 a8 68 aa 68 40"
)
assert prg[sym("driver_operand") - 1 - 0x8000] == 0x20
assert prg[sym("nmi_operand") - 1 - 0x8000] == 0x20
assert struct.unpack("<HHH", vectors) == (sym("nmi_entry"), sym("reset_entry"), sym("irq_entry"))
prg[-6:] = vectors

header = bytearray(16)
header[:4] = b"NES\x1a"
header[4:7] = bytes([2, 1, 1])  # 32 KiB PRG, 8 KiB CHR, vertical mirroring, mapper 0
rom = bytes(header) + bytes(prg) + bytes(8192)
assert len(rom) == 40976
assert rom[16 + arena_offset:16 + arena_offset + len(arena)] == arena
assert struct.unpack("<HHH", rom[16 + 32768 - 6:16 + 32768]) == (
    sym("nmi_entry"), sym("reset_entry"), sym("irq_entry")
)
(base / "minimal.nes").write_bytes(rom)

# NROM-128 mirrors its 16 KiB PRG window at $8000 and $C000. Keep this fixture
# and its vectors in one $8000-$BFFF physical bank; the generated arena must
# stop before the mirrored vector location at $BFFA.
prg128 = bytearray([0xFF]) * 16384
prg128[:target_size] = target
prg128[arena_offset:arena_offset + len(arena)] = arena
prg128[-6:] = vectors
header128 = bytearray(header)
header128[4] = 1
rom128 = bytes(header128) + bytes(prg128) + bytes(8192)
assert len(rom128) == 24592
assert struct.unpack("<HHH", rom128[16 + 16384 - 6:16 + 16384]) == (
    sym("nmi_entry"), sym("reset_entry"), sym("irq_entry")
)
assert 0x8800 + 24576 > 0xBFFA
(base / "minimal-128.nes").write_bytes(rom128)
print({
    "file_bytes": len(rom), "header": header.hex(), "prg_bytes": len(prg), "chr_bytes": 8192,
    "target_file_bytes": target_size, "arena_origin": hex(entry), "arena_bytes": len(arena),
    "driver": hex(driver), "nmi_wrapper": hex(sym("nmi_entry")), "nmi_body": hex(nmi_body),
    "reset": hex(sym("reset_entry")), "vectors": struct.unpack("<HHH", vectors),
    "nrom128_file_bytes": len(rom128), "nrom128_vector_cpu_mirror": "$FFFA -> PRG offset $3FFA",
    "nrom128_arena_max_at_8800": 0xBFFA - 0x8800,
})
