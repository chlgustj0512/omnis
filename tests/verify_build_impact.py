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
from test_build_impact import OUT, ROOT, FILES, STAGE, EXAMPLE, EXE, FRESH, PRIOR, ok, digest, execute
from package_build_impact import DEMO, NAME
from review_build_impact import Counts, wire, totals

def verify():
    refs={}
    def read(key):
        path=OUT/(key+".json")
        refs[path.relative_to(OUT).as_posix()]=digest(path)
        return json.loads(path.read_bytes())
    tools={n:digest(STAGE/n) for n in FILES}
    archive,impact,cost,client=[read(k) for k in ("archive","impact","cost","client")]
    suites={k:read("regression/"+k) for k in ("self","corpus","errors","reviews","examples","native","links","hardware","time")}
    ann,types,fields,words,layout=[read(k) for k in ("annotations/annotations","types/types","fields/fields","words/words","layout/locations")]
    ref=read("referrers/focused")
    assert all(r["toolSha256"]==tools for r in [archive,impact,cost,client,ann,types,fields,words,layout,*suites.values()])
    assert ref["toolSha256"]==tools[FILES[0]] and ref["nativeAndReferenceGraphAgree"] and ref["staleReadAndWriteRejected"]
    assert len(client["errors"])==8
    assert impact["source"]==digest(EXAMPLE) and impact["prior"]==digest(PRIOR)
    assert impact["seed"]==digest(EXE) and impact["freshSeed"]==digest(FRESH)
    assert archive["archive"]==NAME and archive["sha256"]==digest(OUT/NAME)
    assert archive["activeProcessLimit"]==1 and archive["path"]==""
    assert archive["files"][DEMO.name]==digest(DEMO) and len(archive["preview"]["images"])==8
    assert all(archive["files"][k]==v for k,v in tools.items())
    for key in ("generator.omni","contracts.omni"):
        assert ann["documents"][key]["sha256"]==archive["files"][key]==digest(STAGE/key)
    assert len(ann["documents"])==89 and ann["total"]["expressions"]==3413 and len(ann["negative"])==15
    assert len(ann["routes"])==10 and len(ann["faults"]["mutants"])==5
    assert types["total"]["statements"]==7502 and fields["total"]["fields"]==7853
    assert words["total"]["tokens"]==61598
    assert sum(x["nodes"] for x in layout["locations"].values())==9572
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
    outputs={key+".ons":digest(OUT/(key+".ons")) for key in demo["runs"]}
    assert all(outputs[k+".ons"]==v["sha256"] for k,v in demo["runs"].items())
    assert len(set(outputs.values()))==4
    count=Counts()
    assert cost["modelCalls"]==0 and set(cost["scopes"])=={"3","24","97"}
    assert cost["before"]==digest(OUT/"before-pages/contracts.obc")
    assert cost["beforeSource"]==digest(OUT/"before-pages/contracts.omni")
    for size,report in cost["scopes"].items():
        assert set(report["cases"])=={"one","price","stop"}
        for scenario,pair in report["cases"].items():
            assert set(pair)=={"full","brief"}
            a,b=pair["full"][0]["events"],pair["brief"][0]["events"]
            assert a[:1]==b[:1] and a[2:]==b[2:]
            assert a[1]["args"]+["--summary"]==b[1]["args"]
            assert a[-1]=={"direct":2,"roots":int(size),"here":2,"reads":3,"verified":"stopped" if scenario=="stop" else "edited"}
            for col in ("candidate","obc","change"):
                assert len({wire(v[col]) for data in pair.values() for v in data})==1
            for runs in pair.values():
                events=runs[0]["events"]
                assert len(runs)==3
                for r in runs:
                    assert r["tokens"]==count(wire(events)) and r["lookup"]==count(wire(events[1]))
                    assert r["change"]==(count(wire(events[2]["args"])) if scenario!="stop" else None)
                    assert bool(r["candidate"])==bool(r["obc"])==(scenario!="stop")
                    assert len(r["calls"])==(1 if scenario=="stop" else 5)
        for k,summary in report["summary"].items():
            assert summary==totals([r for case in report["cases"].values() for r in case[k]])
            assert (summary["attempts"],summary["edited"],summary["retries"])==(9,6,0)
    for info in impact["stress"]:
        n=info["size"]
        chain=cost["chains"][str(n)]
        assert chain["source"]==info["sha256"] and info["steps"]==2*n-1
        for k,runs in chain["runs"].items():
            assert len(runs)==4 and all(x["returncode"]==(3 if k=="before" and n>97 else 0) for x in runs)
            assert all("E_RESOURCE" in x["error"] for x in runs if x["returncode"])
            assert chain["summary"][k]=={"completed":sum(not x["returncode"] for x in runs),
                        "medianMs":round(median(x["ms"] for x in runs),3),"peak":max(x["peakWorkingSet"] for x in runs)}
    pdf=ROOT/"output/pdf/OMNIS_입장권과변경범위_0.23-dev.pdf"
    doc=PdfReader(pdf)
    assert len(doc.pages)==len(doc.outline)==2 and all(len(x.get("/Annots",[]))==1 for x in doc.pages)
    first,second=(p.extract_text() for p in doc.pages)
    assert "�" not in first+second and "./입장권체험.ps1" in first and "7,000원" in first
    assert all(k in second for k in ("8,538.00","552.00","93.5%","2,729","1,365","155개"))
    guide=ROOT/"docs/implementation/BUILD-IMPACT.md"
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
                generated,=work.glob("입장권결과-*")
                assert {p.name:digest(p) for p in generated.glob("*.obc")}==archive["preview"]["images"]
            else:
                assert all(w in result for w in ("readsHere","readsTotal","정가","입장권","주문","주함수"))
        assert digest(work/"입장권.ons")==outputs["입장권.ons"]
        for i,(key,record) in enumerate(corpus["byteIdentical"].items()):
            image=work/(str(i)+".obc")
            ok(FRESH,"build",ROOT/key,image)
            assert digest(image)==record["sha256"]
        for key,code in corpus["comparedRejections"].items():
            dest=work/"invalid.obc"
            before,after=(execute(t,"build",ROOT/key,dest) for t in (EXE,FRESH))
            assert before.returncode==after.returncode==code and before.stderr==after.stderr and not dest.exists()
    files=[EXAMPLE,DEMO,guide,pdf,ROOT/"src/seed/structure_tools.inc",
           *(ROOT/"src/bootstrap/bind"/n for n in ("local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("impact.inc","영향경로.omni","prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_impact.py","review_build_impact.py","package_build_impact.py","verify_build_impact.py")),
           ROOT/"tmp/pdfs/review_build_impact.py"]
    final={"toolSha256":tools,"priorZip":digest(PRIOR),"zipSha256":digest(OUT/NAME),"newSeed":digest(FRESH),
           "programsMatched":69,"rejectionsMatched":7,"rv64Programs":5,"hardwareInputs":2048,
           "programs":len(impact["corpus"]),"impact":stats,"graphs":impact["kernels"],"longChains":impact["stress"],
           "brokenKernelsRejected":7,"invalidRequestsRejected":len(demo["rejections"]),"exampleHashes":outputs,
           "modelCalls":0,"scopeTrials":54,"scopeEdits":36,"scopeStops":18,
           "costs":{k:v["summary"] for k,v in cost["scopes"].items()},"pdfPages":2,"guideExamples":2,
           "receipts":refs,"files":{x.relative_to(ROOT).as_posix():digest(x) for x in files}}
    (OUT/"verification.json").write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS archive, 2 guide examples, 8 price runs, 9 regression suites, 69 programs, 155 impact sets, 134 routes, 42 reads, 54 task logs, PDF")

if __name__=="__main__": verify()
