import json
import msvcrt
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from nes_process_windows import WindowsProcessError, execute_windows


def lock_byte(stream):
    stream.seek(0)
    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)


def unlock_byte(stream):
    stream.seek(0)
    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def fixture():
    mode = sys.argv[2]
    if mode == 'io':
        code, *args = sys.argv[3:]
        print(json.dumps([args, os.environ['VTLXX_TEST_VALUE'], sys.stdin.read()]), flush=True)
        print('independent stderr', file=sys.stderr, flush=True)
        return int(code)
    if mode == 'probe':
        with open(sys.argv[3], 'r+b') as stream:
            try:
                lock_byte(stream)
            except OSError:
                return 23
            unlock_byte(stream)
            return 0
    root = Path(sys.argv[3])
    if mode == 'child':
        with open(root / 'child.lock', 'r+b') as stream:
            lock_byte(stream)
            (root / 'child.ready').write_text('ready', encoding='utf-8')
            time.sleep(30)
        return 0
    if mode == 'parent':
        with open(root / 'parent.lock', 'r+b') as stream:
            lock_byte(stream)
            (root / 'parent.ready').write_text('ready', encoding='utf-8')
            subprocess.Popen([sys.executable, __file__, 'fixture', 'child', str(root)])
            deadline = time.monotonic() + 4
            while not (root / 'child.ready').exists():
                if time.monotonic() >= deadline:
                    return 2
                time.sleep(.01)
            if sys.argv[4] == 'timeout':
                time.sleep(30)
        return 0
    raise ValueError(mode)


class WindowsProcessTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix='vtlxx 試験 space '))
        self.addCleanup(self.cleanup_directory)
        self.stdout = open(self.root / 'stdout', 'w+b')
        self.stderr = open(self.root / 'stderr', 'w+b')
        self.addCleanup(self.stderr.close)
        self.addCleanup(self.stdout.close)

    def cleanup_directory(self):
        try:
            shutil.rmtree(self.root)
        except OSError as exc:
            print(f'fixture directory retained: {self.root}: {exc}', file=sys.stderr)

    def execute(self, *args, timeout=5, env=None):
        command = [sys.executable, __file__, 'fixture', *args]
        return execute_windows(command, self.stdout, self.stderr, timeout, env)

    def prepare_locks(self):
        for name in ('parent', 'child'):
            (self.root / f'{name}.lock').write_bytes(b'x')

    def assert_lock_available(self, name):
        with open(self.root / f'{name}.lock', 'r+b') as stream:
            lock_byte(stream)
            unlock_byte(stream)

    def test_external_command(self):
        args = ['space here', '日本語', '', 'quote"x', 'backslash\\\\']
        env = dict(os.environ, VTLXX_TEST_VALUE='環境 value')
        for code in (0, 7):
            with self.subTest(code=code):
                for stream in (self.stdout, self.stderr):
                    stream.seek(0)
                    stream.truncate()
                self.assertEqual(self.execute('io', str(code), *args, env=env), code)
                self.assertFalse(self.stdout.closed)
                self.assertFalse(self.stderr.closed)
                self.stdout.seek(0)
                self.stderr.seek(0)
                self.assertEqual(json.loads(self.stdout.read()), [args, '環境 value', ''])
                self.assertEqual(self.stderr.read(), b'independent stderr\r\n')
        self.stdout.close()
        self.stderr.close()
        with open(self.root / 'stdout', 'rb') as stdout, open(self.root / 'stderr', 'rb') as stderr:
            self.assertEqual(json.loads(stdout.read()), [args, '環境 value', ''])
            self.assertEqual(stderr.read(), b'independent stderr\r\n')

    def test_start_failure(self):
        with self.assertRaises(WindowsProcessError) as cm:
            execute_windows([str(self.root / 'missing.exe')], self.stdout, self.stderr, 5)
        self.assertEqual(cm.exception.kind, 'environment')

    def test_timeout_reclaims_parent_and_child(self):
        self.prepare_locks()
        # Verify that another process cannot acquire a byte locked by this one.
        with open(self.root / 'parent.lock', 'r+b') as stream:
            lock_byte(stream)
            try:
                probe = subprocess.run([sys.executable, __file__, 'fixture', 'probe', str(self.root / 'parent.lock')], timeout=5)
                self.assertEqual(probe.returncode, 23, 'cross-process lock conflict not observed')
            finally:
                unlock_byte(stream)
        started = time.monotonic()
        with self.assertRaises(WindowsProcessError) as cm:
            self.execute('parent', str(self.root), 'timeout', timeout=5)
        elapsed = time.monotonic() - started
        self.assertEqual(cm.exception.kind, 'external_timeout')
        self.assertLess(elapsed, 25, 'fixture could have exited naturally')
        self.assertTrue((self.root / 'parent.ready').exists())
        self.assertTrue((self.root / 'child.ready').exists())
        self.assert_lock_available('parent')
        self.assert_lock_available('child')

    def test_parent_exit_reclaims_child(self):
        self.prepare_locks()
        started = time.monotonic()
        with self.assertRaises(WindowsProcessError) as cm:
            self.execute('parent', str(self.root), 'residual', timeout=5)
        elapsed = time.monotonic() - started
        self.assertEqual(cm.exception.kind, 'residual_processes')
        self.assertLess(elapsed, 25, 'fixture could have exited naturally')
        self.assertTrue((self.root / 'child.ready').exists())
        self.assert_lock_available('child')


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'fixture':
        sys.exit(fixture())
    unittest.main()
