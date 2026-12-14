"""Account for the actual per-turn schema, full payload, failed work and model receipts."""
from hashlib import sha256
from collections import Counter
import json,sys
import trial_lookup as t
from trial_lookup import OUT,read,digest,seal,lines,old,decode
from count_scalar import acceptance_pages,cost

def report(record=False):
    cfg,projects,cases,overlap=t.inspect()
    assert read(OUT/"overlap.json")==overlap
    assert read(t.BASE/"load.json")["model"]==cfg["hash"]
    assert read(t.BASE/"started.json")==dict(protocol=digest(t.LOCK),suite=digest(t.SUITE))
    runs,raw=lines(t.LOG),lines(t.RESPONSES)
    assert len(runs)==56
    n=0
    sessions=[]
    first={}
    paired={}
    for idx,(r,(seed,i,arm)) in enumerate(zip(runs,old.schedule(cfg,cases),strict=True)):
        c=cases[i]
        assert (r["seed"],r["project"],r["arm"])==(seed,i,arm)
        assert r["group"]==c["group"] and r["reason"]==c["reason"] and r["suite"]==digest(t.SUITE)
        q=c["steps"][0]["request"]
        messages=[dict(role="system",content=cfg["prompt"]),dict(role="user",content=q)]
        actions=[]
        totals=Counter(input=0,output=0)
        known=exposed=False
        elapsed=request_bytes=0
        for j,step in enumerate(r["history"]):
            call=raw[n];n+=1
            assert (call["seed"],call["project"],call["arm"],call["turn"])==(seed,i,arm,j)
            assert j<cfg["turns"] and call["messages"]==messages and call["suite"]==r["suite"]
            schema=cfg["split"] if known or arm=="focus" else cfg["initial"]
            assert schema==call["schema"]
            if not j:
                assert first.setdefault((seed,i),messages[:])==messages
            payload=old.meter.payload(cfg["model"],schema,messages,seed)
            request_bytes+=len(payload)
            reply=call["reply"]
            assert sha256(payload).hexdigest()==reply["requestHash"] and len(payload)==reply["requestBytes"]
            folder=t.BASE/"usage"/f"{idx:02d}-{j}"
            assert {p.name for p in folder.iterdir()}=={"meter.json","planned.json","dispatch.json"}
            assert read(folder/"planned.json")==read(folder/"dispatch.json")==dict(
                seed=seed,model=cfg["model"],requestHash=reply["requestHash"],requestBytes=len(payload))
            receipt=read(folder/"meter.json")
            assert receipt["sent"] and receipt["elapsedNs"]>0 and receipt["modelMs"]==reply["ms"]
            elapsed+=receipt["elapsedNs"]
            for k in ("input","output"):
                assert type(reply[k]) is int and receipt[k]==reply[k]>=0
                totals[k]+=reply[k]
            act=step["action"]
            assert act==decode(reply["answer"])
            op=act.get("tool","invalid")
            actions.append(op)
            if known:exposed=True
            if op=="edit" and not known:assert step["response"]==dict(error="E_SITE")
            if "response" in step:
                result=step["response"]
                if "값목록" in result:
                    assert op in ("list","uses") and "현재출력" in result and result["값목록"]
                    assert all("사용처" in item for item in result["값목록"])
                    known=True
                messages.extend([dict(role="assistant",content=reply["answer"]),
                    dict(role="user",content=json.dumps(result,ensure_ascii=False,separators=(",",":")))])
            else:assert j+1==len(r["history"])
        assert actions and actions.count("edit")<=cfg["edits"] and r["stats"]["ms"]*1e6+501>=elapsed
        totals.update(dict(native=len(r["commands"]),builds=r["commands"].count("build"),modelCalls=len(actions),
            tools=len(actions),lookups=sum(actions.count(a) for a in ("list","source","uses")),edits=actions.count("edit"),
            retries=max(0,actions.count("edit")-1),denied=sum("error" in s.get("response",{}) for s in r["history"]),
            ms=r["stats"]["ms"]))
        assert dict(totals)==r["stats"]
        v=r["verdict"]
        assert v["asked"]==(r["status"]=="ask") and v["saved"]==(r["status"]=="saved")
        assert r["commands"].count("edit-value")==int(v["saved"])==totals["builds"]==r["commands"].count("verify-value")
        assert v["complete"]==(v["saved"] and v["scope"] and v["behavior"])
        if v["saved"]:assert exposed and v["behavior"]==(v["observed"]==v["compiled"]==v["wanted"])
        if v["asked"]:assert v["question"].strip()
        ok=v["asked"] and not v["saved"] if c["group"]=="ask" else v["complete"]
        row=dict(case=i+1,seed=seed,arm=arm,group=c["group"],kind=projects[i]["kind"],ok=ok,wrong=v["saved"] and not ok,
             asked=v["asked"],status=r["status"],stats=dict(totals),actions=actions,request=q,question=v.get("question"),
             scope=v["scope"],behavior=v["behavior"],exposed=exposed,firstEdit=actions[0]=="edit",
             listOnly=set(actions)=={"list"},requestBytes=request_bytes)
        sessions.append(row)
        paired.setdefault((i,seed),{})[arm]=(idx,row)
    assert n==len(raw)==len(list((t.BASE/"usage").iterdir())) and len(first)==28
    for i in range(14):
        positions=[]
        for seed in cfg["seeds"]:
            a,b=[paired[i,seed][arm][0] for arm in cfg["arms"]]
            assert abs(a-b)==1
            positions.append(a<b)
        assert set(positions)=={True,False}
    groups=acceptance_pages.compare(cfg,cases,sessions)
    plans,body=cost.source_rows(t.LOG,t.LOCK,t.SUITE)
    csv=OUT/"시도기록.csv"
    if record and not csv.exists():csv.write_bytes(body)
    assert csv.read_bytes()==body
    image=t.prev.last.prev.OUT/cost.IMAGE.name
    assert digest(image)==read(t.prev.last.prev.OUT/"native.json")["files"][image.name]
    native={};exposure={}
    for g,label in cost.NAMES.items():
        native[g]={};exposure[g]={}
        for arm,title in cost.ARMS.items():
            pair=cost.query(t.EXE,image,csv,label,title,plans[g])
            cost.reconcile(pair,groups[g]["arms"][arm])
            native[g][arm]=pair
            rows=[r for r in sessions if r["group"]==g and r["arm"]==arm]
            exposure[g][arm]={k:sum(r[k] for r in rows) for k in ("firstEdit","exposed","requestBytes")}
    return dict(groups=groups,sessions=sessions,exposure=exposure,receipts=n,currency=None,plans=plans,
                native=native,csv=digest(csv),protocol=digest(t.LOCK),suite=digest(t.SUITE))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    doc=report(record)
    if record:seal(OUT/"scores.json",doc)
    assert doc==read(OUT/"scores.json")
    print("PASS",doc["receipts"],doc["exposure"])
