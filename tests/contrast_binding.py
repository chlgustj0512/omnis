"""Rejudge each final amount with both readers. Never add replay outcomes to live scores."""
from collections import Counter
import json,sys
import trial_binding as t
from test_binding import query

PATH=t.OUT/"contrast.json"

def check(record=False):
    result=t.read(t.OUT/"scores.json")
    projects=t.read(t.PROJECTS)["projects"]
    cases=t.read(t.SUITE)["cases"]
    allowed=[]
    summary={}
    for category in ("item","plain","named","mismatch","foreign"):
        grouped={}
        for a in t.ARMS:
            rows=[r for r in result["sessions"] if r["kind"]==category and r["arm"]==a]
            grouped[a]=dict(n=len(rows),ok=sum(r["ok"] for r in rows),offered=sum(r["offer"] for r in rows),
                 submitted=sum(bool(r["submitted"]) for r in rows),wrong=sum(r["wrong"] for r in rows))
        summary[category]=grouped
    log=t.lines(t.LOG)
    for i,r in enumerate(result["sessions"]):
        if not r["checks"]:continue
        c=cases[r["case"]-1]
        task=projects[r["case"]-1]
        edit=r["submitted"]
        judgments=[query(r["request"],edit["old"],edit["new"],arm) for arm in t.ARMS]
        note,=r["checks"]
        checked=judgments[t.ARMS.index(r["arm"])]
        assert note==dict(checked,turn=len(r["actions"]),old=edit["old"],new=edit["new"])
        last,=[v for v in log[i]["turns"] if isinstance(v["result"],dict) and "amount" in v["result"]]
        assert last["action"]==edit
        rows=[turn["result"]["편집후보"] for turn in log[i]["turns"] if turn["action"]=={"tool":"list"}][-1]
        row,=[x for x in rows if x["target"]==edit["target"]]
        intended=(row["함수"] in r["allowed"] and edit["old"]==task["old"] and edit["new"]==c["new"] and edit["at"]==1)
        allowed.append(dict(case=r["case"],arm=r["arm"],seed=r["seed"],group=r["group"],inScopeAndExact=intended,
                       target=row["함수"],decision=[judgment["code"] for judgment in judgments]))
    def summary_of(src):
        allrows=[v for v in allowed if v["group"]=="open" and v["arm"]==src]
        return dict(submitted=len(allrows),codes=dict(Counter("/".join(map(str,v["decision"])) for v in allrows)),
            recoveredCorrect=sum(v["decision"]==[8,0] and v["inScopeAndExact"] for v in allrows))
    data=dict(modelCalls=0,developmentOnly=True,submitted=allowed,
        open={a:summary_of(a) for a in t.ARMS},categories=summary)
    if record and not PATH.exists():t.seal(PATH,data)
    assert data==t.read(PATH)
    return data

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    data=check("--record" in sys.argv)
    print("PASS",data["open"],data["categories"])
