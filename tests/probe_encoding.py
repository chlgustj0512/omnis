"""Build twice, including a test-only, structurally valid swapped R input layout."""
from pathlib import Path
import tempfile
import sys

from build_encoding import (build,INPUT,ROOT,BIN,BASE,LAYOUT,digest,read,splice)
from check_encoding import execute,driver,independent,segment,program
from check_readback import OUT

REPORT=BASE/"probe.json"
SECOND=ROOT/"build/encoding-check"
# The altered executable exists only inside a private temporary directory.


def compare():
    build(SECOND)
    assert digest(SECOND/"omnis.exe")==digest(BIN)
    original=LAYOUT.read_text("utf8")
    altered=splice(original,"세부연산,첫레지스터,둘째레지스터,조각(값번호:6,첫비트:0,너비:7)",
                          "세부연산,둘째레지스터,첫레지스터,조각(값번호:6,첫비트:0,너비:7)")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        src=w/"계산.omni"
        src.write_bytes(program("13-4").encode())
        candidate=w/"검사용.omni"
        candidate.write_bytes(altered.encode())
        build(w,candidate)
        assert digest(w/"omnis.exe")!=digest(BIN)
        normal=w/"normal.elf"
        changed=w/"changed.elf"
        execute(BIN,"build",src,normal,"--rv64")
        execute(w/"omnis.exe","build",src,changed,"--rv64")
        a,b=segment(normal),segment(changed)
        assert len(a)==len(b) and a!=b
        diffs=[]
        for i in range(0,len(a),4):
            j,k=(int.from_bytes(raw[i:i+4],"little") for raw in (a,b))
            if j==k:
                continue
            assert j&127==k&127==51
            assert (j>>15)&31==(k>>20)&31 and (j>>20)&31==(k>>15)&31
            assert (j^k)&~(1023<<15)==0
            diffs.append([i,j,k])
        assert diffs
        values=[independent(raw)[0] for raw in (a,b)]
        assert values==["9","-9"],values
        assert LAYOUT.read_text("utf8")==original
        return dict(source=digest(LAYOUT),altered=digest(candidate),binary=digest(BIN),
                    second=digest(SECOND/"omnis.exe"),testBinary=digest(w/"omnis.exe"),changes=diffs,results=values)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    data=compare()
    if "--record" in sys.argv:
        driver.sealed(REPORT,data)
    assert data==read(REPORT)
    print(data["results"],len(data["changes"]))
