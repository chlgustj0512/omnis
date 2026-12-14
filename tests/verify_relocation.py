"""Verify release against the prior signed inventory and the actual executable."""
import re, sys, tempfile
from pathlib import Path
from statistics import median
from build_relocation import ROOT, BASE, BIN, DEST, ADDRESS, INPUT, PARENT, digest, stage, parent
from check_readback import read, driver
from verify_portable import hashes
import check_relocation as check
import package_relocation as kit
import regress_relocation as regression

DOC=ROOT/"docs/implementation/RELOCATION.md"
VER=BASE/"verification.json"

def verify():
    legacy=parent.BASE/"verification.json"
    assert digest(legacy)=="6686886a037e1327f6b436c9a1b8ab96373132545c01fdfe69546fdedcd633a4"
    for base,name in [(ROOT,"sourceSha256"),(parent.BASE,"outputSha256")]:
        for rel,h in read(legacy)[name].items():
            assert digest(base/rel)==h
    assert digest(BIN)==digest(BASE/"omnis.exe")==read(BASE/"legacy.json")["binary"]
    assert regression.audit()==39
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        stage(w,ADDRESS)
        for file in w.rglob("*"):
            if file.is_file():
                assert digest(file)==digest(DEST/file.relative_to(w))
    raw=read(BASE/"native.json")
    assert raw==dict(read(parent.BASE/"native.json"),compiler=digest(BIN),reference=digest(PARENT))
    assert len(raw["programs"])==188 and raw["tests"]==10
    layouts=read(BASE/"layouts.json")
    assert layouts==dict(read(parent.BASE/"layouts.json"),compiler=digest(BIN),parent=digest(PARENT))
    assert len(layouts["cases"])==21
    addresses=read(BASE/"addresses.json")
    assert addresses==check.detail()
    assert len(addresses["boundaries"])==25 and len(addresses["examples"])==5
    probe=read(BASE/"probe.json")
    assert probe["compiler"]==digest(BIN) and probe["rebuilt"]
    assert [x["fault"] for x in probe["faults"]]==["placement","distance"]
    assert all(x["error"]=="E_INTERNAL" and not x["published"] and x["compiler"]!=digest(BIN) for x in probe["faults"])
    perf=read(BASE/"time.json")
    assert perf["compilers"]==[digest(PARENT),digest(BIN)]
    assert perf["source"]==digest(kit.SAMPLE) and len(perf["results"])==4
    for j,row in enumerate(perf["results"]):
        assert row["elf"]==layouts["cases"][j]["sha"] and row["flags"]==layouts["cases"][j]["mode"]
        assert row["medianMs"]==list(map(median,row["ms"])) and all(len(x)==9 for x in row["ms"])
    result=kit.check()
    assert result["stats"]["value"]=="140" and result["words"]==167
    assert read(kit.SCREEN)==dict(page=digest(kit.VIEW),steps=426,widths=[360,1080],external=0)
    nav=read(BASE/"navigation.json")
    assert nav["transfers"]==95 and nav["backward"]==10 and nav["views"][0]==digest(kit.VIEW)
    if "--deep" in sys.argv:
        assert (layouts,raw)==check.previous()
    for link in re.findall(r"\]\((.*?)\)",DOC.read_text("utf8")):
        if not link.startswith("https://"):
            target=(DOC.parent/link).resolve()
            assert target==VER or target.is_file(),target
    sources=[DOC,*INPUT.glob("*"),*Path(__file__).parent.glob("*_relocation.py"),ROOT/"tests/build_ownership.py",
             kit.parent.TEMPLATE,kit.SAMPLE]
    return dict(format="omnis-relocation/1",previous=digest(legacy),binary=digest(BIN),
                native=188,extended=21,legacy=39,addresses=25,negativeProbes=2,
                sourceSha256=hashes(ROOT,sources),
                outputSha256=hashes(BASE,[p for p in BASE.rglob("*") if p.is_file() and p!=VER]))

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=verify()
    if "--record" in sys.argv:
        driver.sealed(VER,data)
    assert read(VER)==data
    print("PASS",len(data["outputSha256"]),digest(VER))
