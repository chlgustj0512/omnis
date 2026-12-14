"""Compare whole-file and fold execution, including the child's OS memory high-water mark."""
import ctypes
from ctypes import wintypes
import json
from hashlib import sha256
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from time import perf_counter

from test_fold_file import ROOT, PRIOR, OUT, HASH, command, hash_value, write


class MemoryCounters(ctypes.Structure):
    _fields_ = [("cb",wintypes.DWORD), ("pageFaults",wintypes.DWORD),
                *[(k,ctypes.c_size_t) for k in ("peakWorkingSet","workingSet","peakPaged","paged",
                                                  "peakNonpaged","nonpaged","pagefile","peakPagefile")]]


def sample(args):
    start=perf_counter()
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as child:
        stdout,stderr=child.communicate(timeout=120)
        ms=(perf_counter()-start)*1000
        counters=MemoryCounters()
        counters.cb=ctypes.sizeof(counters)
        ok=ctypes.windll.psapi.GetProcessMemoryInfo(wintypes.HANDLE(int(child._handle)),
                ctypes.byref(counters),counters.cb)
        assert ok and counters.peakWorkingSet
        return child.returncode,stdout,stderr,{"ms":round(ms,3),"peakWorkingSet":counters.peakWorkingSet}


def main():
    exe=ROOT/"build/omnis.exe"
    program=OUT/"파일지문.obc"
    rows={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        million=Path(temp)/"million-a"
        million.write_bytes(b"a"*1000000)
        for target in (PRIOR/"파일지문.obc", PRIOR/"linked.obc", PRIOR/"파일지문.ons", million):
            expected=sha256(target.read_bytes()).hexdigest()
            modes={"single":["result-tree",PRIOR/"파일지문.obc","--read-file",target],
                   "fold":command(exe,program,HASH,target)[1:]}
            item={"bytes":target.stat().st_size,"digest":expected,"runs":{key:[] for key in modes}}
            for i in range(3):
                for key in (modes if i%2==0 else reversed(modes)):
                    code,stdout,stderr,stats=sample([exe,*modes[key]])
                    if key=="single" and target.name!="파일지문.obc":
                        assert code==3 and b"E_RESOURCE" in stderr and not stdout
                        stats["result"]="E_RESOURCE"
                    else:
                        assert code==0 and not stderr
                        result=json.loads(stdout)
                        if key=="single":
                            assert result["root"]["tag"]=="ok"
                            result={"root":result["root"]["payload"],"phase":"finish"}
                        assert hash_value(result)==expected
                        stats["result"]="verified"
                    item["runs"][key].append(stats)
            item["median"]={name:{k:median(row[k] for row in samples) for k in ("ms","peakWorkingSet")}
                            for name,samples in item["runs"].items()}
            rows[target.name]=item
    write(OUT/"costs.json",{"runtime":sha256(exe.read_bytes()).hexdigest(),"fold":sha256(program.read_bytes()).hexdigest(),
          "single":sha256((PRIOR/"파일지문.obc").read_bytes()).hexdigest(),"files":rows})
    print("PASS 4 files, 2 execution paths, 3 fresh child processes per path and file")


if __name__=="__main__":
    main()
