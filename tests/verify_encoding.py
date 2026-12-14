"""Verify the prior compiler, reproducible tables, release ZIP and independent execution evidence."""
from pathlib import Path
import re
import sys
import tempfile

from build_encoding import (ROOT,BASE,DEST,BIN,INPUT,PARENT,OUT,stage,LAYOUT,read,digest)
from verify_portable import hashes
from check_readback import driver
import check_encoding as layout
import regress_encoding as old
import native_encoding as native
import probe_encoding as probe
import package_encoding as kit

VER=BASE/"verification.json"
DOC=ROOT/"docs/implementation/ENCODING.md"


def verify():
    earlier=OUT/"verification.json"
    assert digest(earlier)=="7b254425d452fc00b217c9401c2841d44c75f0fc3aa7926c29410113a198fef9"
    parent=read(earlier)
    for key,folder in [("sourceSha256",ROOT),("outputSha256",OUT)]:
        for rel,h in parent[key].items():
            assert digest(folder/rel)==h,rel
    assert old.audit()==39
    assert digest(BASE/"omnis.exe")==digest(BIN)==digest(probe.SECOND/"omnis.exe")
    assert read(BASE/"legacy.json")["binary"]==digest(BIN)
    second=read(probe.REPORT)
    assert second["source"]==digest(LAYOUT) and second["binary"]==second["second"]==digest(BIN)
    assert second["binary"]!=second["testBinary"] and second["results"]==["9","-9"] and second["changes"]
    for offset,first,last in second["changes"]:
        assert offset%4==0 and first&127==last&127==51 and first!=last
        assert first>>15&31==last>>20&31 and first>>20&31==last>>15&31
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        place=Path(d)
        stage(place,LAYOUT)
        for p in place.rglob("*"):
            if p.is_file():
                for folder in (DEST,probe.SECOND):
                    assert p.read_bytes()==(folder/p.relative_to(place)).read_bytes(),p
    sample=kit.check()
    assert read(kit.SCREEN)==dict(page=digest(kit.VIEW),steps=426,widths=[360,1080],external=0)
    assert sample["stats"]["value"]=="140" and sample["words"]==167 and sample["visited"]==127
    cases=read(BASE/"native.json")
    assert cases["compiler"]==digest(BIN) and cases["reference"]==digest(PARENT)
    assert cases["tests"]==10 and len(cases["programs"])==188
    data=read(layout.REPORT)
    assert data["compiler"]==digest(BIN) and data["table"]["rules"]==digest(DEST/"fields.obc")
    assert len(data["table"]["malformed"])==13 and data["fieldBounds"]==dict(total=90,rejected=21)
    assert data["invalidPages"]==8 and len(data["cases"])==21
    assert sample["sha256"]==data["walks"][0]["sha256"]
    assert [sum(r["forms"].values()) for r in data["walks"]]==[167,611]
    if "--deep" in sys.argv:
        assert layout.report()==data
        assert native.test()==cases
    if "--rebuild" in sys.argv:
        assert probe.compare()==second
    for link in re.findall(r"\]\((.*?)\)",DOC.read_text("utf8")):
        if not link.startswith("https://"):
            f=(DOC.parent/link).resolve()
            assert f==VER or f.is_file(),f
    paths=[DOC,kit.SAMPLE,kit.TEMPLATE,ROOT/"tests/build_ownership.py",*(ROOT/"tests").glob("*_encoding.py"),
           *INPUT.glob("*"),ROOT/"tests/test_rv64.py",ROOT/"tests/check_batch.py"]
    return dict(format="omnis-machine-fields/1",previous=digest(earlier),binary=digest(BIN),
                machineCases=len(cases["programs"]),extendedCases=len(data["cases"]),legacy=39,
                replayedSteps=sample["executions"],fieldChecks=sum(p["words"] for p in data["walks"]),
                sourceSha256=hashes(ROOT,paths),outputSha256=hashes(BASE,[p for p in BASE.rglob("*") if p.is_file() and p!=VER]))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    data=verify()
    if "--record" in sys.argv:
        driver.sealed(VER,data)
    assert read(VER)==data
    print("PASS",digest(VER),data["fieldChecks"],data["replayedSteps"])
