"""Replay real review bytes. The receiver has an independent hash, never an editable package."""
from review_restore_columns import (OUT, ROOT, get, save, request, view, wire, json, sha, Counts,
                                    median, MODELS, ARMS, SEEDS, QUESTIONS, sample)
from test_restore_query import get as older
from trial_restore_query import request as original_request
from restore_columns import choose,receive,prior,common_panel,reopen_panel,LIMIT
from time import perf_counter_ns
from copy import deepcopy
import sys

def raw_record(r):
    job=original_request(r["index"],r["arm"],r["model"],r["seed"])
    return wire(dict(request=job,response=r["reply"]["answer"],approval=r["approval"],tools=r["commands"]))

def compare():
    old=older("projection")
    trials=older("scores")["trials"]
    cost=Counts();cases=[];rejected=0
    def reject(fn,*a):
        nonlocal rejected
        try:fn(*a)
        except ValueError:rejected+=1;return
        raise AssertionError(fn)
    for r,b in zip(trials,old["items"],strict=True):
        original=raw_record(r);pin=sha(original.encode())
        assert b["pin"]==pin and receive(b["transport"],pin)==original
        key=[r["index"],r["arm"],r["model"],r["seed"]]
        assert key==b["key"] and cost(original)==r["tokens"]
        msg,before,candidate,use=choose(original,pin,cost)
        assert before==b["chosen"] and receive(msg,pin)==original
        after=cost(msg)
        assert use and after==candidate and all(after[k]<before[k] for k in after)
        cases.append(dict(key=key,pin=pin,outcome=r["outcome"],before=before,after=after,
                          full=b["full"],bytes=[len(t.encode()) for t in [b["transport"],msg]],wire=msg))
        reject(receive,msg,"0"*64)
        reject(receive,msg+" ",pin)
        reject(receive,msg.replace('"data":','"data":1,"data":',1),pin)
        reject(choose,original+" ",pin,cost)
        for item in ["scope","approval","response","first","id","type","swap","revision","value",
                     "redundant","boolean","forward","zero","self","negative","fraction","rule"]:
            e=json.loads(msg);doc=e["data"]["record"];action=doc["tools"][0]
            diff=action["result"];rows=diff["changes"]
            assert rows[1][4]==1
            if item=="scope":diff["scope"]="other"
            if item=="approval":doc["approval"]["approved"]=not doc["approval"].get("approved",False)
            if item=="response":doc["response"]+=" "
            if item=="first":rows[0][4]=1
            if item=="id":rows[0][4]["id"]+="!"
            if item=="type":rows[0][6]["type"]+="!"
            if item=="swap":rows.reverse()
            if item=="revision":action["command"][2]="0"*64
            if item=="value":rows[0][7]=["integer","-0"]
            if item=="redundant":rows[1][4]=rows[0][4]
            if item=="rule":e["data"]["rule"]+="!"
            for k,v in [("boolean",True),("forward",3),("zero",0),("self",2),("negative",-1),("fraction",1.0)]:
                if item==k:rows[1][4]=v
            reject(receive,wire(e),pin)
    reject(receive,"x"*(LIMIT+1),pin)
    # Exercise the no-benefit branch without attributing synthetic counts to a tokenizer.
    same=lambda x:dict(first=1,second=1)
    oldwire,_,_,used=choose(original,pin,same)
    assert not used and oldwire==prior.choose(original,pin,same)[0] and receive(oldwire,pin)==original
    for tag in sorted(set(q[0] for q in QUESTIONS)):
        v=view(tag);m=common_panel(v)
        assert wire(reopen_panel(v,wire(m)))==wire(v.panel())
        for k in ("key","scope","index","collision","swap","value"):
            d=deepcopy(m)
            if k=="key":d[k]="0"*64
            if k=="scope":d[k]="partial"
            if k=="index":d["rows"][0]["번호"]=True
            if k=="collision":d["모든행"]["번호"]=1
            if k=="swap":d["rows"].reverse()
            if k=="value":d["모든행"]["함수"]="오류"
            reject(reopen_panel,v,wire(d))
    total={k:[sum(c[v][k] for c in cases) for v in ("full","before","after")]for k in cases[0]["after"]}
    assert all(old["overall"][k][2]==v[1] for k,v in total.items())
    byarm={}
    for a in ("digits","filter","catalog"):
        group=[c for c in cases if c["key"][1]==a]
        ok=sum(c["outcome"] in ("edited","hold") for c in group)
        edits=sum(c["outcome"]=="edited" for c in group)
        totals={k:[sum(c[v][k] for c in group) for v in ("before","after")]for k in total}
        byarm[a]=dict(records=len(group),correct=ok,edited=edits,totals=totals,
                      perCorrect={k:[round(x/ok,2) for x in pair]for k,pair in totals.items()})
    return dict(records=len(cases),refused=rejected,totals=total,byArm=byarm,cases=cases)

def benchmark(mode):
    send,open_record=(prior.choose,prior.receive) if mode=="old" else (choose,receive)
    trials=older("scores")["trials"];count=Counts()
    times=[]
    for r in trials:
        raw=raw_record(r);pin=sha(raw.encode())
        start=perf_counter_ns();msg=send(raw,pin,count)[0];next_step=perf_counter_ns()
        answer=open_record(msg,pin);end=perf_counter_ns()
        assert answer==raw
        times.append([next_step-start,end-next_step])
    return dict(rows=len(times),sendMedianNs=median(t[0] for t in times),openMedianNs=median(t[1] for t in times))

def measure():
    runs=[]
    for mode in ("old","new","new","old","old","new"):
        code,out,err,usage=sample([sys.executable,"-X","utf8",__file__,mode])
        assert not code and not err,err
        runs.append(dict(mode=mode,**usage,**json.loads(out)))
    return dict(runs=runs,summary={m:{k:median(t[k] for t in runs if t["mode"]==m)
        for k in ("sendMedianNs","openMedianNs","peakWorkingSet")} for m in ("old","new")})

if __name__=="__main__":
    if len(sys.argv)==2:
        if sys.argv[1]=="--measure":
            m=measure();save("cost",m);print(m["summary"])
        else:
            assert sys.argv[1] in ("old","new")
            print(wire(benchmark(sys.argv[1])))
    else:
        data=compare();save("projection",data)
        print(data["records"],data["refused"],data["totals"])
