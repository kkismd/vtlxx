"""Build candidate C with the formal NES CLI, then observe it from RESET."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from terrain import tile_source

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parents[2] / "crates/vtlxx/tests"
sys.path.insert(0, str(FIXTURES / "common"))
from nes_runner import run

MARKER = "VTLXX_MAZE_NES_COMPLETE"


def capture_link(out):
    # Decorate the CLI's exact ld65 invocation with a map; keep its original
    # labels and binary. The wrapper does not change the link inputs.
    real = shutil.which("ld65")
    if real is None:
        raise RuntimeError("ld65 must be on PATH")
    wrappers = out / "bin"
    wrappers.mkdir()
    linker = wrappers / "ld65"
    linker.write_text(
        "#!/usr/bin/env python3\n"
        "from pathlib import Path\n"
        "import shutil, subprocess, sys\n"
        "args = sys.argv[1:]\n"
        f"directory = Path({str(out)!r})\n"
        f"status = subprocess.call([{real!r}, *args, '-m', str(directory/'cross.map')])\n"
        "if status == 0:\n"
        "    for flag, name in (('-Ln', 'cross.lbl'), ('-o', 'cross.bin')):\n"
        "        shutil.copyfile(args[args.index(flag)+1], directory/name)\n"
        "sys.exit(status)\n"
    )
    linker.chmod(0o755)
    return dict(os.environ, PATH=str(wrappers) + os.pathsep + os.environ["PATH"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path, help="Cargo-built vtlxx6502")
    parser.add_argument("output", type=Path, help="new output directory")
    args = parser.parse_args()
    out = args.output.resolve()
    agent = Path(os.environ["MESEN_AGENT"]).resolve()
    out.mkdir()
    source = out / "terrain-C.vtl"
    source.write_text(tile_source("C") + "\n" + (HERE / "nes_observe.vtl").read_text())
    rom = out / "terrain-C.nes"
    chr_path = FIXTURES / "fixtures/nes/formal.chr"
    subprocess.run([args.cli.resolve(), source, "--target", "nes-nrom",
                    "--chr", chr_path, "--mirroring", "horizontal", "-o", rom],
                   check=True, env=capture_link(out))

    labels = {
        name: int(address, 16)
        for address, name in re.findall(r"^al (\w+) \.(\S+)$", (out / "cross.lbl").read_text(), re.M)
    }
    seg = (out / "cross.map").read_text().split("Segment list:")[1].split("Exports list")[0].strip()
    ram_begin, ram_end = 0x0610, 0x0612
    bss = re.search(r"^TARGET_BSS\s+(\w+)\s+(\w+)", seg, re.M)
    assert bss is not None, "missing TARGET_BSS in actual CLI link map"
    bss_begin, bss_end = (int(v, 16) for v in bss.groups())
    # Main owns only these bytes. NES RAM ends at $07ff; $0000..$02ff
    # is reserved (ZP/CPU stack/OAM), and host RAM begins at $0800.
    assert 0x0300 <= bss_begin <= bss_end < ram_begin <= ram_end < 0x0800
    image = rom.read_bytes()
    assert len(image) == 40976 and image[:8] == b"NES\x1a\x02\x01\x00\x00"
    assert image[16 + 32768:] == chr_path.read_bytes()

    def offset(addr):
        assert 0x8000 <= addr <= 0xffff
        return 16 + addr - 0x8000

    def word(addr):
        index = offset(addr)
        return int.from_bytes(image[index:index+2], "little")

    nmi, reset, irq = (word(addr) for addr in (0xfffa, 0xfffc, 0xfffe))
    assert (nmi, reset, irq) == tuple(
        labels[name] for name in ("nes_nmi_unregistered", "nes_reset", "nes_irq")
    )
    assert image[offset(nmi)] == 0x40  # RTI-only unregistered vector
    operand = labels["nes_driver_operand"]
    assert image[offset(operand - 1)] == 0x20
    driver = word(operand)
    assert 0x9ffa <= driver < 0xfffa
    halt = labels["halt"]

    # Match actual ROM runtime against the CLI link, accounting for the
    # packaged driver operand patch (no registered NMI).
    t_code = re.search(r"^TARGET_CODE\s+(\w+)\s+(\w+)", seg, re.M)
    t_ro = re.search(r"^TARGET_RODATA\s+(\w+)\s+(\w+)", seg, re.M)
    assert t_code is not None and t_ro is not None
    begin, end = int(t_code[1], 16), int(t_ro[2], 16)
    assert begin == 0x8000 and int(t_code[2], 16) + 1 == int(t_ro[1], 16)
    runtime = bytearray((out / "cross.bin").read_bytes()[-(end-begin+1):])
    runtime[operand-begin:operand-begin+2] = driver.to_bytes(2, "little")
    assert runtime == image[offset(begin):offset(end)+1], "CLI-linked target is not ROM runtime"

    script = (HERE / "nes_check.lua").read_text()
    for name, address in (("RESET", reset), ("DRIVER", driver), ("NMI", nmi), ("HALT", halt)):
        script = script.replace(name + "_ADDRESS", str(address))
    lua = out / "check.lua"
    lua.write_text(script)
    logs = run(agent, rom, lua, 12, marker=MARKER, timeout=30)
    shutil.copyfile(logs / "stdout.jsonl", out / "stdout.jsonl")
    events = [json.loads(line) for line in (out / "stdout.jsonl").read_text().splitlines()]
    print(f"ROM SHA-256: {hashlib.sha256(image).hexdigest()}")
    print(f"vectors NMI=0x{nmi:04X} RESET=0x{reset:04X} IRQ=0x{irq:04X}; driver operand 0x{operand:04X} -> 0x{driver:04X}")
    print(seg)
    print(next(e["text"] for e in events if e["event"] == "lua_log"))
    print(f"map, labels, ROM, source, Lua and emulator logs: {out}")


if __name__ == "__main__":
    main()
