#!/usr/bin/env python3
"""Reproduce the three uninstrumented raw-product links for issue #708.

Run from the repository root with a new output directory, e.g.:
    python3 docs/research/byte-direct-frontend/product_sizes.py /tmp/vtlxx-708-sizes

The output includes sources, objects, images, maps and labels.  The working
tree is measured as-is, including uncommitted changes; its status and diff are
saved alongside the measurements so that it is not mistaken for a git SHA.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
CRATE = pathlib.Path("crates/vtlxx")
BASE = "68615c3ff7c13682e50ddd061ad1aa953ebe70c2"
EMITTER = "b1b42c0e3f59eb12c9cefd1f7beb09ff78bfbd7b"
SOURCES = [
    "6502/target/sim65_cli.s", "6502/frontend/basic.s", "6502/frontend/source.s",
    "6502/compiler/session.s", "6502/compiler/arena.s", "6502/compiler/emitter.s",
    "6502/compiler/owner.s", "6502/compiler/binding.s", "6502/target/zp_layout.s",
    "6502/runtime/state.s", "6502/runtime/primitives.s", "6502/runtime/arithmetic.s",
    "6502/target/mos6502_adapter.s",
]
CONFIG = "6502/target/mos6502.cfg"


def command(args):
    result = subprocess.run(args, cwd=ROOT, capture_output=True)
    if result.returncode:
        sys.stderr.buffer.write(result.stderr)
        raise subprocess.CalledProcessError(result.returncode, args)
    return result.stdout


def read_source(path, revision):
    if revision is None:
        return (ROOT / path).read_bytes()
    return command(["git", "show", f"{revision}:{path}"])


def build(output, revision):
    output.mkdir()
    objects = []
    for index, source in enumerate(SOURCES):
        inp = output / f"{index:02d}.s"
        obj = output / f"{index:02d}.o"
        inp.write_bytes(read_source(CRATE / source, revision))
        args = ["ca65", "-D", "VTLXX_RAW"]
        if source.endswith("mos6502_adapter.s"):
            args += ["-D", "SIM65_ENTROPY_UNAVAILABLE"]
        command(args + [str(inp), "-o", str(obj)])
        objects.append(str(obj))
    cfg = output / "raw.cfg"
    cfg.write_bytes(read_source(CRATE / CONFIG, revision))
    command(["ld65", "-C", str(cfg), "-D", "VTLXX_LOAD=0x0200", "-D",
             "VTLXX_SERVICE=0xffef", "-o", str(output / "raw.bin"),
             "-m", str(output / "raw.map"), "-Ln", str(output / "raw.lbl")]
            + objects)
    maptext = (output / "raw.map").read_text()
    segments = maptext.split("Segment list:")[1].split("Exports list")[0]
    print(f"\n{output.name}: {revision or 'working tree'}")
    print(segments.strip())
    modules = maptext.split("Modules list:")[1].split("Segment list:")[0]
    print("\nObject contributions (source paths are in sources.txt):")
    print(modules.strip())
    # Same segment-overlap check as tests/common/free_memory.rs.  This checks
    # this link only; target-reserved addresses must also be checked separately.
    found = False
    for line in segments.splitlines():
        match = re.match(r"^\s*\S+\s+([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s+", line)
        if match:
            found = True
            first, last = (int(value, 16) for value in match.groups())
            if first <= 0xF003 and last >= 0xF000:
                raise RuntimeError(f"$F000..$F003 overlaps a linked segment: {line}")
    if not found:
        raise RuntimeError("no segments found in link map")
    print("$F000..$F003: no linked segment overlap (target reservations separate)")


def main():
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} NEW_OUTPUT_DIRECTORY")
    output = pathlib.Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=False)
    versions = []
    for tool in ("ca65", "ld65"):
        result = subprocess.run([tool, "--version"], check=True, capture_output=True, text=True)
        versions.append((result.stdout + result.stderr).strip())
    metadata = "\n".join(versions) + "\nHEAD " + command(
        ["git", "rev-parse", "HEAD"]).decode().strip() + "\n"
    metadata += command(["git", "status", "--short"]).decode()
    (output / "metadata.txt").write_text(metadata)
    (output / "working-tree.diff").write_bytes(command(["git", "diff", "HEAD", "--binary"]))
    (output / "sources.txt").write_text("\n".join(SOURCES) + "\n")
    print(metadata, end="")
    for name, revision in (("baseline", BASE), ("emitter", EMITTER), ("experiment", None)):
        build(output / name, revision)


if __name__ == "__main__":
    main()
