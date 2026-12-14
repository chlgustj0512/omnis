"""Check original, unmodified request bodies, observed edits, deferrals and costs."""
from trial_clarify import *
import menu_costs as costs
from decimal import Decimal
from collections import Counter

def validate(r,c,cfg):
    assert r["index"]>=0 and r["seal"]==digest(SUITE)
    assert r["group"]==c["group"]and r["arm"]in ARMS and r["model"]in MODELS
    history=[dict(role="system",content=cfg["rule"]),dict(role="user",content=c["request"])]
    listed=False;edits=0;invocations=0
    assert 0<len(r["turns"])<=cfg["turns"]
    for step in r["turns"]:
        assert key(wire(history))==step["prompt"]and step["schema"]==key(wire(cfg["schema"]))
        assert step["offered"]==["list","source","edit","ask"]
        body=dict(model=r["model"],options=cfg["options"],format=cfg["schema"],
                  messages=history,stream=False,keep_alive="5m")
        sent=json.dumps(body,ensure_ascii=False,separators=(",",":")).encode()
        reply=step["reply"];a=step["action"]or{};out=step["result"]
        assert reply["requestHash"]==sha256(sent).hexdigest()and reply["requestBytes"]==len(sent)
        assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
        assert 0<reply["output"]<=cfg["options"]["num_predict"]
        if a.get("tool")=="list":
            listed=type(out)==list
            if listed:
                assert len(out)==len(c["roles"])
                for i,name in enumerate(c["names"]):
                    item,=[x for x in out if x["target"]==name+"::"+c["func"]]
                    assert item["values"]==c["values"][i]
                    assert set(item["사용처"]).intersection(c["roles"])=={c["roles"][i]}
        if a.get("tool")=="edit":
            edits+=1
            if not listed:assert "error"in out
            if listed and r["arm"]=="check":invocations+=1
        history.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=wire(out))])
    assert r["edits"]==edits<=cfg["attempts"]
    commands=[z["command"]for z in r["commands"]]
    assert commands.count("intent")==invocations
    z=r["check"];assert z["saved"]==(r["status"]=="saved")and commands.count("save-items")==int(z["saved"])
    if r["status"]=="ask":
        assert out["status"]=="ask"
        if out.get("origin")=="omnis":
            assert listed and r["arm"]=="check"and a["tool"]=="edit"and out["field"]in guard.QUESTIONS
            assert out["question"]==guard.QUESTIONS[out["field"]]and commands[-1]=="intent"
        else:assert a["tool"]=="ask"
    if not z["saved"]:
        assert r["status"]in ("ask","limit","rejected")and not z["complete"]
        return
    assert listed and a["tool"]=="edit"
    n=len(c["values"]);nums=deepcopy(c["values"])
    (side,k,src,dst),=z["diff"]
    assert 0<=side<n and 1<=k<=len(nums[side])and src==nums[side][k-1]and src!=dst
    assert a==dict(tool="edit",target=c["names"][side]+"::"+c["func"],at=k,old=src,new=dst)
    nums[side][k-1]=dst
    assert z["observed"]==[*nums,sum(map(sum,nums))]
    expected='성공(실패(실행실패("음수 항목")))'if min(map(min,nums))<0 else f'성공(성공({sum(map(len,nums))}))'
    assert z["asyncResult"]==expected
    assert z["scopeOK"]==(side==c["side"]and k in c["allow"])
    assert z["totalOK"]==(dst-src==c["delta"])and z["complete"]==(z["scopeOK"]and z["totalOK"])
    assert commands[-(n+5):]==["preview-items","save-items","build"]+["run"]*(n+2)
    if r["arm"]=="check":assert commands[-(n+6)]=="intent"

def recompute():
    cfg,cs=inspect_suite()
    data=[json.loads(line)for line in LOG.read_bytes().splitlines()]
    trial=get("trial")
    assert trial==report(data)and len(data)==64
    assert {(r["model"],r["arm"],r["index"])for r in data}=={(m,a,i)for m in MODELS for a in ARMS for i in range(len(cs))}
    for r in data:validate(r,cs[r["index"]],cfg)
    groups={}
    for g,results in trial["summary"].items():
        for m,stats in results.items():
            for a in ARMS:
                rows=[r for r in data if r["arm"]==a and m in ("pool",r["model"])and (
                    g==r["group"]or (r["group"]=="open"and g==cs[r["index"]]["size"]))]
                def correct(r):return r["status"]=="ask"if g=="ask"else r["check"]["complete"]
                hits=[r for r in rows if correct(r)];miss=[r for r in rows if not correct(r)]
                z=stats[a]
                total=costs.budget(rows);ok=costs.budget(hits);fail=costs.budget(miss)
                assert len(hits)==z["success"]and len(rows)==z["tasks"]and total==z["totals"]
                for k,v in total.items():
                    assert Decimal(str(ok[k]))+Decimal(str(fail[k]))==Decimal(str(v))
                    assert z["perSuccess"][k]==(round(v/len(hits),3)if hits else None)
                turns=[t for r in rows for t in r["turns"]]
                sent=sum(t["reply"]["requestBytes"]for t in turns)
                asks=[(r["turns"][-1]["result"],cs[r["index"]]["missing"])for r in rows if r["status"]=="ask"]
                assert z["modelHeld"]==sum(t.get("origin")!="omnis"for t,_ in asks)
                assert z["systemHeld"]==sum(t.get("origin")=="omnis"for t,_ in asks)
                assert z["rightField"]==sum(t.get("field")==missing and missing is not None for t,missing in asks)
                diag=costs.diagnostics(rows)
                diag.update(requestBytes=sent,validWrongScope=sum(r["group"]!="ask"and r["check"]["saved"]and not r["check"]["scopeOK"]for r in rows),
                    questions=dict(Counter(t.get("field","model")for t,_ in asks)),
                    intentMS=float(sum(Decimal(str(x["ms"]))for r in rows for x in r["commands"]if x["command"]=="intent")))
                groups[f"{g}/{m}/{a}"]=dict(successes=len(hits),unsuccessful=len(miss),successfulCost=ok,
                    unsuccessfulCost=fail,diagnostics=diag,statuses=dict(Counter(r["status"]for r in rows)),
                    requestBytesPerSuccess=round(sent/len(hits),3)if hits else None)
    assert len(groups)==30
    return dict(cases=len(cs),episodes=len(data),totals=len(groups),modelCalls=trial["calls"],
        protocol=digest(LOCK),raw=digest(LOG),groups=groups)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=recompute()
    if "--record"in sys.argv:save("costs",r)
    assert r==get("costs")
    print("PASS",r["episodes"],r["modelCalls"],r["totals"])
