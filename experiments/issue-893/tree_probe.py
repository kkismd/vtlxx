import ctypes, os, subprocess, sys, time
from pathlib import Path
import portable_probe as probe

root = Path('.tmp/issue-893/tree probe 日本語').resolve()
root.mkdir(exist_ok=True)
pidfile = root/'child.pid'
child_code = 'import time;time.sleep(60)'
parent_code = 'import subprocess,sys,time,pathlib;p=subprocess.Popen([sys.executable,"-c",sys.argv[2]]);pathlib.Path(sys.argv[1]).write_text(str(p.pid));print("parent-start",flush=True);time.sleep(60)'
command = [sys.executable, '-c', parent_code, str(pidfile), child_code]
k = ctypes.WinDLL('kernel32',use_last_error=True)
k.OpenProcess.argtypes = [ctypes.c_uint,ctypes.c_int,ctypes.c_uint]; k.OpenProcess.restype = ctypes.c_void_p
k.WaitForSingleObject.argtypes = [ctypes.c_void_p,ctypes.c_uint]; k.WaitForSingleObject.restype = ctypes.c_uint
k.CloseHandle.argtypes = [ctypes.c_void_p]
def running(pid):
    h=k.OpenProcess(0x100000,False,pid)
    if not h: return False
    status=k.WaitForSingleObject(h,0); k.CloseHandle(h)
    return status == 0x102

try:
    probe.execute(command,root,2)
    raise AssertionError('timeout not raised')
except probe.nes_runner.RunFailure as e:
    assert e.kind == 'external_timeout', e
    pid=int(pidfile.read_text())
    for i in range(50):
        if not running(pid): break
        time.sleep(.1)
    assert not running(pid), f'job child {pid} remains'
    assert 'parent-start' in (root/'stdout.jsonl').read_text()
    with (root/'stdout.jsonl').open('ab') as f: f.write(b'handle-reopened\n')
    print('job timeout: parent waited, descendant terminated:',pid, 'log reopened')

pidfile.unlink()
p=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    for i in range(100):
        if pidfile.exists(): break
        time.sleep(.05)
    pid=int(pidfile.read_text())
    p.kill(); p.wait()
    assert running(pid), 'direct child termination unexpectedly removed descendant'
    print('direct kill: descendant survives:', pid)
finally:
    if p.poll() is None: p.kill(); p.wait()
    if pidfile.exists():
        pid=int(pidfile.read_text())
        if running(pid): os.kill(pid, 9)
        for i in range(50):
            if not running(pid): break
            time.sleep(.1)
        assert not running(pid), f'cleanup failed for {pid}'
        print('direct kill experiment descendant cleaned')
