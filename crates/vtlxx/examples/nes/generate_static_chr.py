#!/usr/bin/env python3
"""Generate the small, original 8 KiB CHR-ROM used by static.vtl."""

from pathlib import Path


def tile(rows):
    low = []
    high = []
    for row in rows:
        lo = hi = 0
        for column, pixel in enumerate(row):
            bit = 7 - column
            lo |= (pixel & 1) << bit
            hi |= ((pixel >> 1) & 1) << bit
        low.append(lo)
        high.append(hi)
    return bytes(low + high)


blank = tile([[0] * 8 for _ in range(8)])
frame = tile([[1] * 8 for _ in range(8)])
checker = tile([[(x + y) % 2 * 2 for x in range(8)] for y in range(8)])
tiles = [blank, frame, checker]
image = b"".join(tiles) + bytes(8192 - 16 * len(tiles))
assert len(image) == 8192
Path(__file__).with_name("static.chr").write_bytes(image)
