"""Post-trial diagnostics. Never used by the model, grader or acceptance rule."""
import sys
import trial_retry as t

STAGES=("preflight","noList","unresolved","noEdit","refused","wrong","complete")
LABELS=["조회 전 질문","목록 조회 없음","후보 확정 못함","후보 조회 후 편집 시도 없음","편집 시도 후 미저장","오저장","정확한 완료"]
KEYS=("input","output","tools","lookups","denied","retries","builds","ms")

def tally(rows):
    return {k:round(sum(r["stats"][k] for r in rows),3) for k in KEYS}

def report():
    projects=t.read(t.PROJECTS)["projects"]
    cases=t.read(t.SUITE)["cases"]
    account=t.read(t.OUT/"accounting.json")
    data=[]
    for raw,session in zip(t.lines(t.LOG),account["sessions"],strict=True):
        i=raw["project"]
        c=cases[i]
        assert (i+1,raw["seed"],raw["arm"])==(session["case"],session["seed"],session["arm"])
        if c["group"]=="ask":continue
        p=projects[i]
        goal=c["side"]
        expected={(p["names"][goal]+"::"+p["branches"][goal][j][0],1,p["old"]) for j in c["allow"]}
        seen=set()
        actions=[]
        for turn in raw["turns"]:
            action=turn["action"] or {}
            actions.append(action.get("tool","invalid"))
            if action.get("tool")!="list":continue
            out=turn["result"]
            if not isinstance(out,dict):continue
            for r in out.get("편집후보",[]):
                for at,value in enumerate(r["values"],1):
                    seen.add((r["함수"],at,value))
        matched=expected & seen
        v=raw["verdict"]
        if v["saved"]:stage="complete" if v["complete"] else "wrong"
        elif raw["initialQuestion"]:stage="preflight"
        elif "edit" in actions:stage="refused"
        elif seen:stage="noEdit"
        elif "list" in actions:stage="unresolved"
        else:stage="noList"
        assert (stage=="complete")==session["ok"]
        assert (stage=="wrong")==session["wrong"]
        assert not v["complete"] or matched
        data.append(dict(group=c["group"],arm=raw["arm"],case=i+1,seed=raw["seed"],stage=stage,
                         valid=len(matched),extra=len(seen-expected),allowed=len(expected),listed=len(seen),
                         source="source" in actions,question=v["asked"],stats=raw["stats"]))
    result={}
    for group in ("open","located"):
        totals=result[group]={}
        for arm in t.ARMS:
            cohort=[r for r in data if r["group"]==group and r["arm"]==arm]
            expected=account["groups"][group][arm]
            assert len(cohort)==expected["count"]
            report=totals[arm]={}
            for stage in STAGES:
                part=[r for r in cohort if r["stage"]==stage]
                report[stage]=dict(n=len(part),cost=tally(part),cases=[[r["case"],r["seed"]] for r in part],
                    asked=sum(r["question"] for r in part),readSource=sum(r["source"] for r in part),
                    hasValid=sum(r["valid"]>0 for r in part),onlyValid=sum(r["valid"]>0 and r["extra"]==0 for r in part),
                    exact=sum(r["valid"]==r["allowed"] and r["extra"]==0 for r in part))
            assert sum(v["n"] for v in report.values())==len(cohort)
            assert report["complete"]["n"]==expected["done"]
            for metric in KEYS:
                assert round(sum(r["cost"][metric] for r in report.values()),3)==round(expected["totals"][metric],3)
                assert round(sum(report[s]["cost"][metric] for s in STAGES[:-1]),3)==round(expected["failed"].get(metric,0),3)
    return dict(labels=dict(zip(STAGES,LABELS)),groups=result,sessions=data,postHoc=True)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    path=t.OUT/"stages.json"
    data=report()
    if "--record" in sys.argv and not path.exists():t.seal(path,data)
    assert t.read(path)==data
    print("PASS",len(data["sessions"]))
