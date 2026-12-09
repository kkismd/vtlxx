"""Build and verify the animated NES example in the pinned Mesen agent."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

from nes_runner import RunFailure, execute, run

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "nes"
CHECK = Path(__file__).resolve().parents[1] / "fixtures" / "nes" / "animate_check.lua"
MARKER = "VTLXX_NES_ANIMATE_COMPLETE"


def image_pixels(path):
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR"
    assert struct.unpack(">II", header[16:24]) == (256, 240), "unexpected screenshot size"
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, stdout=subprocess.PIPE, timeout=15,
    )
    pixels = result.stdout
    assert len(pixels) == 256 * 240 * 3, "unexpected decoded screenshot length"

    def pixel(x, y):
        offset = (y * 256 + x) * 3
        return pixels[offset:offset + 3]

    background = bytes.fromhex("000000")
    frame_dark, frame_bright = bytes.fromhex("002a88"), bytes.fromhex("64b0ff")
    checker = bytes.fromhex("fffeff")
    assert pixel(20, 20) == background, "background or figure position is wrong"
    assert pixel(82, 90) in (frame_dark, frame_bright), "frame top-left is missing"
    assert pixel(172, 90) == pixel(82, 90), "frame right edge or phase color differs"
    assert pixel(90, 148) == pixel(82, 90), "frame bottom edge or phase color differs"
    assert pixel(176, 90) == background, "background immediately outside the frame is wrong"
    assert pixel(90, 152) == background, "background immediately below the frame is wrong"
    assert pixel(89, 96) == checker and pixel(88, 96) == background, "checker pattern or palette changed"
    assert pixel(235, 200) == background, "distant background field is wrong"
    return pixel(82, 90)


def main():
    if len(sys.argv) != 2:
        raise RuntimeError("expected Cargo-selected vtlxx6502 executable")
    agent = os.environ.get("MESEN_AGENT")
    if not agent:
        raise RuntimeError("MESEN_AGENT must name the pinned v0.1.0 executable")
    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-animate-"))
    build_dir = root / "build"
    build_dir.mkdir()
    rom = build_dir / "animate.nes"
    status = execute([sys.argv[1], str(EXAMPLE / "animate.vtl"), "-o", str(rom)], build_dir, 60)
    if status != 0:
        raise RunFailure("build", f"CLI exited {status}", build_dir)

    data = rom.read_bytes()
    assert len(data) == 40976, f"unexpected ROM size: {len(data)}"
    assert data[:16] == b"NES\x1a\x02\x01\x00\x00" + bytes(8), "expected NROM-256 horizontal mirroring"
    assert data[16 + 32768:] == (EXAMPLE / "static.chr").read_bytes(), "ROM CHR differs from shared static asset"

    binary = Path(agent).resolve()
    full = run(binary, rom, CHECK, 150, marker=MARKER, timeout=60)
    events = [json.loads(line) for line in (full / "stdout.jsonl").read_text(encoding="utf-8").splitlines()]
    log = next(event["text"] for event in events if event.get("event") == "lua_log")
    enabled = re.search(r"animate enabled frame=(\d+) scanline=(\d+) dot=(\d+) expected_updates=(\d+)\.\.(\d+)", log)
    verified = re.search(r"animate verified fixed window=(\d+)\.\.(\d+) endFrame_callback=(\d+)", log)
    assert enabled and verified, f"missing enable-based fixed-window evidence: {log}"
    enable_frame, enable_scanline, enable_dot, expected_first, expected_last = map(int, enabled.groups())
    assert enable_scanline == 241 and enable_dot > 1, "unexpected PPUCTRL enable timing"
    assert expected_first == enable_frame + 1 and expected_last == enable_frame + 64, "NMI window is not anchored to enable"
    assert tuple(map(int, verified.groups())) == (expected_first, expected_last, expected_last), \
        "endFrame observation did not close at the independently scheduled window"

    for count, expected_color in ((1, bytes.fromhex("002a88")),
                                  (32, bytes.fromhex("64b0ff")),
                                  (64, bytes.fromhex("002a88"))):
        lua = root / f"animate_phase_{count}.lua"
        lua.write_text(CHECK.read_text(encoding="utf-8").replace(
            "local required_updates = 64", f"local required_updates = {count}"), encoding="utf-8")
        # Enable-frame plus the requested ordinal fixes the capture limit before any NMI update.
        frames = enable_frame + count
        output = run(binary, rom, lua, frames, marker=MARKER, screenshot=True, timeout=60)
        phase_events = [json.loads(line) for line in (output / "stdout.jsonl").read_text(encoding="utf-8").splitlines()]
        phase_log = next(event["text"] for event in phase_events if event.get("event") == "lua_log")
        phase_summary = next(event for event in phase_events if event.get("event") == "summary")
        phase_enabled = re.search(r"animate enabled frame=(\d+) scanline=(\d+) dot=(\d+) expected_updates=(\d+)\.\.(\d+)", phase_log)
        phase_verified = re.search(r"animate verified fixed window=(\d+)\.\.(\d+) endFrame_callback=(\d+)", phase_log)
        assert phase_enabled and phase_verified, f"missing phase {count} frame-window evidence: {phase_log}"
        assert int(phase_enabled.group(1)) == enable_frame, "NMI enable frame changed between captures"
        assert tuple(map(int, phase_verified.groups())) == (enable_frame + 1, enable_frame + count, enable_frame + count), \
            f"phase {count} was not observed in its enable-anchored frame window"
        assert phase_summary["start_frame"] == 1 and phase_summary["final_frame"] == enable_frame + count + 1, \
            f"phase {count} screenshot frame offset differs from its NMI callback"
        observed = image_pixels(output / "screen.png")
        assert observed == expected_color, f"phase {count} image has the wrong frame color: {observed.hex()}"
        print(f"animation phase {count}: verified image color {observed.hex()} at {output / 'screen.png'}", flush=True)
    print(f"animation: enable frame {enable_frame}; independent NMI window {enable_frame + 1}..{enable_frame + 64}; 32nd/64th values verified", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, RunFailure, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr, flush=True)
        raise SystemExit(1)
