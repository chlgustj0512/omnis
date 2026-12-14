"""Score the exact messages and replay the native edit on temporary copies only."""
from trial_restore_columns import (OUT, ROOT, MODELS, ARMS, SEEDS, QUESTIONS, collect,
                                   view, request, wire, json, digest, sha)
from test_restore_query import (TOOL, read, restore_expected, GOLD, tempfile, Path, ok)
from review_restore import ready, digits, Counts, sample, median, tools
from review_restore_query import summary
from itertools import product
from collections import Counter

def save(name,data):
    path=OUT/(name+".json")
    blob=(json.dumps(data,indent=2,ensure_ascii=False)+"\n").encode()
    if path.exists():assert path.read_bytes()==blob
    else:path.write_bytes(blob)

def get(name):return json.loads((OUT/(name+".json")).read_bytes())

def score(folder,stock,r,cost,timings):
    index,arm,seed=r["key"];model=r["model"];reply=r["reply"]
    task=request(index,arm,model,seed)
    assert sha(wire(task).encode())==r["request"]
    tag,q=QUESTIONS[index];v=view(tag);expected=GOLD[index]
    base,panel=stock[tag];commands=[]
    def invoke(*args):
        if timings is not None:
            code,out,err,usage=sample([TOOL,*args])
            assert not code and not err
            timings.append(dict(index=index,model=model,seed=seed,arm=arm,name=args[0],**usage))
        else:out=ok(TOOL,*args)
        result=out.decode().strip()
        commands.append(dict(command=[p.name if isinstance(p,Path) else p for p in args],result=result))
        return result
    live=json.loads(invoke("diff-args",*base[:4]))
    assert live==panel and live["key"]==v.key
    context=task["messages"][1]["content"]
    assert json.loads(context)["menu"]["key"]==v.key
    try:selected=digits(v,live["key"],reply["answer"])
    except ValueError:selected=None
    right=bool(expected) and selected==expected
    outcome="invalid" if selected is None else "edited" if right else "wrong" if selected else "missed" if expected else "hold"
    dst=folder/"candidate.ons";bin=folder/"result.obc"
    approval=dict(status=outcome)
    if selected:
        ids=list(map(str,selected))
        plan=json.loads(invoke("plan-undo",*base,*ids))
        old=read("restore")["cases"][tag]["sets"][".".join(ids)]
        assert plan==old["plan"] and plan["plan"]["key"]==v.key and plan["plan"]["selected"]==list(selected)
        approval.update(ticket=plan["ticket"],approved=right)
        if right:
            args=[*base,dst,plan["ticket"],*ids]
            revision=invoke("undo-args",*args)
            assert revision==plan["plan"]["revision"] and digest(dst)==old["candidate"]
            assert dst.read_bytes()==restore_expected(base,panel,expected)
            assert json.loads(invoke("verify-undo",*args))==dict(verified=True,count=len(ids),revision=revision)
            invoke("build",dst,bin)
            assert digest(bin)==old["image"]
    assert dst.exists()==bin.exists()==right
    audit=wire(dict(request=task,response=reply["answer"],approval=approval,tools=commands))
    return dict(index=index,model=model,seed=seed,arm=arm,reply=reply,
                expected=list(expected),picked=list(selected) if selected is not None else None,
                candidate=digest(dst) if right else None,approval=approval,outcome=outcome,
                commands=commands,explanation="digits",directConditions=None,
                contextTokens=cost(context),requestTokens=cost(wire(task)),answerTokens=cost(reply["answer"]),
                commandTokens=cost(wire([v["command"] for v in commands])),tokens=cost(audit))

def metrics(data,times):
    stats={};offset=0
    for r in data["trials"]:
        for c in r["commands"]:
            t=times[offset];offset+=1
            assert all(r[k]==t[k] for k in ("arm","index","seed","model"))
            assert t["name"]==c["command"][0] and t["ms"]>=0 and t["peakWorkingSet"]>0
    assert len(times)==offset
    for a in ARMS:
        group=[t for t in times if t["arm"]==a]
        total=Counter()
        for t in group:total[t["model"],t["seed"],t["index"]]+=t["ms"]
        assert len(total)==48
        stats[a]=dict(commands=len(group),medianTaskMs=round(median(total.values()),3),
                      peakChildBytes=max(t["peakWorkingSet"] for t in group))
    return dict(calls=times,stats=stats)

def evaluate(w,measure=False):
    records=collect()
    assert len(records)==96 and {(v["model"],*v["key"])for v in records}==set(product(MODELS,range(12),ARMS,SEEDS))
    stock=ready(w);cost=Counts();results=[];times=[] if measure else None
    initial={p:digest(p) for d,_ in stock.values() for p in [d[0],d[2]]}
    for j,r in enumerate(records):
        d=w/str(j);d.mkdir()
        results.append(score(d,stock,r,cost,times))
    assert all(digest(p)==h for p,h in initial.items())
    stats={a:{m:summary([r for r in results if r["arm"]==a and (m=="both" or r["model"]==m)])
              for m in (*MODELS,"both")} for a in ARMS}
    pairs={}
    for m,i,s in product(MODELS,range(12),SEEDS):
        both=[next(r for r in results if (r["model"],r["index"],r["seed"],r["arm"])==(m,i,s,a)) for a in ARMS]
        status=" -> ".join(r["outcome"] for r in both)
        pairs[status]=pairs.get(status,0)+1
    data=dict(summary=stats,transitions=pairs,trials=results,toolSha256=tools(),modelCalls=len(records),retries=0)
    return data,metrics(data,times) if measure else None

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        data,usage=evaluate(Path(tmp),True)
    save("scores",data);save("timing",usage)
    for k in ARMS:print(k,data["summary"][k]["both"])
    print(data["transitions"],usage["stats"])
