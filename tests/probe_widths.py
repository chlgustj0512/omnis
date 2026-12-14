"""Change only the Omnis selector and test its independent, immutable contract."""
from pathlib import Path
import os, sys, tempfile, subprocess
from build_widths import splice, ROOT, BASE, BIN, SOURCE, build, digest, execute
from check_widths import read, driver, SAMPLE
from reference_widths import expr,ty
from test_rv64 import program

FAULTS=[
    ("carry","+",0,1,"비교앞 종류:정수 값:하위","비교앞 종류:정수 값:왼쪽"),
    ("high","*",1,2,"1+2*부호없음","1+부호없음"),
    ("wrap","-",0,0,"1024*부호있음+이동값","이동값"),
    ("tag","+",1,1,"51,12,3,0,12,0,35,0,3,2,12,0","51,12,3,0,12,0"),
    ("saturate","*",1,2,"조건 값:처리=3","조건 값:처리=4")]


def probe():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        tool=w/"omnis.exe"
        build(w)
        assert digest(tool)==digest(BIN)
        errors=[]
        clean=w/"기존.elf"
        execute(BIN,"build",SAMPLE,clean,"--rv64")
        for fault,op,u,mode,old,new in FAULTS:
            sample=w/"연산.omni"
            t=ty(8,u)
            sample.write_bytes(program(expr(t,op,mode,1,1),f"result<{t},text>" if mode==1 else t).encode())
            p=w/"변경.omni"
            p.write_bytes(splice(SOURCE.read_text("utf8"),old,new).encode())
            build(w,p)
            assert digest(tool)!=digest(BIN)
            dest=w/(fault+".elf")
            proc=subprocess.run([tool,"build",sample,dest,"--rv64"],capture_output=True,
                                timeout=60,env=dict(os.environ,PATH=""))
            assert proc.returncode==2 and b"E_RV_WIDTH_PLAN" in proc.stderr and not proc.stdout,proc.stderr
            assert not dest.exists()
            assert execute(tool,"run-rv64",clean)=="140"
            errors.append(dict(kind=fault,source=digest(p),binary=digest(tool),error="E_RV_WIDTH_PLAN",published=False))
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
