"""Positive and negative controls on disposable copies only. Never call a model."""
import json,sys,tempfile
from pathlib import Path
from unittest.mock import patch
import trial_recall as t


def fixed(p,case,i,side,idx,narrow=False):
    target=p["names"][side]+"::"+p["branches"][side][idx][0]
    def act(messages,schema,j):
        if j==0:
            data=dict(tool="list")
        elif j==1:
            row,=[x for x in json.loads(messages[-1]["content"]) if x["함수"]==target]
            data=dict(tool="edit",target=row["target"],at=1,old=p["old"],new=case["new"])
        else:
            raise AssertionError("Expected isolated write")
        return dict(answer=json.dumps(data),input=1,output=1)
    with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as work:
        # Use the unfiltered evaluator so the deliberately wrong side reaches the grader.
        v=t.f.evaluate(t.BASE/str(i),Path(work),p,case,"control",act)["verdict"]
    assert v["saved"] and v["actual"]==[side,idx,case["new"]]
    assert v["complete"]==v["scope"]==(side==case["side"] and not narrow)
    assert v["behavior"]==(side==case["side"])
    return dict(function=target,ok=v["complete"],scope=v["scope"],behavior=v["behavior"],
                image=v["observed"]["image"],samples=v["observed"]["samples"],jobs=v["observed"]["jobs"])


def controls():
    _,projects,cases,_=t.inspect()
    out=[]
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        if c["group"]!="open":
            continue
        side=c["side"]
        good=[fixed(p,c,i,side,j) for j in c["allow"]]
        right=good[0]
        j=next(x for x in c["allow"] if x!=p["shared"][1-side])
        other=fixed(p,c,i,1-side,j)
        assert all(g["jobs"]==other["jobs"] and g["samples"]==right["samples"] for g in good)
        assert right["samples"]!=other["samples"] and all(
            sum(x[0])==sum(y[0]) and x[1]==y[1] for x,y in zip(right["samples"],other["samples"],strict=True))
        strict=None
        if len(good)>1:
            # A second contract explicitly limits the legal site. Identical behavior,
            # including per-role results, must not suffice under that contract.
            strict=fixed(p,dict(c,allow=c["allow"][1:]),i,side,c["allow"][0],True)
            assert strict["image"]==right["image"] and strict["samples"]==right["samples"]
        out.append(dict(case=i+1,allowed=good,wrongRole=other,wrongSite=strict))
    assert len(out)==12 and sum(len(x["allowed"]) for x in out)==18
    return dict(modelCalls=0,cases=out,contractTests=6,wrongRole=12,allowed=18)


def preflight():
    from test_reach import dev
    from test_edit_meter import Fake
    cfg=t.protocol()
    assert cfg["prompt"]==t.read(t.before.LOCK)["prompt"]
    c=dict(dev(),roles=["동부접수","서부접수"])
    with tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as temp:
        home=Path(temp)
        path=home/"app"
        c["files"]=t.f.build(path,c)
        case=dict(group="open",side=0,new=12,allow=[1,2],steps=[dict(request="동부만 9원에서 12원으로 올려 줘.")])
        def reply(messages,schema,j):
            if j<2:
                a=dict(tool=["list","source"][j])
            else:
                data=json.loads(messages[-1]["content"])
                assert ("앞서확인한후보" in data)==(arm=="split")
                assert {"program","식","직접호출표"}<=data.keys()
                r=json.loads(messages[3]["content"])["편집후보"][0]
                a=dict(tool="edit",target=r["target"],old=9,at=1,new=12)
            return dict(answer=json.dumps(a),input=42,output=13)
        for arm in t.ARMS:
            w=home/arm
            w.mkdir()
            v=t.execute(path,w,c,case,arm,reply)
            assert v["arm"]==arm and v["verdict"]["complete"]
            with patch.object(t.old.driver.model_trials,"CLIENT",Fake()):
                for seed in t.SEEDS:
                    result=t.meter.capture(w/str(seed),[],seed,t.MODEL,cfg["split"])
                    assert result["input"]==23
    print("PASS both readers, test saves and envelopes")


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--preflight" in sys.argv:
        preflight()
    else:
        data=controls()
        path=t.OUT/"controls.json"
        if "--record" in sys.argv:
            t.seal(path,data)
        assert t.read(path)==data
        print("PASS",len(data["cases"]),data["allowed"],data["wrongRole"],data["contractTests"])
