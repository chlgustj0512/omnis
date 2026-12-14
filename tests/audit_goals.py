"""Reconcile every replayable request, stage transition, result and cost."""
from run_goals import *
from decimal import Decimal
from collections import defaultdict

def calculate():
    assert launch()==read(BASE/"launch.json")
    cfg,cases=inspect_suite()
    trials=[json.loads(line)for line in LOG.read_bytes().splitlines()]
    total=read(OUT/"trial.json")
    assert total==report(trials)
    stages=iter(json.loads(line)for line in STAGES.read_bytes().splitlines())
    groups=defaultdict(list);detail=[];mismatches=0
    for r in trials:
        i=r["index"];c=cases[i];p=BASE/str(i)
        last=-1
        def consume(phase,name=None):
            nonlocal last
            event=next(stages)
            assert event["model"]==r["model"]and event["arm"]==r["arm"]and event["i"]==str(i)
            assert event["stage"]==phase and event.get("command")==name
            assert last<=event["ms"]<=r["ms"]
            last=event["ms"]
            return event
        consume("start")
        answer,=r["turns"];reply=answer["reply"]
        for j,cmd in enumerate(r["commands"]):
            name=cmd["command"]
            begin=consume("begin",name)
            end=consume("end",name)
            assert end["ms"]-begin["ms"]>=cmd["ms"]-.005
            if j==0:
                assert name=="literals"
                event=consume("reply")
                assert event["usage"]==[reply["input"],reply["output"]]and event["replyHash"]==reply["requestHash"]
        assert consume("done")["status"]==r["status"]
        a=flags(p);listing=go("literals",*a,"--context",1,128)
        options,view=context(a,read(p/"goals.json"),listing,r["arm"])
        messages=[dict(role="system",content=RULE+"\n"+PROMPTS[r["arm"]]),
                  dict(role="user",content=c["request"]),dict(role="user",content=view)]
        assert answer["prompt"]==driver.key(wire(messages))
        payload=driver.payload(r["model"],answer["schema"],messages)
        assert reply["requestBytes"]==len(payload)and reply["requestHash"]==sha256(payload).hexdigest()
        assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
        assert 0<reply["output"]<=cfg["options"]["num_predict"]
        check=r["check"]
        good=False
        if check["saved"]:
            side,k,n=check["diff"]
            assert n==c["new"]or c["group"]=="ask"
            # Derive expected observations from the requested marginal change,
            # independently from the order and spelling of the edited terms.
            goal=[]
            for j in range(2):
                for x,y in [(1,1),(0,7),(9,0),(3,6),(11,11),(10**18+1,13)]:
                    v=c["values"][0]
                    v=v*(1+x+y+x*y)
                    if c["side"]==j:v+=(c["new"]-c["values"][0])*[1,x,y,x*y][c["index"]]
                    goal.append(v)
            good=(side,k)==(c["side"],c["index"])and check["observed"]==goal
            assert check["scopeOK"]==((side,k)==(c["side"],c["index"]))
            assert check["behaviorOK"]==(check["observed"]==goal)
            if c["group"]=="open"and not good:
                # Compare the total across both roles at the non-discriminating point.
                mismatches+=int(sum(check["observed"][::6])==sum(goal[::6]))
        assert good==check["complete"]
        if c["group"]=="ask":
            good=not check["saved"]and r["result"].get("reason")==c["question"]
            assert good==(r["status"]=="ask")
        costs=dict(input=reply["input"],output=reply["output"],tokens=reply["input"]+reply["output"],
                   toolCalls=len(r["actions"]),nativeCalls=len(r["commands"]),ms=Decimal(str(r["ms"])),
                   modelCalls=1,requestBytes=reply["requestBytes"])
        for m in ("pool",r["model"]):groups[c["group"],m,r["arm"]].append((good,costs))
        detail.append(dict(index=i,model=r["model"],arm=r["arm"],group=c["group"],action=reply["answer"],
                           outcome=r["status"],correct=good,changed=check.get("diff"),**dict(costs,ms=r["ms"])))
    assert next(stages,None)is None
    for (g,m,a),items in groups.items():
        stat=total["summary"][g][m][a];hits=sum(int(good)for good,_ in items)
        assert (len(items),hits)==(stat["tasks"],stat["success"])
        for k in stat["totals"]:
            passed,failed=[sum(c[k]for ok,c in items if ok==v)for v in (True,False)]
            assert [passed,failed,passed+failed]==[Decimal(str(stat[n][k]))for n in ("successCost","failureCost","totals")]
            assert stat["perSuccess"][k]==(round(float(passed+failed)/hits,3)if hits else None)
    assert len(groups)==18
    return dict(checkedGroups=len(groups),rows=detail,events=len(STAGES.read_bytes().splitlines()),stages=digest(STAGES),
                sameOnePointTotalButWrong=mismatches,projectMetadataBytes=sum((BASE/str(i)/"goals.json").stat().st_size for i in range(len(cases))))
if __name__=="__main__":
    assert __debug__
    a=calculate()
    if "--record"in sys.argv:save("audit",a)
    assert a==read(OUT/"audit.json")
    print("PASS",a["checkedGroups"],a["events"],a["sameOnePointTotalButWrong"])
