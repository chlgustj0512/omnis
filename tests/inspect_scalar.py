"""Post-trial diagnostics. These breakdowns do not add attempts or change the score."""
from collections import Counter
from collections import defaultdict
from trial_scalar import OUT,BASE,LOG,read,lines,seal,RESPONSES

def breakdown():
    scores=read(OUT/"scores.json")
    logs=lines(LOG)
    calls=lines(RESPONSES)
    offset=0
    groups=defaultdict(lambda: defaultdict(Counter))
    pairs=defaultdict(dict)
    for run,row in zip(logs,scores["sessions"],strict=True):
        stats=groups[row["group"]][row["arm"]]
        answer=calls[offset:offset+len(run["history"])]
        offset+=len(answer)
        seen=any("값목록" in step.get("response",{}) for step in run["history"][:-1])
        used=any("현재출력" in step.get("response",{}) for step in run["history"][:-1])
        early=row["actions"][0]=="edit"
        if early:assert run["history"][0]["response"]==dict(error="E_SITE")
        if row["wrong"] or run["verdict"]["saved"]:assert seen
        stats.update(attempts=1,success=int(row["ok"]),wrong=int(row["wrong"]),
                     startEdit=int(early),earlySuccess=int(early and row["ok"]),sawValues=int(seen),
                     sawUsage=int(used),usageSuccess=int(used and row["ok"]),
                     uses=row["actions"].count("uses"),source=row["actions"].count("source"),
                     rejected=run["stats"]["denied"],questions=int(row["asked"]))
        stats.update([row["kind"]+"Total"])
        if row["ok"]:stats.update([row["kind"]+"Success"])
        pairs[row["case"],row["seed"]][row["arm"]]=dict(
            inputs=[a["reply"]["requestHash"] for a in answer],actions=[s["action"] for s in run["history"]],
            ok=row["ok"],group=row["group"],seen=seen,used=used)
    assert len(pairs)==28 and offset==len(calls)
    matched=[]
    for (case,seed),pair in sorted(pairs.items()):
        left=pair["focus"]
        right=pair["split"]
        assert left["inputs"][0]==right["inputs"][0]
        same=left["inputs"]==right["inputs"]
        if same and left["actions"]==right["actions"]:assert left["ok"]==right["ok"]
        matched.append(dict(case=case,seed=seed,group=left["group"],sameInputs=same,
            sameActions=left["actions"]==right["actions"],outcomes=[left["ok"],right["ok"]],
            usageSeen=[left["used"],right["used"]]))
    return dict(groups={g:{arm:dict(d) for arm,d in a.items()} for g,a in groups.items()},matched=matched)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    report=breakdown()
    seal(OUT/"diagnosis.json",report)
    print(report["groups"])
