"""Verify 10-1-3-23 and 2-3-1-53 from current files and recorded local responses."""
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile
from zipfile import ZipFile
from pypdf import PdfReader

from test_build_collections import (ROOT,OUT,STAGE,FILES,TOOL,EXE,FRESH,PRIOR,SAFE,LOSS,EXAMPLE,RULES,
                                    execute,digest,ok,programs,matrix,previous,wire)
from test_write_uses import LABELS,result,sites
from review_build_collections import SIZES,MODES,Counts,fixture
from package_build_collections import NAME,DEMO,run_demo
import review_use_controls,test_use_client

def read(key):
    return json.loads((OUT/(key+".json")).read_bytes())

def regression(w,tools):
    for f in OUT.rglob("*.json"):
        if f.name=="verification.json":continue
        entry=json.loads(f.read_bytes())
        if f.name in ("controls.json","config.json"):continue
        target=tools[FILES[0]] if f.name=="focused.json" else tools
        assert entry["toolSha256"]==target,f
    checks={k:read("regression/"+k) for k in ("self","corpus","errors","reviews","examples","native","links","hardware","time")}
    own=checks["self"]
    assert own["generations"]==[[tools["generator.obc"],tools["contracts.obc"]]]*2 and own["childLaunchControlRejected"]
    assert checks["errors"]["rejectedGenerators"]=={"reject":"E_PLAN_CHECK","effect":"E_FOLD_EFFECT"}
    assert checks["reviews"]["matchingBase"]=="renamed" and checks["reviews"]["wrongBase"]=="stale"
    assert sum(len(r["cases"]) for r in checks["examples"]["programs"].values())==27
    assert len(checks["native"]["programs"])==5 and checks["links"]["league"]["value"]=="12"
    assert checks["time"]["prepared"] and len(checks["time"]["inputs"])==2
    h=checks["hardware"]
    assert h["seedVerilogEqual"] and (h["inputs"],h["valid"],h["rangeFailures"])==(2048,1280,768)
    corpus=checks["corpus"]
    assert corpus["reference"]["sha256"]==digest(EXE)
    assert len(corpus["byteIdentical"])==69 and len(corpus["comparedRejections"])==7
    for j,(src,item) in enumerate(corpus["byteIdentical"].items()):
        dst=w/f"fresh{j}.obc"
        ok(FRESH,"build",ROOT/src,dst)
        assert digest(dst)==item["sha256"],src
    for src,code in corpus["comparedRejections"].items():
        dst=w/"never.obc"
        a,b=[execute(t,"build",ROOT/src,dst) for t in (EXE,FRESH)]
        assert a.returncode==b.returncode==code and a.stderr==b.stderr and not dst.exists()
    assert read("referrers/focused")["nativeAndReferenceGraphAgree"] and read("referrers/focused")["staleReadAndWriteRejected"]
    for name,key,total in (("annotations","expressions",3662),("types","statements",8114),
                           ("fields","fields",8534),("words","tokens",65138)):
        assert read(name+"/"+name)["total"][key]==total
    assert sum(x["nodes"] for x in read("layout/locations")["locations"].values())==10184
    assert sum(x["comparisons"] for x in read("fills/states")["cases"])==408
    assert len(read("paths/paths")["programs"])==75 and len(read("cases/cases")["programs"])==59
    assert read("cases/cases")["demo"]["미확인조정"]["value"]==[[1,0,0],[2,10],[3,25],[4,10]]
    assert len(read("results/results")["programs"])==60 and len(read("results/results")["mutants"]["faults"])==13
    assert len(read("results/history")["paths"])==20
    assert read("results/replay")["counts"]==dict(paired=9,badSnapshot=15,functionBlocked=36,historyBlocked=19,
                                                 functionEdits=12,historyEdits=29)
    for key in ("impact/impact","client","members/members","space/space","space/publication","names/names",
                "names/contexts","fills/fills","paths/rounds"):
        assert read(key)["toolSha256"]==tools
    print("PASS compiler generations, corpus, hardware and previous suites",flush=True)

