"""Rebuild the raw product and inspect the linked indexed-emitter stack paths."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
CRATE = ROOT / "crates/vtlxx"
SOURCES = [
    "target/sim65_cli", "frontend/basic", "frontend/source", "compiler/session",
    "compiler/arena", "compiler/emitter", "compiler/owner", "compiler/binding",
    "target/zp_layout", "runtime/state", "runtime/primitives", "runtime/arithmetic",
    "target/mos6502_adapter",
]

def main():
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        objects = []
        for index, name in enumerate(SOURCES):
            obj = temp / (str(index) + ".o")
            args = ["ca65", "-D", "VTLXX_RAW"]
            if name.endswith("mos6502_adapter"):
                args += ["-D", "SIM65_ENTROPY_UNAVAILABLE"]
            subprocess.run(args + [str(CRATE / "6502" / (name + ".s")), "-o", str(obj)], check=True)
            objects.append(str(obj))
        raw, labels, link_map = (temp / name for name in ("raw", "labels", "map"))
        subprocess.run(["ld65", "-C", str(CRATE / "6502/target/mos6502.cfg"),
                        "-D", "VTLXX_LOAD=0x0200", "-D", "VTLXX_SERVICE=0xffef",
                        "-Ln", str(labels), "-m", str(link_map), "-o", str(raw)] + objects, check=True)
        symbols = {}
        for line in labels.read_text().splitlines():
            fields = line.split()
            if len(fields) == 3:
                symbols[fields[2].lstrip(".")] = int(fields[1], 16)
        image = raw.read_bytes()
        def get(name, size):
            start = symbols[name] - 0x200
            return image[start:start + size]
        def target(data, position):
            return int.from_bytes(data[position + 1:position + 3], "little")
        start, end = symbols["cc_byte_indexed"], symbols["cc_byte_store_cell"]
        code = get("cc_byte_indexed", end - start)
        # Decode every linked opcode, rejecting unexpected calls or stack pushes.
        widths = {0x85:2, 0x86:2, 0xad:3, 0x20:3, 0xa5:2, 0xc9:2,
                  0xb0:2, 0x0a:1, 0x18:1, 0x69:2, 0xa9:2, 0xa6:2,
                  0xf0:2, 0x4c:3}
        calls = []
        pos = 0
        while pos < len(code):
            op = code[pos]
            assert op in widths, (hex(start + pos), hex(op))
            if op == 0x20:
                calls.append(target(code, pos))
            pos += widths[op]
        assert pos == len(code)
        assert calls == [symbols["owner_require_active"], symbols["cc_reserve"]] + [symbols["cc_write_byte_raw"]] * 4
        assert target(code, len(code) - 3) == symbols["cc_write_byte_raw"]
        # These linked leaf routines contain no JSR or pushes; their error paths tail-jump.
        owner = get("owner_require_active", 12)
        assert owner[0] == 0xa5 and owner[2:4] == bytes([0xc9, 1])
        assert owner[4:8] == bytes([0xf0, 5, 0xa9, 3]) and owner[8] == 0x4c
        assert target(owner, 8) == symbols["session_backend_error"] and owner[11] == 0x60
        # cc_reserve: error is JMP session_backend_error, success RTS.
        reserve = get("cc_reserve", symbols["cc_write_byte_raw"] - symbols["cc_reserve"])
        assert bytes([0xa9, 1, 0x4c]) + symbols["session_backend_error"].to_bytes(2, "little") in reserve
        assert 0x20 not in reserve
        # cc_write_byte_raw ends in RTS and has no nested call or stack operation.
        writer = get("cc_write_byte_raw", symbols["cc_emit_byte"] - symbols["cc_write_byte_raw"])
        assert writer == bytes([0xa0, 0, 0x91, writer[3], 0xe6, writer[5], 0xd0, 2, 0xe6, writer[9], 0x60])
        # Linked fatal return restores the saved S and returns without a push.
        fatal = get("session_backend_error", symbols["cc_arena_reset"] - symbols["session_backend_error"])
        assert fatal[0] == 0x85 and fatal[2:4] == bytes([0xa9, 4])
        assert fatal[4] == 0x85 and fatal[6] == 0xa6
        assert fatal[8:11] == bytes([0x9a, 0x38, 0x60])
        print(link_map.read_text().split("Segment list:")[1].split("Exports list")[0])
        for name in ("cc_byte_indexed", "owner_require_active", "cc_reserve",
                     "cc_write_byte_raw", "session_backend_error", "session_abort"):
            print(f"{name} = {symbols[name]:04x}")
        print("linked calls, leaf paths, and fatal stack restore verified")

if __name__ == "__main__":
    main()
