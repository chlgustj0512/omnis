"""Reconcile every event, number of attempts, proof scope, and tool outcome."""
from trial_choices import *
from decimal import Decimal
from hashlib import sha256
from collections import defaultdict
def lines(p):return [json.loads(b)for b in p.read_bytes().splitlines()]

def audit():
    cfg,cs=inspect_suite()
    rows=lines(LOG);events=lines(STAGES)
    result=read(OUT/"trial.json");assert result==report(rows,cfg,cs)
    items=defaultdict(list)
    notes=[];cursor=iter(events)
    for r in rows:
        i=r["index"];c=cs[i];route=key(r);g=c["group"]
        last=-1;commands=r["commands"]
        def event(phase,k=None):
            nonlocal last
            v=next(cursor)
            assert (v["i"],v["model"],v["arm"],v["stage"],v.get("command"))==(str(i),r["model"],r["arm"],phase,k)
            assert last<=v["ms"]<=r["ms"]
            last=v["ms"]
            return v
        event("start")
        cost=dict(input=0,output=0,requestBytes=0);answer=None
        for j,cmd in enumerate(commands):
            k=cmd["command"]
            start=event("begin",k);end=event("end",k)
            assert end["ms"]-start["ms"]>=cmd["ms"]-.005
            if j==0:assert k=="project-units"
            if r["turns"] and ((j==1 and r["arm"]=="quote-units") or (k=="quantities"and r["arm"]=="select" and j==3)):
                assert r["model"]in MODELS
                t,=r["turns"];reply=t["reply"]
                if r["arm"]=="quote-units":
                    msg=adapter.prior.prompt(c["request"]);schema=cfg["schema"]
                else:
                    msg,schema=adapter.query(c["request"],[dict(words=w)for w in c["labels"]],range(1,5))
                    assert msg[0]["content"].startswith(cfg["selection"])
                    for token in (c["uid"],*c["names"],c["func"],*c["files"]):assert token not in msg[0]["content"]
                assert msg[-1]==dict(role="user",content=c["request"])
                assert t["schema"]==schema and driver.key(wire(msg))==t["prompt"]
                payload=driver.payload(r["model"],t["schema"],msg)
                assert len(payload)==reply["requestBytes"] and sha256(payload).hexdigest()==reply["requestHash"]
                response=event("reply")
                assert response["usage"]==[reply["input"],reply["output"]]and response["replyHash"]==reply["requestHash"]
                cost={k:reply[k]for k in cost};answer=reply["answer"]
        assert event("done")["status"]==r["status"]
        cost.update(tokens=cost["input"]+cost["output"],modelCalls=len(r["turns"]),ms=Decimal(str(r["ms"])),
                    nativeCalls=len(commands),toolCalls=len(r["actions"]))
        check=r["check"];ok=False;hidden=False
        proof=r["analysis"].get("proof")
        if check["saved"]:
            assert [a["command"]for a in commands][-21:]==["save-goals","pack","pack","lock","build"]+["run"]*14+["quantities","project-units"]
            side,pos,new=check["diff"]
            n=c["amount"]
            forms=[[n]*4 for _ in range(2)]
            slots=[(j,s)for j in c["order"]for s in ((1,1,-1)if j==c["equal"]else (1,))]
            term,sign=slots[pos]
            forms[side][term]+=(new-n)*sign
            actual=[]
            for form in forms:
                for x,y in INPUTS:
                    actual.append(sum(a*b for a,b in zip(form,(1,x,y,x*y)))+n*c["shared"]+(7 if c["shape"]=="tier"and x>0 else 0))
            assert actual==check["observed"]
            wanted=[[n]*4 for _ in range(2)]
            if g!="ask":wanted[c["side"]][c["index"]]=c["new"]
            assert check["scopeOK"]==(side==c["side"]and new==c["new"])
            assert check["behaviorOK"]==(forms==wanted)
            ok=(g!="ask"and side==c["side"]and new==c["new"]and forms==wanted)
            hidden=not ok and sum(map(sum,wanted))==sum(map(sum,forms))
            if proof:
                declared=read(BASE/str(i)/"alternatives.json")
                assert proof["session"]==declared["session"]
                assert c["allow"]and term==c["equal"]and proof["status"]=="same-value"
                group,=[p for p in declared["groups"]if p["statementId"]==proof["site"]["statement"]["id"]]
                assert (group["packageId"],group["functionId"])==(proof["packageId"],proof["site"]["functionId"])
                assert set(group["order"])=={p["path"]for p in proof["alternatives"]}
                pick,=[a for a in proof["alternatives"]if a["path"]==group["order"][0]]
                assert pick["position"]==pos+1
                assert proof["before"]==str(2*n)and all(x["after"]==str(n+new)for x in proof["alternatives"])
                assert r["actions"].count("compare")==r["actions"].count("scope")==1
            intent=r["analysis"]["intent"]
            assert intent["rule"]==term+1
            if intent:
                record=intent["dimensions"]
                assert record["basis"]in c["request"]and record["rule"]==term+1
                assert [x["words"]for x in record["axes"]]==c["labels"]
                assert record["dictionary"]==c["files"][f"unit{side}.words"]
                assert record["contract"]==c["files"][f"unit{side}.units"]
                assert record["revision"]!=check["rechecked"]["revision"]
            if r["turns"]:
                answer_data=json.loads(answer)
                if r["arm"]=="quote-units":
                    assert all(x and x in c["request"]for x in answer_data.values())
                    assert record["basis"]in answer_data["basis"]
                else:
                    assert answer_data["choice"]==adapter.LABELS[term]
                    assert record["basis"]in answer_data["evidence"] and answer_data["evidence"]in c["request"]
            expected_power={"원":1}
            for j,a in enumerate(c["labels"]):
                if term&(1<<j):expected_power[a[0]]=-1
            assert check["rechecked"]["powers"]==expected_power
        assert ok==check["complete"]
        if g=="ask":
            ok=not check["saved"]and r["result"].get("reason")==c["question"]
            assert ok==(r["status"]=="ask")
        items[g,route].append((ok,cost))
        notes.append(dict(index=i,group=g,route=route,status=r["status"],reason=r["result"].get("reason"),
                    shape=c["shape"],success=ok,saved=check["saved"],weakTotal=hidden,answer=answer,proved=bool(proof),
                    changed=check.get("diff"),**dict(cost,ms=r["ms"])))
    assert next(cursor,None)is None
    for (g,a),values in items.items():
        stats=result["summary"][g][a]
        hits=sum(ok for ok,_ in values)
        assert (stats["tasks"],stats["success"],stats["rate"])==(len(values),hits,round(hits/len(values),5))
        for field in stats["totals"]:
            good,bad=[sum(c[field]for ok,c in values if ok==flag)for flag in (True,False)]
            assert [good,bad,good+bad]==[Decimal(str(stats[k][field]))for k in ("successCost","failureCost","totals")]
            assert stats["perSuccess"][field]==(round(float(good+bad)/hits,3)if hits else None)
    assert len(items)==(2+2*len(MODELS))*len(GROUPS)
    return dict(rows=notes,groups=len(items),events=len(events),calls=sum(r["modelCalls"]for r in notes),
             policyBytes=sum((BASE/str(i)/"alternatives.json").stat().st_size for i in range(len(cs))),
             scopeCount=sum(len(read(BASE/str(i)/"alternatives.json")["groups"])for i in range(len(cs))))
if __name__=="__main__":
    assert __debug__
    data=audit()
    if "--record"in sys.argv:driver.sealed(OUT/"audit.json",data)
    assert read(OUT/"audit.json")==data
    print("PASS",len(data["rows"]),data["events"],data["calls"])
