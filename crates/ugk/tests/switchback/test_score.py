"""CLI checks: independent golden material, one edit, and short invalid scores."""
import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parents[1] / "examples/switchback"
MUSIC = EXAMPLE / "music"


class ScoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "out"
        self.score = json.loads((MUSIC / "score.json").read_text(encoding="utf-8"))

    def run_cli(self, out=None):
        source = self.tmp / "score.json"
        source.write_text(json.dumps(self.score), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(MUSIC / "generate.py"), str(source),
             "--out-dir", str(self.out if out is None else out)], capture_output=True, text=True,
        )

    def generated(self):
        proc = self.run_cli()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return [(self.out / name).read_bytes() for name in ("trio-events.csv", "trio-data.ugk")]

    def test_approved_and_repeatable(self):
        events, ugk = self.generated()
        self.assertEqual(ugk, (EXAMPLE / "trio-data.ugk").read_bytes())
        self.assertNotIn(b"\r", events)
        self.assertEqual(events.decode(), (HERE / "trio-events.csv").read_text(encoding="utf-8"))
        self.assertEqual(self.generated(), [events, ugk])

    def test_gate_edit(self):
        self.score["tracks"]["Pulse1"][0][2] = 16  # 17 -> 16 within an 18-frame span
        events, ugk = self.generated()
        changed = list(csv.DictReader(io.StringIO(events.decode())))
        with (HERE / "trio-events.csv").open(encoding="utf-8", newline="") as f:
            expected = list(csv.DictReader(f))
        first = next(r for r in expected if r["channel"] == "Pulse1")
        first.update(gate="16", rest="2")
        self.assertEqual(changed, expected)
        original = (EXAMPLE / "trio-data.ugk").read_bytes()
        marker = b"rom pgate = {\n  17,"
        self.assertEqual(original.count(marker), 1)
        self.assertEqual(ugk, original.replace(marker, b"rom pgate = {\n  16,"))

    def test_invalid(self):
        edits = [("Pulse1", 0, 2, 19), ("Pulse1", 0, 1, 256), ("Pulse1", 0, 4, "absent"),
                 ("Triangle", 0, 0, "invalid"), ("Noise", 0, 2, 7), ("Noise", 0, 0, "unknown")]
        for track, index, field, value in edits:
            row = self.score["tracks"][track][index]
            old = row[field]
            with self.subTest(track=track, field=field, value=value):
                row[field] = value
                p = self.run_cli()
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(f"{track} event", p.stderr)
                self.assertFalse(self.out.exists())
            row[field] = old
        self.score["tracks"]["Triangle"].pop()
        self.assertIn("spans sum", self.run_cli().stderr)

    def test_oracle_is_not_an_output(self):
        before = (HERE / "trio-events.csv").read_bytes()
        self.assertIn("oracle directory", self.run_cli(HERE).stderr)
        self.assertEqual(before, (HERE / "trio-events.csv").read_bytes())


if __name__ == "__main__":
    unittest.main()
