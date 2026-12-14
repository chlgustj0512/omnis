"""Release evidence for 10-1-3-25 / 2-3-1-55 on a single compiler generation."""
from pathlib import Path
from zipfile import ZipFile
import tempfile,json
from hashlib import sha256
from pypdf import PdfReader
from test_build_stages import (ROOT,OUT,EXE,FRESH,STAGE,FILES,TOOL,PRIOR,EARLY,EXAMPLE,LOSS,RULES,
                               tools as current,previous,digest,uid,revision,ok,execute,cases,wire)
from package_build_stages import gallery,run_demo,NAME
from review_field_copies import fixture,answer,Counts,SIZES,STYLES,LABELS
from review_field_trials import record,groups
from trial_field_routes import trial,MODELS,collect
from trial_field_python import HERE,inputs,STYLES as PY_STYLES,summary
from review_field_transcripts import replay as python_replay

def read(name):
    return json.loads((OUT/(name+".json")).read_bytes())

def regressions(w,tools):
    for f in OUT.rglob("*.json"):
        if f.name in ("verification.json","예약조회.json"):continue
        item=json.loads(f.read_bytes())
        assert item["toolSha256"]==(tools[FILES[0]] if f.name=="focused.json" else tools),f
    checks={k:read("regression/"+k) for k in ("self","corpus","errors","reviews","examples","native","links","time","hardware")}
    assert checks["self"]["generations"]==[[tools["generator.obc"],tools["contracts.obc"]]]*2
    assert checks["self"]["childLaunchControlRejected"]
    assert checks["errors"]["rejectedGenerators"]=={"reject":"E_PLAN_CHECK","effect":"E_FOLD_EFFECT"}
    assert checks["reviews"]["wrongBase"]=="stale" and checks["reviews"]["matchingBase"]=="renamed"
    assert sum(len(v["cases"]) for v in checks["examples"]["programs"].values())==27
    assert len(checks["native"]["programs"])==5 and checks["links"]["league"]["value"]=="12"
    assert checks["time"]["prepared"]
    hw=checks["hardware"]
    assert hw["seedVerilogEqual"] and (hw["inputs"],hw["valid"],hw["rangeFailures"])==(2048,1280,768)
    corpus=checks["corpus"]
    assert corpus["reference"]["sha256"]==digest(EXE)
    assert len(corpus["byteIdentical"])==69 and len(corpus["comparedRejections"])==7
    for i,(file,item) in enumerate(corpus["byteIdentical"].items()):
        dest=w/f"fresh{i}.obc";ok(FRESH,"build",ROOT/file,dest)
        assert digest(dest)==item["sha256"],file
    for src,code in corpus["comparedRejections"].items():
        dest=w/"refused.obc"
        a,b=[execute(t,"build",ROOT/src,dest) for t in (EXE,FRESH)]
        assert a.returncode==b.returncode==code and a.stderr==b.stderr and not dest.exists()
    for name,key,total in (("annotations","expressions",3730),("types","statements",8291),
                          ("fields","fields",8660),("words","tokens",66000)):
        assert read(name+"/"+name)["total"][key]==total
    assert sum(x["nodes"] for x in read("layout/locations")["locations"].values())==10361
    assert sum(x["comparisons"] for x in read("fills/states")["cases"])==408
    for key,n in (("paths",75),("cases",59),("results",60),("collections",52)):
        assert len(read(key+"/"+key)["programs"])==n
    assert len(read("results/history")["paths"])==20 and len(read("collections/uses")["paths"])==23
    assert read("collections/replay")["counts"]==dict(functionBlocked=34,usesBlocked=16,functionEdits=14,usesEdits=32)
    assert read("results/replay")["counts"]==dict(paired=9,badSnapshot=15,functionBlocked=36,historyBlocked=19,functionEdits=12,historyEdits=29)
    for key in ("impact/impact","client","members/members","space/space","space/publication","names/names","names/contexts",
                "fills/fills","paths/rounds"):
        assert read(key)["toolSha256"]==tools
    print("PASS generations, stable bytecode and rejections, historical checks",flush=True)

