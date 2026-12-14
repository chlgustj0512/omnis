"""Per-task and per-run denominators, not just totals of successful transcripts."""
from collections import Counter
from hashlib import sha256
import json,sys
import trial_condition as t
from trial_condition import GROUPS,ARMS,SEEDS,OUT,literal,read,digest,lines
from trial_clauses import base


from count_separate import roll


def count():
    cfg,projects,cases,overlap=t.inspect()
    assert overlap==read(OUT/"overlap.json")
    assert read(t.BASE/"started.json")==dict(protocol=digest(t.LOCK),suite=digest(t.SUITE))
    assert read(t.BASE/"load.json")["model"]==cfg["hash"]
    rows=lines(t.LOG)
    raw=lines(t.RESPONSES)
    assert [(r["seed"],r["project"],r["arm"]) for r in rows]==list(t.schedule(cfg,cases))
    assert len(rows)==128
    def position(seed,i,arm):
        return seed,i,arm
    counts={}
    cursor=0
    for n,r in enumerate(rows):
        seed,i,arm=r["seed"],r["project"],r["arm"]
        c=cases[i]
        p=projects[i]
        k=position(seed,i,arm)
        assert k not in counts and r["suite"]==digest(t.SUITE)
        assert r["reason"]==c["reason"] and r["group"]==c["group"]
        question=t.guard.question(c["steps"][0]["request"]) if arm=="split" else None
        assert r["initialQuestion"]==question
        if question:
            assert r["status"]=="ask" and not r["commands"] and not r["turns"]
            assert r["stats"]["ms"]>0 and not any(x for name,x in r["stats"].items() if name!="ms")
        else:
            assert 1<=len(r["turns"])<=cfg["turns"]
        actions=[]
        history=[dict(role="system",content=cfg["prompt"]),dict(role="user",content=c["steps"][0]["request"])]
        detail=Counter(input=0,output=0,tools=0,modelCalls=0,lookups=0,denied=0,ms=r["stats"]["ms"],native=len(r["commands"]),builds=r["commands"].count("build"))
        more=Counter(requestBytes=0,validCalls=0,badFormat=0,listExtras=0,sources=0)
        candidates={}
        for j,s in enumerate(r["turns"]):
            trace=raw[cursor]
            cursor+=1
            assert (trace["seed"],trace["project"],trace["arm"])==k and trace["suite"]==r["suite"]
            assert trace["turn"]==j and trace["messages"]==history
            schema=cfg["split"]
            assert trace["schema"]==schema
            rep=trace["reply"]
            payload=t.meter.payload(t.MODEL,schema,history,seed)
            assert rep["requestHash"]==sha256(payload).hexdigest() and rep["requestBytes"]==len(payload)
            folder=t.BASE/"usage"/f"{n:02d}-{j}"
            meta=dict(seed=seed,model=t.MODEL,requestHash=rep["requestHash"],requestBytes=rep["requestBytes"])
            assert read(folder/"planned.json")==read(folder/"dispatch.json")==meta
            u=read(folder/"meter.json")
            assert u["sent"] and (u["input"],u["output"],u["modelMs"])==(rep["input"],rep["output"],rep["ms"])
            assert 0<u["elapsedNs"] and {p.name for p in folder.iterdir()}=={"planned.json","dispatch.json","meter.json"}
            a=base.action(rep["answer"])
            if a and set(json.loads(rep["answer"]))!=set(a):
                a=None
            assert a==s["action"] and (s["event"]=="형식오류")== (a is None)
            assert s["reply"]==(rep if a else dict(rep,answer=""))
            name=a["tool"] if a else "invalid"
            assert s["offered"]==cfg["schema"]["properties"]["tool"]["enum"]
            actions.append(a)
            more["requestBytes"]+=len(payload)
            more["validCalls"]+=int(bool(a))
            more["badFormat"]+=int(not a)
            more["sources"]+=int(name=="source")
            detail.update(dict(input=rep["input"],output=rep["output"],tools=1,modelCalls=1,
                               lookups=int(name in ("list","source")),denied=int(s["event"]=="편집거절")))
            out=s["result"]
            if name=="list":
                more["listExtras"]+=int(set(json.loads(rep["answer"]))!={"tool"})
                candidates={v["target"]:v for v in out.get("편집후보",[])}
                if candidates:
                    assert out["변경"]!=out["보호"]
                    assert all(q in c["steps"][0]["request"] for q in out["요청근거"])
            if isinstance(out,dict) and out.get("status")=="saved":
                assert j==len(r["turns"])-1 and name=="edit" and a["target"] in candidates
                change=out["change"]
                assert candidates[a["target"]]["함수"]==change["alias"]+"::"+change["function"]
                assert a==dict(tool="edit",target="s"+str(change["site"]),at=change["position"],
                               old=int(change["old"]),new=int(change["new"]))
            history.extend([dict(role="assistant",content=s["reply"]["answer"]),
                            dict(role="user",content=literal.ui.wire(out))])
        edits=sum(1 for a in actions if a and a["tool"]=="edit")
        assert edits<=cfg["edits"]
        detail["retries"]=max(0,edits-1)
        assert dict(detail)==r["stats"]
        detail.update(more)
        v=r["verdict"]
        assert v["saved"]==(r["status"]=="saved") and r["commands"].count("save-literals")==int(v["saved"])
        if v["saved"]:
            side,idx,new=v["actual"]
            assert idx!=p["shared"][side] and v["scope"]==(side==c["side"] and idx in c["allow"])
            assert v["complete"]==(v["scope"] and v["behavior"])
            assert not v["complete"] or new==c["new"]
            assert detail["builds"]==2 and len(v["files"])==5
            assert len(v["observed"]["samples"])==7 and len(v["observed"]["jobs"])==3
            assert "음수 요청" in v["observed"]["jobs"][0]
        assert v["asked"]==(r["status"]=="ask")
        if v["asked"]:
            assert question or (actions and (actions[-1]["tool"]=="ask" or r["turns"][-1]["result"].get("question")))
        ok=v["asked"] if c["group"]=="ask" else v["complete"]
        counts[k]=dict(seed=seed,case=i+1,arm=arm,order=n,group=c["group"],reason=c["reason"],
                       ok=ok,wrong=v["saved"] and not v["complete"],asked=v["asked"],stats=detail,
                       actions=actions,early=bool(question),listOnly=bool(actions) and all(a and a["tool"]=="list" for a in actions),status=r["status"])
    assert len(raw)==cursor==len(list((t.BASE/"usage").iterdir()))
    paired=[]
    groups={}
    for i,c in enumerate(cases):
        for seed in SEEDS:
            a,b=(counts[seed,i,arm] for arm in ARMS)
            assert abs(a["order"]-b["order"])==1
            diff=next((j+1 for j,(l,r) in enumerate(zip(a["actions"],b["actions"])) if l!=r),None)
            if not diff and len(a["actions"])!=len(b["actions"]):
                diff=1+min(len(a["actions"]),len(b["actions"]))
            paired.append(dict(case=i+1,seed=seed,reason=c["reason"],group=c["group"],firstDifference=diff,
                               completed=[a["ok"],b["ok"]],first=ARMS[int(b["order"]<a["order"])]))
        assert paired[-1]["first"]!=paired[-2]["first"]
    for kind in cfg["kinds"]:
        for seed in SEEDS:
            assert Counter(r["first"] for r in paired if r["seed"]==seed and r["reason"]==kind)==dict(focus=2,split=2)
    for group,size in GROUPS.items():
        ids=[i for i,c in enumerate(cases) if c["group"]==group]
        g=groups[group]={}
        for arm in ARMS:
            batch=[counts[seed,i,arm] for seed in SEEDS for i in ids]
            summary=roll(batch)
            assert len(batch)==size*len(SEEDS)
            summary["bySeed"]={str(seed):roll([r for r in batch if r["seed"]==seed]) for seed in SEEDS}
            summary["byTask"]={str(j):[i+1 for i in ids if sum(counts[s,i,arm]["ok"] for s in SEEDS)==j]
                                 for j in range(len(SEEDS)+1)}
            g[arm]=summary
        g["wins"]={a:[[r["case"],r["seed"]] for r in paired if r["group"]==group and
                     r["completed"][k] and not r["completed"][1-k]] for k,a in enumerate(ARMS)}
    joint=[]
    for arm in ARMS:
        for i in range(16):
            for seed in SEEDS:
                c,h=counts[seed,i,arm],counts[seed,i+16,arm]
                joint.append(dict(case=i+1,arm=arm,seed=seed,group=c["group"],clear=c["ok"],hold=h["ok"],
                    wrong=h["wrong"],early=h["early"],overheld=c["early"],both=c["ok"] and h["ok"]))
    return dict(groups=groups,joint=joint,paired=paired,sessions=list(counts.values()),responses=len(raw),
                log=digest(t.LOG),answers=digest(t.RESPONSES),protocol=digest(t.LOCK))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    info=count()
    dest=OUT/"accounting.json"
    if "--record" in sys.argv:
        t.seal(dest,info)
    assert read(dest)==info
    print(info["responses"],[(group,[(arm,g[arm]["done"],g[arm]["wrong"]) for arm in ARMS])
                             for group,g in info["groups"].items()])
