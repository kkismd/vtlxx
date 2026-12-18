"""Build and exercise independent NES ROMs using the opt-in agent runner."""
import os
from pathlib import Path
import subprocess
import struct
import sys
import tempfile

from nes_runner import RunFailure, execute, run

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "nes"
NATIVE = Path(__file__).resolve().parents[2] / "6502"
MARKER = "VTLXX_NES_CHECK_COMPLETE"


def runner_checks():
    """Exercise protocol and process failure paths with controllable processes."""
    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-runner-test-"))
    try:
        run(root / "missing-agent", root / "rom", root / "lua", 1, marker=MARKER)
    except RunFailure as error:
        assert error.kind == "environment", error
    else:
        raise AssertionError("missing agent succeeded")
    # A stand-in executable lets us check the actual JSONL parser and marker rules.
    fake = root / "fake-agent"
    fake.write_text("import json, os, sys, time\n"
                    "mode=os.environ['NES_FAKE_MODE']\n"
                    "if mode == 'external-timeout':\n"
                    " print('timeout stdout', flush=True)\n"
                    " print('timeout stderr', file=sys.stderr, flush=True)\n"
                    " time.sleep(30)\n"
                    "if mode == 'bad-json': print('{')\n"
                    "elif mode != 'empty':\n"
                    " marker = 'no marker' if mode == 'no-marker' else '" + MARKER + "'\n"
                    " if mode == 'duplicate-marker': marker += '\\n' + marker\n"
                    " print(json.dumps({'event':'lua_log','error_count': int(mode in ('lua-error', 'error-count')), 'text': marker}))\n"
                    " summary = json.dumps({'event':'summary','ok':mode not in ('lua-error', 'failed-summary', 'internal-timeout'), 'reason': {'lua-error':'lua_error', 'internal-timeout':'timeout', 'wrong-reason':'stopped'}.get(mode, 'frame_limit'), 'frames_executed':0 if mode == 'short-frame' else 1})\n"
                    " if mode != 'missing-summary': print(summary)\n"
                    " if mode == 'duplicate-summary': print(summary)\n"
                    "sys.exit(7 if mode == 'nonzero' else 0)\n")
    modes = [("ok", None), ("no-marker", "protocol"), ("bad-json", "protocol"),
                           ("empty", "protocol"), ("missing-summary", "protocol"),
                           ("duplicate-summary", "protocol"), ("duplicate-marker", "protocol"),
                           ("lua-error", "verification"), ("error-count", "verification"),
                           ("nonzero", "protocol"), ("failed-summary", "protocol"),
                           ("short-frame", "protocol"), ("wrong-reason", "protocol"),
                           ("internal-timeout", "internal_timeout"), ("external-timeout", "external_timeout")]
    previous = os.environ.get("NES_FAKE_MODE")
    try:
        for mode, expected in modes:
            os.environ["NES_FAKE_MODE"] = mode
            try:
                run([sys.executable, fake], root / "rom", root / "lua", 1, marker=MARKER,
                    timeout=5 if mode == "external-timeout" else 20)
            except RunFailure as error:
                assert error.kind == expected, (mode, error)
                if mode == "external-timeout":
                    assert (error.directory / "stdout.jsonl").read_text().strip() == "timeout stdout"
                    assert (error.directory / "stderr.log").read_text().strip() == "timeout stderr"
            else:
                assert expected is None, mode
    finally:
        if previous is None:
            os.environ.pop("NES_FAKE_MODE", None)
        else:
            os.environ["NES_FAKE_MODE"] = previous
    print("runner: timeout classifications, missing executable, status, summary, Lua and marker verified", flush=True)


def build(root, source, mutation=None):
    name = mutation or source.stem
    obj, rom = root / (name + ".o"), root / (name + ".nes")
    command = ["ca65", str(source), "-o", str(obj)]
    if mutation:
        command += ["-D", mutation + "=1"]
    subprocess.run(command, check=True)
    subprocess.run(["ld65", "-C", str(FIXTURES / "fixture.cfg"), "-o", str(rom), str(obj)], check=True)
    return rom


