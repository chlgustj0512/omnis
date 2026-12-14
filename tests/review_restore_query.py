"""Compare three interfaces with the same tasks, models and seeds. Replay never re-asks the AI."""
from test_restore_query import (ROOT, TOOL, IMAGE, OUT, QUESTIONS, GOLD, read, wire, digest, sha, view,
                                restore_expected, json, Path, tempfile, rq, run, record, get, DIRECT)
from trial_restore_query import ARMS, MODELS, request, collect, SEEDS
from review_restore import ready, digits, Counts, sample, median, ok, tools
from collections import Counter
from itertools import product
import sys

def score(w,known,recorded,cost,timing):
    index,arm,seed=recorded["key"];model=recorded["model"]
    tag,task=QUESTIONS[index]
    reply=recorded["reply"]
    job=request(index,arm,model,seed)
    assert sha(wire(job).encode())==recorded["request"]
    base,panel=known[tag];v=view(tag);expected=GOLD[index]
    calls=[]
    def invoke(*args):
        if timing is not None:
            code,raw,err,usage=sample([TOOL,*args])
            assert not code and not err,(args,err)
            timing.append(dict(model=model,index=index,arm=arm,seed=seed,name=args[0],**usage))
        else:raw=ok(TOOL,*args)
        result=raw.decode().strip()
        calls.append(dict(command=[a.name if isinstance(a,Path) else a for a in args],result=result))
        return result

    assert json.loads(invoke("diff-args",*base[:4]))==panel
    key=panel["key"]
    assert v.key==key
    context=job["messages"][1]["content"]
    assert json.loads(context)["menu"]["key"]==key
    selection=None;explanation="invalid";same=None
    try:
        if arm=="digits":
            selection=digits(v,key,reply["answer"])
            explanation="digits"
        else:
            args=rq.arguments(v,key,reply["answer"])
            if args is None:
                selection=()
                explanation="empty"
            else:
                result=invoke("run",IMAGE,*args)
                selection=rq.selection(v,key,result)
                explanation=result
                # Count reproductions of the explicit reference filters separately.
                def canonical(data):
                    return sorted(json.dumps(g,sort_keys=True,ensure_ascii=False) for g in data)
                same=canonical(DIRECT[index])==canonical(json.loads(reply["answer"])["찾기"])
    except (ValueError,RecursionError):
        selection=None
    right=bool(expected) and selection==expected
    status="invalid" if selection is None else "edited" if right else "wrong" if selection else "missed" if expected else "hold"
    approval=dict(status=status)
    dst=w/"candidate.ons";b=w/"result.obc"
    if selection:
        ids=list(map(str,selection))
        plan=json.loads(invoke("plan-undo",*base,*ids))
        old=read("restore")["cases"][tag]["sets"][".".join(ids)]
        assert plan==old["plan"] and plan["plan"]["key"]==key and plan["plan"]["selected"]==list(selection)
        approval.update(ticket=plan["ticket"],approved=right)
        if right:
            cmd=[*base,dst,plan["ticket"],*ids]
            new=invoke("undo-args",*cmd)
            assert new==plan["plan"]["revision"]
            assert dst.read_bytes()==restore_expected(base,panel,expected) and digest(dst)==old["candidate"]
            assert json.loads(invoke("verify-undo",*cmd))==dict(verified=True,count=len(ids),revision=new)
            invoke("build",dst,b)
            assert digest(b)==old["image"]
    assert dst.exists()==b.exists()==right
    audit=wire(dict(request=job,response=reply["answer"],approval=approval,tools=calls))
    return dict(model=model,arm=arm,index=index,seed=seed,reply=reply,explanation=explanation,
                directConditions=same,expected=list(expected),picked=list(selection) if selection is not None else None,
                outcome=status,approval=approval,commands=calls,candidate=digest(dst) if right else None,
                contextTokens=cost(context),answerTokens=cost(reply["answer"]),requestTokens=cost(wire(job)),
                commandTokens=cost(wire([r["command"] for r in calls])),tokens=cost(audit))

def summary(group):
    totals=Counter(r["outcome"] for r in group)
    counts={k:totals[k] for k in ("edited","hold","wrong","missed","invalid")}
    n=counts["edited"]
    scores=n+counts["hold"]
    assert len(group) in (24,48) and sum(bool(r["expected"]) for r in group)*3==len(group)*2
    def divided(v,d):return round(v/d,2) if d else None
    inp=sum(r["reply"]["input"] for r in group)
    out=sum(r["reply"]["output"] for r in group)
    def tokens(k):
        return {enc:sum(r[k][enc] for r in group) for enc in group[0][k]}
    actual=inp+out
    full=tokens("tokens")
    return dict(**counts,responses=len(group),modelInput=inp,modelOutput=out,modelTotal=actual,
                medianMs=round(median(r["reply"]["ms"] for r in group),2),
                perCorrectModel=divided(actual,scores),perEditModel=divided(actual,n),
                toolCalls=sum(len(r["commands"]) for r in group),audit=full,context=tokens("contextTokens"),
                output=tokens("answerTokens"),commands=tokens("commandTokens"),request=tokens("requestTokens"),
                perCorrect={k:divided(v,scores) for k,v in full.items()},
                perEdit={k:divided(v,n) for k,v in full.items()},
                declined=sum(r["explanation"]=="empty" for r in group),
                queryRefusals=sum(r["explanation"].startswith("실패") for r in group),
                matchedFilterEdits=sum(r["directConditions"] is True and r["outcome"]=="edited" for r in group))

def metrics(data,timings):
    i=0;stats={}
    for row in data["trials"]:
        for cmd in row["commands"]:
            t=timings[i];i+=1
            assert all(t[k]==row[k] for k in ("index","model","arm","seed")) and t["name"]==cmd["command"][0]
            assert t["ms"]>=0 and t["peakWorkingSet"]>0
    assert i==len(timings)
    for arm in ARMS:
        subset=[t for t in timings if t["arm"]==arm]
        costs=Counter()
        for t in subset:costs[(t["model"],t["index"],t["seed"])]+=t["ms"]
        assert len(costs)==48
        stats[arm]=dict(commands=len(subset),medianTaskMs=round(median(costs.values()),3),
                         peakChildBytes=max(t["peakWorkingSet"] for t in subset))
    return dict(calls=timings,stats=stats)

def evaluate(w,measure=False):
    stock=ready(w);cost=Counts();records=collect()
    assert len(records)==144
    assert {(r["model"],*r["key"]) for r in records}==set(product(MODELS,range(len(QUESTIONS)),ARMS,SEEDS))
    runs=[];timings=[] if measure else None
    for j,r in enumerate(records):
        d=w/str(j);d.mkdir()
        runs.append(score(d,stock,r,cost,timings))
    result={a:{m:summary([r for r in runs if r["arm"]==a and (m=="both" or m==r["model"])])
                for m in (*MODELS,"both")} for a in ARMS}
    data=dict(summary=result,trials=runs,modelCalls=len(runs),toolSha256=tools(),program=digest(IMAGE))
    return data,metrics(data,timings) if measure else None

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as w:
        data,times=evaluate(Path(w),True)
        record("scores",data);record("timing",times)
        for key,items in data["summary"].items():
            print(key,items["both"])
