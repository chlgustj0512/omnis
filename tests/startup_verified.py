"""Paired wall time for a no-work command, normal source execution."""
from statistics import median
from time import perf_counter_ns
import sys
from build_verified import BASE,ROOT,BIN,PARENT,digest,execute
from check_frames import read,driver

SAMPLE=ROOT/"src/targets/frames/전달예제.omni"


def time_commands():
    results=[]
    for name,params,expected in (("version",["--version"],"omnis-build/1"),("run",["run",SAMPLE,"순서"],"성공(7)")):
        times=[[],[]]
        for pair in range(22):
            for k in ((1,0) if pair%2 else (0,1)):
                start=perf_counter_ns()
                result=execute((PARENT,BIN)[k],*params)
                elapsed=(perf_counter_ns()-start)/1e6
                assert result==expected
                if pair>=2:
                    times[k].append(round(elapsed,3))
        results.append(dict(name=name,answer=expected,ms=times,medianMs=list(map(median,times))))
    return dict(compilers=[digest(PARENT),digest(BIN)],source=digest(SAMPLE),pairs=20,warmups=2,results=results)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    path=BASE/"startup.json"
    data=time_commands()
    if "--record" in sys.argv:
        driver.sealed(path,data)
    print([r["medianMs"] for r in data["results"]])
