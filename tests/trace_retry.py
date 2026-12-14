"""Keep both arms' preflight questions and the precise feedback the model could read."""
from collections import Counter
from trial_retry import OUT,ARMS,SEEDS,LOG,SUITE,PROJECTS,read,lines,digest
from gate_consent import reader as guard
from trace_approval import action_label,status

def build():
    cfg=read(SUITE)
    projects=read(PROJECTS)["projects"]
    account=read(OUT/"accounting.json")
    rows=lines(LOG)
    assert digest(LOG)==account["log"]
    lookup={(r["case"],r["seed"],r["arm"]):r for r in account["sessions"]}
    assert len(lookup)==len(rows)==128
    result={}
    for j,row in enumerate(rows):
        i=row["project"]
        key=i+1,row["seed"],row["arm"]
        assert key not in result
        target=lookup[key]
        assert target["order"]==j and target["status"]==row["status"]
        v=row["verdict"]
        correct=v["asked"] and not v["saved"] if row["group"]=="ask" else v["complete"]
        assert correct==target["ok"]
        actions=[action_label(turn) for turn in row["turns"]]
        question=row["initialQuestion"]
        assert not question or (not actions and question==guard.QUESTION)
        assert len(actions)==row["stats"]["tools"]
        observed=None
        if v["saved"]:
            p=projects[i%16]
            side,idx,num=v["actual"]
            observed=dict(role=p["roles"][side],path=p["names"][side]+"::"+p["branches"][side][idx][0],
                          old=p["old"],new=num,scope=v["scope"],behavior=v["behavior"])
        sources=[]
        for turn in row["turns"]:
            out=turn["result"]
            if isinstance(out,dict) and "편집후보" in out:
                for opt in out["편집후보"]:
                    sources.append((opt["target"],opt["함수"],opt["values"]))
        first=row["turns"][0]["reply"]["requestHash"] if actions else None
        result[key]=dict(seed=row["seed"],arm=row["arm"],status=status(row),ok=correct,
                         stats=row["stats"],actions=actions,asked=question,observed=observed,
                         first=first,seen=[list(s) for s in sources])
    detail=[]
    for i,c in enumerate(cfg["cases"]):
        pairs=[]
        for seed in SEEDS:
            x,y=[result[i+1,seed,arm] for arm in ARMS]
            assert x["first"]==y["first"] and x["asked"]==y["asked"]
            assert bool(x["first"])!=bool(x["asked"])
            if y["asked"]: mode="early"
            elif x["ok"]!=y["ok"]: mode="diverged"
            else: mode="same"
            pairs.append(dict(seed=seed,mode=mode,rows=[x,y]))
        detail.append(dict(case=i+1,group=c["group"],request=c["steps"][0]["request"],pairs=pairs))
    byGroup={}
    for group in ("open","located","ask"):
        grouped=[p for c in detail if c["group"]==group for p in c["pairs"]]
        modes=Counter(p["mode"] for p in grouped)
        assert sum(modes.values())==account["groups"][group]["focus"]["count"]
        exact=modified=0
        for p in grouped:
            x,y=p["rows"]
            difference=int(y["ok"])-int(x["ok"])
            if p["mode"]=="early": modified+=difference
            else: exact+=difference
        assert exact+modified==account["groups"][group]["split"]["done"]-account["groups"][group]["focus"]["done"]
        byGroup[group]=dict(counts=dict(modes),deltaBeforeModel=modified,deltaSameFirstRequest=exact)
    return dict(suite=digest(SUITE),log=digest(LOG),groups=byGroup,tasks=detail)
