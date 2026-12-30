"""#1358: test the product terrain PRG, using the independently archived VTLXX map."""
import hashlib
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from py65.devices.mpu6502 import MPU
from probe_compiler import Ports, compile_image

REFERENCE = "18f0b4c8d66915ff04534432b3c5474ddf544df203831c631eadedab807fbbed"
SAMPLE = Path(__file__).resolve().parents[1] / "examples/maze-scroll"


def oracle(vtl):
    assert hashlib.sha256(vtl).hexdigest() == REFERENCE
    rows = []
    for name in (b"MAPTOP", b"MAPMID", b"MAPLOW"):
        group = vtl.split(b"." + name + b" := [", 1)[1].split(b"]", 1)[0]
        rows.extend(re.findall(rb'"([01]{46})"', group))
    assert len(rows) == 14
    return {(x, y) for y, row in enumerate(rows) for x, c in enumerate(row) if c == ord("1")}


def geometry(floor):
    assert len(floor) == 312
    assert all(0 < x < 45 and 0 < y < 13 for x, y in floor)
    for x in (15, 30):
        assert {y for y in range(14) if (x, y) in floor} == {1, 5, 11}
    seen, work = {(1, 1)}, [(1, 1)]
    while work:
        x, y = work.pop()
        for p in ((x+1,y), (x-1,y), (x,y+1), (x,y-1)):
            if p in floor and p not in seen:
                seen.add(p)
                work.append(p)
    assert seen == floor


def build(cli, src, out):
    subprocess.run([cli, "compile", str(src), "--format", "prg", "-o", str(out)], check=True)
    prg = out.read_bytes()
    assert len(prg) == 32768
    return prg


class Memory(bytearray):
    def __setitem__(self, key, val):
        if isinstance(key, int):
            assert key in (0x304, 0x305) or 0x1fc <= key <= 0x1ff, hex(key)
        super().__setitem__(key, val)


class Product:
    def __init__(self, prg):
        self.memory = Memory(bytes([0xa5]) * 65536)
        self.memory[0x8000:] = prg
        self.cpu = MPU(memory=self.memory, pc=0x8100)
        self.times = set()

    def at(self, x, y):
        # Only the caller-owned arguments and the CPU start state are injected.
        args = x.to_bytes(2, "little") + y.to_bytes(2, "little")
        self.memory[0x300:0x304] = args
        c = self.cpu
        c.pc, c.sp, c.a, c.x, c.y, c.p = 0x8100, 255, 0xa5, 0x5a, 0xff, 0x24
        start, low = c.processorCycles, 255
        while c.pc != 0x8103:
            c.step()
            low = min(low, c.sp)
            assert c.processorCycles - start < 2000, (x, y, hex(c.pc))
        assert low == 251 and c.sp == 255
        assert self.memory[0x300:0x304] == args
        self.times.add(c.processorCycles - start)
        return c.x


class Work(Ports):
    def __init__(self, image, source):
        self.writes = set()
        super().__init__(image, source)

    def __setitem__(self, key, value):
        if isinstance(key, int) and 0x240 <= key < 0x3f00:
            self.writes.add(key)
        super().__setitem__(key, value)


def main():
    cli, image, vtl = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), Path(sys.argv[3])
    expected = oracle(vtl.read_bytes())
    geometry(expected)
    terrain = (SAMPLE / "terrain.ugk").read_bytes()
    driver = (SAMPLE / "terrain-probe.ugk").read_bytes()
    with TemporaryDirectory() as d:
        temp = Path(d)
        prg = build(cli, SAMPLE / "terrain-probe.ugk", temp / "base.prg")
        # Independently execute the same compiler image, including its success
        # store, with the two known sources in the host contract's flat order.
        header, sep, body = driver.partition(b"\n")
        assert header == b'#@import "terrain.ugk"' and sep and terrain.endswith(b"\n")
        m = compile_image(image.read_bytes(), terrain + sep + body, 1, Work)
        assert bytes(m[0x8000:]) == prg
        end, entry, nmi = [int.from_bytes(m[i:i+2], "little") for i in (0x3f06,0x3f08,0x3f0a)]
        assert nmi == 0 and prg[0x100] == 0x20 and prg[entry-0x8000] == 0x20
        tile = int.from_bytes(prg[entry-0x8000+1:entry-0x8000+3], "little")
        assert int.from_bytes(prg[0x101:0x103], "little") == entry
        print(f"entry=${entry:04x}, tile=${tile:04x}, end=${end:04x}, "
              f"{end-0x8200} emitted B; compiler {image.stat().st_size} B, "
              f"{len(m.writes)} distinct shared-work bytes written")

        product = Product(prg)
        def check(x, y):
            want = int((x//16, y//16) in expected)
            got = product.at(x, y)
            assert got == want, (x, y, got, want)
            return got
        cells = {}
        for y in range(14):
            for x in range(46):
                # Pixel origins and all four corners exercise both sides of each seam.
                for dx, dy in ((0,0), (0,15), (15,0), (15,15), (8,8)):
                    cells[x,y] = check(x*16+dx, y*16+dy)
        geometry({p for p, b in cells.items() if b == 1})
        for x in (0,16,255,256,511,512,735,736,737,4096+16,65535):
            for y in (0,15,16,31,79,80,175,176,222,223,224,225,256+16,65535):
                check(x, y)
        print(f"base 644 cells × 5 pixels + 154 edge points; cycles {min(product.times)}..{max(product.times)}")

        (temp / "terrain-probe.ugk").write_bytes(driver)
        def variant(data):
            (temp / "terrain.ugk").write_bytes(data)
            return Product(build(cli, temp / "terrain-probe.ugk", temp / "variant.prg"))
        def edit(src, row, col, old, new):
            at = src.index(f'rom row{row:02} = "'.encode()) + len('rom row00 = "') + col
            assert src[at:at+1] == old
            return src[:at] + new + src[at+1:]
        changed = variant(edit(terrain, 4, 2, b"0", b"1"))
        diffs = set()
        for x, y in cells:
            b = changed.at(x*16+8, y*16+8)
            assert b == int((x,y) in expected or (x,y) == (2,4))
            if b != cells[x,y]:
                diffs.add((x,y))
        assert diffs == {(2,4)}

        # Compile actual faulty sources: high-byte aliasing maps the out-of-world
        # point onto a known interior floor; a closed seam kills a real passage.
        for old, new, x, y, wrong in (
            (b"world_x >= 736", b"world_x == 736", 4112, 16, 1),
            (b"world_y >= 224", b"world_y == 224", 16, 272, 1),
        ):
            assert terrain.count(old) == 1
            assert variant(terrain.replace(old, new)).at(x, y) == wrong != check(x, y)
        assert variant(edit(terrain, 5, 30, b"1", b"0")).at(30*16, 5*16) == 0 != check(30*16, 5*16)
        print("single edit: 1 changed, 643 preserved; 3 wrong sources distinguished")


if __name__ == "__main__":
    main()
