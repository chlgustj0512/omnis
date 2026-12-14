"""Development evidence only. No fresh question is used to tune the tool."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json,sys,unittest
import test_reach,test_value_feedback as dev
import trial_retry as t
import count_retry

def check():
    cfg=t.protocol()
    assert cfg["guarded"]==list(t.ARMS)
    for key in ("prompt","split","schema","seeds","turns","edits","options","hash","question","rule"):
        assert cfg[key]==t.read(t.last.LOCK)[key]
    assert count_retry.count(t.last)==t.read(t.last.OUT/"accounting.json")
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(dev.Feedback)
    tests=unittest.TestResult()
    suite.run(tests)
    assert tests.wasSuccessful() and tests.testsRun==3,(tests.errors,tests.failures)
    with TemporaryDirectory(dir=t.ROOT/"tmp") as folder,t.on_host():
        base=Path(folder)/"dev"
        p=dict(test_reach.dev(),roles=["낮배송","밤배송"],condition="고객동의")
        p["files"]=t.f.build(base,p)
        case=dict(group="open",side=0,new=21,allow=[1,2],steps=[dict(request="낮 배송 비용 하나만 9원에서 21원으로 올려 줘.")])
        scripts=[]
        def run(arm,scenario):
            home=Path(folder)/(arm+scenario)
            home.mkdir()
            def driver(msg,schema,j):
                assert scenario!="hold"
                if j==0: op=dict(tool="list")
                else:
                    site=json.loads(msg[3]["content"])["편집후보"][0]["target"]
                    if j==1:
                        op=dict(tool="edit",target=site,old=21,new=9,at=1)
                    elif j==2:
                        refused=json.loads(msg[-1]["content"])
                        assert refused["error"] and "new" not in refused
                        if arm=="split":
                            assert refused["현재값"]==9 and "방향" in refused["안내"]
                        else:assert "현재값" not in refused
                        op=dict(tool="edit",target=site,at=1,old=9 if scenario=="fix" else 21,
                                new=21 if scenario=="fix" else 9)
                    else:raise AssertionError("Budget")
                return dict(answer=json.dumps(op),input=1,output=1)
            current=case if scenario!="hold" else dict(case,steps=[dict(request="승인이 나면 그때 낮 배송의 비용을 올려 줘.")])
            r=t.execute(base,home,p,current,arm,driver)
            assert t.literal.files(base)==p["files"]
            assert r["verdict"]["complete"]==(scenario=="fix")
            assert r["commands"].count("save-literals")==int(scenario=="fix")
            if scenario=="hold":
                assert r["initialQuestion"] and not r["commands"] and not r["turns"]
            else:
                assert r["stats"]["retries"]==1 and r["stats"]["denied"]==1+int(scenario=="repeat")
            notes=t.notices(r)
            assert len(notes)==(r["stats"]["denied"] if arm=="split" else 0)
            if len(notes)==2:assert notes[0]["delivered"] and not notes[1]["delivered"]
            scripts.append(dict(arm=arm,scenario=scenario,denied=r["stats"]["denied"],saved=r["verdict"]["saved"],
                                messages=len(notes),delivered=sum(n["delivered"] for n in notes)))
        for arm in t.ARMS:
            for scenario in ["hold","fix","repeat"]:run(arm,scenario)
    return dict(modelCalls=0,developmentOnly=True,regression=128,previousTests=tests.testsRun,scripts=scripts)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if not t.gate.IMAGE.exists(): t.gate.compile_rule(t.gate.IMAGE)
    data=check()
    if "--record" in sys.argv:t.seal(t.OUT/"regression.json",data)
    print("PASS",data["regression"],len(data["scripts"]))
