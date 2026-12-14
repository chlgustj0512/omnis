"""Replay decisions on the very same validated snapshots and visible query envelopes as #26."""
from statistics import median
from trial_task_duty import CASES,CHOICES,MODELS,SCHEMA,TASKS,NEW,OUT,trial,model_trials,wire
from trial_task_audit import prepare,KINDS
from review_build_paths import Counts
from test_build_duty import ROOT,LAST,tools,read,save,get,digest,json

def group(rows):
    n=len(rows);correct=sum(r["correct"] for r in rows)
    ret=dict(tasks=n,first=sum(r["first"] for r in rows),correct=correct,retries=sum(r["calls"]-1 for r in rows),
             unresolved=n-correct,wrongChoices=sum(r["wrong"] for r in rows),
             falseHolds=sum(r["falseHold"] for r in rows),medianMs=round(median(r["ms"] for r in rows),2))
    def rate(total):return dict(total=total,perSuccess=round(total/correct,2) if correct else None)
    for k in ("allEvents","modelWire"):
        ret[k]={e:rate(sum(r[k][e] for r in rows)) for e in rows[0][k]}
    if len(set(r["model"] for r in rows))==1:ret["reported"]=rate(sum(r["reported"] for r in rows))
    return ret

def groups(rows):
    return {name:group([r for r in rows if r["group"]==name]) for name in ("repeat","new","hold")}

def measure(model,item,data,count):
    i,seed=item["key"]
    name,_,expected,value=CASES[i];case=data[name]
    kind="repeat" if i<len(TASKS) else "new" if i<len(TASKS)+len(NEW) else "hold"
    if expected<4:assert case["counts"][expected]==value
    trace=[{"open":case["stamp"],"artifact":case["image"],"style":"query","reply":"ready"}]
    messages=[]
    for a in item["attempts"]:
        call=dict(request=dict(model=model,options={**model_trials.OPTIONS,"seed":a["seed"]},format=SCHEMA,
                               messages=a["messages"],stream=False,keep_alive="5m"),answer=a["reply"]["answer"])
        trace.append(call);messages.append(call)
        choice=a["chosen"]
        if choice in CHOICES[:4]:
            selected=CHOICES.index(choice)
            trace.append(dict(view=KINDS[selected],count=case["counts"][selected]))
        assert a["ok"]==(choice==CHOICES[expected])
        trace.append({"accepted":a["ok"]})
    if item["ok"]:trace.append({"count":value} if expected!=4 else {"result":"hold"})
    else:trace.append({"result":"unresolved"})
    return dict(model=model,key=item["key"],group=kind,case=name,choice=choice,first=item["attempts"][0]["ok"],
                correct=item["ok"],wrong=not item["ok"] and choice in CHOICES[:4],
                falseHold=not item["ok"] and choice=="보류",calls=len(messages),
                ms=round(sum(a["reply"]["ms"] for a in item["attempts"]),2),
                reported=sum(a["reply"]["input"]+a["reply"]["output"] for a in item["attempts"]),
                allEvents=count(wire(trace)),modelWire=count(wire(messages)))

def review(count):
    data=prepare()
    prior=json.loads((LAST/"verification.json").read_bytes())
    assert prior["receipts"]["trials.json"]==digest(LAST/"trials.json")
    results=json.loads((LAST/"trials.json").read_bytes())
    previous=results["combined"]["query"]
    for m in MODELS:
        p="models/"+m.replace(":","-")+"/config.json"
        assert digest(LAST/p)==prior["receipts"][p]
        a,b=[json.loads((d/p).read_bytes()) for d in (LAST,OUT)]
        for k in ("modelDigest","model","options"):assert a[k]==b[k]
        assert a["veto"]==b["feedback"]
        assert a["tasks"]==b["tasks"][:len(TASKS)]
    snapshots=read("duty")["programs"]
    paired={}
    for name in data:
        if name in snapshots:
            assert snapshots[name]["image"]==data[name]["image"]
            a=get(name,snapshots)
            assert [a.count(k)["count"] for k in KINDS]==data[name]["counts"]
            overview=a.review()
            separate=[a.view("unread-errors"),a.view("unsettled")]
            assert len(separate[0]["records"])==overview["unread"] and len(separate[1]["records"])==overview["unsettled"]
            paired[name]=dict(review=overview,reviewTokens=count(wire(overview)),detailTokens=count(wire(separate)))
    raw=trial()
    records=[measure(m,r,data,count) for m in MODELS for r in raw[m]]
    return dict(toolSha256=tools(),previous=previous,paired=paired,calls=sum(r["calls"] for r in records),
                cases=list(map(list,CASES)),measurements=records,combined=groups(records),
                byModel={m:groups([r for r in records if r["model"]==m]) for m in MODELS})
if __name__=="__main__":
    v=review(Counts());save("trials",v)
    print(v["calls"])
    for k,r in v["combined"].items():
        print(k,r["tasks"],r["first"],r["correct"],r["wrongChoices"],r["falseHolds"],r["allEvents"]["o200k_base"])
