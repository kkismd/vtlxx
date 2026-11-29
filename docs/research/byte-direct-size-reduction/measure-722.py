#!/usr/bin/env python3
"""Compare issue 722's working tree with its parent product link."""
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "byte-direct-frontend"))
import cycles
import product_sizes as sizes

PARENT = "96bbbd66f35ae9c847e802c85a9a7977f31ead38"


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
        "nested": ("&=p [ %=1 [ *=0 [ A=9 ] ] ] p=() ?=7", "7"),
        "empty": ("&=p8 [ ] p=() ?=7", "7"),
        "multiple": ("&=p8 [ ~=:($F000) :=$F001,~ A=AL+1 ] :=$F000,42 p=() ?=:($F001)", "42"),
        "16": ("&=p [ A=A+1&255 ] A=250 p=() ?=A", "251"),
        "8": ("&=p8 [ A=AL+1 ] A=250 p=() ?=A", "251"),
        "named": (".SRC:=$F000 .DST:=$F001 .VAL:=173 .END:=2 &=p8 [ :=.DST,:(.SRC) ] :=.SRC,.VAL #=.END ?=9 ^=.END p=() ?=:(.DST)", "173"),
        "mixed": ("&=p8 [ ~=:($F000)+1 A=AH+2 B=3 ] :=$F000,40 A=1024 p=() ?=A ?=B", "63"),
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
