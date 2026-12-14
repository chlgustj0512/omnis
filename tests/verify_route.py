"""Release evidence and metric reconciliation for the frozen visit comparison."""
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
import re,sys
import trial_route as t
from trial_route import ROOT,HERE,OUT,read,seal,lines,digest,EXE
import delivery_route,layouts_route,count_route,post_route,diagnose_route,ledger_route,page_route,verify_side
import witness_route,alternatives_route,kit_route,test_route,cli_route,examples_route

DOC=ROOT/"docs/implementation/AI-EDIT-146.md"
GUIDE=ROOT/"docs/implementation/ALTERNATIVES.md"
PROOF=OUT/"verification.json"

def previous():
    cfg,projects,cases,overlap=t.inspect()
    assert read(OUT/"overlap.json")==overlap and overlap["priorShapes"]==112
    assert overlap["previousSuites"]==55 and overlap["priorSources"]==2353
    previous=read(t.PROOF)["files"]
    for k,h in previous.items():assert digest(ROOT/k)==h,k
    for i,(source,p,c) in enumerate(layouts_route.make()):
        assert source.encode()==(t.BASE/str(i)/"app.omni").read_bytes()
        assert p=={k:v for k,v in projects[i].items() if k not in ("files","revision")} and c==cases[i]
    assert read(OUT/"controls.json")==dict(modelCalls=0,counts={"0":10,"-1":4,"shared":8,"wrong":8,"outside":2},
                                        suite=digest(t.SUITE))
    assert len(read(OUT/"precheck.json")["checks"])==6
    return cfg

def library():
    w=read(OUT/"witness.json")
    assert w["tests"]==718==sum(w["counts"].values())
    assert w["compiler"]==digest(EXE) and w["library"]==digest(witness_route.LIB)==alternatives_route.tool.LIBRARY_SHA
    assert w["source"]==digest(witness_route.SOURCE)
    assert read(OUT/"guard.json")["count"]==24
    assert read(OUT/"kit.json")["kit"]==digest(kit_route.KIT)
    kit_route.archive(False)
    assert read(OUT/'cli.json')==dict(counts={'요금':4,'열람실':6,'상태':3},kit=digest(kit_route.KIT),duplicateKeysRejected=True,changedFiles=0)
    for label,_,_,plans in alternatives_route.designs():assert read(OUT/f'{label}수정안.json')==plans
    assert kit_route.VIEW.read_bytes()==kit_route.render()
    assert read(OUT/"display.json")==dict(widths=[360,1120],combos=360,external=0,view=digest(kit_route.VIEW))
    for item in read(alternatives_route.ITEMS).values():
        d=item["report"]
        assert d["reportSha256"]==alternatives_route.tool.digest_data({k:v for k,v in d.items() if k!="reportSha256"})
        assert witness_route.reference([x["labels"] for x in d["rows"]])==f'성공({d["witnesses"]})'
    with ZipFile(kit_route.KIT) as z:assert z.testzip() is None

def raw_metrics(scores):
    summary=dict(format="omnis-task-outcomes/1",money=None,denominators="clear changes only, separate by location",
                 source=digest(t.LOG),sessions=len(scores["sessions"]),receipts=scores["receipts"],tasks={})
    data=lines(t.LOG)
    for group in ("open","located","ask"):
        target=summary["tasks"][group]={}
        for arm in t.ARMS:
            rows=[r for r in data if r["group"]==group and r["arm"]==arm]
            raw=scores["groups"][group]["arms"][arm]
            total={k:sum(Fraction(str(r["stats"][k])) for r in rows) for k in raw["totals"]}
            assert all(Fraction(str(raw["totals"][k]))==v for k,v in total.items())
            traces=sum(r["commands"].count("trace-examples") for r in rows)
            assert traces==sum(any("문장별예시" in s.get("response",{}) for s in r["history"]) for r in rows)
            assert total["builds"]==traces+sum(r["commands"].count("build")+r["commands"].count("run-examples")
                                               +2*r["commands"].count("compare-examples") for r in rows)
            assert total["native"]==sum(len(r["commands"])for r in rows)
            record=target[arm]=dict(attempts=len(rows),traceBuilds=traces,total=raw["totals"])
            if group=="ask":
                holds=read(OUT/"holds.json")
                record["assessment"]=holds["byArm"][arm]
                record["broaderQuestionCount"]=record["assessment"]["targeted"]+sum(
                    r["arm"]==arm and r["result"]=="otherQuestion" and "sensitivity" in r for r in holds["details"])
                assert sum(record["assessment"].values())==len(rows)
                continue
            def passed(r):
                v=r["verdict"]
                return v["saved"] and v["scope"] and v["behavior"] and v["observed"]==v["compiled"]==v["wanted"]
            number=sum(passed(r) for r in rows)
            assert number==raw["done"] and raw["count"]==len(rows)
            assert all(Fraction(str(raw["failed"][k]))==sum(Fraction(str(r["stats"][k])) for r in rows if not passed(r))
                       for k in total)
            record.update(completed=number,rate=str(Fraction(number,len(rows))),wrong=raw["wrong"],
                          failedCosts=raw["failed"],perCompleted=({k:str(n/number) for k,n in total.items()} if number else None))
    return summary

