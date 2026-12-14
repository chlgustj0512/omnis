"""Verify release against the prior hash inventory and the actual executable."""
import re, sys, tempfile
from pathlib import Path
from statistics import median
from build_blocks import ROOT, BASE, BIN, DEST, SOURCE, INPUT, PARENT, digest, stage, parent
from check_readback import read, driver
from verify_portable import hashes
import check_blocks as check
import package_blocks as kit
import regress_blocks as regression

DOC=ROOT/"docs/implementation/BLOCKS.md"
VER=BASE/"verification.json"

def verify():
    legacy=parent.BASE/"verification.json"
    assert digest(legacy)=="4fde8291da6b0b696dbf441976b56cc37133b7f55147c0278e07a043f71beb19"
    for base,name in [(ROOT,"sourceSha256"),(parent.BASE,"outputSha256")]:
        for rel,h in read(legacy)[name].items():
            assert digest(base/rel)==h
    assert digest(BIN)==digest(BASE/"omnis.exe")==read(BASE/"legacy.json")["binary"]
    assert regression.audit()==39
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        stage(w,SOURCE)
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
    assert addresses==dict(read(parent.BASE/"addresses.json"),compiler=digest(BIN),
                          source=digest(DEST/"전체주소.omni"),image=digest(DEST/"relocation.obc"))
    graphs=read(BASE/"graphs.json")
    assert graphs==check.all_graphs() and len(graphs["cases"])==21
    assert graphs["vectors"]["total"]==159 and graphs["vectors"]["rejected"]==12
    assert len(addresses["boundaries"])==25 and len(addresses["examples"])==5
    probe=read(BASE/"probe.json")
    assert probe["compiler"]==digest(BIN) and probe["rebuilt"]
    assert [x["fault"] for x in probe["faults"]]==["disconnected","width"]
    assert all(x["error"]=="E_RV_GRAPH" and not x["published"] and x["compiler"]!=digest(BIN) for x in probe["faults"])
    perf=read(BASE/"time.json")
    assert perf["compilers"]==[digest(PARENT),digest(BIN)]
    assert perf["source"]==digest(kit.SAMPLE) and len(perf["results"])==4
    for j,row in enumerate(perf["results"]):
        assert row["elf"]==layouts["cases"][j]["sha"] and row["flags"]==layouts["cases"][j]["mode"]
        assert row["medianMs"]==list(map(median,row["ms"])) and all(len(x)==9 for x in row["ms"])
    result=kit.check()
    assert result["stats"]["value"]=="140"
    screen=read(BASE/"screen.json")
    assert screen==dict(view=digest(kit.VIEW),cases=21,widths=[360,1080],external=0,
                        clicksPerWidth=sum(r["graph"]["slots"] for r in graphs["cases"]))
    if "--deep" in sys.argv:
        assert dict(layouts=layouts,native=raw,addresses=addresses)==check.legacy()
    for link in re.findall(r"\]\((.*?)\)",DOC.read_text("utf8")):
        if not link.startswith("https://"):
            target=(DOC.parent/link).resolve()
            assert target==VER or target.is_file(),target
    sources=[DOC,*INPUT.glob("*"),*Path(__file__).parent.glob("*_blocks.py"),ROOT/"tests/build_ownership.py",
             kit.TEMPLATE,kit.SAMPLE]
    return dict(format="omnis-helper-blocks/1",previous=digest(legacy),binary=digest(BIN),
                native=188,extended=21,legacy=39,addresses=25,negativeProbes=2,graphCases=21,graphVectors=159,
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
