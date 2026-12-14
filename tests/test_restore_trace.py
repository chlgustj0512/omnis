"""Round-trip the whole audit exchange, including wrong suggestions and rejections."""
from test_restore_query import get, record, read, wire, sha, digest, ROOT, IMAGE, DIRECT, rq, view, ok, TOOL, QUESTIONS
from trial_restore_query import request, ARMS
from review_restore import Counts, median, sample
from restore_trace import shrink, expand, choose, receive
from time import perf_counter_ns
from copy import deepcopy
from collections import Counter
import json

def compare(data,measure=False):
    count=Counts();items=[];time=[]
    def reject(fn,*args):
        try:fn(*args)
        except ValueError:return 1
        raise AssertionError(fn)
    refusals=0
    for r in data["trials"]:
        i=r["index"];a=r["arm"];key=[i,a,r["model"],r["seed"]]
        job=request(i,a,r["model"],r["seed"])
        raw=wire(dict(request=job,response=r["reply"]["answer"],approval=r["approval"],tools=r["commands"]))
        assert count(raw)==r["tokens"]
        pin=sha(raw.encode())
        start=perf_counter_ns();transport,full,compact,use=choose(raw,pin,count);middle=perf_counter_ns()
        assert receive(transport,pin)==raw
        end=perf_counter_ns()
        if measure:time.append(dict(key=key,packNs=middle-start,restoreNs=end-middle))
        sm=shrink(raw,pin)
        assert raw==expand(sm,pin)
        assert count(transport)==(compact if use else full)
        assert all(val<=full[enc] for enc,val in count(transport).items())
        refusals+=reject(receive,transport,"0"*64)
        changed=json.loads(transport);changed["data"]["edited"]=1
        refusals+=reject(receive,wire(changed),pin)
        refusals+=reject(expand,sm,"0"*64)
        refusals+=reject(shrink,raw,"0"*64)
        for what in ["request","approval","tools","response","rule"]:
            bad=json.loads(sm)
            d=bad["record"]
            if what=="request":d["request"]["messages"][1]["content"][1]+="!"
            if what=="response":d["response"]+=" "
            if what=="rule":bad["rule"]+="!"
            if what=="approval":d["approval"]["approved"]=not d["approval"].get("approved",False)
            if what=="tools":d["tools"][0]["command"][1]="other.ons"
            refusals+=reject(expand,wire(bad),pin)
        for index,entry in enumerate(r["commands"]):
            if entry["command"][0] not in ("run","plan-undo","undo-args","verify-undo"):continue
            bad=json.loads(raw);bad["tools"][index]["command"][-1]+="!"
            value=wire(bad)
            refusals+=reject(shrink,value,sha(value.encode()))
        items.append(dict(key=key,pin=pin,edited=r["outcome"]=="edited",correct=r["outcome"] in ("edited","hold"),
                          full=full,compact=compact,used=use,chosen=count(transport),transport=transport))
    totals={}
    for a in ARMS:
        group=[i for i in items if i["key"][1]==a]
        row=totals[a]={}
        for enc in group[0]["full"]:
            pair=[sum(x[k][enc] for x in group) for k in ("full","compact","chosen")]
            row[enc]=dict(sum=pair,perEdit=[round(x/sum(t["edited"] for t in group),2) for x in pair],
                        perCorrect=[round(x/sum(t["correct"] for t in group),2) for x in pair],
                        shorter=sum(t["compact"][enc]<t["full"][enc] for t in group))
    overall={enc:[sum(x[k][enc] for x in items) for k in ("full","compact","chosen")] for enc in items[0]["full"]}
    return dict(totals=totals,overall=overall,count=len(items),refused=refusals,items=items,
                used=sum(i["used"] for i in items)),time

def no_model(measure=False):
    """Same eight edits with numbers already chosen vs explicit conditions already supplied."""
    trials=[];cost=Counts();timings=[]
    for r in read("selection")["direct"]:
        i=r["index"];tag=QUESTIONS[i][0];v=view(tag)
        task=dict(찾기=DIRECT[i])
        args=rq.arguments(v,v.key,wire(task))
        if measure:
            code,raw,err,t=sample([TOOL,"run",IMAGE,*args])
            assert not code and not err
            timings.append(dict(index=i,**t))
        else:raw=ok(TOOL,"run",IMAGE,*args)
        reply=raw.decode().strip()
        assert list(rq.selection(v,v.key,reply))==r["expected"]
        trace=deepcopy(r["commands"])
        trace.insert(1,dict(command=["run",IMAGE.name,*args],result=reply))
        before=wire(dict(request=dict(selection=r["expected"],key=v.key),response="",approval=r["approval"],tools=r["commands"]))
        after=wire(dict(request=dict(conditions=task,key=v.key),response="",approval=r["approval"],tools=trace))
        assert cost(before)==r["tokens"]
        trials.append(dict(index=i,candidate=r["candidate"],before=r["tokens"],after=cost(after)))
    assert len(trials)==8
    total={enc:[sum(r[k][enc] for r in trials) for k in ("before","after")] for enc in trials[0]["before"]}
    return dict(trials=trials,totals=total),timings

if __name__=="__main__":
    data,t=compare(get("scores"),True)
    control,times=no_model(True)
    record("projection",data);record("control",control)
    record("projection-time",dict(calls=t,extra=times))
    print("PASS",data["count"],data["refused"],control["totals"])
    for a,d in data["totals"].items():print(a,d)
