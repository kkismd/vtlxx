#!/usr/bin/env python3
"""Measure separate phases with non-instruction labels in a temporary product link."""
import pathlib
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import product_sizes as sizes


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"expected exactly one marker insertion site: {old!r}")
    return source.replace(old, new)


def run(args):
    subprocess.run([str(arg) for arg in args], cwd=ROOT, check=True)


def instrument(raw, revision):
    sizes.build(raw, revision)
    basic = (raw / "01.s").read_text()
    basic = ".export probe_compiled, probe_runtime, probe_returned, probe_success\n" + basic
    basic = replace_once(basic, "lda #>(@returned-1)", "lda #>(probe_returned-1)")
    basic = replace_once(basic, "lda #<(@returned-1)", "lda #<(probe_returned-1)")
    basic = replace_once(basic, "    jsr rt_init\n", "probe_compiled = *\n    jsr rt_init\n")
    basic = replace_once(basic, "    jmp (entry)\n@returned:\n", "probe_runtime = *\n    jmp (entry)\n@returned:\nprobe_returned = *\n")
    basic = replace_once(basic, "@returned:\nprobe_returned = *\n    lda entry\n    ldx entry+1\n    clc\n    rts\n", "@returned:\nprobe_returned = *\n    lda entry\n    ldx entry+1\n    clc\nprobe_success = *\n    rts\n")
    (raw / "01.s").write_text(basic)
    run(["ca65", "-D", "VTLXX_RAW", raw / "01.s", "-o", raw / "01.o"])
    run(["ld65", "-C", raw / "raw.cfg", "-D", "VTLXX_LOAD=0x0200", "-D", "VTLXX_SERVICE=0xffef", "-o", raw / "probe.bin", "-m", raw / "probe.map", "-Ln", raw / "probe.lbl"] + [raw / f"{i:02d}.o" for i in range(len(sizes.SOURCES))])
    if (raw / "probe.bin").read_bytes() != (raw / "raw.bin").read_bytes():
        raise RuntimeError("label-only probe changed the product image")


def main():
    if len(sys.argv) != 2:
        raise SystemExit(f"usage: {sys.argv[0]} NEW_OUTPUT_DIRECTORY")
    output = pathlib.Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=False)
    instrument(output / "baseline", sizes.BASE)
    instrument(output / "experiment", None)
    project = output / "runner"
    (project / "src").mkdir(parents=True)
    (project / "Cargo.toml").write_text('[package]\nname="byte-direct-cycles"\nversion="0.1.0"\nedition="2021"\n[dependencies]\nmos6502="=0.10.1"\n')
    (project / "src/main.rs").write_bytes((HERE / "cycles.rs").read_bytes())
    fixtures = {
        "empty16": ("&=p [ ] p=()", ""),
        "empty8": ("&=p8 [ ] p=()", ""),
        "store16": ("&=p [ :=$F000,128 ] p=() ?=:($F000)", "128"),
        "store8": ("&=p8 [ :=$F000,128 ] p=() ?=:($F000)", "128"),
        "cell16": ("&=p [ A=255 ] p=() ?=A", "255"),
        "cell8": ("&=p8 [ A=255 ] p=() ?=A", "255"),
        "mask16": ("&=p [ A=A&255 ] A=32767 p=() ?=A", "255"),
        "mask8": ("&=p8 [ A=AL ] A=32767 p=() ?=A", "255"),
        "copy16": ("&=p [ :=$F001,:($F000) ] :=$F000,173 p=() ?=:($F001)", "173"),
        "copy8": ("&=p8 [ :=$F001,:($F000) ] :=$F000,173 p=() ?=:($F001)", "173"),
        "high16": ("&=p [ A=A&$FF00/256&255 ] A=-32768 p=() ?=A", "128"),
        "high8": ("&=p8 [ A=AH ] A=-32768 p=() ?=A", "128"),
        "wrap16": ("&=p [ A=A+1&255 ] A=255 p=() ?=A", "0"),
        "wrap8": ("&=p8 [ A=AL+1 ] A=255 p=() ?=A", "0"),
        "shadow16": ("&=p [ :=$F000,:($F000)&$FC|1 :=$F001,:($F000) ] :=$F000,172 p=() ?=:($F001)", "173"),
        "shadow8": ("&=p8 [ ~=:($F000)&$FC|1 :=$F000,~ :=$F001,~ ] :=$F000,172 p=() ?=:($F001)", "173"),
        "long16": ("&=p [ A=A+1+1+1+1+1+1+1+1&255 ] A=250 p=() ?=A", "2"),
        "long8": ("&=p8 [ A=AL+1+1+1+1+1+1+1+1 ] A=250 p=() ?=A", "2"),
        "repeat16": ("&=p [ A=A+1&255 ] A=250 p=() p=() p=() p=() ?=A", "254"),
        "repeat8": ("&=p8 [ A=AL+1 ] A=250 p=() p=() p=() p=() ?=A", "254"),
        "once16": ("&=p [ A=A+1&255 ] A=250 p=() ?=A", "251"),
        "once8": ("&=p8 [ A=AL+1 ] A=250 p=() ?=A", "251"),
    }
    run(["cargo", "build", "--offline", "--manifest-path", project / "Cargo.toml"])
    for name, (source, expected) in fixtures.items():
        fixture = output / (name + ".vtl")
        fixture.write_text(source)
        for build in ("baseline", "experiment"):
            if build == "baseline" and name.endswith("8"):
                continue
            raw = output / build
            print(f"{build}: {name}", flush=True)
            run([project / "target/debug/byte-direct-cycles", raw / "probe.bin", raw / "probe.lbl", fixture, expected])


if __name__ == "__main__":
    main()
