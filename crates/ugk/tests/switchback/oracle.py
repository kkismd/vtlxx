"""Absolute-time composition oracle, independent of the player's ROM tables."""
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOOP = 1536


def score():
    instruments = json.loads((HERE / "shapes.json").read_text())
    voices = {v: [] for v in instruments}
    counts = dict.fromkeys(voices, 0)
    with (HERE / "trio-events.csv").open(newline="") as f:
        for event in csv.DictReader(f):
            v = event["channel"]
            start, shape, span, gate = (int(event[k]) for k in ("frame", "shape", "span", "gate"))
            instr = instruments[v][shape]
            assert int(event["bar"]) == start // 96 + 1
            assert len(voices[v]) == start and 0 < gate <= span
            assert instr["name"] == event["note"] and int(event["rest"]) == span - gate
            if v == "Pulse1":
                assert start % 12 == 0  # All melody and answer onsets lie on eighth notes.
            counts[v] += 1
            voices[v].extend((instr, age, gate) for age in range(span))
    assert counts == {"Pulse1": 105, "Triangle": 91, "Noise": 138}
    assert all(len(voice) == LOOP for voice in voices.values())
    return voices


def music_at(voices, tick):
    k = (tick - 1) % LOOP
    expected = []
    for v, addr, on, off in (("Pulse1", 0x4000, None, 0x30), ("Triangle", 0x4008, 0xff, 0x80)):
        shape, age, gate = voices[v][k]
        if age == 0:
            period = shape["timer"]
            expected += [(addr, shape["ctrl"] if on is None else on),
                         (addr + 2, period & 255), (addr + 3, period >> 8)]
        elif age == gate:
            expected.append((addr, off))
    shape, age, gate = voices["Noise"][k]
    if age == 0:
        expected.append((0x400e, shape["period_index"] | (shape["mode"] << 7)))
    volume = shape["levels"][age] if age < gate else 0
    shape, age, gate = voices["Noise"][(k - 1) % LOOP]
    previous = shape["levels"][age] if age < gate and tick != 1 else 0
    if volume != previous:
        expected.append((0x400c, 0x30 | volume))
    return expected


def effect_at(tick, strikes):
    writes = []
    for start in strikes:
        if tick == start:
            writes += [(0x4006, 0x18), (0x4007, 1), (0x4004, 0x78)]
        elif tick == start + 3:
            writes += [(0x4006, 0x75), (0x4004, 0x74)]
        elif tick == start + 6:
            writes += [(0x4004, 0x30)]
    return writes
