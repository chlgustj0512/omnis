"""Warm process-launch + read, compile, publish time. No concurrent trials."""
from build_relocation import BIN, BASE, PARENT, ROOT, digest, execute
from check_encoding import MODES, SAMPLE, driver, read
from pathlib import Path
from time import perf_counter_ns
from statistics import median
import tempfile, sys

def run():
    out=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        for j,flags in enumerate(MODES):
            ms=[[],[]]
            expected=None
            for r in range(10):
                for idx in ([0,1] if r%2==0 else [1,0]):
                    img=w/f"{j}_{r}_{idx}.elf"
                    start=perf_counter_ns()
                    execute((PARENT,BIN)[idx],"build",SAMPLE,img,"--rv64",*flags)
                    elapsed=(perf_counter_ns()-start)/1e6
                    if r:
                        ms[idx].append(round(elapsed,3))
                    expected=expected or digest(img)
                    assert expected==digest(img)
            out.append(dict(flags=flags,elf=expected,ms=ms,medianMs=list(map(median,ms))))
    return dict(compilers=[digest(x) for x in (PARENT,BIN)],bytes=[x.stat().st_size for x in (PARENT,BIN)],
                source=digest(SAMPLE),warmups=1,pairs=9,results=out)

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--record" in sys.argv:
        assert not (BASE/"time.json").exists()
        driver.sealed(BASE/"time.json",run())
    print([v["medianMs"] for v in read(BASE/"time.json")["results"]])
