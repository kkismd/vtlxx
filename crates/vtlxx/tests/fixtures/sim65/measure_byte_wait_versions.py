#!/usr/bin/env python3
"""Link complete compiler versions for issue #752 resource and stack audit.

Usage: python3 crates/vtlxx/tests/fixtures/sim65/measure_byte_wait_versions.py /tmp/vtlxx-752-map
Requires ca65, ld65 and da65. The output directory retains maps, labels and
linked disassemblies. The current version reads the working tree, including
uncommitted changes; baseline and backend read every source from git objects.
"""
from pathlib import Path
import subprocess
import sys

crate = Path(__file__).resolve().parents[3]
repo = crate.parents[1]
sources = [
    "target/sim65_cli.s", "frontend/basic.s", "frontend/source.s",
    "compiler/session.s", "compiler/arena.s", "compiler/emitter.s",
    "compiler/owner.s", "compiler/binding.s", "target/zp_layout.s",
    "runtime/state.s", "runtime/primitives.s", "runtime/arithmetic.s",
    "target/mos6502_adapter.s",
]
versions = {
    "main": "5310f73e751e9284fd791536714e43c15ee86fcb",
    "backend": "1e2b0a14256748ca45fb6be096ed6c128995c328",
    "integrated": None,
}
if len(sys.argv) != 2:
    raise SystemExit(__doc__)
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)


def materialize(version, path):
    destination = out / version / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    revision = versions[version]
    if revision is None:
        content = (crate / path).read_bytes()
    else:
        content = subprocess.check_output([
            "git", "-C", str(repo), "show", f"{revision}:crates/vtlxx/{path}",
        ])
    destination.write_bytes(content)
    return destination


for version, revision in versions.items():
    objects = []
    for index, name in enumerate(sources):
        source = materialize(version, f"6502/{name}")
        obj = out / version / f"{index}.o"
        args = ["ca65", "-g", "-D", "VTLXX_RAW"]
        if index == 12:
            args += ["-D", "SIM65_ENTROPY_UNAVAILABLE"]
        subprocess.run(args + [str(source), "-o", str(obj)], check=True)
        objects.append(str(obj))
    cfg = materialize(version, "6502/target/mos6502.cfg")
    directory = out / version
    image, mapfile, labels = (directory / f"product.{suffix}" for suffix in ("bin", "map", "lbl"))
    subprocess.run([
        "ld65", "-C", str(cfg), "-D", "VTLXX_LOAD=0x0200",
        "-D", "VTLXX_SERVICE=0xffef", "-o", str(image), "-m", str(mapfile),
        "-Ln", str(labels), *objects,
    ], check=True)
    subprocess.run(["da65", "--start-addr", "0x0200", str(image), "-o", str(directory / "product.dis")], check=True)
    print(f"{version}: {revision or 'working tree (inspect git diff)'}")
    print(mapfile.read_text().split("Segment list:")[1].split("Exports list")[0])
