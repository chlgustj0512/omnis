"""Independent bottom-up reconciliation of each raw attempt and its denominators."""
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from dataclasses import asdict
from trial_rebind import *

def verify_trial(r,c,folder,cfg):
    a=r["check"]
    correct=False
    if a["saved"]:
        assert r["status"]=="saved"
        side,i,before,after=a["diff"]
        x=r["result"]["change"]
        assert x["alias"]==c["names"][side]and x["packageId"]==read(folder/f"unit{side+1}.ons")["packageId"]
        address=layout(c,c["values"][side])[1]
        n,offset=address[x["statement"]["path"]][x["position"]-1]
        assert i==n and str(before+offset)==x["old"]and str(after+offset)==x["new"]
        assert before==c["values"][side][i]and before!=after
        actual=deepcopy(c["values"]);actual[side][i]=after
        assert a["observed"]==[expected(c,actual,t)for t in a["points"]]
        assert a["points"]==points(c,actual[side][:2])
        jobs=[-1,1,*(c["values"][0][:2]if c["shape"]=="bands"else(3,14))]
        assert a["asyncResults"]==[task(c,actual,t)for t in jobs]
        assert side not in c["protect"]
        correct=side==c["side"]and i in c["allow"]and after==c["new"]
        if correct:
            for j in c["allow"]:
                permitted=old.allowed(c,j)
                assert [expected(c,permitted,t)for t in a["points"]]==a["observed"]
        cuts=set(c["values"][0][:2]+actual[side][:2])if c["shape"]=="bands"else set()
        remaining={(j,t)for t in {0,1}|{k+d for k in cuts for d in (-2,-1,0,1)}for j in (0,1)}
        for probe in r["result"]["probes"]:
            j=c["roles"].index(probe["entry"].split("::")[-1])
            t=int(probe["args"][0]);remaining.remove((j,t))
            start=expected(c,c["values"],t)[j]
            end=expected(c,actual,t)[j]
            assert probe["pass"]and int(probe["before"])==start and int(probe["after"])==end
            assert probe["rule"]==("keep"if start==end else "want")
        assert not remaining
    assert a["complete"]==correct
    if c["group"]=="ask":
        correct=not a["saved"]and r["status"]=="ask"and bool(r["result"].get("question"))
    commands=[cmd["command"]for cmd in r["commands"]]
    ops=r["actions"]
    assert commands.count("save-literals")==ops.count("copy")==int(a["saved"])
    assert commands.count("literals")==ops.count("list")
    if a["saved"]:
        assert commands.count("build")==2 and commands.count("preview-literals")==2
    turns=r["turns"]
    if turns:
        src,lock,libs,_=ui.project(folder)
        viewer=ui.Plain(src,lock,libs)
        viewer.list_rows()
        info=ui.editor.read_request(c["request"],ui.editor.beh.inventory(viewer))
        assert info.kind is None
        msgs=[dict(role="system",content=cfg["rule"]),dict(role="user",content=c["request"]),dict(role="user",content=wire(asdict(info)))]
        for j,t in enumerate(turns):
            assert t["prompt"]==ui.base.key(wire(msgs))
            data=wire(dict(model=r["model"],options=cfg["options"],format=t["schema"],messages=msgs,stream=False,keep_alive="5m")).encode()
            assert t["reply"]["requestBytes"]==len(data) and t["reply"]["requestHash"]==sha256(data).hexdigest()
            if j+1<len(turns):
                msgs.extend([dict(role="assistant",content=t["reply"]["answer"]),dict(role="user",content=wire(t["result"]))])
    cost=dict(input=sum(t["reply"]["input"]for t in turns),output=sum(t["reply"]["output"]for t in turns),
              modelCalls=len(turns),nativeCalls=len(commands),toolCalls=len(ops),
              requestBytes=sum(t["reply"]["requestBytes"]for t in turns),ms=Decimal(str(r["ms"])))
    cost["tokens"]=cost["input"]+cost["output"]
    return correct,cost
def calculate():
    cfg,cs=inspect_suite()
    rows=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    totals=get("trial");assert totals==report(rows)
    groups=defaultdict(list);pairs=defaultdict(dict)
    probes=0
    for row in rows:
        i=row["index"]
        good,cost=verify_trial(row,cs[i],BASE/str(i),cfg)
        probes+=len(row["result"].get("probes",[]))
        for m in ("pool",row["model"]):groups[row["group"],m,row["arm"]].append((good,cost))
        pairs[i,row["model"]][row["arm"]]=good
    for (g,m,k),selected in groups.items():
        stat=totals["summary"][g][m][k];hits=sum(ok for ok,_ in selected)
        assert (len(selected),hits)==(stat["tasks"],stat["success"])
        for item in stat["totals"]:
            good,bad=[sum(v[item]for passed,v in selected if passed==flag)for flag in (True,False)]
            assert [good,bad,good+bad]==[Decimal(str(stat[f][item]))for f in ("successCost","failureCost","totals")]
            assert stat["perSuccess"][item]==(round(float(good+bad)/hits,3)if hits else None)
    assert len(pairs)==34 and len(groups)==18
    return dict(groups=len(groups),probes=probes,raw=digest(LOG),tableBytes=sum(p["tableBytes"]for p in cs),
                projectMs=round(sum(p["creationMs"]for p in cs),3),
                pairs=[dict(index=i,group=cs[i]["group"],model=m,**v)for (i,m),v in sorted(pairs.items())])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    answer=calculate()
    if "--record"in sys.argv:save("audit",answer)
    assert get("audit")==answer
    print("PASS",len(answer["pairs"]),answer["probes"])