def bundle(w):
    a=read("archive")
    assert a["sha256"]==digest(OUT/NAME)
    stage=w/"배포 검수";stage.mkdir()
    with ZipFile(OUT/NAME) as z:
        assert z.testzip() is None and len(z.namelist())==len(gallery())==len(a["files"])==13
        for f in gallery():
            assert z.read(f.name)==f.read_bytes() and digest(f)==a["files"][f.name]
            (stage/f.name).write_bytes(z.read(f.name))
    assert run_demo(stage,a["products"])==a["preview"]
    pdf=ROOT/"output/pdf/OMNIS_배송비와입력검사_0.23-dev.pdf"
    reader=PdfReader(pdf)
    assert len(reader.pages)==2
    for i,page in enumerate(reader.pages):
        assert len(page["/Annots"])==1
        assert ("주소 없음" if not i else "11,474") in page.extract_text()
    return pdf


def check_stages(w):
    stats=read("stages")
    assert stats["seed"]==digest(EXE) and stats["prior"]==digest(PRIOR) and stats["fresh"]==digest(FRESH)
    assert len(stats["matrix"]["value"])==108 and len(stats["mutants"]["faults"])==9
    assert not stats["mutants"]["legacy"]["stageCalls"]
    examples=stats["programs"]
    assert len(examples)==16 and sum("error" in row for row in examples.values())==10
    for name,src,want,parts in cases():
        row=examples[name]
        assert row["source"]==sha256(src.encode()).hexdigest()
        if want is None:assert all(k in row["explanation"] for k in parts)
        else:assert row["value"]==want
    prior=read("records/records")
    assert len(prior["programs"])==48 and len(prior["mutants"]["faults"])==12
    assert len(read("records/copies")["paths"])==17 and read("records/keywords")["tested"]==1002
    assert len(read("records/comparison-review")["programs"])==11
    field=read("field");demo=field["demo"]
    assert len(field["graphs"])==22 and len(field["gates"])==3
    p,dest=[OUT/k for k in ("배송비사본.ons","일반요금변경.ons")]
    for k,src in (("before",p),("after",dest)):assert digest(src)==demo[k]["source"]
    q=demo["query"]
    args=[p,revision(p),dest,q["statement"],str(q["index"]),q["old"],"int","3500"]
    assert json.loads(ok(TOOL,"verify-reads",*args))==demo["proof"]
    for g in demo["graphs"]:
        assert json.loads(ok(TOOL,"uses-of",p,revision(p),"--field",g["field"],q["statement"]))==g
    print("PASS rule matrix, profile mismatches, explanations, legacy records and parcel",flush=True)

def check_experiment(w):
    data=read("cost");control=read("controls");trials=read("trials")
    assert data["prior"]==digest(PRIOR) and len(data["builds"])==5
    count=Counts()
    for n in SIZES:
        p,text,tag,order,roots=fixture(w,n)
        case=data["cases"][str(n)]
        assert digest(p)==case["sha256"] and case["source"]==count(text)
        for index in range(6):
            row=case[str(index)]
            assert row["body"]["events"][2:]==row["field"]["events"][2:]
            for k in STYLES:
                info=row[k];events=info["events"]
                assert len(events)==8 and len(info["calls"])==7
                assert count(wire(events))==info["tokens"] and count(wire(events[:2]))==info["query"]
                assert events[2]["reviewed"]==roots[LABELS[index%3]][0]
                assert json.loads(events[-1]["reply"])==answer(index%3)
                assert json.loads(events[4]["reply"])["verified"]
        prog=control["cases"][str(n)]
        for view in prog["omnis"].values():assert view and view["tokens"]==count(view["text"])
        for k in PY_STYLES:
            assert prog[k]["tokens"]==count(prog[k]["text"])
            for i,name in enumerate(LABELS):
                assert prog[k]["edits"][name]["result"]==answer(i)
    responses=trial(True);combined=[];n_calls=0
    for m,entries in responses.items():
        attempts=[record(m,r,data,count) for r in entries]
        assert trials["byModel"][m]==dict(measurements=attempts,summary=groups(attempts))
        combined.extend(attempts)
        n_calls+=sum(len(r["attempts"]) for r in entries)
    assert trials["combined"]==groups(combined) and n_calls==180
    assert trials["replay"]==dict(edits=41,holds=48,unresolved=31)
    for k,a,b,c in (("body",4,9,103267),("field",32,32,124657)):
        result=trials["combined"][k]["change"]
        assert (result["first"],result["correct"],result["allEvents"]["o200k_base"]["total"])==(a,b,c)
        assert trials["combined"][k]["hold"]["first"]==12
    params=inputs();reports=read("python/summary");calls=0
    for m in MODELS:
        rows=collect(m,None,params,True,root=HERE,styles=PY_STYLES)
        for k in PY_STYLES:
            assert reports["models"][m][k]["all"]==summary([r for r in rows if r["key"][2]==k])
        calls+=sum(len(r["attempts"]) for r in rows)
    assert reports["calls"]==calls
    p=read("python/transcripts")
    measures,metrics=python_replay(count,p["cases"],params)
    assert len(measures)==240 and p["measurements"]==measures and p["summary"]==metrics
    for style in PY_STYLES:
        observed=metrics[style+"/field/change"]["modelWire"]
        expected=trials["combined"]["field"]["change"]["modelWire"]
        assert observed=={k:{"total":v["total"],"perSuccess":v["perSuccess"]} for k,v in expected.items()}
    print("PASS two models, new prompts, retries, byte-identical destination views and token totals",flush=True)
    return n_calls+calls

