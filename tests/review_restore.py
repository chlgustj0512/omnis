"""Only the local, pinned panel can turn a proposed set into a preview."""
from trial_restore import QUESTIONS,ARMS,MODELS,SEEDS,request,view,collect,Path,OUT
from restore_expected import GOLD
from restore_selection import RestoreSelection,check,parse
from test_argument_restore import (ROOT,TOOL,read,save,wire,tools,sha,digest,release,tempfile,json,
                                   inputs,make_pair,ok,restore_expected)
from review_arguments import Counts,sample,median
from review_argument_history import summarize
from collections import Counter
from itertools import product

def digits(v,key,answer):
    check(key==v.key and type(answer) is str and len(answer)<512)
    reply=parse(answer)
    check(type(reply) is dict and set(reply)=={"pick"} and type(reply["pick"]) is str)
    s=reply["pick"]
    if s=="0":return ()
    check(s and all(d in "1234" for d in s) and "".join(sorted(set(s)))==s and int(s[-1])<=len(v.rows()))
    return tuple(map(int,s))

def validation():
    bad=good=0
    for tag in ("list3","list24","list97","orders"):
        v=view(tag);k=v.key;n=len(v.rows())
        for mask in product((True,False),repeat=n):
            truth={str(i+1):x for i,x in enumerate(mask)}
            expected=tuple(i+1 for i,b in enumerate(mask) if b)
            assert v.propose(k,wire(truth))==expected
            assert digits(v,k,wire(dict(pick="".join(map(str,expected)) or "0")))==expected
            good+=1
        for key,answer in [(k,wire({**truth,"1":x})) for x in (1,0,"true","false",[],None,{},0.0)]+[
                (k,wire({**truth,"0":True})),(k,wire({**truth,"approved":True})),
                ("0"*64,wire(truth)),(k,wire(truth)[0:-1]+',"1":true}'),
                (k,wire({s:b for s,b in truth.items() if s!="1"})),(k,"[]"),(k,"null"),(k,"not-json")]:
            try:v.propose(key,answer)
            except ValueError:bad+=1
            else:raise AssertionError((key,answer))
        try:RestoreSelection(v.raw+" ",k).panel()
        except ValueError:bad+=1
        else:raise AssertionError
    assert (good,bad)==(36,68)
    return dict(valid=good,refused=bad)

def ready(w):
    data={}
    for tag,src,ref in list(inputs())[:4]:
        d=w/tag;d.mkdir()
        base,panel=make_pair(d,tag,src,ref)
        assert panel==read("restore")["cases"][tag]["panel"]
        data[tag]=(base,panel)
    return data

