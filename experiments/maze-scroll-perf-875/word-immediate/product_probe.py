"""Check the actual raw, sim65 and NES bytes and count executed NMOS cycles.

The previous experiment's product dumper links the official binaries and
extracts the private procedure from each. Only its *input source* changes.
No marker ROMs are executed. The benchmark excludes the outer RTS.
"""
import argparse
import importlib.util
import json
from pathlib import Path

from py65.devices.mpu6502 import MPU

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "products_1200", HERE.parent / "word-arithmetic/product_probe.py")
previous = importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)
CELL_BODY = previous.BODY
IMM_BODY = "&=p [ Z=A+255 A=Z--32768 ]"


def immediate(labels, arena, load, image, baseline):
    reg, entry = labels["rt_regs"], labels["cc_arena"]

    def call(name):
        return bytes([0x20]) + labels[name].to_bytes(2, "little")

    def template(sub, left, n, dest):
        lo, hi = n & 255, n >> 8 & 255
        left, destbyte = reg + 2 * left, reg + 2 * dest
        if baseline:
            return (bytes([0xa5, left, 0xa6, left+1]) + call("rt_push")
                    + bytes([0xa9, lo, 0xa2, hi]) + call("rt_push")
                    + call("rt_sub" if sub else "rt_add")
                    + bytes([0xa2, dest]) + call("rt_store_reg"))
        op = 0xe9 if sub else 0x69
        return bytes([0x38 if sub else 0x18, 0xa5, left, op, lo, 0x85, destbyte,
                      0xa5, left+1, op, hi, 0x85, destbyte+1])

    cases = [(False, 0, 255, 25), (True, 25, -32768, 0)]
    code = [template(*case) for case in cases]
    offset = arena.index(b"".join(code) + b"\x60")
    result = {}
    for (sub, left, n, dest), body in zip(cases, code):
        pc = entry+offset
        cycles = set()

        def run(value, corrupt=False):
            cpu = MPU(pc=pc)
            m = cpu.memory
            m[load:load+len(image)] = image
            m[entry:entry+len(arena)] = arena
            cells = [(0xa07e+257*i) & 65535 for i in range(26)]
            cells[left] = value
            for i, v in enumerate(cells):
                addr = reg+2*i
                m[addr:addr+2] = [v & 255, v >> 8]
            # Only disposable instruction bytes: CLC after the low store.
            test = body[:7] + b"\x18" + body[7:] if corrupt else body
            m[pc:pc+len(test)] = test
            end = pc+len(test)
            for _ in range(1024):
                if cpu.pc == end:
                    break
                cpu.step()
            assert cpu.pc == end and cpu.sp == 255 and m[labels["rt_depth"]] == 0
            actual = [m[reg+2*i]+256*m[reg+2*i+1] for i in range(26)]
            cells[dest] = (value-n if sub else value+n) & 65535
            return actual, cells, cpu.processorCycles

        for value in (0, 1, 255, 256, 0x7fff, 0x8000, 65535):
            actual, expected, t = run(value)
            assert actual == expected, (sub, value, actual, expected)
            cycles.add(t)
        assert len(body) == (22 if baseline else 13)
        assert cycles == {261 if baseline else 18}, cycles
        row = {"code": body.hex(), "cycles": cycles.pop()}
        if not baseline:
            # 1+255 carries; 1-(-32768) has no low borrow.
            actual, expected, _ = run(1, True)
            assert actual[dest] != expected[dest]
            row["corrupt_high_actual_expected"] = [actual[dest], expected[dest]]
        result["sub" if sub else "add"] = row
        offset += len(body)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("old_cli", "new_cli", "old_resources", "new_resources", "play", "output"):
        p.add_argument(key, type=Path)
    old, new, rb, rn, play, out = [v.resolve() for v in vars(p.parse_args()).values()]
    out.mkdir()
    rows = {}
    for version, cli, res in (("baseline", old, rb), ("candidate", new, rn)):
        products = {}
        for kind, src in (("immediate", IMM_BODY), ("cell_cell", CELL_BODY)):
            previous.BODY = src
            for name, labels, arena, load, image in previous.products(
                    cli, res, play, out/(version+"-"+kind)):
                if kind == "immediate":
                    row = immediate(labels, arena, load, image, version == "baseline")
                else:
                    row = previous.evaluate(name, labels, arena, load, image, False)
                    assert all(row[k]["cycles"] == [20] and len(bytes.fromhex(
                        row[k]["code"])) == 13 for k in ("add", "sub"))
                products.setdefault(name, {})[kind] = row
        assert set(products) == {"raw", "sim6502", "nes"}
        rows[version] = products
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
