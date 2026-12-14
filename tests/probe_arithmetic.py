"""Change only the Omnis selector and test its independent, immutable contract."""
from pathlib import Path
import os, sys, tempfile, subprocess
from build_arithmetic import splice, ROOT, BASE, BIN, SOURCE, build, digest, execute
from check_arithmetic import read, driver, SAMPLE
from reference_arithmetic import source

FAULTS=[
    ("overflow","+","통과조건,0,3,검사앞,0,범위오류","통과조건,0,2,검사앞,0,범위오류"),
    ("remainder","%","통과조건,0,2,오른쪽,0,영나눔오류,",""),
    ("multiply","*","검사뒤,5,계산값,0,1087","검사뒤,5,계산값,0,1086"),
    ("comparison","<","상수 비교종류 값:2+부호없음","상수 비교종류 값:3-부호없음")]


def probe():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        tool=w/"omnis.exe"
        build(w)
        assert digest(tool)==digest(BIN)
        errors=[]
        clean=w/"기존.elf"
        execute(BIN,"build",SAMPLE,clean,"--rv64")
        for fault,op,old,new in FAULTS:
            sample=w/"연산.omni"
            sample.write_bytes(source(op,0).encode())
            p=w/"변경.omni"
            p.write_bytes(splice(SOURCE.read_text("utf8"),old,new).encode())
            build(w,p)
            assert digest(tool)!=digest(BIN)
            dest=w/(fault+".elf")
            proc=subprocess.run([tool,"build",sample,dest,"--rv64"],capture_output=True,
                                timeout=60,env=dict(os.environ,PATH=""))
            assert proc.returncode==2 and b"E_RV_PLAN" in proc.stderr and not proc.stdout,proc.stderr
            assert not dest.exists()
            assert execute(tool,"run-rv64",clean)=="140"
            errors.append(dict(kind=fault,source=digest(p),binary=digest(tool),error="E_RV_PLAN",published=False))
    return dict(original=digest(BIN),rebuilt=True,errors=errors)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=probe()
    path=BASE/"probe.json"
    if "--record" in sys.argv:
        driver.sealed(path,data)
    assert data==read(path)
    print(data)
