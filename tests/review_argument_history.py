"""Independent scoring. Only checked source data, never model-supplied commands or code, reach the editor."""
from trial_arguments import QUESTIONS,ARMS,SEEDS,MODELS,view,request,collect
from test_argument_edits import independent,ok
from review_arguments import (ROOT,Path,tempfile,tools,wire,read,save,sha,digest,Counts,fixtures,packed,
                              TOOL,json,sample,median)
from argument_history import expand,shrink,parse,COLUMNS,encode
from copy import deepcopy

# Expected subsets fixed independently of model answers. Empty means stop.
EXPECTED=((2,),(1,2),(),(2,),(1,3),(),(2,3),(1,4),(),(2,),(1,3),())
def projections(c):
    cases={}
    blocked=0
    def reject(f,*a,**kw):
        nonlocal blocked
        try:f(*a,**kw)
        except ValueError:
            blocked+=1
            return
        raise AssertionError((f,a,kw))
    for tag,v in read("argument-cost")["cases"].items():
        table=cases[tag]={}
        for mode,x in v.items():
            raw=wire(x["trace"])
            pin=sha(raw.encode())
            small=shrink(raw,pin)
            assert expand(small,pin)==raw
            table[mode]=dict(pin=pin,full=c(raw),short=c(small),reduced=small)
            reject(expand,small,"0"*64)
            reject(shrink,raw,"0"*64)
            for i in (0,1,2,-1):
                obj=json.loads(small)
                obj["rows"][i]["result"]+="!"
                reject(expand,wire(obj),pin)
            for j,field,val in [(1,"changes",True),(1,"changes",0),(1,"changes",2),(2,"args",1),(2,"args",3)]:
                obj=json.loads(small)
                obj["rows"][j]["command"][-1]={field:val}
                reject(expand,wire(obj),pin)
            for j in (1,2):
                a=deepcopy(x["trace"])
                a[j]["command"][-1]+="!"
                reject(shrink,wire(a),sha(wire(a).encode()))
            reject(expand,small.replace('"rule":','"rule":"","rule":'),pin)
        b=view(tag)
        named=b.panel(False);column=b.panel(True)
        assert named==dict(key=column["key"],scope=column["scope"],rows=[
            dict(zip(column["fields"],r,strict=True)) for r in column["rows"]])
        reject(b.suggest,key="0"*64,reply='{"pick":"1"}')
        for raw in ('{"pick":"01"}','{"pick":"0","pick":"1"}','{"pick":true}','{"pick":1}',
                    '{"pick":"11"}','{"pick":"21"}','{"pick":"5"}','{"pick":"1","approved":true}'):
            reject(b.suggest,key=b.pin,reply=raw)
        assert b.suggest(key=b.pin,reply='{"pick":"0"}')==()
    assert blocked==148
    return dict(blocked=blocked,cases=cases)

def prepare(w):
    prepared={}
    for tag,src,changes,ref in fixtures():
        d=w/tag;d.mkdir()
        original=packed(d,tag,src)
        assert digest(original)==ref["source"]
        recorded=read("argument-cost")["cases"][tag]["batch"]["trace"]
        b=view(tag)
        plan=b.card()
        assert plan==ref["plan"]["plan"]
        assert recorded[0]["command"][3:]==sum(changes,[])
        q=d/"current.ons"
        ok(TOOL,"edit-args",original,plan["revision"],q,ref["plan"]["ticket"],*sum(changes,[]))
        assert digest(q)==ref["candidate"]
        prepared[tag]=(q,changes,ref)
    return prepared

