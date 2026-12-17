import ctypes, subprocess, time, os
from ctypes import wintypes as w
from pathlib import Path
K=ctypes.WinDLL('kernel32',use_last_error=True)
class ENTRY(ctypes.Structure):
 _fields_=[('dwSize',w.DWORD),('cntUsage',w.DWORD),('th32ProcessID',w.DWORD),('th32DefaultHeapID',ctypes.c_size_t),('th32ModuleID',w.DWORD),('cntThreads',w.DWORD),('th32ParentProcessID',w.DWORD),('pcPriClassBase',ctypes.c_long),('dwFlags',w.DWORD),('szExeFile',w.WCHAR*260)]
K.CreateToolhelp32Snapshot.argtypes=[w.DWORD,w.DWORD]; K.CreateToolhelp32Snapshot.restype=w.HANDLE
K.Process32FirstW.argtypes=[w.HANDLE,ctypes.POINTER(ENTRY)]; K.Process32NextW.argtypes=[w.HANDLE,ctypes.POINTER(ENTRY)]
K.CloseHandle.argtypes=[w.HANDLE]
def snapshot():
 h=K.CreateToolhelp32Snapshot(2,0); e=ENTRY();e.dwSize=ctypes.sizeof(e); rows=[]
 ok=K.Process32FirstW(h,ctypes.byref(e))
 while ok:
  rows.append((e.th32ProcessID,e.th32ParentProcessID,e.szExeFile));ok=K.Process32NextW(h,ctypes.byref(e))
 K.CloseHandle(h);return rows
root=Path('.tmp/issue-893').resolve(); fixture=Path('crates/vtlxx/tests/fixtures/nes').resolve()
agent=root/'release/mesen-agent.exe'; cli=Path('target/debug/vtlxx6502.exe').resolve()
out=root/'tree-observed-output.nes'
if out.exists(): raise RuntimeError('output must be absent')
commands=[('agent',[str(agent),str(root/'fixture.nes'),'--home',str(root/'observe-home'),'--frames','500','--timeout','30']),('cli',[str(cli),str(fixture/'formal.vtl'),'--target','nes-nrom','--chr',str(fixture/'formal.chr'),'--mirroring','horizontal','-o',str(out),'--nmi','handler'])]
for label,cmd in commands:
 p=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL); seen=set();count=0
 while p.poll() is None:
  rows=snapshot(); parents={p.pid}; old=-1
  while old!=len(parents):
   old=len(parents);parents.update(pid for pid,ppid,name in rows if ppid in parents)
  seen.update((name,ppid) for pid,ppid,name in rows if pid in parents and pid!=p.pid);count+=1;time.sleep(.003)
 print(label,'status',p.wait(),'samples',count,'children',sorted(seen),flush=True)
