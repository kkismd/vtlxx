"""Build the standalone maze from just its source and CHR, using the product CLI."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

from nes_runner import execute, run

example = Path(__file__).resolve().parents[2] / "examples" / "nes" / "maze"
with tempfile.TemporaryDirectory(prefix="vtlxx-nes-maze-") as directory:
    root = Path(directory)
    for name in ("maze.vtl", "maze.chr"):
        shutil.copyfile(example / name, root / name)
    rom = root / "maze.nes"
    if execute([sys.argv[1], str(root / "maze.vtl"), "-o", str(rom)], root, 90) != 0:
        raise RuntimeError((root / "stderr.log").read_text(errors="replace"))
    assert ";@nmi notify" in (root / "maze.vtl").read_text().splitlines()
    data = rom.read_bytes()
    assert len(data) == 40976 and data[:16] == b"NES\x1a\x02\x01" + bytes(10)
    prg = data[16:32784]
    nmi = int.from_bytes(prg[-6:-4], "little")
    assert 0x8000 <= nmi < 0xfffa and prg[nmi-0x8000] != 0x40, "missing registered NMI"
    assert data[32784:] == (example / "maze.chr").read_bytes()
    # Rebuild the artwork separately: the CLI above could not use a generator.
    generator = root / "generator"
    generator.mkdir()
    shutil.copyfile(example / "generate_chr.py", generator / "generate_chr.py")
    subprocess.run([sys.executable, str(generator / "generate_chr.py")], check=True, timeout=15)
    assert (generator / "maze.chr").read_bytes() == data[32784:]

    if "--turns" in sys.argv[2:]:
        lua = Path(__file__).resolve().parents[1] / "fixtures/nes/maze_turns.lua"
        run(os.environ["MESEN_AGENT"], rom, lua, 120, marker="MAZE_TURN_OK")

    if "--volleys" in sys.argv[2:]:
        lua = Path(__file__).resolve().parents[1] / "fixtures/nes/maze_volleys.lua"
        run(os.environ["MESEN_AGENT"], rom, lua, 40, marker="MAZE_VOLLEYS_OK")

    if "--endings" in sys.argv[2:]:
        lua = Path(__file__).resolve().parents[1] / "fixtures/nes/maze_endings.lua"
        run(os.environ["MESEN_AGENT"], rom, lua, 430, marker="MAZE_ENDINGS_OK", timeout=60)