def comparison(w):
    r=read("collections")
    assert r["seed"]==digest(EXE) and r["fresh"]==digest(FRESH) and r["prior"]==digest(PRIOR)
    assert matrix(w,previous(w))==r["matrix"]
    assert [r["matrix"][k] for k in ("extents","positions","outcomes")]==[420,154,12]
    assert len(r["mutants"]["faults"])==15 and not r["mutants"]["legacy"]["collectionCalls"]
    assert len(r["programs"])==52 and sum("error" in v for v in r["programs"].values())==32
    for k,(text,want,detail) in programs().items():
        item=r["programs"][k]
        assert item["sha256"]==sha256(text.encode()).hexdigest()
        if detail: assert detail in item["error"] and "E_UNHANDLED" in item["error"]
        else: assert item["value"]==want
    assert digest(LOSS)==r["programs"]["loss"]["sha256"] and digest(SAFE)==r["programs"]["order"]["sha256"]
    uses=read("uses")
    assert uses["prior"]==digest(PRIOR) and uses["source"]==digest(EXAMPLE)
    assert sites(w)==uses["paths"] and len(uses["paths"])==23
    assert len(uses["guards"]["errors"])==16 and uses["guards"]["unsafeDestinations"]==4
    assert len({tuple(v["order"]) for v in uses["orders"].values()})==6
    for row in uses["orders"].values():
        assert row["original"]["value"]==result()
        for i,label in enumerate(LABELS):
            changed=row["changes"][label]
            assert changed["value"]==result(i) and changed["proof"]["verified"] and changed["proof"]["count"]==1
    order=uses["orders"]["0"]
    for name,rec in [("주문시간",order["original"]),*order["changes"].items()]:
        pkg=OUT/(name+".ons")
        assert digest(pkg)==rec["sha256"] and json.loads(ok(FRESH,"run",pkg))==rec["value"]
    costs=read("cost")
    assert costs["prior"]==digest(PRIOR) and len(costs["builds"])==5
    for key,row in costs["builds"].items():
        if key in ("contracts.omni","generator.omni"):assert row["sourceSha256"]==digest(STAGE/key)
        assert set(row["samples"])=={"previous","current"}
        for mode,samples in row["samples"].items():
            assert len(samples)==4
            for field in ("ms","peakWorkingSet"):
                assert row["medians"][mode][field]==round(median(v[field] for v in samples),3)
    count=Counts()
    for n in SIZES:
        case=costs["cases"][str(n)]
        pkg,text,tag,order=fixture(w,n)
        assert digest(pkg)==case["sha256"] and case["source"]==count(text)
        for j in range(6):
            rows=case[str(j)]
            assert set(rows)==set(MODES) and len({tuple(row["images"]) for row in rows.values()})==1
            for mode,item in rows.items():
                ev=item["events"];q=item["queries"]
                assert q==(2 if mode=="function" else 1) and len(item["calls"])==q+5
                assert item["tokens"]==count(wire(ev)) and item["query"]==count(wire(ev[:q]))
                assert item["edit"]==count(wire(ev[q+1]["args"])) and json.loads(ev[-1]["reply"])==result(j%3)
                assert item["peak"]==max(x["peakWorkingSet"] for x in item["calls"])
                assert item["ms"]==round(sum(x["ms"] for x in item["calls"]),3)
        for mode in MODES:
            for key,val in case["medians"][mode].items():
                assert val==median(case[str(j)][mode][key] for j in range(6))
    assert review_use_controls.audit()==read("controls")
    print("PASS collection rules, uses, three query modes, Python AST and Git controls",flush=True)

def delivery(w,tools):
    receipt=read("archive")
    assert receipt["sha256"]==digest(OUT/NAME) and receipt["activeProcessLimit"]==1 and receipt["path"]==""
    assert receipt["rejected"]==3 and receipt["unknownOrderRejected"] and receipt["archive"]==NAME
    assert receipt["recompiled"]==["generator.obc","contracts.obc"]
    guide=ROOT/"docs/implementation/BUILD-COLLECTIONS.md"
    pdf=ROOT/"output/pdf/OMNIS_주문시간과목록검사_0.23-dev.pdf"
    doc=PdfReader(pdf)
    assert len(doc.pages)==len(doc.outline)==2 and all(len(x.get("/Annots",[]))==1 for x in doc.pages)
    first,second=(p.extract_text() for p in doc.pages)
    assert "�" not in first+second and "./주문체험.ps1 -Order 배달" in first
    text=guide.read_text(encoding="utf8")
    for link in re.findall(r"\]\(([^)]+)\)",text):
        target=(guide.parent/link).resolve()
        assert target.exists() or target==OUT/"verification.json",target
    snippets=re.findall(r"\x60{3}powershell\n(.*?)\x60{3}",text,re.S)
    assert len(snippets)==2
    for mode,r in read("models")["combined"].items():
        e=r["edit"]
        assert f'{e["correct"]} / 36' in second and r["missedHolds"]==12
        assert all(f'{e["perCorrect"]["o200k_base"]:,.2f}' in section for section in (text,second))
    assert "o200k_base" in second and "2-3-1-53-2" in second
    for item in read("cost")["cases"]["97"]["1"].values():
        assert all(f'{item["tokens"]["o200k_base"]:,}' in section for section in (text,second))
    with ZipFile(OUT/NAME) as z:
        assert z.testzip() is None and len(z.namelist())==13
        assert {n:sha256(z.read(n)).hexdigest() for n in z.namelist()}==receipt["files"]
        for name,h in receipt["files"].items():
            assert Path(name).name==name and name not in ("",".","..")
            if name in tools or name in ("contracts.omni","generator.omni"):assert digest(STAGE/name)==h
            (w/name).write_bytes(z.read(name))
    for f in (EXAMPLE,LOSS,SAFE,DEMO,OUT/"주문시간.ons"):assert digest(w/f.name)==digest(f)
    base=read("uses")["orders"]["0"]
    for i,snippet in enumerate(snippets):
        p=subprocess.run(["pwsh","-NoProfile","-Command","$ErrorActionPreference='Stop'\n"+snippet],
                         cwd=w,capture_output=True,timeout=90)
        assert not p.returncode and not p.stderr,(p.stderr,p.stdout[:600])
        output=p.stdout.decode()
        if not i:
            assert output.splitlines()[:-1]==receipt["preview"]["배달"]["output"]
            folder,=w.glob("주문결과-*")
            assert {f.name:digest(f) for f in folder.glob("*.obc")}==receipt["preview"]["배달"]["images"]
        else:
            assert json.loads(output)==base["changes"]["배달"]["proof"]
            assert digest(w/"검토후보.ons")==digest(OUT/"배달.ons")
    assert run_demo(w,base)==receipt["preview"] and digest(w/"주문시간.ons")==base["original"]["sha256"]
    print("PASS 13-file archive, 3 destinations, refusals, guide and PDF",flush=True)
    return guide,pdf

