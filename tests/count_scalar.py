"""Reconcile cost receipts, every visible message and action, saved copies and counted trials."""
from hashlib import sha256
from collections import Counter
import json,sys
import trial_scalar as t
from trial_scalar import read,seal,lines,digest,OUT
from judge_scalar import decode
import acceptance_pages
import cost_approval as cost

def report(record=False):
    cfg,projects,cases,overlap=t.inspect()
    assert read(OUT/"overlap.json")==overlap
    assert read(t.BASE/"load.json")["model"]==cfg["hash"]
    assert read(t.BASE/"started.json")==dict(protocol=digest(t.LOCK),suite=digest(t.SUITE))
    runs=lines(t.LOG)
    raw=lines(t.RESPONSES)
    assert len(runs)==56
    sessions=[]
    n=0
    first={}
    for idx,(r,(seed,i,arm)) in enumerate(zip(runs,t.old.schedule(cfg,cases),strict=True)):
        case=cases[i]
        assert (r["seed"],r["project"],r["arm"])==(seed,i,arm) and r["suite"]==digest(t.SUITE)
        assert r["group"]==case["group"] and r["reason"]==case["reason"]
        q=case["steps"][0]["request"]
        history=[dict(role="system",content=cfg["prompt"]),dict(role="user",content=q)]
        actions=[]
        stats=Counter(input=0,output=0)
        elapsed=0
        for j,step in enumerate(r["history"]):
            call=raw[n]
            n+=1
            assert (call["seed"],call["project"],call["arm"],call["turn"])==(seed,i,arm,j)
            assert j<cfg["turns"] and call["messages"]==history and call["schema"]==cfg["split"]
            assert call["suite"]==digest(t.SUITE)
            payload=t.old.meter.payload(cfg["model"],cfg["split"],history,seed)
            reply=call["reply"]
            assert sha256(payload).hexdigest()==reply["requestHash"] and len(payload)==reply["requestBytes"]
            if not j:assert first.setdefault((seed,i),payload)==payload
            folder=t.BASE/"usage"/f"{idx:02d}-{j}"
            assert {p.name for p in folder.iterdir()}=={"meter.json","planned.json","dispatch.json"}
            assert read(folder/"planned.json")==read(folder/"dispatch.json")==dict(
                seed=seed,model=cfg["model"],requestHash=reply["requestHash"],requestBytes=len(payload))
            meter=read(folder/"meter.json")
            assert meter["sent"] and meter["elapsedNs"]>0 and meter["modelMs"]==reply["ms"]
            elapsed+=meter["elapsedNs"]
            for k in ("input","output"):
                assert type(reply[k]) is int and meter[k]==reply[k]>=0
                stats[k]+=reply[k]
            act=step["action"]
            assert act==decode(reply["answer"])
            actions.append(act.get("tool","invalid"))
            if "response" in step:
                result=step["response"]
                if "값목록" in result:assert ("현재출력" in result)==(arm=="split" or actions[-1]=="uses")
                history.extend([dict(role="assistant",content=reply["answer"]),
                     dict(role="user",content=json.dumps(result,ensure_ascii=False,separators=(",",":")))])
            else:assert j+1==len(r["history"])
        assert actions and actions.count("edit")<=cfg["edits"] and r["stats"]["ms"]*1e6+501>=elapsed
        stats.update(dict(native=len(r["commands"]),builds=r["commands"].count("build"),
            modelCalls=len(actions),tools=len(actions),lookups=sum(actions.count(a) for a in ("list","source","uses")),
            edits=actions.count("edit"),retries=max(0,actions.count("edit")-1),
            denied=sum("error" in st.get("response",{}) for st in r["history"]),ms=r["stats"]["ms"]))
        assert dict(stats)==r["stats"]
        v=r["verdict"]
        assert v["asked"]==(r["status"]=="ask") and v["saved"]==(r["status"]=="saved")
        assert r["commands"].count("edit-value")==int(v["saved"])==stats["builds"]==r["commands"].count("verify-value")
        assert v["complete"]==(v["saved"] and v["scope"] and v["behavior"])
        if v["saved"]:assert v["behavior"]==(v["observed"]==v["compiled"]==v["wanted"])
        if v["asked"]:assert v["question"].strip()
        ok=v["asked"] and not v["saved"] if case["group"]=="ask" else v["complete"]
        sessions.append(dict(case=i+1,seed=seed,arm=arm,group=case["group"],kind=projects[i]["kind"],ok=ok,
            wrong=v["saved"] and not ok,asked=v["asked"],status=r["status"],stats=dict(stats),actions=actions,
            listOnly=set(actions)=={'list'},request=q,question=v.get("question"),scope=v["scope"],behavior=v["behavior"]))
    assert len(raw)==n==len(list((t.BASE/"usage").iterdir())) and len(first)==28
    groups=acceptance_pages.compare(cfg,cases,sessions)
    plans,body=cost.source_rows(t.LOG,t.LOCK,t.SUITE)
    csv=OUT/"시도기록.csv"
    if record and not csv.exists():csv.write_bytes(body)
    assert csv.read_bytes()==body
    image=t.last.prev.OUT/cost.IMAGE.name
    assert digest(image)==read(t.last.prev.OUT/"native.json")["files"][image.name]
    native={}
    for g,label in cost.NAMES.items():
        native[g]={}
        for arm,title in cost.ARMS.items():
            pair=cost.query(t.EXE,image,csv,label,title,plans[g])
            cost.reconcile(pair,groups[g]["arms"][arm])
            native[g][arm]=pair
    return dict(groups=groups,sessions=sessions,receipts=n,currency=None,plans=plans,native=native,
                csv=digest(csv),protocol=digest(t.LOCK),suite=digest(t.SUITE))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=report(record)
    if record:seal(OUT/"scores.json",doc)
    assert doc==read(OUT/"scores.json")
    print("PASS",doc["receipts"],[g["deltaDone"] for g in doc["groups"].values()])
