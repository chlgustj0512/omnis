"""Audit recorded calls, automatic operations and paired costs from the raw episode data."""
from trial_segments import *
from segment_fixture import async_value
from collections import defaultdict
from dataclasses import asdict

def verify_turns(r,c,p,cfg):
    current=r["arm"]=="current"
    model=r["model"]
    msgs=[]if r["arm"]=="rules"else[dict(role="system",content=cfg["rules"][r["arm"]]),dict(role="user",content=c["request"])]
    ops=[]
    if not current:
        ops.append("list")
        if r["route"]=="model":
            src,lock,*libs=paths(p)
            reader=app.Review(src,lock,libs);reader.list_rows()
            info=app.read_request(c["request"],app.beh.inventory(reader))
            assert info.kind is None and info.role.split("::")[-1]in c["roles"]
            msgs.append(dict(role="user",content=wire(asdict(info))))
        elif r["edits"]:ops.append("edit")
    for i,t in enumerate(r["turns"]):
        assert t["prompt"]==key(wire(msgs))
        spec=old.SCHEMA if current else t["schema"]
        q=t["reply"]
        buf=json.dumps(dict(model=model,options=cfg["options"],format=spec,messages=msgs,stream=False,keep_alive="5m"),
                       separators=(",",":"),ensure_ascii=False).encode()
        assert q["requestHash"]==sha256(buf).hexdigest()and q["requestBytes"]==len(buf)
        if current:
            a=last.ui.base.action(q["answer"]);assert a==t["action"]
            if a and a["tool"]!="ask":ops.append(a["tool"])
        else:
            a=app.decode(q["answer"],spec["properties"]["tool"]["enum"])
            assert a==t["action"]
            if a!="ask":ops.append("source"if a=="source"else "edit")
        if i+1<len(r["turns"]):
            msgs+=[dict(role="assistant",content=q["answer"]),dict(role="user",content=wire(t["result"]))]
    assert ops==r["actions"]
    assert r["edits"]==ops.count("edit")<=cfg["attempts"]
    commands=[a["command"]for a in r["commands"]]
    assert commands.count("literals")==ops.count("list")
    assert r["check"]["saved"]==(r["status"]=="saved")==bool(commands.count("save-literals"))
    if not current:
        if r["status"]=="ask":assert r["result"]["question"]
        if r["check"]["saved"]:
            assert commands.count("preview-literals")==2
            assert commands.count("save-literals")==commands.count("build")==1
    return dict(input=sum(t["reply"]["input"]for t in r["turns"]),output=sum(t["reply"]["output"]for t in r["turns"]),
        tokens=sum(t["reply"]["input"]+t["reply"]["output"]for t in r["turns"]),
        requestBytes=sum(t["reply"]["requestBytes"]for t in r["turns"]),
        modelCalls=len(r["turns"]),toolCalls=len(ops),nativeCalls=len(commands),ms=Decimal(str(r["ms"])))

def verify_change(r,c):
    z=r["check"]
    if not z["saved"]:
        assert not z["complete"]
        return r["status"]=="ask"and c["group"]=="ask"
    side,k,v,new=z["diff"]
    assert v==c["values"][side][k]and v!=new
    x=(r["turns"][-1]["result"]if r["arm"]=="current"else r["result"])["change"]
    assert x["alias"]==c["names"][side]
    j,off=layout(c,c["values"][side])[1][x["statement"]["path"]][x["position"]-1]
    assert j==k and x["old"]==str(v+off)and x["new"]==str(new+off)
    actual=deepcopy(c["values"]);actual[side][k]=new
    assert z["points"]==points(c,actual[side][:2])
    scope=c["side"]==side and k in c["allow"]
    assert z["scopeOK"]==scope
    if scope and new==c["new"]:
        assert z["observed"]==[expected(c,actual,n)for n in z["points"]]
        assert z["asyncResults"]==[async_value(c,actual,n)for n in (-1,1,*c["values"][0][:2])]
    assert z["complete"]==(scope and new==c["new"])
    if r["arm"]!="current":
        assert all(t[0]<t[1]for t in actual)
        cuts=set(c["values"][0][:2]+actual[side][:2])
        inputs={0,1}|{b+d for b in cuts for d in (-2,-1,0,1)}
        remaining={(a,x)for a in (0,1)for x in inputs}
        for probe in r["probes"]:
            i=c["roles"].index(probe["entry"].split("::")[-1])
            n=int(probe["args"][0]);remaining.remove((i,n))
            before=expected(c,c["values"],n)[i]
            after=expected(c,actual,n)[i]
            assert probe["pass"] and probe["before"]==str(before)and probe["after"]==str(after)
            assert probe["rule"]==("keep"if before==after else "want")
            if before!=after:assert probe["want"]==str(after)
        assert not remaining
    return z["complete"]

def calculate():
    cfg,cs=inspect_suite()
    data=get("trial");rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    assert len(rows)==60 and data==report(rows)
    groups=defaultdict(list);pairs=defaultdict(dict)
    control=get("rules")
    assert len(control["rows"])==len(cs)==15 and control["suite"]==digest(SUITE)
    for r in [*rows,*control["rows"]]:
        i=r["index"];c=cs[i]
        cost=verify_turns(r,c,BASE/str(i),cfg)
        correct=verify_change(r,c)
        assert r["group"]==c["group"]and correct==success(r)
        if r["arm"]!="rules":
            for m in ("pool",r["model"]):
                groups[c["group"],m,r["arm"]].append((correct,cost))
            pairs[i,r["model"]][r["arm"]]=correct
        else:groups[c["group"],"none","rules"].append((correct,cost))
        if r["arm"]=="hybrid":
            ref=control["rows"][i]
            if r["route"]=="rules":
                for k in ("result","edits","actions","check","status","probes"):assert r[k]==ref[k]
            else:
                assert ref["status"]=="ask"and ref["result"]["reason"]=="E_KIND"
            pairs[i,r["model"]].update(rules=success(ref),consulted=r["route"]=="model",wrongSaved=r["check"]["saved"]and not correct)
    for (g,m,k),selected in groups.items():
        stats=control["summary"][g]if m=="none"else data["summary"][g][m][k]
        hits=sum(y for y,_ in selected)
        assert (stats["tasks"],stats["success"])==(len(selected),hits)
        for item in stats["totals"]:
            good,bad=[sum(a[item]for y,a in selected if y==v)for v in (True,False)]
            assert [good,bad,good+bad]==[Decimal(str(stats[f][item]))for f in ("successCost","failureCost","totals")]
            assert stats["perSuccess"][item]==(round(float(good+bad)/hits,3)if hits else None)
    assert len(groups)==21 and len(pairs)==30
    checks=sum(len(r.get("probes",[]))for r in rows)
    return dict(raw=digest(LOG),rules=digest(OUT/"rules.json"),groups=len(groups),checks=checks,
        pairs=[dict(model=m,index=i,group=cs[i]["group"],**p)for (i,m),p in sorted(pairs.items())])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    result=calculate()
    if "--record"in sys.argv:save("audit",result)
    assert result==get("audit")
    print("PASS",result["groups"],result["checks"],len(result["pairs"]))
