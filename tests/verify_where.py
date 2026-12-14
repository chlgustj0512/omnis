"""Verify both the private replay and the portable summary at experiment publication."""
from pathlib import Path
from copy import deepcopy
from tempfile import TemporaryDirectory
import csv,re,sys
import trial_where as h
from trial_where import ROOT,HERE,OUT,BASE,EXE,read,lines,seal,digest
import guards_where,checked_where,layouts_where,count_where,report_where,test_where,verify_shared,smoke_where
from verify_aim import independent

DOC=ROOT/"docs/implementation/AI-EDIT-148.md"
FILE=OUT/"verification.json"

def reporting_checks(folder):
    original=read(folder/"scores.json")
    with (folder/"시도기록.csv").open("r",encoding="utf-8-sig",newline="")as f:table=list(csv.reader(f))
    def refuses(doc,data):
        try:verify_shared.reconcile(doc,data)
        except (ValueError,AssertionError):return
        raise AssertionError("Corrupted aggregate passed")
    # Do not let a matching grand total conceal a misplaced failure charge.
    costs=deepcopy(table)
    costs[1][4]=str(int(costs[1][4])+1)
    costs[2][4]=str(int(costs[2][4])-1)
    refuses(original,costs)
    refuses(original,table[:-1])
    d=deepcopy(original)
    d["sessions"][-1]=d["sessions"][0]
    refuses(d,table)
    d=deepcopy(original)
    d["groups"]["open"]["arms"]["focus"]["failed"]["input"]+=1
    refuses(d,table)
    d=deepcopy(original)
    d["groups"]["open"]["arms"]["split"]["perSuccess"]={"input":0} if not d["groups"]["open"]["arms"]["split"]["done"] else None
    refuses(d,table)
    d=deepcopy(original)
    d["native"]["located"]["focus"]["건당초"]="bogus"
    refuses(d,table)
    return 6

def check(deep=False):
    assert digest(h.LOCK)=="9c48828af24ca1236672cfdcf469da589b6ad042a716ed291191cbb62c0a9afc"
    assert digest(checked_where.FIX)=="71dcc5fe306a7eac5def32f463c4b9d9e235b9529dcdf8c34d99cfaa5e9cf998"
    with checked_where.checked(),h.environment():
        cfg=h.validate()
        assert h.t.inspect()[3]==read(OUT/"overlap.json")
        if deep:
            assert h.t.controls()==read(OUT/"controls.json")
            assert h.post_aim.replay()==read(OUT/"replay.json")
    assert read(OUT/"controls.json")==dict(modelCalls=0,suite=digest(h.SUITE),counts=dict(valid=10,alternate=4,other=7,outside=2))
    projects=read(h.PROJECTS)["projects"];cases=read(h.SUITE)["cases"]
    assert len(list(layouts_where.make()))==len(projects)==12
    for i,(source,p,c) in enumerate(layouts_where.make()):
        assert (BASE/str(i)/"app.omni").read_bytes()==source.encode()
        assert c==cases[i] and p=={k:v for k,v in projects[i].items() if k not in ("files","revision")}
    previous=read(h.PROOF)["files"]
    for k,v in {**previous,**cfg["files"]}.items():assert digest(ROOT/k)==v,k
    pre=read(OUT/"checks.json")
    assert pre["differential"]==404 and len(pre["copies"])==4 and len(pre["rejections"])==11
    if deep:
        assert test_where.check()==pre
        assert smoke_where.check(EXE)["sameCopy"]
    assert guards_where.check()==read(guards_where.FILE)
    validation=count_where.audit()
    assert validation==read(OUT/"review.json")
    scores=read(OUT/"scores.json")
    runs=lines(h.LOG)
    assert read(OUT/"replay.json")==dict(log=digest(h.LOG),responses=digest(h.RESPONSES),
        sessions=48,modelCalls=0,originalTime=True,host=digest(EXE),suite=digest(h.SUITE),
        goalLists=sum(len(r["audits"])for r in runs))
    view=report_where.check()
    assert read(OUT/"display.json")==dict(view=digest(report_where.VIEW),errors=0,externalRequests=0,
                       counts=[dict(width=n,sessions=48,costTables=9)for n in (360,1120)])
    assert view["metrics"]["modelCalls"]==scores["receipts"]
    groups={g:{a:dict(n=p["scores"]["done"],attempts=p["scores"]["count"],
                       total=p["scores"]["totals"],loss=p["scores"]["failed"])
               for a,p in pair.items()}for g,pair in view["summary"].items()}
    checks=sum(reporting_checks(folder)for folder in (ROOT/"output/aim-0.23",OUT))
    for page in (DOC,h.PLAN,report_where.TABLE):
        for link in re.findall(r"\]\(([^)]+)\)",page.read_text("utf8")):
            if link.startswith(("#","https://")):continue
            dest=(page.parent/link).resolve()
            assert dest==FILE or dest.is_file(),link
    for page in (ROOT/"README.md",DOC.with_name("AI-EDIT-REVIEW.md")):
        header=page.read_text("utf8").split("2-3-1-147",1)[0]
        assert "2-3-1-148" in header and report_where.VIEW.name in header
    other=[DOC,report_where.TEMPLATE,HERE/"verify_shared.py",HERE/"verify_aim.py",HERE/"ledger_aim.py",
            HERE/"display_side.py",*HERE.glob("*_where.py"),*OUT.rglob("*")]
    tracked={f.relative_to(ROOT).as_posix():digest(f) for f in sorted(set(other)) if f.is_file() and f!=FILE}
    return dict(format="omnis-where-verification/1",compiler=digest(EXE),previous=digest(h.PROOF),
           previousFiles=len(previous),model=cfg["hash"],protocol=digest(h.LOCK),supplement=digest(checked_where.FIX),
           sessions=len(runs),receipts=scores["receipts"],currency=None,rejectedSummaries=checks,
           metrics=independent(groups,runs),files={**cfg["files"],**tracked})

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check("--deep" in sys.argv)
    if "--record" in sys.argv:seal(FILE,doc)
    assert read(FILE)==doc
    print("PASS",len(doc["files"]),digest(FILE))
