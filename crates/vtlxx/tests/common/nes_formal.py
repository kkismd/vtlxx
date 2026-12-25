"""Run ROMs built by the integration test's exact vtlxx6502 executable."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

from nes_runner import RunFailure, execute, run

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "nes"
MARKER = "VTLXX_NES_CHECK_COMPLETE"


def check_image(directory):
    image = directory / "screen.png"
    header = image.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", header[16:24]) == (256, 240)
    pixels = subprocess.run(["ffmpeg", "-v", "error", "-i", str(image), "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-"], check=True, stdout=subprocess.PIPE, timeout=15).stdout
    assert len(pixels) == 256 * 240 * 3
    for x, y, expected in ((16, 16, "b53120"), (100, 100, "b53120"),
                           (200, 200, "b53120"), (8, 0, "000000")):
        offset = (y * 256 + x) * 3
        assert pixels[offset:offset + 3] == bytes.fromhex(expected), f"pixel mismatch at ({x},{y})"


def main():
    if len(sys.argv) != 2:
        raise RuntimeError("expected Cargo-selected vtlxx6502 executable")
    agent = os.environ.get("MESEN_AGENT")
    if not agent:
        raise RuntimeError("MESEN_AGENT must name the pinned v0.1.0 executable")
    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-formal-"))
    chr_path = FIXTURES / "formal.chr"
    for registered in (True, False):
        name = "registered" if registered else "unregistered"
        directory = root / name
        directory.mkdir()
        rom = directory / "output.nes"
        command = [sys.argv[1], str(FIXTURES / "formal.vtl"), "--target", "nes-nrom",
                   "--chr", str(chr_path), "--mirroring", "horizontal", "-o", str(rom)]
        if registered:
            command += ["--nmi", "handler"]
        status = execute(command, directory, 60)
        if status != 0:
            raise RunFailure("build", f"CLI exited {status}", directory)
        data = rom.read_bytes()
        assert len(data) == 40976, f"bad ROM length: {len(data)}"
        def at(address):
            assert 0x8000 <= address <= 0xffff
            return 16 + address - 0x8000
        entry = int.from_bytes(data[at(0xfffa):at(0xfffa) + 2], "little")
        reset = int.from_bytes(data[at(0xfffc):at(0xfffc) + 2], "little")
        if registered:
            wrapper = data[at(entry):at(entry) + 14]
            assert wrapper[:6] == bytes([0x48, 0x8a, 0x48, 0x98, 0x48, 0x20])
            assert wrapper[8:] == bytes([0x68, 0xa8, 0x68, 0xaa, 0x68, 0x40])
            body = int.from_bytes(wrapper[6:8], "little")
            assert 0x9ffa <= body < 0xfffa
        else:
            assert data[at(entry)] == 0x40
            body = 0
        lua = (FIXTURES / "formal_check.lua").read_text()
        lua = lua.replace("ENTRY_ADDRESS", str(entry)).replace("BODY_ADDRESS", str(body))
        lua = lua.replace("RESET_ADDRESS", str(reset))
        lua = lua.replace("IS_REGISTERED", "true" if registered else "false")
        script = directory / "check.lua"
        script.write_text(lua)
        output = run(Path(agent).resolve(), rom, script, 110, marker=MARKER, screenshot=registered, timeout=60)
        if registered:
            check_image(output)
            # Mutate the generated ROM, never the source or the normal output.
            def mutate(name, changes, diagnostic):
                modified = bytearray(data)
                for pos, replacement in changes:
                    modified[pos:pos + len(replacement)] = replacement
                bad = directory / (name + ".nes")
                bad.write_bytes(modified)
                try:
                    run(Path(agent).resolve(), bad, script, 110, marker=MARKER, timeout=60)
                except RunFailure as error:
                    assert error.kind == "verification" and re.search(diagnostic, str(error)), (name, error)
                    print(f"{name}: expected {diagnostic}; {error.directory}", flush=True)
                else:
                    raise AssertionError(f"{name} unexpectedly passed")
            body_data = data[at(body):at(body) + 128]
            def instruction(pattern):
                assert body_data.count(pattern) == 1, pattern.hex()
                return at(body) + body_data.index(pattern)
            mutate("no-nmi", [(at(0xfffa), (entry + 14).to_bytes(2, "little"))],
                   "missing or duplicate NMI")
            # Corrupt only the final LSR A of the four. ASL A has the same
            # size/timing, but the nonzero high nibble discriminates direction.
            signature = bytes.fromhex("09914a4a4a4a")
            generated = data[at(0x9ffa):at(0xfffa)]
            assert generated.count(signature) == 1
            wrong = at(0x9ffa) + generated.index(signature) + len(signature) - 1
            mutate("wrong-byte-shift", [(wrong, b"\x0a")], "byte shift MMIO result")
            # Identify four repeated word steps by opcodes and matching plane operands.
            steps, = re.finditer(rb"(\x56.\x76.)\1{3}", generated, re.DOTALL)
            first = at(0x9ffa) + steps.start()
            mutate("wrong-word-direction", [(first, b"\x16")], "word shift carry or direction")
            mutate("lost-word-carry", [(first + 2, b"\x56")], "word shift carry or direction")
            dma = instruction(bytes.fromhex("a9028d1440"))
            mutate("bad-dma", [(dma + 1, b"\x03")], "DMA page or duplicate")
            ppu = instruction(bytes.fromhex("a9018d0720"))
            mutate("missing-ppu", [(ppu + 2, bytes([0xea] * 3))], "PPU transfer")
            # Calibrate only the fault injection against the healthy ROM: startup
            # cost can move NMI enable. The assertion window below stays fixed.
            events = [json.loads(line) for line in (output / "stdout.jsonl").read_text(encoding="utf-8").splitlines()]
            log = next(event["text"] for event in events if event["event"] == "lua_log")
            enabled, = re.findall(r"^enable frame=(\d+) ", log, re.MULTILINE)
            ordinal = 104 - int(enabled)
            assert 1 <= ordinal <= 255
            one_frame = bytes.fromhex("ad0506c9") + bytes([ordinal]) + bytes.fromhex("f005a9018d072060")
            assert data[at(0xff00):at(0xff00) + len(one_frame)] == bytes([0xff] * len(one_frame))
            mutate("one-frame-missing-ppu", [(ppu + 2, bytes.fromhex("2000ff")),
                                            (at(0xff00), one_frame)], r"wrong value frame 10[0-7]\b")
            delay = bytes.fromhex("a203a0ff88d0fdcad0f860")
            mutate("late", [(at(body), bytes.fromhex("2000ff")), (at(0xff00), delay)],
                   "outside VBlank")
            bad_image = bytearray(data)
            bad_image[16 + 0x8000:16 + 0x8000 + 8] = bytes(8)
            image_rom = directory / "bad-image.nes"
            image_rom.write_bytes(bad_image)
            image_run = run(Path(agent).resolve(), image_rom, script, 110, marker=MARKER, screenshot=True, timeout=60)
            try:
                check_image(image_run)
            except AssertionError as error:
                assert "pixel mismatch" in str(error), error
                print(f"bad-image: {error}; {image_run}", flush=True)
            else:
                raise AssertionError("bad image unexpectedly passed")
        print(f"{name}: ROM sha256={hashlib.sha256(data).hexdigest()} build={directory} run={output}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (RunFailure, RuntimeError, OSError, AssertionError) as error:
        print(f"formal NES checks failed: {error}", file=sys.stderr)
        sys.exit(1)
