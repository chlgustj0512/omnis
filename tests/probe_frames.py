"""Change only the Omnis selector and test its independent, immutable contract."""
from pathlib import Path
import os, sys, tempfile, subprocess
from build_frames import splice, ROOT, BASE, BIN, SOURCE, build, digest, execute
from check_frames import read, driver, SAMPLE
from check_frames import EXAMPLE,bundle

FAULTS=[
    ("frame","8*(전체칸+전체칸%2)","8*전체칸+8*(전체칸%2)+16"),
    ("input","붙임*(20+순번)","붙임*(21+순번)"),
    ("backup","28+차례","29+차례"),
    ("return","남긴수,10,12*반환표시","남긴수,11,12*반환표시"),
    ("tag","값:20+목적","값:0")]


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
            sample=w/"전달.omni"
            sample.write_bytes(bundle(8).encode() if fault=="backup" else EXAMPLE.read_bytes())
            p=w/"변경.omni"
            p.write_bytes(splice(SOURCE.read_text("utf8"),old,new).encode())
            build(w,p)
            assert digest(tool)!=digest(BIN)
            dest=w/(fault+".elf")
            proc=subprocess.run([tool,"build",sample,dest,"--rv64"],capture_output=True,
                                timeout=60,env=dict(os.environ,PATH=""))
            assert proc.returncode==2 and b"E_RV_ABI" in proc.stderr and not proc.stdout,proc.stderr
            assert not dest.exists()
            assert execute(tool,"run-rv64",clean)=="140"
            errors.append(dict(kind=fault,source=digest(p),binary=digest(tool),error="E_RV_ABI",published=False))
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
