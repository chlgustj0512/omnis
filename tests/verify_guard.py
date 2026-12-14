"""Full local audit. Use check_guard_public.py on a clean checkout."""
import re
import sys
import check_guard_public as public
import count_guard
import check_guards_native
import report_guard
import retry_guard
import check_bound
import smoke_guard
import test_guard
import trial_guard as t
from trial_guard import ROOT,OUT,LOG,LOCK,read,lines,digest,seal,h
from verify_aim import independent
from verify_where import reporting_checks


def check(deep=False):
    assert digest(LOCK)=="f3ff7508ce195f0cf76cd167de2a4d7060f042e475527e7f669036959ff54f77"
    with t.environment():
        cfg = t.validate()
        assert t.t.inspect()[3]==read(OUT/"overlap.json")
        if deep:
            assert t.t.controls()==read(OUT/"controls.json")
            assert h.post_aim.replay()==read(OUT/"replay.json")
    for name,v in read(t.PROOF)["files"].items():
        assert digest(ROOT/name)==v,name
    assert read(OUT/"controls.json")==dict(modelCalls=0,suite=digest(t.SUITE),
        counts=dict(valid=10,alternate=4,other=7,outside=2))
    if deep:
        assert smoke_guard.check(h.EXE)==read(OUT/"checks.json")
        assert test_guard.historical()==read(OUT/"historical.json")
        assert retry_guard.check()==read(OUT/"retry.json")
        assert check_bound.check(h.EXE)==dict(rejected=3,accepted=3)
    counts = count_guard.audit()
    assert counts==read(OUT/"review.json")
    rows = lines(LOG)
    assert read(OUT/"replay.json")==dict(log=digest(LOG),responses=digest(t.RESPONSES),sessions=48,
        modelCalls=0,originalTime=True,host=digest(h.EXE),suite=digest(t.SUITE),
        goalLists=sum(len(r["audits"]) for r in rows))
    result = report_guard.check()
    assert read(OUT/"display.json")==dict(view=digest(report_guard.VIEW),errors=0,externalRequests=0,
        counts=[dict(width=n,sessions=48,costTables=9) for n in (360,1120)])
    scores = read(OUT/"scores.json")
    groups = {g:{a:dict(n=p["scores"]["done"],attempts=p["scores"]["count"],
                        total=p["scores"]["totals"],loss=p["scores"]["failed"])
                 for a,p in pair.items()} for g,pair in result["summary"].items()}
    page = ROOT/"docs/implementation/AI-EDIT-149.md"
    for doc in (page,t.PLAN,report_guard.TABLE,ROOT/"README.md",page.with_name("AI-EDIT-REVIEW.md")):
        text = doc.read_text("utf8")
        if doc.name in ("README.md","AI-EDIT-REVIEW.md"):
            text = text.split("2-3-1-148",1)[0]
            assert "2-3-1-149" in text and report_guard.VIEW.name in text
        for link in re.findall(r"\]\(([^)]+)\)",text):
            if link.startswith(("#","https://")): continue
            dest = (doc.parent/link).resolve()
            assert dest==public.FILE or dest.is_file(),link
    proof = dict(format="omnis-guard-verification/1",compiler=digest(h.EXE),previous=digest(t.PROOF),
                 protocol=digest(LOCK),model=cfg["hash"],sessions=len(rows),receipts=scores["receipts"],
                 metrics=independent(groups,rows),currency=None,rejectedSummaries=reporting_checks(OUT),
                 differential=check_guards_native.check(h.EXE),
                 published=public.manifest())
    assert public.check(proof)==result["metrics"]
    return proof


if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    result = check("--deep" in sys.argv)
    if "--record" in sys.argv: seal(public.FILE,result)
    assert read(public.FILE)==result
    print("PASS",result["sessions"],result["receipts"],len(result["published"]),digest(public.FILE))
