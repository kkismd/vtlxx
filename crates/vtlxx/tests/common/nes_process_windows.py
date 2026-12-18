import ctypes as c
from ctypes import wintypes as w
import math
import msvcrt
import os
import subprocess
import time

k = c.WinDLL('kernel32', use_last_error=True)
SIZE = c.c_size_t
HANDLE = w.HANDLE
DWORD = w.DWORD
BOOL = w.BOOL

class BASIC_LIMIT(c.Structure):
    _fields_ = [('PerProcessUserTimeLimit', c.c_longlong), ('PerJobUserTimeLimit', c.c_longlong), ('LimitFlags', DWORD), ('MinimumWorkingSetSize', SIZE), ('MaximumWorkingSetSize', SIZE), ('ActiveProcessLimit', DWORD), ('Affinity', SIZE), ('PriorityClass', DWORD), ('SchedulingClass', DWORD)]

class IO_COUNTERS(c.Structure):
    _fields_ = [(n, c.c_ulonglong) for n in ('ReadOperationCount', 'WriteOperationCount', 'OtherOperationCount', 'ReadTransferCount', 'WriteTransferCount', 'OtherTransferCount')]

class EXTENDED_LIMIT(c.Structure):
    _fields_ = [('BasicLimitInformation', BASIC_LIMIT), ('IoInfo', IO_COUNTERS), ('ProcessMemoryLimit', SIZE), ('JobMemoryLimit', SIZE), ('PeakProcessMemoryUsed', SIZE), ('PeakJobMemoryUsed', SIZE)]

class ACCOUNTING(c.Structure):
    _fields_ = [('TotalUserTime', c.c_longlong), ('TotalKernelTime', c.c_longlong), ('ThisPeriodTotalUserTime', c.c_longlong), ('ThisPeriodTotalKernelTime', c.c_longlong), ('TotalPageFaultCount', DWORD), ('TotalProcesses', DWORD), ('ActiveProcesses', DWORD), ('TotalTerminatedProcesses', DWORD)]

class STARTUPINFO(c.Structure):
    _fields_ = [('cb', DWORD), ('lpReserved', w.LPWSTR), ('lpDesktop', w.LPWSTR), ('lpTitle', w.LPWSTR), ('dwX', DWORD), ('dwY', DWORD), ('dwXSize', DWORD), ('dwYSize', DWORD), ('dwXCountChars', DWORD), ('dwYCountChars', DWORD), ('dwFillAttribute', DWORD), ('dwFlags', DWORD), ('wShowWindow', w.WORD), ('cbReserved2', w.WORD), ('lpReserved2', c.POINTER(c.c_byte)), ('hStdInput', HANDLE), ('hStdOutput', HANDLE), ('hStdError', HANDLE)]

class STARTUPINFOEX(c.Structure):
    _fields_ = [('StartupInfo', STARTUPINFO), ('lpAttributeList', c.c_void_p)]

class PROCESS_INFORMATION(c.Structure):
    _fields_ = [('hProcess', HANDLE), ('hThread', HANDLE), ('dwProcessId', DWORD), ('dwThreadId', DWORD)]

def api(name, args, result=BOOL):
    f = getattr(k, name)
    f.argtypes, f.restype = args, result
    return f

