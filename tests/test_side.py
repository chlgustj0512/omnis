"""Only published development inputs until the experimental protocol has been sealed."""
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
from unittest.mock import patch
from collections import Counter
import json,sys
import trial_side as t
from trial_side import EXE,ROOT,read,digest,adapter,api

def project(view):
    """Independently flatten the model message. Keep argument tuples, duplicate cases and empty text."""
    if "기능별" in view:
        assert view["열"]==["입력","이전","이후","판정"]
        assert len({x["기능"] for x in view["기능별"]})==len(view["기능별"])
        out=Counter()
        for g in view["기능별"]:
            assert g["결과"]
            for args,a,b,state in g["결과"]:
                assert state in ("변경","유지")
                if state=="유지":assert a==b
                out[(g["기능"],tuple(args),a,b,state)]+=1
        assert sum(v for k,v in out.items() if k[4]=="변경")==view["바뀐예시수"]
        assert len({k[0] for k in out if k[4]=="변경"})==view["바뀐기능수"]
        return out
    raise AssertionError("Expected grouped output")

def paired(f,x,new):
    revision=read(f)["revision"]
    before=digest(f)
    groups=[]
    for grouped in (False,True):
        with TemporaryDirectory(dir=ROOT/"tmp") as home:
            h=adapter.SideReview(EXE,f,revision,x,digest(x),home,roles=True,enforce=False,grouped=grouped,required=1)
            listing=h.act(dict(tool="list"))
            target=next(r for r in listing["값목록"] if r["종류"]==("integer" if new.isdecimal() else "text"))
            change=dict(site=target["site"],old=target["값"],new=new)
            view=h.act(dict(tool="edit",changes=[change]))
            assert h.pending and view["확정가능"]
            h.act(dict(tool="apply"))
            assert h.closed and digest(f)==before
            groups.append((view,listing,digest(Path(home)/"reviewed.ons"),h.engine.calls))
    assert groups[0][1:]==groups[1][1:]
    first,second=[r[0] for r in groups]
    initial={(fn,tuple(args)):v for fn,args,v in groups[0][1]["입력예시"]}
    expected=Counter((fn,tuple(args),a,b,"변경") for fn,args,a,b in first["바뀜"])
    expected.update((fn,tuple(args),initial[fn,tuple(args)],initial[fn,tuple(args)],"유지") for fn,args in first["유지"])
    assert expected==project(second)
    assert {k:v for k,v in first.items() if k not in ("바뀜","유지")}=={k:v for k,v in second.items() if k not in ("기능별","열")}
    return first,second

def check():
    f=t.prev.prev.OUT/"전시요금.ons"
    x=t.prev.prev.OUT/"전시요금.examples"
    first,second=paired(f,x,"500")
    with TemporaryDirectory(dir=ROOT/"tmp") as home:
        h=adapter.SideReview(EXE,f,read(f)["revision"],x,digest(x),home,roles=True,enforce=False,grouped=True)
        h.act(dict(tool="list"))
        baseline=h.engine.first
        for key in ["바뀐기능수","바뀐예시수","바뀜","유지"]:
            broken=deepcopy(first)
            if key in ("바뀜","유지"):broken[key].pop()
            else:broken[key]+=1
            try:adapter.by_function(broken,baseline)
            except api.Reject as e:assert str(e)=="E_PREVIEW"
            else:raise AssertionError(key)
        with patch.object(adapter,"by_function",side_effect=api.Reject("E_PREVIEW")):
            try:h.act(dict(tool="edit",changes=[dict(site=1,old="0",new="500")]))
            except api.Reject as err:assert str(err)=="E_PREVIEW"
            else:raise AssertionError()
        assert h.pending is None
        try:h.act(dict(tool="apply"))
        except api.Reject:pass
        else:raise AssertionError()
        assert not (Path(home)/"reviewed.ons").exists()
    spec=dict(entries=2,results=[dict(entry=name,id=name+"ID",args=["0"],before="")
                                   for name in ("가","나","가")])
    view=dict(바뀐기능수=1,바뀐예시수=2,바뀜=[["가",["0"],"",""]]*2,유지=[["나",["0"]]])
    projected=project(adapter.by_function(view,spec))
    assert projected[("가",("0",),"","","변경")]==2 and projected[("나",("0",),"","","유지")]==1
    return dict(development=digest(f),matchedCopy=True,observationCallsEqual=True,failedPreviewCleared=True,
                invalid=4,repeatedCases=True,emptyPreserved=True,usesExplicitChange=True,modelCalls=0)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    print(check())
