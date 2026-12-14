"""Replay each proposed typed lookup on the real CLI and count all attempts.
The command is always a fixed layout query on a sealed, generated demo.
"""
from trial_type_table import (ROOT,OUT,EXE,TASKS,CASES,source,collect,parse,job,ARMS,MODELS,SEEDS,wire,key,
                            digest,checked,json,sys,Path,check)
from test_type_table import save,get
from typed_gold import GOLD
from test_native_find import args,fetch
from operand_lookup import Lookup
from review_restore import Counts
from collections import Counter
from statistics import median
from verify_layout import stable
def summary(rows):
    outcomes=Counter(r["outcome"]for r in rows)
    ok=outcomes["found"]+outcomes["hold"]
    def stats(total):
        return dict(total=total,perCorrect=round(total/ok,2)if ok else None,
                    perFound=round(total/outcomes["found"],2)if outcomes["found"]else None)
    def cost(stage):return {n:stats(sum(r[stage][n]for r in rows))for n in ("o200k_base","cl100k_base","qwen")}
    return dict(tasks=len(rows),correct=ok,positive=sum(type(GOLD[r["index"]][3])is int for r in rows),
        **{k:outcomes[k]for k in ("found","hold","wrong","wrongQuery","invalid")},
        attempts=sum(len(r["attempts"])for r in rows),retries=sum(len(r["attempts"])-1 for r in rows),
        modelTokens=stats(sum(r["modelTokens"]for r in rows)),transport=cost("transport"),context=cost("context"),
        command=cost("command"),medianModelMs=round(median(r["modelMs"]for r in rows),2))

def answer(doc,q):
    selected=[p for p,i,l,t,x,a in doc["rows"]if [t,x,a]==q]
    if len(selected)!=1:
        return dict(status="unresolved",reason="E_MULTIPLE" if selected else "E_MISSING")
    raw=wire(doc);v=Lookup(raw,key(raw));return v.resolve(v.stamp,wire(dict(pc=selected[0])))
def trial():
    entries=collect()
    assert len(entries)==len(CASES)*len(ARMS)*len(SEEDS)*len(MODELS)
    assert len(GOLD)==len(CASES)
    count=Counts()
    rows=[];used=set()
    for entry in entries:
        i,arm,model,seed=(entry[k]for k in ("index","arm","model","seed"))
        keyset=(i,arm,model,seed)
        assert keyset not in used
        used.add(keyset)
        tag=CASES[i][0];case=source()[tag]
        full=case["operands"]["doc"]
        stamp=case["index"]["doc"]["session"]
        assert stamp==key(wire(full))
        assert digest(TASKS/(tag+".omni"))==case["file"]
        view="operands"if arm=="shapes"else arm
        a=case[view]["args"];head,initial=fetch(EXE,[a[0],TASKS/a[1],*a[2:]])
        assert head==case[view]["doc"]
        journal=[a,head];raw=None;tokens=ms=0
        for j,record in enumerate(entry["attempts"]):
            if j:assert parse(i,raw)is None and j==1
            request=job(i,arm,model,seed,raw);reply=record["reply"]
            assert key(wire(request))==record["request"]
            raw=reply["answer"]
            journal.extend([request,raw])
            tokens+=reply["input"]+reply["output"];ms+=reply["ms"]
        q=parse(i,raw)
        expected=list(GOLD[i][:3]);truth=answer(full,expected)
        assert truth.get("pc",truth.get("reason"))==GOLD[i][3]
        query=[];cost=None
        if q is None:
            assert len(entry["attempts"])==2
            actual=dict(status="invalid")
            outcome="invalid"
        else:
            query=["layout",a[1],"--find",full["target"],stamp,*args(q)]
            actual,cost=fetch(EXE,[query[0],TASKS/query[1],*query[2:]])
            assert actual==answer(full,q)
            if q==expected:
                assert actual==truth
                outcome="found"if "pc"in actual else "hold"
            else:
                outcome="wrong"if "pc"in actual else"wrongQuery"
            journal.append(query)
        journal.append(actual)
        # Accounting includes all prompt instructions, response schemas,
        # repeated conversations and results, without counting HTTP headers.
        rows.append(dict(**entry,choice=q,returned=actual,outcome=outcome,modelTokens=tokens,modelMs=round(ms,2),
            context=count(wire(head)),command=count(wire(query))if query else count(""),
            transport=count(wire(journal)),initial=initial,search=cost))
    return dict(binary=digest(EXE),questions=digest(OUT/"questions.json"),rows=rows,
                summary={a:{m:summary([r for r in rows if r["arm"]==a and (m=="both"or r["model"]==m)])
                      for m in ("both",*MODELS)} for a in ARMS})
def performance(r):
    elapsed=[];peak=[]
    for row in r["rows"]:
        a=row["initial"];b=row["search"]or dict(ms=0,peakWorkingSet=0)
        elapsed.append(a["ms"]+b["ms"]);peak.append(max(a["peakWorkingSet"],b["peakWorkingSet"]))
    return dict(medianCliMs=round(median(elapsed),3),maxCliBytes=max(peak))
def verify():
    r=get("ai")
    assert stable(trial())==stable(r)
    return r
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--record"in sys.argv:
        r=trial();save("ai",r)
    else:r=verify()
    for k,group in r["summary"].items():
        v=group["both"]
        print(k,[v[n]for n in ("tasks","correct","found","hold","wrong","wrongQuery","invalid","retries","modelTokens")],v["transport"]["o200k_base"])
    print("PASS",performance(r))
