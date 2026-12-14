"""Control for startup and frontend cost with the same project, without constructing a circuit."""
from pathlib import Path
import statistics
import tempfile
from time import perf_counter_ns

from check_logic import prepare,BOARD,LINK
from check_gates import ROOT,EXE,PARENT,OUT,driver,digest,cli


def measure(w):
    prepare(w,EXE)
    runs=[("before",PARENT),("after",EXE)]
    jobs=[("ordinary",["go",BOARD,*LINK]),("emit",["build-circuit",BOARD,"한쪽"])]
    samples={label:{arm:[] for arm,_ in runs} for label,_ in jobs}
    outputs={key:set() for key in samples}
    for i in range(24):
        for label,args in jobs[::1 if i%2 else -1]:
            for arm,exe in runs[::1 if i%4<2 else -1]:
                name=f"same-{i}-{arm}.v"
                command=args if label=="ordinary" else [*args,name,*LINK]
                start=perf_counter_ns()
                result=cli(w,*command,exe=exe)
                ns=perf_counter_ns()-start
                outputs[label].add(result if label=="ordinary" else digest(w/name))
                if i>=4:
                    samples[label][arm].append(ns)
    assert all(len(s)==1 for s in outputs.values())
    return dict(before=digest(PARENT),after=digest(EXE),ns=samples,
                outputs={k:v.pop() for k,v in outputs.items()},medianMs=medians(samples))


def medians(sample):
    assert set(sample)=={"ordinary","emit"}
    for runs in sample.values():
        assert set(runs)=={"before","after"}
        assert all(len(values)==20 and min(values)>0 for values in runs.values())
    return {label:{k:statistics.median(v)/1e6 for k,v in arms.items()} for label,arms in sample.items()}


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=measure(Path(d))
    driver.sealed(OUT/"control.json",result)
    print(result["medianMs"])
