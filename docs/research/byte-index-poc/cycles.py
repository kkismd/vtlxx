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


