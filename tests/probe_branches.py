"""Scratch compilers. Change block length without updating any offset. Inject bad conditions."""
from pathlib import Path
from unittest.mock import patch
import os, sys, tempfile, subprocess
import build_branches as builder
from build_branches import splice, ROOT, PARENT, BASE, BIN, SOURCE, build, digest, execute
from check_branches import read, driver, SAMPLE, segment, independent, decode


def probe():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        tool=w/"omnis.exe"
        build(w)
        assert digest(tool)==digest(BIN)
        stage=builder.stage
        def padded(dest,source):
            stage(dest,source)
            path=dest/"rv64.inc"
            data=path.read_text("utf8")
            data=splice(data,"RV_OVER(fn,a,b,rv_stop(e,reason));",
                         "RV_OVER(fn,a,b,for(int z=0;z<8;z++) rv_addi(e,0,0,0); rv_stop(e,reason));")
            path.write_bytes(data.encode())
        with patch.object(builder,"stage",padded):
            build(w)
        assert digest(tool)!=digest(BIN)
        row=decode(tool,SAMPLE,[],w/"long.elf")
        ref=read(BASE/"branches.json")["cases"][0]
        assert row["value"]==ref["value"] and len(row["branches"])==len(ref["branches"])
        diffs=[b["skippedWords"]-a["skippedWords"] for a,b in zip(ref["branches"],row["branches"])]
        assert 8 in diffs and set(diffs)<={0,8}
        assert row["bytes"]-ref["bytes"]==32*diffs.count(8)
        padding=dict(binary=digest(tool),changed=diffs.count(8),before=ref["bytes"],after=row["bytes"],
                     maxDistance=max(x["target"]-x["pc"] for x in row["branches"]),value=row["value"])
        error=[]
        for fault,old,new in [("predicate","7-5-1-1 반환 성공(5)","7-5-1-1 반환 성공(1)"),
                              ("distance","목록.추가(조건들,거리)","목록.추가(조건들,거리+4)")]:
            p=w/"변경.omni"
            p.write_bytes(splice(SOURCE.read_text("utf8"),old,new).encode())
            build(w,p)
            assert digest(tool)!=digest(BIN)
            target=w/"reject.elf"
            proc=subprocess.run([tool,"build",SAMPLE,target,"--rv64"],capture_output=True,
                                timeout=60,env=dict(os.environ,PATH=""))
            assert proc.returncode==2 and b"E_RV_BRANCH" in proc.stderr and not proc.stdout and not target.exists(),proc.stderr
            error.append(dict(kind=fault,source=digest(p),binary=digest(tool),error="E_RV_BRANCH",published=False))
    return dict(original=digest(BIN),rebuilt=True,padding=padding,errors=error)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=probe()
    path=BASE/"probe.json"
    if "--record" in sys.argv:
        driver.sealed(path,data)
    assert data==read(path)
    print(data["padding"])
