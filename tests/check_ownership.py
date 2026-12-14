import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
from time import perf_counter
import json
from replay_readback import library, cli, fn, PARENT, EXE, digest, driver, read
from build_ownership import BASE, ROOT, AUDIT, CHECK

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


SIZES=(1,2,4,8)
N=5
FILE=BASE/"memory.json"


def prepare(w):
    import shutil
    shutil.copyfile(EXE,w/"omnis.exe")
    for i in range(max(SIZES)):
        library(w,"p"+str(i),31+i,many=8)


def fixture(w,n):
    lock=f"set{n}.lock"
    source=f"use{n}.omni"
    aliases=[f"P{i}" for i in range(n)]
    names=[f"p{i}.ons" for i in range(n)]
    cli(w,"lock",lock,*(a for f,k in zip(names,aliases) for a in (f,"M",k)))
    (w/source).write_bytes(fn(1,"주함수"," + ".join(f"{a}::answer()" for a in aliases)).encode())
    return ["build",source,"out.obc","--stats","--lock",lock,*(s for f in names for s in ("--library",f))]


def verify_product(w,exe,args,expected,reference,setting=""):
    target=w/args[2]
    assert not target.exists()
    status,out,err,sample=measure(w,exe,args,setting)
    assert status==0 and not err,(status,err.decode(),out[:300])
    doc=json.loads(out)
    image=digest(target)
    assert not reference or reference==image
    assert cli(w,"run",target.name,exe=exe)==expected
    target.unlink()
    return image,doc,sample


def series(w,n,timing):
    args=fixture(w,n)
    expected=str(sum(range(31,31+n)))
    reference=None
    stats,measured,checks={},{},{}
    for j in range((N if timing else 0)+1):
        for label,exe in [("before",PARENT),("after",EXE)][::(-1)**j]:
            reference,doc,sample=verify_product(w,exe,args,expected,reference)
            if not j:
                stats[label]=doc
                measured[label]=[]
            else:
                assert doc==stats[label]
                measured[label].append(sample)
    baseline=stats["before"]
    after=stats["after"].copy()
    hits=after.pop("linkedScanReuses")
    peak=after.pop("linkedScanPeakBytes")
    assert hits>1 and peak>0 and after.pop("linkedScanDiscards")==0
    after["wordReads"]+=hits
    after["wordReuses"]-=hits
    after["directRows"]+=hits
    assert after==baseline
    for mode in ("normal","full","partial"):
        _,info,_=verify_product(w,AUDIT,args,expected,reference,mode)
        keep,taken,freed,expressions=info.pop("ownership")
        assert keep==taken+freed and expressions>0
        assert info["linkedScanReuses"]==taken and info["linkedScanDiscards"]==freed
        assert info["linkedScanPeakBytes"]==peak
        assert taken=={"normal":hits,"full":0,"partial":1}[mode]
        if mode=="normal":
            assert info==stats["after"]
        checks[mode]=dict(held=keep,reused=taken,dropped=freed,expressions=expressions)
    for bad in ("foreign","extent","tail"):
        rc,out,err,_=measure(w,AUDIT,args,bad)
        assert rc==2 and not out and b"E_OWNERSHIP" in err and not (w/args[2]).exists(),(bad,rc,err)
        checks[bad]="E_OWNERSHIP"
    proof=dict(packages=n,image=reference,output=expected,heldPeakBytes=peak,checks=checks,
               reads=[stats[k]["wordReads"] for k in ("before","after")],
               inputs={p:digest(w/p) for p in (args[1],args[5],*args[7::2])})
    return proof,measured


def medians(rows):
    return {name:{k:statistics.median(s[k] for s in v) for k in ("ms","peakCommit","peakWorkingSet")}
            for name,v in rows.items()}


def run(timing):
    proof=[]
    rows=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        prepare(w)
        for n in SIZES:
            p,s=series(w,n,timing)
            proof.append(p)
            if timing:
                rows.append(dict(samples=s,median=medians(s)))
            print(n,p["checks"]["normal"],p["heldPeakBytes"],medians(s) if timing else "",flush=True)
    fixed=dict(before=digest(PARENT),after=digest(EXE),audit=digest(AUDIT),instrument=digest(CHECK),cases=proof)
    if timing:
        BASE.mkdir(exist_ok=True)
        driver.sealed(FILE,dict(format="omnis-readback-ownership/1",repeat=N,proof=fixed,times=rows))
    else:
        data=read(FILE)
        assert data["proof"]==fixed and data["repeat"]==N and len(data["times"])==len(SIZES)
        for batch in data["times"]:
            assert batch["median"]==medians(batch["samples"])
            assert set(batch["samples"])=={"before","after"}
            for group in batch["samples"].values():
                assert len(group)==N and all(min(v.values())>0 for v in group)


if __name__=="__main__":
    import sys
    if not __debug__:
        raise RuntimeError("Assertions required")
    run("--record" in sys.argv)