def main():
    tools=current()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        check_stages(w);regressions(w,tools);pdf=bundle(w);calls=check_experiment(w)
    guide=ROOT/"docs/implementation/BUILD-STAGES.md"
    files=[*gallery(),RULES,guide,pdf,ROOT/"build.ps1",ROOT/"src/bootstrap/expr/식표기.omni",
           *(ROOT/"src/seed"/n for n in ("main.c","result_rules.inc","result_flow.inc","collection_rules.inc","structure_tools.inc","record_results.inc")),
           *(ROOT/"src/bootstrap/bind"/n for n in ("결과검사.omni","모음검사.omni","대조검사.omni","흐름검사.omni","인자검사.omni","local_vm.c","local_vm.h","source_vm.inc")),
           *(ROOT/"src/bootstrap/lower"/n for n in ("write_history.inc","write_uses.inc","verify_read.inc","find_reads.inc","prepare_stage.ps1","standalone.inc","expr_link.c")),
           *(ROOT/"tests"/n for n in ("test_build_record_results.py","test_copy_uses.py","test_result_review.py","test_expression_buckets.py",
                "package_build_records.py","review_build_records.py","review_record_controls.py","verify_build_records.py","run_build_records.ps1",
                "test_build_collections.py","test_build_results.py","test_write_uses.py","trial_use_choices.py","trial_history_choices.py",
                "test_history_client.py","test_use_client.py","review_use_controls.py","test_build_paths.py","test_standalone_build.py",
                "test_round_paths.py","test_build_cases.py","review_build_types.py","review_build_paths.py","review_fold_file.py","review_representation.py")),
           *(ROOT/"experiments/ai_view"/n for n in ("copy_table.py","use_selection.py","write_selection.py","benchmark.py","compare.py")),
           ROOT/"tmp/pdfs/review_build_stages.py",ROOT/"tmp/pdfs/review_selected_files.py"]
    files.append(ROOT/"output/ai-selected-0.23/comparison.json")
    files.extend(sorted((ROOT/"output/build-collections-0.23/models").glob("*/trials.jsonl")))
    files.extend([ROOT/"src/bootstrap/bind/묶음결과.omni",ROOT/"src/seed/staged_results.inc",
                  ROOT/"src/bootstrap/lower/field_uses.inc",ROOT/"experiments/ai_view/field_selection.py",
                  ROOT/"experiments/ai_view/member_selection.py",ROOT/"experiments/ai_view/history_selection.py",
                  ROOT/"experiments/ai_view/model_trials.py",ROOT/"experiments/ai_view/referrer_trials.py",
                  *(ROOT/"tests"/k for k in ("test_build_stages.py","test_field_routes.py","review_field_copies.py",
                      "trial_field_routes.py","trial_field_python.py","review_field_controls.py","review_field_trials.py",
                      "review_field_transcripts.py","review_field_model.py","package_build_stages.py",
                      "verify_build_stages.py","run_build_stages.ps1"))])
    refs={p.relative_to(OUT).as_posix():digest(p) for p in sorted(OUT.rglob("*")) if p.is_file() and p.name not in (NAME,"verification.json")}
    result=dict(toolSha256=tools,priorZip=digest(PRIOR),zipSha256=digest(OUT/NAME),newSeed=digest(FRESH),
                programsMatched=69,rejectionsMatched=7,hardwareInputs=2048,rv64Programs=5,ruleChecks=108,
                stagePrograms=16,executed=6,refused=10,badCheckers=9,fieldGraphs=22,changeRuns=36,
                pythonGitEdits=18,modelTasks=240,modelCalls=calls,omnisCalls=180,verifiedModelEdits=41,pdfPages=2,
                receipts=refs,files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
    (OUT/"verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(refs),"receipts",len(result["files"]),"files",calls,"calls")
if __name__=="__main__":main()
