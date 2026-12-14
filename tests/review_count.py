"""Rescore the two sets of local replies on the same isolated copies and executable.
Count validation is mandatory on both arms. The scorer alone knows the oracle.
"""
from trial_count import ARMS, MODELS, SEEDS, CASES, QUESTIONS, GOLD_FILE, request, collect, view, wire, CountView
from count_expected import GOLD
import trial_typed as typed
from restore_typed import decode, compact, _transform
from test_writer import ROOT, OUT, EXE, digest, save, get, Path, tempfile, json, sys, patch
from contextlib import ExitStack
from itertools import product
from math import comb
from collections import Counter
import review_restore_columns as scoring
import test_argument_restore as restore
import test_build_impact as impact

def validate(variant=False):
    good=bad=0
    for tag in sorted(set(tag for tag,n,text in CASES)):
        v=view(tag);n=len(v.rows())
        for count in (1,2,3,4):
            editor=CountView(v,count)
            choices=editor.choices()
            assert len(choices)==1+comb(n,count)
            for s in choices:
                pick=editor.propose(v.key,count,wire(dict(pick=s)))
                assert pick==(() if s=="0" else tuple(map(int,s)))
                good+=1
            args=[("0"*64,count,'{"pick":"0"}'),(v.key,True,'{"pick":"0"}'),
                  (v.key,5-count,'{"pick":"0"}')]
            args.extend((v.key,count,x)for x in ['{}','[]','{"pick":"0","approved":true}',
                        '{"pick":0}','{"pick":true}','{"pick":"0","pick":"0"}','{"pick":"21"}',
                        '{"pick":"11"}','{"pick":"01"}','{"pick":"5"}','{"pick":"10"}',
                        'a'*512,wire(dict(pick="1" if count!=1 else "12"))])
            for k,c,a in args:
                try:editor.propose(k,c,a)
                except ValueError:bad+=1;continue
                raise AssertionError((k,c,a))
    for i,((tag,n,text),gold) in enumerate(zip(CASES,GOLD,strict=True)):
        assert not gold or len(gold)==n
        a,b=[request(i,arm,MODELS[0],SEEDS[0]) for arm in ARMS]
        assert a["messages"]==b["messages"] and a["options"]==b["options"]
        assert b["format"]==CountView(view(tag),n).schema()
    if variant:
        for tag in sorted(set(tag for tag,n,text in CASES)):
            v=view(tag);menu=compact(v)
            assert decode(v,v.key,wire(menu))==v.panel()
            good+=1
            def tamper(key,value):
                changed=compact(v)
                changed["rows"][0][key]=value
                return wire(changed)
            for key,payload in [("0"*64,wire(menu)),(v.key,wire(menu)+" "),
                    (v.key,tamper("복구",0)),(v.key,tamper("현재",["integer","8"])),
                    (v.key,tamper("번호",True)),(v.key,tamper("종류","unknown")),
                    (v.key,tamper("입력","다른입력"))]:
                try:decode(v,key,payload)
                except ValueError:bad+=1;continue
                raise AssertionError("unbound projection")
        for i,(tag,n,text) in enumerate(CASES):
            a,b=[typed.request(i,k,MODELS[0],SEEDS[0])for k in typed.ARMS]
            message=b["messages"][1]
            obj=json.loads(message["content"])
            obj["menu"]=decode(view(tag),view(tag).key,wire(obj["menu"]))
            message["content"]=wire(obj)
            assert a==b
        for num in ["0","1","-1","9"*4096]:
            row=dict(종류="integer",현재=["integer",num],복구=["integer","0"])
            panel=dict(rows=[row]);raw=wire(panel)
            assert wire(_transform(_transform(panel,True),False))==raw
            good+=1
    return dict(valid=good,refused=bad)

def evaluate(w,measure=False,variant=False):
    arms,make,load=(typed.ARMS,typed.request,typed.collect)if variant else (ARMS,request,collect)
    records=load()
    assert len(records)==96 and {(r["model"],*r["key"])for r in records}==set(product(MODELS,range(12),arms,SEEDS))
    trials=[];cost=scoring.Counts();times=[] if measure else None
    with ExitStack()as stack:
        for module in (scoring,restore,impact):stack.enter_context(patch.object(module,"TOOL",EXE))
        for key,value in dict(QUESTIONS=QUESTIONS,GOLD=GOLD,ARMS=arms,request=make).items():
            stack.enter_context(patch.object(scoring,key,value))
        stock=scoring.ready(w)
        before={p:digest(p)for base,panel in stock.values() for p in (base[0],base[2])}
        for j,r in enumerate(records):
            i,arm,seed=r["key"]
            tag,count,_=CASES[i]
            session=CountView(view(tag),count)
            def propose(v,key,answer):
                assert v==session.panel
                return session.propose(key, count,answer)
            d=w/str(j);d.mkdir()
            with patch.object(scoring,"digits",propose):
                trial=scoring.score(d,stock,r,cost,times)
            assert trial["picked"] is None or not trial["picked"] or len(trial["picked"])==count
            trials.append(trial)
        assert all(digest(p)==h for p,h in before.items())
        timing=scoring.metrics(dict(trials=trials),times)if measure else None
    stats={a:{m:scoring.summary([r for r in trials if r["arm"]==a and (m=="both" or r["model"]==m)])
          for m in (*MODELS,"both")} for a in arms}
    changes=Counter()
    for m,i,s in product(MODELS,range(len(CASES)),SEEDS):
        pair=[next(r for r in trials if (r["model"],r["index"],r["seed"],r["arm"])==(m,i,s,a)) for a in arms]
        changes[" -> ".join(r["outcome"]for r in pair)]+=1
    return dict(format="omnis-typed-trial/1" if variant else "omnis-count-trial/1",binary=digest(EXE),validation=validate(variant),summary=stats,
        transitions=dict(changes),modelCalls=len(records),retries=0,trials=trials),timing

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    measure="--record" in sys.argv
    variant="--typed" in sys.argv
    key="typed" if variant else "count"
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        data,usage=evaluate(Path(folder),measure,variant)
    if measure:
        save(key,data)
        if not (OUT/(key+"-time.json")).exists():save(key+"-time",usage)
    assert data==get(key)
    with patch.object(scoring,"ARMS",typed.ARMS if variant else ARMS):
        assert scoring.metrics(data,get(key+"-time")["calls"])==get(key+"-time")
    for a in data["summary"]:print(a,data["summary"][a]["both"])
    print(data["transitions"],data["validation"])