CreateJobObjectW = api('CreateJobObjectW', [c.c_void_p, w.LPCWSTR], HANDLE)
SetInformationJobObject = api('SetInformationJobObject', [HANDLE, c.c_int, c.c_void_p, DWORD])
QueryInformationJobObject = api('QueryInformationJobObject', [HANDLE, c.c_int, c.c_void_p, DWORD, c.c_void_p])
TerminateJobObject = api('TerminateJobObject', [HANDLE, w.UINT])
GetCurrentProcess = api('GetCurrentProcess', [], HANDLE)
DuplicateHandle = api('DuplicateHandle', [HANDLE, HANDLE, HANDLE, c.POINTER(HANDLE), DWORD, BOOL, DWORD])
InitializeProcThreadAttributeList = api('InitializeProcThreadAttributeList', [c.c_void_p, DWORD, DWORD, c.POINTER(SIZE)])
UpdateProcThreadAttribute = api('UpdateProcThreadAttribute', [c.c_void_p, DWORD, SIZE, c.c_void_p, SIZE, c.c_void_p, c.c_void_p])
DeleteProcThreadAttributeList = api('DeleteProcThreadAttributeList', [c.c_void_p], None)
CreateProcessW = api('CreateProcessW', [w.LPCWSTR, w.LPWSTR, c.c_void_p, c.c_void_p, BOOL, DWORD, c.c_void_p, w.LPCWSTR, c.POINTER(STARTUPINFOEX), c.POINTER(PROCESS_INFORMATION)])
AssignProcessToJobObject = api('AssignProcessToJobObject', [HANDLE, HANDLE])
ResumeThread = api('ResumeThread', [HANDLE], DWORD)
TerminateProcess = api('TerminateProcess', [HANDLE, w.UINT])
WaitForSingleObject = api('WaitForSingleObject', [HANDLE, DWORD], DWORD)
GetExitCodeProcess = api('GetExitCodeProcess', [HANDLE, c.POINTER(DWORD)])
CloseHandle = api('CloseHandle', [HANDLE])

class WindowsProcessError(Exception):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind

def checked(ok, name):
    if not ok:
        code = c.get_last_error()
        raise OSError(code, f'{name} failed (Win32 error {code})')

def active(job):
    info = ACCOUNTING()
    checked(QueryInformationJobObject(job, 1, c.byref(info), c.sizeof(info), None), 'QueryInformationJobObject')
    return info.ActiveProcesses

def wait(handle, seconds):
    ms = math.ceil(min(0xfffffffe / 1000, max(0, seconds)) * 1000)
    result = WaitForSingleObject(handle, ms)
    if result == 0xffffffff:
        checked(False, 'WaitForSingleObject')
    if result not in (0, 258):
        raise OSError(f'WaitForSingleObject returned {result}')
    return result == 0

def recover(job, process, assigned):
    deadline = time.monotonic() + 5
    if assigned:
        checked(TerminateJobObject(job, 1), 'TerminateJobObject')
    else:
        checked(TerminateProcess(process, 1), 'TerminateProcess')
    if not wait(process, max(0, deadline - time.monotonic())):
        raise OSError('process did not terminate within cleanup deadline')
    if assigned:
        while active(job):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OSError('job did not empty within cleanup deadline')
            time.sleep(min(.02, remaining))

