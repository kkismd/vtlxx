"""Build and exercise independent NES ROMs using the opt-in agent runner."""
import os
from pathlib import Path
import subprocess
import struct
import sys
import tempfile

from nes_runner import RunFailure, execute, run

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "nes"
MARKER = "VTLXX_NES_CHECK_COMPLETE"


def runner_checks():
    """Exercise protocol and process failure paths with controllable processes."""
    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-runner-test-"))
    try:
        execute([sys.executable, "-c", "import time; time.sleep(30)"], root, 0.2)
    except RunFailure as error:
        assert error.kind == "external_timeout", error
    else:
        raise AssertionError("external timeout failed to terminate child")
    try:
        run(root / "missing-agent", root / "rom", root / "lua", 1, marker=MARKER)
    except RunFailure as error:
        assert error.kind == "environment", error
    else:
        raise AssertionError("missing agent succeeded")
    # A stand-in executable lets us check the actual JSONL parser and marker rules.
    fake = root / "fake-agent"
    fake.write_text("#!" + sys.executable + "\nimport json, os, sys\n"
                    "mode=os.environ['NES_FAKE_MODE']\n"
                    "if mode == 'bad-json': print('{')\n"
                    "else:\n"
                    " print(json.dumps({'event':'lua_log','error_count': int(mode in ('lua-error', 'error-count')), 'text': 'no marker' if mode == 'no-marker' else '" + MARKER + "'}))\n"
                    " print(json.dumps({'event':'summary','ok':mode not in ('lua-error', 'failed-summary', 'internal-timeout'), 'reason': {'lua-error':'lua_error', 'internal-timeout':'timeout', 'wrong-reason':'stopped'}.get(mode, 'frame_limit'), 'frames_executed':0 if mode == 'short-frame' else 1}))\n"
                    "sys.exit(7 if mode == 'nonzero' else 0)\n")
    fake.chmod(0o755)
    for mode, expected in [("ok", None), ("no-marker", "protocol"), ("bad-json", "protocol"),
                           ("lua-error", "verification"), ("error-count", "verification"),
                           ("nonzero", "protocol"), ("failed-summary", "protocol"),
                           ("short-frame", "protocol"), ("wrong-reason", "protocol"),
                           ("internal-timeout", "internal_timeout")]:
        os.environ["NES_FAKE_MODE"] = mode
        try:
            run(fake, root / "rom", root / "lua", 1, marker=MARKER)
        except RunFailure as error:
            assert error.kind == expected, (mode, error)
        else:
            assert expected is None, mode
    del os.environ["NES_FAKE_MODE"]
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


def main():
    runner_checks()
    binary = os.environ.get("MESEN_AGENT")
    if not binary:
        raise RuntimeError("MESEN_AGENT must name the pinned v0.1.0 executable; see fixtures/nes/README.md")
    binary = Path(binary).resolve()
    run_fixtures(binary)


if __name__ == "__main__":
    try:
        main()
    except (RunFailure, RuntimeError, subprocess.CalledProcessError, OSError, AssertionError) as error:
        print(f"NES checks failed: {error}", file=sys.stderr)
        sys.exit(1)
