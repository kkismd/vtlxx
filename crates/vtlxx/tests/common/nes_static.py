"""Build and verify the user-facing static NES example in Mesen."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from nes_runner import RunFailure, execute, run

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "nes"
CHECK = Path(__file__).resolve().parents[1] / "fixtures" / "nes" / "static_check.lua"
MARKER = "VTLXX_NES_STATIC_COMPLETE"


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

    background = bytes.fromhex("666666")
    frame = bytes.fromhex("64b0ff")
    checker_highlight = bytes.fromhex("fffeff")
    assert pixel(20, 20) == background, "background color or upper-left field is wrong"
    assert pixel(82, 90) == frame, "top-left frame tile or frame color is wrong"
    assert pixel(172, 90) == frame, "right edge of the frame is missing or has the wrong color"
    assert pixel(90, 148) == frame, "bottom edge of the frame is missing or has the wrong color"
    assert pixel(176, 90) == background, "background immediately outside the right edge is wrong"
    assert pixel(90, 152) == background, "background immediately below the bottom edge is wrong"
    assert pixel(89, 96) == checker_highlight, "checker highlight or its white palette color is wrong"
    assert pixel(88, 96) == background, "checker dark pixel does not match the dark background"
    assert pixel(235, 200) == background, "distant background field is wrong"
    return pixels


def main():
    if len(sys.argv) != 2:
        raise RuntimeError("expected Cargo-selected vtlxx6502 executable")
    agent = os.environ.get("MESEN_AGENT")
    if not agent:
        raise RuntimeError("MESEN_AGENT must name the pinned v0.1.0 executable")
    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-static-"))
    output_dir = root / "build"
    output_dir.mkdir()
    rom = output_dir / "static.nes"
    build = execute([sys.argv[1], str(EXAMPLE / "static.vtl"), "-o", str(rom)], output_dir, 60)
    if build != 0:
        raise RunFailure("build", f"CLI exited {build}", output_dir)

    data = rom.read_bytes()
    assert len(data) == 40976, f"unexpected ROM size: {len(data)}"
    assert data[:16] == b"NES\x1a\x02\x01\x00\x00" + bytes(8), "expected NROM-256 horizontal mirroring"
    assert data[16 + 32768:] == (EXAMPLE / "static.chr").read_bytes(), "ROM CHR differs from example asset"

    snapshots = []
    for frames in (90, 150):
        output = run(Path(agent).resolve(), rom, CHECK, frames, marker=MARKER,
                     screenshot=True, timeout=60)
        snapshots.append(image_pixels(output / "screen.png"))
        print(f"static example: frame limit {frames}, screenshot {output / 'screen.png'}", flush=True)
    assert snapshots[0] == snapshots[1], "static image changed between observations 60 frames apart"
    print("ROM structure, independent pixels, and 60-frame image stability verified", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, RunFailure, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr, flush=True)
        raise SystemExit(1)
