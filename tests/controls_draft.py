"""Adversarial checks of the unchanged scope/behavior oracle on asymmetric modules."""
from types import SimpleNamespace
from unittest.mock import patch
import sys
import transfer_draft as h
from transfer_draft import t

PATH=h.BASE/"controls.json"

def check():
    _,projects,cases,_=h.inspect()
    items=[]
    context=SimpleNamespace(BASE=h.BASE,ROOT=t.ROOT,f=t.f)
    with t.on_host(),patch.object(t.controls,"t",context):
        for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
            side=c["side"]
            valid=[t.controls.fixed(p,c,i,side,k) for k in c["allow"]]
            first=valid[0]
            assert all(v["ok"] and v["samples"]==first["samples"] for v in valid)
            wrong=t.controls.fixed(p,c,i,1-side,0)
            assert not wrong["ok"] and not wrong["scope"] and not wrong["behavior"]
            assert first["function"].split("::")[1]==wrong["function"].split("::")[1]
            assert wrong["jobs"]==first["jobs"] and wrong["samples"]!=first["samples"]
            for x,y in zip(first["samples"],wrong["samples"],strict=True):
                assert sum(x[0])==sum(y[0]) and x[1]==y[1]
            restriction=None
            if len(valid)>1:
                restriction=t.controls.fixed(p,dict(c,allow=c["allow"][1:]),i,side,c["allow"][0],True)
                assert not restriction["ok"] and restriction["behavior"] and not restriction["scope"]
                assert restriction["image"]==first["image"]
            items.append(dict(case=i+1,allowed=valid,wrongRole=wrong,wrongSite=restriction))
    return dict(cases=items,modelCalls=0,allowed=sum(len(v["allowed"]) for v in items),
                wrongRole=len(items),contractTests=sum(v["wrongSite"] is not None for v in items))

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check()
    if "--record" in sys.argv:t.seal(PATH,result)
    assert result==t.read(PATH)
    print("PASS",result["allowed"],result["wrongRole"],result["contractTests"])
