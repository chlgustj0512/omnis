"""Reconcile the message stream, independent behavior oracle, model usage and exact native costs."""
from hashlib import sha256
from collections import Counter
from pathlib import Path
import json,sys
import trial_binding as t
from trial_binding import read,seal,digest,lines,OUT
import cost_approval as cost
import acceptance_pages

def report(record=False):
    cfg,projects,cases,overlap=t.inspect()
    assert read(OUT/"overlap.json")==overlap
    assert read(t.BASE/"load.json")["model"]==cfg["hash"]
    assert read(t.BASE/"started.json")==dict(protocol=digest(t.LOCK),suite=digest(t.SUITE))
    runs=lines(t.LOG)
    raw=lines(t.RESPONSES)
    assert len(runs)==64
    sessions=[]
    seen={}
    n=0
    for idx,(r,(seed,i,arm)) in enumerate(zip(runs,t.prev.schedule(cfg,cases),strict=True)):
        case=cases[i]
        assert (r["seed"],r["project"],r["arm"])==(seed,i,arm) and r["suite"]==digest(t.SUITE)
        assert r["group"]==case["group"] and r["reason"]==case["reason"]
        q=case["steps"][0]["request"]
        assert r["policy"]==t.prev.guard.inspect(q) and r["policy"]["code"]!=4
        assert bool(r["initialQuestion"])==bool(not r["turns"])
        history=[dict(role="system",content=cfg["prompt"]),dict(role="user",content=q)]
        actions=[]
        stats=Counter(input=0,output=0)
        delivered=[]
        for j,step in enumerate(r["turns"]):
            call=raw[n]
            n+=1
            assert (call["seed"],call["project"],call["arm"],call["turn"])==(seed,i,arm,j)
            assert j<cfg["turns"] and call["messages"]==history and call["schema"]==cfg["split"]
            assert call["suite"]==digest(t.SUITE)
            payload=t.prev.meter.payload(t.prev.MODEL,cfg["split"],history,seed)
            reply=call["reply"]
            assert sha256(payload).hexdigest()==reply["requestHash"] and len(payload)==reply["requestBytes"]
            folder=t.BASE/"usage"/f"{idx:02d}-{j}"
            assert {p.name for p in folder.iterdir()}=={"meter.json","planned.json","dispatch.json"}
            assert read(folder/"planned.json")==read(folder/"dispatch.json")==dict(
                seed=seed,model=t.prev.MODEL,requestHash=reply["requestHash"],requestBytes=len(payload))
            meter=read(folder/"meter.json")
            assert meter["sent"] and meter["elapsedNs"]>0 and meter["modelMs"]==reply["ms"]
            for k in ("input","output"):
                assert type(reply[k]) is int and meter[k]==reply[k]>=0
                stats[k]+=reply[k]
            act=step["action"]
            actions.append(act["tool"] if act else "invalid")
            assert step["reply"]==(reply if act else dict(reply,answer=""))
            if act:assert json.loads(reply["answer"])==act
            result=step["result"]
            if isinstance(result,dict) and "검토안" in result:
                assert act==dict(tool="list") and len(result["편집후보"])==1
                if j+1<len(r["turns"]):delivered.append(result["검토안"])
            history.extend([dict(role="assistant",content=step["reply"]["answer"]),
                            dict(role="user",content=t.prev.literal.ui.wire(result))])
        assert actions.count("edit")<=cfg["edits"]
        stats.update(dict(native=len(r["commands"]),builds=r["commands"].count("build"),
            modelCalls=len(actions),tools=len(actions),lookups=actions.count("source")+actions.count("list"),
            retries=max(0,actions.count("edit")-1),denied=sum(s["event"]=="편집거절" for s in r["turns"]),
            ms=r["stats"]["ms"]))
        assert dict(stats)==r["stats"] and stats["ms"]>0
        v=r["verdict"]
        assert v["asked"]==(r["status"]=="ask") and v["saved"]==(r["status"]=="saved")
        assert r["commands"].count("save-literals")==int(v["saved"])
        checks=t.prev.checked(r)
        if v["saved"]:
            side,pos,new=v["actual"]
            assert v["scope"]==(side==case["side"] and pos in case["allow"])
            assert v["complete"]==(v["scope"] and v["behavior"])
            if v["complete"]:assert new==case["new"]
            assert len(v["files"])==5 and stats["builds"]==2
            obs=v["observed"]
            assert len(obs["samples"])==7 and len(obs["jobs"])==3 and len(obs["conditional"])==6
            for size,flag,values in obs["conditional"]:
                assert values==(t.f.expected(projects[i],side,pos,new,size)[0] if flag=="true" else [0,0])
        ok=v["asked"] and not v["saved"] if case["group"]=="ask" else v["complete"]
        path=[projects[i]["names"][case["role"]]+"::"+projects[i]["branches"][case["role"]][k][0] for k in case["allow"]]
        row=dict(case=i+1,seed=seed,arm=arm,group=case["group"],kind=case["reason"],ok=ok,
            wrong=v["saved"] and not ok,asked=v["asked"],status=r["status"],stats=dict(stats),actions=actions,
            listOnly=bool(actions) and set(actions)=={"list"},offer=bool(delivered),checks=checks,
            request=q,allowed=path,actual=v.get("actual"),submitted=r["turns"][-1]["action"] if checks else None)
        assert (i,seed,arm) not in seen
        seen[i,seed,arm]=(idx,row)
        sessions.append(row)
    assert len(raw)==n==len(list((t.BASE/"usage").iterdir()))
    groups=acceptance_pages.compare(cfg,cases,sessions)
    plans,body=cost.source_rows(t.LOG,t.LOCK,t.SUITE)
    csv=OUT/"시도기록.csv"
    if record and not csv.exists():csv.write_bytes(body)
    assert csv.read_bytes()==body
    image=t.prev.OUT/cost.IMAGE.name
    assert digest(image)==read(t.prev.OUT/"native.json")["files"][image.name]
    native={}
    for group,label in cost.NAMES.items():
        native[group]={}
        for arm,title in cost.ARMS.items():
            pair=cost.query(t.BIN,image,csv,label,title,plans[group])
            cost.reconcile(pair,groups[group]["arms"][arm])
            native[group][arm]=pair
    comparison=[]
    for i,c in enumerate(cases):
        order=[]
        for seed in t.SEEDS:
            (a,x),(b,y)=[seen[i,seed,k] for k in t.ARMS]
            assert abs(a-b)==1
            order.append(a<b)
            same=x["submitted"] and x["submitted"]==y["submitted"]
            left,right=runs[a]["turns"],runs[b]["turns"]
            if left or right:assert left[0]["reply"]["requestHash"]==right[0]["reply"]["requestHash"]
            if same:
                same=len(left)==len(right) and all(
                    u["reply"]["requestHash"]==v["reply"]["requestHash"] and u["action"]==v["action"]
                    for u,v in zip(left,right))
            comparison.append(dict(case=i+1,seed=seed,sameEditHistory=bool(same),ok=[x["ok"],y["ok"]]))
        assert set(order)=={True,False}
    return json.loads(json.dumps(dict(groups=groups,sessions=sessions,matched=comparison,receipts=n,
        currency=None,plans=plans,native=native,csv=digest(csv),protocol=digest(t.LOCK),suite=digest(t.SUITE))))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    answer=report(record)
    path=OUT/"scores.json"
    if record and not path.exists():seal(path,answer)
    assert read(path)==answer
    print("PASS",answer["receipts"],[(k,v["deltaDone"]) for k,v in answer["groups"].items()])
