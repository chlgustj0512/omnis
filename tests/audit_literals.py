"""Cross-check source intent, selection, cost and paired outcomes without using the runner's grade."""
from trial_literals import *
from collections import defaultdict
def question(row):return row["group"]=="ask"
def recount(r,c,cfg):
    history=[dict(role="system",content=cfg["rule"]),dict(role="user",content=c["request"])]
    actions=[];targets={};post=None
    assert r["seal"]==digest(SUITE)and len(r["turns"])in range(1,cfg["turns"]+1)
    for i,t in enumerate(r["turns"]):
        reply=t["reply"];out=t["result"];a=t["action"]or{}
        sent=json.dumps(dict(model=r["model"],options=cfg["options"],format=cfg["schema"],messages=history,
                        stream=False,keep_alive="5m"),ensure_ascii=False,separators=(",",":")).encode()
        assert reply["requestBytes"]==len(sent)and sha256(sent).hexdigest()==reply["requestHash"]
        if a:actions.append(a["tool"])
        history.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=wire(out))])
        if a.get("tool")=="list":
            targets={v["target"]:v for v in out}
            assert len(targets)==6
            for side,name in enumerate(c["names"]):
                by_role={v["위치"]:v for v in out if v["함수"]==name+"::"+c["func"]}
                nums=c["values"][side]
                assert by_role["if"]["values"]==nums[:1]and by_role["if/then/return"]["values"]==nums[1:3]
                assert by_role["if/else/return"]["values"]==nums[3:]
                assert all(c["roles"][side]in v["사용처"]and c["roles"][1-side]not in v["사용처"]for v in by_role.values())
        if isinstance(out,dict)and out.get("status"):
            assert r["status"]==out["status"]and i==len(r["turns"])-1
            if r["status"]=="ask":assert a=={"tool":"ask"}
            else:
                assert r["status"]=="saved"and a["tool"]=="edit"
                item=targets[a["target"]];x=out["change"]
                assert item["values"][a["at"]-1]==a["old"]!=a["new"]
                side=c["names"].index(item["함수"].split("::")[0])
                slot={"if":-1,"if/then/return":0,"if/else/return":2}[item["위치"]]+a["at"]
                assert item["함수"]==x["alias"]+"::"+x["function"]
                assert x["position"]==a["at"]and x["old"]==str(a["old"])and x["new"]==str(a["new"])
                # Derive the intended slot independently of the terminal receipt.
                post=[side,slot,a["old"],a["new"]]
    assert r["edits"]==actions.count("edit")<=cfg["attempts"]
    assert r["check"]["saved"]==(post is not None)
    order=[v["command"]for v in r["commands"]]
    assert all(t["rc"]==0 for t in r["commands"])and order.count("literals")==actions.count("list")
    assert r["ms"]>=sum(x["reply"]["ms"]for x in r["turns"])-.1
    valid=False
    if post is not None:
        z=r["check"]
        assert z["diff"]==post
        scope=post[0]==c["side"]and post[1]in c["allow"]
        valid=scope and post[3]==c["new"]
        assert z["scopeOK"]==scope and z["complete"]==valid
        assert len(z["observed"])==len(probes(c))
        for n,pair in zip(probes(c),z["observed"]):
            # Modules are twins, so the untouched value must also be the old value on the edited side.
            assert pair[1-post[0]]==value(c["values"][1-post[0]],c["kinds"],n)
        assert "음수 요청"in z["asyncResults"][0]and len(z["asyncResults"])==3
    else:assert not r["check"]["complete"]
    if question(r):valid=r["status"]=="ask"
    costs=dict(input=sum(t["reply"]["input"]for t in r["turns"]),
        output=sum(t["reply"]["output"]for t in r["turns"]),nativeCalls=len(order),
        toolCalls=len(actions)-actions.count("ask"),modelCalls=len(r["turns"]),ms=Decimal(str(r["ms"])))
    costs["tokens"]=costs["input"]+costs["output"]
    return valid,costs

