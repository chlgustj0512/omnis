"""Process lifetime peaks from Windows, with paired alternating start order."""
from build_dense import ROOT,BIN,BASE,PARENT,digest,BUILD
from check_frames import read,driver
from large_dense import EXAMPLE,length_program,HUGE
from statistics import median
from pathlib import Path
from tempfile import TemporaryDirectory
import sys,subprocess,json
import ctypes as ct
from ctypes import wintypes as wt
import time,os

class Usage(ct.Structure):
    _fields_=[("cb",wt.DWORD),("faults",wt.DWORD)]+[(name,ct.c_size_t) for name in
              ("peak","working","poolPeak","pool","nonpagedPeak","nonpaged","commit","commitPeak")]
read_usage=ct.WinDLL("psapi",use_last_error=True).GetProcessMemoryInfo
read_usage.argtypes=[wt.HANDLE,ct.POINTER(Usage),wt.DWORD]
read_usage.restype=wt.BOOL

def run_profile(args):
    t=time.perf_counter_ns()
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,stdin=subprocess.DEVNULL,
                          env=dict(os.environ,PATH="")) as child:
        try:
            stdout,stderr=child.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            raise
        dt=round((time.perf_counter_ns()-t)/1e6,3)
        usage=Usage()
        usage.cb=ct.sizeof(usage)
        if not read_usage(int(child._handle),ct.byref(usage),usage.cb):
            raise ct.WinError(ct.get_last_error())
        assert usage.peak>0 and usage.commitPeak>0
        return (dict(ms=dt,peakWorking=usage.peak,peakCommit=usage.commitPeak,code=child.returncode),
                stdout.decode().strip(),stderr.decode().strip())


def test():
    rows=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as name:
        w=Path(name)
        for key,n,repeats in [("numbers",50000,8),("small",1024,6),("medium",65536,4),
                              ("half",524288,4),("full",HUGE,2)]:
            source=EXAMPLE
            if key!="numbers":
                source=w/f"{key}.omni"
                source.write_bytes(length_program(n))
            samples=[[],[]]
            for i in range(repeats):
                for j in (i%2,1-i%2):
                    tool=(PARENT,BIN)[j]
                    image=w/f"{key}-{i}-{j}.elf"
                    args=[tool,"run",source,"마지막"] if key=="numbers" else [tool,"build",source,image,"--rv64"]
                    stats,out,err=run_profile(args)
                    if key=="full" and j==0:
                        assert stats["code"] and not image.exists() and "E_RESOURCE" in err and not out
                        stats["error"]="E_RESOURCE"
                    else:
                        assert stats["code"]==0 and not err
                        if key=="numbers":
                            assert out=="있음(50000)"
                        else:
                            assert json.loads(out)["bytes"]==image.stat().st_size
                            stats["file"]=digest(image)
                    samples[j].append(stats)
            row=dict(key=key,n=n,source=digest(source),samples=samples)
            for field in ("ms","peakWorking","peakCommit"):
                row[field]=[median([x[field] for x in group]) for group in samples]
            rows.append(row)
            print(key,row["ms"],row["peakWorking"],row["peakCommit"],flush=True)
    return dict(compilers=[digest(PARENT),digest(BIN)],bytes=[f.stat().st_size for f in [PARENT,BIN]],rows=rows)


def check(data):
    assert data["compilers"]==[digest(PARENT),digest(BIN)]
    assert data["bytes"]==[f.stat().st_size for f in [PARENT,BIN]]
    import hashlib
    cases=read(BASE/"large.json")["edges"]
    for row,(key,n,count) in zip(data["rows"],[("numbers",50000,8),("small",1024,6),("medium",65536,4),
                                               ("half",524288,4),("full",HUGE,2)],strict=True):
        assert (key,n)==(row["key"],row["n"])
        assert row["source"]==(digest(EXAMPLE) if key=="numbers" else hashlib.sha256(length_program(n)).hexdigest())
        for field in ("ms","peakWorking","peakCommit"):
            assert row[field]==[median([v[field] for v in samples]) for samples in row["samples"]]
            assert all(v[field]>0 for group in row["samples"] for v in group)
        a,b=row["samples"]
        assert len(a)==len(b)==count
        assert all(x["code"]==0 for x in b)
        if key=="full":
            assert all(x["code"] and x["error"]=="E_RESOURCE" for x in a)
            assert all(x["file"]==cases[2]["after"] for x in b)
        else:
            assert all(x["code"]==0 for x in a)
            if key!="numbers":
                assert len({x["file"] for x in a+b})==1
                if key=="half":
                    assert a[0]["file"]==cases[0]["before"]
    return data


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    path=BASE/"memory.json"
    if "--record" in sys.argv:
        driver.sealed(path,check(test()))
    check(read(path))