def score(w,cost,known,index,timing,model_row=None):
    tag,q=QUESTIONS[index];expected=GOLD[index]
    base,panel=known[tag];v=view(tag)
    calls=[]
    def run(*args):
        if timing is not None:
            code,out,err,usage=sample([TOOL,*args])
            assert code==0 and not err
            timing.append(dict(name=args[0],**usage))
        else:out=ok(TOOL,*args)
        text=out.decode().strip()
        names=[v.name if isinstance(v,Path) else v for v in args]
        calls.append(dict(command=names,result=text))
        return text
    live=json.loads(run("diff-args",*base[:4]))
    assert live==panel and live["key"]==v.key
    key=live["key"]
    if model_row is None:
        # The caller has explicitly selected these rows. No inferred intent.
        engine="direct";arm="direct";seed=0
        job=dict(selection=list(expected),key=key)
        reply=dict(answer="",input=0,output=0,ms=0)
        selected=expected
        context=wire(job)
    else:
        engine=model_row["model"];j,arm,seed=model_row["key"];assert j==index
        reply=model_row["reply"]
        job=request(index,arm,engine,seed)
        assert sha(wire(job).encode())==model_row["request"]
        context=job["messages"][1]["content"]
        assert parse(context)["menu"]==v.panel()
        try:
            selected=digits(v,key,reply["answer"]) if arm=="digits" else v.propose(key,reply["answer"])
        except ValueError:selected=None
    right=bool(expected) and selected==expected
    outcome="invalid" if selected is None else "edited" if right else "wrong" if selected else "missed" if expected else "hold"
    local=dict(status=outcome)
    candidate=w/"candidate.ons";b=w/"result.obc"
    if selected:
        numbers=list(map(str,selected))
        wanted=read("restore")["cases"][tag]["sets"][".".join(numbers)]
        plan=json.loads(run("plan-undo",*base,*numbers))
        assert plan==wanted["plan"] and plan["plan"]["key"]==key and plan["plan"]["selected"]==list(selected)
        local.update(ticket=plan["ticket"],approved=right)
        if right:
            cmd=[*base,candidate,plan["ticket"],*numbers]
            new=run("undo-args",*cmd)
            assert new==plan["plan"]["revision"] and digest(candidate)==wanted["candidate"]
            assert candidate.read_bytes()==restore_expected(base,panel,expected)
            assert json.loads(run("verify-undo",*cmd))==dict(verified=True,count=len(selected),revision=new)
            run("build",candidate,b)
            assert digest(b)==wanted["image"]
    assert candidate.exists()==b.exists()==right
    assert all(json.loads(base[i].read_bytes())["revision"]==base[i+1] for i in (0,2))
    full=wire(dict(request=job,response=reply["answer"],approval=local,tools=calls))
    return dict(model=engine,arm=arm,index=index,seed=seed,reply=reply,
                picked=list(selected) if selected is not None else None,expected=list(expected),outcome=outcome,
                candidate=digest(candidate) if right else None,approval=local,commands=calls,
                context=cost(context),requestTokens=cost(wire(job)),commandTokens=cost(wire([x["command"] for x in calls])),
                tokens=cost(full))

def summary(group):
    stats=summarize([dict(r,reduced=r["tokens"]) for r in group])
    del stats["reducedPerEdit"]
    return stats

def evaluate(w,measure=False):
    counts=Counts();known=ready(w);rows=[];timings=[] if measure else None
    combined=collect()
    assert len(combined)==96
    assert len({(x["model"],*x["key"]) for x in combined})==96
    for i,q in enumerate(QUESTIONS):
        assert request(i,ARMS[0],MODELS[0],17)["messages"][1]==request(i,ARMS[1],MODELS[0],17)["messages"][1]
    controls=[]
    for i,want in enumerate(GOLD):
        if want:
            d=w/f"direct{i}";d.mkdir()
            controls.append(score(d,counts,known,i,timings))
    for i,row in enumerate(combined):
        d=w/str(i);d.mkdir()
        rows.append(score(d,counts,known,row["key"][0],timings,row))
        if (i+1)%12==0:print("PASS",i+1,"replies",flush=True)
    result={a:{m:summary([r for r in rows if r["arm"]==a and (m=="both" or m==r["model"])])
                  for m in (*MODELS,"both")} for a in ARMS}
    return dict(toolSha256=tools(),modelCalls=96,retries=0,approval="simulated",
        questions=QUESTIONS,checks=validation(),summary=result,trials=rows,direct=controls),timings

def metrics(data,records):
    assert [m["name"] for m in records]==[c["command"][0] for r in data["direct"]+data["trials"] for c in r["commands"]]
    assert all(m["peakWorkingSet"]>0 and m["ms"]>0 for m in records)
    return dict(toolSha256=tools(),calls=records,totalMs=round(sum(m["ms"] for m in records),3),
                largestChild=max(m["peakWorkingSet"] for m in records))

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as w:report,cost=evaluate(Path(w),True)
    save("selection",report);save("selection-time",metrics(report,cost))
    for a in ARMS:
        for m,r in report["summary"][a].items():print(a,m,r["edited"],r["hold"],r["modelPerEdit"],r["perEdit"]["o200k_base"])
