#!/usr/bin/env python3
"""Link the raw product at the issue baseline and current checkout for audit."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[3]
repo = root.parents[1]
sources = [
    "target/sim65_cli.s", "frontend/basic.s", "frontend/source.s",
    "compiler/session.s", "compiler/arena.s", "compiler/emitter.s",
    "compiler/owner.s", "compiler/binding.s", "target/zp_layout.s",
    "runtime/state.s", "runtime/primitives.s", "runtime/arithmetic.s",
    "target/mos6502_adapter.s",
]
with tempfile.TemporaryDirectory(prefix="vtlxx-751-") as temp:
    out = Path(temp)
    old = out / "baseline.s"
    old.write_bytes(subprocess.check_output([
        "git", "-C", str(repo), "show",
        "5310f73e751e9284fd791536714e43c15ee86fcb:crates/vtlxx/6502/compiler/emitter.s",
    ]))
    for version in ("baseline", "current"):
        objects = []
        for index, name in enumerate(sources):
            source = old if version == "baseline" and index == 5 else root / "6502" / name
            obj = out / f"{version}-{index}.o"
            args = ["ca65", "-g", "-D", "VTLXX_RAW"]
            if index == 12:
                args += ["-D", "SIM65_ENTROPY_UNAVAILABLE"]
            subprocess.run(args + [str(source), "-o", str(obj)], check=True)
            objects.append(str(obj))
        image, mapfile, labels = (out / f"{version}.{suffix}" for suffix in ("bin", "map", "lbl"))
        subprocess.run([
            "ld65", "-C", str(root / "6502/target/mos6502.cfg"),
            "-D", "VTLXX_LOAD=0x0200", "-D", "VTLXX_SERVICE=0xffef",
            "-o", str(image), "-m", str(mapfile), "-Ln", str(labels), *objects,
        ], check=True)
        disassembly = out / f"{version}.dis"
        subprocess.run(["da65", "--start-addr", "0x0200", str(image), "-o", str(disassembly)], check=True)
        print(version)
        print(mapfile.read_text().split("Segment list:")[1].split("Exports list")[0])
        if version == "current":
            for line in labels.read_text().splitlines():
                if any(name in line for name in (".cc_byte_wait", ".cc_reserve", ".cc_write_byte_raw", ".owner_require_active", ".session_backend_error")):
                    print(line)
            print("Linked disassembly (inspect cc_byte_wait and callees):")
            print(disassembly.read_text())
