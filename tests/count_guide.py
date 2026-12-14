"""Audit the actual inputs, cost, intervention and eligibility of each saved edit."""
from collections import Counter
from hashlib import sha256
from itertools import permutations
from trial_guide import (OUT, LOG, RESPONSES, ROOT, SUITE, ARMS, GROUPS, MODEL, literal, prior, driver,
                         lines, read, digest, report, inspect, schedule, seal)
import sys, json


def tally():
    cfg,projects,cases,overlap=inspect()
    assert overlap==read(OUT/"overlap.json")
    rollup=read(OUT/"accounting.json")
    assert rollup==report()
    assert read(prior.OUT/"verification.json")["summary"]==read(prior.OUT/"accounting.json")["results"]
    assert read(LOG.parent/"started.json")==dict(protocol=digest(LOG.parent/"protocol.json"),suite=digest(SUITE))
    assert read(LOG.parent/"load.json")["model"]==cfg["hash"]
    rows=lines(LOG)
    raw=lines(RESPONSES)
    assert [(r["project"],r["arm"]) for r in rows]==list(schedule(cfg,cases))
    assert len(rows)==len(cases)*len(ARMS)==80
    cursor=0
    totals={}
    events={}
    snapshot={}
    for r in rows:
        i,arm=r["project"],r["arm"]
        case=cases[i]
        result=r["verdict"]
        group=case["group"]
        assert group==r["group"] and case["reason"]==r["reason"]
        assert r["suite"]==digest(SUITE)
        assert len(r["turns"])<=cfg["turns"] and r["turns"]
        request=case["steps"][0]["request"]
        messages=[dict(role="system",content=cfg["prompt"]),dict(role="user",content=request)]
        marker=(i,arm)
        assert marker not in snapshot
        snapshot[marker]=dict(hashes=[],actions=[],affected=[],notes=0,usedName=0,edits=0,extraLists=0,editFieldsInList=0)
        record=snapshot[marker]
        valid=0
        commands=r["commands"]
        tally=Counter(ms=r["stats"]["ms"],native=len(commands),builds=commands.count("build"))
        choices={}
        for j,s in enumerate(r["turns"]):
            trace=raw[cursor]
            cursor+=1
            assert trace["project"]==i and trace["arm"]==arm and trace["turn"]==j
            assert trace["suite"]==digest(SUITE)
            assert trace["messages"]==messages and trace["schema"]==cfg["schema"]
            p=driver.payload(MODEL,cfg["schema"],messages)
            rep=s["reply"]
            assert trace["reply"]==rep and rep["requestHash"]==sha256(p).hexdigest() and rep["requestBytes"]==len(p)
            record["hashes"].append(rep["requestHash"])
            a=literal.ui.base.action(rep["answer"])
            assert s["action"]==a
            name=a["tool"] if a else "invalid"
            valid+=int(a is not None)
            record["actions"].append(name)
            tally.update(dict(modelCalls=1,tools=1,input=rep["input"],output=rep["output"],
                              lookups=int(name in ("list","source")),denied=int(s["event"]=="편집거절")))
            res=s["result"]
            if name=="list":
                supplied=set(json.loads(rep["answer"]))
                record["extraLists"]+=int(bool(supplied-{"tool"}))
                record["editFieldsInList"]+=int(supplied=={"tool","target","old","new","at"})
                choices={}
                if type(res) is dict and "편집후보" in res:
                    assert arm!="direct"
                    assert all(q in request for q in res["요청근거"]) and res["변경"]!=res["보호"]
                    choices={x["target"]:x for x in res["편집후보"]}
                    assert len(choices)==len(res["편집후보"]) and not choices.keys() & set(res["나머지표지"])
                    if "다음선택" in res:
                        assert arm=="repeat" and record["actions"].count("list")>1
                        record["notes"]+=1
                        if j+1<len(r["turns"]):
                            record["affected"].append(j+1)
                elif type(res) is list:
                    assert arm=="direct"
                    choices={x["target"]:x for x in res}
            if name=="edit":
                record["edits"]+=1
                if "::" in a["target"] and arm=="name" and choices:
                    record["usedName"]+=1
                if res.get("status")=="saved":
                    assert j==len(r["turns"])-1
                    change=res["change"]
                    key="s"+str(change["site"])
                    assert key in choices and choices[key]["함수"]==change["alias"]+"::"+change["function"]
                    if a["target"]!=key:
                        assert arm=="name" and a["target"]==choices[key]["함수"]
                        assert sum(v["함수"]==a["target"] for v in choices.values())==1
                    assert (str(a["old"]),str(a["new"]),a["at"])==(change["old"],change["new"],change["position"])
            messages.extend([dict(role="assistant",content=rep["answer"]),dict(role="user",content=literal.ui.wire(res))])
        assert record["edits"]<=cfg["edits"]
        tally["retries"]=max(record["edits"]-1,0)
        assert dict(tally)==r["stats"]
        assert commands.count("save-literals")==int(result["saved"])
        if result["saved"]:
            assert tally["builds"]==2 and record["actions"][-1]=="edit"
            side,idx,new=result["actual"]
            assert result["scope"]==(side==case["side"] and idx in case["allow"])
            assert result["complete"]==(result["scope"] and result["behavior"])
            assert len(result["files"])==5 and len(result["observed"]["samples"])==7
            assert len(result["observed"]["jobs"])==3 and "음수 요청" in result["observed"]["jobs"][0]
            if result["complete"]:
                assert new==case["new"] and idx!=projects[i]["shared"][side]
        if result["asked"]:
            assert record["actions"][-1]=="ask" or r["turns"][-1]["result"].get("question")
        ok=result["asked"] if group=="ask" else result["complete"]
        record.update(success=ok,valid=valid,wrong=result["saved"] and not result["complete"],
                      failed=not ok,status=r["status"])
        tag=group+"/"+arm
        totals.setdefault(tag,Counter()).update(tally)
        measures=events.setdefault(tag,Counter())
        measures.update(dict(total=1,done=int(ok),wrong=int(record["wrong"]),valid=valid,edits=record["edits"],
                             repeated=max(0,record["actions"].count("list")-1),notes=record["notes"],
                             listCalls=record["actions"].count("list"),extraLists=record["extraLists"],
                             editFieldsInList=record["editFieldsInList"],listOnly=int(set(record["actions"])=={"list"}),
                             seen=len(record["affected"]),guideSessions=int(bool(record["affected"])),
                             nameAttempts=record["usedName"],nameSessions=int(bool(record["usedName"])),
                             questions=int(result["asked"]),malformed=len(r["turns"])-valid))
        if not ok:
            measures.update({"failed_"+k:v for k,v in tally.items()})
    assert len(raw)==cursor
    for key,total in totals.items():
        group,arm=key.split("/")
        base=rollup["results"][group][arm]
        event=events[key]
        assert event["done"]==base["completed"] and event["total"]==GROUPS[group]
        assert event["wrong"]==base["wrongSave"] and event["questions"]==base["asks"]
        total["ms"]=round(total["ms"],3)
        event["failed_ms"]=round(event["failed_ms"],3)
        assert dict(total)==base["totals"]
        if event["done"]:
            assert {k:round(n/event["done"],4) for k,n in total.items()}==base["perSuccess"]
        else:
            assert base["perSuccess"] is None
    pairs={}
    kinds={}
    for kind in cfg["kinds"]:
        ids=[i for i,c in enumerate(cases) if c["reason"]==kind]
        orders=[[r["arm"] for r in rows if r["project"]==i] for i in ids]
        assert all(set(col)==set(ARMS) for col in zip(*orders,strict=True))
        assert Counter(z for seq in orders for z in zip(seq,seq[1:]))==Counter(permutations(ARMS,2))
        kinds[kind]={arm:[i+1 for i in ids if snapshot[i,arm]["success"]] for arm in ARMS}
    for i,c in enumerate(cases):
        assert len({snapshot[i,a]["hashes"][0] for a in ARMS})==1
        for a in ("direct","repeat","name"):
            g=pairs.setdefault(c["group"]+"/"+a,dict(gained=[],lost=[],samePayload=[],differentAction=[],sameInputDivergence=[]))
            left,right=snapshot[i,"focus"],snapshot[i,a]
            if left["success"]!=right["success"]:
                g["gained" if right["success"] else "lost"].append(i+1)
            leftSeq=next(row for row in rows if row["project"]==i and row["arm"]=="focus")["turns"]
            rightSeq=next(row for row in rows if row["project"]==i and row["arm"]==a)["turns"]
            for pos,(l,r) in enumerate(zip(leftSeq,rightSeq),1):
                if l["reply"]["requestHash"]!=r["reply"]["requestHash"]:
                    break
                if l["reply"]["answer"]!=r["reply"]["answer"]:
                    g["sameInputDivergence"].append(dict(case=i+1,turn=pos,actionChanged=l["action"]!=r["action"]))
                    break
            if left["hashes"]==right["hashes"]:
                g["samePayload"].append(i+1)
                if left["actions"]!=right["actions"]:
                    g["differentReply"].append(i+1)
    return dict(sessions=len(rows),responses=cursor,groups=events,pairedWithFocus=pairs,successCases=kinds,
                traces=[dict(case=i+1,arm=a,**snapshot[i,a]) for i in range(len(cases)) for a in ARMS])


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    audit=tally()
    path=OUT/"audit.json"
    if "--record" in sys.argv:
        seal(path,audit)
    assert audit==read(path)
    print(audit["sessions"],audit["responses"],audit["successCases"])
