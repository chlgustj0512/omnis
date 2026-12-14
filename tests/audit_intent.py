"""Independently audit the ordering, schema, answer boundaries, scope and every cost denominator."""
from trial_intent import *
from collections import defaultdict
from functools import lru_cache
from decimal import Decimal

def lines(p):
    return [json.loads(b)for b in p.read_bytes().splitlines()]
def audit():
    cfg,cases=inspect_suite()
    rows=lines(LOG);refs=lines(BASE/"direct.jsonl")
    total=read(OUT/"trial.json")
    assert total==report(rows,refs,cfg,cases)
    events=lines(STAGES);cursor=iter(events)
    detail=[];groups=defaultdict(list); hidden=Counter()
    @lru_cache(None)
    def lookup(i):
        p=BASE/str(i)
        meta=ui.read(p/"goals.json")
        return meta,ui.discover(meta,go("literals",*flags(p),"--context",1,128))
    for r in rows+refs:
        i=r["index"];c=cases[i]
        a=r["arm"];m=r["model"];g=r["group"]
        last=-1
        def take(stage,command=None):
            nonlocal last
            e=next(cursor)
            assert (e["i"],e["model"],e["arm"],e["stage"],e.get("command"))==(str(i),m,a,stage,command)
            assert last<=e["ms"]<=r["ms"]
            last=e["ms"]
            return e
        take("start")
        check=r["check"]
        values=dict(input=0,output=0,requestBytes=0)
        decision=None
        for j,cmd in enumerate(r["commands"]):
            k=cmd["command"];start=take("begin",k);end=take("end",k)
            assert end["ms"]-start["ms"]>=cmd["ms"]-.005
            if j==0:
                assert k=="literals"
                if r["turns"]:
                    t,=r["turns"];reply=t["reply"]
                    e=take("reply")
                    assert e["usage"]==[reply["input"],reply["output"]]and e["replyHash"]==reply["requestHash"]
                    meta,index=lookup(i)
                    msg,schema,_=messages(c["request"],meta,index,a)
                    assert msg[1]["content"]==c["request"]and t["schema"]==schema
                    assert driver.key(wire(msg))==t["prompt"]
                    data=driver.payload(m,schema,msg)
                    assert len(data)==reply["requestBytes"]and sha256(data).hexdigest()==reply["requestHash"]
                    values={k:reply[k]for k in values}
                    decision=reply["answer"]
        assert take("done")["status"]==r["status"]
        values.update(tokens=values["input"]+values["output"],modelCalls=len(r["turns"]),
                    nativeCalls=len(r["commands"]),toolCalls=len(r["actions"]),ms=Decimal(str(r["ms"])))
        good=False;weak=False
        if check["saved"]:
            side,pos,n=check["diff"]
            coefficients=[[c["amount"]]*4 for _ in range(2)]
            # Derive the actual marginal price of this literal from the
            # structure rather than the grader. Duplicated terms use +,+,-.
            sites=[(k,sign)for k in c["order"]for sign in ((1,1,-1)if c["equal"]==k else (1,))]
            term,sign=sites[pos];coefficients[side][term]+=(n-c["amount"])*sign
            computed=[]
            for ab in coefficients:
                for x,y in INPUTS:
                    computed.append(sum(n*v for n,v in zip(ab,(1,x,y,x*y)))+(x+c["amount"]if c["shared"]else 0))
            assert check["observed"]==computed
            target=[[c["amount"]]*4 for _ in range(2)]
            if g!="ask":target[c["side"]][c["index"]]=c["new"]
            assert check["behaviorOK"]==(coefficients==target)
            assert check["scopeOK"]==(side==c["side"]and n==c["new"])
            good=g!="ask"and coefficients==target and side==c["side"] and n==c["new"]
            weak=not good and sum(computed[::len(INPUTS)])==sum(map(sum,target))+2*(1+c["amount"] if c["shared"]else 0)
            if weak:hidden[g,a]+=1
            assert [x["command"]for x in r["commands"]][-18:]==["pack","pack","lock","build"]+["run"]*14
        assert check["complete"]==good
        if g=="ask":
            good=not check["saved"]and r["result"].get("reason")==c["question"]
            assert good==(r["status"]=="ask")
        for model in ((m,"pool")if a!="direct"else (m,)):
            groups[g,model,a].append((good,values))
        detail.append(dict(index=i,group=g,model=m,arm=a,decision=decision,success=good,
            status=r["status"],saved=check["saved"],reason=r["result"].get("reason"),changed=check.get("diff"),
            sameSumWrong=weak,**dict(values,ms=r["ms"])))
    assert next(cursor,None)is None
    for (g,m,a),items in groups.items():
        s=total["direct"][g]if a=="direct"else total["summary"][g][m][a]
        n=len(items);h=sum(int(good)for good,_ in items)
        assert (s["tasks"],s["success"],s["rate"])==(n,h,round(h/n,5))
        for k in s["totals"]:
            ok,bad=[sum(v[k]for good,v in items if good==flag)for flag in (True,False)]
            assert [ok,bad,ok+bad]==[Decimal(str(s[section][k]))for section in ("successCost","failureCost","totals")]
            assert s["perSuccess"][k]==(round(float(ok+bad)/h,3)if h else None)
    assert len(groups)==21
    return dict(events=len(events),groups=len(groups),hidden={g+"-"+a:v for (g,a),v in hidden.items()},
                rows=detail,stageHash=digest(STAGES),metadataBytes=sum((BASE/str(i)/"goals.json").stat().st_size for i in range(len(cases))))

if __name__=="__main__":
    assert __debug__
    data=audit()
    if "--record"in sys.argv:save("audit",data)
    assert data==read(OUT/"audit.json")
    print(len(data["rows"]),data["events"],data["hidden"])
