"""Per-task and per-run denominators, not just totals of successful transcripts."""
from collections import Counter
from hashlib import sha256
import json,sys
import trial_separate as t
from trial_separate import GROUPS,ARMS,SEEDS,OUT,base,literal,driver,read,digest,lines


def divide(counter,n):
    return {k:round(v/n,4) for k,v in counter.items()} if n else None


def roll(rows):
    totals,fail=Counter(),Counter()
    for r in rows:
        totals.update(r["stats"])
        if not r["ok"]:
            fail.update(r["stats"])
    done=sum(r["ok"] for r in rows)
    for c in [totals,fail]:
        c["ms"]=round(c["ms"],3)
    return dict(done=done,count=len(rows),rate=done/len(rows),totals=totals,failed=fail,
                perSuccess=divide(totals,done),wrong=sum(r["wrong"] for r in rows),
                questions=sum(r["asked"] for r in rows),listOnly=sum(r["listOnly"] for r in rows))


def count():
    cfg,projects,cases,overlap=t.inspect()
    assert overlap==read(OUT/"overlap.json")
    assert read(t.BASE/"started.json")==dict(protocol=digest(t.LOCK),suite=digest(t.SUITE))
    assert read(t.BASE/"load.json")["model"]==cfg["hash"]
    rows=lines(t.LOG)
    raw=lines(t.RESPONSES)
    assert [(r["seed"],r["project"],r["arm"]) for r in rows]==list(t.schedule(cfg,cases))
    assert len(rows)==80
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
        assert 1<=len(r["turns"])<=cfg["turns"]
        actions=[]
        history=[dict(role="system",content=cfg["prompt"]),dict(role="user",content=c["steps"][0]["request"])]
        detail=Counter(ms=r["stats"]["ms"],native=len(r["commands"]),builds=r["commands"].count("build"))
        more=Counter(requestBytes=0,validCalls=0,badFormat=0,listExtras=0,sources=0)
        candidates={}
        for j,s in enumerate(r["turns"]):
            trace=raw[cursor]
            cursor+=1
            assert (trace["seed"],trace["project"],trace["arm"])==k and trace["suite"]==r["suite"]
            assert trace["turn"]==j and trace["messages"]==history
            schema=cfg["split" if arm=="split" else "schema"]
            assert trace["schema"]==schema
            rep=trace["reply"]
            payload=driver.payload(t.MODEL,schema,history)
            assert rep["requestHash"]==sha256(payload).hexdigest() and rep["requestBytes"]==len(payload)
            a=base.action(rep["answer"])
            if arm=="split" and a and set(json.loads(rep["answer"]))!=set(a):
                a=None
            assert a==s["action"] and (s["event"]=="형식오류")== (a is None)
            assert s["reply"]==(rep if a or arm=="focus" else dict(rep,answer=""))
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
        if v["asked"]:
            assert actions[-1]["tool"]=="ask" or r["turns"][-1]["result"].get("question")
        ok=v["asked"] if c["group"]=="ask" else v["complete"]
        counts[k]=dict(seed=seed,case=i+1,arm=arm,order=n,group=c["group"],reason=c["reason"],
                       ok=ok,wrong=v["saved"] and not v["complete"],asked=v["asked"],stats=detail,
                       actions=actions,listOnly=all(a and a["tool"]=="list" for a in actions),status=r["status"])
    assert len(raw)==cursor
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
    return dict(groups=groups,paired=paired,sessions=list(counts.values()),responses=len(raw),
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
