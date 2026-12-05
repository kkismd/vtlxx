#!/usr/bin/env python3
"""Compare complete raw product links at two Git revisions (issue #807)."""
import argparse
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

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("baseline", help="baseline Git revision")
parser.add_argument("comparison", help="comparison Git revision")
args = parser.parse_args()

with tempfile.TemporaryDirectory(prefix="vtlxx-807-") as temp:
    out = Path(temp)
    for version, ref in (("baseline", args.baseline), ("comparison", args.comparison)):
        sha = subprocess.check_output(
            ["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], cwd=repo, text=True
        ).strip()
        objects = []
        for index, name in enumerate(sources):
            source = out / f"{version}-{index}.s"
            source.write_bytes(subprocess.check_output(
                ["git", "show", f"{sha}:crates/vtlxx/6502/{name}"], cwd=repo
            ))
            obj = out / f"{version}-{index}.o"
            assembler_args = ["ca65", "-g", "-D", "VTLXX_RAW"]
            if index == 12:
                assembler_args += ["-D", "SIM65_ENTROPY_UNAVAILABLE"]
            subprocess.run(assembler_args + [str(source), "-o", str(obj)], check=True)
            objects.append(str(obj))
        config = out / f"{version}.cfg"
        config.write_bytes(subprocess.check_output(
            ["git", "show", f"{sha}:crates/vtlxx/6502/target/mos6502.cfg"], cwd=repo
        ))
        image, mapfile = (out / f"{version}.{suffix}" for suffix in ("bin", "map"))
        subprocess.run([
            "ld65", "-C", str(config), "-D", "VTLXX_LOAD=0x0200",
            "-D", "VTLXX_SERVICE=0xffef", "-o", str(image), "-m", str(mapfile),
            *objects,
        ], check=True)
        print(f"{version}: {sha}")
        print(mapfile.read_text().split("Segment list:")[1].split("Exports list")[0])
