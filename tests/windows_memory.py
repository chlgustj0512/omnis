"""Process-level Windows counters shared by standalone benchmark drivers."""
import ctypes as ct
from ctypes import wintypes as wt
import os
import subprocess
from time import perf_counter


class Counters(ct.Structure):
    _fields_=[("cb",wt.DWORD),("faults",wt.DWORD)]+[(k,ct.c_size_t) for k in (
        "peakWorkingSet","workingSet","peakPaged","paged","peakNonpaged","nonpaged","commit","peakCommit")]


query=ct.WinDLL("psapi",use_last_error=True).GetProcessMemoryInfo
query.argtypes=[wt.HANDLE,ct.POINTER(Counters),wt.DWORD]
query.restype=wt.BOOL


def measure(w,tool,args,setting=""):
    env=dict(os.environ,PATH="",OMNIS_OWNERSHIP_TEST=setting)
    start=perf_counter()
    with subprocess.Popen([tool,*args],cwd=w,env=env,stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
        try:
            out,err=p.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            raise
        elapsed=round((perf_counter()-start)*1000,3)
        info=Counters()
        info.cb=ct.sizeof(info)
        if not query(int(p._handle),ct.byref(info),info.cb):
            raise ct.WinError(ct.get_last_error())
        assert info.peakWorkingSet>0 and info.peakCommit>0
        return p.returncode,out,err,dict(ms=elapsed,peakWorkingSet=info.peakWorkingSet,peakCommit=info.peakCommit)
