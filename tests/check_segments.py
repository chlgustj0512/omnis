"""Positive and negative controls made public before any held-out project."""
from trial_segments import *
from unicodedata import normalize
DEMO=dict(uid="segments-training",group="open",variant=1,names=["봄빛","여름빛"],roles=["정규반수강료","체험반수강료"],
          func="참가비",values=[[5,12,4,11,9,9,7,5]for _ in range(2)],kinds=["rate","fixed","cut"],
          request="정규반 5명 이상 12명 미만이면 기본료 9원을 14원으로 올려 줘.",side=0,allow=[4],new=14)
UNFAMILIAR="정규반 5명부터 11명까지 한 번 더해지는 등록비 9원을 14원으로 올려 줘."

def controls():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        w=Path(d)
        prev.checked(EXE,"build",OUT/"구간대조.omni",w/"seg.obc")
        assert digest(w/"seg.obc")==digest(OUT/"segments.obc")
        test=w/"project";materialize(test,DEMO)
        src,lock,*libs=paths(test)
        def new():return app.Review(src,lock,libs)
        def reply(steps):
            def answer(m,s,i):
                step=steps[i];name=dict(tool=step)if isinstance(step,str)else step
                return dict(answer=wire(name),input=3,output=2,requestBytes=44)
            return answer
        def run(q,*steps):
            actor=new()
            result=actor.run(normalize("NFD",q),reply(steps))
            assert actor.closed and not actor.refs and not actor.forms
            assert not any(v["command"]=="save-literals"for v in actor.log)
            return result
        r=run(DEMO["request"])
        assert r["status"]=="review"and not r["turns"]and r["actions"]==["list","edit"],r
        tar=r["result"]["ticket"]
        checks=r["result"]["probes"]
        assert len(checks)==20
        for x in checks:
            delta=5 if x["entry"]=="앱::정규반수강료"and 5<=int(x["args"][0])<12 else 0
            assert int(x["after"])-int(x["before"])==delta
        for seq in (["fixed"],["source","fixed"],["discount","fixed"]):
            result=run(UNFAMILIAR,*seq)
            assert result["result"]["ticket"]==tar and result["route"]=="model"
        for q in ("정규반 4명 초과 11명 이하 기본료 9원을 14원으로 올려 줘.",
                  "봄빛::참가비에서 5명부터 12명 미만 기본료 9원을 5원만큼 올려 줘."):
            assert run(q)["result"]["ticket"]==tar
        assert run("정규반 12명 이상 할인액을 5원에서 7원으로 올려 줘.")["status"]=="review"
        assert run("정규반 5명 미만 단가를 4원에서 8원으로 올려 줘.")["status"]=="review"
        cut=run("정규반 기준을 5명에서 8명으로 바꿔 줘.")
        assert cut["status"]=="review"and cut["result"]["change"]["new"]=="7"
        assert run("정규반 기준을 5명에서 12명으로 바꿔 줘.")["status"]=="unsupported"
        assert run("정규반 5명 이상 기본료 9원을 14원으로 바꿔 줘.")["status"]=="unsupported"
        assert run(UNFAMILIAR,dict(tool="ask",new=7))["status"]=="ask"
        assert run(UNFAMILIAR,dict(tool="fixed",new=7))["status"]=="unsupported"
        for q in ("정규반과 체험반 5명부터 11명까지 기본료 9원을 14원으로 바꿔 줘.",
                  "정규반 5명 이상 12명 미만 기본료 9원을 14원으로 올리지 말아 줘.",
                  "정규반 5명 이상 12명 미만 기본료 9원을 14원으로 내려 줘.",
                  "정규반 5명 이상 12명 미만 단가와 기본료를 9원에서 14원으로 올려 줘.",
                  "정규반 5명 이상 13명 미만 기본료 9원을 14원으로 올려 줘.",
                  "정규반 기본료를 9원에서 14원으로 올려 줘."):
            assert run(q)["status"]=="ask",q
        for p in paths(test):
            original=p.read_bytes()
            def stale(m,s,i):
                p.write_bytes(original+b" ")
                return dict(answer=wire(dict(tool="fixed")))
            try:assert new().run(UNFAMILIAR,stale)["status"]=="stale"
            finally:p.write_bytes(original)
        def test_run(index,c,arm,steps):
            folder=w/str(index);folder.mkdir()
            return episode(test,folder,c,arm,"script",reply(steps))
        a=test_run(1,DEMO,"hybrid",[])
        b=test_run(2,dict(DEMO,request=UNFAMILIAR),"hybrid",["fixed"])
        assert a["check"]==b["check"]and a["check"]["complete"]
        inspector=new();inspector.list_rows()
        def action(k):
            target,=[label for label,z in inspector.refs.items()if z["alias"]==DEMO["names"][k]and z["values"]==["9","9"]]
            return dict(tool="edit",target=target,at=1,old=9,new=14)
        good=test_run(3,DEMO,"current",["list",action(0)])
        bad=test_run(4,DEMO,"current",["list",action(1)])
        assert good["check"]==a["check"]and bad["check"]["totalOK"]and not bad["check"]["complete"]
        assert summary([bad])["perSuccess"]["tokens"]is None
        assert summary([a,b])["totals"]["modelCalls"]==1
        print("PASS rules, classifier, old revision x4, rejected edits, same-total wrong scope, independent rebuild")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    controls()