def execute_windows(command, stdout, stderr, timeout, env=None):
    job = process = thread = None
    handles = []
    attr = None
    attr_initialized = False
    nul = None
    assigned = False
    settled = False
    result = None
    failure = None
    try:
        try:
            if not command or isinstance(command, (str, bytes, os.PathLike)):
                raise ValueError('command must be a nonempty argv sequence')
            argv = [os.fspath(x) for x in command]
            if any(not isinstance(x, str) or '\0' in x for x in argv) or not argv[0]:
                raise ValueError('invalid command argument')
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError('timeout must be finite and positive')
            command_line = c.create_unicode_buffer(subprocess.list2cmdline(argv))
            environment = None
            if env is not None:
                pairs = []
                seen = set()
                for key, value in env.items():
                    if not isinstance(key, str) or not isinstance(value, str) or not key or '=' in key or '\0' in key or '\0' in value or key.upper() in seen:
                        raise ValueError('invalid environment mapping')
                    seen.add(key.upper())
                    pairs.append((key, value))
                block = '\0'.join(f'{key}={value}' for key, value in sorted(pairs, key=lambda p: p[0].upper())) + '\0\0'
                environment = c.create_unicode_buffer(block)
            job = CreateJobObjectW(None, None)
            checked(job, 'CreateJobObjectW')
            limits = EXTENDED_LIMIT()
            limits.BasicLimitInformation.LimitFlags = 0x2000
            checked(SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits)), 'SetInformationJobObject')
            nul = open(os.devnull, 'rb')
            current = GetCurrentProcess()
            for stream in (nul, stdout, stderr):
                dup = HANDLE()
                checked(DuplicateHandle(current, HANDLE(msvcrt.get_osfhandle(stream.fileno())), current, c.byref(dup), 0, True, 2), 'DuplicateHandle')
                handles.append(dup)
            size = SIZE()
            InitializeProcThreadAttributeList(None, 1, 0, c.byref(size))
            if not size.value:
                checked(False, 'InitializeProcThreadAttributeList(size)')
            attr = c.create_string_buffer(size.value)
            checked(InitializeProcThreadAttributeList(attr, 1, 0, c.byref(size)), 'InitializeProcThreadAttributeList')
            attr_initialized = True
            handle_array = (HANDLE * 3)(*[h.value for h in handles])
            checked(UpdateProcThreadAttribute(attr, 0, 0x20002, handle_array, c.sizeof(handle_array), None, None), 'UpdateProcThreadAttribute')
            startup = STARTUPINFOEX()
            startup.StartupInfo.cb = c.sizeof(startup)
            startup.StartupInfo.dwFlags = 0x100
            startup.StartupInfo.hStdInput, startup.StartupInfo.hStdOutput, startup.StartupInfo.hStdError = handles
            startup.lpAttributeList = c.cast(attr, c.c_void_p)
            pi = PROCESS_INFORMATION()
            checked(CreateProcessW(None, command_line, None, None, True, 0x4 | 0x80000 | (0x400 if env is not None else 0), environment, None, c.byref(startup), c.byref(pi)), 'CreateProcessW')
            process, thread = pi.hProcess, pi.hThread
            DeleteProcThreadAttributeList(attr)
            attr_initialized = False
            while handles:
                handle = handles.pop()
                if not CloseHandle(handle):
                    code = c.get_last_error()
                    raise WindowsProcessError('cleanup_failed', f'CloseHandle(inherited duplicate) failed (Win32 error {code})')
            try:
                nul.close()
            except Exception as exc:
                nul = None
                raise WindowsProcessError('cleanup_failed', f'NUL close: {exc!r}') from exc
            nul = None
            checked(AssignProcessToJobObject(job, process), 'AssignProcessToJobObject')
            assigned = True
            previous = ResumeThread(thread)
            if previous == 0xffffffff:
                checked(False, 'ResumeThread')
            if previous != 1:
                raise OSError(f'ResumeThread returned unexpected suspend count {previous}')
            deadline = time.monotonic() + timeout
            closed_thread, thread = thread, None
            if not CloseHandle(closed_thread):
                code = c.get_last_error()
                raise WindowsProcessError('cleanup_failed', f'CloseHandle(thread) failed (Win32 error {code})')
        except WindowsProcessError:
            raise
        except Exception as exc:
            raise WindowsProcessError('environment', str(exc)) from exc
        while not wait(process, max(0, deadline - time.monotonic())):
            if time.monotonic() >= deadline:
                raise WindowsProcessError('external_timeout', 'process exceeded its deadline')
        code = DWORD()
        checked(GetExitCodeProcess(process, c.byref(code)), 'GetExitCodeProcess')
        if active(job):
            raise WindowsProcessError('residual_processes', 'child processes remain after parent exited')
        settled = True
        result = code.value
    except BaseException as exc:
        failure = exc
        if process and not settled:
            try:
                recover(job, process, assigned)
            except BaseException as cleanup:
                failure = WindowsProcessError('cleanup_failed', f'{exc!r}; cleanup: {cleanup!r}')
                failure.__cause__ = exc
        if not isinstance(failure, WindowsProcessError) and isinstance(failure, Exception):
            failure = WindowsProcessError('cleanup_failed', f'process management: {failure!r}')
    finally:
        errors = []
        if attr_initialized:
            DeleteProcThreadAttributeList(attr)
        for handle in handles + [thread, process, job]:
            if handle and not CloseHandle(handle):
                errors.append(f'CloseHandle failed (Win32 error {c.get_last_error()})')
        if nul is not None:
            try:
                nul.close()
            except Exception as exc:
                errors.append(f'NUL close: {exc!r}')
        if errors:
            prior = failure
            failure = WindowsProcessError('cleanup_failed', f'{prior!r}; ' + '; '.join(errors))
            failure.__cause__ = prior
    if failure:
        raise failure
    return result
