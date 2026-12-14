"""Alter only the embedded Omnis program. The C consumer must reject a changed
number, the wrong instruction and a redundant prefix preserving the number."""
from pathlib import Path
import os, sys, tempfile, subprocess
from build_constants import splice, ROOT, BASE, BIN, SOURCE, build, digest, execute
from check_constants import read, driver, SAMPLE

FAULTS=[
    ("value","목록.추가(명령들,조각)","목록.추가(명령들,조각+1)"),
    ("opcode","목록.추가(명령들,11)","목록.추가(명령들,10)"),
    ("leading","명령들 종류:목록<정수> 값:[]","명령들 종류:목록<정수> 값:[0,0]")]


def probe():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        tool=w/"omnis.exe"
        build(w)
        assert digest(tool)==digest(BIN)
        errors=[]
        clean=w/"기존.elf"
        execute(BIN,"build",SAMPLE,clean,"--rv64")
        for fault,old,new in FAULTS:
            p=w/"변경.omni"
            p.write_bytes(splice(SOURCE.read_text("utf8"),old,new).encode())
            build(w,p)
            assert digest(tool)!=digest(BIN)
            dest=w/(fault+".elf")
            proc=subprocess.run([tool,"build",SAMPLE,dest,"--rv64"],capture_output=True,
                                timeout=60,env=dict(os.environ,PATH=""))
            assert proc.returncode==2 and b"E_RV_CONSTANT" in proc.stderr and not proc.stdout,proc.stderr
            assert not dest.exists()
            assert execute(tool,"run-rv64",clean)=="140"
            errors.append(dict(kind=fault,source=digest(p),binary=digest(tool),error="E_RV_CONSTANT",published=False))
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
