"""#1313: independently execute the real CLI's PRG; no compiler symbol/opcode tables."""
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys

from py65.devices.mpu6502 import MPU
from probe_compiler import compile_image

image, cli = Path(sys.argv[1]).read_bytes(), sys.argv[2]


class ObservedMemory(list):
    """Record target data accesses, not instruction fetches or hardware stack."""
    def __getitem__(self, addr):
        value = super().__getitem__(addr)
        if isinstance(addr, int) and 0 <= addr < 0x800 and not 0x100 <= addr < 0x200:
            self.trace.append(("R", addr, value))
        return value

    def __setitem__(self, addr, value):
        super().__setitem__(addr, value)
        if isinstance(addr, int) and 0 <= addr < 0x800 and not 0x100 <= addr < 0x200:
            self.trace.append(("W", addr, value))


def compile_prg(source):
    memory = compile_image(image, source.encode("ascii"), 1)
    with TemporaryDirectory() as tmp:
        src, out = Path(tmp)/"test.ugk", Path(tmp)/"result.prg"
        src.write_text(source)
        subprocess.run([cli, "compile", str(src), "--format", "prg", "-o", str(out)], check=True)
        product = out.read_bytes()
    assert len(product) == 32768 and product == bytes(memory[0x8000:])
    end = int.from_bytes(bytes(memory[0x3f06:0x3f08]), "little")
    return product, end


def run(product, x, y):
    ram = ObservedMemory([0x97] * 65536)
    ram.trace = []
    ram[0x8000:] = product
    # No RESET/RAM initialization assumption. Make X, Y, operands and adjacent
    # bytes differ; independent tests above cover compiler validity checks.
    for addr, value in [(0x300, 0x31), (0x3fe, 0xb3), (0x3ff, 0x54),
                        (0x4fe, 0x12), (2, 0x27), (255, 0xc4)]:
        ram[addr] = value
    ram.trace.clear()
    cpu = MPU(memory=ram, pc=0x8100)
    cpu.sp, cpu.a, cpu.x, cpu.y = 255, 0xe9, x, y
    cpu.p &= ~cpu.DECIMAL
    for _ in range(100):
        cpu.step()
        if cpu.pc == 0x8103:
            break
    assert (cpu.pc, cpu.sp) == (0x8103, 255)
    return ram.trace, (cpu.a, cpu.x, cpu.y), cpu.processorCycles


decl = "byte narrow[255];byte wide[256];zp byte z[254];oam o;const last=255;"
# Observe both ends of a cross-page array, 255-element array, OAM and ZP.
# A named index is looked up after the enclosing object's metadata was saved.
src = decl + ("proc main(clobber A,X,Y){X=0;Y=254;o[X]=narrow[X];"
              "o[1]=narrow[Y];Y=last;o[Y]=wide[Y];o[2]=wide[last];"
              "o[3]=z[X];X=253;o[4]=z[X];o[5]=wide[0];}entry main;")
prg, end = compile_prg(src)
rw = []
for read, write, v in [(0x300,0x200,0x31),(0x3fe,0x201,0xb3),
                       (0x4fe,0x2ff,0x12),(0x4fe,0x202,0x12),
                       (2,0x203,0x27),(255,0x204,0xc4),(0x3ff,0x205,0x54)]:
    rw.extend([("R",read,v),("W",write,v)])
trace, regs, cycles = run(prg, 0x53, 0x8c)
assert trace == rw and regs[1:] == (253,255)
print(f"Endpoint case: {end-0x8200} user B; {cycles} startup JSR through RTS cycles.")
# Deliberately choose the other index and drop the carry of the fixed address.
for old, new in [(bytes.fromhex("b9ff03"),bytes.fromhex("bdff03")),
                 (bytes.fromhex("adfe04"),bytes.fromhex("adfe03"))]:
    broken=bytearray(prg)
    pos = broken.index(old,0x200)
    broken[pos:pos+len(old)] = new
    assert run(broken,0x53,0x8c)[0] != rw

# Every bound is valid for the following OLD indexes; both recovered data values
# differ from the indexes and from each other. Direct same-index memory stores
# may modify A but not the address register before the actual store.
prg, end = compile_prg(decl + "proc p(clobber A,X,Y){X=wide[X];Y=wide[Y];o[X]=X;o[Y]=Y;}entry p;")
trace, regs, cycles = run(prg,255,0)
assert trace == [("R",0x4fe,0x12),("R",0x3ff,0x54),("W",0x212,0x12),("W",0x254,0x54)]
assert regs[1:] == (0x12,0x54)
print(f"Old-index case: {end-0x8200} user B; {cycles} startup JSR through RTS cycles.")
bad=bytearray(prg)
assert bad[0x200:0x204] == bytes.fromhex("bdff03aa")
bad[0x200:0x204] = bytes.fromhex("aabdff03")
assert run(bad,255,0)[0] != trace

# Compile the more deeply nested lookup: a named fixed index of the right operand
# in a condition plus locals that both lookups must skip. Measurements are peaks
# on these paths rather than assertions about all source programs.
compile_prg("const i=1;byte g[2];proc p(clobber A){byte a;byte b;"
            "if g[X]<g[i]{g[i]=g[Y]+g[i];}}entry p;")
