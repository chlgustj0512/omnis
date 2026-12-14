"""Post-trial regression only. Never writes to the original trial or its score."""
from trial_rebind import *
import shutil
from importlib.util import module_from_spec,spec_from_file_location

SOURCE_EXTRA=ROOT/"src/tools/omnis_project.py"
def release():
    spec=spec_from_file_location("_label_check",OUT/SOURCE_EXTRA.name)
    app=module_from_spec(spec)
    with patch.object(sys,"dont_write_bytecode",True):spec.loader.exec_module(app)
    return app
def test(w):
    cfg,cs=inspect_suite()
    app=release()
    results={}
    rows=[json.loads(v)for v in LOG.read_bytes().splitlines()]
    copies=0
    for i,c in enumerate(cs):
        if c["state"]=="plain":continue
        folder=BASE/str(i)
        before,=[r for r in rows if r["index"]==i and r["arm"]=="early"and r["model"]==MODELS[0]]
        after=app.run(folder,c["request"])
        if i==5:
            assert before["status"]=="ask"and before["result"]["reason"]=="E_VALUE"
            assert after["status"]=="review",after
            temp=w/"replay";temp.mkdir()
            receipt=app.run(folder,c["request"],after["copyKey"],temp/"result")
            assert receipt["saved"]
            def run(exe,*args):return call(*args,exe=exe)
            verdict=grade(None,c,receipt,temp,run)
            assert verdict["complete"]
            results["formerFailure"]=verdict["diff"]
            for unit in ("박스","개월","박","그램"):
                bad=c["request"].replace("41봉","41"+unit)
                result=app.run(folder,bad)
                assert not result["saved"]and result["status"]!="review",result
        elif before["check"]["saved"]:
            assert after["status"]=="review"
            for k in ("copyKey","ticket","probes","change","units"):assert after[k]==before["result"][k]
            copies+=1
        else:
            # The public CLI reports missing constructor inputs as rejected.
            # The trial driver labels the same exception unsupported.
            if c["state"]=="missing":
                assert after==ui.run(folder,c["request"])==dict(status="rejected",saved=False,reason="E_UNIT_MISSING")
                assert before["status"]=="unsupported" and before["result"]["reason"]==after["reason"]
            else:assert after["status"]==before["status"] and after["reason"]==before["result"]["reason"]
        assert files(folder)==c["files"]
    # Exercise separate examples with a unit outside the historical list.
    from check_segments import DEMO
    sample=dict(DEMO,shape="ledger",state="bound",quantity="묶음",amount="마일",protect=[],values=[[9,9,4],[9,9,4]],
                terms={"작업비":dict(kind="기본료",unit="마일")})
    home=w/"수량";build(home,sample)
    request="정규반 작업비를 9마일에서 11마일로 바꿔 줘."
    a=app.run(home,request)
    assert a["status"]=="review"and a["change"]["new"]=="11",a
    b=app.run(home,"정규반 작업비 9마일을 2마일만큼 올려 줘.")
    assert b["ticket"]==a["ticket"]and b["copyKey"]!=a["copyKey"]
    for token in ("11개로","11묶음으로","11점으로","11원으로","11로"):
        assert app.run(home,request.replace("11마일로",token))["status"]!="review"
    return dict(results,kept=copies,reviewed=len(cs)-2,otherLabels=2,rejected=9,experiment=digest(LOG),newModelCalls=0)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--record"in sys.argv:shutil.copyfile(SOURCE_EXTRA,OUT/SOURCE_EXTRA.name)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:v=test(Path(d))
    if "--record"in sys.argv:save("labels",v)
    assert v==get("labels")
    print("PASS",v)
