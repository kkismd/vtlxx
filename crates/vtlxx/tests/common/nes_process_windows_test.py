import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import nes_process_windows as p


def child():
    mode = sys.argv[2]
    if mode == 'io':
        print(json.dumps([sys.argv[3:], os.environ.get('TEST_VALUE'), sys.stdin.read()]), flush=True)
        print('stderr', file=sys.stderr, flush=True)
        sys.exit(7)
    if mode == 'handle':
        flags = w.DWORD()
        get_info = p.api('GetHandleInformation', [w.HANDLE, c.POINTER(w.DWORD)])
        try:
            valid = bool(get_info(w.HANDLE(int(sys.argv[3])), c.byref(flags)))
        except OSError:
            valid = False
        print(int(valid), flush=True)
    if mode == 'exit':
        import ctypes
        ctypes.windll.kernel32.ExitProcess(int(sys.argv[3]))
    if mode == 'sleep':
        time.sleep(30)
    if mode == 'marker':
        Path(sys.argv[3]).write_text('ran')
    if mode == 'tree':
        import subprocess
        root = Path(sys.argv[3])
        proc = subprocess.Popen([sys.executable, __file__, 'child', 'leaf', str(root)])
        (root / 'parent').write_text(str(os.getpid()))
        while not (root / 'ready').exists():
            time.sleep(.01)
        while not (root / 'observed').exists():
            time.sleep(.01)
        if sys.argv[4] == 'residual':
            return
        time.sleep(30)
    if mode == 'leaf':
        root = Path(sys.argv[3])
        (root / 'leaf').write_text(str(os.getpid()))
        (root / 'ready').write_text('ready')
        time.sleep(30)


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='試験 space ')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = open(self.root / 'out', 'w+b')
        self.err = open(self.root / 'err', 'w+b')
        self.addCleanup(self.out.close)
        self.addCleanup(self.err.close)

    def run_child(self, *args, timeout=5, env=None):
        return p.execute_windows([sys.executable, __file__, 'child', *args], self.out, self.err, timeout, env)

    def test_io_and_exit(self):
        env = dict(os.environ, TEST_VALUE='日本語')
        args = ['space here', '日本語', '', 'quote"x', 'slash\\\\']
        self.assertEqual(self.run_child('io', *args, env=env), 7)
        self.out.seek(0)
        self.assertEqual(json.loads(self.out.read()), [args, '日本語', ''])
        self.err.seek(0)
        self.assertEqual(self.err.read(), b'stderr\r\n')
        self.assertFalse(self.out.closed)
        self.out.close()
        with open(self.root / 'out', 'rb') as f:
            self.assertTrue(f.read())

    def test_success_and_missing(self):
        self.assertEqual(self.run_child('marker', str(self.root / 'm')), 0)
        with self.assertRaises(p.WindowsProcessError) as cm:
            p.execute_windows([str(self.root / 'missing.exe')], self.out, self.err, 1)
        self.assertEqual(cm.exception.kind, 'environment')

    def test_exit_259_and_inherited_environment(self):
        self.assertEqual(self.run_child('exit', '259'), 259)
        self.assertEqual(self.run_child('io'), 7)
        self.out.seek(0)
        self.assertEqual(json.loads(self.out.read())[1], os.environ.get('TEST_VALUE'))

    def test_unrelated_inheritable_handle_is_excluded(self):
        create_event = p.api('CreateEventW', [c.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR], w.HANDLE)
        set_info = p.api('SetHandleInformation', [w.HANDLE, w.DWORD, w.DWORD])
        event = create_event(None, True, False, None)
        p.checked(event, 'CreateEventW')
        try:
            p.checked(set_info(event, 1, 1), 'SetHandleInformation')
            self.assertEqual(self.run_child('handle', str(event)), 0)
            self.out.seek(0)
            self.assertEqual(self.out.read(), b'0\r\n')
        finally:
            p.CloseHandle(event)

    def test_invalid_input(self):
        for command, timeout, env in [([], 1, None), ([sys.executable, 'a\0b'], 1, None), ([sys.executable], float('inf'), None), ([sys.executable], 1, {'bad=key': 'v'})]:
            with self.subTest(command=command, timeout=timeout, env=env):
                with self.assertRaises(p.WindowsProcessError) as cm:
                    p.execute_windows(command, self.out, self.err, timeout, env)
                self.assertEqual(cm.exception.kind, 'environment')

    def test_suspended_failures(self):
        for name in ('AssignProcessToJobObject', 'ResumeThread'):
            marker = self.root / name
            captured = []
            original = p.AssignProcessToJobObject
            def capture(job, process):
                duplicate = w.HANDLE()
                current = p.GetCurrentProcess()
                p.checked(p.DuplicateHandle(current, process, current, c.byref(duplicate), 0, False, 2), 'DuplicateHandle')
                captured.append(duplicate)
                return 0 if name == 'AssignProcessToJobObject' else original(job, process)
            try:
                with self.subTest(name=name), mock.patch.object(p, 'AssignProcessToJobObject', side_effect=capture):
                    with mock.patch.object(p, 'ResumeThread', return_value=0xffffffff) if name == 'ResumeThread' else mock.patch.object(p, 'ResumeThread', wraps=p.ResumeThread):
                        with self.assertRaises(p.WindowsProcessError) as cm:
                            self.run_child('marker', str(marker))
                    self.assertEqual(cm.exception.kind, 'environment')
                    self.assertFalse(marker.exists())
                    self.assertFalse(self.out.closed)
                    self.assertEqual(len(captured), 1)
                    self.assertTrue(p.wait(captured[0], 0))
            finally:
                for handle in captured:
                    p.CloseHandle(handle)

    def test_job_setup_failure(self):
        with mock.patch.object(p, 'SetInformationJobObject', return_value=0):
            with self.assertRaises(p.WindowsProcessError) as cm:
                self.run_child('marker', str(self.root / 'marker'))
        self.assertEqual(cm.exception.kind, 'environment')
        self.assertFalse((self.root / 'marker').exists())

    def test_cleanup_observation_failure(self):
        original = p.active
        calls = 0
        def fail_once(job):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise OSError('injected observation failure')
            return original(job)
        with mock.patch.object(p, 'active', side_effect=fail_once):
            with self.assertRaises(p.WindowsProcessError) as cm:
                self.run_child('marker', str(self.root / 'm'))
        self.assertEqual(cm.exception.kind, 'cleanup_failed')
        self.assertGreaterEqual(calls, 2)

    def test_unexpected_exception_is_rethrown_after_recovery(self):
        original_wait = p.wait
        calls = 0
        def interrupt_once(handle, seconds):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError('injected interruption')
            return original_wait(handle, seconds)
        with mock.patch.object(p, 'wait', side_effect=interrupt_once):
            with self.assertRaisesRegex(RuntimeError, 'injected interruption'):
                self.run_child('sleep')
        self.assertGreaterEqual(calls, 2)

    def test_timeout_cleanup_observation_failure(self):
        captured = []
        original_assign = p.AssignProcessToJobObject
        def capture(job, process):
            duplicate = w.HANDLE()
            current = p.GetCurrentProcess()
            p.checked(p.DuplicateHandle(current, process, current, c.byref(duplicate), 0, False, 2), 'DuplicateHandle')
            captured.append(duplicate)
            return original_assign(job, process)
        try:
            with mock.patch.object(p, 'AssignProcessToJobObject', side_effect=capture), mock.patch.object(p, 'active', side_effect=OSError('injected query failure')):
                with self.assertRaises(p.WindowsProcessError) as cm:
                    self.run_child('sleep', timeout=.3)
            self.assertEqual(cm.exception.kind, 'cleanup_failed')
            self.assertIn('process exceeded', str(cm.exception))
            self.assertIn('injected query failure', str(cm.exception))
            self.assertEqual(len(captured), 1)
            self.assertTrue(p.wait(captured[0], 5))
        finally:
            for handle in captured:
                p.CloseHandle(handle)

    def test_tree_cleanup(self):
        open_process = p.api('OpenProcess', [w.DWORD, w.BOOL, w.DWORD], w.HANDLE)
        for mode, expected in [('timeout', 'external_timeout'), ('residual', 'residual_processes')]:
            root = self.root / mode
            root.mkdir()
            observed = []
            done = threading.Event()
            def observe():
                end = time.monotonic() + 10
                while time.monotonic() < end and not done.is_set():
                    if all((root / n).exists() for n in ('parent', 'leaf', 'ready')):
                        for name in ('parent', 'leaf'):
                            handle = open_process(0x100000, False, int((root / name).read_text()))
                            if handle:
                                observed.append(handle)
                        if len(observed) == 2:
                            (root / 'observed').write_text('observed')
                        return
                    time.sleep(.005)
            observer = threading.Thread(target=observe)
            observer.start()
            try:
                with self.assertRaises(p.WindowsProcessError) as cm:
                    self.run_child('tree', str(root), mode, timeout=2)
                self.assertEqual(cm.exception.kind, expected)
            finally:
                done.set()
                observer.join()
            try:
                self.assertEqual(len(observed), 2)
                for handle in observed:
                    self.assertTrue(p.wait(handle, 5))
            finally:
                for handle in observed:
                    p.CloseHandle(handle)

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'child':
        child()
    else:
        unittest.main()
