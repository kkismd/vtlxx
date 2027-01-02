#!/usr/bin/env python3
"""Compile the editable Switchback trio score, without a player, oracle or DAW."""
import argparse
import csv
import io
import json
import re
from pathlib import Path

VOICES = {"Pulse1": "p", "Triangle": "t", "Noise": "n"}
DUTY = {"12.5%": 0x30, "25%": 0x70, "50%": 0xB0, "75%": 0xF0}
COLUMNS = "channel bar frame note role shape span gate rest".split()


def integer(x, low, high, label):
    if type(x) is not int or not low <= x <= high:
        raise ValueError(f"{label}: expected integer {low}..{high}, got {x!r}")
    return x


def timer(note, voice):
    m = re.fullmatch(r"([A-G])([#b]?)([0-9])", note)
    if not m:
        raise ValueError(f"invalid note {note!r}")
    letter, alter, octave = m.groups()
    semi = (12 * (int(octave) + 1) + (0, 2, 4, 5, 7, 9, 11)["CDEFGAB".index(letter)]
            + {"": 0, "#": 1, "b": -1}[alter])
    divisor = 16 if voice == "Pulse1" else 32
    t = round(1789773 / (divisor * 440 * 2 ** ((semi - 69) / 12)) - 1)
    return integer(t, 8 if voice == "Pulse1" else 0, 2047, "APU timer")


def compile_score(score):
    """Return UTF-8/LF text (event CSV, UGK), assigning shape IDs in onset order."""
    loop = integer(score["loop_frames"], 1, 255 * 255, "loop_frames")
    if set(score["tracks"]) != set(VOICES):
        raise ValueError("expected exactly Pulse1, Triangle, Noise")
    tones = {}
    for name, tone in score["pulse_tones"].items():
        tones[name] = DUTY[tone["duty"]] | integer(tone["volume"], 0, 15, "pulse volume")
    hits = {}
    for name, hit in score["noise_hits"].items():
        period = integer(hit["period"], 0, 15, "noise period")
        levels = hit["levels"]
        integer(len(levels), 1, 6, "noise envelope length")
        hits[name] = (period, [integer(v, 0, 15, "noise volume") for v in levels])
    rows, arrays, counts = [], {}, []
    for voice, prefix in VOICES.items():
        events = score["tracks"][voice]
        counts.append((prefix, integer(len(events), 1, 255, f"{voice} count")))
        shapes, payloads, ids, spans, gates = {}, [], [], [], []
        frame = 0
        for i, event in enumerate(events):
            try:
                if not isinstance(event, list) or len(event) != (5 if prefix == "p" else 4):
                    raise ValueError("expected [note, span, gate, role] (+ pulse tone for Pulse1)")
                note, span, gate, role = event[:4]
                integer(span, 1, 255, "span")
                integer(gate, 1, span, "gate")
                if not isinstance(note, str) or not isinstance(role, str) or not role.strip():
                    raise ValueError("note and role must be nonempty strings")
                if prefix == "n":
                    period, env = hits[note]
                    integer(gate, 1, len(env), "gate within noise envelope")
                    payload, key = (period, env), note
                else:
                    ctrl = tones[event[4]] if prefix == "p" else None
                    payload, key = (timer(note, voice), ctrl), (note, ctrl)
                if key not in shapes:
                    shapes[key] = len(payloads)
                    payloads.append(payload)
                shape = shapes[key]
                if prefix == "n" and 6 * shape + gate > 256:
                    raise ValueError("noise envelope address does not fit a byte")
                ids.append(shape)
                spans.append(span)
                gates.append(gate)
                rows.append((voice, frame // 96 + 1, frame, note, role, shape, span, gate, span - gate))
                frame += span
            except (ValueError, KeyError, TypeError) as e:
                raise ValueError(f"{voice} event {i + 1}: {e}") from e
        if frame != loop:
            raise ValueError(f"{voice}: spans sum to {frame}, expected {loop}")
        arrays.update({prefix + "id": ids, prefix + "span": spans, prefix + "gate": gates})
        if prefix == "n":
            arrays["nperiod"] = [p for p, _ in payloads]
            arrays["nenv"] = [v for _, env in payloads for v in env + [0] * (6 - len(env))]
        else:
            arrays[prefix + "lo"] = [p & 255 for p, _ in payloads]
            arrays[prefix + "hi"] = [p >> 8 for p, _ in payloads]
            if prefix == "p":
                arrays["pctrl"] = [c for _, c in payloads]

    csv_out = io.StringIO(newline="")
    writer = csv.writer(csv_out, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows(sorted(rows, key=lambda r: (r[2], r[0])))
    ugk = ["# Original Switchback trio: immutable independent per-voice event streams."]
    ugk.extend(f"const {p}count = {n};" for p, n in counts)
    for key, values in arrays.items():
        ugk.append(f"rom {key} = {{")
        for i in range(0, len(values), 16):
            ugk.append("  " + ", ".join(map(str, values[i:i+16])) + ("," if i+16 < len(values) else ""))
        ugk.append("};")
    return csv_out.getvalue(), "\n".join(ugk) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("score", type=Path)
    parser.add_argument("--out-dir", required=True, type=Path, help="writes trio-events.csv and trio-data.ugk")
    args = parser.parse_args()
    try:
        csv_out, ugk = compile_score(json.loads(args.score.read_text(encoding="utf-8")))
        # This CSV is independent, reviewed evidence, not an export destination.
        oracle = Path(__file__).resolve().parents[3] / "tests/switchback/trio-events.csv"
        if (args.out_dir / "trio-events.csv").resolve() == oracle.resolve():
            raise ValueError("use a staging directory, not the checked-in oracle directory")
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "trio-events.csv").write_bytes(csv_out.encode("utf-8"))
        (args.out_dir / "trio-data.ugk").write_bytes(ugk.encode("utf-8"))
    except (OSError, KeyError, TypeError, ValueError, AttributeError) as e:
        parser.exit(1, f"score: {e}\n")


if __name__ == "__main__":
    main()
