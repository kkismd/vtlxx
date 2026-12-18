"""Build and verify the user-facing NES controller example in Mesen."""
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
CHECK = Path(__file__).resolve().parents[1] / "fixtures" / "nes" / "controller_check.lua"
MARKER = "VTLXX_NES_CONTROLLER_COMPLETE"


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

    bright, dark = bytes.fromhex("fffeff"), bytes.fromhex("000000")
    return pixel, bright, dark


def check_image(path, x, y, old=None):
    pixel, bright, dark = image_pixels(path)
    for dx, dy in ((0, 0), (7, 0), (0, 7), (7, 7), (3, 3)):
        assert pixel(x + dx, y + dy) == bright, f"sprite pixel ({x + dx},{y + dy}) is missing"
    for px, py in ((x - 1, y), (x + 8, y), (x, y - 1), (x, y + 8), (20, 20), (235, 200)):
        assert pixel(px, py) == dark, f"background pixel ({px},{py}) is wrong"
    if old is not None and old != (x, y):
        assert pixel(old[0] + 3, old[1] + 3) == dark, "old sprite position retains a trail or duplicate"


def lua_for(start, end, dx, dy, until):
    source = CHECK.read_text(encoding="utf-8")
    for key, value in {
        "__INPUT_START__": start,
        "__INPUT_END__": end,
        "__INPUT_DX__": dx,
        "__INPUT_DY__": dy,
        "__CHECK_UNTIL__": until,
    }.items():
        source = source.replace(key, str(value))
    assert "__INPUT_" not in source and "__CHECK_UNTIL__" not in source
    return source


def check_nmi_code(agent, rom, root):
    image = rom.read_bytes()
    prg = image[16:16 + 32768]
    nmi = struct.unpack_from("<H", image, 16 + 0x7FFA)[0]
    assert 0x8000 <= nmi < 0x10000, f"invalid NMI vector ${nmi:04x}"
    wrapper = prg[nmi - 0x8000:nmi - 0x8000 + 8]
    assert wrapper[:6] == bytes.fromhex("48 8A 48 98 48 20"), "registered NMI wrapper differs from the fixed ABI"
    body = wrapper[6] | (wrapper[7] << 8)
    initial_dma = bytes.fromhex("A9 00 8D 03 20 A9 02 8D 14 40")
    assert prg.count(initial_dma) >= 2, "initial and NMI DMA must use fixed absolute stores to OAMADDR and $4014"
    output, home = root / "nmi-disassembly.jsonl", root / "disassembly-home"
    home.mkdir()
    status = execute([str(agent), str(rom), "--home", str(home), "--frames", "0",
                      "--disassemble", f"0x{body:04x}:100"], root, 20,
                     stdout_name="nmi-disassembly.jsonl", stderr_name="disassembly-stderr.log")
    if status != 0:
        raise RunFailure("verification", f"disassembly exited {status}", root)
    instructions = []
    for line in output.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("event") == "disassembly":
            instructions.append(event["text"])
    body_instructions = []
    for instruction in instructions:
        body_instructions.append(instruction)
        if instruction.startswith("RTS"):
            break
    assert body_instructions and body_instructions[-1].startswith("RTS"), "NMI body RTS was not disassembled"
    assert body_instructions[:4] == ["LDA #$01", "STA $4016", "LDA #$00", "STA $4016"], \
        f"controller strobe sequence changed: {body_instructions[:4]}"
    read_positions = [i for i, instruction in enumerate(body_instructions) if instruction == "LDA $4016"]
    assert len(read_positions) == 8, f"expected exactly eight generated controller reads: {read_positions}"
    assert all(body_instructions[i + 1] == "AND #$01" for i in read_positions[4:]), \
        "direction reads must mask D0 before storing their Cell"
    cycles = 0
    for instruction in body_instructions:
        mnemonic, _, operand = instruction.partition(" ")
        if mnemonic in ("CLC", "SEC"):
            cycles += 2
        elif mnemonic == "RTS":
            cycles += 6
        elif mnemonic in ("LDA", "LDX", "STA", "STX", "ADC", "SBC", "AND"):
            cycles += 2 if operand.startswith("#") else (3 if len(operand) == 3 else 4)
        else:
            raise AssertionError(f"unaccounted instruction in straight-line NMI body: {instruction}")
    assert cycles <= 1700, f"NMI body static cycle budget is too large: {cycles}"
    print(f"NMI disassembly: {body:04x}, eight serial reads, four D0 masks, body+RTS={cycles} cycles; "
          f"wrapper 48 + DMA 513/514 gives {cycles + 48 + 513}/{cycles + 48 + 514} < 2273", flush=True)