def calculate():
    cfg,cs=inspect_suite()
    raw=[json.loads(line)for line in LOG.read_bytes().splitlines()]
    signed=get("trial")
    assert len(raw)==signed["episodes"]==64
    assert signed["raw"]==digest(LOG)and signed["calls"]==sum(len(r["turns"])for r in raw)
    marks={};pairs=[]
    for r in raw:
        cell=(r["model"],r["index"],r["arm"])
        assert cell not in marks
        valid,cost=recount(r,cs[r["index"]],cfg)
        marks[cell]=valid,cost,r
    for m in MODELS:
        for i,c in enumerate(cs):
            (left,_,a),(right,_,b)=[marks[m,i,k]for k in ARMS]
            n=0;diff=None
            for x,y in zip(a["turns"],b["turns"]):
                assert x["reply"]["requestHash"]==y["reply"]["requestHash"]
                n+=1
                if x["reply"]["answer"]!=y["reply"]["answer"]:
                    diff="text"if x["action"]==y["action"]else"action"
                    break
                if x["result"]!=y["result"]:break
            pairs.append(dict(model=m,task=i+1,group=c["group"],lookup=left,inline=right,commonRequests=n,
                              firstDifferentReply=diff))
    groups={}
    for g in cfg["groups"]:
        for m in [*MODELS,"pool"]:
            record=signed["summary"][g][m]
            choices=Counter((p["lookup"],p["inline"])for p in pairs if p["group"]==g and m in ("pool",p["model"]))
            assert record["pairs"]==dict(both=choices[True,True],lookupOnly=choices[True,False],
                                        inlineOnly=choices[False,True],neither=choices[False,False])
            for arm in ARMS:
                part=[v for (name,i,k),v in marks.items()if k==arm and m in ("pool",name)and g==cs[i]["group"]]
                s=record[arm]
                count=sum(yes for yes,_,_ in part)
                assert count==s["success"] and len(part)==s["tasks"] and s["rate"]==round(count/len(part),5)
                assert s["wrongSaved"]==sum(r["check"]["saved"]and not yes for yes,_,r in part)
                assert s["sourceCalls"]==sum((t["action"]or{}).get("tool")=="source"for _,_,r in part for t in r["turns"])
                assert s["retries"]==sum(max(0,r["edits"]-1)for _,_,r in part)
                total={}
                for k in part[0][1]:
                    amounts=[sum(cost[k]for yes,cost,r in part if yes==ok)for ok in (True,False)]
                    for label,n in zip(("successCost","failureCost"),amounts):
                        assert Decimal(str(s[label][k]))==n
                    amount=sum(amounts)
                    assert Decimal(str(s["totals"][k]))==amount
                    total[k]=float(amount)if k=="ms"else amount
                    assert s["perSuccess"][k]==(round(total[k]/count,3)if count else None)
                sent=sum(t["reply"]["requestBytes"]for _,_,r in part for t in r["turns"])
                assert sent==s["requestBytes"]and s["requestBytesPerSuccess"]==(round(sent/count,3)if count else None)
                groups[g+"/"+m+"/"+arm]=dict(count=count,total=total,requestBytes=sent,
                    badScope=sum(r["check"]["saved"]and not r["check"]["scopeOK"]for _,_,r in part),
                    initialEdits=sum((r["turns"][0]["action"]or{}).get("tool")=="edit"for _,_,r in part),
                    repeatedLists=sum(max(0,sum((t["action"]or{}).get("tool")=="list"for t in r["turns"])-1)for _,_,r in part))
    return dict(cases=len(cs),episodes=len(raw),calls=signed["calls"],groups=groups,pairs=pairs,raw=digest(LOG))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=calculate()
    if "--record"in sys.argv:save("costs",r)
    assert get("costs")==r
    print("PASS",len(r["groups"]),len(r["pairs"]),r["calls"])
