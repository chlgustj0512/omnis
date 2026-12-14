"""Score exact proof retrieval, including unresolved, incorrect and invalid answers."""
from trial_layout import (MODELS,ARMS,CASES,SEEDS,wire,sha,collect,request,view,LayoutLookup,EXE,digest,get,save,sys)
from layout_expected import GOLD
from review_restore import Counts
from statistics import median
from collections import Counter

def guards():
    v=view(0)
    bad=[("menu",v.key,s)for s in ('{"pick":-1}','{"pick":7}','{"pick":true}','{"pick":1.0}',
             '{"pick":1,"pick":2}','{"pick":1,"approve":true}','[]','{}','{','9'*2049)]
    bad+=[("name",v.key,s)for s in ('{"module":"경기","name":""}','{"module":false,"name":"계산"}',
            '{"name":"보너스"}','{"module":"경기","name":"계산","save":1}','{"module":"","name":"x","name":"y"}')]
    bad+=[("name",view(97).key,'{"module":"경기","name":"보너스"}'),("menu",view(3).key,'{"pick":5}'),
          ("write",v.key,'{"pick":5}')]
    for mode,key,text in bad:
        try:v.lookup(key,mode,text)
        except ValueError:continue
        raise AssertionError((mode,key,text))
    for name in ("주함수","보너스","계산","알수없음",""):
        assert v.lookup(v.key,"name",wire(dict(module="",name=name)))=={"status":"unresolved"}
    assert v.lookup(v.key,"menu",'{"pick":1}')=={"status":"unresolved"}
    try:LayoutLookup(v.raw+" ",v.key).menu()
    except ValueError:pass
    else:raise AssertionError("changed snapshot")
    return dict(invalid=len(bad)+1,unresolved=6)

def summary(rows):
    counts=Counter(r["outcome"]for r in rows)
    def per(key):
        total=sum(r[key]for r in rows)
        return dict(total=total,perFound=round(total/counts["found"],2)if counts["found"]else None,
                    perCorrect=round(total/(counts["found"]+counts["hold"]),2)if counts["found"]+counts["hold"]else None)
    def perToken(key):
        return {unit:summary_unit([r[key][unit]for r in rows],counts)for unit in rows[0][key]}
    return dict(tasks=len(rows),positive=sum(bool(r["gold"])for r in rows),
                **{k:counts[k]for k in ("found","missed","wrong","hold","invalid")},
                modelTokens=per("actual"),medianModelMs=median(r["reply"]["ms"]for r in rows),
                warm=perToken("warm"),cold=perToken("cold"))

def summary_unit(items,counts):
    n=counts["found"];correct=n+counts["hold"]
    return dict(total=sum(items),perFound=round(sum(items)/n,2)if n else None,
                perCorrect=round(sum(items)/correct,2)if correct else None)

def evaluate(grouped=False):
    if grouped:
        import trial_layout_groups as extra
        arms,make,records=extra.ARMS,extra.request,extra.collect()
    else:
        arms,make,records=ARMS,request,collect()
    cases=get("lookup")["views"]
    assert len(records)==len(MODELS)*len(CASES)*len(arms)*len(SEEDS)
    assert len(GOLD)==len(CASES)
    rows=[];cost=Counts()
    for r in records:
        i,arm,s=r["key"];model=r["model"]
        n,text=CASES[i];v=view(n);slot=cases[str(n)];gold=GOLD[i]
        job=make(i,arm,model,s);reply=r["reply"]
        assert sha(wire(job).encode())==r["request"]
        assert gold is None or gold in slot["proofs"]
        try:
            result=v.lookup(v.key,'menu'if grouped else arm,reply["answer"])
            selected=result.get("target")
            if selected==gold:
                if selected:
                    assert sha(wire(result).encode())==slot["proofs"][gold]
                    outcome="found"
                else:outcome="hold"
            else:outcome="wrong"if selected else "missed"
        except ValueError:
            selected=None;outcome="invalid";result={"status":"invalid"}
        log=dict(request=job,response=reply["answer"],tool=["lookup",v.key,arm],reply=result)
        full=dict(layout=slot["command"],snapshot=slot["document"],**log)
        rows.append(dict(index=i,model=model,arm=arm,seed=s,size=n,gold=gold,selected=selected,
                         outcome=outcome,reply=reply,actual=reply["input"]+reply["output"],
                         context=cost(job["messages"][1]["content"]),answer=cost(reply["answer"]),
                         command=cost(wire([*log["tool"],reply["answer"]])),result=cost(wire(result)),
                         warm=cost(wire(log)),cold=cost(wire(full))))
    summaries={}
    for arm in arms:
        items=[r for r in rows if r["arm"]==arm]
        summaries[arm]={"both":summary(items),
             **{m:summary([r for r in items if r["model"]==m])for m in MODELS},
             **{str(k):summary([r for r in items if r["size"]==k])for k in (0,3,24,97)}}
    return dict(binary=digest(EXE),modelCalls=len(rows),retries=0,checks=guards(),trials=rows,summary=summaries)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    grouped="--groups"in sys.argv
    result=evaluate(grouped)
    if "--record"in sys.argv:save("grouped"if grouped else "discovery",result)
    for arm,data in result["summary"].items():
        for k,r in data.items():
            print(arm,k,[r[t]for t in ("found","hold","missed","wrong","invalid")],r["modelTokens"]["perFound"],
                  r["warm"]["o200k_base"]["perFound"],r["cold"]["o200k_base"]["perFound"])
