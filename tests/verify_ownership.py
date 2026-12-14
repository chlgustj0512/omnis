"""Check stored Windows process peaks and rerun the separately instrumented compiler."""
from pathlib import Path
import sys
import re
import build_ownership as builder
import check_ownership as checks
from check_readback import ROOT,OUT,digest,read,driver
from verify_portable import hashes

DOC=ROOT/"docs/implementation/OWNERSHIP.md"
VER=builder.BASE/"verification.json"


def verify():
    parent=OUT/"verification.json"
    assert digest(parent)=="7b254425d452fc00b217c9401c2841d44c75f0fc3aa7926c29410113a198fef9"
    old=read(parent)
    for folder,scope in [(ROOT,"sourceSha256"),(OUT,"outputSha256")]:
        for name,h in old[scope].items():
            assert digest(folder/name)==h,name
    for link in re.findall(r"\]\((.*?)\)",DOC.read_text("utf8")):
        if not link.startswith("https://"):
            p=(DOC.parent/link).resolve()
            assert p==VER or p.is_file(),p
    if "--rebuild" in sys.argv:
        builder.build()
    checks.run(False)
    evidence=read(checks.FILE)
    inputs=[p for p in builder.DEST.rglob("*") if p.is_file() and p.suffix in (".inc",".h",".c")]
    sources=[DOC,builder.CHECK,*Path(__file__).parent.glob("*_ownership.py"),*inputs]
    return dict(format="omnis-ownership-proof/1",previous=digest(parent),
                measurements=digest(checks.FILE),instrument=digest(builder.AUDIT),sourceSha256=hashes(ROOT,sources),
                sizes=list(checks.SIZES),pairs=checks.N*len(checks.SIZES),
                controls=sum(sum(v=="E_OWNERSHIP" for v in r["checks"].values()) for r in evidence["proof"]["cases"]))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    data=verify()
    if "--record" in sys.argv:
        driver.sealed(VER,data)
    assert data==read(VER)
    print("PASS",data["pairs"],data["controls"],digest(VER))
