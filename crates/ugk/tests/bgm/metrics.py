"""Replay the real compiler on an independent CPU; compare the entire CLI PRG."""

import sys
from pathlib import Path

from run import SAMPLE, table

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from probe_compiler import compile_image


def main():
    image, prg = (Path(p).read_bytes() for p in sys.argv[1:])
    source = SAMPLE.read_bytes()
    mem = compile_image(image, source, 1)
    assert bytes(mem[0x8000:]) == prg
    end, entry, tick = (
        int.from_bytes(bytes(mem[a : a + 2]), "little") for a in (0x3F06, 0x3F08, 0x3F0A)
    )
    data = sum(
        len(table(source.decode(), key)) for key in ("pitch", "length", "period_lo", "period_hi")
    )
    assert tick == 0x8200 + data
    print(
        f"{data} data + {entry - tick} tick + {end - entry} boot = {end - 0x8200} user PRG bytes; "
        f"compiler {len(image)} bytes"
    )


if __name__ == "__main__":
    main()
