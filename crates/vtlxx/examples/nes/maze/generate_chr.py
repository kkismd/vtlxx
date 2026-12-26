#!/usr/bin/env python3
"""Build the maze's 8 KiB CHR-ROM from its original tile patterns."""
from pathlib import Path

# Up-facing player, ally and enemy. Their other facings are clockwise rotations.
ACTORS = (
    (2, ("...##...", "..####..", ".######.", "##.##.##", "...##...", "...##...", "..####..", "........")),
    (3, ("...##...", "..#..#..", ".#.##.#.", "#..##..#", ".#.##.#.", "..####..", "...##...", "........")),
    (1, ("...##...", "..####..", ".#....#.", "##.##.##", "########", ".#.##.#.", ".#....#.", "........")),
)

# Five pixels per row, seven rows per glyph. Tiles 16..35 are the original HUD; 36..44 complete the scene text.
GLYPHS = """\
0 0e 11 13 15 19 11 0e
1 04 0c 04 04 04 04 0e
2 0e 11 01 02 04 08 1f
3 1e 01 01 0e 01 01 1e
4 02 06 0a 12 1f 02 02
5 1f 10 10 1e 01 01 1e
6 0e 10 10 1e 11 11 0e
7 1f 01 02 04 08 08 08
8 0e 11 11 0e 11 11 0e
9 0e 11 11 0f 01 01 0e
S 0f 10 10 0e 01 01 1e
: 00 00 04 00 04 00 00
E 1f 10 10 1e 10 10 1f
R 1e 11 11 1e 14 12 11
U 11 11 11 11 11 11 0e
N 11 19 19 15 13 13 11
W 11 11 11 15 15 1b 11
I 0e 04 04 04 04 04 0e
D 1e 11 11 11 11 11 1e
A 0e 11 11 1f 11 11 11
M 11 1b 15 15 11 11 11
Z 1f 01 02 04 08 10 1f
P 1e 11 11 1e 10 10 10
T 1f 04 04 04 04 04 04
G 0e 11 10 17 11 11 0e
O 0e 11 11 11 11 11 0e
V 11 11 11 11 11 0a 04
C 0e 11 10 10 10 11 0e
L 10 10 10 10 10 10 1f
"""

def build_chr():
    # Tile 0 is blank. Tile 1 is a wall, tile 2 is the floor.
    image = bytearray(8192)
    image[16:48] = bytes.fromhex(
        "ff 88 88 88 ff 22 22 22 ff 00 00 00 ff 00 00 00 "
        "00 00 00 10 00 00 00 00 00 00 00 00 00 00 00 00"
    )
    for role, (colour, grid) in enumerate(ACTORS):
        for direction in range(4):
            offset = (3 + 4 * role + direction) * 16
            mask = bytes(sum((ch == "#") << (7 - i) for i, ch in enumerate(row)) for row in grid)
            image[offset:offset+16] = (mask if colour & 1 else bytes(8)) + (mask if colour & 2 else bytes(8))
            grid = list(zip(*reversed(grid)))
    # Single-pixel projectile, colour 3.
    image[15*16] = image[15*16+8] = 0x80
    for tile, line in enumerate(GLYPHS.splitlines(), 16):
        _, *rows = line.split()
        mask = bytes(int(row, 16) << 2 for row in rows) + bytes(1)
        image[tile*16:(tile+1)*16] = mask * 2
    return image


if __name__ == "__main__":
    Path(__file__).with_name("maze.chr").write_bytes(build_chr())
