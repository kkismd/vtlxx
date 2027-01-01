"""Build the example with the product CLI and observe it with Mesen (optional)."""

from pathlib import Path
import json, re, subprocess, os, sys

D = Path(__file__).resolve().parent
OUT = Path(os.environ.get("OUT", "out")).resolve()
CLI = os.environ.get("CLI", "ugk6502")
MESEN = os.environ.get("MESEN", "mesen-agent")
SAMPLE = D.parents[1] / "examples" / "nes-bgm.ugk"
source = SAMPLE.read_text(encoding="utf-8")


def table(s, name):
    row = re.search(r"rom " + name + r" = \{([^}]*)\};", s).group(1)
    return [int(x.strip().replace("$", "0x"), 0) for x in row.split(",")]


def validate(s):
    pitch, length, lo, hi = [
        table(s, name) for name in ("pitch", "length", "period_lo", "period_hi")
    ]
    count = int(re.search(r"const events = (\d+);", s).group(1))
    assert 1 <= count == len(pitch) == len(length) <= 255 and all(1 <= d <= 255 for d in length)
    assert 1 <= len(lo) == len(hi) <= 255 and all(0 <= v <= 255 for v in lo + hi)
    assert all(8 <= l + 256 * h <= 2047 for l, h in zip(lo, hi)) and all(
        i == 255 or 0 <= i < len(lo) for i in pitch
    )


def boundary():
    # Fixed laboratory signals, not a song. First two separately re-articulated, same note.
    arr = dict(
        pitch=[0, 0, 255, 1, 255, 2],
        length=[1, 255, 30, 60, 20, 90],
        period_lo=[254, 254, 126],
        period_hi=[1, 0, 0],
    )
    s = source.replace("const events = 32", "const events = 6")
    for k, v in arr.items():
        s = re.sub(r"(rom " + k + r" = \{)[^}]*", lambda m: m[1] + ", ".join(map(str, v)), s)
    return s


def run(name):
    OUT.mkdir(parents=True, exist_ok=True)
    d = OUT / name
    d.mkdir(exist_ok=True)
    s = source
    frames = 790
    if name == "boundary":
        s = boundary()
        frames = 924
    if name == "busy":
        # 16-bit count simulated by two 8-bit nested foreground loops (~400k cycles).
        s = s.replace(
            "    call wait_frame;",
            "    Y = 0;\n    do {\n      X = 0;\n      do { X++; } while X != 0;\n      Y++;\n    } while Y != 0;",
        )
        frames = 792
    if name == "resets":
        frames = 124
    if name.startswith("finite"):
        s = s.replace("while X == 0", "while X < 34").replace(
            "    call wait_frame;", "    call wait_frame;\n    X++;"
        )
        frames = 125
    mutants = {
        "duration": ("remaining = length[X];", "remaining = length[X];\n    remaining++;"),
        "mute": ("    volume = $b0;\n    if Y != $ff {", "    if Y != $ff {\n      volume = $b0;"),
        "hold": ("  remaining--;", "  timer_hi = 0;\n  remaining--;"),
        "loop": ("      next_event = 0;", "      next_event = 1;"),
    }
    if name in mutants:
        a, b = mutants[name]
        assert s.count(a) == 1
        s = s.replace(a, b)
        frames = 397 if name == "loop" else 54
    validate(s)
    src = SAMPLE if s == source else d / "test.ugk"
    if src != SAMPLE:
        src.write_text(s)
    for fmt in ["prg", "nes"]:
        subprocess.run(
            [CLI, "compile", str(src), "--format", fmt, "-o", str(d / ("out." + fmt))], check=True
        )
    nes = (d / "out.nes").read_bytes()
    raw = (d / "out.prg").read_bytes()
    assert len(raw) == 32768 and nes == bytes.fromhex(
        "4e45531a020101080000000000000000"
    ) + raw + bytes(8192)
    obs = (
        (D / "observe.lua")
        .read_text()
        .replace("OUTPUT_PATH", json.dumps(str(d / "bus.txt")))
        .replace("SCENARIO", json.dumps(name))
    )
    (d / "observe.lua").write_text(obs)
    command = [
        MESEN,
        str(d / "out.nes"),
        "--frames",
        str(frames),
        "--timeout",
        "120",
        "--home",
        str(d / "home"),
        "--lua",
        str(d / "observe.lua"),
        "--lua-allow-io",
    ]
    if name in ("demo", "boundary", "finite"):
        command += ["--audio", str(d / "capture.wav")]
    with (d / "mesen.jsonl").open("w") as f:
        subprocess.run(command, stdout=f, check=True)
    rec = [json.loads(x) for x in (d / "mesen.jsonl").read_text().splitlines()]
    assert rec[-1]["ok"] and all(z.get("error_count", 0) == 0 for z in rec), rec
    print(name, frames, flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        validate(source)
        print("score OK")
    else:
        cases = "demo boundary busy resets finite finite_reset duration mute hold loop".split()
        if not sys.argv[1:] or any(name not in cases for name in sys.argv[1:]):
            raise SystemExit("usage: run.py --check | CASE...; cases: " + " ".join(cases))
        for name in sys.argv[1:]:
            run(name)
