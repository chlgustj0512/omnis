"""Compare unchanged source, including the cost of constructing the original list."""
from build_pages import ROOT,BASE,BIN,PARENT,digest
from memory_dense import run_profile
from check_frames import read,driver
from statistics import median
from hashlib import sha256
import sys

EXAMPLE=ROOT/"src/pages/목록판본.omni"
CASES=[("순차추가",None,10),("한번",1,10),("보관",256,8),("한도",800,6)]
FIELDS=("peakWorking","peakCommit","ms")

def values(n,count):
    return "["+", ".join(f"있음({x})" for x in [n,*range(-1,-count-1,-1)])+"]"

def scenario(count):
    if count is None:
        return [ROOT/"src/dense/목록예제.omni","마지막"],"있음(50000)"
    return [EXAMPLE,"판본","--arg","50000","--arg",str(count)],values(50000,count)

def run():
    rows=[]
    for key,count,repeats in CASES:
        args,expected=scenario(count)
        samples=[[],[]]
        for i in range(repeats):
            for j in (i%2,1-i%2):
                stats,out,err=run_profile([(PARENT,BIN)[j],"run",*args])
                if count==800 and j==0:
                    assert stats["code"] and "E_RESOURCE" in err and not out,err
                    stats["error"]="E_RESOURCE"
                else:
                    assert stats["code"]==0 and not err and out==expected,(key,j,err,out[:70])
                    stats["output"]=sha256(out.encode()).hexdigest()
                samples[j].append(stats)
        row=dict(key=key,count=count,source=digest(args[0]),samples=samples)
        for field in FIELDS:
            row[field]=[median(v[field] for v in group) for group in samples]
        rows.append(row)
        print(key,row["ms"],row["peakWorking"],row["peakCommit"],flush=True)
    return dict(compilers=[digest(PARENT),digest(BIN)],bytes=[x.stat().st_size for x in (PARENT,BIN)],rows=rows)

def check(data):
    assert data["compilers"]==[digest(PARENT),digest(BIN)]
    assert data["bytes"]==[x.stat().st_size for x in (PARENT,BIN)]
    for row,(key,count,repeats) in zip(data["rows"],CASES,strict=True):
        args,expected=scenario(count)
        assert (key,count,digest(args[0]))==(row["key"],row["count"],row["source"])
        assert len(row["samples"])==2
        for i,group in enumerate(row["samples"]):
            assert len(group)==repeats
            for field in FIELDS:
                assert row[field][i]==median(v[field] for v in group)>0
            for x in group:
                if i==0 and count==800:
                    assert x["code"] and x["error"]=="E_RESOURCE" and "output" not in x
                else:
                    assert x["code"]==0 and x["output"]==sha256(expected.encode()).hexdigest()
    return data

if __name__=="__main__":
    if not __debug__: raise SystemExit("Assertions required")
    path=BASE/"memory.json"
    if "--record" in sys.argv:
        driver.sealed(path,check(run()))
    check(read(path))
