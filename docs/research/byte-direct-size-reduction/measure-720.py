#!/usr/bin/env python3
"""Compare issue 720's working tree with its parent product link."""
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "byte-direct-frontend"))
import cycles
import product_sizes as sizes

PARENT = "2df0226333ab0174c5650df01961e9895c8db6ce"


def main():
    output = pathlib.Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=False)
    for name, revision in [("parent", PARENT), ("candidate", None)]:
        cycles.instrument(output / name, revision)
    project = output / "runner"
    (project / "src").mkdir(parents=True)
    (project / "Cargo.toml").write_text('[package]\nname="byte-direct-cycles"\nversion="0.1.0"\nedition="2021"\n[dependencies]\nmos6502="=0.10.1"\n')
    (project / "src/main.rs").write_bytes((HERE.parent / "byte-direct-frontend/cycles.rs").read_bytes())
    cycles.run(["cargo", "build", "--offline", "--manifest-path", project / "Cargo.toml"])
    fixtures = {
        "16": ("&=p [ A=A+1&255 ] A=250 p=() ?=A", "251"),
        "8": ("&=p8 [ A=AL+1 ] A=250 p=() ?=A", "251"),
        "named": (".SRC:=$F000 .DST:=$F001 .VAL:=173 .END:=2 &=p8 [ :=.DST,:(.SRC) ] :=.SRC,.VAL #=.END ?=9 ^=.END p=() ?=:(.DST)", "173"),
    }
    for name, (source, expected) in fixtures.items():
        fixture = output / (name + ".vtl")
        fixture.write_text(source)
        for build in ("parent", "candidate"):
            print(f"{build}: {name}", flush=True)
            raw = output / build
            cycles.run([project / "target/debug/byte-direct-cycles", raw / "probe.bin", raw / "probe.lbl", fixture, expected])


if __name__ == "__main__":
    main()