def verify():
    tools={k:digest(STAGE/k) for k in FILES}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp: guide,pdf=delivery(Path(tmp),tools)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp: regression(Path(tmp),tools)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp: comparison(Path(tmp))
    replay=test_use_client.audit()
    assert replay==read("replay")
    counts=replay["counts"]
    good=counts["functionEdits"]+counts["usesEdits"]
    bad=counts["functionBlocked"]+counts["usesBlocked"]
    assert (good,bad)==(46,50)
    files=[EXAMPLE,SAFE,LOSS,DEMO,RULES,guide,pdf,ROOT/"build.ps1",
           *(ROOT/"src/seed"/n for n in ("main.c","result_rules.inc","result_flow.inc","collection_rules.inc","structure_tools.inc")),
           *(ROOT/"src/bootstrap/bind"/n for n in ("결과검사.omni","대조검사.omni","흐름검사.omni","인자검사.omni",
                                                 "local_vm.c","local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("write_history.inc","write_uses.inc","verify_read.inc","find_reads.inc",
                                                   "prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_collections.py","test_write_uses.py","verify_build_collections.py",
              "review_build_collections.py","trial_use_choices.py","test_use_client.py","review_use_controls.py",
              "package_build_collections.py","test_build_results.py","test_write_history.py","test_history_client.py",
              "trial_history_choices.py","review_build_results.py","review_case_controls.py","test_standalone_build.py",
              "review_build_paths.py","review_build_types.py","test_build_cases.py","test_build_paths.py","test_round_paths.py",
              "test_build_fills.py","review_representation.py","review_field_model.py","trial_light_choices.py")),
           *(ROOT/"experiments/ai_view"/n for n in ("use_selection.py","history_selection.py","member_selection.py",
                                                     "write_selection.py","benchmark.py","compare.py")),
           ROOT/"tmp/pdfs/review_build_collections.py",ROOT/"tmp/pdfs/review_selected_files.py"]
    refs={f.relative_to(OUT).as_posix():digest(f) for f in sorted(OUT.rglob("*"))
          if f.is_file() and f.name not in ("verification.json",NAME)}
    final={"toolSha256":tools,"priorZip":digest(PRIOR),"zipSha256":digest(OUT/NAME),"newSeed":digest(FRESH),
           "programsMatched":69,"rejectionsMatched":7,"rv64Programs":5,"hardwareInputs":2048,
           "pathCases":sum(read("paths/paths")["kernels"]["matrices"]),"collectionDecisions":586,"collectionPrograms":52,
           "executed":20,"refused":32,"badCheckers":15,"usePaths":23,"orderEdits":18,"invalidWriteRequests":16,
           "regressionSuites":9,"fieldComparisons":408,"pairedTaskRuns":54,"buildRuns":40,
           "modelSelections":96,"confirmedReplays":good,"heldOrDenied":bad,
           "pdfPages":2,"guideExamples":2,"pythonGitEdits":18,"receipts":refs,
           "files":{f.relative_to(ROOT).as_posix():digest(f) for f in files}}
    (OUT/"verification.json").write_text(json.dumps(final,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS collection coverage and consumer evidence",len(refs),len(files))
if __name__=="__main__":verify()
