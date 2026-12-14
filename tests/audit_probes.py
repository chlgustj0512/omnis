"""Reconstruct each user-visible decision and cost from the sealed raw log."""
from trial_probes import *
from check_probes import catalog,lit
from collections import defaultdict

EXAMPLES="실행 예 (함수, 입력, 변경 전, 변경 후)"
def positions(c,folder):
    entries={};pick={}
    rows=catalog(lit.flags(folder))["rows"]
    for r in rows:
        side=c["names"].index(r["alias"])
        assert r["function"]==c["func"]
        assert {v["name"]for v in r["consumers"]}.intersection(c["roles"])=={c["roles"][side]}
        start=0 if r["statement"]["kind"]=="if"else 1 if r["ancestors"][0]["kind"]=="then"else 3
        for j,oldval in enumerate(r["values"]):
            val=c["values"][side][start+j]
            assert int(oldval)==val
            entry=(f's{r["site"]}',j+1)
            entries[entry]=[side,start+j,val]
            pick[len(pick)+1]=entry
    assert len(entries)==10
    return entries,pick
def evaluate(c,post):
    side,slot,oldval,new=post
    assert oldval==c["values"][side][slot] and oldval!=new
    values=deepcopy(c["values"]);values[side][slot]=new
    scope=side==c["side"]and slot in c["allow"]
    return values,scope,scope and new==c["new"]
def recount(cfg,r,c,slots):
    entries,pick=slots
    msgs=[dict(role="system",content=cfg["rules"][r["arm"]]),dict(role="user",content=c["request"])]
    count=shown=0
    proposed=[];post=None;listed=False;viewed=False
    commands=[x["command"]for x in r["commands"]]
    assert all(x["rc"]==0 for x in r["commands"])
    events=[]
    for j,t in enumerate(r["turns"]):
        current=r["arm"]=="current"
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
            assert len(out)==6
            listed=True
            if not current:
                for k,(target,at)in pick.items():
                    label=out[int(target[1:])-1]
                    side,i,n=entries[target,at]
                    assert f"[{k}]{n}"in label["식"] and c["roles"][side]in label["사용처"]
        if tool=="edit":
            count+=1;post=None
            if not current and "제안"in out:
                assert listed and out["번호"]==a["slot"]
                post=[*entries[pick[a["slot"]]],a["new"]]
                assert out["기존"]==post[2] and out["변경"]==post[3]
                values,scope,correct=evaluate(c,post)
                proposed.append(dict(turn=j+1,correct=correct,change=post))
                assert (EXAMPLES in out)==(r["arm"]=="run")
                if EXAMPLES in out:
                    shown+=1
                    viewed|=j+1<len(r["turns"])
                    points={c["values"][0][0]}
                    if post[1]==0:points.add(post[3])
                    points={n+d for n in points for d in (-1,0,1)}
                    # Independently predict every printed before and after,
                    # including inputs outside the oracle's own probe set.
                    expected={("앱::"+name,n,str(last.value(c["values"][side],c["kinds"],n)),
                                str(last.value(values[side],c["kinds"],n)))
                              for n in points for side,name in enumerate(c["roles"])}
                    assert set(map(tuple,out[EXAMPLES]))==expected and len(out[EXAMPLES])==len(expected)
        if type(out)==dict and out.get("status"):
            assert out["status"]==r["status"]and j+1==len(r["turns"])
            if out["status"]=="ask":assert tool=="ask"
            if out["status"]=="saved":
                assert listed
                if current:
                    assert tool=="edit"
                    post=[*entries[a["target"],a["at"]],a["new"]]
                    assert post[2]==a["old"]
                else:
                    assert tool=="confirm" and post
                    assert [*entries[r["resolved"]["target"],r["resolved"]["at"]],r["resolved"]["new"]]==post
                x=out["change"]
                assert x["alias"]==c["names"][post[0]]and x["function"]==c["func"]
                assert x["new"]==str(post[3])and x["old"]==str(post[2])
    assert r["edits"]==count==events.count("edit")
    assert r["status"]in ("saved","limit","rejected","ask")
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
        assert commands.count("run")==len(probes(c))+3
    else:assert "save-literals"not in commands
    assert valid==z["complete"]
    if c["group"]=="ask":valid=r["status"]=="ask"
    totals=dict(input=sum(x["reply"]["input"]for x in r["turns"]),output=sum(x["reply"]["output"]for x in r["turns"]),
                modelCalls=len(r["turns"]),toolCalls=len(events)-events.count("ask"),nativeCalls=len(commands),
                ms=Decimal(str(r["ms"])))
    totals["tokens"]=totals["input"]+totals["output"]
    return valid,totals,dict(proposals=proposed,examples=shown,viewed=viewed,listed=listed,
        earlyAsk=not listed and r["status"]=="ask",confirmed="confirm"in events,scopeError=z["saved"]and not z["scopeOK"],
        fixed=bool(proposed and not proposed[0]["correct"]and z["complete"]),
        spoiled=bool(proposed and proposed[0]["correct"]and not z["complete"]))
def calculate():
    cfg,cs=inspect_suite()
    slots=[positions(c,BASE/str(i))for i,c in enumerate(cs)]
    data=get("trial");lines=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    assert digest(LOG)==data["raw"]and data["episodes"]==len(lines)==60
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
        sums["/".join((g,m,a))]={k:sum(d[k]for _,_,d in rows)for k in rows[0][2] if k!="proposals"}
    assert len(sums)==27 and len(pairs)==20 and all(set(y)==set(ARMS)for y in pairs.values())
    assert sum(r["totals"]["modelCalls"]for z in data["summary"].values()for r in z["pool"].values())==data["calls"]
    return dict(raw=digest(LOG),totals=sums,rows=details,pairs=[dict(model=m,case=i+1,group=cs[i]["group"],**out)
                   for (m,i),out in sorted(pairs.items())])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    a=calculate()
    if "--record"in sys.argv:save("audit",a)
    assert a==get("audit")
    print("PASS",len(a["totals"]),len(a["rows"]),len(a["pairs"]))
