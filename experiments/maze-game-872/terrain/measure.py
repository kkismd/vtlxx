#!/usr/bin/env python3
"""#941: measure the final normal VTLXX caller chunk on sim6502."""
import argparse
import csv
import re
import struct
import subprocess
from pathlib import Path

from terrain import tile_source

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPILER = ROOT / "crates/vtlxx/6502"
SOURCES = (
    "target/zp_layout.s", "frontend/basic.s", "frontend/source.s",
    "compiler/session.s", "compiler/arena.s", "compiler/emitter.s",
    "compiler/owner.s", "compiler/binding.s", "runtime/state.s",
    "runtime/primitives.s", "runtime/arithmetic.s", "target/sim65_adapter.s",
)
CASES = (("pass", 20, 20, 1), ("wall", 36, 36, 0), ("outside", -1, 20, 0))
TABLE_BYTES = {"A": (224,), "B": (224, 224, 256), "C": (224, 256)}


def build(out):
    objects = []
    for i, source in enumerate([HERE / "measure_runner.s", *(COMPILER / s for s in SOURCES)]):
        obj = out / f"{i}.o"
        subprocess.run(["ca65", "-g", "-t", "sim6502", str(source), "-o", str(obj)], check=True)
        objects.append(str(obj))
    image = out / "measure.prg"
    labels = out / "measure.lbl"
    subprocess.run([
        "ld65", "-t", "sim6502", "-Ln", str(labels), "-m", str(out / "measure.map"),
        "-o", str(image), *objects, "sim6502.lib",
    ], check=True)
    arena = next(int(line.split()[1], 16) for line in labels.read_text().splitlines()
                 if line.split()[-1] == ".cc_arena")
    return image, arena


def run(image, source, mode):
    data = source.encode("ascii")
    frame = struct.pack("<H", len(data)) + data + bytes([mode])
    p = subprocess.run(["sim65", "-c", "-x", "200000000", str(image)],
                       input=frame, capture_output=True, check=True)
    # The simulator reports cycles after the serial output (or on stderr).
    # decode splits stdout at the exact end of the binary arena dump rather
    # than risking a regex eating binary bytes in the ASCII digit range.
    return p.stdout, re.search(rb"(\d+) cycles\s*$", p.stderr)


def word(data, offset):
    return int.from_bytes(data[offset:offset + 2], "little")


def decode(raw, count, arena, payloads, expected=None):
    driver = word(raw, 0) - arena
    end = 2 + driver + 7
    assert 0 < driver < 24576 and end <= len(raw)
    data = raw[2:end]
    assert data[driver] == data[driver + 3] == 0x20 and data[-1] == 0x60
    assert word(data, driver + 1) == arena
    caller = word(data, driver + 4) - arena
    assert 0 < caller < driver
    pos = 0
    for length in payloads:
        assert data[pos] == 0x4C
        target = pos + 3 + length
        assert word(data, pos + 1) == arena + target
        pos = target
    assert data[pos] == 0x60                       # compiler's prelude RTS
    tile = pos + 1
    leaf = data[tile:caller]
    chunk = data[caller:driver]
    assert leaf and leaf[-1] == chunk[-1] == 0x60
    if payloads:
        # Decode the straight-line caller (LDA/LDX immediates, JSRs, RTS).
        offset = 0
        calls = []
        while offset < len(chunk) - 1:
            op = chunk[offset]
            if op == 0x20:
                calls.append(word(chunk, offset + 1))
                offset += 3
            else:
                assert op in (0xA9, 0xA2), chunk.hex()
                offset += 2
        assert offset == len(chunk) - 1 and calls.count(arena + tile) == 1
    else:
        assert chunk == b"\x60"
    tail = raw[end:]
    if expected is not None:
        assert tail[:1] == bytes([expected]), (tail, expected)
        tail = tail[1:]
    if count is None:
        count = re.fullmatch(rb"(\d+) cycles\s*", tail)
    else:
        assert not tail
    assert count, raw
    return int(count.group(1)), data, tile, caller, driver, leaf, chunk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="output directory (outside the source tree)")
    out = parser.parse_args().out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    image, arena = build(out)
    sources = {"empty": "&=tile [\n]\n"}
    sources.update({
        (variant, case): tile_source(variant) + f"\ntile={x},{y}\nR=~\n"
        for variant in TABLE_BYTES for case, x, y, _ in CASES
    })

    def sample(key, mode, expected=None):
        payloads = () if key == "empty" else TABLE_BYTES[key[0]]
        raw, count = run(image, sources[key], mode)
        return decode(raw, count, arena, payloads, expected)

    # Check result and zero final depth for these exact generated callers before
    # collecting performance numbers. Also run terrain.py's full oracle first.
    checked = {(v, case): sample((v, case), 2, expected)[1]
               for v in TABLE_BYTES for case, _, _, expected in CASES}
    empty_skip, empty_data, *_ = sample("empty", 0)
    empty_run, empty_again, *_ = sample("empty", 1)
    assert empty_data == empty_again
    calibration = empty_run - empty_skip

    with (out / "measure.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(("variant", "path", "x", "y", "pass", "tile_code_bytes",
                         "static_payload_bytes", "table_jmp_bytes", "caller_bytes",
                         "skip", "run", "empty_skip", "empty_run", "calibration", "cycles",
                         "arena", "tile", "caller", "driver", "tile_hex", "caller_hex"))
        for variant, payloads in TABLE_BYTES.items():
            for case, x, y, expected in CASES:
                key = variant, case
                skip, code, *_ = sample(key, 0)
                execute, again, tile, caller, driver, leaf, chunk = sample(key, 1)
                assert checked[key] == code == again
                row = (variant, case, x, y, expected, len(leaf), sum(payloads),
                       3 * len(payloads), len(chunk), skip, execute, empty_skip, empty_run,
                       calibration, execute - skip - calibration,
                       *(f"{arena + addr:04x}" for addr in (0, tile, caller, driver)),
                       leaf.hex(), chunk.hex())
                writer.writerow(row)
                print(f"{variant} {case}: {row[14]} cycles, "
                      f"{len(leaf)} tile CODE B, {sum(payloads)} data B")


if __name__ == "__main__":
    main()
