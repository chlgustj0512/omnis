"""Replay the new observations and validate the independent predecessor chain."""
import re,sys,tempfile
from pathlib import Path
from statistics import median
from build_elf import ROOT,BASE,BIN,DEST,INPUT,PARENT,PROOF,SOURCE,stage,previous,digest
from check_elf import driver, read, compare, detail, legacy, images
from verify_portable import hashes
import regress_elf
import package_elf as kit

DOC=ROOT/"docs/implementation/ELF.md"
VER=BASE/"verification.json"


def verify():
    old=previous.BASE/"verification.json"
    assert digest(old)==PROOF and digest(PARENT)==read(old)["binary"]
    for folder,key in [(ROOT,"sourceSha256"),(previous.BASE,"outputSha256")]:
        for rel,h in read(old)[key].items():
            assert digest(folder/rel)==h,rel
    assert digest(BIN)==digest(BASE/"omnis.exe")==read(BASE/"legacy.json")["binary"]
    assert regress_elf.audit()==39
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w=Path(d)
        stage(w,SOURCE)
        for f in w.rglob("*"):
            if f.is_file():
                assert digest(f)==digest(DEST/f.relative_to(w)),f
    data={}
    for name in ["native","layouts","addresses"]:
        raw=read(BASE/(name+".json"))
        changes=dict(compiler=digest(BIN))
        if name=="native":
            changes.update(reference=digest(PARENT))
            assert len(raw["programs"])==188 and raw["tests"]==10
        elif name=="layouts":
            changes.update(parent=digest(PARENT))
            assert len(raw["cases"])==21
        else:
            changes.update(source=digest(DEST/"전체주소.omni"),image=digest(DEST/"relocation.obc"))
            assert len(raw["boundaries"])==25 and len(raw["examples"])==5
        assert raw==dict(read(previous.BASE/(name+".json")),**changes)
        data[name]=raw
    if "--deep" in sys.argv:
        assert data==legacy()
    graphs=read(BASE/"graphs.json")
    assert graphs==compare() and graphs["vectors"]["total"]==159
    checked=read(BASE/"branches.json")
    assert checked==detail()
    assert checked["oracle"]["tests"]==55 and checked["oracle"]["invalid"]==12
    proof=read(BASE/"probe.json")
    assert proof["original"]==digest(BIN) and proof["rebuilt"]
    result=images()
    assert result==read(BASE/"images.json") and len(result["bad"])==37
    assert [x["sha"] for x in result["modes"]]==[x["sha"] for x in checked["cases"]]
    assert checked==dict(read(previous.BASE/"branches.json"),compiler=digest(BIN),previous=digest(PARENT))
    assert [r["kind"] for r in proof["errors"]]==["permissions","length"]
    assert all(r["binary"]!=digest(BIN) and not r["published"] and r["error"]=="E_RV_HEADER" for r in proof["errors"])
    perf=read(BASE/"time.json")
    assert perf["compilers"]==[digest(PARENT),digest(BIN)]
    assert perf["bytes"]==[x.stat().st_size for x in (PARENT,BIN)]
    assert perf["source"]==digest(kit.SAMPLE) and len(perf["results"])==4
    for row,current in zip(perf["results"],checked["cases"],strict=True):
        assert row["elf"]==current["sha"] and row["flags"]==current["mode"]
        assert row["medianMs"]==list(map(median,row["ms"])) and all(len(x)==9 and min(x)>0 for x in row["ms"])
    kit.check()
    for link in re.findall(r"\]\((.*?)\)",DOC.read_text("utf8")):
        dest=(DOC.parent/link).resolve()
        assert dest==VER or dest.is_file(),dest
    sources=[DOC,kit.SAMPLE,*INPUT.glob("*"),*Path(__file__).parent.glob("*_elf.py"),
             ROOT/"src/seed/rv_board.inc",ROOT/"tests/time_relocation.py"]
    return dict(format="omnis-elf/1",previous=PROOF,binary=digest(BIN),native=188,legacy=39,
                extended=21,addressCases=25,graphs=159,negativeProbes=2,malformed=len(result['bad']),headerRules=result['rules'],branches=sum(checked["counts"].values()),
                sourceSha256=hashes(ROOT,sources),
                outputSha256=hashes(BASE,[p for p in BASE.rglob("*") if p.is_file() and p!=VER]))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=verify()
    if "--record" in sys.argv:
        driver.sealed(VER,data)
    assert data==read(VER)
    print("PASS",len(data["outputSha256"]),digest(VER))
