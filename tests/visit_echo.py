"""Validate identity and condition matches on public development inputs; never a model trial."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,sys
from trial_echo import ROOT,OUT,read,seal,digest,prior,lines
from native_echo import EXE,MUSEUM,command,checked,run
from visit_review import VisitReview,Reject,link_visits

def demo():
    x=MUSEUM.with_suffix(".examples")
    doc=read(MUSEUM)
    report=checked(MUSEUM,x)
    comparables=[]
    for on in [False,True]:
        with TemporaryDirectory(dir=ROOT/"tmp") as temp:
            model=VisitReview(EXE,*command(MUSEUM,x),temp,visits=on,roles=True,required=1)
            menu=model.act({"tool":"list"})
            coverage=menu.pop("문장별예시",None)
            if on:
                assert len(coverage["행"])==7
                assert [v for v in coverage["행"] if v[2]==[4,6]]==[[[1],[4,6],[4,6]]]
                assert [[5,6],[],[]] in coverage["행"]
                coverage["행"].clear()
                assert len(model.act({"tool":"list"})["문장별예시"]["행"])==7
                assert model.engine.calls.count("trace-examples")==1
            else:assert coverage is None
            proposal=model.act(dict(tool="edit",changes=[dict(site=1,old="0",new="500")]))
            assert proposal["개수일치"] and proposal["바뀐예시수"]==2
            model.act(dict(tool="apply"))
            comparables.append((menu,proposal,digest(Path(temp)/"reviewed.ons")))
    assert comparables[0]==comparables[1]
    for tag in ("entry","path","owner","duplicate","pair","case","revision","column","type","flag","header","name"):
        bad=deepcopy(report);trace=bad["trace"];sample=trace["statements"][0]
        if tag=="entry":bad["results"][0]["entry"]="x"
        if tag=="path":sample["path"]="19"
        if tag=="owner":sample["functionId"]=doc["roots"][1]
        if tag=="duplicate":trace["statements"].append(sample)
        if tag=="pair":trace["pairs"]+=1
        if tag=="case":sample["visits"].reverse()
        if tag=="revision":bad["revision"]="invalid"
        if tag=="column":trace["columns"].reverse()
        if tag=="type":sample["visits"][0][0]=True
        if tag=="flag":sample["visits"][0][2]=100
        if tag=="header":trace["format"]="v0"
        if tag=="name":sample["function"]="x"
        try:link_visits(doc,model.engine.known,bad,model.engine.first)
        except Reject as err:assert str(err)=="E_VISITS"
        else:raise AssertionError(tag)
    with TemporaryDirectory(dir=ROOT/"tmp") as temp:
        m=VisitReview(EXE,*command(MUSEUM,x),temp,visits=True,roles=True)
        original=m.engine.run
        def altered(*args):
            if args[0]=="trace-examples":return json.dumps(bad)
            return original(*args)
        with patch.object(m.engine,"run",altered):
            try:m.act({"tool":"list"})
            except Reject as err:assert str(err)=="E_VISITS" and m.closed and not m.pending
            else:raise AssertionError("identity failure")
    return dict(sameProposal=True,sameCopy=comparables[0][2],malformed=12,copyIsolated=True,traceCalls=1)

def observed():
    # Old development cases, with target *provided by the offline evaluator*.
    # The live model never receives these masks.
    result=[]
    projects=read(prior.PROJECTS)["projects"]
    for k,c in enumerate(read(prior.SUITE)["cases"]):
        if c["group"]!="open":continue
        p=projects[k]
        src=prior.BASE/str(k)/"app.ons";x=src.parent/"public.examples"
        with TemporaryDirectory(dir=ROOT/"tmp") as w:
            h=VisitReview(EXE,*command(src,x),w,visits=True,roles=True)
            menu=h.act(dict(tool="list"))
            values=menu["값목록"]
            rows=menu["문장별예시"]["행"]
            ids=[i for ss,reached,loads in rows for i in ss]
            assert sorted(ids)==list(range(1,len(values)+1))
            for side,allowed in enumerate(c["allow"]):
                if not allowed:continue
                name=p["entries"][side]
                required=[n for n,(f,args,_) in enumerate(menu["입력예시"],1) if f==name and int(args[0])>0]
                assert len(required)==2
                similar=[v["site"] for v in values if v["종류"]==p["kind"] and v["값"]==p["old"]]
                observed=[i for ss,reached,loads in rows if loads==required for i in ss if i in similar]
                actual=[r["site"] for r in values if r["함수"]==p["modules"][side]+"::"+p["leaf"] and r["순번"] in allowed]
                assert len(actual)==len(allowed)
                result.append(dict(case=k+1,entry=name,required=required,before=similar,after=observed,allowed=actual,
                    retained=set(actual)<=set(observed),exact=set(actual)==set(observed)))
    assert len(result)==10
    return dict(cases=8,targets=len(result),details=result,
        totalBefore=sum(len(r["before"]) for r in result),totalAfter=sum(len(r["after"]) for r in result),
        exact=sum(r["exact"] for r in result),retained=sum(r["retained"]for r in result),modelCalls=0)

def check():return dict(demo=demo(),offline=observed(),prior=digest(prior.SUITE))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check();path=OUT/"visit.json"
    if "--record" in sys.argv and not path.exists():seal(path,doc)
    assert read(path)==doc
    print("PASS",{k:v for k,v in doc["offline"].items() if k!="details"})