def check_image(directory):
    header = (directory / "screen.png").read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR", "invalid PNG header"
    assert struct.unpack(">II", header[16:24]) == (256, 240), "unexpected PNG dimensions"
    result = subprocess.run(["ffmpeg", "-v", "error", "-i", str(directory / "screen.png"),
                             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                            check=True, stdout=subprocess.PIPE, timeout=15)
    pixels = result.stdout
    assert len(pixels) == 256 * 240 * 3, f"unexpected decoded dimensions / length: {len(pixels)}"
    for y in range(240):
        for x in range(256):
            expected = bytes.fromhex("000000" if x < 8 and y < 8 else "b53120")
            offset = (y * 256 + x) * 3
            assert pixels[offset:offset + 3] == expected, f"pixel ({x},{y}) mismatch"


def run_fixtures(binary):
    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-build-"))
    rom = build(root, FIXTURES / "fixture.s")
    lua = FIXTURES / "check.lua"
    for iteration in range(2):
        directory = run(binary, rom, lua, 12, marker=MARKER, screenshot=True)
        check_image(directory)
        print(f"normal fixture {iteration + 1}: {directory}", flush=True)

    for mutation, diagnostic in [
        ("MUTATION_NO_NMI", "missing NMI in observation window"),
        ("MUTATION_BAD_DMA", "DMA page or duplicate"),
        ("MUTATION_LATE", "PPU transfer outside VBlank or wrong value"),
        ("MUTATION_SKIP_PPU", "missing PPU transfer"),
    ]:
        bad = build(root, FIXTURES / "fixture.s", mutation)
        try:
            run(binary, bad, lua, 12, marker=MARKER)
        except RunFailure as error:
            assert error.kind == "verification" and diagnostic.lower() in str(error).lower(), (mutation, error)
            print(f"{mutation}: expected {diagnostic!r} diagnosed; {error.directory}", flush=True)
        else:
            raise AssertionError(f"{mutation} unexpectedly passed")
    bad = build(root, FIXTURES / "fixture.s", "MUTATION_BAD_IMAGE")
    directory = run(binary, bad, lua, 12, marker=MARKER, screenshot=True)
    try:
        check_image(directory)
    except AssertionError as error:
        assert "pixel" in str(error), error
        print(f"bad image: {error}; {directory}", flush=True)
    else:
        raise AssertionError("bad image unexpectedly passed")


    input_rom = build(root, FIXTURES / "input.s")
    input_lua = FIXTURES / "input.lua"
    directory = run(binary, input_rom, input_lua, 9, marker=MARKER, input_spec="0:start@2-4")
    print(f"input press and release: {directory}", flush=True)
    for spec, diagnostic in [("0:start@50-51", "input press missing"),
                             ("0:start@2-9", "input release missing")]:
        try:
            run(binary, input_rom, input_lua, 9, marker=MARKER, input_spec=spec)
        except RunFailure as error:
            assert error.kind == "verification" and diagnostic in str(error), error
            print(f"{spec}: {diagnostic}; {error.directory}", flush=True)
        else:
            raise AssertionError(f"bad input {spec} unexpectedly passed")


def run_runtime_fixtures(binary):
    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-runtime-"))
    sources = [NATIVE / "target" / n for n in ("nes_startup.s", "nes_adapter.s", "zp_layout.s")]
    sources += [NATIVE / "runtime" / n for n in ("state.s", "arithmetic.s", "primitives.s")]
    objects = []
    for source in sources:
        obj = root / (source.stem + ".o")
        subprocess.run(["ca65", str(source), "-o", str(obj)], check=True)
        objects.append(obj)
    for case, expected in enumerate((0, 3, 6, 6, 8, 5)):
        obj, rom = root / f"driver{case}.o", root / f"runtime{case}.nes"
        labels, mapping = root / f"runtime{case}.lbl", root / f"runtime{case}.map"
        subprocess.run(["ca65", str(FIXTURES / "runtime_driver.s"), "-D", f"CASE={case}", "-o", str(obj)], check=True)
        subprocess.run(["ld65", "-C", str(NATIVE / "target" / "nes.cfg"), "-o", str(rom),
                        "-Ln", str(labels), "-m", str(mapping), *map(str, objects), str(obj)], check=True)
        syms = {}
        for line in labels.read_text().splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[0] == "al":
                syms[parts[2].lstrip(".")] = int(parts[1], 16)
        reset, driver, halt, operand = (syms[n] for n in ("nes_reset", "nes_driver", "halt", "nes_driver_operand"))
        data = rom.read_bytes()
        assert len(data) == 16 + 0x8000 + 0x2000
        assert (syms["__ZEROPAGE_RUN__"], syms["__ZEROPAGE_SIZE__"]) == (0, 100)
        assert syms["__BSS_RUN__"] == 0x300 and syms["__BSS_SIZE__"] == 0x20f
        assert (syms["__ARENA_START__"], syms["__ARENA_SIZE__"]) == (0x9ffa, 0x6000)
        assert syms["__CODE_RUN__"] == 0x8000
        assert syms["__RODATA_RUN__"] + syms["__RODATA_SIZE__"] <= 0x9ffa
        map_text = mapping.read_text()
        for name in ("serial_in", "serial_try_in", "serial_out", "entropy16"):
            assert f"{name} (nes_adapter.o):" in map_text, f"adapter does not own {name}"
        for name in ("source_in", "compile_halt", "frontend.o", "backend.o"):
            assert name not in map_text, f"unexpected host/compiler symbol {name}"
        assert data[16 + operand - 0x8001] == 0x20, "driver call is not JSR"
        assert int.from_bytes(data[16 + operand - 0x8000:18 + operand - 0x8000], "little") == driver
        assert int.from_bytes(data[16 + 0x7ffc:16 + 0x7ffe], "little") == reset
        lua = (FIXTURES / "runtime_check.lua").read_text()
        for key, value in (("RESET", reset), ("DRIVER", driver), ("HALT", halt), ("INIT", syms["rt_init"]),
                           ("DEPTH", syms["rt_depth"]), ("EOF", syms["rt_input_eof"]),
                           ("REGS", syms["rt_regs"]), ("RNG", syms["rt_rng_state"]), ("EXPECTED", expected)):
            lua = lua.replace(key, str(value))
        script = root / f"runtime{case}.lua"
        script.write_text(lua)
        directory = run(binary, rom, script, 9, marker=MARKER)
        print(f"runtime fixture {case}: status {expected}; {directory}", flush=True)


def run_interrupt_fixtures(binary):
    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-interrupt-"))
    sources = [NATIVE / "target" / n for n in
               ("nes_startup.s", "nes_adapter.s", "nes_interrupt.s", "zp_layout.s")]
    sources += [NATIVE / "runtime" / n for n in ("state.s", "arithmetic.s", "primitives.s")]
    objects = []
    for source in sources:
        obj = root / (source.stem + ".o")
        subprocess.run(["ca65", str(source), "-o", str(obj)], check=True)
        objects.append(obj)
    for case in range(3):
        obj, rom, labels = root / f"driver{case}.o", root / f"interrupt{case}.nes", root / f"interrupt{case}.lbl"
        subprocess.run(["ca65", str(FIXTURES / "interrupt_driver.s"), "-D", f"CASE={case}", "-o", str(obj)], check=True)
        subprocess.run(["ld65", "-C", str(NATIVE / "target" / "nes.cfg"), "-o", str(rom),
                        "-Ln", str(labels), *map(str, objects), str(obj)], check=True)
        syms = {}
        for line in labels.read_text().splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[0] == "al":
                syms[parts[2].lstrip(".")] = int(parts[1], 16)
        data = rom.read_bytes()
        entry = syms["nes_nmi_unregistered" if case == 1 else "nes_nmi_registered"]
        operand = syms["nes_nmi_operand"]
        assert int.from_bytes(data[16 + 0x7ffa:16 + 0x7ffc], "little") == entry
        assert int.from_bytes(data[16 + 0x7ffe:16 + 0x8000], "little") == syms["nes_irq"]
        assert data[16 + operand - 0x8001] == 0x20
        assert int.from_bytes(data[16 + operand - 0x8000:18 + operand - 0x8000], "little") == syms["nes_nmi_body"]
        lua = (FIXTURES / "interrupt_check.lua").read_text()
        for key, value in (("ENTRY", entry), ("BODY", syms["nes_nmi_body"]), ("LOOP", syms["fixture_loop"]),
                           ("ENABLE", syms["fixture_enable"]), ("IRQ", syms["nes_irq"]),
                           ("HALT", syms["halt"]), ("CASE", case)):
            lua = lua.replace(key, str(value))
        script = root / f"interrupt{case}.lua"
        script.write_text(lua)
        directory = run(binary, rom, script, 9, marker=MARKER)
        print(f"interrupt fixture {case}: {directory}", flush=True)


def main():
    runner_checks()
    binary = os.environ.get("MESEN_AGENT")
    if not binary:
        raise RuntimeError("MESEN_AGENT must name the pinned v0.1.0 executable; see fixtures/nes/README.md")
    binary = Path(binary).resolve()
    run_fixtures(binary)
    run_runtime_fixtures(binary)
    run_interrupt_fixtures(binary)


if __name__ == "__main__":
    try:
        main()
    except (RunFailure, RuntimeError, subprocess.CalledProcessError, OSError, AssertionError) as error:
        print(f"NES checks failed: {error}", file=sys.stderr)
        sys.exit(1)
