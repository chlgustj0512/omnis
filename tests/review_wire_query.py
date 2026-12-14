"""Rebuild the complete records, count both successful and failed attempts and check fixed replies."""
from trial_wire_query import (CASES,ARMS,request,collect,view,wire,key,resolve,prior,shared,
                              json,get,digest,sys)
from wire_expected import GOLD
from test_wire_profile import EXE,save,read,PRIOR
from review_layout import summary,Counts
from review_operand import command
from collections import Counter

def guards():
    valid=[("stars","단항 +",14),("stars","이항 +",0),("stars","단항 -",9),("stars","이항 -",0),
           ("signal","상수 unknown",4),("signal","상수 false",7),("signal","보류",0),
           ("list3","상수 777",0),("lights","상수 0b01",6),("lights","상수 0b1",0)]
    for name,s,pc in valid:
        v=view(name)
        assert resolve(v,v.stamp,wire(dict(query=s))).get("pc",0)==pc
    bad=['{}','{"query":null}','{"query":12}','{"query":"보류","value":"unknown"}',
         '{"query":"보류 unknown"}','{"query":"보류","query":"상수 unknown"}',
         '{"query":"?"}','{"query":"상수 \\ud800"}','{"query":"단항"}','"보류"',"x"*2049]
    v=view("signal")
    for stamp,msg in [(v.stamp,m)for m in bad]+[(view("stars").stamp,'{"query":"상수 unknown"}')]:
        try:resolve(v,stamp,msg)
        except ValueError:continue
        raise AssertionError(msg)
    return dict(accepted=len(valid),rejected=len(bad)+1)

def menu_guards():
    import trial_wire_menu as m
    accepted=refused=0
    for name,q,expected in [("list97","정수 1086",176),("list97","정수 777",0),
                            ("lights","비트열 0b01",6),("stars","정수 2",13)]:
        v=view(name)
        stamp,table=m.panel(v,q,"focused")
        assert len(table)==2
        assert m.resolve(v,q,"focused",stamp,'{"pick":1}').get("pc",0)==expected
        accepted+=1
        for k,r in [(stamp,raw) for raw in ['{"pick":2}','{"pick":-1}','{"pick":true}','{"pick":1,"pick":1}','{"pick":0,"write":1}']]+[
            (v.stamp,'{"pick":1}'),(m.panel(v,q,"all")[0],'{"pick":1}'),
            (m.panel(v,q+"가","focused")[0],'{"pick":1}')]:
            try:m.resolve(v,q,"focused",k,r)
            except ValueError:refused+=1
            else:raise AssertionError((k,r))
    v=view("lights")
    assert m.options(v,"비트열 0b1","focused")==["보류"]
    v=view("list97")
    assert m.options(v,"정수 1011 또는 1012","focused")==m.options(v,"정수 1011 또는 1012","all")
    assert m.options(v,"정수 01001","focused")==["보류"]
    assert m.options(v,"정수 -1001","focused")==m.options(v,"정수 -1001","all")
    return dict(accepted=accepted,rejected=refused)

def evaluate(menus=False):
    import trial_wire_menu as m
    cost=Counts();records=m.collect()if menus else collect()
    assert len(CASES)==len(GOLD)==24 and len(records)==192
    assert len({(r["model"],*r["key"])for r in records})==192
    original=read(PRIOR/"operand-filter.json")
    old=[json.loads(r["reply"]["answer"]) for r in original["trials"]if r["outcome"]=="invalid"]
    assert len(old)==20 and all(r=={"value":"unknown","arity":-1}for r in old)
    assert read(PRIOR/"operand-view.json")["views"]==get("operand-view")["views"]
    rows=[]
    for rec in records:
        i,arm,seed=rec["key"];model=rec["model"];name,q=CASES[i];v=view(name)
        doc=json.loads(v.raw);job=(m.request if menus else request)(i,arm,model,seed);reply=rec["reply"];raw=reply["answer"]
        assert key(wire(job))==rec["request"]
        gold=GOLD[i]
        if gold:assert v.resolve(v.stamp,wire(dict(pc=gold)))["pc"]==gold
        stamp=m.panel(v,q,arm)[0] if menus else v.stamp
        try:
            r=m.resolve(v,q,arm,stamp,raw) if menus else (resolve if arm=="tag"else prior.resolve)(v,stamp,raw)
            selected=r.get("pc",0)
            outcome=("found"if gold else"hold")if selected==gold else("wrong"if selected else"missed")
        except ValueError:
            selected=None
            r={"status":"invalid"}
            outcome="invalid"
        log=dict(request=job,response=raw,tool=[arm,stamp,raw],reply=r)
        args=command(name,doc["target"])
        if name in ("결승02","보너스17"):args=command("예선01",doc["target"])
        full=dict(layout=args,snapshot=doc,**log)
        rows.append(dict(index=i,model=model,arm=arm,seed=seed,name=name,gold=gold,selected=selected,
            outcome=outcome,reply=reply,actual=reply["input"]+reply["output"],
            context=cost(job["messages"][1]["content"]),answer=cost(raw),
            result=cost(wire(r)),warm=cost(wire(log)),cold=cost(wire(full))))
    summaries={}
    for arm in (m.ARMS if menus else ARMS):
        group=[r for r in rows if r["arm"]==arm]
        summaries[arm]=dict(both=summary(group),reused=summary([r for r in group if r["index"]<12]),
            additional=summary([r for r in group if r["index"]>=12]),
            models={m:summary([r for r in group if r["model"]==m])for m in shared.MODELS})
    if menus:
        changed=[i for i,(name,q)in enumerate(CASES)if m.panel(view(name),q,"all")!=m.panel(view(name),q,"focused")]
        for arm in m.ARMS:
            summaries[arm]["changed"]=summary([r for r in rows if r["arm"]==arm and r["index"]in changed])
        return dict(binary=digest(EXE),checks=menu_guards(),modelCalls=len(rows),retries=0,
                    rows=rows,changed=changed,summary=summaries)
    return dict(binary=digest(EXE),checks=guards(),modelCalls=len(rows),retries=0,rows=rows,summary=summaries)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    result=evaluate("--menus"in sys.argv)
    if "--record"in sys.argv:save("menu"if "--menus"in sys.argv else"query",result)
    for a,d in result["summary"].items():
        for k in ("both","reused","additional"):
            r=d[k]
            print(a,k,[r[x]for x in ("found","hold","wrong","missed","invalid","modelTokens","medianModelMs")],r["cold"]["o200k_base"])
