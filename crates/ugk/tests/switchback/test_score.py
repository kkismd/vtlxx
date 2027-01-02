"""CLI checks: independent golden material, one edit, and short invalid scores."""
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

    def small_score(self):
        # A synthetic timing fixture independent of any edit to Switchback.
        self.score = {
            "loop_frames": 12,
            "pulse_tones": {"plain": {"duty": "25%", "volume": 8}},
            "noise_hits": {"hit": {"period": 3, "levels": [8, 2]}},
            "tracks": {
                "Pulse1": [["C4", 6, 5, "lead", "plain"], ["A4", 6, 6, "answer", "plain"]],
                "Triangle": [["C3", 12, 8, "bass"]],
                "Noise": [["hit", 12, 2, "drum"]],
            },
        }

    def test_gate_edit(self):
        self.small_score()
        self.score["tracks"]["Pulse1"][0][2] = 4
        events, ugk = self.generated()
        self.assertEqual(events.decode(), (
            "channel,bar,frame,note,role,shape,span,gate,rest\n"
            "Noise,1,0,hit,drum,0,12,2,10\n"
            "Pulse1,1,0,C4,lead,0,6,4,2\n"
            "Triangle,1,0,C3,bass,0,12,8,4\n"
            "Pulse1,1,6,A4,answer,1,6,6,0\n"
        ))
        self.assertIn(b"rom pgate = {\n  4, 6\n};", ugk)
        self.assertIn(b"rom pspan = {\n  6, 6\n};", ugk)

    def test_invalid(self):
        self.small_score()
        edits = [("Pulse1", 0, 2, 7), ("Pulse1", 0, 1, 256), ("Pulse1", 0, 4, "absent"),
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
        self.score["tracks"]["Triangle"][0][1] = 11
        self.assertIn("spans sum", self.run_cli().stderr)

    def test_oracle_is_not_an_output(self):
        before = (HERE / "trio-events.csv").read_bytes()
        self.assertIn("oracle directory", self.run_cli(HERE).stderr)
        self.assertEqual(before, (HERE / "trio-events.csv").read_bytes())


if __name__ == "__main__":
    unittest.main()
