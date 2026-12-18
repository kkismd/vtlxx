"""Build #915 and optionally run its exact ROM with the existing Mesen runner."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TARGET = ROOT / "crates/vtlxx/6502"
RUNNER = ROOT / "crates/vtlxx/tests/common/nes_runner.py"
SOURCES = [
    TARGET / name for name in ("target/zp_layout.s", "target/nes_startup.s",
    "target/nes_interrupt.s", "target/nes_adapter.s", "runtime/state.s",
    "runtime/primitives.s", "runtime/arithmetic.s")
] + [HERE / "fixture.s", HERE / "continuation.s"]


def build(out, case):
    out.mkdir(parents=True, exist_ok=True)
    objects = []
    sources = SOURCES[:-1] + [HERE / "control.s"] if case == 15 else SOURCES
    for src in sources:
        obj = out / (src.stem + ".o")
        subprocess.run(["ca65", "-g", "-l", str(obj.with_suffix(".lst")), "-D", f"CASE={case}", str(src),
                        "-o", str(obj)], check=True)
        objects.append(obj)
    rom = out / "coop-915.nes"
    label_file = out / "coop-915.lbl"
    map_file = out / "coop-915.map"
    subprocess.run(["ld65", "-C", TARGET / "target/nes.cfg", "-m", map_file,
                    "-Ln", label_file, "-o", rom, *objects], check=True)
    symbols = {}
    for line in label_file.read_text().splitlines():
        _, address, name = line.split()
        symbols[name.lstrip(".")] = int(address, 16)
    data = rom.read_bytes()

    def read(addr, length=1):
        assert 0x8000 <= addr <= 0x10000-length
        offset = addr-0x8000+16
        return data[offset:offset+length]

    def word(addr):
        return int.from_bytes(read(addr, 2), "little")

    assert len(data) == 40976
    assert data[:16] == b"NES\x1a\x02\x01" + bytes(10)
    assert data[16+32768:] == bytes(8192)
    nmi, reset, irq = (word(a) for a in (0xfffa, 0xfffc, 0xfffe))
    assert (nmi, reset, irq) == tuple(symbols[name] for name in
                                     ("nes_nmi_registered", "nes_reset", "nes_irq"))
    op_root, op_nmi = (symbols[name] for name in ("nes_driver_operand", "nes_nmi_operand"))
    assert read(op_root-1) == read(op_nmi-1) == b"\x20"
    assert word(op_root) == symbols["nes_driver"] and word(op_nmi) == symbols["nes_nmi_body"]
    rti = nmi + 13
    assert read(nmi, 6) == bytes.fromhex("488a48984820")
    assert read(op_nmi+2, 6) == bytes.fromhex("68a868aa6840")
    tick = symbols["tick"]
    marker = symbols["root_marker"]
    assert read(symbols["nes_nmi_body"], 4) == b"\xee" + tick.to_bytes(2, "little") + b"\x60"
    zp_start, zp_size, bss_start, bss_size = (symbols[name] for name in
        ("__ZEROPAGE_RUN__", "__ZEROPAGE_SIZE__", "__BSS_RUN__", "__BSS_SIZE__"))
    assert (zp_start, zp_size, bss_start) == (0, 100, 0x300)
    assert 0x300 <= symbols["rt_storage"] and symbols["rt_storage"]+512 <= tick
    assert bss_start <= tick == bss_start+bss_size-(6 if case == 15 else 17)
    assert marker == tick+1 and (case == 15 or symbols["reason"] == tick+8 <= 0x7ff)
    # Fixture is the last linked object: its two bytes follow all runtime BSS.
    values = dict(RESET=reset, INIT=symbols["rt_init"], DRIVER=word(op_root), NMI=nmi,
                  BODY=word(op_nmi), NMI_RTI=rti, ROOT_RTS=symbols["root_rts"],
                  ROOT_RETURN=op_root+2, HALT=symbols["halt"], TICK=tick, MARKER=marker)
    for name in ("coop_start", "coop_dispatch", "coop_next", "coop_done", "coop_wait",
                 "scheduler_sp", "task_sp", "stage", "entry0", "entry1", "inner0", "inner1",
                 "resume0", "resume1", "after_inner0", "after_inner1", "finish0", "finish1",
                 "restore_task", "root_continue", "rt_depth", "rt_stack", "pending", "received", "reason",
                 "slot_state","remaining","selected","last_tick","scheduler_update","sampled","updated","saw_a0", "saw_a1", "saw_storage0", "saw_storage1"):
        if name in symbols: values[name.upper()] = symbols[name]
    if case >= 14:
        for name in ("again0","battle","second0","landing","rt_push","rt_storage"):
            values[name.upper()] = symbols[name]
    if case == 14: values["APPEAR"] = symbols["appear"]
    if case == 15:
        for name in ("game","scene","due_g","due_s","idle","frame"): values[name.upper()] = symbols[name]
    observer = HERE / ("control.lua" if case == 15 else "workload.lua" if case == 14 else "scheduler.lua" if case >= 11 else "check.lua" if case == 0 else "clock.lua" if case == 10 else "check-fatal.lua")
    values["CASE"] = case
    lua = out / "check.lua"
    sys.dont_write_bytecode = True
    from measure_profile import script
    profiling = script(out, symbols, case) if case in (14,15) else ""
    lua.write_text("".join(f"local {name} = {address}\n" for name,address in values.items())
                   + profiling + observer.read_text())
    evidence = {
        "rom_sha256": hashlib.sha256(data).hexdigest(),
        "inputs": {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in sources + ([HERE / "workload.inc"] if case == 14 else []) + [TARGET / "target/nes.cfg", observer, Path(__file__), RUNNER] + ([HERE / "measure_profile.py", HERE / "profile.lua"] if case in (14,15) else [])},
        "artifacts": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in [map_file, label_file, lua, *(o.with_suffix(".lst") for o in objects)]},
        "vectors": dict(NMI=hex(nmi), RESET=hex(reset), IRQ=hex(irq)),
        "jsr_operands": dict(driver=[hex(op_root), hex(word(op_root))],
                             nmi_body=[hex(op_nmi), hex(word(op_nmi))]),
        "regions": dict(ZP=[hex(zp_start), hex(zp_start+zp_size-1)],
                        runtime_BSS=[hex(bss_start),hex(tick-1)],
                        fixture_BSS=[hex(tick),hex(bss_start+bss_size-1)]),
        "labels": {name: hex(addr) for name,addr in values.items()},
    }
    (out / "build.json").write_text(json.dumps(evidence, indent=2)+"\n")
    return rom, lua


def main():
    if len(sys.argv) not in (3, 4) or sys.argv[1] not in ("build", "run"):
        sys.exit("usage: python3 experiments/coop-task-868/rom.py build|run OUT [CASE=0..15]")
    out = Path(sys.argv[2]).resolve()
    case = int(sys.argv[3]) if len(sys.argv) == 4 else 0
    if not 0 <= case <= 15:
        sys.exit("CASE must be in 0..15")
    if sys.argv[1] == "run" and out.exists():
        sys.exit("run requires a fresh OUT")
    rom, lua = build(out, case)
    print((out / "build.json").read_text(), end="", flush=True)
    if sys.argv[1] == "run":
        agent = Path(os.environ["MESEN_AGENT"]).resolve()
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(RUNNER.parent))
        from nes_runner import run
        result = run(agent, rom, lua, 270 if case in (11,14,15) else 15, marker="VTLXX_COOP_917_COMPLETE")
        import shutil
        # Keep raw runner artifacts next to the ROM/map/listings from this run.
        destination = out / "mesen"
        shutil.copytree(result, destination)
        print(f"Mesen logs: {destination}")


if __name__ == "__main__":
    main()
