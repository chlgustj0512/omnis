"""Post-trial checks on a development fixture only. No inference or score changes."""
from pathlib import Path
import json,sys,tempfile
from unittest.mock import patch
import trial_separate as t
from trial_separate import ROOT,f,read,seal,OUT
from test_reach import dev
import trial_targets as wire


def check():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        home=Path(d)
        p=home/"demo"
        cfg=dict(dev(),roles=["동부접수","서부접수"])
        cfg["files"]=f.build(p,cfg)
        case=dict(group="located",side=0,allow=[1],new=21,steps=[dict(request="봄빛::바른에서 9를 21로 바꿔 줘.")])
        # Bypass the pre-filter in this negative control only. The ordinary editor
        # can make either edit, so this also tests the grader independently.
        def attempt(name,task):
            def simulate(messages,schema,j):
                if j==0:
                    action=dict(tool="list")
                else:
                    assert j==1
                    row,=[x for x in json.loads(messages[-1]["content"]) if x["함수"]==name]
                    action=dict(tool="edit",target=row["target"],at=1,old=9,new=21)
                return dict(answer=json.dumps(action),input=10,output=5)
            with tempfile.TemporaryDirectory(dir=home) as dest:
                return f.evaluate(p,Path(dest),cfg,task,"direct",simulate)["verdict"]
        right=attempt("봄빛::바른",case)
        wrong=attempt("봄빛::소리",case)
        both=attempt("봄빛::소리",dict(case,group="open",allow=[1,2],
                                     steps=[dict(request="동부 접수 전용 항목 하나만 9에서 21로 올려 줘.")]))
        assert right["saved"] and wrong["saved"] and right["behavior"] and wrong["behavior"]
        assert right["scope"] and not wrong["scope"] and right["complete"] and not wrong["complete"]
        for key in ("samples","jobs"):
            assert right["observed"][key]==wrong["observed"][key]
        assert right["files"]!=wrong["files"]==both["files"] and both["complete"]
        src,lock,*libs=f.literal.paths(p)
        app=t.prior.Filtered(src,lock,libs)
        app.request_text=case["steps"][0]["request"]
        choices=app.accept(dict(tool="list"),app.tools())
        row,=choices["편집후보"]
        assert row["함수"]=="봄빛::바른"
        with patch.object(app,"hashes",return_value=[]):
            stale=app.accept(dict(tool="edit",target=row["target"],old=9,new=21,at=1),app.tools())
        assert stale["error"]=="E_SNAPSHOT" and not app.refs and f.literal.files(p)==cfg["files"]
        assert not any(x["command"]=="save-literals" for x in app.log)
        return dict(developmentOnly=True,first=right,other=wrong,either=both,stale=stale["error"])


def protocol_check():
    # Exercise both seeds without a live server. Detect a mismatched verifier
    # before the first request to an actual model.
    cfg=read(t.LOCK)
    bodies=[]
    for schema in (cfg["schema"],cfg["split"]):
        for seed in t.SEEDS:
            def capture(messages,actual,model,fmt):
                data=dict(model=model,options=dict(cfg["options"],seed=actual),format=fmt,
                          messages=messages,stream=False,keep_alive="5m")
                class Request:
                    full_url=wire.model_trials.SERVER+"/api/chat"
                req=Request()
                req.data=wire.model_trials.wire(data).encode()
                wire.model_trials.CLIENT.open(req)
                return {}
            class Local:
                def open(self,request):
                    return None
            with patch.object(wire,"INFER",capture),patch.object(wire.model_trials,"CLIENT",Local()),patch.object(wire,"SEED",seed):
                bodies.append(wire.captured([],seed,t.MODEL,schema)["requestHash"])
    assert len(set(bodies))==4
    return bodies


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    report=dict(simulation=check(),payloads=protocol_check())
    path=OUT/"control.json"
    if "--record" in sys.argv:
        seal(path,report)
    assert report==read(path)
    print("PASS identical behavior / wrong scope, accepted alternative, stale snapshot, two seeds x two formats")
