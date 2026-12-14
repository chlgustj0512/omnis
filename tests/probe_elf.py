"""Fault injection into only the Omnis writer. No header can be published from either build."""
from pathlib import Path
import os, sys, tempfile, subprocess
from build_elf import splice, ROOT, PARENT, BASE, BIN, SOURCE, build, digest, execute
from check_elf import read, driver, SAMPLE


def probe():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        tool=w/"omnis.exe"
        build(w)
        assert digest(tool)==digest(BIN)
        error=[]
        for fault,old,new in [("permissions","[1,0,0,0,5,0,0,0]","[1,0,0,0,7,0,0,0]"),
                              ("length","여덟칸(수치:명령크기)","여덟칸(수치:명령크기+4)")]:
            p=w/"변경.omni"
            p.write_bytes(splice(SOURCE.read_text("utf8"),old,new).encode())
            build(w,p)
            assert digest(tool)!=digest(BIN)
            target=w/"reject.elf"
            proc=subprocess.run([tool,"build",SAMPLE,target,"--rv64"],capture_output=True,
                                timeout=60,env=dict(os.environ,PATH=""))
            assert proc.returncode==2 and b"E_RV_HEADER" in proc.stderr and not proc.stdout and not target.exists(),proc.stderr
            unmodified=w/(fault+".elf")
            execute(BIN,"build",SAMPLE,unmodified,"--rv64")
            assert execute(tool,"run-rv64",unmodified)=="140"
            error.append(dict(kind=fault,source=digest(p),binary=digest(tool),error="E_RV_HEADER",published=False))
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
