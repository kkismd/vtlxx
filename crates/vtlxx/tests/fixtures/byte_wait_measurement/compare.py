#!/usr/bin/env python3
"""Assemble and run independent wait templates in a small NMOS instruction model.

These are comparison fixtures, not emitted compiler code or a physical bus model.
Requires ca65 and ld65. Run: python3 crates/vtlxx/tests/fixtures/byte_wait_measurement/compare.py
"""
from pathlib import Path
import subprocess
import tempfile

VARIANTS = {
    "raw": ("lda $a000\n tax\n and #$40", "txa\n sta $20"),
    "masked": ("lda $a000\n and #$40", "sta $20"),
    "bit-invalid": ("bit $a000", ""),
}


def run(name, address):
    read, save = VARIANTS[name]
    clear, set_ = ("bvs", "bvc") if name == "bit-invalid" else ("bne", "beq")
    source = f'''.setcpu "6502"
.segment "CODE"
clear: {read}
 {clear} clear
 {'txa' if name == 'raw' else ''}
set: {read}
 {set_} set
 {save}
 lda #42
 sta $22
 lda #0
 sta $23
 lda #1
 sta $a002
 lda #2
 sta $a002
 rts
'''
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "x.s").write_text(source)
        (path / "x.cfg").write_text(f'MEMORY {{ ROM: start=${address:04x}, size=$0100, file=%O; }}\nSEGMENTS {{ CODE: load=ROM, type=ro; }}\n')
        subprocess.run(["ca65", str(path / "x.s"), "-o", str(path / "x.o")], check=True)
        subprocess.run(["ld65", "-C", str(path / "x.cfg"), str(path / "x.o"), "-o", str(path / "x.bin")], check=True)
        code = (path / "x.bin").read_bytes()
    memory = bytearray(65536)
    memory[address:address + len(code)] = code
    memory[0x20] = 0x55
    pc = address
    a = x = 0
    z = v = False
    cycles = 6  # JSR
    accesses = []
    times = []
    samples = iter([0xc0, 0x80, 0x80, 0xc0])
    while True:
        op = memory[pc]
        if op in (0xad, 0x2c):
            target = memory[pc + 1] | memory[pc + 2] << 8
            assert target == 0xa000
            value = next(samples)
            accesses.append(("R", target, value))
            times.append(cycles + 4)
            if op == 0xad:
                a = value
                z = a == 0
            else:
                z = (a & value) == 0
                v = bool(value & 0x40)
            pc += 3
            cycles += 4
        elif op == 0xaa:
            x = a
            z = x == 0
            pc += 1
            cycles += 2
        elif op == 0x8a:
            a = x
            z = a == 0
            pc += 1
            cycles += 2
        elif op == 0x29:
            a &= memory[pc + 1]
            z = a == 0
            pc += 2
            cycles += 2
        elif op == 0xa9:
            a = memory[pc + 1]
            z = a == 0
            pc += 2
            cycles += 2
        elif op == 0x85:
            memory[memory[pc + 1]] = a
            pc += 2
            cycles += 3
        elif op == 0x8d:
            target = memory[pc + 1] | memory[pc + 2] << 8
            accesses.append(("W", target, a))
            times.append(cycles + 4)
            pc += 3
            cycles += 4
        elif op in (0xd0, 0xf0, 0x70, 0x50):
            taken = {0xd0: not z, 0xf0: z, 0x70: v, 0x50: not v}[op]
            delta = memory[pc + 1]
            delta = delta if delta < 128 else delta - 256
            following = pc + 2
            target = following + delta
            cycles += 2 + (1 + (following >> 8 != target >> 8) if taken else 0)
            pc = target if taken else following
        elif op == 0x60:
            cycles += 6
            break
        else:
            raise AssertionError((hex(pc), hex(op)))
    assert accesses == [("R", 0xa000, value) for value in (0xc0, 0x80, 0x80, 0xc0)] + [("W", 0xa002, 1), ("W", 0xa002, 2)]
    assert memory[0x20] == {"raw": 0xc0, "masked": 0x40, "bit-invalid": 0x55}[name]
    assert memory[0x22:0x24] == bytes([42, 0])
    assert len(code) == {"raw": 39, "masked": 35, "bit-invalid": 29}[name]
    assert cycles == {"raw": 83, "masked": 71, "bit-invalid": 60}[name] + (address == 0x80fc)
    if name == "raw":
        assert [b-a for a, b in zip(times[:3], times[1:4])] == [11 + (address == 0x80fc), 12, 11]
        assert [t-times[3] for t in times[4:]] == [27, 33]
    print(f'{name} origin=${address:04x} asm_source={len(source.encode())} bytes={len(code)} cycles_jsr_rts={cycles} reads={times[:4]} intervals={[b-a for a,b in zip(times[:4], times[1:4])]} final_read_to_writes={[t-times[3] for t in times[4:]]} snapshot=${memory[0x20]:02x} cell=42 accesses={accesses}')


for name in VARIANTS:
    for address in (0x8000, 0x80fc):
        run(name, address)
