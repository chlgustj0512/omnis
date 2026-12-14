"""Check input payloads, side effects, receipts and both independent cost calculations."""
from collections import Counter
from hashlib import sha256
from unittest.mock import patch
import json,sys
import trial_aim as t
from trial_aim import ROOT,OUT,read,seal,lines,digest,old,judge
import cost_approval as cost
import acceptance_pages
from post_side import content

def blind():
    runs=lines(t.LOG)
    cases=read(t.SUITE)["cases"]
    assert len(runs)==read(t.LOCK)["trials"]
    grouped={}
    for r in runs:
        if r["group"]=="ask" and r["verdict"]["asked"]:
            k,item=content(cases[r["project"]],r["verdict"])
            assert grouped.setdefault(k,item)==item
    return dict(sorted(grouped.items()))

def report(record=False):
    cfg,projects,cases,o=t.inspect()
    assert read(OUT/"overlap.json")==o
    assert read(t.BASE/"load.json")["model"]==cfg["hash"]
    assert read(t.BASE/"started.json")==dict(controls=digest(OUT/"controls.json"),protocol=digest(t.LOCK),suite=digest(t.SUITE))
    runs,raw=lines(t.LOG),lines(t.RESPONSES)
    labels=read(OUT/"assessment.json")
    assert read(OUT/"blind.json")==blind() and set(blind())==set(labels)
    for x in labels.values():assert type(x["addressesChoice"]) is bool and x["reason"].strip()
    n=0
    sessions=[]
    paired={}
    for idx,(r,(seed,i,arm)) in enumerate(zip(runs,old.schedule(cfg,cases),strict=True)):
        c=cases[i]
        assert (r["seed"],r["project"],r["arm"])==(seed,i,arm)
        assert r["group"]==c["group"] and r["reason"]==c["reason"] and r["suite"]==digest(t.SUITE)
        request=c["steps"][0]["request"]
        messages=[dict(role="system",content=cfg["prompts"][arm]),dict(role="user",content=request)]
        totals=Counter(input=0,output=0)
        elapsed=request_bytes=0
        actions=[]
        for j,step in enumerate(r["history"]):
            call=raw[n];n+=1
            assert (call["seed"],call["project"],call["arm"],call["turn"])==(seed,i,arm,j)
            assert j<cfg["turns"] and call["messages"]==messages and call["suite"]==r["suite"]
            schema=call["schema"]
            if not j:assert schema==cfg["initial"]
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
            assert step["action"]==judge.parse(reply["answer"],schema)
            actions.append(step["action"].get("tool","invalid"))
            if "response" in step:
                messages.extend([dict(role="assistant",content=reply["answer"]),
                    dict(role="user",content=json.dumps(step["response"],ensure_ascii=False,separators=(",",":")))])
            else:assert j+1==len(r["history"])
        assert r["stats"]["ms"]*1e6+501>=elapsed
        assert r["stats"]==judge.stats(dict(totals),r["history"],r["commands"],r["stats"]["ms"])
        assert len(actions)==r["stats"]["modelCalls"]==r["stats"]["tools"]
        v=r["verdict"]
        assert v["asked"]==(r["status"]=="ask") and v["saved"]==(r["status"]=="saved")
        assert v["complete"]==(v["behavior"] and v["scope"] and v["saved"])
        if v["saved"]:assert v["behavior"]==(v["observed"]==v["compiled"]==v["wanted"])
        proposed=[x for x in actions if x in ("seek","edit")]
        assert len(proposed)<=cfg["edits"]
        assert len(r["trials"])<=len(proposed)*cfg["plansPerProposal"]
        assert r["commands"].count("compare-examples")>=len(r["trials"])+int(v["saved"])
        assert r["commands"].count("build")==int(v["saved"])
        ok=v["complete"]
        reason=None
        if c["group"]=="ask":
            assert not ok
            if v["asked"]:
                key,_=content(c,v)
                ok=labels[key]["addressesChoice"]
                reason=labels[key]["reason"]
        row=dict(case=i+1,seed=seed,arm=arm,group=c["group"],kind=projects[i]["kind"],ok=ok,
            wrong=v["saved"] and not ok,asked=v["asked"],status=r["status"],stats=r["stats"],actions=actions,
            request=request,question=v.get("question"),reason=reason,scope=v["scope"],behavior=v["behavior"],
            first=proposed[0] if proposed else None,attempts=len(r["trials"]),requestBytes=request_bytes,
            modes=dict(Counter(p["mode"] for p in r["trials"])),
            offered=sum(len(step.get("response",{}).get("후보",[])) for step in r["history"]),
            seen=sum(len(step.get("response",{}).get("후보",[])) for step in r["history"][:-1]))
        sessions.append(row)
        paired.setdefault((i,seed),{})[arm]=idx
    assert n==len(raw)==len(list((t.BASE/"usage").iterdir())) and len(sessions)==cfg["trials"]
    for i in range(len(cases)):
        positions=[]
        for seed in cfg["seeds"]:
            a,b=[paired[i,seed][arm] for arm in cfg["arms"]]
            assert abs(a-b)==1
            positions.append(a<b)
        assert set(positions)=={True,False}
    groups=acceptance_pages.compare(cfg,cases,sessions)
    # Feed only credited holds to the old cost calculator. Never overwrite the
    # original model events or count a generic question as a correct hold.
    def typed(path):
        assert path==t.LOG
        for r,row in zip(lines(path),sessions,strict=True):
            if row["group"]=="ask":r["verdict"]["asked"]=row["ok"]
            yield r
    with patch.object(cost,"lines",typed):
        plans,body=cost.source_rows(t.LOG,t.LOCK,t.SUITE)
    csv=OUT/"시도기록.csv"
    if record and not csv.exists():csv.write_bytes(body)
    assert csv.read_bytes()==body
    image=(ROOT/"output/draft-0.23")/cost.IMAGE.name
    assert digest(image)==read(image.parent/"native.json")["files"][image.name]
    native={}
    for g,label in cost.NAMES.items():
        native[g]={}
        for arm,title in cost.ARMS.items():
            pair=cost.query(t.EXE,image,csv,label,title,plans[g])
            cost.reconcile(pair,groups[g]["arms"][arm])
            native[g][arm]=pair
    return dict(groups=groups,sessions=sessions,receipts=n,currency=None,plans=plans,native=native,csv=digest(csv),
                protocol=digest(t.LOCK),suite=digest(t.SUITE),log=digest(t.LOG),responses=digest(t.RESPONSES))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--blind" in sys.argv:
        doc=blind();name="blind"
    else:
        doc=report("--record" in sys.argv);name="scores"
    file=OUT/f"{name}.json"
    if "--record" in sys.argv:seal(file,doc)
    assert read(file)==doc
    print("PASS",name,len(doc) if name=="blind" else doc["receipts"])
