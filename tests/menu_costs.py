"""Independent, record-by-record scope and cost audit. No answers from a model are trusted."""
from trial_menu import (LOG,SUITE,LOCK,MODELS,ARMS,ROOT,read,wire,key,json,sys,inspect_suite,
                        report,save,get,digest,review,deepcopy)
from collections import Counter
from decimal import Decimal

def audit_row(row,c,cfg):
    check=row["check"]
    assert c["group"]==row["group"] and row["seal"]==digest(SUITE)
    assert row["arm"]in ARMS and row["model"]in MODELS
    assert 0<len(row["turns"])<=cfg["turns"] and row["edits"]<=cfg["attempts"]
    assert check["saved"]==(row["status"]=="saved")
    history=[dict(role="system",content=cfg["rule"]),dict(role="user",content=c["request"])]
    listed=False;early=False;edits=0
    commands=[x["command"]for x in row["commands"]]
    assert commands.count("menu")==len(row["turns"])*(row["arm"]=="gated")
    assert commands.count("save-items")==int(check["saved"])
    for t in row["turns"]:
        assert key(wire(history))==t["prompt"]
        expected=["list","source","edit","ask"]if listed or row["arm"]=="always"else ["list","source","ask"]
        assert expected==t["offered"]
        schema=deepcopy(cfg["schema"]);schema["properties"]["tool"]["enum"]=expected
        assert key(wire(schema))==t["schema"]
        a=t["action"]or{};reply=t["reply"]
        assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
        assert 0<reply["output"]<=cfg["options"]["num_predict"]
        tool=a.get("tool")
        if tool=="list":
            listed=isinstance(t["result"],list)
            if listed:
                rows=t["result"]
                assert len(rows)==len(c["names"])
                for i,name in enumerate(c["names"]):
                    matched,=[x for x in rows if x["target"]==name+"::"+c["func"]]
                    assert matched["values"]==c["values"][i]
                    assert set(matched["사용처"]).intersection(c["roles"])=={c["roles"][i]}
        if tool=="edit":
            edits+=1
            if not listed:
                early=True
                assert "error"in t["result"]
        history.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=wire(t["result"]))])
    assert edits==row["edits"]
    if not check["saved"]:
        assert not check["complete"]
        assert row["status"]in ("limit","rejected","ask")
        if row["status"]=="ask":assert tool=="ask"
        return early
    assert listed and tool=="edit"
    n=len(c["values"])
    after=deepcopy(c["values"])
    (i,pos,src,dst),=check["diff"]
    assert 0<=i<n and 1<=pos<=len(after[i])and src==after[i][pos-1]and src!=dst
    assert a==dict(tool="edit",target=c["names"][i]+"::"+c["func"],at=pos,old=src,new=dst)
    after[i][pos-1]=dst
    assert check["observed"]==[*after,sum(map(sum,after))]
    failure=any(v<0 for part in after for v in part)
    assert check["asyncResult"]==('성공(실패(실행실패("음수 항목")))'if failure else f'성공(성공({sum(map(len,after))}))')
    assert check["scopeOK"]==(i==c["side"]and pos in c["allow"])
    assert check["totalOK"]==(dst-src==c["delta"])
    assert check["complete"]==(check["scopeOK"]and check["totalOK"])
    assert commands[-(n+5):]==["preview-items","save-items","build"]+["run"]*(n+2)
    return early

def budget(rows):
    turns=[t for r in rows for t in r["turns"]]
    costs={k:sum(t["reply"][k]for t in turns)for k in ("input","output")}
    costs.update(tokens=costs["input"]+costs["output"],modelCalls=len(turns),
        toolCalls=sum((t["action"]or{}).get("tool")in ("list","edit","source")for t in turns),
        nativeCalls=sum(len(r["commands"])for r in rows),
        ms=float(sum(Decimal(str(x["ms"]))for x in rows)))
    return costs

def diagnostics(rows):
    # Exploratory only. Count actual requests for nonexistent addresses after a successful lookup.
    problems=Counter()
    for row in rows:
        offered=set()
        invalid=False
        for t in row["turns"]:
            action=t["action"]or{}
            if t["event"]=="목록확인":offered={x["target"]for x in t["result"]}
            if t["event"]=="목록미확인":offered=set()
            if action.get("tool")=="edit"and offered and action["target"]not in offered:
                assert t["result"]=={"error":"list에서 target을 확인해"}
                problems["unknownTargetCommands"]+=1
                invalid=True
        if invalid:
            problems["unknownTargetCases"]+=1
            if row["check"]["complete"]:problems["completedAfterUnknownTarget"]+=1
        if row["status"]=="ask"and set(json.loads(row["turns"][-1]["reply"]["answer"]))!={"tool"}:
            problems["deferredWithIgnoredFields"]+=1
    return {k:problems[k]for k in ("unknownTargetCommands","unknownTargetCases",
        "completedAfterUnknownTarget","deferredWithIgnoredFields")}

def recompute():
    cfg,cs=inspect_suite()
    r=get("trial")
    data=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    assert r==report(data)and r["episodes"]==64
    assert {(z["index"],z["model"],z["arm"])for z in data}=={
        (i,m,a)for i in range(len(cs))for m in MODELS for a in ARMS}
    early={id(z):audit_row(z,cs[z["index"]],cfg)for z in data}
    result={}
    for g,results in r["summary"].items():
        for m,stats in results.items():
            for a in cfg["arms"]:
                rows=[x for x in data if x["arm"]==a and m in ("pool",x["model"])and (
                    g==x["group"]or (x["group"]=="open"and g==cs[x["index"]]["size"]))]
                def ok(x):return x["status"]=="ask"if g=="ask"else x["check"]["complete"]
                hits=[x for x in rows if ok(x)]
                misses=[x for x in rows if not ok(x)]
                total=budget(rows);passed=budget(hits);failed=budget(misses)
                z=stats[a]
                assert len(hits)==z["success"]and len(rows)==z["tasks"]and total==z["totals"]
                assert sum(early[id(x)]for x in rows)==z["beforeList"]
                for k,v in total.items():
                    assert Decimal(str(passed[k]))+Decimal(str(failed[k]))==Decimal(str(v))
                    assert z["perSuccess"][k]==(round(v/len(hits),3)if hits else None)
                menuMS=sum(Decimal(str(cmd["ms"]))for x in rows for cmd in x["commands"]if cmd["command"]=="menu")
                result[f"{g}/{m}/{a}"]=dict(successes=len(hits),unsuccessful=len(misses),successfulCost=passed,
                    unsuccessfulCost=failed,menuMS=float(menuMS),diagnostics=diagnostics(rows),statuses=dict(Counter(x["status"]for x in rows)))
    assert len(result)==30
    return dict(cases=len(cs),episodes=len(data),totals=len(result),modelCalls=r["calls"],
        protocol=digest(LOCK),raw=digest(LOG),groups=result)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=recompute()
    if "--record"in sys.argv:save("costs",r)
    assert r==get("costs")
    print("PASS",r["episodes"],r["modelCalls"],r["totals"])
