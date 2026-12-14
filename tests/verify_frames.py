"""Replay the new observations and validate the independent predecessor chain."""
import re,sys,tempfile
from hashlib import sha256
from pathlib import Path
from statistics import median
from build_frames import ROOT,BASE,BIN,DEST,INPUT,PARENT,PROOF,SOURCE,stage,previous,digest
from check_frames import driver, read, checked as recheck, legacy
import matrix_frames as matrix
from verify_portable import hashes
import regress_frames
import package_frames as kit

DOC=ROOT/"docs/implementation/FRAMES.md"
VER=BASE/"verification.json"


def verify():
    old=previous.BASE/"verification.json"
    assert digest(old)==PROOF and digest(PARENT)==read(old)["binary"]
    for folder,key in [(ROOT,"sourceSha256"),(previous.BASE,"outputSha256")]:
        for rel,h in read(old)[key].items():
            assert digest(folder/rel)==h,rel
    assert digest(BIN)==digest(BASE/"omnis.exe")==read(BASE/"legacy.json")["binary"]
    assert regress_frames.audit()==39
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
    now=recheck()
    for name,row in now.items():
        assert row==read(BASE/(name+".json"))
    calls=now["frames"]
    assert calls["plans"]["accepted"]==1538 and calls["plans"]["rejected"]==23
    assert len(calls["integration"])==17
    width=now["widths"]
    assert width["plans"]==dict(accepted=460,rejected=10)
    assert width["total"]==64*18*20==sum(width["counts"].values())
    assert len(width["images"])==64 and len(width["integration"])==22
    assert len(width["examples"])==64*18*6
    test=read(BASE/"matrix.json")
    assert test["binary"]==digest(BIN) and test["previous"]==digest(PARENT)
    assert test["seed"]==digest(ROOT/"build/omnis.exe") and test["methods"]==11
    assert len(test["matrix"])==128 and test["checks"]==sum(r["checks"] for r in test["matrix"])==9216
    for i,row in enumerate(test["matrix"]):
        src,count=matrix.suite.matrix(i//2+1,bool(i%2))
        assert row["source"]==sha256(src.encode()).hexdigest() and count==row["checks"]
    if "--deep" in sys.argv:
        assert test==matrix.check()
    const=now["constants"]
    assert const["vectors"]["count"]==328 and const["vectors"]["refused"]==5
    assert const["sum"]==2304 and len(const["examples"])==13
    calc=now["arithmetic"]
    assert calc["vectors"]==16*(18*18+256+17) and calc["refused"]==12
    assert len(calc["rows"])==16 and len(calc["integration"])==12
    assert sum(calc["counts"].values())==calc["vectors"]
    assert all(x["checks"]["cases"]==597 and len(x["checks"]["show"])==11 for x in calc["rows"])
    assert set(calc["counts"])=={"results","range","divisionByZero"}
    graphs=read(BASE/"graphs.json")
    assert graphs==now["graphs"] and graphs["vectors"]["total"]==159
    checked=read(BASE/"branches.json")
    assert checked==now["branches"]
    assert checked["oracle"]["tests"]==55 and checked["oracle"]["invalid"]==12
    proof=read(BASE/"probe.json")
    assert proof["original"]==digest(BIN) and proof["rebuilt"]
    result=now["images"]
    runs=now["profiles"]
    assert runs==read(BASE/"profiles.json")
    assert len(runs["examples"])==8 and runs["negative"]==6 and runs["rules"]["count"]==63
    assert result==read(BASE/"images.json") and len(result["bad"])==37
    assert [x["sha"] for x in result["modes"]]==[x["sha"] for x in checked["cases"]]
    assert checked==dict(read(previous.BASE/"branches.json"),compiler=digest(BIN),previous=digest(PARENT))
    assert [r["kind"] for r in proof["errors"]]==["frame","input","backup","return","tag"]
    assert all(r["binary"]!=digest(BIN) and not r["published"] and r["error"]=="E_RV_ABI" for r in proof["errors"])
    perf=read(BASE/"time.json")
    assert perf["compilers"]==[digest(PARENT),digest(BIN)]
    assert perf["bytes"]==[x.stat().st_size for x in (PARENT,BIN)]
    assert perf["source"]==digest(kit.SAMPLE) and len(perf["results"])==4
    for row,current in zip(perf["results"],checked["cases"],strict=True):
        assert row["elf"]==current["sha"] and row["flags"]==current["mode"]
        assert row["medianMs"]==list(map(median,row["ms"])) and all(len(x)==9 and min(x)>0 for x in row["ms"])
    cost=read(BASE/"cost.json")
    assert cost["compilers"]==perf["compilers"]
    for row,w in zip(cost["results"],(1,4,8),strict=True):
        from check_frames import bundle
        assert row["params"]==w and row["source"]==sha256(bundle(w).encode()).hexdigest()
        assert row["image"]==calls["integration"][3+w]["image"]
        assert row["medianMs"]==list(map(median,row["ms"])) and len(row["ms"])==2
        assert all(len(samples)==9 and min(samples)>0 for samples in row["ms"])
    kit.check()
    import page_frames as page
    assert page.render()==page.VIEW.read_bytes()
    assert read(BASE/"screen.json")==dict(widths=[360,1080],examples=4,external=0,view=digest(page.VIEW))
    for link in re.findall(r"\]\((.*?)\)",DOC.read_text("utf8")):
        dest=(DOC.parent/link).resolve()
        assert dest==VER or dest.is_file(),dest
    sources=[DOC,kit.SAMPLE,kit.EXAMPLE,ROOT/"tests/test_fixed.py",*INPUT.glob("*"),*Path(__file__).parent.glob("*_frames.py"),
             kit.SAMPLE.with_name("나머지.omni"),ROOT/"tests/source_fixture.py",ROOT/"tests/test_rv64.py",ROOT/"tests/time_relocation.py"]
    return dict(format="omnis-frames/1",calls=calls["plans"],integration=17,previous=PROOF,binary=digest(BIN),native=188,legacy=39,
                extended=21,addressCases=25,graphs=159,negativeProbes=5,widthChecks=width['total'],fixedMatrix=test['checks'],fixedPolicies=width['plans'],operators=16,vectors=calc["vectors"],nativeArithmetic=calc["counts"],constantRules=const["vectors"],constantExamples=13,malformed=len(result['bad']),profileRules=runs["rules"],profileExamples=8,branches=sum(checked["counts"].values()),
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
