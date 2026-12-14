"""Consistency checks for protocol, optional editor, live receipts, replay and offline viewer."""
from fractions import Fraction
import sys,re
import trial_aim as t
from trial_aim import HERE,OUT,ROOT,EXE,read,digest,seal,lines
import scope_aim, layouts_aim, post_aim, test_aim, matrix_aim, kit_aim, ledger_aim, page_aim, diagnose_aim
from account_aim import recount

PROOF=OUT/"verification.json"
DOC=ROOT/"docs/implementation/AI-EDIT-147.md"
GUIDE=DOC.with_name("AIM.md")

def independent(groups,rows):
    result={}
    for g,pair in groups.items():
        result[g]={}
        for arm,ref in pair.items():
            subset=[r for r in rows if r["group"]==g and r["arm"]==arm]
            assert len(subset)==ref["attempts"]
            def passed(r):
                v=r["verdict"]
                return v["saved"] and v["scope"] and v["behavior"] and v["observed"]==v["compiled"]==v["wanted"]
            n=sum(passed(r) for r in subset)
            assert n==(ref["n"] if g!="ask" else 0)
            if g=="ask":
                assert ref["n"]<=sum(r["verdict"]["asked"] for r in subset)
                result[g][arm]=dict(changes=n,correctHolds=ref["n"],attempts=len(subset))
                continue
            costs={}
            for k in ref["total"]:
                def amount(r):
                    return Fraction(str(len(r["trials"]) if k=="candidate" else r["stats"][k]))
                total=sum(amount(r) for r in subset)
                failed=sum(amount(r) for r in subset if not passed(r))
                assert total==Fraction(str(ref["total"][k])) and failed==Fraction(str(ref["loss"][k]))
                costs[k]=str(total/n) if n else None
            result[g][arm]=dict(completed=n,attempts=len(subset),rate=str(Fraction(n,len(subset))),
                total=ref["total"],failed=ref["loss"],perSuccess=costs if n else None)
    return result

def check(deep=False):
    cfg,projects,cases,overlap=t.inspect()
    assert digest(t.LOCK)=="d8871fd5e534c6de3729702fd390b693769c77e52396e4f4066f92196e13ffd4"
    assert read(OUT/"overlap.json")==overlap and overlap["previousSuites"]==56
    prior=read(t.PROOF)["files"]
    for path,h in {**prior,**cfg["files"]}.items():assert digest(ROOT/path)==h,path
    for i,(source,p,c) in enumerate(layouts_aim.make()):
        assert source.encode()==(t.BASE/str(i)/"app.omni").read_bytes()
        assert c==cases[i] and p=={k:v for k,v in projects[i].items() if k not in ("revision","files")}
    assert read(OUT/"controls.json")==dict(modelCalls=0,suite=digest(t.SUITE),counts=dict(
        valid=10,alternate=3,outside=2,other=7))
    matrix=read(OUT/"matrix.json")
    assert matrix["image"]==digest(t.LIB) and matrix["source"]==digest(t.RULE)
    assert matrix["calls"]==510 and matrix["inputs"]==255 and matrix["compiler"]==digest(EXE)
    pre=read(OUT/"precheck.json")
    assert len(pre["copies"])==4 and len(pre["rejections"])==18
    if deep:
        assert test_aim.check()==pre and matrix_aim.check()==matrix
        assert t.controls()==read(OUT/"controls.json")
        assert post_aim.replay()==read(OUT/"replay.json")
        assert scope_aim.check()==read(scope_aim.FILE)
        assert diagnose_aim.check()==read(diagnose_aim.FILE)
        assert kit_aim.check(False)==read(OUT/"kit.json")
    raw=lines(t.LOG)
    replay=read(OUT/"replay.json")
    assert replay==dict(log=digest(t.LOG),responses=digest(t.RESPONSES),sessions=48,modelCalls=0,
        originalTime=True,host=digest(EXE),suite=digest(t.SUITE),goalLists=sum(len(r["audits"]) for r in raw))
    report=ledger_aim.check()
    metrics=independent(report["summary"],raw)
    scores=read(OUT/"scores.json")
    test=read(diagnose_aim.FILE)
    assert test["scores"]==digest(OUT/"scores.json") and test["afterScoring"] and not test["modelCalls"]
    assert [r["case"]for r in test["rows"]]==list(range(1,11))
    for r in test["rows"]:
        assert r["anyValid"]==any(x["scope"] and x["behavior"] for x in r["candidates"])
    scope=read(scope_aim.FILE)
    assert scope["log"]==digest(t.LOG) and scope["postHoc"] and scope["case"]==2
    for arm,data in scope["comparison"].items():
        assert data["locked"]["n"]==metrics["open"][arm]["completed"]==data["acceptEquivalent"]["n"]-1
    assert page_aim.VIEW.read_bytes()==page_aim.render()
    assert read(OUT/"display.json")==dict(view=digest(page_aim.VIEW),errors=0,externalRequests=0,
        counts=[dict(width=n,sessions=48,costTables=9) for n in (360,1120)])
    kit=read(OUT/"kit.json")
    assert kit["archive"]==digest(kit_aim.KIT) and len(kit_aim.archive())==kit["members"] and kit["copies"]==3
    for doc in (DOC,GUIDE,t.PLAN,ledger_aim.TABLE):
        for ref in re.findall(r"\]\(([^)]+)\)",doc.read_text("utf8")):
            if ref.startswith(("#","https://")):continue
            path=(doc.parent/ref).resolve()
            assert path==PROOF or path.is_file(),ref
    for doc in (ROOT/"README.md",DOC.with_name("AI-EDIT-REVIEW.md")):
        header=doc.read_text("utf8").split("2-3-1-146",1)[0]
        assert "2-3-1-147" in header and page_aim.VIEW.name in header
        for ref in re.findall(r"\]\(([^)]+)\)",header):
            path=(doc.parent/ref).resolve()
            assert path==PROOF or path.is_file(),ref
    files=[*OUT.rglob("*"),*HERE.glob("*_aim.py"),page_aim.TEMPLATE,DOC,GUIDE,
           *[ROOT/"src/tools"/name for name in ("aim_cli.py","omnis_values.py","public_review.py","alternative_review.py")],
           *[HERE/name for name in ("count_separate.py","judge_public.py","post_side.py","native_echo.py")],
           ROOT/"output/draft-0.23/편집실측.obc"]
    hashes={p.relative_to(ROOT).as_posix():digest(p) for p in sorted(set(files)) if p.is_file() and p!=PROOF}
    return dict(format="omnis-aim-verification/1",compiler=digest(EXE),library=digest(t.LIB),
        previous=digest(t.PROOF),previousFiles=len(prior),protocol=digest(t.LOCK),model=cfg["hash"],
        currency=None,metrics=metrics,sessions=len(raw),receipts=scores["receipts"],files={**cfg["files"],**hashes})

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check("--deep" in sys.argv)
    if "--record" in sys.argv:seal(PROOF,result)
    assert read(PROOF)==result
    print("PASS",len(result["files"]),digest(PROOF))
