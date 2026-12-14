"""Fault injection into only the Omnis range planner. Verify that no profile is printed on bad plans."""
from pathlib import Path
import os, sys, tempfile, subprocess
from build_pcmap import splice, ROOT, PARENT, BASE, BIN, SOURCE, build, digest, execute
from check_pcmap import read, driver, SAMPLE


def probe():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        tool=w/"omnis.exe"
        build(w)
        assert digest(tool)==digest(BIN)
        error=[]
        clean=w/"정상.elf"
        execute(BIN,"build",SAMPLE,clean,"--rv64")
        for fault,old,new in [("range","11-13-1-2 바꾸기 대상:구간들 값:목록.추가(구간들,위치)","11-13-1-2 바꾸기 대상:구간들 값:목록.추가(구간들,위치+4)"),
                              ("origin","11-13-1-3 바꾸기 대상:구간들 값:목록.추가(구간들,원문번호)","11-13-1-3 바꾸기 대상:구간들 값:목록.추가(구간들,129)")]:
            p=w/"변경.omni"
            p.write_bytes(splice(SOURCE.read_text("utf8"),old,new).encode())
            build(w,p)
            assert digest(tool)!=digest(BIN)
            proc=subprocess.run([tool,"profile-rv64",clean,SAMPLE],capture_output=True,
                                timeout=60,env=dict(os.environ,PATH=""))
            assert proc.returncode==2 and b"E_RV_ORIGIN" in proc.stderr and not proc.stdout,proc.stderr
            unmodified=w/(fault+".elf")
            execute(BIN,"build",SAMPLE,unmodified,"--rv64")
            assert execute(tool,"run-rv64",unmodified)=="140"
            error.append(dict(kind=fault,source=digest(p),binary=digest(tool),error="E_RV_ORIGIN",published=False))
    return dict(original=digest(BIN),rebuilt=True,errors=error)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=probe()
    path=BASE/"probe.json"
    if "--record" in sys.argv:
        driver.sealed(path,data)
    assert data==read(path)
    print(data)
