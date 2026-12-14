"""Post-run audit of paired inputs up to the first model-visible intervention.
No estimates, tokenizers, filtering or changes to the official denominator.
"""
from collections import defaultdict,Counter
from fractions import Fraction
import sys
import trial_side as t
from trial_side import OUT,lines,seal,read

def contrast(left,right):
    # A preview result on the last turn does not reach the model.
    for j,(x,y) in enumerate(zip(left,right)):
        if x["reply"]["requestHash"]!=y["reply"]["requestHash"]:
            assert j>0 and x["schema"]==y["schema"] and x["messages"][:-1]==y["messages"][:-1]
            import json
            a,b=[json.loads(r["messages"][-1]["content"]) for r in [x,y]]
            assert "바뀜" in a and "기능별" in b
            from post_side import flatten
            from test_side import project
            project(b)
            normalized=flatten(b)
            assert normalized.keys()==a.keys()
            for k,v in a.items():
                if k in ("바뀜","유지"):assert sorted(v)==sorted(normalized[k])
                else:assert v==normalized[k]
            return "preview",j+1
        if x["reply"]["answer"]!=y["reply"]["answer"]:
            return "reply",j+1
    assert len(left)==len(right)
    return "identical",None

def check():
    turns=defaultdict(list)
    for r in lines(t.RESPONSES):
        items=turns[r["project"]+1,r["seed"],r["arm"]]
        assert len(items)==r["turn"]
        items.append(r)
    scores=read(OUT/"scores.json")
    calls=lines(t.LOG)
    assert len(turns)==len(calls)==56
    agents={}
    for run,s in zip(calls,scores["sessions"],strict=True):
        key=s["case"],s["seed"],s["arm"]
        assert key not in agents and len(turns[key])==len(run["history"])
        agents[key]=s
    pairs=[]
    for k in sorted(set(key[:2] for key in agents)):
        l,r=[agents[(*k,a)] for a in t.ARMS]
        first,turn=contrast(*(turns[(*k,a)] for a in t.ARMS))
        if first=="identical":
            assert l["ok"]==r["ok"] and l["wrong"]==r["wrong"] and l["actions"]==r["actions"]
        pairs.append(dict(case=k[0],seed=k[1],group=l["group"],first=first,turn=turn,
            wins="both" if l["ok"] and r["ok"] else "focus" if l["ok"] else "split" if r["ok"] else "neither"))
    groups={}
    for group,g in scores["groups"].items():
        rows=[p for p in pairs if p["group"]==group]
        assert len(rows)==g["attemptsPerArm"]
        for a in t.ARMS:assert sorted([x["case"],x["seed"]] for x in rows if x["wins"]==a)==sorted(g["wins"][a])
        diff={};per={}
        for name in g["arms"]["focus"]["totals"]:
            a,b=[g["arms"][k] for k in t.ARMS]
            values=[Fraction(str(s["totals"][name])) for s in (a,b)]
            diff[name]=str(values[1]-values[0])
            per[name]=str(values[1]/b["done"]-values[0]/a["done"]) if a["done"] and b["done"] else None
        groups[group]=dict(firstDifference=dict(Counter(p["first"] for p in rows)),outcomes=dict(Counter(p["wins"] for p in rows)),
            byFirst={k:dict(Counter(p["wins"] for p in rows if p["first"]==k)) for k in ("identical","preview","reply")},
            costChange=diff,costChangePerSuccess=per)
    return dict(groups=groups,pairs=pairs,modelCalls=0)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    report=check()
    f=OUT/"contrast.json"
    if "--record" in sys.argv and not f.exists():seal(f,report)
    assert report==read(f)
    print("PASS",len(report["pairs"]))