def score(w,c,r,known,*,measure=False,omit=False):
    model=r["model"];idx,arm,seed=r["key"];answer=r["reply"]["answer"]
    tag,text=QUESTIONS[idx]
    desired=EXPECTED[idx]
    b=view(tag)
    job=request(idx,arm,model,seed,omit=omit)
    assert r["request"]==sha(wire(job).encode())
    # The key comes from the checked, independently held view.
    pin=parse(job["messages"][1]["content"])["menu"]["key"]
    try:picks=b.suggest(key=pin,reply=answer)
    except ValueError:picks=None
    right=bool(desired) and picks==desired
    outcome=("invalid" if picks is None else "edited" if right else "wrong" if picks
             else "missed" if desired else "hold")
    q,changes,ref=known[tag]
    assert digest(q)==ref["candidate"]
    rev=ref["revision"]
    calls=[];log=[]
    def run(*args):
        if measure:
            rc,out,e,cost=sample([TOOL,*args])
            assert not rc and not e
            calls.append(dict(name=args[0],**cost))
        else:out=ok(TOOL,*args)
        result=out.decode().strip()
        log.append(dict(command=[a.name if isinstance(a,Path) else a for a in args],result=result))
        return result
    dest=w/"restored.ons";exe=w/"restored.obc"
    approval=dict(key=pin,status=outcome)
    if picks:
        edits=[];expected=[]
        for n in picks:
            row=changes[n-1]
            edits.extend([*row[:5],row[6],row[5]])
            rec=ref["plan"]["plan"]["changes"][n-1]
            expected.append((rec["statement"]["id"],rec["left"]-1,rec["input"]["id"],rec["after"],rec["input"]["value"]))
        receipt=json.loads(run("plan-args",q,rev,*edits))
        proposal=receipt["plan"]
        assert sha(wire(proposal).encode())==receipt["ticket"]
        assert proposal["revision"]==rev and proposal["scope"]=="all-executions"
        assert proposal["packageId"]==ref["plan"]["plan"]["packageId"]
        assert len(proposal["changes"])==len(picks)
        for n,got in zip(picks,proposal["changes"],strict=True):
            previous=deepcopy(ref["plan"]["plan"]["changes"][n-1])
            previous["input"]["value"],previous["after"]=previous["after"],previous["input"]["value"]
            assert got==previous
        # Independent simulated human approval. A wrong suggestion stops at preview.
        approval.update(ticket=receipt["ticket"],approved=right)
        if right:
            wanted=independent(q.read_bytes(),expected)
            args=[q,rev,dest,receipt["ticket"],*edits]
            new=run("edit-args",*args)
            assert dest.read_bytes()==wanted and json.loads(wanted)["revision"]==new
            assert json.loads(run("verify-args",*args))==dict(verified=True,count=len(picks),revision=new)
            run("build",dest,exe)
            assert exe.is_file() and exe.stat().st_size>0
            assert expand(shrink(wire(log),sha(wire(log).encode())),sha(wire(log).encode()))==wire(log)
    assert (dest.exists(),exe.exists())==(right,right) and digest(q)==ref["candidate"]
    base=dict(request=job,response=answer,approval=approval)
    full=wire(dict(**base,tools=log))
    summary=full
    if right:
        reduced=json.loads(shrink(wire(log),sha(wire(log).encode())))
        summary=wire(dict(**base,tools=reduced))
    row=dict(model=model,index=idx,arm=arm,seed=seed,expected=list(desired),
             picked=list(picks) if picks is not None else None,outcome=outcome,reply=r["reply"],
             context=c(job["messages"][1]["content"]),requestTokens=c(wire(job)),
             commandTokens=c(wire([a["command"] for a in log])),tokens=c(full),reduced=c(summary),
             approval=approval,commands=log,candidate=digest(dest) if right else None)
    return row,calls

def summarize(rows):
    n=sum(r["outcome"]=="edited" for r in rows)
    state={k:sum(r["outcome"]==k for r in rows) for k in ("edited","hold","wrong","missed","invalid")}
    assert sum(state.values())==len(rows)
    def totals(k):
        return {enc:sum(r[k][enc] for r in rows) for enc in rows[0][k]}
    def divide(q):return round(q/n,2) if n else None
    def per(k):return {enc:divide(v) for enc,v in totals(k).items()}
    tokens=sum(r["reply"]["input"]+r["reply"]["output"] for r in rows)
    return dict(**state,questions=len(rows),editable=sum(bool(r["expected"]) for r in rows),
                modelTotal=tokens,modelPerEdit=divide(tokens),commandCount=sum(len(r["commands"]) for r in rows),
                medianModelMs=median(r["reply"]["ms"] for r in rows),
                total=totals("tokens"),perEdit=per("tokens"),reducedPerEdit=per("reduced"),
                requests=totals("requestTokens"),context=totals("context"),commands=totals("commandTokens"))

def evaluate(w,measure=False,*,omit=False):
    frozen=collect(omit=omit)
    assert len(frozen)==len(QUESTIONS)*len(ARMS)*len(MODELS)*len(SEEDS)==96
    c=Counts();small=projections(c);known=prepare(w)
    rows=[];costs=[]
    for j,reply in enumerate(frozen):
        p=w/str(j);p.mkdir()
        row,timings=score(p,c,reply,known,measure=measure,omit=omit)
        rows.append(row)
        costs.extend(timings)
        if (j+1)%24==0:print("PASS",j+1,"selection replays",flush=True)
    assert len({(r["arm"],r["model"],r["index"],r["seed"]) for r in rows})==96
    summary={a:{m:summarize([r for r in rows if r["arm"]==a and (m=="both" or m==r["model"])])
                for m in (*MODELS,"both")} for a in ARMS}
    return dict(toolSha256=tools(),modelCalls=len(rows),modelRetries=0,approval="simulated",questions=QUESTIONS,
                summary=summary,projections=small,trials=rows),costs

def verify_costs(data,costs):
    assert [x["name"] for x in costs]==[x["command"][0] for row in data["trials"] for x in row["commands"]]
    assert all(x["ms"]>0 and x["peakWorkingSet"]>0 for x in costs)
    assert all(r["reply"]["ms"]>0 and r["reply"]["input"]>0 and r["reply"]["output"]>0 for r in data["trials"])

if __name__=="__main__":
    import sys
    omit="--omit" in sys.argv[1:]
    suffix="-clean" if omit else ""
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:result,metrics=evaluate(Path(d),True,omit=omit)
    verify_costs(result,metrics)
    save("argument-model"+suffix,result)
    save("argument-metrics"+suffix,dict(toolSha256=tools(),calls=metrics))
    for a in ARMS:
        for m,v in result["summary"][a].items():print(a,m,v["edited"],v["hold"],v["modelPerEdit"],v["perEdit"]["o200k_base"])
