from pathlib import Path
import subprocess

base = Path(".tmp/issue-748/split")
out = Path(".tmp/issue-748/nrom128")
out.mkdir(parents=True, exist_ok=True)
cfg_text = (base / "split.cfg").read_text()
cfg_text = cfg_text.replace("size=$7FFA", "size=$3FFA")
cfg_text = cfg_text.replace("size=$6000", "size=$37FA")
cfg_text = cfg_text.replace("VECT: start=$FFFA", "VECT: start=$BFFA")
cfg = out / "nrom128.cfg"
cfg.write_text(cfg_text)

arena_src = (base / "3.s").read_text()
assert "cc_arena:     .res 24576" in arena_src
arena_src = arena_src.replace("cc_arena:     .res 24576", "cc_arena:     .res $37FA")
src = out / "arena_nrom128.s"
obj = out / "arena_nrom128.o"
src.write_text(arena_src)
subprocess.run(["ca65", "-D", "VTLXX_RAW", str(src), "-o", str(obj)], check=True)

objects = [base / "main.o"] + [base / f"{i}.o" for i in range(3)] + [obj]
objects += [base / f"{i}.o" for i in range(4, 11)]
objects += [base / "host_adapter.o", base / "target_stub.o", base / "vectors.o"]
image = out / "nrom128.bin"
subprocess.run([
    "ld65", "-C", str(cfg), "-D", "VTLXX_LOAD=0x0200", "-o", str(image),
    "-m", str(out / "nrom128.map"), "-Ln", str(out / "nrom128.lbl"), *map(str, objects),
], check=True)
print((out / "nrom128.map").read_text().split("Exports list by name:")[0])
full_objects = [base / "main.o"] + [base / f"{i}.o" for i in range(11)]
full_objects += [base / "host_adapter.o", base / "target_stub.o", base / "vectors.o"]
full = subprocess.run([
    "ld65", "-C", str(cfg), "-D", "VTLXX_LOAD=0x0200", "-o", str(out / "full-arena.bin"),
    *map(str, full_objects),
], capture_output=True, text=True)
assert full.returncode != 0 and "overflows memory area 'ARENA'" in full.stderr
print("full 24 KiB arena rejected by NROM-128 link:", full.stderr.strip())
