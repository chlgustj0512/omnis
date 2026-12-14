"""Run via pages_suite.py verify. Use the unchanged compatibility readers."""
import build_pages
if __name__=="__main__":
    import sys
    if sys.modules.get("build_rom") is not build_pages:
        import pages_suite
        sys.argv.insert(1,"verify")
        pages_suite.main()
        raise SystemExit(0)
import re,sys
from hashlib import sha256
from pathlib import Path
from statistics import median
from build_pages import ROOT,BASE,BIN,BUILD,DEST,INPUT,PARENT,PROOF,verify_predecessor,previous,digest
import clean_pages as clean
from check_rom import driver,read,checked as recheck,legacy
from check_current import boundary_program,ENTRIES,EXAMPLE
from check_encoding import SAMPLE
import doctor_rom as doctor
import editor_rom as editor
import startup_rom as startup
import matrix_rom as matrix
from verify_portable import hashes
import regress_pages
import package_pages as kit
import sums_rom as states
import live_rom as mixed
import reject_rom as reject

DOC=ROOT/"docs/implementation/PAGES.md"
VER=BASE/"verification.json"


def verify():
    old=previous.BASE/"verification.json"
    assert digest(old)==PROOF and digest(PARENT)==read(old)["binary"]
    for folder,key in [(ROOT,"sourceSha256"),(previous.BASE,"outputSha256")]:
        for rel,h in read(old)[key].items():
            assert digest(folder/rel)==h,rel
    assert digest(BIN)==digest(BASE/"omnis.exe")==read(BASE/"legacy.json")["binary"]
    assert regress_pages.audit()==39
    generation=verify_predecessor()
    standalone=read(clean.REPORT)
    origin=clean.archive()
    assert all(standalone[k]==entry for k,entry in origin.items())
    assert standalone["emptyCache"] and standalone["previousExecutables"]==standalone["previousObjects"]==0
    assert standalone["reusedDirectory"]=="E_BUILD_EXISTS" and standalone["reproduced"]==generation
    assert standalone["zigSha256"]==digest(clean.ZIG)
    assert read(BASE/"rebuild.json")==generation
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
    conv=now["conversions"]
    assert conv["plans"]["accepted"]==768 and conv["plans"]["rejected"]==40
    assert [v["width"] for v in conv["rows"]]==list(range(1,65))
    assert conv["checks"]==sum(r["checks"] for r in conv["rows"])==2637
    assert [v["entry"] for v in conv["samples"]]==[e[0] for e in ENTRIES]
    for row in conv["rows"]:
        src,n=boundary_program(row["width"])
        assert row["checks"]==n and row["board"]==row["ordinary"]=="0"
        assert row["file"]==sha256(src.encode()).hexdigest()
    width=now["widths"]
    assert width["plans"]==dict(accepted=460,rejected=10)
    assert width["total"]==64*18*20==sum(width["counts"].values())
    assert len(width["images"])==64 and len(width["integration"])==22
    assert len(width["examples"])==64*18*6
    test=read(BASE/"matrix.json")
    assert test["binary"]==digest(BIN) and test["previous"]==digest(PARENT)
    assert test["seed"]==digest(BUILD/"seed.exe") and test["methods"]==11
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
    assert proof["original"]==digest(BIN) and proof["testBuild"]!=digest(BIN)
    result=now["images"]
    runs=now["profiles"]
    assert runs==read(BASE/"profiles.json")
    assert len(runs["examples"])==8 and runs["negative"]==6 and runs["rules"]["count"]==63
    assert result==read(BASE/"images.json") and len(result["bad"])==37
    assert [x["sha"] for x in result["modes"]]==[x["sha"] for x in checked["cases"]]
    assert checked==dict(read(previous.BASE/"branches.json"),compiler=digest(BIN),previous=digest(PARENT))
    assert len(proof["results"])==5 and all(not r["published"] and r["error"]=="E_COMPONENT" for r in proof["results"])
    assert not proof["diagnosis"]["ok"] and proof["diagnosis"]["engine"]=="native"
    assert [r["state"] for r in proof["diagnosis"]["items"]]==["changed"]*2+["size"]+["changed"]*6
    if "--deep" in sys.argv:
        import probe_pages
        assert proof==probe_pages.check()
    tests=doctor.check()
    assert read(BASE/"diagnostics.json")==tests
    assert len(tests["manifest"]["items"])==9 and len(tests["failures"])==6 and len(tests["folders"])==38
    import paired_rom
    pairs=paired_rom.check()
    assert pairs==read(BASE/"paired.json")
    history=editor.audit("--deep" in sys.argv)
    assert read(BASE/"editor.json")==history
    assert history["newModelCalls"]==0 and history["controls"]==dict(allowed=18,wrongRole=12,contractTests=6)
    for g,total,success in [("open",24,[17,16]),("located",8,[4,3]),("ask",32,[13,29])]:
        for arm,k in zip(editor.t.ARMS,success,strict=True):
            v=history["groups"][g][arm]
            assert v["done"]==k and v["count"]==total
    perf=read(BASE/"time.json")
    assert perf["compilers"]==[digest(PARENT),digest(BIN)]
    assert perf["bytes"]==[x.stat().st_size for x in (PARENT,BIN)]
    assert perf["source"]==digest(SAMPLE) and len(perf["results"])==4
    for row,current in zip(perf["results"],checked["cases"],strict=True):
        assert row["elf"]==current["sha"] and row["flags"]==current["mode"]
        assert row["medianMs"]==list(map(median,row["ms"])) and all(len(x)==9 and min(x)>0 for x in row["ms"])
    cost=read(BASE/"cost.json")
    assert cost["compilers"]==perf["compilers"]
    for row,w in zip(cost["results"],(1,8,32,64),strict=True):
        record=conv["rows"][w-1]
        assert row["width"]==w and row["source"]==record["file"]
        assert row["image"]==record["image"]
        assert row["medianMs"]==list(map(median,row["ms"])) and len(row["ms"])==2
        assert all(len(samples)==9 and min(samples)>0 for samples in row["ms"])
    results=states.run()
    assert results==read(BASE/"state-cases.json")
    assert len(results["samples"])==12 and len(results["extra"])==81 and len(results["refusal"])==3
    assert [row["flag"] for row in results["samples"][:4]]==[0,4,2,1]
    assert results["rules"]["accepted"]==776 and results["rules"]["rejected"]==15
    negative=reject.check()
    assert negative==read(BASE/"state-refusal.json")
    joint=mixed.check()
    assert joint==read(BASE/"live.json")
    assert [r["result"] for r in joint]==["1234","9079","E_RANGE"]
    import strings_rom as strings
    texts=strings.run()
    assert texts==read(BASE/"strings.json")
    assert len(texts["sample"])==6 and texts["limits"][-1]["bytes"]==982864
    assert texts["cross"]["unique"]==133 and len(texts["invalid"])==39
    assert texts==dict(read(previous.BASE/"strings.json"),binary=digest(BIN))
    assert results==dict(read(previous.BASE/"state-cases.json"),binary=digest(BIN))
    stress=read(BASE/"stress.json")
    assert stress["binary"]==digest(BIN) and stress["stress"]!=digest(BIN)
    assert stress["object"]==read(BASE/"list-cases.json")["object"]
    assert len(stress["entries"])==16 and (stress["valueBytes"],stress["packedBytes"])==(88,4)
    if "--deep" in sys.argv:
        import stress_pages
        assert stress_pages.check()==stress
    import versions_pages,acceptance_pages
    extra=versions_pages.check()
    assert extra==read(BASE/"versions.json") and len(extra["cases"])==90 and extra["visits"]==252
    assert stress["pageEntries"]==3
    assert stress["sharing"]==dict(length=1000000,position=65537,changedNodes=4,sharedNodes=16127,bytes=1248,collections=55)
    acceptance=acceptance_pages.check()
    assert acceptance==read(BASE/"acceptance.json") and acceptance["historicalOnly"]
    assert len(acceptance["controls"])==13 and acceptance["primary"]=="open"
    assert acceptance["groups"]["open"]["deltaDone"]==-1 and acceptance["newModelCalls"]==0
    import lists_dense,large_dense,memory_pages
    lists=lists_dense.check()
    assert lists==read(BASE/"list-cases.json") and len(lists["checks"])==28
    large=read(BASE/"large.json")
    assert large["binary"]==digest(BIN) and large["reference"]==digest(previous.PARENT)
    assert [q["size"] for q in large["edges"]]==[524288,524289,982856,982857]
    assert large["edges"][0]["before"]==large["edges"][0]["after"]
    assert large["edges"][1]["before"]==large["edges"][2]["before"]=="E_RESOURCE"
    assert large["edges"][2]["tableBytes"]==982864 and large["edges"][3]["after"]=="E_RV_TEXT_LIMIT"
    assert len(large["errors"])==5 and len(large["splits"])==12
    if "--deep" in sys.argv:
        from unittest.mock import patch
        with patch.object(large_dense,"PARENT",previous.PARENT):
            assert large==large_dense.check()
    memory=memory_pages.check(read(BASE/"memory.json"))
    assert memory["compilers"]==perf["compilers"]
    assert read(BASE/"editor.json")["binary"]==digest(BIN)
    for name in ("editor","paired","matrix","legacy"):
        old=read(previous.BASE/(name+".json"))
        if name!="paired":
            old["binary"]=digest(BIN)
        if name=="matrix":
            old["previous"]=digest(PARENT)
        assert old==read(BASE/(name+".json")),name
    assert read(BASE/"corpus-addendum.json")["binary"]==digest(BIN)
    assert kit.check()==read(BASE/"kit.json")
    cold=read(BASE/"startup.json")
    assert cold["compilers"]==perf["compilers"] and cold["source"]==digest(startup.SAMPLE)
    assert [r["name"] for r in cold["results"]]==["version","run"]
    for item in cold["results"]:
        assert item["medianMs"]==list(map(median,item["ms"]))
        assert len(item["ms"])==2 and all(len(ms)==20 and min(ms)>0 for ms in item["ms"])
    import page_pages as page
    assert page.render()==page.VIEW.read_bytes()
    assert read(BASE/"screen.json")==dict(widths=[360,1080],examples=4,external=0,view=digest(page.VIEW))
    for link in re.findall(r"\]\((.*?)\)",DOC.read_text("utf8")):
        dest=(DOC.parent/link).resolve()
        assert dest==VER or dest.is_file(),dest
    sources=[ROOT/"tests/pages_suite.py",ROOT/"tests/probe_pages.inc",*Path(__file__).parent.glob("*_pages.py"),ROOT/"tests/dense_suite.py",*Path(__file__).parent.glob("*_dense.py"),states.SENSOR,states.CONTACT,DOC,DOC.with_name("PAGES-PLAN.md"),*(ROOT/k for k in origin["sources"]),SAMPLE,EXAMPLE,ROOT/"tests/test_fixed.py",*INPUT.glob("*"),*Path(__file__).parent.glob("*_rom.py"),*Path(__file__).parent.glob("*_current.py"),
             SAMPLE.with_name("나머지.omni"),ROOT/"tests/source_fixture.py",ROOT/"tests/test_rv64.py",ROOT/"tests/time_relocation.py"]
    return dict(format="omnis-pages/1",versionRuns=extra["visits"],sharing=stress["sharing"],acceptanceControls=len(acceptance["controls"]),singleLiteral982856="982856",stressCount=len(stress["entries"]),limit982857="E_RV_TEXT_LIMIT",listCases=len(lists["checks"]),memberReads=lists["memberReads"],splits=len(large["splits"]),diagnostics=len(large["errors"]),textSamples=len(texts["sample"]),byteQueries=len(texts["probes"]),textNegative=len(texts["invalid"]),textCases=len(texts["compare"]),sumRuns=96,sumRules=results["rules"],rejectedHeaders=len(negative["invalid"]),stateLimits=len(results["refusal"]),unhandled=negative["unhandled"],olderReaders=negative["oldReader"],embedded=9,folders=38,diagnosisProbes=5,assemblyFailures=6,pairedControls=pairs["controls"],aiReplay=history["replaySessions"],aiSource=editor.SOURCE,aiControls=history["controls"],sourceBuild=origin["archive"],standaloneFiles=len(generation["verified"]),
                conversionRules=conv["plans"],conversionTests=conv["checks"],examples=len(conv["samples"]),
                calls=calls["plans"],integration=17,previous=PROOF,binary=digest(BIN),native=188,legacy=39,
                extended=21,addressCases=25,graphs=159,widthChecks=width['total'],fixedMatrix=test['checks'],fixedPolicies=width['plans'],operators=16,vectors=calc["vectors"],nativeArithmetic=calc["counts"],constantRules=const["vectors"],constantExamples=13,malformed=len(result['bad']),profileRules=runs["rules"],profileExamples=8,branches=sum(checked["counts"].values()),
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
