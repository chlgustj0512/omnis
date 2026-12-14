"""Mutate the embedded Omnis implementation only, in unpublished scratch builds."""
import tempfile
import subprocess
from pathlib import Path
import os
import sys
from build_relocation import ROOT, build, BASE, ADDRESS, BIN, PARENT, digest, splice
from check_encoding import read, driver, SAMPLE

def probe():
    data=ADDRESS.read_text("utf8")
    results=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        build(w)
        assert digest(w/"omnis.exe")==digest(BIN)
        for fault,old,new in [
                ("placement","위치+명령수*4","위치+명령수*8"),
                ("distance","항목-출발","항목-출발+4")]:
            altered=w/"교란.omni"
            altered.write_bytes(splice(data,old,new).encode())
            build(w,altered)
            broken=w/"omnis.exe"
            assert digest(broken)!=digest(BIN)
            out=w/"should-not-exist.elf"
            p=subprocess.run([broken,"build",SAMPLE,out,"--rv64"],capture_output=True,timeout=30,
                             env=dict(os.environ,PATH=""))
            assert p.returncode==2 and b"E_" in p.stderr and not out.exists() and not p.stdout,(p.returncode,p.stderr)
            results.append(dict(fault=fault,compiler=digest(broken),source=digest(altered),
                           error=p.stderr.decode().split("] ")[-1].split(":")[0],published=out.exists()))
    return dict(compiler=digest(BIN),parent=digest(PARENT),rebuilt=True,faults=results)

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    report=probe()
    if "--record" in sys.argv:
        driver.sealed(BASE/"probe.json",report)
    assert report==read(BASE/"probe.json")
    print(report)
