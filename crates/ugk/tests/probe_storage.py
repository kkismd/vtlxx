"""#1312: run the compiler and the real CLI independently; no test-only language ops."""
from pathlib import Path
import subprocess
import sys
import tempfile
from py65.devices.mpu6502 import MPU
from probe_compiler import compile_image

image, cli = Path(sys.argv[1]).read_bytes(), sys.argv[2]


def compile_both(source):
    memory = compile_image(image, source.encode(), 1)
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp)/"s", Path(tmp)/"p"
        src.write_text(source)
        subprocess.run([cli, "compile", str(src), "--format", "prg", "-o", str(out)], check=True)
        assert out.read_bytes() == bytes(memory[0x8000:])
    return memory


# Inspect completed records, including arrays not legal as execution operands.
# $03ff is an odd, page-straddling scalar. Later symbols witness each extent.
m = compile_both("byte pad[255];word unaligned;byte a;word w[256];byte b[1];"
                 "word v[1];byte endbyte;oam sprites;zp word z[127];proc p(){}entry p;")
rec = 0x240
for name, kind, base, count in [
    ("pad",0x70,0x300,255), ("unaligned",0xa4,0x3ff,None),
    ("a",0xa3,0x401,None), ("w",0x71,0x402,256), ("b",0x70,0x602,1),
    ("v",0x71,0x603,1), ("endbyte",0xa3,0x605,None), ("sprites",0x72,0x200,256),
    ("z",0x71,2,127),
]:
    assert m[rec:rec+4] == [len(name),kind,base & 255,base >> 8]
    rec += 4
    assert bytes(m[rec:rec+len(name)]) == name.encode()
    rec += len(name)
    if count is not None:
        assert m[rec:rec+2] == list(count.to_bytes(2,"little"))
        rec += 2

source = ("zp byte n; byte snapshot;proc inner(in X;out X){zp byte n;"
          "n++;X=n;}proc outer(clobber A,X){zp byte n;using X{n=inner(n);}snapshot=n;}"
          "proc main(clobber A,X){call outer;call outer;}entry main;")
m = compile_both(source)
code = bytes(m[0x8000:])

def run(prg):
    ram = [0x9d]*65536
    ram[0x8000:] = prg
    ram[2:5] = [0x4a,0x6e,0x91]
    cpu = MPU(memory=ram, pc=0x8100)
    cpu.sp = 255
    low = 255
    for _ in range(100):
        cpu.step()
        low = min(low,cpu.sp)
        if cpu.pc == 0x8103:
            break
    assert (cpu.pc,cpu.sp) == (0x8103,255)
    assert all(ram[i]==0x9d for i in list(range(2))+list(range(5,0x1fa))+list(range(0x200,0x300)))
    return ram[2:5]+[ram[0x300],low]

assert run(code) == [0x4a,0x70,0x70,0x70,249]
# Shift the destination of the post-call write to the callee's slot or global.
offset = code.index(bytes.fromhex("2000828604"),0x200)+4
for wrong in (2,3):
    bad = bytearray(code)
    bad[offset]=wrong
    assert run(bad) != run(code)
print("Storage: nonzero globals/static locals, two nested calls, two wrong bindings rejected.")
# Maximal lookup chain in this subset: a right byte operand skips local records.
compile_both("byte g;proc p(clobber A){byte aa;byte bb;bb=aa+bb;}entry p;")
