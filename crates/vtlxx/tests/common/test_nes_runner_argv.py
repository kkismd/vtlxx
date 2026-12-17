"""Check agent command construction without launching an emulator."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import nes_runner


class AgentArgvTests(unittest.TestCase):
    def test_single_path_and_explicit_prefix(self):
        for binary, expected in [
            ("agent path/日本語", ["agent path/日本語"]),
            (Path("agent path"), [str(Path("agent path"))]),
            ([sys.executable, Path("fake agent.py")], [sys.executable, "fake agent.py"]),
        ]:
            with self.subTest(binary=binary), patch.object(nes_runner, "execute", side_effect=RuntimeError) as execute:
                with self.assertRaises(RuntimeError):
                    nes_runner.run(binary, "rom path", "lua path", 12, marker="done")
                command = execute.call_args.args[0]
                self.assertEqual(command[:len(expected)], expected)
                self.assertEqual(command[len(expected)], "rom path")
                self.assertIn("lua path", command)


if __name__ == "__main__":
    unittest.main()
