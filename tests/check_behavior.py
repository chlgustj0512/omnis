"""Pre-registered positive, negative and adversarial controls on public fixtures."""
from trial_behavior import (app,ROOT,OUT,EXE,tempfile,Path,wire,materialize,paths,DEMO,episode,prev,patch,digest)
from unicodedata import normalize
import subprocess

def controls():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        w=Path(d)
        image=w/"behavior.obc"
        prev.checked(EXE,"build",OUT/"변화조건.omni",image)
        assert image.read_bytes()==(OUT/"behavior.obc").read_bytes()
        script=w/"demo"
        materialize(script,DEMO)
        args=paths(script)
        def new():return app.Review(*args[:2],args[2:])
        role="앱::예약계산 | "
        fee=role+"기본료";unit=role+"단가";other="앱::연습계산 | 기본료"
        def answer(steps):return lambda m,s,i:dict(answer=wire(dict(tool=steps[i])),input=1,output=1)
        n=0
        def run(q,*steps):
            nonlocal n
            n+=1
            a=new()
            r=a.run(q,answer(["list",*steps]))
            assert a.closed and not a.session and not a.refs
            assert a.hashes()==a.initial and not any(v["command"]=="save-literals"for v in r["commands"])
            return r
        q=DEMO["request"]
        for picks in ([fee],[other,fee],[unit,fee],["source",fee]):
            r=run(normalize("NFD",q),*picks)
            assert r["status"]=="review" and r["edits"]==len(picks)-int("source"in picks)
            z=r["turns"][-1]["result"]
            assert z["change"]["literalPath"]=="$.R"and z["change"]["alias"]=="판매"
            assert len(z["probes"])==12 and all(x["pass"]for x in z["probes"])
            assert all(x["after"]==str(int(x["before"])+(3 if x["entry"]=="앱::예약계산"and int(x["args"][0])>=8 else 0))for x in z["probes"])
        assert run(q,other,unit)["status"]=="rejected"
        assert run(q,other,"ask")["status"]=="ask"
        for term,pick,newvalue in [
            ("예약 8명 이상이면 단가를 3원에서 2원 내려 줘.",unit,1),
            ("판매::가격 기준을 8명에서 10명으로 바꿔 줘.",role+"기준",10),
            ("연습 7명 이하는 기본료를 4원에서 7원으로 바꿔 줘.",other,7),
            ("예약 8명 이상이면 단가를 3원에서 100000000000000000000원으로 올려 줘.",unit,10**20)]:
            r=run(term,pick)
            assert r["status"]=="review"and r["turns"][-1]["result"]["change"]["new"]==str(newvalue)
        for bad in ("예약 8명 이상 기본료 3원을 6원으로 올리지 말아 줘.",
                    "예약과 연습 8명 이상 기본료 3원을 6원으로 올려 줘.",
                    "예약 8명 이상 단가와 기본료를 3원에서 6원으로 올려 줘.",
                    "예약 8명 이상 기본료 3원을 6원으로 내려 줘.",
                    "예약 8명 이하 기본료 3원을 6원으로 올려 줘.",
                    "예약 8명 이상 기본료 3원을 -6원으로 바꿔 줘.",
                    "예약 8명 이상 기본료 3원을 6.5원으로 올려 줘.",
                    "예약 8명 이상 기본료 9원을 11원으로 올려 줘.",
                    "예약 8명 이상 기본료 3원을 올려 줘.",
                    "8명 이상 기본료 3원을 6원으로 올려 줘.",
                    "예약 8명 이상 기본료 3원을 6원으로 올려 줘. 12명 제외."):
            r=run(bad,fee)
            assert r["status"]=="unsupported",(bad,r["status"])
        for p in args:
            data=p.read_bytes()
            def stale(m,s,i):
                if i:p.write_bytes(data+b" ")
                return answer(["list",fee])(m,s,i)
            try:assert new().run(q,stale)["status"]=="stale"
            finally:p.write_bytes(data)
        assert not app.parse('{"tool":"ask","tool":"list"}',["list","ask"])
        assert not app.parse('{"tool":"ask","target":1}',["ask"])
        a=new()
        with patch.object(a,"checks",return_value=[("앱::예약계산",8,27,31)]):
            assert a.run(q,answer(["list",fee]))["status"]=="unsupported"
        square=["binary","*",["ref","x"],["ref","x"]]
        for invalid in [square,["ref","foreign"],["call","fn",[]],["binary","/",["integer","1"],["integer","2"]]]:
            try:app.affine(invalid,"x",{})
            except app.Unsupported:pass
            else:raise AssertionError(invalid)
        assert app.affine(["binary","-",["integer","2"],["unary","-",["ref","x"]]],"x",{})==(1,2)
        def compare(shape,kind,band,old,new,options):
            a=app.Review(*args[:2],args[2:])
            return a.native("run",image,"변화::일치",*(s for v in [*shape,kind,band,old,new,options]for s in ("--arg",wire(v))))
        assert compare([3,2,0,1,3],"기준","전체",3,4,[[4,2,0,1,3]])==[]
        assert compare([3,2,0,1,3],"기준","전체",3,5,[[5,2,0,1,3]])==[1]
        assert compare([8,3,-3,4,2],"할인","이상",3,5,[[8,3,-5,4,2],[8,3,-1,4,2]])==[1]
        assert compare([8,1,6,4,2],"기본료","이상",3,5,[[8,1,8,4,2]]*2)==[1,2]
        dest=w/"trial";dest.mkdir()
        r=episode(script,dest,DEMO,"behavior","mock",answer(["list",other,fee]))
        assert r["check"]["complete"]and r["check"]["saved"]
        assert budget_ok(r)
        print("PASS public reviews",n,"stale",len(args),"kernel, build, wrong expectation, isolated save")
def budget_ok(r):
    costs=prev.budget([r])
    return costs["modelCalls"]==costs["toolCalls"]==3 and costs["tokens"]==6 and costs["nativeCalls"]==len(r["commands"])
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    controls()
