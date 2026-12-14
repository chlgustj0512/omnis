"""Audit the actual shipped files, proof tables and exact commands in the Korean guide."""
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
from zipfile import ZipFile

from pypdf import PdfReader
from test_build_names import OUT, ROOT, FILES, STAGE, EXAMPLE, EXE, FRESH, PRIOR, ok, digest, execute
from package_build_names import DEMO, NAME
from review_build_names import Counts, wire, summarize, MODELS, replay
from collections import Counter

def verify():
    refs={}
    def read(key):
        path=OUT/(key+".json")
        refs[path.relative_to(OUT).as_posix()]=digest(path)
        return json.loads(path.read_bytes())
    tools={n:digest(STAGE/n) for n in FILES}
    archive,impact,cost,client=[read(k) for k in ("archive","impact/impact","cost","client")]
    suites={k:read("regression/"+k) for k in ("self","corpus","errors","reviews","examples","native","links","hardware","time")}
    ann,types,fields,words,layout=[read(k) for k in ("annotations/annotations","types/types","fields/fields","words/words","layout/locations")]
    ref=read("referrers/focused")
    assert all(r["toolSha256"]==tools for r in [archive,impact,cost,client,ann,types,fields,words,layout,*suites.values()])
    assert ref["toolSha256"]==tools[FILES[0]] and ref["nativeAndReferenceGraphAgree"] and ref["staleReadAndWriteRejected"]
    assert len(client["errors"])==8
    data=read("names")
    assert data["toolSha256"]==tools and data["source"]==digest(EXAMPLE) and data["previous"]==cost["previous"]==digest(PRIOR)
    assert data["seed"]==digest(EXE) and data["fresh"]==digest(FRESH)
    assert impact["source"]==digest(ROOT/"tests/입장권.omni")
    assert impact["seed"]==digest(EXE) and impact["freshSeed"]==digest(ROOT/"build/omnis-impact-seed.exe")
    assert archive["archive"]==NAME and archive["sha256"]==digest(OUT/NAME)
    assert archive["activeProcessLimit"]==1 and archive["path"]==""
    assert archive["files"][DEMO.name]==digest(DEMO) and len(archive["preview"]["images"])==5
    assert all(archive["files"][k]==v for k,v in tools.items())
    for key in ("generator.omni","contracts.omni"):
        assert ann["documents"][key]["sha256"]==archive["files"][key]==digest(STAGE/key)
    assert len(ann["documents"])==89 and ann["total"]["expressions"]==3504 and len(ann["negative"])==15
    assert len(ann["routes"])==10 and len(ann["faults"]["mutants"])==5
    assert types["total"]["statements"]==7730 and fields["total"]["fields"]==8122
    assert words["total"]["tokens"]==63180
    assert sum(x["nodes"] for x in layout["locations"].values())==9800
    assert len(layout["errors"])==20 and len(layout["mutations"])==6
    assert suites["self"]["generations"]==[[tools["generator.obc"],tools["contracts.obc"]]]*2
    assert suites["self"]["childLaunchControlRejected"] and suites["self"]["activeProcessLimit"]==1
    assert suites["errors"]["rejectedGenerators"]=={"reject":"E_PLAN_CHECK","effect":"E_FOLD_EFFECT"}
    assert suites["reviews"]["matchingBase"]=="renamed" and suites["reviews"]["wrongBase"]=="stale"
    assert len(suites["examples"]["programs"])==13 and sum(len(v["cases"]) for v in suites["examples"]["programs"].values())==27
    assert len(suites["native"]["programs"])==5 and suites["links"]["league"]["value"]=="12"
    hw=suites["hardware"]
    assert hw["seedVerilogEqual"] and (hw["inputs"],hw["valid"],hw["rangeFailures"])==(2048,1280,768)
    assert suites["time"]["prepared"] and len(suites["time"]["inputs"])==2
    stats={k:sum(r[k] for r in impact["corpus"].values()) for k in ("statements","edges","explanations","valueReads","rootChecks")}
    assert stats==dict(statements=155,edges=110,explanations=134,valueReads=42,rootChecks=290)
    assert len(impact["corpus"])==9 and impact["kernels"]=={"cases":40,"visited":602,"invalid":4}
    assert len(impact["faults"]["mutants"])==7 and impact["faults"]["previousRejectedForImpact"]
    demo=impact["demo"]
    assert len(demo["rejections"])==17 and demo["unrelated"]["steps"]==[]
    assert [x["via"] for x in demo["why"]["steps"]]==["start","parent","reference","parent","reference","parent"]
    assert [demo["runs"][key]["later"] for key in ("입장권","한장할인","한장고정","정가변경")]==[10000,7000,8000,8000]
    outputs={key+".ons":digest(OUT/"impact"/(key+".ons")) for key in demo["runs"]}
    assert all(outputs[k+".ons"]==v["sha256"] for k,v in demo["runs"].items())
    assert len(set(outputs.values()))==4
    count=Counts()
    replay(True)
    initial=read("initial/cost")
    trial_0=read("initial/names")
    assert initial["toolSha256"]==trial_0["toolSha256"]
    assert trial_0["scopes"]["bound"]["stats"]["nameCandidates"]==33151
    assert data["scopes"]["bound"]["stats"]["nameCandidates"]==1020
    assert len(data["diagnostics"])==10 and len(data["mutants"])==5 and len(data["invalid"])==18
    contexts=read("contexts")
    assert contexts["toolSha256"]==tools and set(contexts["cases"])=={"state","module","failure","nested","task","record"}
    for pair in contexts["cases"].values():
        a,b=pair["ref"],pair["int"]
        assert a[0]["value"]==b[0]["value"]==b[1]["value"]!=a[1]["value"]
        assert len({r["package"] for r in a+b})==4
    for name,item in data["demo"].items():
        old=trial_0["demo"][name]
        assert all(item[k]==old[k] for k in ("sha256","obc","value"))
        if "later" in item:
            assert all(item["later"][k]==old["later"][k] for k in ("sha256","obc","value"))
    assert data["demo"]["2-ref"]["later"]["value"]==[[80,55,80],[40,40,40]]
    assert data["demo"]["2-int-60"]["later"]["value"]==[[80,60,80],[40,40,40]]
    for name,info in cost["builds"].items():
        assert len(info["orders"])==len({tuple(o) for o in info["orders"]})==6
        assert info["obcSha256"]==initial["builds"][name]["obcSha256"]
        for mode,runs in info["samples"].items():
            assert len(runs)==6 and set(info["medians"])=={"initial","previous","current"}
            for field in ("ms","peakWorkingSet"):
                assert info["medians"][mode][field]==round(median(x[field] for x in runs),3)
    counts=Counter()
    for model in MODELS:
        folder=OUT/"models"/model.replace(":","-")
        config=json.loads((folder/"config.json").read_bytes())
        assert config["toolSha256"]==trial_0["toolSha256"]
        for size in config["inputs"]:
            assert config["inputs"][size]==cost["inputs"][size]["package"]["hash"]
        def rows(file): return list(map(json.loads,file.read_bytes().splitlines()))
        raw=rows(folder/"trials.jsonl")
        replayed=rows(folder/"execution.jsonl")
        earlier=rows(OUT/"initial"/(folder.name+".jsonl"))
        assert len(raw)==len(replayed)==len(earlier)==36
        for source,r,prev in zip(raw,replayed,earlier,strict=True):
            assert all(r[k]==prev[k]==v for k,v in source.items())
            size,index,mode,seed=r["key"]
            assert r["correct"]==(index==r["action"])
            for lang,record in r["clients"].items():
                assert record["events"]==prev["clients"][lang]["events"]
                assert record["wire"]==count(wire(record["events"]))
                assert record["correct"]==r["correct"]
                assert bool(record["candidate"])==(r["action"] in (0,1))
            counts[r["clients"]["omnis"]["independentIntentTest"]]+=1
        assert summarize(replayed)==cost["models"][model]
    assert counts==Counter(verified=32,hold=4,missing=4,**{"blocked-by-hold":20,"wrong-edit":12}),counts
    for k,groups in cost["verify"].items():
        for group in groups.values():
            assert len(group)==4 and all(count(wire(x["events"]))==x["wire"] for x in group)
    pdf=ROOT/"output/pdf/OMNIS_세조명과이름연결_0.23-dev.pdf"
    doc=PdfReader(pdf)
    assert len(doc.pages)==len(doc.outline)==2 and all(len(x.get("/Annots",[]))==1 for x in doc.pages)
    first,second=(p.extract_text() for p in doc.pages)
    assert "�" not in first+second and "./세조명체험.ps1" in first
    assert all(k in second for k in ("33,151","1,020","13/18","9/18","5/18","verify-read"))
    guide=ROOT/"docs/implementation/BUILD-NAMES.md"
    text=guide.read_text(encoding="utf8")
    for link in re.findall(r"\]\(([^)]+)\)",text):
        target=(guide.parent/link).resolve()
        assert target.exists() or target==OUT/"verification.json",target
    snippets=re.findall(r"\x60{3}powershell\n(.*?)\x60{3}",text,re.S)
    assert len(snippets)==2
    corpus=suites["corpus"]
    assert len(corpus["byteIdentical"])==69 and len(corpus["comparedRejections"])==7
    assert corpus["reference"]["sha256"]==digest(EXE)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        with ZipFile(OUT/NAME) as z:
            assert z.testzip() is None and len(z.namelist())==11
            assert {n:sha256(z.read(n)).hexdigest() for n in z.namelist()}==archive["files"]
            for n in archive["files"]: (work/n).write_bytes(z.read(n))
        for index,snippet in enumerate(snippets):
            proc=subprocess.run(["pwsh","-NoProfile","-Command","$ErrorActionPreference='Stop'\n"+snippet],
                           cwd=work,capture_output=True,timeout=90)
            assert not proc.returncode and not proc.stderr,(proc.stderr,proc.stdout[:700])
            result=proc.stdout.decode()
            if not index:
                assert result.splitlines()[:-1]==archive["preview"]["output"]
                generated,=work.glob("조명결과-*")
                assert {p.name:digest(p) for p in generated.glob("*.obc")}==archive["preview"]["images"]
            else:
                assert json.loads(result)["verified"]=="ref",result
        assert digest(work/"세조명.ons")==digest(OUT/"세조명.ons")
        for i,(key,record) in enumerate(corpus["byteIdentical"].items()):
            image=work/(str(i)+".obc")
            ok(FRESH,"build",ROOT/key,image)
            assert digest(image)==record["sha256"]
        for key,code in corpus["comparedRejections"].items():
            dest=work/"invalid.obc"
            before,after=(execute(t,"build",ROOT/key,dest) for t in (EXE,FRESH))
            assert before.returncode==after.returncode==code and before.stderr==after.stderr and not dest.exists()
    files=[EXAMPLE,DEMO,guide,pdf,ROOT/"src/seed/structure_tools.inc",ROOT/"src/seed/main.c",ROOT/"tests/test_read_contracts.py",
           *(ROOT/"src/bootstrap/bind"/n for n in ("이름연결.omni","지역연결.omni","local_vm.h","source_vm.inc","names_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("verify_read.inc","local_names.inc","prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_names.py","review_build_names.py","trial_light_choices.py","package_build_names.py","verify_build_names.py")),
           ROOT/"tmp/pdfs/review_build_names.py"]
    for ext in ("*.json","*.jsonl","*.ons"):
        for file in OUT.rglob(ext):
            if file.name!="verification.json": refs[file.relative_to(OUT).as_posix()]=digest(file)
    final={"toolSha256":tools,"priorZip":digest(PRIOR),"zipSha256":digest(OUT/NAME),"newSeed":digest(FRESH),
           "programsMatched":69,"rejectionsMatched":7,"rv64Programs":5,"hardwareInputs":2048,"impact":stats,
           "bindingErrors":10,"mutantsRejected":5,"invalidRequestsRejected":18,"modelCalls":72,"clientReplays":144,
           "extraContexts":6,"extraExecutions":24,"extraWrongModesRejected":12,
           "independentIntentTest":dict(counts),"pdfPages":2,"guideExamples":2,"receipts":refs,
           "files":{x.relative_to(ROOT).as_posix():digest(x) for x in files}}
    (OUT/"verification.json").write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS archive, example replay, 9 suites, 69 programs, 72 model answers, both clients, one-read verification, PDF",counts)

if __name__=="__main__": verify()
