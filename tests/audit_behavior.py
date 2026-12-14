"""Reconstruct choice, location and cost from the paired trials without modeling intent."""
from trial_behavior import *
from run_behavior import report
from audit_probes import positions,evaluate,Decimal,defaultdict

def recount(cfg,r,c,slots):
    entries,_=slots
    msgs=[dict(role="system",content=cfg["rules"][r["arm"]]),dict(role="user",content=c["request"])]
    events=[];post=None;listed=False;actions=[]
    commands=[x["command"]for x in r["commands"]]
    assert all(x["rc"]==0 for x in r["commands"])
    current=r["arm"]=="current"
    for j,t in enumerate(r["turns"]):
        schema=old.SCHEMA if current else t["schema"]
        raw=json.dumps(dict(model=r["model"],options=cfg["options"],format=schema,messages=msgs,stream=False,keep_alive="5m"),
                       separators=(",",":"),ensure_ascii=False).encode()
        q=t["reply"]
        assert len(raw)==q["requestBytes"]and sha256(raw).hexdigest()==q["requestHash"]
        action=last.ui.base.action(q["answer"])if current else app.parse(q["answer"],schema["properties"]["tool"]["enum"])
        assert action==t["action"]
        a=action or {};tool=a.get("tool")
        if tool:events.append(tool)
        out=t["result"]
        msgs.extend([dict(role="assistant",content=q["answer"]),dict(role="user",content=wire(out))])
        if tool=="list":
            listed=True
            assert len(out)==(6 if current else 2)
            if not current:
                assert {(x["사용처"],x["함수"])for x in out}=={
                    ("앱::"+use,alias+"::"+c["func"])for use,alias in zip(c["roles"],c["names"])}
        if tool=="edit":actions.append(a)
        if type(out)==dict and out.get("status"):
            assert out["status"]==r["status"]and j+1==len(r["turns"])
            if out["status"]=="ask":assert tool=="ask"
            if out["status"]=="saved":
                assert listed and tool=="edit"
                command=a if current else r["resolved"]
                post=[*entries[command["target"],command["at"]],command["new"]]
                assert post[2]==command["old"]
                x=out["change"]
                assert x["alias"]==c["names"][post[0]]and x["function"]==c["func"]
                assert x["new"]==str(post[3])and x["old"]==str(post[2])
    assert r["edits"]==events.count("edit")
    assert r["status"]in ("saved","limit","rejected","ask","unsupported")
    assert events.count("list")==commands.count("literals")
    z=r["check"]
    assert z["saved"]==(r["status"]=="saved")
    valid=False
    if z["saved"]:
        assert z["diff"]==post
        values,scope,valid=evaluate(c,post)
        assert z["scopeOK"]==scope
        assert z["observed"]==[last.observable(c,values,n)for n in probes(c)]
        assert z["asyncResults"]==[last.async_result(c,values,n)for n in (-1,1,c["values"][0][0])]
        assert commands.count("save-literals")==commands.count("build")==1
        assert commands.count("run")==len(probes(c))+3+int(not current)
        if not current:
            assert actions[-1]["choice"].split(" | ")[0]=="앱::"+c["roles"][post[0]]
            assert commands.count("preview-literals")==2
            points={0,1}|{x+d for x in (c["values"][0][0],values[post[0]][0])for d in (-2,-1,0,1)}
            checks={("앱::"+name,x):(last.value(c["values"][side],c["kinds"],x),last.value(values[side],c["kinds"],x))
                    for side,name in enumerate(c["roles"])for x in points}
            for probe in r["probes"]:
                a,b=checks.pop((probe["entry"],int(probe["args"][0])))
                assert probe["before"]==str(a)and probe["after"]==str(b)and probe["pass"]
                assert probe["rule"]==("keep"if a==b else "want")
                if a!=b:assert probe["want"]==str(b)
            assert not checks
    else:assert "save-literals"not in commands
    assert valid==z["complete"]
    if c["group"]=="ask":valid=r["status"]=="ask"
    totals=dict(input=sum(x["reply"]["input"]for x in r["turns"]),output=sum(x["reply"]["output"]for x in r["turns"]),
                modelCalls=len(r["turns"]),toolCalls=len(events)-events.count("ask"),nativeCalls=len(commands),
                ms=Decimal(str(r["ms"])))
    totals["tokens"]=totals["input"]+totals["output"]
    return valid,totals,dict(listed=listed,earlyAsk=not listed and r["status"]=="ask",
        scopeError=z["saved"]and not z["scopeOK"],fixed=len(actions)>1 and valid and z["saved"],
        unsupported=r["status"]=="unsupported",checks=len(r.get("probes",[])))

def calculate():
    cfg,cs=inspect_suite()
    slots=[positions(c,BASE/str(i))for i,c in enumerate(cs)]
    data=get("trial");lines=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    assert data==report(lines)
    assert digest(LOG)==data["raw"]and data["episodes"]==len(lines)==52
    grouped=defaultdict(list);details=[];pairs=defaultdict(dict)
    for r in lines:
        i=r["index"];c=cs[i];name=r["model"]
        ok,cost,detail=recount(cfg,r,c,slots[i])
        details.append(dict(model=name,case=i+1,arm=r["arm"],group=c["group"],ok=ok,**detail))
        pairs[name,i][r["arm"]]=ok
        for m in ("pool",name):grouped[c["group"],m,r["arm"]].append((ok,cost,detail))
    sums={}
    for (g,m,a),rows in grouped.items():
        s=data["summary"][g][m][a]
        count=sum(v for v,_,_ in rows)
        assert (count,len(rows))==(s["success"],s["tasks"])
        for key in s["totals"]:
            totals=[sum(x[key]for yes,x,_ in rows if yes==match)for match in (True,False)]
            assert totals==[Decimal(str(s[t][key]))for t in ("successCost","failureCost")]
            assert sum(totals)==Decimal(str(s["totals"][key]))
            assert (round(float(sum(totals))/count,3)if count else None)==s["perSuccess"][key]
        sums["/".join((g,m,a))]={k:sum(d[k]for _,_,d in rows)for k in rows[0][2]}
    assert len(sums)==18 and len(pairs)==26 and all(set(y)==set(ARMS)for y in pairs.values())
    assert sum(r["totals"]["modelCalls"]for z in data["summary"].values()for r in z["pool"].values())==data["calls"]
    return dict(raw=digest(LOG),totals=sums,rows=details,pairs=[dict(model=m,case=i+1,group=cs[i]["group"],**out)
                   for (m,i),out in sorted(pairs.items())])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    a=calculate()
    if "--record"in sys.argv:save("audit",a)
    assert a==get("audit")
    print("PASS",len(a["totals"]),len(a["rows"]),len(a["pairs"]))
