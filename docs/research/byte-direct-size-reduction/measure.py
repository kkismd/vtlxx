#!/usr/bin/env python3
"""Compare issue 719 with its parent and apply the same change to baseline main."""
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "byte-direct-frontend"))
import cycles
import product_sizes as sizes

PARENT = "9f637bdf15fc3eba1158407288b435428e3d2339"
MAIN = sizes.BASE
original = sizes.read_source


def source(path, revision):
    if revision != "main-patched":
        return original(path, revision)
    data = original(path, MAIN)
    if str(path).endswith("6502/frontend/basic.s"):
        old = original(path, PARENT).decode()
        new = original(path, None).decode()
        start = "; Whitespace, newline, comment, or frame end terminates one statement."
        end = "; Required source block, compiled inline into the current owner."
        before = old[old.index(start):old.index(end)]
        after_start = new.index("; Check the byte after a consumed delimiter")
        after = new[after_start:new.index(end)]
        text = data.decode()
        assert text.count(before) == 1
        data = text.replace(before, after).encode()
    return data


def main():
    output = pathlib.Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=False)
    sizes.read_source = source
    for name, revision in [("parent", PARENT), ("candidate", None),
                           ("main", MAIN), ("main-patched", "main-patched")]:
        cycles.instrument(output / name, revision)
    project = output / "runner"
    (project / "src").mkdir(parents=True)
    (project / "Cargo.toml").write_text('[package]\nname="byte-direct-cycles"\nversion="0.1.0"\nedition="2021"\n[dependencies]\nmos6502="=0.10.1"\n')
    (project / "src/main.rs").write_bytes((HERE.parent / "byte-direct-frontend/cycles.rs").read_bytes())
    cycles.run(["cargo", "build", "--offline", "--manifest-path", project / "Cargo.toml"])
    for name, source_text in [("16", "&=p [ A=A+1&255 ] A=250 p=() ?=A"),
                              ("8", "&=p8 [ A=AL+1 ] A=250 p=() ?=A")]:
        fixture = output / (name + ".vtl")
        fixture.write_text(source_text)
        for build in (["parent", "candidate", "main", "main-patched"] if name == "16" else ["parent", "candidate"]):
            print(f"{build}: {name}", flush=True)
            raw = output / build
            cycles.run([project / "target/debug/byte-direct-cycles", raw / "probe.bin", raw / "probe.lbl", fixture, "251"])


if __name__ == "__main__":
    main()
