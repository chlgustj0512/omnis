"""Measure a workload that actually invokes the new rules. No other tests in parallel."""
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from tempfile import TemporaryDirectory
import sys
from build_current import ROOT,BASE,BIN,PARENT,digest,execute
from check_frames import read,driver
from check_current import boundary_program


def measure():
    results=[]
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        d=Path(tmp)
        for w in (1,8,32,64):
            p=d/"계산.omni"
            p.write_bytes(boundary_program(w)[0].encode())
            times=[[],[]]
            expected=None
            for i in range(10):
                for k in ((1,0) if i%2 else (0,1)):
                    dest=d/f"{w}-{i}-{k}.bin"
                    start=perf_counter_ns()
                    execute((PARENT,BIN)[k],"build",p,dest,"--rv64")
                    ms=(perf_counter_ns()-start)/1e6
                    expected=expected or digest(dest)
                    assert expected==digest(dest)
                    if i:
                        times[k].append(round(ms,3))
            results.append(dict(width=w,source=digest(p),image=expected,ms=times,medianMs=list(map(median,times))))
    return dict(compilers=[digest(PARENT),digest(BIN)],results=results)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    data=measure()
    file=BASE/"cost.json"
    if "--record" in sys.argv:
        driver.sealed(file,data)
    assert read(file)==data
    print([r['medianMs'] for r in data['results']])
