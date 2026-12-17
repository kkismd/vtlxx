"""Research-only adapter; production tests and assertions remain unchanged."""
import ctypes
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time

COMMON = Path('crates/vtlxx/tests/common').resolve()
sys.path.insert(0, str(COMMON))
import nes_runner

k = ctypes.WinDLL('kernel32', use_last_error=True)
k.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
k.CreateJobObjectW.restype = ctypes.c_void_p
k.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
k.AssignProcessToJobObject.restype = ctypes.c_int
k.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
k.TerminateJobObject.restype = ctypes.c_int
k.CloseHandle.argtypes = [ctypes.c_void_p]
k.CloseHandle.restype = ctypes.c_int

def execute(command, directory, timeout, env=None):
    directory = Path(directory)
    job = k.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        with (directory/'stdout.jsonl').open('wb') as out, (directory/'stderr.log').open('wb') as err:
            try:
                process = subprocess.Popen(command, stdout=out, stderr=err, env=env)
            except OSError as error:
                raise nes_runner.RunFailure('environment', f'cannot start {command[0]}: {error}', directory) from error
            if not k.AssignProcessToJobObject(job, int(process._handle)):
                code = ctypes.get_last_error()
                process.kill(); process.wait()
                raise ctypes.WinError(code)
            try:
                return process.wait(timeout=timeout)
            except subprocess.TimeoutExpired as error:
                if not k.TerminateJobObject(job, 1):
                    raise ctypes.WinError(ctypes.get_last_error())
                process.wait()
                raise nes_runner.RunFailure('external_timeout', f'external timeout after {timeout}s', directory) from error
    finally:
        k.CloseHandle(job)

nes_runner.execute = execute

# Keep run() and all protocol assertions, only let its executable be argv.
source = (COMMON/'nes_runner.py').read_text(encoding='utf-8')
source = source[source.index('def run('):]
source = source.replace('command = [str(binary), str(rom),', 'command = ([str(p) for p in binary] if isinstance(binary, list) else [str(binary)]) + [str(rom),')
exec(compile(source, str(COMMON/'nes_runner.py'), 'exec'), nes_runner.__dict__)

def main():
 if sys.argv[1] == 'fixtures':
    import nes_checks
    # Its self-test fake is a Python script on Windows, invoked without a shell.
    src = (COMMON/'nes_checks.py').read_text(encoding='utf-8')
    src = src.replace('run(fake, root / "rom"', 'run([sys.executable, str(fake)], root / "rom"')
    exec(compile(src, str(COMMON/'nes_checks.py'), 'exec'), nes_checks.__dict__)
    start = time.monotonic()
    nes_checks.main()
 else:
    script = COMMON / ('nes_' + sys.argv[1] + '.py')
    sys.argv = [str(script), str(Path('target/debug/vtlxx6502.exe').resolve())]
    start = time.monotonic()
    runpy.run_path(str(script), run_name='__main__')
 print(f'PROBE_SECONDS={time.monotonic()-start:.3f}', flush=True)

if __name__ == '__main__':
    main()