def run_check(binary, agent, root, name, frames, start, end, dx, dy, buttons=None, screenshot=False):
    lua = root / f"{name}.lua"
    lua.write_text(lua_for(start, end, dx, dy, frames), encoding="utf-8")
    spec = None if buttons is None else f"0:{buttons}@{start}-{end}"
    directory = run(agent, root / "controller.nes", lua, frames, marker=MARKER,
                    input_spec=spec, screenshot=screenshot, timeout=60)
    events = [json.loads(line) for line in (directory / "stdout.jsonl").read_text(encoding="utf-8").splitlines()]
    log = next(event["text"] for event in events if event.get("event") == "lua_log")
    match = re.search(r"controller enabled frame=(\d+) scanline=(\d+) dot=(\d+) initial_dma=(\d+) palette_exit=(\d+)", log)
    assert match, f"missing enable-frame evidence: {log}"
    enable, scanline, dot, initial_dma_frame, palette_exit_frame = map(int, match.groups())
    assert (scanline == 241 and dot > 1) or 242 <= scanline <= 260, f"unexpected NMI enable timing: {log}"
    assert initial_dma_frame == enable and palette_exit_frame == enable, \
        f"initial DMA and palette exit must complete in the enable frame: {log}"
    if start < 100000:
        assert start == enable + 6, f"input schedule is not anchored six frames after NMI enable: {log}"
    verified = re.search(r"controller verified enable=(\d+) input=(\d+)\.\.(\d+) final=\((\d+),(\d+)\) frames=(\d+) latest_dma_end_scanline=(\d+)", log)
    assert verified, f"missing consecutive-frame verification: {log}"
    values = tuple(map(int, verified.groups()))
    assert values[:3] == (enable, start, end), f"input schedule differs from independent plan: {log}"
    assert values[3:5] == ((64 + dx * (end - start + 1)) & 127,
                           (48 + dy * (end - start + 1)) & 127), f"unexpected final coordinate: {log}"
    assert values[5] == frames - enable, f"observed-frame window has the wrong length: {log}"
    assert values[6] <= 260, f"DMA did not finish in the same VBlank: {log}"
    print(f"{name}: enable={enable}, input={start}..{end}, expected final relative=({values[3]},{values[4]}), {directory}", flush=True)
    return directory, enable


def main():
    if len(sys.argv) != 2:
        raise RuntimeError("expected Cargo-selected vtlxx6502 executable")
    agent = os.environ.get("MESEN_AGENT")
    if not agent:
        raise RuntimeError("MESEN_AGENT must name the pinned v0.1.0 executable")
    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-controller-"))
    rom = root / "controller.nes"
    status = execute([sys.argv[1], str(EXAMPLE / "controller.vtl"), "-o", str(rom)], root, 60)
    if status != 0:
        raise RunFailure("build", f"CLI exited {status}", root)

    data = rom.read_bytes()
    assert len(data) == 40976, f"unexpected ROM size: {len(data)}"
    assert data[:16] == b"NES\x1a\x02\x01\x00\x00" + bytes(8), "expected NROM-256 horizontal mirroring"
    assert data[16 + 32768:] == (EXAMPLE / "static.chr").read_bytes(), "ROM CHR differs from shared static asset"
    check_nmi_code(agent, rom, root)

    # A no-input run discovers the actual NMI enable frame and fixes the initial image.
    baseline, enable = run_check(sys.argv[1], agent, root, "no_input", 80, 999999, 0, 0, 0,
                                 screenshot=True)
    assert enable < 80, "NMI was not enabled within the startup observation window"
    check_image(baseline / "screen.png", 128, 112)
    start = enable + 6

    cases = [
        ("right_wrap", "right", 70, 1, 0),
        ("left", "left", 8, -1, 0),
        ("up", "up", 8, 0, -1),
        ("down", "down", 8, 0, 1),
        ("diagonal", "right,down", 8, 1, 1),
    ]
    moved_image = None
    for name, buttons, duration, dx, dy in cases:
        end = start + duration - 1
        frames = end + 3
        directory, observed_enable = run_check(sys.argv[1], agent, root, name, frames,
                                                start, end, dx, dy, buttons,
                                                screenshot=(name == "right_wrap"))
        assert observed_enable == enable, "startup enable frame changed between isolated runs"
        if name == "right_wrap":
            final_x = 64 + (dx * duration) & 127
            final_y = 48 + (dy * duration) & 127
            moved_image = directory / "screen.png"
            check_image(moved_image, 64 + final_x, 64 + final_y, old=(128, 112))
    assert moved_image is not None
    print(f"controller: initial and wrapped-position images match independent RGB expectations ({moved_image})", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, RunFailure, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr, flush=True)
        raise SystemExit(1)
