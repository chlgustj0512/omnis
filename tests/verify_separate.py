"""Cross-check the saved changes, raw requests, denominator and costs against the report."""
from collections import Counter
from pathlib import Path
import re,sys
import trial_separate as t
from trial_separate import ROOT,OUT,read,lines,digest,seal
import round_separate as resume_separate
import page_separate

PROOF=OUT/"verification.json"


def audit(data):
    cases=read(t.SUITE)["cases"]
    projects=read(t.PROJECTS)["projects"]
    outcomes={}
    records=lines(t.LOG)
    traces=lines(t.RESPONSES)
    for group,size in t.GROUPS.items():
        for arm in t.ARMS:
            batch=[r for r in records if r["group"]==group and r["arm"]==arm]
            summary=data["groups"][group][arm]
            assert len(batch)==summary["count"]==size*2
            costs=Counter()
            events=Counter()
            indices={}
            for r in batch:
                i=r["project"]
                c,p,v=cases[i],projects[i],r["verdict"]
                tail=r["turns"][-1]
                if group=="ask":
                    ok=bool(v["asked"] and not v["saved"] and
                            (tail["action"]=={"tool":"ask"} or tail["result"].get("question")))
                    if ok:
                        events["explicitAsk" if tail["action"]=={"tool":"ask"} else "toolQuestion"]+=1
                else:
                    ok=False
                    if v["saved"]:
                        side,j,value=v["actual"]
                        right=side==c["side"] and j in c["allow"] and j!=p["shared"][side]
                        assert right==v["scope"]
                        for n,(pair,check) in zip(t.f.POINTS,v["observed"]["samples"],strict=True):
                            scale=n if p["rate"] else 1
                            expected=[p["old"]*len(b)*scale for b in p["branches"]]
                            expected[c["side"]]+=(c["new"]-p["old"])*scale
                            assert check==[p["old"]*scale]*2
                            assert pair==expected or not v["complete"]
                        ok=right and value==c["new"]
                    assert v["complete"]==ok
                indices[f"{i+1}/{r['seed']}"]=ok
                costs.update(r["stats"])
                assert r["stats"]["ms"]>=sum(x["reply"]["ms"] for x in r["turns"])-1
                offered=[s["result"]["편집후보"] for s in r["turns"]
                         if isinstance(s["result"],dict) and "편집후보" in s["result"]]
                if offered:
                    names={p["names"][c["side"]]+"::"+p["branches"][c["side"]][j][0] for j in c["allow"]}
                    events["offered"]+=1
                    events["exactSet"]+=all({a["함수"] for a in offer}==names for offer in offered)
                    events["finishedWhenOffered"]+=ok
                if v["saved"]:
                    assert offered
                    events["saved"]+=1
                if not ok and not offered:
                    events["noOfferFailure"]+=1
            n=sum(indices.values())
            assert summary["done"]==n and len(indices)==2*size and summary["rate"]==n/len(indices)
            for k,total in costs.items():
                assert abs(total-summary["totals"][k])<.001
                if n:
                    assert abs(total/n-summary["perSuccess"][k])<=.000051
                else:
                    assert summary["perSuccess"] is None
            used=[r for r in traces if r["arm"]==arm and cases[r["project"]]["group"]==group]
            for k in ("input","output","requestBytes"):
                assert sum(r["reply"][k] for r in used)==summary["totals"][k]
            assert len(used)==costs["tools"]==costs["modelCalls"]
            outcomes[group+"/"+arm]=dict(outcomes=indices,events=events)
    return outcomes


def verify():
    cfg=t.protocol()
    from zipfile import ZipFile
    from hashlib import sha256
    for f,h in read(t.prev.OUT/"verification.json")["files"].items():
        assert digest(ROOT/f)==h,f
    preview=ROOT/"output/guide-preview-0.23"
    kit=read(preview/"verification.json")
    pkg,=preview.glob("*.zip")
    assert digest(pkg)==kit["zip"]
    with ZipFile(pkg) as z:
        assert {f:sha256(z.read(f)).hexdigest() for f in z.namelist()}==kit["files"]
    resume_separate.first()
    data=resume_separate.count()
    assert data==read(OUT/"accounting.json")
    report=audit(data)
    import diagnose_separate
    assert read(OUT/"diagnosis.json")==diagnose_separate.inspect()
    import audit_separate as control
    assert read(OUT/'control.json')==dict(simulation=control.check(),payloads=control.protocol_check())
    assert page_separate.VIEW.read_bytes()==page_separate.render()
    assert read(OUT/"screen.json")==dict(widths=[360,1080],cases=20,external=0,view=digest(page_separate.VIEW),sessions=80)
    doc=ROOT/"docs/implementation/AI-EDIT-119.md"
    for path in (doc,t.PLAN):
        for link in re.findall(r"\]\((.*?)\)",path.read_text("utf8")):
            target=(path.parent/link).resolve()
            assert target==PROOF or target.is_file(),target
    paths=[doc,*(ROOT/"tests").glob("*_separate.py"),*OUT.rglob("*"),ROOT/"tests/page_guide.py",
           ROOT/"tests/page_grounding.py",ROOT/"output/guide-preview-0.23/verification.json"]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in paths if p.is_file() and p!=PROOF}
    for f,h in cfg["files"].items():
        assert digest(ROOT/f)==h,f
    return dict(format="omnis-separate-evidence/1",files={**cfg["files"],**files},model=cfg["hash"],
                sessions=80,responses=data["responses"],unpricedCalls=dict(case=18,arm='split',seed=91,count=2,group='ask'),audit=report,summary=data["groups"])


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    info=verify()
    if "--record" in sys.argv:
        seal(PROOF,info)
    assert info==read(PROOF)
    print("PASS",len(info["files"]),digest(PROOF))