def reconcile(cfg,record):
    scores=count_route.report()
    assert scores==read(OUT/"scores.json")
    with patch.multiple(verify_side,t=t,OUT=OUT,EXE=EXE):
        verify_side.costs(scores,cfg)
    assert delivery_route.corrected()["groups"]==scores["groups"]
    post_route.report("--results")
    assert diagnose_route.classify()==read(OUT/"sites.json")
    replay=read(OUT/"replay.json")
    assert replay["sessions"]==56 and replay["modelCalls"]==0 and replay["originalTime"]
    for k,p in (("log",t.LOG),("cases",t.SUITE),("responses",t.RESPONSES),("trialHost",EXE),("checkHost",t.prior.EXE)):
        assert replay[k]==digest(p)
    assert len(replay["previews"])==sum(r["proposals"] for r in scores["sessions"])
    assert ledger_route.FILE.read_bytes()==ledger_route.render()
    assert page_route.VIEW.read_bytes()==page_route.render()
    assert read(OUT/"screen.json")==dict(view=digest(page_route.VIEW),widths=[360,1120],requests=14,
                                       attemptsPerWidth=56,external=0,mapChecks=28)
    case_study=read(examples_route.FILE)
    assert case_study["log"]==digest(t.LOG) and case_study["publicOnly"] and case_study["modelCalls"]==0
    assert [r["case"] for r in case_study["examples"]]==[2,3]
    summary=raw_metrics(scores)
    path=OUT/"outcomes.json"
    if record and not path.exists():seal(path,summary)
    assert read(path)==summary
    return summary

def inspect(record=False,deep=False):
    cfg=previous()
    library()
    if deep:
        assert test_route.check()==read(OUT/"precheck.json")
        assert t.controls()==read(OUT/"controls.json")
        assert post_route.replay()==read(OUT/"replay.json")
        assert witness_route.test()==read(OUT/"witness.json")
        alternatives_route.verify()
        assert kit_route.check()==read(OUT/"kit.json")
        assert cli_route.check()==read(OUT/"cli.json")
        assert examples_route.study()==read(examples_route.FILE)
    summary=reconcile(cfg,record)
    for doc in (t.PLAN,DOC,GUIDE):
        for ref in re.findall(r"\]\(([^)]+)\)",doc.read_text("utf8")):
            if not ref.startswith(("#","https://")):
                path=(doc.parent/ref).resolve()
                assert path==PROOF or path.is_file(),ref
    extra=["side_trials.html","post_side.py","contrast_side.py","page_side.py","path_side.py",
           "gates_public.py","inspect_public.py","verify_side.py","display_side.py","count_side.py","native_echo.py"]
    files=[*OUT.rglob("*"),*HERE.glob("*_route.py"),*(HERE/k for k in extra),DOC,GUIDE,
           *kit_route.SCRIPTS,*witness_route.PART.parent.glob("*"),witness_route.SMALL,
           *[p for p0 in (alternatives_route.SHOP,alternatives_route.STATE) for p in (p0,p0.with_suffix(".examples"))],
           ROOT/"src/trace/식당요금.omni",ROOT/"src/tools/묶음검산.omni",*count_route.cost.MODULES,
           ROOT/"output/draft-0.23"/count_route.cost.IMAGE.name]
    links={p.relative_to(ROOT).as_posix():digest(p) for p in sorted(set(files)) if p.is_file() and p!=PROOF}
    for k,h in cfg["files"].items():assert digest(ROOT/k)==h,k
    return dict(format="omnis-route-verification/1",compiler=digest(EXE),library=digest(witness_route.LIB),
           previous=digest(t.PROOF),protocol=digest(t.LOCK),model=cfg["hash"],receipts=summary["receipts"],
           metrics=summary["tasks"],files={**cfg["files"],**links})

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=inspect(record,"--deep" in sys.argv)
    if record and not PROOF.exists():seal(PROOF,doc)
    assert read(PROOF)==doc
    print("PASS",len(doc["files"]),digest(PROOF))
