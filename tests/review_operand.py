"""Check reversible panels, stale IDs and total cost for every attempted read."""
from trial_operand import (ARMS,MODELS,SEEDS,CASES,request,view,collect,get,digest,EXE,save,sys,json,wire,key,Lookup)
from operand_expected import GOLD
from review_layout import summary,Counts
from test_operand_view import SAMPLE
from collections import Counter

def guards():
    rejected=0
    v=view("stars")
    for stamp,answer in [(v.stamp,x)for x in ('{"pc":5,"pc":8}','{"pc":1}','{"pc":true}','{"pc":-1}',
          '{"pc":5.0}','{"pc":5,"write":true}','{"pc":"8"}','null','{}','[]','{','9'*257)]+[
          (view("signal").stamp,'{"pc":5}'),(view("lights").stamp,'{"pc":5}')]:
        try:v.resolve(stamp,answer)
        except ValueError:rejected+=1
        else:raise AssertionError(answer)
    try:Lookup(v.raw+" ",v.stamp)
    except ValueError:rejected+=1
    else:raise AssertionError("changed input")
    total=0
    for name in get("operand-view")["views"]:
        v=view(name);d=json.loads(v.raw)
        expected=[[j,t,y,a]for j,s,l,t,y,a in d["rows"]]
        for arm in ARMS:
            menu=v.panel(arm);rows=menu["table"]
            if arm=="named":rows=[[r[k]for k in ("pc","type","value","inputs")]for r in rows]
            if arm=="groups":rows=sorted([i,t,y,a]for t,a,items in rows for i,y in items)
            assert rows==expected and menu["types"]==d["types"]
            for i,t,y,a in rows:
                reply=v.resolve(v.stamp,wire(dict(pc=i)))
                assert reply["value"]==y and reply["inputs"]==a and reply["type"]==t
                total+=1
    return dict(rejected=rejected,roundTrips=total)
def command(tag,target):
    if tag.startswith("list"):args=["values"+tag[4:]+".omni"]
    elif tag=="예선01":args=["여러경기.omni","--lock","점수.lock","--library","점수.ons"]
    else:args=[SAMPLE.name]
    return ["layout",*args,"--operands",target]

def search_guards():
    from trial_operand_filter import resolve
    v=view("stars")
    checks=0
    for tag,value,n,want in [("stars","+",1,14),("stars","+",2,0),("stars","", -1,0),
        ("list3","777",0,0),("list97","1000",0,0),("lights","0b001",0,4),("lights","0b1",0,0),
        ("signal","unknown",0,4),("signal","false",0,7),("main","10",0,0)]:
        item=view(tag)
        assert resolve(item,item.stamp,wire(dict(value=value,arity=n))).get("pc",0)==want
        checks+=1
    refused=0
    for stamp,q in [(v.stamp,s)for s in ('{}','{"value":1,"arity":1}','{"value":"4","arity":false}',
            '{"value":"4","arity":0.0}','{"value":"4","arity":0,"arity":2}',
            '{"value":"4","arity":-1}','{"value":"4","arity":0,"apply":true}',
            '{"value":"4","arity":3}', "x"*2049)]+[(view("main").stamp,'{"value":"4","arity":0}')]:
        try:resolve(v,stamp,q)
        except ValueError:refused+=1
        else:raise AssertionError(q)
    # A narrower false request can still select a wrong unique candidate.
    assert resolve(v,v.stamp,wire(dict(value="+",arity=1)))["pc"]==14
    return dict(valid=checks,rejected=refused)

def term_guards():
    from trial_operand_terms import resolve,menu,choices
    accepted=held=bad=0
    for k in get("operand-view")["views"]:
        v=view(k)
        assert resolve(v,v.stamp,'{"pick":0}')=={"status":"unresolved"}
        for i,(tag,items) in enumerate(choices(v).items(),1):
            assert menu(v)[i]==tag
            r=resolve(v,v.stamp,wire(dict(pick=i)))
            if len(items)==1:
                assert r["pc"]==items[0]
                accepted+=1
            else:
                assert r["status"]=="unresolved"
                held+=1
    v=view("signal")
    assert json.loads(menu(v)[1])==["상수","논리","unknown"]
    assert resolve(v,v.stamp,'{"pick":1}')["value"]=="unknown"
    for stamp,q in [(v.stamp,x)for x in ('{}','{"pick":4}','{"pick":-1}','{"pick":true}',
            '{"pick":1.0}','{"pick":1,"pick":2}','{"pick":1,"apply":true}')]+[(view("lights").stamp,'{"pick":1}')]:
        try:resolve(v,stamp,q)
        except ValueError:bad+=1
        else:raise AssertionError(q)
    return dict(accepted=accepted,duplicatesHeld=held,rejected=bad)
def evaluate(search=False):
    if search=="terms":
        from trial_operand_terms import collect as read_trials,request as make,resolve
        arms=("terms",)
    elif search:
        from trial_operand_filter import collect as read_trials,request as make,resolve
        arms=("filter",)
    else:
        read_trials,make,arms=collect,request,ARMS
    records=read_trials();rows=[];cost=Counts()
    assert len(CASES)==len(GOLD)==12 and len(records)==48*len(arms)
    assert len(set((r["model"],*r["key"])for r in records))==len(records)
    for r in records:
        i,arm,s=r["key"];model=r["model"]
        name,q=CASES[i];v=view(name);gold=GOLD[i]
        doc=json.loads(v.raw)
        job=make(i,arm,model,s);reply=r["reply"]
        assert key(wire(job))==r["request"]
        assert not gold or v.resolve(v.stamp,wire(dict(pc=gold)))["pc"]==gold
        try:
            result=resolve(v,v.stamp,reply["answer"])if search else v.resolve(v.stamp,reply["answer"])
            selected=result.get("pc",0)
            if selected==gold:outcome="found"if gold else "hold"
            else:outcome="wrong"if selected else "missed"
        except ValueError:
            selected=None;outcome="invalid";result={"status":"invalid"}
        log=dict(request=job,response=reply["answer"],tool=[arm if search else "resolve",v.stamp,reply["answer"]],reply=result)
        full=dict(layout=command(name,doc["target"]),snapshot=doc,**log)
        rows.append(dict(index=i,model=model,arm=arm,seed=s,name=name,gold=gold,selected=selected,
                         outcome=outcome,reply=reply,actual=reply["input"]+reply["output"],
                         context=cost(job["messages"][1]["content"]),answer=cost(reply["answer"]),
                         result=cost(wire(result)),warm=cost(wire(log)),cold=cost(wire(full))))
    summaries={}
    for arm in arms:
        items=[r for r in rows if r["arm"]==arm]
        summaries[arm]={"both":summary(items),
            **{m:summary([r for r in items if r["model"]==m])for m in MODELS},
            **{str(k):summary([r for r in items if r["index"]==k])for k in range(len(CASES))}}
        assert len(items)==48
    return dict(binary=digest(EXE),modelCalls=len(rows),retries=0,checks=term_guards()if search=="terms"else search_guards()if search else guards(),trials=rows,summary=summaries)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    search="terms"if "--terms"in sys.argv else "--filter"in sys.argv
    data=evaluate(search)
    if "--record"in sys.argv:save("operand-terms"if search=="terms"else "operand-filter"if search else "operand-trial",data)
    for a,d in data["summary"].items():
        for k in ["both",*MODELS]:print(a,k,d[k])
